#!/usr/bin/env python3
"""Local web dashboard for the SPX bottom-detection monitor.

    python3 webapp/server.py            # http://127.0.0.1:8787
    python3 webapp/server.py --host 0.0.0.0 --port 8787   # LAN; set SPX_ADMIN_TOKEN first

Serves index.html and a small JSON API at /api.php?action=... (same URL shape
as the PHP backend, so one frontend works for both).
"""
from __future__ import annotations

import argparse
import hmac
import json
import math
import os
import sys
import threading
import time
import traceback
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import engine  # noqa: E402
import ai  # noqa: E402
import updater  # noqa: E402

DATA = os.environ.get("SPX_DATA_DIR", os.path.join(os.path.dirname(HERE), "data"))  # outside webapp/ (web root for PHP)
os.makedirs(DATA, exist_ok=True)
LOCK = threading.RLock()
CACHE_SECONDS = 60
SECRET_FIELDS = ("api_key",)
DEFAULT_SETTINGS = {
    "provider": "", "api_key": "", "model": "", "base_url": "", "language": "zh",
    "ai_on_alert": False, "webhook_url": "", "auto_update": True, "zones": dict(engine.DEFAULT_ZONES),
}
_cache = {"at": 0.0, "snap": None}
PLACEHOLDER_TOKENS = {"change-me", "change-me-to-a-long-random-string", "changeme", "password"}
ADMIN_TOKEN = os.environ.get("SPX_ADMIN_TOKEN", "").strip()
if ADMIN_TOKEN.lower() in PLACEHOLDER_TOKENS:
    print("WARNING: SPX_ADMIN_TOKEN is a placeholder value — ignored (dashboard is read-only until you set a real one).")
    ADMIN_TOKEN = ""
    TOKEN_PLACEHOLDER = True
else:
    TOKEN_PLACEHOLDER = False
LOCAL_ONLY = True
PORT = 8787
LANGS = ("zh", "en")


def http_url(u: str) -> bool:
    return u == "" or u.startswith(("http://", "https://"))


# ------------------------------------------------------------------ storage

def _path(name):
    return os.path.join(DATA, name)


