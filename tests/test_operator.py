import base64
import csv
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
import zipfile
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo


WEBAPP = Path(__file__).resolve().parents[1] / "webapp"
ET = ZoneInfo("America/New_York")
USERNAME = "操作员"
PASSWORD = "operator-test-password"
BASIC = "Basic " + base64.b64encode(f"{USERNAME}:{PASSWORD}".encode()).decode()
PHP = shutil.which("php")
sys.path.insert(0, str(WEBAPP))
from level_store import LevelStore
import updater


def request(base, action, *, body=None, auth=None, **params):
    headers = {}
    if auth:
        headers["Authorization"] = auth
    if body is not None:
        headers.update({"Content-Type": "application/json", "X-Requested-With": "spx-monitor"})
        body = json.dumps(body).encode()
    url = base + "?" + urlencode({"action": action, **params})
    try:
        response = urlopen(Request(url, body, headers), timeout=5)
    except HTTPError as exc:
        response = exc
    with response:
        return response.status, response.headers, response.read()


@contextmanager
def operator_server(runtime, data, record):
    with tempfile.TemporaryDirectory(prefix="spx-operator-") as temporary:
        directory = Path(temporary)
        storage = directory / "state"
        storage.mkdir()
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        host = f"127.0.0.1:{port}"
        env = {**os.environ, "SPX_DATA_DIR": str(storage)}
        env.pop("SPX_ADMIN_TOKEN", None)
        if runtime == "python":
            LevelStore(storage).import_observations([record])
            fixture = directory / "market.json"
            fixture.write_text(json.dumps(data), encoding="utf-8")
            script = (
                "import json,sys; from pathlib import Path; import server; "
                "market=json.loads(Path(sys.argv[1]).read_text()); server.engine.fetch_all=lambda:(market,[]); "
                "sys.argv=sys.argv[2:]; server.main()"
            )
            command = [sys.executable, "-c", script, str(fixture),
                       "server.py", "--host", "127.0.0.1", "--port", str(port), "--no-scheduler"]
            cwd = WEBAPP
        else:
            cwd = directory / "webapp"
            shutil.copytree(WEBAPP, cwd, ignore=shutil.ignore_patterns("config.php", "data", "__pycache__", "vendor"))
            (cwd / "config.php").write_text("<?php define('DATA_DIR', __DIR__ . '/../state');", encoding="utf-8")
            for name, payload in (
                ("market_cache", {"at": int(time.time()), "key": ["yahoo", None], "result": [data, []]}),
                ("state", {"level_history": [record]}),
            ):
                (storage / f"{name}.json.php").write_text("<?php exit; ?>\n" + json.dumps(payload), encoding="utf-8")
            command = [PHP, "-S", host, "-t", str(cwd)]
        base = f"http://{host}/api.php"
        with (directory / "server.log").open("w+") as log:
            process = subprocess.Popen(command, cwd=cwd, env=env, stdout=log, stderr=log)
            try:
                healthy = False
                for _ in range(80):
                    if process.poll() is not None:
                        break
                    try:
                        if request(base, "health")[0] == 200:
                            healthy = True
                            break
                    except URLError:
                        time.sleep(.05)
                if not healthy:
                    log.seek(0)
                    raise AssertionError(f"{runtime} server never became healthy:\n{log.read()}")
                yield base
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


