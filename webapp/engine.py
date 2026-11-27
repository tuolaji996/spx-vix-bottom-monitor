"""Rule engine for the SPX bottom-detection monitor.

Fetches daily history + latest quotes from Yahoo Finance, computes the
VIX/VIX3M term structure, VVIX and DXY confirmation, SPX stabilization,
and classifies the market into Level 1 / 2 / 3 with one action.

Standard library only. The same rules are ported to PHP in lib/engine.php;
keep the two in sync.
"""
from __future__ import annotations

import json
import urllib.request
from datetime import datetime, date, time, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")

SYMBOLS = {
    "spx": "^GSPC",
    "vix": "^VIX",
    "vix3m": "^VIX3M",
    "vvix": "^VVIX",
    "dxy": "DX-Y.NYB",
}
SOURCE_LINKS = {k: "https://finance.yahoo.com/quote/" + urllib.request.quote(v) for k, v in SYMBOLS.items()}
SOURCE_LINKS["dxy"] = "https://ca.finance.yahoo.com/quote/DX-Y.NYB/"

# NYSE full-day holidays and early (13:00 ET) closes.
HOLIDAYS = {
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19",
    "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18",
    "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
}
EARLY_CLOSES = {"2026-11-27", "2026-12-24", "2027-11-26"}

DEFAULT_ZONES = {
    "reference_date": "2026-11-09",
    "reference_close": 7549.94,
    "a_low": 7480, "a_high": 7500,
    "b_low": 7350, "b_high": 7400,
    "reference_low": 7350.35,
    "invalidation": 7350,
    "d_low": 7650, "d_high": 7680,
}

LEVEL_TEXT = {
    1: {"en": "Level 1 — No Reliable Bottom / Elevated Risk", "zh": "Level 1 — 没有可靠底部 / 风险偏高"},
    2: {"en": "Level 2 — Potential Bottom Formation / Confirmation Pending", "zh": "Level 2 — 可能正在筑底 / 等待确认"},
    3: {"en": "Level 3 — Potential Staged Accumulation Window / Not an Absolute Bottom",
        "zh": "Level 3 — 候选分批建仓窗口 / 不代表绝对底部"},
}
ACTION_TEXT = {
    "add": {"en": "Consider a Small Incremental Addition Now", "zh": "可以考虑少量加仓"},
    "wait": {"en": "Continue Waiting", "zh": "继续等待"},
    "suspend": {"en": "Suspend Accumulation / Potential Strategy Invalidation", "zh": "暂停加仓 / 原策略可能失效"},
}


# ---------------------------------------------------------------- calendar

def is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d.isoformat() not in HOLIDAYS


def close_time(d: date) -> time:
    return time(13, 0) if d.isoformat() in EARLY_CLOSES else time(16, 0)


def bar_is_final(bar_date: date, now: datetime) -> bool:
    """A daily bar counts as a completed close once the session ended + 15 min."""
    today = now.date()
    if bar_date < today:
        return True
    if bar_date > today:
        return False
    end = datetime.combine(today, close_time(today), ET) + timedelta(minutes=15)
    return now >= end


def market_session(now: datetime) -> str:
    d = now.date()
    if not is_trading_day(d):
        return "closed (holiday/weekend)"
    t = now.time()
    if t < time(9, 30):
        return "pre-market"
    if t < close_time(d):
        return "open" + (" (early close 13:00 ET)" if d.isoformat() in EARLY_CLOSES else "")
    return "closed"


# ---------------------------------------------------------------- data

def fetch_series(symbol: str, rng: str = "6mo") -> dict:
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           + urllib.request.quote(symbol) + f"?range={rng}&interval=1d")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (spx-vix-bottom-monitor)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        payload = json.load(r)
    res = payload["chart"]["result"][0]
    meta = res["meta"]
    q = res["indicators"]["quote"][0]
    bars = []
    for i, ts in enumerate(res.get("timestamp") or []):
        c = q["close"][i]
        if c is None:
            continue
        lo = q["low"][i] if q.get("low") and q["low"][i] is not None else c
        bars.append({"date": datetime.fromtimestamp(ts, ET).date().isoformat(), "close": float(c), "low": float(lo)})
    qt = meta.get("regularMarketTime")
    return {
        "symbol": symbol,
        "bars": bars,
        "price": float(meta["regularMarketPrice"]) if meta.get("regularMarketPrice") is not None else None,
        "quote_time": datetime.fromtimestamp(qt, ET).isoformat() if qt else None,
        "exchange_tz": meta.get("exchangeTimezoneName"),
    }


