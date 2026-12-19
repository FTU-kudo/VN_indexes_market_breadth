# tools/liquidity_scan.py
"""Phase-0 liquidity measurement: read-only, prints (and optionally writes) the numbers in docs/LIQUIDITY_SCAN.md.

Run:  python -m tools.liquidity_scan [--as-of YYYY-MM-DD] [--json path]

It does NOT write into data/ and does not feed the site: it exists so the scan numbers in the doc can be regenerated
after a data refresh. The production metrics live in backend/liquidity.py (Phase 1)."""
import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from backend import config as C
from backend.store import load_prices, read_json

AS_OF = pd.Timestamp("2026-12-18")   # overridden by --as-of
DAYS = C.TRADING_DAYS
LIMITS = {"HOSE": 0.07, "HNX": 0.10, "UPCOM": 0.15}
TOL = 0.002


def corwin_schultz(h, l, n=20):
    """Corwin-Schultz (2012) effective spread, mean over the last n 2-day windows, floored at 0, in bps."""
    if len(h) < n + 1:
        return None
    hl = np.log(h / l) ** 2
    beta = hl.iloc[:-1].to_numpy() + hl.iloc[1:].to_numpy()
    hi = np.maximum(h.iloc[:-1].to_numpy(), h.iloc[1:].to_numpy())
    lo = np.minimum(l.iloc[:-1].to_numpy(), l.iloc[1:].to_numpy())
    gamma = np.log(hi / lo) ** 2
    k = 3 - 2 * math.sqrt(2)
    alpha = (np.sqrt(2 * beta) - np.sqrt(beta)) / k - np.sqrt(np.maximum(gamma, 0) / k)
    s = 2 * (np.exp(alpha) - 1) / (1 + np.exp(alpha))
    s = np.maximum(s, 0.0)[-n:]
    return float(np.mean(s) * 1e4)


def metrics(df, exchange):
    df = df.loc[df.index <= AS_OF].tail(260)
    if len(df) < 25:
        return None
    c, h, l, v = df["c"], df["h"], df["l"], df["v"]
    tv = c * C.PRICE_UNIT_VND * v
    last20, last60, last120 = tv.tail(20), tv.tail(60), tv.tail(120)
    v20 = v.tail(20)
    ret = c.pct_change()
    med20 = float(last20.median())
    # share-level metrics
    zero_days = int((v20 <= 0).sum())
    chg0 = int((c.diff().tail(20) == 0).sum())
    vmed = float(v20.median()) if len(v20) else 0.0
    stale = int(((c.diff().tail(20) == 0) & (v.tail(20) < 0.05 * vmed)).sum())
    # Amihud: mean |ret| / tv on traded days, x 1e9
    mask = (last20 > 0) & ret.tail(20).notna()
    amihud = float((ret.tail(20)[mask].abs() / last20[mask]).mean() * 1e9) if mask.any() else None
    # limit locks in the last 5 sessions: move at the limit with little volume
    lim = LIMITS.get(exchange, np.nan)
    locks = 0
    if np.isfinite(lim):
        r5 = ret.tail(5)
        v5 = v.tail(5)
        for rr, vv in zip(r5, v5):
            if rr is not None and np.isfinite(rr) and abs(abs(rr) - lim) <= TOL and vv < 0.25 * vmed:
                locks += 1
    return {
        "med20": med20, "adv20": float(last20.mean()), "med60": float(last60.median()),
        "med120": float(last120.median()) if len(last120) >= 60 else None,
        "zero_days20": zero_days, "unchanged_days20": chg0, "stale_days20": stale,
        "amihud20": amihud,
        "cs_spread_bps": corwin_schultz(h.tail(21), l.tail(21)),
        "vol_concentration": float(v20.max() / v20.sum()) if v20.sum() > 0 else None,
        "cv_volume60": float(v.tail(60).std() / v.tail(60).mean()) if v.tail(60).mean() > 0 else None,
        "liq_trend": (med20 / float(last120.median())) if len(last120) >= 60 and float(last120.median()) > 0 else None,
        "limit_lock_days5": locks,
        "last_ret": float(ret.iloc[-1]) if np.isfinite(ret.iloc[-1]) else None,
        "bars": int(len(df)),
        "last_date": df.index[-1].strftime("%Y-%m-%d"),
        "traded_today": bool(v.iloc[-1] > 0),
    }