class OperatorTests(unittest.TestCase):
    def test_http_operator_flow_on_available_runtimes(self):
        now = datetime.now(ET)
        today = now.date().isoformat()
        previous = now - timedelta(days=1)
        day = previous.date().isoformat()
        record = {"date": day, "at": previous.isoformat(timespec="seconds"), "level": 2, "action": "wait",
                  "provider": "Yahoo Finance", "positive": [], "negative": []}
        data = {"spx": {"symbol": "^GSPC", "source": "Yahoo Finance",
                        "bars": [{"date": day, "open": 101, "high": 105, "low": 99, "close": 102, "volume": 25}]}}
        for runtime in ("python", "php") if PHP else ("python",):
            with self.subTest(runtime=runtime), operator_server(runtime, data, record) as base:
                status, _, raw = request(base, "data", kind="raw", days=2)
                self.assertEqual(status, 200, raw)
                self.assertEqual(json.loads(raw)["data"]["raw"][0]["close"], 102)
                self.assertEqual(request(base, "auth")[0], 200)
                self.assertEqual(request(base, "settings", body={"api_access": "admin"})[0], 400)
                outcome = {"admin_username": USERNAME, "admin_password": PASSWORD,
                           "api_access": "admin", "auto_check": False}
                status, _, body = request(base, "settings", body=outcome)
                self.assertEqual(status, 200, body)
                saved = json.loads(body)["settings"]
                self.assertTrue(saved["admin_account"])
                self.assertNotIn("admin_password_hash", saved)
                self.assertNotIn(PASSWORD.encode(), body)
                for action in ("auth", "settings", "status", "events", "ai_log", "data", "backup"):
                    self.assertEqual(request(base, action)[0], 401, action)
                self.assertEqual(request(base, "auth", auth=BASIC)[0], 200)
                self.assertIn("Basic", request(base, "data")[1]["WWW-Authenticate"])
                callback = "https://127.0.0.1/oauth/callback"
                start = {"client_id": "test_app", "client_secret": "test_secret",
                         "redirect_uri": callback, "symbols": {"spx": "$SPX"}}
                status, _, body = request(base, "schwab_begin", auth=BASIC, body=start)
                self.assertEqual(status, 200, body)
                self.assertTrue(json.loads(body)["authorization_url"].startswith("https://api.schwabapi.com/v1/oauth/authorize?"))
                self.assertNotIn(start["client_secret"].encode(), body)
                status, _, _ = request(base, "schwab_complete", auth=BASIC,
                                       body={"callback_url": callback + "?code=fake&state=wrong"})
                self.assertEqual(status, 400)
                status, _, body = request(base, "data", auth=BASIC, kind="levels", days=2)
                self.assertEqual(status, 200, body)
                self.assertEqual(json.loads(body)["data"]["levels"][0]["provenance"], "recorded")

                for file_format in ("csv", "zip", "tar.gz"):
                    status, headers, content = request(base, "backup", auth=BASIC, kind="both",
                                                       start=day, end=day, format=file_format)
                    self.assertEqual(status, 200, content[:200])
                    self.assertIn(f".{file_format}", headers["Content-Disposition"])
                    if file_format == "csv":
                        rows = list(csv.DictReader(io.StringIO(content.decode())))
                        self.assertEqual({row["record_type"] for row in rows}, {"raw", "level"})
                        self.assertEqual(rows[-1]["provenance"], "recorded")
                    else:
                        stream = io.BytesIO(content)
                        if file_format == "zip":
                            with zipfile.ZipFile(stream) as archive:
                                self.assertIsNone(archive.testzip())
                                manifest = archive.read("manifest.json")
                        else:
                            with tarfile.open(fileobj=stream, mode="r:gz") as archive:
                                manifest = archive.extractfile("manifest.json").read()
                        self.assertEqual(json.loads(manifest)["coverage"]["levels"]["rows"], 1)
                self.assertEqual(request(base, "data", auth=BASIC, start=day, end=today, days=2)[0], 400)
                self.assertEqual(request(base, "data", auth=BASIC, days=366)[0], 400)
                status, _, body = request(base, "settings", auth=BASIC,
                                          body={"remove_admin": True, "api_access": "open", "history_retention_days": 1})
                self.assertEqual(status, 200, body)
                self.assertFalse(json.loads(body)["settings"]["admin_account"])
                status, _, body = request(base, "data", kind="levels", days=2)
                self.assertEqual(status, 200, body)
                self.assertEqual(json.loads(body)["data"]["levels"], [])

    def test_scheduled_update_runs_once_per_eastern_day(self):
        settings = {"auto_check": False, "auto_update": True, "update_time": "03:30"}
        now = datetime(2026, 11, 1, 3, 30, tzinfo=ET)
        state = {}

        def save(name, value):
            state[name] = value

        release = {"can_apply": True, "available": True, "error": None}
        with patch.object(updater, "status", return_value=release), patch.object(updater, "apply", return_value={"updated": True}) as apply:
            self.assertIsNone(updater.run_scheduled(now - timedelta(minutes=1), settings, state.get, save))
            self.assertEqual(updater.run_scheduled(now, settings, state.get, save), {"updated": True})
            self.assertIsNone(updater.run_scheduled(now + timedelta(hours=1), settings, state.get, save))
            self.assertEqual(updater.run_scheduled(now + timedelta(days=1), settings, state.get, save), {"updated": True})
            self.assertEqual(apply.call_count, 2)

        with patch.object(updater, "check", return_value={**release, "available": False, "latest": {"tag": "v1.2.0"}, "current": "1.2.0"}):
            self.assertFalse(updater.apply()["updated"])
        if PHP:
            script = (
                "require $argv[1]; $settings=['auto_update'=>true,'update_time'=>'03:30']; "
                "$day=new DateTimeImmutable('2026-11-01T03:30:00-05:00'); "
                "echo json_encode([spx_update_due($day->modify('-1 minute'),$settings,null),"
                "spx_update_due($day,$settings,null),spx_update_due($day,$settings,'2026-11-01')]);"
            )
            result = subprocess.check_output([PHP, "-r", script, str(WEBAPP / "lib" / "update.php")])
            self.assertEqual(json.loads(result), [False, True, False])


if __name__ == "__main__":
    unittest.main(verbosity=2)
