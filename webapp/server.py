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
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import engine  # noqa: E402
import ai  # noqa: E402
import updater  # noqa: E402
import admin  # noqa: E402
import backup  # noqa: E402
import schwab  # noqa: E402
from level_store import LevelStore  # noqa: E402

DATA = os.environ.get("SPX_DATA_DIR", os.path.join(os.path.dirname(HERE), "data"))  # outside webapp/ (web root for PHP)
os.makedirs(DATA, exist_ok=True)
LOCK = threading.RLock()
MARKET_LOCK = threading.Lock()
CACHE_SECONDS = 60
DEFAULT_HISTORY_RETENTION_DAYS = 180
SECRET_FIELDS = ("api_key",)
DEFAULT_SETTINGS = {
    "provider": "", "api_key": "", "model": "", "base_url": "", "language": "zh",
    "ai_on_alert": False, "webhook_url": "", "zones": dict(engine.DEFAULT_ZONES),
    **updater.UPDATE_DEFAULTS,
    "history_retention_days": DEFAULT_HISTORY_RETENTION_DAYS,
    "api_access": "open", "admin_username": "", "admin_password_hash": "",
    "market_provider": "yahoo",
}
_cache = {"at": 0.0, "snap": None}
_market_cache = {"at": 0.0, "key": None, "result": None}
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


def valid_history_retention(days):
    return type(days) is int and 1 <= days <= 365


def settings():
    s = dict(DEFAULT_SETTINGS)
    s.update(load("settings.json", {}))
    z = dict(engine.DEFAULT_ZONES)
    z.update(s.get("zones") or {})
    s["zones"] = z
    if not valid_history_retention(s["history_retention_days"]):
        s["history_retention_days"] = DEFAULT_HISTORY_RETENTION_DAYS
    return s


def public_settings():
    s = settings()
    s["admin_account"] = admin.has_admin_account(s)
    s.pop("admin_password_hash", None)
    configured = load("schwab.json", {})
    s["schwab"] = {"client_id": configured.get("client_id", ""), "redirect_uri": configured.get("redirect_uri", ""),
                   "symbols": configured.get("symbols", schwab.DEFAULT_SYMBOLS), "connected": bool(configured.get("tokens"))}
    for f in SECRET_FIELDS:
        v = s.get(f) or ""
        s[f] = ("•" * 8 + v[-4:]) if v else ""
    s["webhook_url"] = "(set)" if s.get("webhook_url") else ""
    return s


def history_cutoff(days, now):
    return (now.date() - timedelta(days=days - 1)).isoformat()


def level_history(days, now):
    cutoff = history_cutoff(days, now)
    result = {"retention_days": days, "cutoff": cutoff, "observations": []}
    try:
        store = LevelStore(DATA)
        result["storage"] = store.backend
        result["observations"] = store.read(cutoff, now.date().isoformat())
    except Exception as exc:
        print(f"Level history read failed ({type(exc).__name__})", file=sys.stderr)
        result["error"] = "unavailable"
    return result


def retain_level_history(days, now, observation=None):
    try:
        LevelStore(DATA).retain(history_cutoff(days, now), observation)
        return True
    except Exception as exc:
        print(f"Level history write failed ({type(exc).__name__})", file=sys.stderr)
        return False


def history_time(value):
    try:
        at = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return at.astimezone(engine.ET) if at.tzinfo is not None else None


def quote_sources(snap):
    sources = {quote["source"] for quote in snap.get("quotes", {}).values() if quote and quote.get("source")}
    return " + ".join(sorted(sources)) or "Yahoo Finance"


