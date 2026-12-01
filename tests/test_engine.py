#!/usr/bin/env python3
"""Scenario tests for the rule engine + Python/PHP parity check.

    python3 tests/test_engine.py          # PHP parity runs too when `php` is on PATH
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "webapp"))
import engine  # noqa: E402

ET = engine.ET


def sessions(end: str, n: int) -> list[str]:
    d, out = date.fromisoformat(end), []
    while len(out) < n:
        if engine.is_trading_day(d):
            out.append(d.isoformat())
        d -= timedelta(days=1)
    return out[::-1]


def series(sym, days, closes, price=None, qtime=None, lows=None):
    bars = [{"date": d, "close": float(c), "low": float((lows or closes)[i])} for i, (d, c) in enumerate(zip(days, closes))]
    last = bars[-1]["date"] if bars else days[-1]
    return {"symbol": sym, "bars": bars, "price": float(price if price is not None else closes[-1]),
            "quote_time": qtime or f"{last}T16:15:00-05:00"}


def base_data(end="2026-11-20", n=40, spx=7600.0, r_path=None, vvix_path=None, dxy_path=None):
    days = sessions(end, n)
    r_path = r_path or [0.9] * n
    v3 = [20.0] * n
    vix = [round(r * 20.0, 4) for r in r_path]
    spx_c = [spx + i for i in range(n)]
    return days, {
        "spx": series("^GSPC", days, spx_c),
        "vix": series("^VIX", days, vix),
        "vix3m": series("^VIX3M", days, v3),
        "vvix": series("^VVIX", days, vvix_path or [100.0] * n),
        "dxy": series("DX-Y.NYB", days, dxy_path or [100.0] * n),
    }


def at(ymd, hm):
    return datetime.fromisoformat(f"{ymd}T{hm}:00").replace(tzinfo=ET)


CASES = []


def case(fn):
    CASES.append(fn)
    return fn


@case
def no_level3_on_intraday_only_resolution():
    # resolved 5 sessions ago, re-inverted at yesterday's close, intraday dip below 1 today
    n = 40
    r = [0.9] * (n - 12) + [1.1] * 6 + [0.95] * 4 + [1.05] + [0.97]
    days, d = base_data(end="2026-11-24", n=n, r_path=r, vvix_path=[110 - i * 0.5 for i in range(n)])
    d["spx"]["bars"][-1]["close"] = d["spx"]["price"] = 7490.0          # zone A
    for b in d["spx"]["bars"][:-1]:
        b["close"] = b["low"] = 7480.0
    for k in d:
        d[k]["quote_time"] = "2026-11-24T11:00:00-05:00"
    s = engine.evaluate(d, [], None, at("2026-11-24", "11:00"))
    assert s["term_structure"]["inversion_streak"] == 1, s["term_structure"]
    assert s["term_structure"]["provisional_resolution"] is True
    assert s["level"] != 3, (s["level"], s["action"])
    return d, at("2026-11-24", "11:00")


@case
def invalidation_emits_warning_event():
    days, d = base_data(end="2026-11-20")
    for b in d["spx"]["bars"]:
        b["close"] = b["low"] = 7360.0
    d["spx"]["price"] = 7360.0
    now = at("2026-11-20", "17:00")
    s1 = engine.evaluate(d, [], None, now)
    d["spx"]["bars"][-1]["close"] = d["spx"]["price"] = 7349.0
    s2 = engine.evaluate(d, [], None, now + timedelta(minutes=1))
    assert (s1["level"], s1["action"]) != (1, "suspend") and s2["action"] == "suspend", (s1["action"], s2["action"])
    ev = engine.detect_events(s1, s2)
    assert any(e["type"].startswith("class_") and "WARNING" in e["en"] for e in ev), ev
    return d, now


@case
def missing_today_close_stays_intraday():
    days, d = base_data(end="2026-11-24")
    for k in d:  # Yahoo left today's (11-24) bar out; quote says 11-24 12:00
        d[k]["bars"] = d[k]["bars"][:-1]
        d[k]["quote_time"] = "2026-11-24T12:00:00-05:00"
    s = engine.evaluate(d, [], None, at("2026-11-24", "12:00"))
    assert s["quotes"]["spx"]["status"] == "intraday_unconfirmed", s["quotes"]["spx"]
    assert s["confirmation"] == "Intraday Unconfirmed"
    assert s["quotes"]["spx"]["last_bar_date"] == "2026-11-24"
    return d, at("2026-11-24", "12:00")


@case
def holiday_bar_ignored_and_r_aligned():
    days, d = base_data(end="2026-11-25", r_path=[1.08] * 40)
    d["vix"]["bars"].append({"date": "2026-11-26", "close": 18.0, "low": 18.0})   # Thanksgiving print
    d["vix"]["bars"].append({"date": "2026-11-27", "close": 18.5, "low": 18.5})   # pre-market Friday
    d["vix"]["price"], d["vix"]["quote_time"] = 18.5, "2026-11-27T05:20:00-05:00"
    s = engine.evaluate(d, [], None, at("2026-11-27", "05:30"))
    ts = s["term_structure"]
    assert ts["r_date"] == "2026-11-25" and abs(ts["r"] - 1.08) < 1e-9 and not ts["synced"], ts
    assert ts["inversion_streak"] == 40 and s["warnings"], ts
    return d, at("2026-11-27", "05:30")


@case
def new_low_with_normal_ts_is_not_level2():
    days, d = base_data(end="2026-11-20")
    d["spx"]["bars"][-1]["close"] = d["spx"]["bars"][-1]["low"] = d["spx"]["price"] = 7400.0  # well below prior lows
    s = engine.evaluate(d, [], None, at("2026-11-20", "17:00"))
    assert s["spx"]["new_low"] and s["level"] != 2, (s["level"], s["spx"]["new_low"])
    return d, at("2026-11-20", "17:00")


@case
def streak_crossing_fires_even_if_a_day_is_skipped():
    days, d = base_data(end="2026-11-20", r_path=[0.9] * 35 + [1.1] * 5)
    s = engine.evaluate(d, [], None, at("2026-11-20", "17:00"))
    prev = {"ok": True, "level": s["level"], "action": s["action"],
            "term_structure": {**s["term_structure"], "inversion_streak": 3, "r": s["term_structure"]["r"]}}
    ev = engine.detect_events(prev, s)
    assert any(e["type"] == "streak_4" for e in ev), [e["type"] for e in ev]
    return d, at("2026-11-20", "17:00")


@case
def level3_add_when_everything_confirms():
    # 6-day inversion resolved at a close 2 sessions ago, VVIX falling, SPX stabilizing in zone A
    n = 40
    r = [0.9] * (n - 9) + [1.1] * 6 + [0.98, 0.96, 0.95]
    vv = [120 - i * 0.5 for i in range(n)]
    days, d = base_data(end="2026-11-20", n=n, r_path=r, vvix_path=vv)
    closes = [7600 - i * 3 for i in range(n - 4)] + [7484, 7488, 7489, 7492]   # low 4 sessions ago, then holds
    lows = [c - 2 for c in closes[:-4]] + [7481, 7485, 7486, 7489]
    d["spx"] = series("^GSPC", days, closes, lows=lows)
    s = engine.evaluate(d, [], None, at("2026-11-20", "17:00"))
    assert (s["level"], s["action"]) == (3, "add"), (s["level"], s["action"], s["spx"], s["term_structure"]["last_resolution"])
    return d, at("2026-11-20", "17:00")


def add_spx_ohlc(data):
    for bar in data["spx"]["bars"]:
        bar["open"] = max(bar["low"], bar["close"] - 1)
        bar["high"] = bar["close"] + 2


@case
def chart_replays_level3_on_the_matching_source_candle():
    data, now = level3_add_when_everything_confirms()
    add_spx_ohlc(data)
    chart = engine.build_chart(data, None, now)
    assert chart["basis"] == "daily_close_replay" and chart["source"] == "Yahoo Finance"
    candle = chart["sessions"][-1]
    assert (candle["date"], candle["open"], candle["high"], candle["low"], candle["close"]) == (
        "2026-11-20", 7491.0, 7494.0, 7489.0, 7492.0,
    ), candle
    assert candle["is_final"] and (candle["signal"]["level"], candle["signal"]["action"]) == (3, "add"), candle
    assert all(row["signal"] is None for row in chart["sessions"][:20])

    for series_data in data.values():
        future = {**series_data["bars"][-1], "date": "2026-11-23"}
        series_data["bars"].append(future)
        series_data["price"] = 10000.0
    # Same-session quote metadata can confirm the close clock, but its price is not a daily bar.
    assert engine.build_chart(data, None, now) == chart
    return data, now


@case
def chart_early_close_requires_observed_quotes_in_the_same_session():
    _, data = base_data(end="2026-11-27")
    add_spx_ohlc(data)
    for series_data in data.values():
        series_data["quote_time"] = "2026-11-27T13:15:00-05:00"
    now = at("2026-11-27", "13:16")

    candle = engine.build_chart(data, None, at("2026-11-27", "13:14"))["sessions"][-1]
    assert not candle["is_final"] and candle["signal"] is None, candle
    candle = engine.build_chart(data, None, now)["sessions"][-1]
    assert candle["is_final"] and candle["signal"] is not None, candle

    data["vix"]["quote_time"] = "2026-11-27T11:00:00-05:00"
    candle = engine.build_chart(data, None, now)["sessions"][-1]
    assert candle["date"] == "2026-11-27" and candle["is_final"] and candle["signal"] is None, candle
    return data, now


@case
def chart_keeps_real_candles_when_required_series_or_ohlc_are_missing():
    days, data = base_data(end="2026-11-25")
    add_spx_ohlc(data)
    missing_vol, missing_ohlc = days[-2:]
    data["vvix"]["bars"] = [bar for bar in data["vvix"]["bars"] if bar["date"] != missing_vol]
    del data["spx"]["bars"][-1]["open"]
    now = at("2026-11-25", "17:00")
    chart = engine.build_chart(data, None, now)
    by_date = {candle["date"]: candle for candle in chart["sessions"]}
    assert by_date[missing_vol]["is_final"] and by_date[missing_vol]["signal"] is None
    assert missing_ohlc not in by_date
    return data, now


def php_eval(data, now):
    php = shutil.which("php")
    if not php:
        return None
    code = ("<?php require $argv[1]; $in = json_decode(file_get_contents('php://stdin'), true);"
            "$now = new DateTimeImmutable($in['now']);"
            "$s = spx_evaluate($in['data'], [], [], $now);"
            "$s['chart'] = spx_build_chart($in['data'], [], $now);"
            "echo json_encode($s, JSON_UNESCAPED_UNICODE | JSON_PRESERVE_ZERO_FRACTION);")
    with tempfile.NamedTemporaryFile("w", suffix=".php", delete=False) as f:
        f.write(code)
    try:
        out = subprocess.run([php, f.name, os.path.join(ROOT, "webapp", "lib", "engine.php")],
                             input=json.dumps({"data": data, "now": now.isoformat()}), capture_output=True, text=True, check=True)
        return json.loads(out.stdout)
    finally:
        os.unlink(f.name)


def diff(a, b, path=""):
    out = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in set(a) | set(b):
            if k in ("sources",):
                continue
            out += diff(a.get(k), b.get(k), f"{path}.{k}")
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{path}: len {len(a)} != {len(b)}"]
        for i, (x, y) in enumerate(zip(a, b)):
            out += diff(x, y, f"{path}[{i}]")
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        if abs(a - b) > 1e-6:
            out.append(f"{path}: {a} != {b}")
    elif a != b:
        out.append(f"{path}: {a!r} != {b!r}")
    return out


def main():
    failed = 0
    for fn in CASES:
        try:
            data, now = fn()
            py = engine.evaluate(data, [], None, now)
            py["chart"] = engine.build_chart(data, None, now)
            ph = php_eval(data, now)
            d = [] if ph is None else diff(json.loads(json.dumps(py)), ph)
            if d:
                raise AssertionError("PHP parity: " + "; ".join(d[:5]))
            print(f"ok   {fn.__name__}" + ("" if ph is not None else " (php not found, parity skipped)"))
        except AssertionError as e:
            failed += 1
            print(f"FAIL {fn.__name__}: {e}")
    print(f"{len(CASES) - failed}/{len(CASES)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
