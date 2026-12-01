"""Customer-authorized Schwab market data. No accounts or trading endpoints."""

from __future__ import annotations

import base64
import hmac
import json
import math
import re
import secrets
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import parse_qsl, urlencode, urlsplit
from zoneinfo import ZoneInfo


ORIGIN = "https://api.schwabapi.com"
AUTHORIZE = ORIGIN + "/v1/oauth/authorize"
TOKEN = ORIGIN + "/v1/oauth/token"
PRICE_HISTORY = ORIGIN + "/marketdata/v1/pricehistory"
QUOTES = ORIGIN + "/marketdata/v1/quotes"
SOURCE = "Charles Schwab"
DEFAULT_SYMBOLS = {"spx": "$SPX", "vix": "$VIX", "vix3m": "", "vvix": "", "dxy": ""}
ET = ZoneInfo("America/New_York")
MAX_RESPONSE_BYTES = 4 * 1024 * 1024


class SchwabError(RuntimeError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _request_json(url, headers, data=None):
    request = urllib.request.Request(url, data=data, headers={"Accept": "application/json", **headers})
    try:
        with urllib.request.build_opener(_NoRedirect()).open(request, timeout=12) as response:
            body = response.read(MAX_RESPONSE_BYTES + 1)
        if len(body) > MAX_RESPONSE_BYTES:
            raise SchwabError("Schwab response was too large")
        value = json.loads(body)
    except urllib.error.HTTPError as exc:
        status = exc.code
        exc.close()
        raise SchwabError(f"Schwab request failed (HTTP {status})") from None
    except (OSError, UnicodeError, ValueError):
        raise SchwabError("Schwab did not return a usable response") from None
    if not isinstance(value, dict):
        raise SchwabError("Schwab did not return a usable response")
    return value


def validate_configuration(client_id, client_secret, redirect_uri, symbols=None):
    if not isinstance(client_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", client_id):
        raise ValueError("Enter your Schwab app key")
    if not isinstance(client_secret, str) or not 1 <= len(client_secret) <= 256 or not client_secret.isascii() or not client_secret.isprintable():
        raise ValueError("Enter your Schwab app secret")
    _redirect_parts(redirect_uri)
    return normalize_symbols(symbols)


def _redirect_parts(uri):
    if not isinstance(uri, str) or not 1 <= len(uri) <= 255 or any(ord(ch) < 33 or ord(ch) >= 127 for ch in uri):
        raise ValueError("Enter the exact HTTPS callback URL registered with Schwab")
    try:
        parts = urlsplit(uri)
        port = parts.port
    except ValueError:
        raise ValueError("Enter the exact HTTPS callback URL registered with Schwab") from None
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None or parts.password is not None
            or port == 0 or "?" in uri or "#" in uri or "\\" in uri):
        raise ValueError("Use a registered HTTPS callback URL without credentials, query or fragment")
    return parts


def normalize_symbols(symbols=None):
    if symbols is None:
        return dict(DEFAULT_SYMBOLS)
    if not isinstance(symbols, dict) or set(symbols).difference(DEFAULT_SYMBOLS):
        raise ValueError("Invalid Schwab symbol mapping")
    result = dict(DEFAULT_SYMBOLS)
    for key, symbol in symbols.items():
        if not isinstance(symbol, str):
            raise ValueError("Enter a valid Schwab symbol, or leave it blank")
        symbol = symbol.strip().upper()
        if not re.fullmatch(r"[A-Z0-9.$/_-]{0,32}", symbol):
            raise ValueError("Enter a valid Schwab symbol, or leave it blank")
        result[key] = symbol
    return result


def begin_auth(client_id, redirect_uri, now=None):
    _redirect_parts(redirect_uri)
    if not isinstance(client_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", client_id):
        raise ValueError("Enter your Schwab app key")
    state = secrets.token_urlsafe(32)
    return {
        "authorization_url": AUTHORIZE + "?" + urlencode({
            "response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri, "state": state,
        }),
        "state": state, "expires_at": int(time.time() if now is None else now) + 600,
        "client_id": client_id, "redirect_uri": redirect_uri,
    }


def _callback_code(client_id, redirect_uri, pending, callback_url, now):
    expected = _redirect_parts(redirect_uri)
    if (not isinstance(pending, dict) or pending.get("client_id") != client_id or pending.get("redirect_uri") != redirect_uri
            or type(pending.get("expires_at")) is not int or pending["expires_at"] <= now):
        raise ValueError("Start a new Schwab login")
    if (not isinstance(callback_url, str) or not 1 <= len(callback_url) <= 4096
            or any(ord(ch) < 33 or ord(ch) >= 127 for ch in callback_url) or "\\" in callback_url):
        raise ValueError("Paste the full callback URL from the Schwab login")
    try:
        callback = urlsplit(callback_url)
        fields = parse_qsl(callback.query, keep_blank_values=True, max_num_fields=12)
    except ValueError:
        raise ValueError("Paste the full callback URL from the Schwab login") from None
    if (callback.scheme, callback.netloc, callback.path or "/") != (expected.scheme, expected.netloc, expected.path or "/") or "#" in callback_url:
        raise ValueError("The pasted URL does not match the registered callback")
    values = dict(fields)
    state = values.get("state", "")
    expected_state = pending.get("state")
    if len(values) != len(fields) or not state.isascii() or not isinstance(expected_state, str) or not hmac.compare_digest(state, expected_state):
        raise ValueError("The callback did not match this Schwab login")
    code = values.get("code", "")
    if "error" in values or not code or len(code) > 2048 or not code.isascii() or not code.isprintable():
        raise ValueError("Schwab did not authorize this login")
    return code


def _tokens(client_id, client_secret, fields, now, refresh_token=""):
    credential = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    response = _request_json(TOKEN, {
        "Authorization": "Basic " + credential, "Content-Type": "application/x-www-form-urlencoded",
    }, urlencode(fields).encode())
    access = response.get("access_token")
    refresh = response.get("refresh_token") or refresh_token
    lifetime = response.get("expires_in")
    if (not isinstance(access, str) or not access or not access.isascii() or not access.isprintable()
            or not isinstance(refresh, str) or not refresh or type(lifetime) is not int or lifetime <= 0):
        raise SchwabError("Schwab did not return usable access credentials")
    return {"access_token": access, "refresh_token": refresh, "expires_at": now + lifetime}


def exchange_callback(client_id, client_secret, redirect_uri, pending, callback_url, now=None):
    validate_configuration(client_id, client_secret, redirect_uri)
    now = int(time.time() if now is None else now)
    code = _callback_code(client_id, redirect_uri, pending, callback_url, now)
    return _tokens(client_id, client_secret, {
        "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
    }, now)


def refresh_tokens(client_id, client_secret, tokens, now=None):
    """Call under the application's token persistence lock to handle rotation."""
    refresh = tokens.get("refresh_token", "") if isinstance(tokens, dict) else ""
    if not refresh:
        raise SchwabError("Connect to Schwab to sync data")
    now = int(time.time() if now is None else now)
    return _tokens(client_id, client_secret, {"grant_type": "refresh_token", "refresh_token": refresh}, now, refresh)


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _market_time(value, now):
    if not _number(value) or value <= 0 or value > now.timestamp() * 1000:
        return None
    try:
        return datetime.fromtimestamp(value / 1000, ET)
    except (ValueError, OverflowError, OSError):
        return None


def _history(symbol, headers, now):
    payload = _request_json(PRICE_HISTORY + "?" + urlencode({
        "symbol": symbol, "periodType": "month", "period": 6, "frequencyType": "daily", "frequency": 1,
        "needExtendedHoursData": "false",
    }), headers)
    bars = {}
    for candle in payload.get("candles") or ():
        if not isinstance(candle, dict):
            continue
        at = _market_time(candle.get("datetime"), now)
        values = {key: candle.get(key) for key in ("open", "high", "low", "close")}
        if not at or not all(_number(value) for value in values.values()):
            continue
        if not values["low"] <= min(values["open"], values["close"]) <= max(values["open"], values["close"]) <= values["high"]:
            continue
        date = at.date().isoformat()
        bars[date] = {"date": date, **values}
    if not bars:
        raise SchwabError("Schwab did not return daily candles for this symbol")
    return [bars[date] for date in sorted(bars)]


def _quote(symbol, headers, now):
    try:
        payload = _request_json(QUOTES + "?" + urlencode({"symbols": symbol, "fields": "quote"}), headers)
    except SchwabError:
        return None, None
    entry = payload.get(symbol)
    quote = entry.get("quote") if isinstance(entry, dict) else None
    if not isinstance(quote, dict):
        return None, None
    price = quote.get("lastPrice")
    at = _market_time(quote.get("tradeTime") or quote.get("quoteTime"), now)
    return (price, at.isoformat()) if _number(price) and at is not None else (None, None)


def fetch_series(symbol, access_token, now=None):
    if not isinstance(symbol, str) or not re.fullmatch(r"[A-Z0-9.$/_-]{1,32}", symbol):
        raise ValueError("Enter a valid Schwab symbol")
    if not isinstance(access_token, str) or not access_token or not access_token.isascii() or not access_token.isprintable():
        raise SchwabError("Connect to Schwab to sync data")
    now = datetime.now(ET) if now is None else now.astimezone(ET)
    headers = {"Authorization": "Bearer " + access_token}
    with ThreadPoolExecutor(max_workers=2) as pool:
        quotes = pool.submit(_quote, symbol, headers, now)
        bars = _history(symbol, headers, now)
        price, quote_time = quotes.result()
    return {"symbol": symbol, "bars": bars, "price": price, "quote_time": quote_time,
            "exchange_tz": "America/New_York", "source": SOURCE}