def tier(med20):
    if med20 is None or not np.isfinite(med20):
        return "NA"
    if med20 >= 50e9: return "L1"
    if med20 >= 10e9: return "L2"
    if med20 >= 2e9: return "L3"
    if med20 >= 0.5e9: return "L4"
    return "L5"


def main(argv: list[str] | None = None):
    global AS_OF
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", default="", help="evaluate this session (default: 2026-12-18, the last scan date)")
    ap.add_argument("--json", default="", help="also write the raw report here")
    args = ap.parse_args(argv)
    if args.as_of:
        AS_OF = pd.Timestamp(args.as_of)
    stocks = read_json(C.DATA / "stocks.json", [])
    eq = [s for s in stocks if s.get("type") in C.EQUITY_SYMBOL_TYPES]
    val = {r["symbol"]: r for r in (read_json(C.DATA / "valuation" / "snapshot.json", {}) or {}).get("rows", [])}
    out = {}
    for i, s in enumerate(eq, 1):
        sym, ex = s["symbol"], s.get("exchange", "")
        df = load_prices("stocks", sym)
        if df.empty:
            continue
        m = metrics(df, C.EXCHANGE_LABEL.get(ex, ex))
        if m is None:
            continue
        m["exchange"] = C.EXCHANGE_LABEL.get(ex, ex)
        mc = (val.get(sym) or {}).get("mcap")
        m["mcap"] = mc
        m["turnover_pct"] = (m["med20"] / mc * 100) if mc and mc > 0 else None
        m["days_to_exit_1bn"] = (1e9 / (0.1 * m["med20"])) if m["med20"] > 0 else None
        m["tier"] = tier(m["med20"])
        out[sym] = m
        if i % 300 == 0:
            print("scanned", i, flush=True)


    # ---- aggregates
    rep = {}
    for ex in ("HOSE", "HNX", "UPCOM"):
        sub = [v for v in out.values() if v["exchange"] == ex and v["med20"] > 0]
        vals = np.array([v["med20"] for v in sub])
        rep.setdefault("pct", {})[ex] = {f"p{q}": float(np.percentile(vals, q)) for q in (5, 10, 25, 50, 75, 90, 95, 99)}
        rep.setdefault("n", {})[ex] = len(sub)
        rep.setdefault("tiers", {})[ex] = {t: sum(1 for v in sub if v["tier"] == t) for t in ("L1", "L2", "L3", "L4", "L5")}
    allv = [v for v in out.values()]
    rep["tiers_all"] = {t: sum(1 for v in allv if v["tier"] == t) for t in ("L1", "L2", "L3", "L4", "L5", "NA")}
    rep["zero_vol_any"] = sum(1 for v in allv if v["zero_days20"] >= 1)
    rep["zero_vol_3plus"] = sum(1 for v in allv if v["zero_days20"] >= 3)
    rep["unchanged_3plus"] = sum(1 for v in allv if v["unchanged_days20"] >= 3)
    rep["stale_4plus"] = sum(1 for v in allv if v["stale_days20"] >= 4)
    rep["flat_today"] = sum(1 for v in allv if v["last_ret"] == 0.0)
    rep["flat_today_by_ex"] = {ex: sum(1 for v in allv if v["exchange"] == ex and v["last_ret"] == 0.0) for ex in ("HOSE", "HNX", "UPCOM")}
    rep["no_trade_today_by_ex"] = {ex: sum(1 for v in allv if v["exchange"] == ex and not v["traded_today"]) for ex in ("HOSE", "HNX", "UPCOM")}
    rep["stale_bar_by_ex"] = {ex: sum(1 for v in allv if v["exchange"] == ex and v["last_date"] < "2026-12-18") for ex in ("HOSE", "HNX", "UPCOM")}
    rep["n"] = len(allv)
    rep["cs_spread_pct"] = {f"p{q}": float(np.nanpercentile([v["cs_spread_bps"] for v in allv if v["cs_spread_bps"] is not None], q)) for q in (10, 50, 90)}
    rep["amihud_pct"] = {f"p{q}": float(np.nanpercentile([v["amihud20"] for v in allv if v["amihud20"] is not None], q)) for q in (10, 50, 90)}
    rep["days_to_exit_1bn_over5"] = sum(1 for v in allv if (v["days_to_exit_1bn"] or 0) > 5)
    rep["turnover_pct_median"] = float(np.nanmedian([v["turnover_pct"] for v in allv if v["turnover_pct"] is not None]))

    # ---- gate impact on the live classes
    snap = json.load(open("data/signals/snapshot.json"))
    classes = {}
    for r in snap["rows"]:
        if r["signal"] is None:
            continue
        m = out.get(r["symbol"])
        if not m:
            continue
        classes.setdefault(r["signal"], []).append({
            "symbol": r["symbol"], "tier": m["tier"], "med20": m["med20"],
            "adv20_vnd": r["adv20_vnd"], "warn": [w["code"] for w in r["warnings"]],
            "flat": m["last_ret"] == 0.0, "cs": m["cs_spread_bps"], "d2e": m["days_to_exit_1bn"],
        })
    rep["class_tiers"] = {k: {t: sum(1 for x in v if x["tier"] == t) for t in ("L1", "L2", "L3", "L4", "L5")} for k, v in classes.items()}
    bull = classes.get("strong_bullish", []) + classes.get("bullish", [])
    rep["bullish_total"] = len(bull)
    rep["bullish_L4L5"] = sum(1 for x in bull if x["tier"] in ("L4", "L5"))
    rep["bullish_flagged"] = sum(1 for x in bull if any(w in ("ILLIQUID", "LOW_LIQUIDITY") for w in x["warn"]))
    rep["bullish_flat"] = sum(1 for x in bull if x["flat"])
    rep["sb_removed_examples"] = sorted([x for x in classes.get("strong_bullish", []) if x["tier"] in ("L4", "L5")],
                                        key=lambda x: -x["med20"])[:12]

    # ---- index overlap
    cons = json.load(open("data/constituents.json")).get("indexes", {})
    for idx in ("VN30", "VN100", "HNX30"):
        members = cons.get(idx, [])
        tiers = [out[s]["tier"] for s in members if s in out]
        rep.setdefault("index_tiers", {})[idx] = {t: tiers.count(t) for t in ("L1", "L2", "L3", "L4", "L5")}

    # ---- market-level: total traded value and index volume vs stock sum
    hoses = [r["symbol"] for r in snap["rows"] if r.get("exchange") == "HOSE"]
    tv_by_date, vol_by_date = {}, {}
    for sym in hoses[:600]:
        df = load_prices("stocks", sym).loc[lambda d: d.index <= AS_OF].tail(260)
        if df.empty:
            continue
        tv = df["c"] * C.PRICE_UNIT_VND * df["v"]
        for d, x in tv.items():
            tv_by_date[d] = tv_by_date.get(d, 0.0) + float(x)
            vol_by_date[d] = vol_by_date.get(d, 0.0) + float(df["v"].loc[d])
    vn = load_prices("indexes", "VNINDEX").loc[lambda d: d.index <= AS_OF].tail(260)
    series = pd.Series({d: tv_by_date[d] for d in sorted(tv_by_date)})
    rep["market_tv_bn_last"] = float(series.iloc[-1] / 1e9)
    rep["market_tv_bn_p20"] = float(series.tail(250).quantile(0.2) / 1e9)
    rep["market_tv_bn_median"] = float(series.tail(250).median() / 1e9)
    rep["market_tv_pctile_now"] = float((series.tail(250) < series.iloc[-1]).mean() * 100)
    last = max(vol_by_date)
    rep["hose_sum_volume_last"] = vol_by_date[last]
    rep["vnindex_volume_last"] = float(vn["v"].loc[last]) if last in vn.index else None
    rep["hose_sum_tv_bn_last"] = tv_by_date[last] / 1e9
    rep["hose_n_symbols"] = len(hoses)
    # index volume vs the sum of the stock volumes we store, over 20 sessions
    pairs = [(float(vn["v"].loc[d]), vol_by_date[d]) for d in sorted(vol_by_date)[-20:] if d in vn.index]
    rep["index_vs_stocksum_vol_ratio_20d"] = [round(a / b, 3) for a, b in pairs if b > 0][-20:]
    rep["vn100_l4"] = sorted([(s_, out[s_]["med20"] / 1e9) for s_ in cons.get("VN100", []) if s_ in out and out[s_]["tier"] in ("L4", "L5")])

    if args.json:
        Path(args.json).write_text(json.dumps(rep, indent=1, default=float))
    print(json.dumps(rep, indent=1, default=float))
    print(json.dumps({k: rep[k] for k in ("n", "tiers_all", "bullish_total", "bullish_L4L5", "bullish_flagged")}, indent=1))


if __name__ == "__main__":
    raise SystemExit(main())