def fetch_all() -> tuple[dict, list]:
    data, errors = {}, []
    for key, sym in SYMBOLS.items():
        try:
            data[key] = fetch_series(sym)
        except Exception as e:  # network / parse problems are reported, never guessed
            data[key] = None
            errors.append(f"{sym}: {type(e).__name__}: {e}")
    return data, errors


# ---------------------------------------------------------------- helpers

def pct(a, b):
    if a is None or b in (None, 0):
        return None
    return (a / b - 1.0) * 100.0


def split_bars(series: dict, now: datetime):
    """Return (completed bars, latest value, latest is_final)."""
    bars = series["bars"]
    done = [b for b in bars if bar_is_final(date.fromisoformat(b["date"]), now)]
    latest = series["price"] if series["price"] is not None else (bars[-1]["close"] if bars else None)
    final = bool(bars) and len(done) == len(bars)
    return done, latest, final


def r4(x, n=4):
    return None if x is None else round(x, n)


# ---------------------------------------------------------------- evaluate

def evaluate(data: dict, errors: list, zones: dict | None = None, now: datetime | None = None) -> dict:
    now = now or datetime.now(ET)
    z = dict(DEFAULT_ZONES)
    z.update(zones or {})
    missing = [k for k, v in data.items() if not v or not v["bars"]]
    snap = {
        "generated_at": now.isoformat(timespec="seconds"),
        "session": market_session(now),
        "errors": list(errors),
        "missing": missing,
        "zones": z,
        "sources": SOURCE_LINKS,
    }
    if {"spx", "vix", "vix3m"} & set(missing):
        snap.update(level=None, action=None, ok=False,
                    summary="核心数据缺失，无法评级（不会猜测缺失数据）。 / Core data missing; no rating issued.")
        return snap

    ind = {}
    for k in SYMBOLS:
        s = data.get(k)
        if not s or not s["bars"]:
            ind[k] = None
            continue
        done, latest, final = split_bars(s, now)
        prev = done[-1]["close"] if done and not final else (done[-2]["close"] if len(done) >= 2 else None)
        closes = [b["close"] for b in done]
        ind[k] = {
            "symbol": s["symbol"], "latest": latest, "prev_close": prev, "chg_pct": pct(latest, prev),
            "quote_time": s["quote_time"], "last_bar_date": s["bars"][-1]["date"],
            "status": "official_close" if final else "intraday_unconfirmed",
            "done": done, "closes": closes,
        }

    spx, vix, vix3m, vvix, dxy = (ind.get(k) for k in ("spx", "vix", "vix3m", "vvix", "dxy"))

    # --- term structure on completed closes (aligned by date)
    v3 = {b["date"]: b["close"] for b in vix3m["done"]}
    r_hist = [(b["date"], b["close"] / v3[b["date"]]) for b in vix["done"] if b["date"] in v3 and v3[b["date"]]]
    r_now = vix["latest"] / vix3m["latest"] if vix["latest"] and vix3m["latest"] else None
    spread_now = vix["latest"] - vix3m["latest"] if r_now is not None else None
    r_prev_close = r_hist[-1][1] if r_hist else None
    live_is_final = vix["status"] == "official_close" and vix3m["status"] == "official_close"
    if live_is_final and len(r_hist) >= 2:
        r_prev_close = r_hist[-2][1]

    streak = 0
    for _, r in reversed(r_hist):
        if r > 1:
            streak += 1
        else:
            break

    last_resolution = None  # most recent completed transition >1 -> <=1
    for i in range(len(r_hist) - 1, 0, -1):
        if r_hist[i][1] <= 1 < r_hist[i - 1][1]:
            n, j = 0, i - 1
            while j >= 0 and r_hist[j][1] > 1:
                n += 1
                j -= 1
            last_resolution = {"date": r_hist[i][0], "inversion_days": n,
                               "sessions_ago": len(r_hist) - 1 - i}
            break

    if r_now is None:
        ts_state = "unknown"
    elif r_now > 1:
        ts_state = "inverted"
    elif r_now == 1:
        ts_state = "flat"
    else:
        ts_state = "normal"

    provisional_resolution = (not live_is_final and r_now is not None and r_now <= 1
                              and r_prev_close is not None and r_prev_close > 1)
    if streak == 0:
        duration_note = "无倒挂 / no active inversion"
    elif streak <= 3:
        duration_note = "1–3 日：快速解除要警惕二次探底 / rapid; watch for a secondary bottom"
    elif streak <= 10:
        duration_note = "4–10 日：优先检测窗口 / priority window"
    else:
        duration_note = ">10 日：持续性压力 / persistent stress"

    # --- VVIX
    vv = None
    if vvix:
        c = vvix["closes"]
        base = c if vvix["status"] != "official_close" else c[:-1]  # closes before the latest session
        ref3 = base[-3] if len(base) >= 3 else None
        window = sorted(c[-120:])
        p75 = window[int(len(window) * 0.75)] if window else None
        vv = {
            "latest": vvix["latest"], "prev_close": vvix["prev_close"], "chg_pct": vvix["chg_pct"],
            "trend3_pct": pct(vvix["latest"], ref3),
            "p75_120d": p75, "elevated": (vvix["latest"] > p75) if p75 else None,
        }

    # --- DXY
    dx = None
    if dxy:
        c = dxy["closes"]
        base = c if dxy["status"] != "official_close" else c[:-1]
        dx = {
            "latest": dxy["latest"], "prev_close": dxy["prev_close"], "chg_pct": dxy["chg_pct"],
            "trend3_pct": pct(dxy["latest"], base[-3]) if len(base) >= 3 else None,
            "trend5_pct": pct(dxy["latest"], base[-5]) if len(base) >= 5 else None,
        }

    # --- SPX structure
    sd = spx["done"]
    hist = sd if spx["status"] != "official_close" else sd[:-1]  # bars before the latest session
    prior20 = hist[-20:]
    low20 = min(b["low"] for b in prior20) if prior20 else None
    new_low = low20 is not None and spx["latest"] < low20
    last3_lows = [b["low"] for b in sd[-3:]]
    prior10 = sd[-13:-3]
    recent_new_low = bool(prior10) and min(last3_lows + [spx["latest"]]) < min(b["low"] for b in prior10)
    stabilized = (not recent_new_low) and spx["prev_close"] is not None and spx["latest"] >= spx["prev_close"]
    sessions_below_inv = 0
    for b in reversed(sd):
        if b["close"] < z["invalidation"]:
            sessions_below_inv += 1
        else:
            break

    p = spx["latest"]
    if p < z["invalidation"]:
        zone = "C"
    elif z["b_low"] <= p <= z["b_high"]:
        zone = "B"
    elif z["a_low"] <= p <= z["a_high"]:
        zone = "A"
    elif z["d_low"] <= p <= z["d_high"]:
        zone = "D"
    elif p > z["d_high"]:
        zone = "above_D"
    else:
        zone = "between"
    zones_stale = sessions_below_inv >= 5 or p > z["d_high"] * 1.03

    # --- signals
    def sig(key, ok, zh, en):
        return {"key": key, "on": bool(ok), "zh": zh, "en": en}

    recent_res = last_resolution is not None and last_resolution["sessions_ago"] <= 5
    priority_res = recent_res and 4 <= last_resolution["inversion_days"] <= 10
    r_jump = r_now is not None and r_prev_close is not None and (r_now - r_prev_close) >= 0.02
    vv_fall = vv is not None and (vv["chg_pct"] or 0) < 0 and (vv["trend3_pct"] or 0) < 0
    vv_rise = vv is not None and (vv["chg_pct"] or 0) > 0
    vv_spike = vv is not None and (vv["chg_pct"] or 0) >= 10 and r_now is not None and r_now >= 0.95
    dx_weak = dx is not None and (dx["chg_pct"] or 0) < 0 and (dx["trend3_pct"] or 0) < 0
    dx_strong = dx is not None and (dx["chg_pct"] or 0) > 0 and (dx["trend3_pct"] or 0) > 0

    positives = [
        sig("ts_normal", ts_state in ("normal", "flat"),
            "期限结构正常 (R ≤ 1)" + ("（盘中，未经收盘确认）" if provisional_resolution else ""),
            "Term structure normal (R ≤ 1)" + (" (intraday, unconfirmed)" if provisional_resolution else "")),
        sig("resolved", recent_res and not provisional_resolution,
            "近 5 日收盘正式解除倒挂" + ("（4–10 日优先窗口）" if priority_res else ""),
            "Inversion officially resolved at a close in last 5 sessions" + (" (4–10 day window)" if priority_res else "")),
        sig("vvix_fall", vv_fall, "VVIX 当日与 3 日趋势均回落", "VVIX falling (1-day and 3-day)"),
        sig("spx_stable", stabilized, "SPX 企稳（3 日内无 10 日新低且不低于前收）", "SPX stabilizing (no 10-day low in 3 sessions, ≥ prev close)"),
        sig("dxy_weak", dx_weak, "DXY 走弱（当日与 3 日）", "DXY weakening (1-day and 3-day)"),
    ]
    negatives = [
        sig("inverted", ts_state == "inverted" or streak > 0, f"收盘倒挂 (R > 1) 已连续 {streak} 个完整交易日",
            f"Closing inversion (R > 1) for {streak} completed sessions"),
        sig("r_jump", r_jump, "R 较前一收盘上升 ≥ 0.02", "R up ≥ 0.02 vs previous close"),
        sig("vvix_rise", vv_rise, "VVIX 上升" + ("（单日 ≥10%）" if vv_spike else ""), "VVIX rising" + (" (≥10% day)" if vv_spike else "")),
        sig("vvix_elevated", vv is not None and vv["elevated"], "VVIX 高于近 120 日 75 分位", "VVIX above 120-day 75th percentile"),
        sig("spx_new_low", new_low, "SPX 跌破近 20 日低点", "SPX broke the 20-day low"),
        sig("below_invalidation", p < z["invalidation"], f"SPX 低于失效线 {z['invalidation']:,}", f"SPX below invalidation {z['invalidation']:,}"),
        sig("dxy_strong", dx_strong, "DXY 走强（当日与 3 日）", "DXY strengthening (1-day and 3-day)"),
    ]
    pos_n = sum(s["on"] for s in positives)

    invalid = p < z["invalidation"] or (new_low and (vv_rise or (ts_state == "inverted" and r_jump)))
    if invalid:
        level, action = 1, "suspend"
    elif (ts_state in ("normal", "flat") and vv_fall and stabilized and not new_low
          and last_resolution is not None and last_resolution["sessions_ago"] <= 10):
        level, action = 3, "add" if zone in ("A", "B", "D") else "wait"
    elif ts_state in ("normal", "flat") or pos_n >= 2:
        level, action = 2, "wait"
    else:
        level, action = 1, "wait"

    snap.update(
        ok=True,
        level=level, level_text=LEVEL_TEXT[level], action=action, action_text=ACTION_TEXT[action],
        confirmation="Official Closing Confirmation" if live_is_final else "Intraday Unconfirmed",
        term_structure={
            "r": r4(r_now), "spread": r4(spread_now, 2), "state": ts_state, "r_prev_close": r4(r_prev_close),
            "inversion_streak": streak, "duration_note": duration_note,
            "last_resolution": last_resolution, "provisional_resolution": provisional_resolution,
            "history": [{"date": d, "r": round(r, 4)} for d, r in r_hist[-60:]],
        },
        spx={"latest": spx["latest"], "prev_close": spx["prev_close"], "chg_pct": spx["chg_pct"],
             "low20": low20, "new_low": new_low, "stabilized": stabilized, "zone": zone,
             "sessions_below_invalidation": sessions_below_inv, "zones_stale": zones_stale,
             "history": [{"date": b["date"], "close": b["close"]} for b in sd[-60:]]},
        vix={k: ind["vix"][k] for k in ("latest", "prev_close", "chg_pct")},
        vix3m={k: ind["vix3m"][k] for k in ("latest", "prev_close", "chg_pct")},
        vvix=vv, dxy=dx,
        signals={"positive": positives, "negative": negatives},
        quotes={k: (None if v is None else {"symbol": v["symbol"], "quote_time": v["quote_time"],
                                            "last_bar_date": v["last_bar_date"], "status": v["status"]})
                for k, v in ind.items()},
    )
    return snap


