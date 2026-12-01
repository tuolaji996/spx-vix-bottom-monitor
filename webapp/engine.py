"""Rule engine for the SPX bottom-detection monitor.

Fetches daily history + latest quotes from Yahoo Finance, computes the
VIX/VIX3M term structure, VVIX and DXY confirmation, SPX stabilization,
and classifies the market into Level 1 / 2 / 3 with one action.

Standard library only. The same rules are ported to PHP in lib/engine.php;
keep the two in sync.
"""
from __future__ import annotations

import json
import math
import urllib.request
from datetime import datetime, date, time, timedelta
from zoneinfo import ZoneInfo

try:
    ET = ZoneInfo("America/New_York")
except Exception as _e:  # Windows without the tzdata package
    raise SystemExit("Time-zone data missing: run  pip install tzdata  (the installer does this for you)") from _e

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
    opened, highs, lows, closes, volumes = (q.get(key) or [] for key in ("open", "high", "low", "close", "volume"))
    bars = []
    for i, ts in enumerate(res.get("timestamp") or []):
        c = closes[i] if i < len(closes) else None
        if c is None:
            continue
        lo = lows[i] if i < len(lows) else None
        bar = {"date": datetime.fromtimestamp(ts, ET).date().isoformat(), "close": float(c),
               "low": float(c if lo is None else lo), "raw_low": None if lo is None else float(lo),
               "open": float(opened[i]) if i < len(opened) and opened[i] is not None else None,
               "high": float(highs[i]) if i < len(highs) and highs[i] is not None else None,
               "volume": volumes[i] if i < len(volumes) else None}
        bars.append(bar)
    qt = meta.get("regularMarketTime")
    return {
        "symbol": symbol,
        "source": "Yahoo Finance",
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


def r4(x, n=4):
    return None if x is None else round(x, n)


def normalize(series: dict, now: datetime) -> dict:
    """Trading-day bars with the live quote folded into the latest session.

    - Bars on weekends/NYSE holidays are dropped (Yahoo prints ^VIX and DXY bars
      on equity holidays; ^VIX3M does not).
    - If the quote belongs to a session newer than the last bar (e.g. Yahoo left
      today's close null), a bar for that session is appended, so a missing bar
      never makes an intraday value look like a completed close.
    - Finality comes from the session date + close time, not from bar counts.
    """
    bars = [dict(b) for b in series["bars"] if is_trading_day(date.fromisoformat(b["date"]))]
    price, qt = series.get("price"), series.get("quote_time")
    if price is not None and qt:
        qd = qt[:10]
        if is_trading_day(date.fromisoformat(qd)) and qd <= now.date().isoformat():
            if bars and bars[-1]["date"] == qd:
                bars[-1]["close"] = price
                bars[-1]["low"] = min(bars[-1]["low"], price)
            elif not bars or qd > bars[-1]["date"]:
                bars.append({"date": qd, "close": price, "low": price})
    if not bars:
        return {"bars": [], "done": []}
    final = bar_is_final(date.fromisoformat(bars[-1]["date"]), now)
    done = bars if final else bars[:-1]
    prev = (done[-2]["close"] if len(done) >= 2 else None) if final else (done[-1]["close"] if done else None)
    latest = bars[-1]["close"]
    return {
        "symbol": series["symbol"], "source": series.get("source") or "Yahoo Finance",
        "bars": bars, "done": done, "final": final,
        "latest": latest, "prev_close": prev, "chg_pct": pct(latest, prev),
        "quote_time": qt, "last_bar_date": bars[-1]["date"],
        "status": "official_close" if final else "intraday_unconfirmed",
        "closes": [b["close"] for b in done],
    }


# ---------------------------------------------------------------- evaluate

def evaluate(data: dict, errors: list, zones: dict | None = None, now: datetime | None = None) -> dict:
    now = now or datetime.now(ET)
    z = dict(DEFAULT_ZONES)
    z.update(zones or {})
    ind = {k: normalize(v, now) if v else None for k, v in data.items()}
    for k in SYMBOLS:
        ind.setdefault(k, None)
    missing = [k for k, v in ind.items() if not v or not v["bars"]]
    snap = {
        "generated_at": now.isoformat(timespec="seconds"),
        "session": market_session(now),
        "errors": list(errors),
        "warnings": [],
        "missing": missing,
        "zones": z,
        "sources": {key: url for key, url in SOURCE_LINKS.items()
                    if (data.get(key) or {}).get("source") != "Charles Schwab"},
    }
    if {"spx", "vix", "vix3m"} & set(missing):
        snap.update(level=None, action=None, ok=False,
                    summary="核心数据缺失，无法评级（不会猜测缺失数据）。 / Core data missing; no rating issued.")
        return snap

    spx, vix, vix3m, vvix, dxy = (ind[k] for k in ("spx", "vix", "vix3m", "vvix", "dxy"))

    # --- term structure: only ever divide VIX and VIX3M values from the same session
    vmap = {b["date"]: b["close"] for b in vix["bars"]}
    v3map = {b["date"]: b["close"] for b in vix3m["bars"]}
    r_all = [(d, vmap[d] / v3map[d]) for d in sorted(set(vmap) & set(v3map)) if v3map[d]]
    if not r_all:
        snap.update(level=None, action=None, ok=False, summary="VIX/VIX3M 没有共同交易日数据 / no aligned VIX/VIX3M data")
        return snap
    r_date, r_now = r_all[-1]
    r_final = bar_is_final(date.fromisoformat(r_date), now)
    spread_now = vmap[r_date] - v3map[r_date]
    r_hist = [(d, r) for d, r in r_all if bar_is_final(date.fromisoformat(d), now)]
    prior = [r for d, r in r_hist if d < r_date]
    r_prev_close = prior[-1] if prior else None
    synced = vix["last_bar_date"] == vix3m["last_bar_date"] == r_date
    if not synced:
        snap["warnings"].append(
            f"VIX ({vix['last_bar_date']}) 与 VIX3M ({vix3m['last_bar_date']}) 最新报价不属于同一交易时段，R 使用共同时段 {r_date} 的数值。"
            f" / VIX and VIX3M quotes are from different sessions; R uses the last common session {r_date}.")

    streak = 0
    for _, r in reversed(r_hist):
        if r > 1:
            streak += 1
        else:
            break

    last_resolution = None  # most recent completed-close transition >1 -> <=1
    for i in range(len(r_hist) - 1, 0, -1):
        if r_hist[i][1] <= 1 < r_hist[i - 1][1]:
            n, j = 0, i - 1
            while j >= 0 and r_hist[j][1] > 1:
                n += 1
                j -= 1
            last_resolution = {"date": r_hist[i][0], "inversion_days": n, "sessions_ago": len(r_hist) - 1 - i}
            break

    ts_state = "inverted" if r_now > 1 else ("flat" if r_now == 1 else "normal")
    ts_normal = ts_state in ("normal", "flat")
    # intraday R back at/below 1 while the completed closes are still inverted
    provisional_resolution = (not r_final) and r_now <= 1 and streak > 0
    if streak == 0:
        duration_note = "无倒挂 / no active inversion"
    elif streak <= 3:
        duration_note = "1–3 日：快速解除要警惕二次探底 / rapid; watch for a secondary bottom"
    elif streak <= 10:
        duration_note = "4–10 日：优先检测窗口 / priority window"
    else:
        duration_note = ">10 日：持续性压力 / persistent stress"

    def before_latest(ser):  # completed closes strictly before the latest session
        return ser["closes"][:-1] if ser["final"] else ser["closes"]

    # --- VVIX
    vv = None
    if vvix and vvix["bars"]:
        base = before_latest(vvix)
        window = sorted(vvix["closes"][-120:])
        p75 = window[int(len(window) * 0.75)] if window else None
        vv = {
            "latest": vvix["latest"], "prev_close": vvix["prev_close"], "chg_pct": vvix["chg_pct"],
            "trend3_pct": pct(vvix["latest"], base[-3]) if len(base) >= 3 else None,
            "p75_120d": p75, "elevated": (vvix["latest"] > p75) if p75 else None,
        }

    # --- DXY
    dx = None
    if dxy and dxy["bars"]:
        base = before_latest(dxy)
        dx = {
            "latest": dxy["latest"], "prev_close": dxy["prev_close"], "chg_pct": dxy["chg_pct"],
            "trend3_pct": pct(dxy["latest"], base[-3]) if len(base) >= 3 else None,
            "trend5_pct": pct(dxy["latest"], base[-5]) if len(base) >= 5 else None,
        }

    # --- SPX structure
    sb = spx["bars"]                      # completed sessions + the live one (if any)
    hist = sb[:-1]                        # sessions before the latest one
    p = spx["latest"]
    prior20 = hist[-20:]
    low20 = min(b["low"] for b in prior20) if prior20 else None
    new_low = low20 is not None and p < low20
    last3_lows = [b["low"] for b in sb[-3:]]
    prior10 = sb[-13:-3]
    recent_new_low = bool(prior10) and min(last3_lows) < min(b["low"] for b in prior10)
    stabilized = (not recent_new_low) and spx["prev_close"] is not None and p >= spx["prev_close"]
    sessions_below_inv = 0
    for b in reversed(spx["done"]):
        if b["close"] < z["invalidation"]:
            sessions_below_inv += 1
        else:
            break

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
    r_jump = r_prev_close is not None and (r_now - r_prev_close) >= 0.02
    vv_fall = vv is not None and (vv["chg_pct"] or 0) < 0 and (vv["trend3_pct"] or 0) < 0
    vv_rise = vv is not None and (vv["chg_pct"] or 0) > 0
    vv_spike = vv is not None and (vv["chg_pct"] or 0) >= 10 and r_now >= 0.95
    dx_weak = dx is not None and (dx["chg_pct"] or 0) < 0 and (dx["trend3_pct"] or 0) < 0
    dx_strong = dx is not None and (dx["chg_pct"] or 0) > 0 and (dx["trend3_pct"] or 0) > 0
    inv_txt = f"{z['invalidation']:,.0f}"

    positives = [
        sig("ts_normal", ts_normal,
            "期限结构正常 (R ≤ 1)" + ("（盘中，未经收盘确认）" if provisional_resolution else ""),
            "Term structure normal (R ≤ 1)" + (" (intraday, unconfirmed)" if provisional_resolution else "")),
        sig("resolved", recent_res,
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
        sig("below_invalidation", p < z["invalidation"], f"SPX 低于失效线 {inv_txt}", f"SPX below invalidation {inv_txt}"),
        sig("dxy_strong", dx_strong, "DXY 走强（当日与 3 日）", "DXY strengthening (1-day and 3-day)"),
    ]
    pos_n = sum(s["on"] for s in positives)

    # --- classification (spec §7 scenarios + §8 levels)
    invalid = p < z["invalidation"] or (new_low and (vv_rise or (ts_state == "inverted" and r_jump)))
    if invalid:
        level, action = 1, "suspend"
    elif (ts_normal and streak == 0 and not provisional_resolution and vv_fall and stabilized and not new_low
          and last_resolution is not None and last_resolution["sessions_ago"] <= 10):
        level, action = 3, ("add" if zone in ("A", "B", "D") else "wait")
    elif not new_low and (stabilized or recent_res) and (ts_normal or pos_n >= 2):
        level, action = 2, "wait"
    else:
        level, action = 1, "wait"

    snap.update(
        ok=True,
        level=level, level_text=LEVEL_TEXT[level], action=action, action_text=ACTION_TEXT[action],
        confirmation="Official Closing Confirmation" if (r_final and spx["final"]) else "Intraday Unconfirmed",
        term_structure={
            "r": r4(r_now), "r_date": r_date, "synced": synced, "spread": r4(spread_now, 2), "state": ts_state,
            "r_prev_close": r4(r_prev_close), "inversion_streak": streak, "duration_note": duration_note,
            "last_resolution": last_resolution, "provisional_resolution": provisional_resolution,
            "history": [{"date": d, "r": round(r, 4)} for d, r in r_hist[-60:]],
        },
        spx={"latest": p, "prev_close": spx["prev_close"], "chg_pct": spx["chg_pct"],
             "low20": low20, "new_low": new_low, "stabilized": stabilized, "zone": zone,
             "sessions_below_invalidation": sessions_below_inv, "zones_stale": zones_stale,
             "history": [{"date": b["date"], "close": b["close"]} for b in spx["done"][-60:]]},
        vix={k: vix[k] for k in ("latest", "prev_close", "chg_pct")},
        vix3m={k: vix3m[k] for k in ("latest", "prev_close", "chg_pct")},
        vvix=vv, dxy=dx,
        signals={"positive": positives, "negative": negatives},
        quotes={k: (None if not v or not v["bars"] else
                    {"symbol": v["symbol"], "source": v["source"], "quote_time": v["quote_time"], "last_bar_date": v["last_bar_date"],
                     "status": v["status"]})
                for k, v in ind.items()},
    )
    return snap


# ---------------------------------------------------------------- events

CLASS_ALERT = {
    "suspend": ("⚠ WARNING — 潜在抄底策略失效：暂停机械加仓，重新评估市场条件",
                "⚠ WARNING — Potential Bottom-Buying Strategy Invalidation. Suspend Mechanical Accumulation and Reassess Market Conditions."),
    "add_A": ("潜在第一阶段小仓位建仓机会（Scenario A）", "Potential First-Stage Small Accumulation Opportunity (Scenario A)"),
    "add_B": ("潜在第二阶段建仓机会（Scenario B）", "Potential Second-Stage Accumulation Opportunity (Scenario B)"),
    "add_D": ("趋势确认 — 评估部分仓位回补（Scenario D）", "Trend Confirmation — Evaluate Partial Position Re-entry (Scenario D)"),
}


def detect_events(prev: dict | None, cur: dict) -> list[dict]:
    """Compare two snapshots and return triggered events (spec §6).

    Keys carry the market session they refer to, so a weekend/holiday re-scan
    of the same bar cannot re-fire them; classification changes are keyed by
    scan time, because the prev != cur comparison already dedupes them.
    """
    if not cur.get("ok"):
        return []
    ev = []
    ts, pts = cur["term_structure"], (prev or {}).get("term_structure") or {}
    r, pr, rd = ts["r"], pts.get("r"), ts["r_date"]
    q = cur.get("quotes") or {}

    def add(key, zh, en):
        ev.append({"key": key, "type": key.split(":")[0], "zh": zh, "en": en, "at": cur["generated_at"]})

    if prev is None:
        add(f"monitor_start:{cur['generated_at']}", f"监控启动，基线评级 Level {cur['level']}",
            f"Monitor started, baseline Level {cur['level']}")
    if r is not None and pr is not None:
        if r - pr >= 0.02:
            add(f"r_jump_{r:.2f}:{rd}", f"R 上升至 {r:.3f}（较上次可靠观察 +{r - pr:.3f}）", f"R rose to {r:.3f} (+{r - pr:.3f})")
        for th in (1.05, 1.10, 1.20):
            if pr <= th < r:
                add(f"r_cross_{th:.2f}:{rd}", f"R 上穿 {th:.2f}（{r:.3f}）", f"R crossed above {th:.2f} ({r:.3f})")
        if pr > 1 >= r and cur["confirmation"] != "Official Closing Confirmation":
            add(f"intraday_resolution:{rd}", f"盘中倒挂解除（R={r:.3f}，未经收盘确认）", f"Intraday inversion resolution (R={r:.3f}, unconfirmed)")
        if pr <= 1 < r:
            add(f"re_inversion:{rd}", f"期限结构重新倒挂（R={r:.3f}）", f"Term structure re-inverted (R={r:.3f})")
    lr = ts.get("last_resolution")
    if lr and lr["sessions_ago"] == 0:
        add(f"official_resolution:{lr['date']}", f"收盘正式解除倒挂（此前倒挂 {lr['inversion_days']} 日）",
            f"Inversion officially resolved at close after {lr['inversion_days']} days")
    ps, st = pts.get("inversion_streak"), ts["inversion_streak"]
    for th in (4, 11):
        if ps is not None and ps < th <= st:
            add(f"streak_{th}:{rd}", f"倒挂持续达到第 {th} 个交易日（当前 {st} 日）", f"Inversion reached trading day {th} (now {st})")
    vv = cur.get("vvix")
    if vv and (vv["chg_pct"] or 0) >= 10 and r is not None and r >= 0.95:
        add(f"vvix_spike:{(q.get('vvix') or {}).get('last_bar_date')}", f"VVIX 单日上涨 {vv['chg_pct']:.1f}%（期限结构倒挂或接近倒挂）",
            f"VVIX +{vv['chg_pct']:.1f}% in a day near/at inversion")
    if cur["spx"]["new_low"]:
        add(f"spx_new_low:{q['spx']['last_bar_date']}", f"SPX 跌破近 20 日低点 {cur['spx']['low20']:,.2f}",
            f"SPX broke the 20-day low {cur['spx']['low20']:,.2f}")
    if prev and prev.get("ok") and (prev.get("level"), prev.get("action")) != (cur["level"], cur["action"]):
        k = "suspend" if cur["action"] == "suspend" else (f"add_{cur['spx']['zone']}" if cur["action"] == "add" else None)
        zh, en = CLASS_ALERT.get(k, ("", ""))
        add(f"class_{prev.get('level')}{prev.get('action')}_{cur['level']}{cur['action']}:{cur['generated_at']}",
            (zh + "。" if zh else "") + f"评级变化：Level {prev.get('level')}（{prev.get('action')}）→ Level {cur['level']}（{cur['action']}）",
            (en + " " if en else "") + f"Classification: Level {prev.get('level')} ({prev.get('action')}) → Level {cur['level']} ({cur['action']})")
    dx = cur.get("dxy")
    if dx and dx["chg_pct"] is not None and dx["trend3_pct"] is not None:
        risk = dx["chg_pct"] >= 0.5 and dx["trend3_pct"] >= 1.0 and (ts["state"] == "inverted" or ts["inversion_streak"] > 0)
        bottom = dx["chg_pct"] <= -0.5 and dx["trend3_pct"] <= -1.0 and lr is not None and lr["sessions_ago"] <= 5
        if risk or bottom:
            add(f"dxy_move:{(q.get('dxy') or {}).get('last_bar_date')}",
                f"DXY 单日 {dx['chg_pct']:+.2f}%、3 日 {dx['trend3_pct']:+.2f}%，" + ("与倒挂同时走强，风险加剧" if risk else "与倒挂解除同时走弱，支持底部判断"),
                f"DXY {dx['chg_pct']:+.2f}% (3d {dx['trend3_pct']:+.2f}%) " + ("strengthening with inversion — risk deteriorating" if risk else "weakening with resolution — supports bottom case"))
    return ev


# ---------------------------------------------------------------- chart

CHART_REQUIRED = ("spx", "vix", "vix3m", "vvix")
CHART_PRICE_FIELDS = ("open", "high", "low", "close")


def _finite_price(value) -> bool:
    return type(value) in (float, int) and math.isfinite(value)


def _chart_bars(series: dict, today: date) -> dict[date, dict]:
    by_date = {}
    for bar in series.get("bars", []):
        try:
            day = date.fromisoformat(bar["date"])
        except (KeyError, TypeError, ValueError):
            continue
        if day <= today and is_trading_day(day):
            by_date[day] = bar
    return {day: bar for day, bar in sorted(by_date.items())
            if _finite_price(bar.get("close")) and _finite_price(bar.get("low"))}


def _has_candle(bar: dict) -> bool:
    return (bar.get("raw_low", bar.get("low")) is not None
            and all(_finite_price(bar.get(field)) for field in CHART_PRICE_FIELDS)
            and bar["low"] <= min(bar["open"], bar["close"])
            and max(bar["open"], bar["close"]) <= bar["high"])


def _chart_quote_confirmed(series: dict, first_valid_at: datetime, now: datetime) -> bool:
    try:
        quote_at = datetime.fromisoformat(series.get("quote_time") or "")
    except (TypeError, ValueError):
        return False
    return quote_at.tzinfo is not None and first_valid_at <= quote_at <= now


def build_chart(data: dict, zones: dict | None, now: datetime) -> dict:
    """Return source candles with same-session closing signals replayed through each date."""
    now = now.astimezone(ET)
    today = now.date()
    bars = {key: _chart_bars(data.get(key) or {}, today) for key in SYMBOLS}
    spx_bars = bars["spx"]
    candles = [(index, day, bar) for index, (day, bar) in enumerate(spx_bars.items()) if _has_candle(bar)]
    equity_close = datetime.combine(today, close_time(today), ET)
    volatility_close = equity_close + timedelta(minutes=15)
    sessions = []
    for index, day, bar in candles[-120:]:
        is_final = day < today or (
            bar_is_final(day, now) and _chart_quote_confirmed(data["spx"], equity_close, now)
        )
        row = {"date": day.isoformat(), **{field: bar[field] for field in CHART_PRICE_FIELDS},
               "is_final": is_final, "signal": None}
        sessions.append(row)
        if not is_final or index < 20 or any(day not in bars[key] for key in CHART_REQUIRED):
            continue
        if day == today and any(not _chart_quote_confirmed(data[key], volatility_close, now)
                                for key in CHART_REQUIRED[1:]):
            continue
        # Live prices can postdate the candle or overwrite the daily close in normalize().
        replay_data = {
            key: {"symbol": SYMBOLS[key], "bars": [item for item_day, item in series.items() if item_day <= day]}
            for key, series in bars.items() if day in series
        }
        close_check = datetime.combine(day, time(17), ET)
        evaluation_time = min(close_check, now)
        if day == today and not _chart_quote_confirmed(data.get("dxy") or {}, close_check, now):
            replay_data.pop("dxy", None)
        snapshot = evaluate(replay_data, [], zones, evaluation_time)
        if not snapshot["ok"] or snapshot["term_structure"]["r_date"] != row["date"]:
            continue
        row["signal"] = {
            "level": snapshot["level"],
            "action": snapshot["action"],
            "zone": snapshot["spx"]["zone"],
            "r": snapshot["term_structure"]["r"],
            **{group: [{key: signal[key] for key in ("key", "zh", "en")}
                       for signal in snapshot["signals"][group] if signal["on"]]
               for group in ("positive", "negative")},
        }
    return {"source": (data.get("spx") or {}).get("source") or "Yahoo Finance",
            "basis": "daily_close_replay", "sessions": sessions}


def run(zones: dict | None = None) -> dict:
    data, errors = fetch_all()
    now = datetime.now(ET)
    snapshot = evaluate(data, errors, zones, now)
    snapshot["chart"] = build_chart(data, zones, now)
    return snapshot


if __name__ == "__main__":
    s = run()
    print(json.dumps({k: s.get(k) for k in ("level", "action", "confirmation", "session", "warnings")}, ensure_ascii=False))
    print(json.dumps(s["term_structure"] | {"history": "..."}, ensure_ascii=False))
    print(json.dumps(s["spx"] | {"history": "..."}, ensure_ascii=False))
    print(json.dumps({"vvix": s["vvix"], "dxy": s["dxy"], "quotes": s["quotes"]}, ensure_ascii=False))
    for g in ("positive", "negative"):
        print(g, [x["key"] for x in s["signals"][g] if x["on"]])