def load(name, default):
    try:
        with open(_path(name), encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save(name, obj):
    os.makedirs(DATA, mode=0o700, exist_ok=True)
    tmp = _path(name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, _path(name))


def settings():
    s = dict(DEFAULT_SETTINGS)
    s.update(load("settings.json", {}))
    z = dict(engine.DEFAULT_ZONES)
    z.update(s.get("zones") or {})
    s["zones"] = z
    return s


def public_settings():
    s = settings()
    for f in SECRET_FIELDS:
        v = s.get(f) or ""
        s[f] = ("•" * 8 + v[-4:]) if v else ""
    s["webhook_url"] = "(set)" if s.get("webhook_url") else ""
    return s


# ------------------------------------------------------------------ core

def snapshot(force=False):
    with LOCK:
        if not force and _cache["snap"] and time.time() - _cache["at"] < CACHE_SECONDS:
            return _cache["snap"]
    snap = engine.run(settings()["zones"])
    with LOCK:
        _cache.update(at=time.time(), snap=snap)
    return snap


def alert_text(snap, events, lang="zh"):
    if not snap.get("ok"):
        return "SPX monitor: data unavailable — " + "; ".join(snap.get("errors", []))
    ts, spx = snap["term_structure"], snap["spx"]
    lang = lang if lang in LANGS else "zh"
    f = lambda x, n=2: "—" if x is None else f"{x:,.{n}f}"  # noqa: E731
    lines = [
        f"【{snap['level_text'][lang]}】",
        f"Action: {snap['action_text'][lang]}",
        "Trigger: " + " | ".join(e[lang] for e in events),
        f"SPX {f(spx['latest'])} ({f(spx['chg_pct'])}%) · R {f(ts['r'], 3)} · Spread {f(ts['spread'])} · "
        + (f"倒挂 {ts['inversion_streak']} 日" if lang == "zh" else f"inversion {ts['inversion_streak']}d"),
    ]
    if snap.get("vvix"):
        lines.append(f"VVIX {f(snap['vvix']['latest'])} ({f(snap['vvix']['chg_pct'])}%, 3d {f(snap['vvix']['trend3_pct'])}%)")
    if snap.get("dxy"):
        d = snap["dxy"]
        lines.append(f"DXY {f(d['latest'], 3)} ({f(d['chg_pct'])}%, 3d {f(d['trend3_pct'])}%, 5d {f(d['trend5_pct'])}%)")
    lines.append(f"{snap['confirmation']} · {snap['generated_at']} ET · Yahoo Finance")
    return "\n".join(lines)


def notify(text) -> bool:
    """Send to the webhook. True when delivered or when no webhook is configured."""
    url = settings().get("webhook_url")
    if not url:
        return True
    if not http_url(url):
        print("webhook skipped: only http(s) URLs are allowed", file=sys.stderr)
        return False
    body = json.dumps({"text": text, "content": text[:1900]}).encode()
    req = urllib.request.Request(url, data=body, method="POST", headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=15).read()
        return True
    except Exception as e:
        print("webhook failed:", e, file=sys.stderr)
        return False


def run_ai(snap, events):
    cfg = settings()
    entry = {"at": datetime.now(engine.ET).isoformat(timespec="seconds"), "provider": cfg.get("provider"),
             "model": cfg.get("model") or ai.DEFAULT_MODELS.get(cfg.get("provider") or "", ""), "level": snap.get("level")}
    try:
        entry["text"] = ai.analyze(cfg, snap, events)
    except Exception as e:
        entry["error"] = str(e)
    with LOCK:
        log = load("ai_log.json", [])
        log.append(entry)
        save("ai_log.json", log[-30:])
    return entry


def scan(reason="manual"):
    """Scheduled/manual scan: compute, detect new events, dedupe, notify."""
    snap = snapshot(force=True)
    with LOCK:
        state = load("state.json", {})
        if not isinstance(state, dict):
            state = {}
        for k, v in (("last", None), ("sent", []), ("events", []), ("pending", [])):
            state.setdefault(k, v)
        new = [e for e in engine.detect_events(state.get("last"), snap) if e["key"] not in state["sent"]]
        if snap.get("ok"):
            state["last"] = {k: snap[k] for k in ("ok", "level", "action", "term_structure", "generated_at", "confirmation")}
        state["sent"] = (state["sent"] + [e["key"] for e in new])[-500:]
        for e in new:
            e["level"] = snap.get("level")
            e["reason"] = reason
        state["events"] = (state["events"] + new)[-200:]
        state["last_scan"] = {"at": snap["generated_at"], "reason": reason, "new_events": len(new)}
        to_send = (state["pending"] + new)[-50:]   # undelivered alerts are retried on the next scan
        save("state.json", state)
    result = {"snapshot": snap, "new_events": new}
    if to_send and snap.get("ok"):   # on a data outage keep alerts queued instead of sending "unavailable"
        cfg = settings()
        text = alert_text(snap, to_send, cfg.get("language", "zh"))
        if new and cfg.get("ai_on_alert") and cfg.get("provider"):
            entry = run_ai(snap, state["events"])
            result["ai"] = entry
            if entry.get("text"):
                text += "\n\n" + entry["text"]
        delivered = notify(text)
        with LOCK:
            st = load("state.json", {})
            st["pending"] = [] if delivered else to_send
            save("state.json", st)
        result["delivered"] = delivered
    return result


def scheduler():
    """Hourly 10:00–16:00 ET scans + 17:00 ET closing verification on trading days."""
    done = set()
    while True:
        try:
            now = datetime.now(engine.ET)
            if engine.is_trading_day(now.date()) and now.minute < 5 and 10 <= now.hour <= 17:
                slot = now.strftime("%Y-%m-%d %H")
                if slot not in done:
                    res = scan("scheduled-close" if now.hour == 17 else "scheduled")
                    if res["snapshot"].get("ok"):   # data failure → retried every 20 s inside the 5-min window
                        done.add(slot)
                    print(f"[{now:%H:%M}] scheduled scan: ok={res['snapshot'].get('ok')}", flush=True)
        except Exception:
            traceback.print_exc()
        time.sleep(20)


def auto_updater():
    """Every 30 min: if a newer GitHub release exists and auto-update is on, install it and restart.
    Never inside the first minutes of an hour (scheduled scans run then)."""
    time.sleep(90)
    while True:
        try:
            now = datetime.now(engine.ET)
            if settings().get("auto_update") and now.minute >= 8:
                info = updater.check()
                if info.get("available") and info.get("can_apply"):
                    res = updater.apply()
                    print(f"auto-update: {res}", flush=True)
                    if res.get("updated"):
                        updater.restart_soon(2)
                        return
        except Exception:
            traceback.print_exc()
        time.sleep(1800)


# ------------------------------------------------------------------ http

class Handler(BaseHTTPRequestHandler):
    server_version = "SPXMonitor/" + updater.current_version()

    def log_message(self, fmt, *args):
        if "/api.php" not in (args[0] if args else ""):
            super().log_message(fmt, *args)

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if not isinstance(body, (bytes, bytearray)):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self):
        if self.headers.get("X-Requested-With") != "spx-monitor":
            return False, "missing X-Requested-With header"
        if ADMIN_TOKEN:
            if not hmac.compare_digest(self.headers.get("X-Admin-Token", "").encode(), ADMIN_TOKEN.encode()):
                return False, "admin token required"
            return True, ""
        if not LOCAL_ONLY:
            return False, "server is exposed on the network: set SPX_ADMIN_TOKEN to enable changes"
        # No token: only a genuine local browser may change things. Requests relayed by a reverse
        # proxy / tunnel, or arriving under a foreign Host name (DNS rebinding), are refused.
        if any(self.headers.get(h) for h in ("X-Forwarded-For", "Forwarded", "X-Real-IP")):
            return False, "request came through a proxy/tunnel: set SPX_ADMIN_TOKEN to enable changes"
        host = (self.headers.get("Host") or "").lower()
        allowed = {f"127.0.0.1:{PORT}", f"localhost:{PORT}", f"[::1]:{PORT}"}
        if PORT == 80:
            allowed |= {"127.0.0.1", "localhost", "[::1]"}
        if host not in allowed:
            return False, "unexpected Host header: open the dashboard via http://127.0.0.1 or set SPX_ADMIN_TOKEN"
        return True, ""

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        if u.path != "/api.php":
            return self._send(404, {"error": "not found"})
        action = parse_qs(u.query).get("action", ["status"])[0]
        try:
            if action == "status":
                snap = snapshot()
                state = load("state.json", {})
                return self._send(200, {"snapshot": snap, "last_scan": state.get("last_scan"),
                                        "backend": "python", "version": updater.current_version(), "admin_required": bool(ADMIN_TOKEN) or not LOCAL_ONLY,
                                        "pending_alerts": len(state.get("pending") or [])})
            if action == "events":
                return self._send(200, {"events": load("state.json", {}).get("events", [])[::-1]})
            if action == "settings":
                return self._send(200, {"settings": public_settings(), "default_models": ai.DEFAULT_MODELS})
            if action == "ai_log":
                return self._send(200, {"log": load("ai_log.json", [])[::-1]})
            if action == "health":
                return self._send(200, {"ok": True, "version": updater.current_version()})
            if action == "version":
                return self._send(200, updater.check(force=parse_qs(u.query).get("refresh") == ["1"]))
        except Exception as e:
            traceback.print_exc()
            return self._send(500, {"error": str(e)})
        return self._send(404, {"error": "unknown action"})

    def do_POST(self):
        u = urlparse(self.path)
        if u.path != "/api.php":
            return self._send(404, {"error": "not found"})
        ok, why = self._authorized()
        if not ok:
            return self._send(401, {"error": why})
        action = parse_qs(u.query).get("action", [""])[0]
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self._send(400, {"error": "bad Content-Length"})
        if n < 0 or n > 1_000_000:
            return self._send(413, {"error": "bad size"})
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return self._send(400, {"error": "bad json"})
        try:
            if action == "settings":
                with LOCK:
                    cur = settings()
                    old_target = (cur.get("provider"), cur.get("base_url"))
                    for k in ("provider", "model", "base_url", "language", "webhook_url"):
                        if k in body and isinstance(body[k], str) and body[k] != "(set)":
                            cur[k] = body[k].strip()
                    if cur["provider"] not in ("", *ai.DEFAULT_MODELS):
                        return self._send(400, {"error": "unknown provider"})
                    if cur["language"] not in LANGS:
                        cur["language"] = "zh"
                    if not http_url(cur["base_url"]) or not http_url(cur["webhook_url"]):
                        return self._send(400, {"error": "Base URL / webhook must start with http:// or https://"})
                    new_key = body.get("api_key") if isinstance(body.get("api_key"), str) else None
                    if new_key is not None and not new_key.startswith("•"):
                        cur["api_key"] = new_key.strip()
                    elif (cur["provider"], cur["base_url"]) != old_target:
                        # never send a stored key to a different provider/endpoint than it was entered for
                        cur["api_key"] = ""
                    for flag in ("ai_on_alert", "auto_update"):
                        if flag in body:
                            cur[flag] = bool(body[flag])
                    if isinstance(body.get("zones"), dict):
                        for k, v in body["zones"].items():
                            if k in engine.DEFAULT_ZONES and k != "reference_date":
                                try:
                                    fv = float(v)
                                except (TypeError, ValueError):
                                    continue
                                if math.isfinite(fv) and fv > 0:
                                    cur["zones"][k] = fv
                            elif k == "reference_date" and isinstance(v, str):
                                cur["zones"][k] = v[:10]
                    save("settings.json", cur)
                    _cache["at"] = 0
                return self._send(200, {"settings": public_settings()})
            if action == "scan":
                return self._send(200, scan("manual"))
            if action == "ai":
                snap = snapshot()
                return self._send(200, run_ai(snap, load("state.json", {}).get("events", [])))
            if action == "update":
                res = updater.apply()
                if res.get("updated"):
                    updater.restart_soon(1)
                    res["restarting"] = True
                return self._send(200, res)
            if action == "test_webhook":
                ok = notify("SPX monitor: webhook test ✅")
                return self._send(200 if ok else 502, {"ok": ok} if ok else {"error": "webhook delivery failed"})
        except Exception as e:
            traceback.print_exc()
            return self._send(500, {"error": str(e)})
        return self._send(404, {"error": "unknown action"})


def main():
    global LOCAL_ONLY, PORT
    for stream in (sys.stdout, sys.stderr):   # Windows consoles/logs may not be UTF-8
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="SPX bottom monitor dashboard")
    ap.add_argument("--host", default=os.environ.get("SPX_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("SPX_PORT", "8787")))
    ap.add_argument("--no-scheduler", action="store_true")
    a = ap.parse_args()
    LOCAL_ONLY = a.host in ("127.0.0.1", "localhost", "::1")
    PORT = a.port
    if not LOCAL_ONLY and not ADMIN_TOKEN:
        print("WARNING: listening on the network without SPX_ADMIN_TOKEN — dashboard is read-only for everyone.")
    if not a.no_scheduler:
        threading.Thread(target=scheduler, daemon=True).start()
        if updater.install_kind() != "docker":
            threading.Thread(target=auto_updater, daemon=True).start()
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print(f"SPX monitor v{updater.current_version()} running → http://{'127.0.0.1' if a.host in ('0.0.0.0', '::') else a.host}:{a.port}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