# ---------------------------------------------------------------- events

def detect_events(prev: dict | None, cur: dict) -> list[dict]:
    """Compare two snapshots and return newly triggered events (section 6 of the spec)."""
    if not cur.get("ok"):
        return []
    ev = []
    day = cur["generated_at"][:10]
    ts, pts = cur["term_structure"], (prev or {}).get("term_structure") or {}
    r, pr = ts["r"], pts.get("r")

    def add(key, zh, en):
        ev.append({"key": f"{key}:{day}", "type": key, "zh": zh, "en": en, "at": cur["generated_at"]})

    if prev is None:
        add("monitor_start", f"监控启动，基线评级 Level {cur['level']}", f"Monitor started, baseline Level {cur['level']}")
    if r is not None and pr is not None:
        if r - pr >= 0.02:
            add(f"r_jump_{round(r, 2)}", f"R 上升至 {r:.3f}（较上次可靠观察 +{r - pr:.3f}）", f"R rose to {r:.3f} (+{r - pr:.3f})")
        for th in (1.05, 1.10, 1.20):
            if pr <= th < r:
                add(f"r_cross_{th}", f"R 上穿 {th:.2f}（{r:.3f}）", f"R crossed above {th:.2f} ({r:.3f})")
        if pr > 1 >= r and cur["confirmation"] != "Official Closing Confirmation":
            add("intraday_resolution", f"盘中倒挂解除（R={r:.3f}，未经收盘确认）", f"Intraday inversion resolution (R={r:.3f}, unconfirmed)")
        if pr <= 1 < r:
            add("re_inversion", f"期限结构重新倒挂（R={r:.3f}）", f"Term structure re-inverted (R={r:.3f})")
    lr = ts.get("last_resolution")
    if lr and lr["sessions_ago"] == 0 and lr != pts.get("last_resolution"):
        ev.append({"key": f"official_resolution:{lr['date']}", "type": "official_resolution",
                   "zh": f"收盘正式解除倒挂（此前倒挂 {lr['inversion_days']} 日）",
                   "en": f"Inversion officially resolved at close after {lr['inversion_days']} days", "at": cur["generated_at"]})
    if ts["inversion_streak"] in (4, 11) and pts.get("inversion_streak") != ts["inversion_streak"]:
        add(f"streak_{ts['inversion_streak']}", f"倒挂持续达到第 {ts['inversion_streak']} 个交易日",
            f"Inversion reached trading day {ts['inversion_streak']}")
    vv = cur.get("vvix")
    if vv and (vv["chg_pct"] or 0) >= 10 and r is not None and r >= 0.95:
        add("vvix_spike", f"VVIX 单日上涨 {vv['chg_pct']:.1f}%（期限结构倒挂或接近倒挂）", f"VVIX +{vv['chg_pct']:.1f}% in a day near/at inversion")
    if cur["spx"]["new_low"]:
        add("spx_new_low", f"SPX 跌破近 20 日低点 {cur['spx']['low20']:,.2f}", f"SPX broke the 20-day low {cur['spx']['low20']:,.2f}")
    if prev and prev.get("ok") and prev.get("level") != cur["level"]:
        add(f"level_{prev.get('level')}_to_{cur['level']}", f"市场评级变化：Level {prev.get('level')} → Level {cur['level']}",
            f"Classification changed: Level {prev.get('level')} → Level {cur['level']}")
    dx = cur.get("dxy")
    if dx and abs(dx["chg_pct"] or 0) >= 0.5:
        against = (dx["chg_pct"] > 0 and ts["state"] == "inverted") or (dx["chg_pct"] < 0 and ts["state"] != "inverted")
        if against:
            add("dxy_move", f"DXY 单日 {dx['chg_pct']:+.2f}%，与波动率信号同向，强化当前判断",
                f"DXY {dx['chg_pct']:+.2f}% reinforces the volatility read")
    return ev


def run(zones: dict | None = None) -> dict:
    data, errors = fetch_all()
    return evaluate(data, errors, zones)


if __name__ == "__main__":
    s = run()
    print(json.dumps({k: s[k] for k in ("level", "action", "confirmation", "session")}, ensure_ascii=False))
    print(json.dumps(s["term_structure"] | {"history": "..."}, ensure_ascii=False))
    print(json.dumps(s["spx"] | {"history": "..."}, ensure_ascii=False))
    print(json.dumps({"vvix": s["vvix"], "dxy": s["dxy"]}, ensure_ascii=False))
    for g in ("positive", "negative"):
        print(g, [x["key"] for x in s["signals"][g] if x["on"]])