def level_observation(snap, now):
    level, action = snap.get("level"), snap.get("action")
    if not snap.get("ok") or type(level) is not int or level not in (1, 2, 3) or action not in ("add", "wait", "suspend"):
        return
    at = history_time(snap.get("generated_at"))
    date = now.date().isoformat()
    ts = snap["term_structure"]
    if not at or at > now or at.date() != now.date() or not engine.is_trading_day(now.date()) or ts["r_date"] != date:
        return
    for symbol in ("spx", "vix", "vix3m", "vvix"):
        quote = snap["quotes"].get(symbol) or {}
        quote_at = history_time(quote.get("quote_time"))
        if not quote_at or quote_at.date() != now.date() or quote_at > at or quote.get("last_bar_date") != date:
            return
    row = {"date": date, "at": snap["generated_at"], "level": level, "action": action,
           "zone": snap["spx"]["zone"], "r": ts["r"],
           "provider": quote_sources(snap)}
    for key in ("positive", "negative"):
        row[key] = [{k: signal[k] for k in ("key", "zh", "en")}
                    for signal in snap["signals"][key] if signal["on"]]
    return row


# ------------------------------------------------------------------ core

def market_data(force=False):
    with MARKET_LOCK:
        provider = settings().get("market_provider", "yahoo")
        connected = load("schwab.json", {}) if provider == "schwab" else {}
        key = (provider, connected.get("generation"))
        if not force and _market_cache["key"] == key and time.time() - _market_cache["at"] < CACHE_SECONDS:
            return _market_cache["result"]
        errors = []
        if provider == "schwab":
            with LOCK:
                connected = load("schwab.json", {})
                tokens = connected.get("tokens") or {}
                if tokens and tokens["expires_at"] <= time.time() + 60:
                    try:
                        tokens = schwab.refresh_tokens(connected["client_id"], connected["client_secret"], tokens)
                        connected["tokens"] = tokens
                        save("schwab.json", connected)
                    except (schwab.SchwabError, ValueError):
                        tokens = {}
                if not tokens:
                    errors.append("Charles Schwab: sign in again to sync; using Yahoo Finance where available.")
            data = {}
            for series, yahoo_symbol in engine.SYMBOLS.items():
                symbol = connected.get("symbols", {}).get(series)
                if tokens and symbol:
                    try:
                        result = schwab.fetch_series(symbol, tokens["access_token"])
                        if result["bars"]:
                            data[series] = result
                            continue
                    except (schwab.SchwabError, ValueError):
                        pass
                    errors.append(f"{series}: Schwab history unavailable; trying Yahoo Finance.")
                try:
                    data[series] = engine.fetch_series(yahoo_symbol)
                    data[series]["source"] = "Yahoo Finance (fallback)"
                except Exception:
                    data[series] = None
                    errors.append(f"{series}: Yahoo Finance fallback unavailable.")
        else:
            data, errors = engine.fetch_all()
        _market_cache.update(at=time.time(), key=key, result=(data, errors))
        return data, errors


def snapshot(force=False):
    with LOCK:
        if not force and _cache["snap"] and time.time() - _cache["at"] < CACHE_SECONDS:
            return _cache["snap"]
    data, errors = market_data(force)
    zones = settings()["zones"]
    now = datetime.now(engine.ET)
    snap = engine.evaluate(data, errors, zones, now)
    snap["chart"] = engine.build_chart(data, zones, now)
    with LOCK:
        _cache.update(at=time.time(), snap=snap)
    return snap


def data_export(query, *, download):
    now = datetime.now(engine.ET)
    options = backup.backup_options({key: values[0] for key, values in query.items()}, now.date())
    needs_levels = options["kind"] in ("levels", "both")
    raw, errors = market_data()
    current = settings()
    chart = engine.build_chart(raw, current["zones"], now) if needs_levels else {}
    history = level_history(current["history_retention_days"], now) if needs_levels else {}
    if history.get("error"):
        errors = [*errors, "Recorded history unavailable"]
    observations = history.get("observations", [])
    if download:
        return backup.build_backup(options, raw, chart, observations, errors)
    result = {}
    provider = chart.get("source", "Yahoo Finance")
    if options["kind"] in ("raw", "both"):
        result["raw"] = backup._raw_rows(raw, options, provider)
    if needs_levels:
        result["levels"] = backup._level_rows(chart, observations, options, provider)
    return {"range": {"start": options["start"], "end": options["end"], "timezone": "America/New_York"},
            "data": result, "issue_count": len(errors)}


def schwab_login(action, body):
    with LOCK:
        if action == "schwab_begin":
            client_id = body.get("client_id")
            current = load("schwab.json", {})
            client_secret = body.get("client_secret") or (current.get("client_secret") if client_id == current.get("client_id") else None)
            redirect_uri = body.get("redirect_uri")
            symbols = schwab.validate_configuration(client_id, client_secret, redirect_uri, body.get("symbols"))
            pending = schwab.begin_auth(client_id, redirect_uri)
            save("schwab-pending.json", {"pending": pending, "client_id": client_id,
                 "client_secret": client_secret, "redirect_uri": redirect_uri, "symbols": symbols})
            return {"authorization_url": pending["authorization_url"]}
        current = settings()
        if action == "schwab_complete":
            config = load("schwab-pending.json", {})
            if not config:
                raise ValueError("Start Schwab sign-in first")
            pending = config.pop("pending")
            config["tokens"] = schwab.exchange_callback(
                config["client_id"], config["client_secret"], config["redirect_uri"], pending, body.get("callback_url"))
            config["generation"] = pending["state"]
            save("schwab.json", config)
            current["market_provider"] = "schwab"
        else:
            save("schwab.json", {})
            current["market_provider"] = "yahoo"
        save("schwab-pending.json", {})
        save("settings.json", current)
        _cache["at"] = 0
        _market_cache["at"] = 0
        return {"settings": public_settings()}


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
    lines.append(f"{snap['confirmation']} · {snap['generated_at']} ET · {quote_sources(snap)}")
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
        now = datetime.now(engine.ET)
        observation = level_observation(snap, now)
        history_saved = retain_level_history(settings()["history_retention_days"], now, observation)
    result = {"snapshot": snap, "new_events": new}
    if not history_saved:
        result["level_history_error"] = "unavailable"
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
    """Apply one attempted scheduled update per Eastern calendar day."""
    while True:
        try:
            result = updater.run_scheduled(datetime.now(engine.ET), settings(), load, save)
            if result and result.get("updated"):
                updater.restart_soon(2)
                return
        except Exception:
            traceback.print_exc()
        time.sleep(30)


# ------------------------------------------------------------------ http

class Handler(BaseHTTPRequestHandler):
    server_version = "SPXMonitor/" + updater.current_version()

    def log_message(self, fmt, *args):
        if "/api.php" not in (args[0] if args else ""):
            super().log_message(fmt, *args)

    def _send(self, code, body, ctype="application/json; charset=utf-8", headers=None):
        if not isinstance(body, (bytes, bytearray)):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self, *, csrf=False, credential_only=False):
        if csrf and self.headers.get("X-Requested-With") != "spx-monitor":
            return False, "missing X-Requested-With header"
        if ADMIN_TOKEN and hmac.compare_digest(self.headers.get("X-Admin-Token", "").encode(), ADMIN_TOKEN.encode()):
            return True, ""
        current = settings()
        if admin.has_admin_account(current):
            credentials = admin.basic_credentials(self.headers.get("Authorization"))
            if credentials and admin.account_matches(current, *credentials):
                return True, ""
        if ADMIN_TOKEN or admin.has_admin_account(current) or credential_only:
            return False, "administrator sign-in required"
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

    def _auth_error(self, why, *, basic=False):
        challenge = {"WWW-Authenticate": 'Basic realm="SPX Monitor", charset="UTF-8"'} if basic else None
        return self._send(401, {"error": why}, headers=challenge)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        assets = {"/spx-chart.css": "text/css", "/spx-chart.js": "text/javascript",
                  "/API-FAQ.md": "text/plain", "/AI-SETUP.md": "text/plain"}
        if u.path in assets:
            with open(os.path.join(HERE, u.path[1:]), "rb") as f:
                return self._send(200, f.read(), assets[u.path] + "; charset=utf-8")
        if u.path != "/api.php":
            return self._send(404, {"error": "not found"})
        query = parse_qs(u.query, keep_blank_values=True)
        action = query.get("action", ["status"])[0]
        try:
            current = settings()
            if current["api_access"] == "admin" and action in ("status", "events", "ai_log", "data"):
                ok, why = self._authorized(credential_only=True)
                if not ok:
                    return self._auth_error(why, basic=action == "data")
            if action == "settings" and (ADMIN_TOKEN or admin.has_admin_account(current)):
                ok, why = self._authorized(credential_only=True)
                if not ok:
                    return self._auth_error(why)
            if action in ("auth", "backup"):
                ok, why = self._authorized()
                if not ok:
                    return self._auth_error(why)
            if action == "auth":
                return self._send(200, {"authorized": True})
            if action in ("data", "backup"):
                try:
                    result = data_export(query, download=action == "backup")
                except ValueError as exc:
                    return self._send(400, {"error": str(exc)})
                if action == "data":
                    return self._send(200, result)
                filename, mime, content = result
                return self._send(200, content, mime, {"Content-Disposition": f'attachment; filename="{filename}"'})
            if action == "status":
                snap = snapshot()
                state = load("state.json", {})
                return self._send(200, {"snapshot": snap, "last_scan": state.get("last_scan"),
                                        "backend": "python", "version": updater.current_version(),
                                        "admin_required": bool(ADMIN_TOKEN) or admin.has_admin_account(current) or not LOCAL_ONLY,
                                        "pending_alerts": len(state.get("pending") or []),
                                        "level_history": level_history(settings()["history_retention_days"], datetime.now(engine.ET))})
            if action == "events":
                return self._send(200, {"events": load("state.json", {}).get("events", [])[::-1]})
            if action == "settings":
                return self._send(200, {"settings": public_settings(), "default_models": ai.DEFAULT_MODELS})
            if action == "ai_log":
                return self._send(200, {"log": load("ai_log.json", [])[::-1]})
            if action == "health":
                return self._send(200, {"ok": True, "version": updater.current_version()})
            if action == "version":
                return self._send(200, updater.status(current["auto_check"], force=query.get("refresh") == ["1"]))
        except Exception as e:
            traceback.print_exc()
            return self._send(500, {"error": str(e)})
        return self._send(404, {"error": "unknown action"})

    def do_POST(self):
        u = urlparse(self.path)
        if u.path != "/api.php":
            return self._send(404, {"error": "not found"})
        ok, why = self._authorized(csrf=True)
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
        if not isinstance(body, dict):
            return self._send(400, {"error": "bad json"})
        try:
            if action == "settings":
                with LOCK:
                    previous = settings()
                    try:
                        cur = admin.admin_config(previous, body, bool(ADMIN_TOKEN))
                        cur = updater.update_settings(cur, body)
                    except ValueError as exc:
                        return self._send(400, {"error": str(exc)})
                    cur["zones"] = dict(previous["zones"])
                    if "market_provider" in body:
                        provider = body["market_provider"]
                        if provider not in ("yahoo", "schwab") or (provider == "schwab" and not load("schwab.json", {}).get("tokens")):
                            return self._send(400, {"error": "Connect Schwab before selecting it as the source."})
                        cur["market_provider"] = provider
                    if "history_retention_days" in body:
                        days = body["history_retention_days"]
                        if not valid_history_retention(days):
                            return self._send(400, {"error": "history_retention_days must be an integer from 1 to 365"})
                        cur["history_retention_days"] = days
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
                    if "ai_on_alert" in body:
                        cur["ai_on_alert"] = bool(body["ai_on_alert"])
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
                    days = cur["history_retention_days"]
                    if days != previous["history_retention_days"] and not retain_level_history(days, datetime.now(engine.ET)):
                        save("settings.json", previous)
                        return self._send(503, {"error": "Level history storage is unavailable. Settings were kept."})
                    _cache["at"] = 0
                return self._send(200, {"settings": public_settings()})
            if action in ("schwab_begin", "schwab_complete", "schwab_disconnect"):
                try:
                    return self._send(200, schwab_login(action, body))
                except ValueError as exc:
                    return self._send(400, {"error": str(exc)})
                except schwab.SchwabError as exc:
                    return self._send(502, {"error": str(exc)})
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
