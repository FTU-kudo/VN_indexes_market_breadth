# backend/calculate_signals.py
"""I/O for the Signal Analysis tab: load the stored prices, statements and fundamentals, run the pure engine in
backend/signals.py, write the compact JSON files in data/signals/.

  python -m backend.calculate_signals                      # latest session
  python -m backend.calculate_signals --date 2026-06-30    # evaluate an earlier session (uses only data known then)
  python -m backend.calculate_signals --symbols VCB,HPG    # debug subset

Outputs (deterministic, no run timestamps - only `as_of`; every file goes through store.write_if_changed, so an
unchanged input leaves the repository byte-identical):
  data/signals/snapshot.json        one row per stock for `as_of` (score, class, families, setups, warnings, drivers)
  data/signals/summary.json         counts, sector heat, top opportunities/risks, regime history
  data/signals/changes.json         what changed versus the previous session
  data/signals/score_history.json   last 120 sessions of scores (integers, -1 = not available)
  data/liquidity/daily/<date>.json  append-only daily liquidity snapshot (method 1.2.0, section 6.3)
  data/signals/validation.json      written by backend/signals_backtest.py, never touched here

Warnings never move the score silently: a critical warning caps the class at Neutral and the UI shows both numbers.
"""
from __future__ import annotations

import argparse
import csv
import logging
import math
import sys
from collections import Counter
from datetime import date
from typing import Mapping

import numpy as np
import pandas as pd

from . import config as C
from . import liquidity as L
from . import signals as S
from .classification import SECTOR_INDEX_NAMES, load_classification, read_reference
from .store import load_prices, read_json, write_if_changed
from .universe import load_universe

log = logging.getLogger("signals")
SECTOR_INDEX_CODES = ("VNFIN", "VNIT", "VNCOND", "VNCONS", "VNENE", "VNHEAL", "VNIND", "VNMAT", "VNREAL", "VNUTI")
FUND_COLS = ("ni_ttm", "ni_ttm_prev4", "equity", "shares", "liabilities", "assets", "rev_ttm", "rev_ttm_prev4",
             "operating_profit_ttm", "interest_expense_ttm", "_filing_age_days")
SECTOR_RELATIVE = {"earnings_yield", "pb_inv", "roe_ttm", "pe_own_pct", "pb_own_pct"}
# Raw panels kept after ranking because the warning texts and the stock detail read them; everything else is
# released to keep the run inside the memory budget.
KEEP_AFTER_RANK = {"ni_growth_yoy", "margin_trend", "mfi_14", "obv_slope20", "ret_20",
                   "_pe", "_pb", "_ni_ttm", "_equity", "_liabilities"}


def rss_mb() -> int:
    """Resident memory of this process in MiB (logged so the workflow budget stays visible)."""
    try:
        with open("/proc/self/status", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) // 1024
    except OSError:
        pass
    return -1


# --------------------------------------------------------------------------------------------- inputs
def read_entity_overrides() -> dict[str, str]:
    """Optional data/reference/entity_types.csv with columns symbol,entity_type (an owner override)."""
    p = C.SIGNAL_REFERENCE_ENTITY_TYPES
    if not p.exists():
        return {}
    out: dict[str, str] = {}
    with p.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            sym = (row.get("symbol") or row.get("ticker") or "").strip().upper()
            typ = (row.get("entity_type") or row.get("type") or "").strip().lower()
            if sym and typ in S.ENTITY_TYPES:
                out[sym] = typ
    return out


def load_symbol_data(symbols: list[str], end: pd.Timestamp, window: pd.DatetimeIndex,
                     overrides: dict[str, str]) -> tuple[dict[str, pd.DataFrame], dict, dict, dict, dict, dict, dict]:
    """Prices (window), per-symbol quarter tables, entity types/evidence, share counts, sector codes and bar metadata.

    The quarter tables (one small DataFrame per symbol) are returned instead of the as-of arrays: the caller
    projects them onto whichever calendar it needs, which keeps the backtest's memory flat.
    """
    prices: dict[str, pd.DataFrame] = {}
    meta: dict[str, dict] = {}
    fund_q: dict[str, pd.DataFrame] = {}
    entity: dict[str, str] = {}
    evidence: dict[str, list[str]] = {}
    shares_latest: dict[str, float] = {}
    sector_code: dict[str, str] = {}
    uni = load_universe().set_index("symbol")
    for i, sym in enumerate(symbols, 1):
        df = load_prices("stocks", sym)
        if df.empty:
            continue
        df = df.loc[df.index <= end]
        if df.empty:
            continue
        meta[sym] = {"first_bar": df.index[0].strftime("%Y-%m-%d"), "bars": int(len(df))}
        df = df.tail(len(window))
        prices[sym] = df
        if sym in uni.index:
            ps = uni.at[sym, "primary_sector"]
            if isinstance(ps, str) and ps in SECTOR_INDEX_CODES:
                sector_code[sym] = ps
        f = read_json(C.DATA / "fundamentals" / f"{sym}.json") or {}
        st = read_json(C.DATA / "statements" / f"{sym}.json") or {}
        etype, ev = S.detect_entity_type(st, override=overrides.get(sym))
        entity[sym], evidence[sym] = etype, ev
        q = S.symbol_fundamentals(f.get("quarters", []), S.statement_facts(st),
                                  cumulative=bool(f.get("cumulative")) or C.FUND_CUMULATIVE)
        fund_q[sym] = q
        sh = q["shares"].dropna() if "shares" in q and len(q) else pd.Series(dtype="float64")
        if len(sh):
            shares_latest[sym] = float(sh.iloc[-1])
        if i % 300 == 0:
            log.info("loaded %d/%d symbols", i, len(symbols))
    return prices, fund_q, entity, evidence, shares_latest, sector_code, meta


def panels_from_prices(prices: dict[str, pd.DataFrame], index: pd.DatetimeIndex) -> dict[str, pd.DataFrame]:
    out = {}
    for k in "ohlcv":
        out[k] = pd.DataFrame({s: df[k] for s, df in prices.items()}).reindex(index).astype("float64")
    return out


# --------------------------------------------------------------------------------------------- helpers
def rnd(x, nd: int = 4):
    if x is None or isinstance(x, (str, bool)):
        return x
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if not math.isfinite(v) else round(v, nd)


def drivers_for(sym: str, entity_type: str, pct: dict[str, pd.DataFrame], at: pd.Timestamp) -> list[dict]:
    """Top contributions to the composite: family weight x factor weight x (percentile - 50)."""
    fw = S.family_weights(entity_type)
    out = []
    for fam, factors in fw.items():
        for name, wt in factors.items():
            panel = pct.get(name)
            if panel is None or sym not in panel.columns or at not in panel.index:
                continue
            v = panel.at[at, sym]
            if v is None or not np.isfinite(v):
                continue
            contribution = C.SIGNAL_FAMILY_WEIGHTS.get(fam, 0.0) * wt * (float(v) - 50.0)
            out.append({"factor": name, "family": fam, "percentile": round(float(v), 1),
                        "contribution": round(contribution, 2)})
    out.sort(key=lambda d: -abs(d["contribution"]))
    return out[:6]


def sector_rank_map(rows: list[dict]) -> dict[str, int]:
    """Dense rank (1 = best) inside each named sector; 'Unclassified' gets no sector rank."""
    by: dict[str, list[tuple[float, str]]] = {}
    for r in rows:
        if r.get("score") is None or r["sector"] == C.UNCLASSIFIED:
            continue
        by.setdefault(r["sector"], []).append((r["score"], r["symbol"]))
    out = {}
    for sec, items in by.items():
        items.sort(key=lambda x: (-x[0], x[1]))
        for i, (_, sym) in enumerate(items, 1):
            out[sym] = i
    return out


def json_rows_at(panel: dict[str, pd.DataFrame], at: pd.Timestamp) -> dict[str, pd.Series]:
    return {k: v.loc[at] for k, v in panel.items() if at in v.index}


LIQ_ROW_FIELDS = ("liq_tier", "median_value_vnd", "median_value_120_vnd", "turnover_pct", "days_to_exit",
                  "exit_difficult", "spread_bps", "volume_concentration", "stale_days_20", "liq_trend",
                  "limit_locked", "lock_days_5", "liq_score", "cost_bps")


def liquidity_row(liq: pd.DataFrame | None, sym: str) -> dict:
    """The additive per-symbol liquidity fields of one snapshot row (method 1.2.0); None where not measured."""
    if liq is None or sym not in liq.index:
        return {k: None for k in LIQ_ROW_FIELDS}
    r = liq.loc[sym]
    out = {}
    for k in LIQ_ROW_FIELDS:
        v = r.get(k)
        if isinstance(v, np.generic):
            v = v.item()
        if isinstance(v, float) and not math.isfinite(v):
            v = None
        out[k] = v
    return out


def liq_row_dict(liq: pd.DataFrame | None, sym: str) -> dict:
    """`liquidity.liquidity_warnings` input for one symbol (aliases the warning code reads)."""
    row = liquidity_row(liq, sym)
    row["tier"] = row["liq_tier"]
    row["trend"] = row["liq_trend"]
    row["stale_days"] = row["stale_days_20"]
    row["lock_days"] = row["lock_days_5"]
    if row["days_to_exit"] is None:
        row["days_to_exit"] = math.inf if row["liq_tier"] != "NA" else None
    return row

LIQ_METRIC_WINDOW = 130     # sessions read for the 1.2.0 metrics: enough for median(120) without touching the panels


def liquidity_metrics(P: dict[str, pd.DataFrame], as_of: pd.Timestamp, exchange: Mapping[str, str],
                      mcap_bn: Mapping[str, float] | None = None) -> pd.DataFrame:
    """Per-symbol liquidity metrics for `as_of` (method 1.2.0).

    Reads only the last `LIQ_METRIC_WINDOW` sessions of the panel, so the cost is one 130-row window rather than the
    whole 1,560-bar history. Returns one row per symbol with the tier, the median traded value (VND), days to exit,
    the spread estimate, concentration, staleness, the liquidity score, the assumed round-trip cost and net_score.
    Everything here is descriptive: no column of this frame enters the composite score.
    """
    c = P["c"].tail(LIQ_METRIC_WINDOW).astype("float64")
    h = P["h"].tail(LIQ_METRIC_WINDOW).astype("float64")
    lo = P["l"].tail(LIQ_METRIC_WINDOW).astype("float64")
    v = P["v"].tail(LIQ_METRIC_WINDOW).astype("float64")
    med20 = L.median_value(c, v).loc[as_of]
    med120 = L.median_value(c, v, window=120).loc[as_of]
    zero20 = L.zero_volume_days(v).loc[as_of]
    stale20 = L.stale_days(c).loc[as_of]
    conc = L.volume_concentration(v).loc[as_of]
    spread = L.corwin_schultz_spread(h, lo).loc[as_of]
    trend = L.trend_ratio(med20, med120)
    sigma = c.pct_change().tail(60).std(ddof=1)
    limits = L.limit_frame(c.columns, exchange)
    locks = L.lock_count(h, lo, c, c.shift(1), limits, volume=v).loc[as_of]
    rows = {}
    for sym in c.columns:
        med = float(med20.get(sym)) if med20.get(sym) is not None and np.isfinite(med20.get(sym, np.nan)) else None
        dte = L.days_to_exit(med)
        tier = L.tier(med)
        cost = L.roundtrip_cost_bps(None if not np.isfinite(sigma.get(sym, np.nan)) else float(sigma.get(sym)),
                                   C.LIQ_PARTICIPATION)
        rows[sym] = {
            "liq_tier": tier,
            "median_value_vnd": None if med is None else round(med, 0),
            "median_value_120_vnd": rnd(med120.get(sym), 0),
            "turnover_pct": (round(med / (mcap_bn[sym] * 1e9) * 100, 4)
                             if med and mcap_bn and mcap_bn.get(sym) else None),
            "days_to_exit": None if not np.isfinite(dte) else round(dte, 2),
            "exit_difficult": bool(not np.isfinite(dte) or dte > C.LIQ_EXIT_WARN_DAYS),
            "spread_bps": rnd(spread.get(sym), 1),
            "volume_concentration": rnd(conc.get(sym), 3),
            "stale_days_20": None if not np.isfinite(stale20.get(sym, np.nan)) else int(stale20.get(sym)),
            "zero_days_20": None if not np.isfinite(zero20.get(sym, np.nan)) else int(zero20.get(sym)),
            "liq_trend": rnd(trend.get(sym), 3),
            "limit_locked": bool(locks.get(sym, 0) >= 1),
            "lock_days_5": int(locks.get(sym, 0)) if np.isfinite(locks.get(sym, np.nan)) else 0,
            "liq_score": L.liq_score(med, dte, zero20.get(sym), stale20.get(sym), conc.get(sym)),
            "cost_bps": round(float(cost), 1),
        }
    return pd.DataFrame.from_dict(rows, orient="index").reindex(c.columns)

# --------------------------------------------------------------------------------------------- main pipeline
def build(as_of_arg: str = "", symbols_arg: str = "") -> dict:
    stocks = read_json(C.DATA / "stocks.json", []) or []
    eq = [s for s in stocks if s.get("type") in C.EQUITY_SYMBOL_TYPES]
    if not eq:
        raise SystemExit("no equities in data/stocks.json - run collect_data first")
    bench = load_prices("indexes", C.BENCHMARK)
    if bench.empty:
        raise SystemExit(f"no {C.BENCHMARK} prices - cannot build a trading calendar")
    master = bench.index
    if as_of_arg:
        cut = master[master <= pd.Timestamp(as_of_arg)]
        if not len(cut):
            raise SystemExit(f"{as_of_arg} is before the first benchmark bar")
        as_of = cut[-1]
    else:
        as_of = master[-1]
    window = master[master <= as_of][-C.SIGNAL_HISTORY_BARS:]
    log.info("calendar %s .. %s (%d sessions in the window)", window[0].date(), as_of.date(), len(window))

    overrides = read_entity_overrides()
    wanted = [s["symbol"] for s in eq]
    if symbols_arg:
        want = {x.strip().upper() for x in symbols_arg.split(",") if x.strip()}
        wanted = [s for s in wanted if s in want] or sorted(want)
    prices, fund_q, entity, evidence, shares_latest, sector_code, meta = load_symbol_data(wanted, as_of, window, overrides)
    fund = {s: S.asof_columns(window, q, FUND_COLS) for s, q in fund_q.items()}
    if not prices:
        raise SystemExit("no stored prices for any symbol")
    exchange = {s["symbol"]: C.EXCHANGE_LABEL.get(s["exchange"], s["exchange"]) for s in eq}
    cls = load_classification().set_index("symbol")
    # classification.py picks the *largest* index a stock belongs to, so thematic indexes can win over the real
    # sector (FPT ended up in "VNDIAMOND"). Only real ICB sector names (or an owner-supplied sectors.csv) are
    # treated as sectors here; anything else becomes Unclassified so it can never form a pseudo-sector group.
    valid_sectors = set(SECTOR_INDEX_NAMES.values())
    ref = read_reference()
    sector_of: dict[str, str] = {}
    for sym in prices:
        sec = cls.at[sym, "sector"] if sym in cls.index else C.UNCLASSIFIED
        sector_of[sym] = sec if (sec in valid_sectors or sym in ref) else C.UNCLASSIFIED
    group_of = {s: (cls.at[s, "group"] if s in cls.index else C.UNCLASSIFIED) for s in prices}

    P = {k: v.astype("float32") for k, v in panels_from_prices(prices, window).items()}
    bench_close = bench["c"].reindex(window).astype("float64")
    sector_closes = {}
    for code in SECTOR_INDEX_CODES:
        df = load_prices("indexes", code)
        if not df.empty:
            sector_closes[code] = df["c"].loc[df.index <= as_of].tail(len(window))

    log.info("computing factor panels (rss %d MB)", rss_mb())
    panels = S.compute_panels(P, bench=bench_close, sector_closes=sector_closes, sector_of=sector_code,
                              fund=fund, shares_latest=shares_latest, exchange=exchange, dtype="float32")
    # float32 halves the retained memory of ~50 date x symbol panels; percentiles do not need double precision.
    # Converted key by key so the float64 original is released before the next one is copied.
    for k in list(panels):
        panels[k] = panels[k].astype("float32")
    c = P["c"]
    eligible = S.eligible_panel(c)
    log.info("ranking factors (rss %d MB)", rss_mb())
    pct: dict[str, pd.DataFrame] = {}
    for f in S.FACTORS:
        raw = panels.get(f.name)
        if raw is None:
            continue
        pct[f.name] = S.rank_factor(raw, f.direction, eligible, sector_of,
                                    sector_relative=f.name in SECTOR_RELATIVE)
        if f.name not in KEEP_AFTER_RANK:
            panels.pop(f.name, None)
        pct[f.name] = pct[f.name].astype("float32")
    log.info("ranks done (rss %d MB)", rss_mb())

    # ---- false-breakout guard (method 1.1.0): a volatility spike on a tape below 3 bn VND is not accumulation, so
    # the two volume-derived flow factors are pulled halfway to neutral for those dates/names before weighting.
    adv, adv_vol, zero_days = panels["adv20"], panels["adv20_vol"], panels["zero_volume_days"]
    guard = S.false_breakout_mask(panels.get("hv_ratio"), adv)
    if guard.any().any():
        pct = S.damp_percentiles(pct, guard, ("volume_pressure", "obv_slope20"))
        log.info("false-breakout guard damped volume factors on %d symbol-days", int(guard.to_numpy().sum()))

    fam_score, fam_avail = S.score_families(pct, entity)
    score, total_share = S.composite_score(fam_score, fam_avail)

    # ---- market regime (breadth composite + VNINDEX vs its 200-day average)
    bm = read_json(C.DATA / "breadth" / "MARKET.json", {}) or {}
    comp = pd.Series(bm.get("series", {}).get("composite", []), index=pd.to_datetime(bm.get("dates", [])))
    vn_sma200 = bench_close.rolling(200, min_periods=200).mean()
    regime_hist = S.regime_series(comp, bench_close, vn_sma200).reindex(window)
    regime = str(regime_hist.iloc[-1]) if len(regime_hist) else "neutral"

    # ---- liquidity, eligibility and warnings
    halted = S.halted_panel(c)
    tier_now = S.liquidity_tier(adv.loc[as_of])
    band_now = S.liquidity_band(adv.loc[as_of], adv_vol.loc[as_of], zero_days.loc[as_of])
    # ---- method 1.2.0: median-based tiers, exit cost, market regime and the hard gate
    val = (read_json(C.DATA / "valuation" / "snapshot.json", {}) or {}).get("rows", []) or []
    mcap_bn = {r["symbol"]: r["mcap"] / 1e9 for r in val if r.get("mcap") and r.get("symbol")}
    liq = liquidity_metrics(P, as_of, exchange, mcap_bn)
    hose_cols = [s for s in c.columns if exchange.get(s) == "HOSE"]
    mkt_series = (P["c"][hose_cols].astype("float64") * C.PRICE_UNIT_VND * P["v"][hose_cols].astype("float64")).sum(axis=1, min_count=1)
    market = L.market_state(mkt_series.loc[:as_of])
    locked_now = liq["limit_locked"].reindex(c.columns).fillna(False).astype(bool)
    flags = S.warning_flags(c, P["o"], P["h"], P["l"], P["v"], exchange, entity, adv, zero_days, halted,
                            adv_vol=adv_vol, fund=fund, pe=panels.get("_pe"), pb=panels.get("_pb"),
                            sector_of=sector_of)

    # ---- classes: hysteresis -> regime downgrade -> caps (critical warning, untradeable)
    classes = S.apply_hysteresis(score)
    classes = S.downgrade_for_regime(classes, regime_hist)
    critical_today = pd.DataFrame(False, index=[as_of], columns=c.columns)
    for code in S.CRITICAL:
        if code in flags and as_of in flags[code].index:
            critical_today.loc[as_of] = critical_today.loc[as_of] | flags[code].loc[as_of].fillna(False)
    cap = pd.DataFrame(-1, index=[as_of], columns=c.columns)
    cap.loc[as_of, critical_today.loc[as_of]] = 2
    untradeable = (tier_now.reindex(c.columns) == "untradeable").fillna(False)
    cap.loc[as_of, untradeable] = 2
    classes.loc[[as_of]] = S.apply_caps(classes.loc[[as_of]], cap)
    # `class_before_gate` is the class the 1.1.0 pipeline would have shown: after the critical and untradeable caps,
    # before the liquidity gate. The UI can therefore print "Bullish (capped from Strong bullish)" honestly.
    class_before_gate = classes.loc[[as_of]].copy()
    gated, gate_cap, gate_reason = S.liquidity_gate_panel(classes.loc[[as_of]], liq["liq_tier"],
                                                          band_now, halted.loc[as_of].fillna(False), locked_now)
    classes.loc[[as_of]] = S.apply_caps(gated, gate_cap)
    days = S.days_in_class(classes)

    # ---- per-stock rows for `as_of`
    last = json_rows_at(panels, as_of)
    ctx = S.setup_context(panels)
    rs50_pct = pct.get("rs_50").loc[as_of] if "rs_50" in pct else None
    setups = S.setup_flags(ctx, rs50_pct)
    conf = S.confidence_score(score, total_share, fam_score, tier_now.to_dict(), entity, regime_hist)
    conf.loc[as_of] = S.apply_liquidity_confidence_penalty(conf.loc[as_of], band_now)
    prev_close = c.shift(1).loc[as_of]
    bars = S.bar_count_panel(c).loc[as_of]
    first_bar = {s: meta[s]["first_bar"] for s in meta}
    total_bars = {s: meta[s]["bars"] for s in meta}

    detail = dict(panels)
    for alias, src in (("ni_ttm", "_ni_ttm"), ("equity", "_equity"), ("liabilities", "_liabilities")):
        if src in panels:
            detail[alias] = panels[src]
    rows: list[dict] = []
    excluded: Counter = Counter()
    for sym in c.columns:
        cls_i = int(classes.at[as_of, sym]) if pd.notna(classes.at[as_of, sym]) else -1
        sc = score.at[as_of, sym]
        sc = None if sc is None or not np.isfinite(sc) else round(float(sc), 2)
        reason = None
        if bool(halted.at[as_of, sym]):
            reason = "halted"
            cls_i = -1
        elif total_bars.get(sym, 0) < C.SIGNAL_MIN_BARS_TECHNICAL:
            reason = "insufficient_history"
            cls_i = -1
        elif sc is None:
            reason = "insufficient_data"
            cls_i = -1
        if cls_i < 0 and reason is None:
            reason = "insufficient_data"
        if reason:
            excluded[reason] += 1
        ws = S.warning_details(sym, flags, as_of, detail, entity.get(sym, "other"))
        adv_vnd = adv.at[as_of, sym] if as_of in adv.index else None
        adv_shares = adv_vol.at[as_of, sym] if as_of in adv_vol.index else None
        dead = zero_days.at[as_of, sym] if as_of in zero_days.index else None
        if S.exit_risk_applies(adv_vnd, cls_i) and not any(w["code"] == "EXIT_RISK" for w in ws):
            spec = S.WARNING_BY_CODE["EXIT_RISK"]
            ws = ws + [{"code": "EXIT_RISK", "severity": spec["severity"],
                        "text": f"Bearish or avoid with ADV20 of {S._fmt_vnd(adv_vnd)}: too thin to exit a position in size.",
                        "value": None if adv_vnd is None else round(float(adv_vnd), 0)}]

        have = {w["code"] for w in ws}
        extra = [w for w in L.liquidity_warnings(liq_row_dict(liq, sym), band=band_now.get(sym), class_index=cls_i)
                 if w["code"] not in have]
        if extra:
            ws = ws + extra
        ws.sort(key=lambda w: ({"critical": 0, "warning": 1, "info": 2}[w["severity"]], w["code"]))
        close = last["close"] if "close" in last else None
        close = close.get(sym) if close is not None else None
        pc = prev_close.get(sym) if prev_close is not None else None
        chg = (float(close) / float(pc) - 1) * 100 if close and pc and np.isfinite(pc) and pc > 0 else None
        cap_reason = None
        if bool(critical_today.at[as_of, sym]):
            cap_reason = "critical_warning"
        elif gate_reason.get(sym):
            cap_reason = str(gate_reason.get(sym))
        elif bool(untradeable.get(sym, False)):
            cap_reason = "untradeable"
        rows.append({
            "symbol": sym,
            "exchange": exchange.get(sym),
            "sector": sector_of.get(sym, C.UNCLASSIFIED),
            "group": group_of.get(sym, C.UNCLASSIFIED),
            "entity_type": entity.get(sym, "other"),
            "close": rnd(close, 2),
            "chg_pct": rnd(chg, 2),
            "adv20_vnd": rnd(adv_vnd, 0),
            "adv20_vol": rnd(adv_shares, 0),
            "zero_vol_days_20": None if dead is None or not np.isfinite(dead) else int(dead),
            "liquidity_band": band_now.get(sym, "unknown"),
            **liquidity_row(liq, sym),
            "net_score": L.net_score(sc, None if sym not in liq.index else liq.at[sym, "cost_bps"]),
            "class_before_gate": (S.CLASSES[int(class_before_gate.at[as_of, sym])]
                                   if pd.notna(class_before_gate.at[as_of, sym]) and int(class_before_gate.at[as_of, sym]) >= 0 else None),
            "gate_reason": gate_reason.get(sym),
            "score": sc,
            "signal": S.CLASSES[cls_i] if cls_i >= 0 else None,
            "confidence": rnd(conf.at[as_of, sym], 0) if sc is not None else None,
            "days_in_signal": int(days.at[as_of, sym]) if cls_i >= 0 else None,
            "sub": {fam: (None if not np.isfinite(fam_score[fam].at[as_of, sym]) else round(float(fam_score[fam].at[as_of, sym]), 1))
                    for fam in S.FAMILIES},
            "setups": [code for code, ser in setups.items() if bool(ser.get(sym, False))],
            "warnings": ws,
            "drivers": drivers_for(sym, entity.get(sym, "other"), pct, as_of),
            "data_quality": {
                "bars": int(total_bars.get(sym, 0)),
                "first_bar": first_bar.get(sym),
                "filing_age_days": rnd(last.get("filing_age_days", pd.Series(dtype="float64")).get(sym), 0),
                "liquidity": tier_now.get(sym, "unknown"),
                "has_fundamentals": bool(np.isfinite(fund.get(sym, {}).get("ni_ttm", np.array([np.nan]))).any()),
                "sector_ranked": sector_of.get(sym, C.UNCLASSIFIED) != C.UNCLASSIFIED,
                "bars_in_window": 0 if not np.isfinite(bars.get(sym, 0)) else int(bars.get(sym, 0)),
                "entity_evidence": evidence.get(sym, [])[:3],
                "completeness": round(float(total_share.at[as_of, sym]) if np.isfinite(total_share.at[as_of, sym]) else 0.0, 2),
            },
            "excluded_reason": reason,
            "signal_cap": cap_reason,
        })

    log.info("rows built (rss %d MB)", rss_mb())
    # ranks
    ranked = sorted([r for r in rows if r["score"] is not None], key=lambda r: (-r["score"], r["symbol"]))
    market_rank = {r["symbol"]: i for i, r in enumerate(ranked, 1)}
    sector_rank = sector_rank_map(rows)
    for r in rows:
        r["rank"] = {"market": market_rank.get(r["symbol"]), "sector": sector_rank.get(r["symbol"])}

    rows.sort(key=lambda r: r["symbol"])
    return {
        "as_of": as_of, "window": window, "rows": rows, "excluded": excluded, "entity": entity,
        "score": score, "classes": classes, "fam_score": fam_score, "adv": adv, "tier": tier_now,
        "regime": regime, "regime_hist": regime_hist, "bench_close": bench_close,
        "composite": comp, "flags": flags, "total": len(c.columns), "sector_of": sector_of,
        "critical_today": critical_today, "liq": liq, "market": market,
        "gate": gate_reason, "class_before_gate": class_before_gate,
    }


# --------------------------------------------------------------------------------------------- outputs
def liquidity_block(res: dict) -> dict:
    """Market-level liquidity block: the regime, the tier census and what the gate did (method 1.2.0).

    One place for the numbers the UI shows in the market card and the validation card. `tiers` counts the whole
    universe, `gate` counts the labels the hard gate changed, so the before/after is visible without a diff.
    """
    liq = res.get("liq")
    tiers = Counter(liq["liq_tier"].tolist()) if liq is not None and len(liq) else Counter()
    rows = res["rows"]
    before = sum(1 for r in rows if r.get("class_before_gate") in ("bullish", "strong_bullish"))
    after = sum(1 for r in rows if r.get("signal") in ("bullish", "strong_bullish"))
    reasons = Counter(r["gate_reason"] for r in rows if r.get("gate_reason"))
    market = res.get("market") or {}
    return {
        "market": {**market, "dry": market.get("state") == "thin",
                    "warning": "MARKET_LIQUIDITY_DRY" if market.get("state") == "thin" else None},
        "tiers": {t: int(tiers.get(t, 0)) for t in C.LIQ_TIERS},
        "tier_edges_vnd": {name: edge for name, edge in C.LIQ_TIER_EDGES_VND},
        "gate": {"bullish_before": before, "bullish_after": after,
                  "capped": int(sum(reasons.values())), "reasons": dict(sorted(reasons.items()))},
        "assumptions": {"position_vnd": C.LIQ_POSITION_VND, "participation": C.LIQ_PARTICIPATION,
                         "impact_coef": C.LIQ_IMPACT_COEF,
                         "note": "ASSUMPTION - VERIFY: position size, participation cap and impact coefficient"},
    }


def liquidity_daily_payload(res: dict) -> dict:
    """The append-only daily liquidity snapshot (method 1.2.0, section 6.3; approved by the owner in round 10).

    One file per session under `data/liquidity/daily/<as_of>.json`, columnar so it stays small, written through
    `store.write_if_changed` so a re-run on the same data is byte-identical. It exists because the tier and the
    exit cost cannot be reconstructed later: `close` is split-adjusted and `volume` is not (docs/LIQUIDITY_SCAN.md
    4.1), so `close x volume` in 2010 is not the traded value of 2010. History for the backtest starts here.
    """
    liq = res["liq"]
    fields = ["liq_tier", "median_value_vnd", "days_to_exit", "liq_score", "spread_bps", "zero_days_20",
              "stale_days_20", "volume_concentration"]
    symbols = list(liq.index)
    data = []
    for sym in symbols:
        row = liquidity_row(liq, sym)
        data.append([row.get(f) for f in fields])
    return {"as_of": res["as_of"].strftime("%Y-%m-%d"), "method_version": C.SIGNAL_METHOD_VERSION,
            "window_sessions": C.LIQ_WINDOW,
            "tier_edges_vnd": {name: edge for name, edge in C.LIQ_TIER_EDGES_VND},
            "assumptions": {"position_vnd": C.LIQ_POSITION_VND, "participation": C.LIQ_PARTICIPATION,
                            "note": "ASSUMPTION - VERIFY"},
            "fields": fields, "symbols": symbols, "rows": data}


def snapshot_payload(res: dict) -> dict:
    return {
        "as_of": res["as_of"].strftime("%Y-%m-%d"),
        "method_version": C.SIGNAL_METHOD_VERSION,
        "regime": {"state": res["regime"],
                   "vnindex_vs_sma200": rnd((res["bench_close"].iloc[-1] / res["bench_close"].rolling(200, min_periods=200).mean().iloc[-1] - 1) * 100, 2)
                   if len(res["bench_close"]) >= 200 else None,
                   "breadth_composite": rnd(res["composite"].get(res["as_of"]), 2) if len(res["composite"]) else None},
        "universe": {"total": res["total"], "eligible": sum(1 for r in res["rows"] if r["signal"]),
                     "excluded": dict(sorted(res["excluded"].items()))},
        "method": S.method_dict(),
        "liquidity": liquidity_block(res),
        "rows": res["rows"],
    }


def summary_payload(res: dict) -> dict:
    rows = res["rows"]
    as_of = res["as_of"]
    by_signal = Counter(r["signal"] for r in rows if r["signal"])
    warn_counts = Counter(w["code"] for r in rows for w in r["warnings"])
    by_sev = Counter(w["severity"] for r in rows for w in r["warnings"])
    sectors: dict[str, list[dict]] = {}
    for r in rows:
        sectors.setdefault(r["sector"], []).append(r)
    heat = []
    for sec, rs in sectors.items():
        scored = [r for r in rs if r["score"] is not None]
        heat.append({
            "sector": sec, "n": len(rs), "n_scored": len(scored),
            "median_score": rnd(float(np.median([r["score"] for r in scored])) if scored else None, 1),
            "pct_bullish": rnd(100 * sum(1 for r in scored if r["signal"] in ("bullish", "strong_bullish")) / len(scored), 1) if scored else None,
            "pct_critical": rnd(100 * sum(1 for r in rs if any(w["severity"] == "critical" for w in r["warnings"])) / len(rs), 1),
        })
    heat.sort(key=lambda x: (-(x["median_score"] or -1), x["sector"]))
    bands = Counter(r.get("liquidity_band", "unknown") for r in rows)

    def tradeable(r: dict) -> bool:
        """The Opportunities gate (method 1.1.0): value, share count and dead sessions, all three."""
        return S.opportunity_gate(r.get("adv20_vnd"), r.get("adv20_vol"), r.get("zero_vol_days_20"))

    def brief(r: dict) -> dict:
        return {"symbol": r["symbol"], "exchange": r["exchange"], "sector": r["sector"], "entity_type": r["entity_type"],
                "score": r["score"], "signal": r["signal"], "confidence": r["confidence"],
                "setups": r["setups"], "adv20_vnd": r["adv20_vnd"], "adv20_vol": r.get("adv20_vol"),
                "zero_vol_days_20": r.get("zero_vol_days_20"), "liquidity_band": r.get("liquidity_band"),
                "liq_tier": r.get("liq_tier"), "median_value_vnd": r.get("median_value_vnd"),
                "days_to_exit": r.get("days_to_exit"), "net_score": r.get("net_score"),
                "class_before_gate": r.get("class_before_gate"), "gate_reason": r.get("gate_reason"),
                "close": r["close"], "chg_pct": r["chg_pct"],
                "warnings": [{"code": w["code"], "severity": w["severity"], "text": w["text"]} for w in r["warnings"]],
                "drivers": [d["factor"] for d in r["drivers"][:3]]}

    def liquid_enough(r: dict) -> bool:
        """Method 1.2.0: only tiers L1-L3 may appear as an opportunity, whatever the class says."""
        return str(r.get("liq_tier")) in C.LIQ_TIER_TOP

    opp = sorted([r for r in rows if r["signal"] in ("bullish", "strong_bullish") and tradeable(r) and liquid_enough(r)],
                 key=lambda r: (-(r["score"] or 0), r["symbol"]))[:25]
    # Risks keep the tradeable names *and* add the ones the Opportunities gate would hide: a bearish micro-cap with
    # no exit liquidity is a risk precisely because nobody is watching it. Those carry the EXIT_RISK warning.
    risk = sorted([r for r in rows if any(w["severity"] in ("critical", "warning") for w in r["warnings"]) and
                   (tradeable(r) or any(w["code"] == "EXIT_RISK" for w in r["warnings"]))],
                  key=lambda r: (-sum(1 for w in r["warnings"] if w["severity"] == "critical"),
                                 -len(r["warnings"]), r["score"] if r["score"] is not None else 101, r["symbol"]))[:25]
    regime_rows = [{"date": d.strftime("%Y-%m-%d"), "state": res["regime_hist"].get(d)} for d in res["regime_hist"].index[-260:]]
    return {
        "as_of": as_of.strftime("%Y-%m-%d"),
        "method_version": C.SIGNAL_METHOD_VERSION,
        "liquidity": liquidity_block(res),
        "counts": {c: by_signal.get(c, 0) for c in S.CLASSES},
        "coverage": {"total": res["total"], "eligible": sum(1 for r in rows if r["signal"]),
                     "excluded": dict(sorted(res["excluded"].items())),
                     "illiquid": int((res["tier"] == "illiquid").sum()), "untradeable": int((res["tier"] == "untradeable").sum()),
                     "bands": dict(sorted(bands.items())), "opportunity_eligible": sum(
                         1 for r in rows if r["signal"] in ("bullish", "strong_bullish") and tradeable(r)
                         and str(r.get("liq_tier")) in C.LIQ_TIER_TOP)},
        "warnings": {"by_code": dict(sorted(warn_counts.items())), "by_severity": dict(sorted(by_sev.items())),
                     "stocks_with_critical": int(sum(1 for r in rows if any(w["severity"] == "critical" for w in r["warnings"])))},
        "sector_heat": heat,
        "opportunities": [brief(r) for r in opp],
        "risks": [brief(r) for r in risk],
        "regime_history": regime_rows,
    }


def changes_payload(res: dict, prev: pd.Timestamp | None) -> dict:
    rows = {r["symbol"]: r for r in res["rows"]}
    if prev is None:
        return {"as_of": res["as_of"].strftime("%Y-%m-%d"), "previous_session": None,
                "new_bullish": [], "upgrades": [], "downgrades": [], "new_critical": [],
                "liquidity_gate_moves": 0}
    cls_col = res["classes"]
    new_bull, up, down = [], [], []
    gate_moves = 0
    for sym, r in rows.items():
        now = cls_col.at[res["as_of"], sym]
        was = cls_col.at[prev, sym]
        if not np.isfinite(now) or not np.isfinite(was) or now < 0 or was < 0:
            continue
        if now != was:
            # A move the liquidity gate caused is not a session change: the class before the gate is untouched, so
            # reporting 63 "downgrades" on the day the gate ships would misdescribe the market. They are counted
            # separately (`liquidity_gate_moves`) and explained per row by `gate_reason`.
            before = r.get("class_before_gate")
            if r.get("gate_reason") and before is not None and before == S.CLASSES[int(was)]:
                gate_moves += 1
                continue
            item = {"symbol": sym, "from": S.CLASSES[int(was)], "to": S.CLASSES[int(now)], "score": r["score"]}
            if now > was:
                up.append(item)
                if int(was) < 3 <= int(now):
                    new_bull.append(item)
            else:
                down.append(item)
    crit_now = set(res["critical_today"].loc[res["as_of"]][res["critical_today"].loc[res["as_of"]]].index)
    crit_prev = set()
    for code in S.CRITICAL:
        panel = res["flags"].get(code)
        if panel is not None and prev in panel.index:
            crit_prev |= set(panel.loc[prev][panel.loc[prev].fillna(False)].index)
    new_critical = [{"symbol": s, "warnings": [w["code"] for w in rows[s]["warnings"] if w["severity"] == "critical"]}
                    for s in sorted(crit_now - crit_prev)]
    return {"as_of": res["as_of"].strftime("%Y-%m-%d"), "previous_session": prev.strftime("%Y-%m-%d"),
            "new_bullish": sorted(new_bull, key=lambda x: x["symbol"]),
            "upgrades": sorted(up, key=lambda x: x["symbol"]),
            "downgrades": sorted(down, key=lambda x: x["symbol"]),
            "new_critical": new_critical, "liquidity_gate_moves": gate_moves}


def score_history_payload(res: dict) -> dict:
    score = res["score"].tail(C.SIGNAL_SCORE_HISTORY_DAYS)
    symbols = [s for s in res["score"].columns]
    dates = [d.strftime("%Y-%m-%d") for d in score.index]
    data = []
    for sym in symbols:
        col = score[sym].to_numpy(dtype="float64")
        data.append([-1 if not np.isfinite(v) else int(round(v)) for v in col])
    return {"as_of": res["as_of"].strftime("%Y-%m-%d"), "dates": dates, "symbols": symbols, "scores": data}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="", help="evaluate this session (YYYY-MM-DD); default = latest")
    ap.add_argument("--symbols", default="", help="comma-separated subset for debugging")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)
    res = build(args.date, args.symbols)
    as_of = res["as_of"]
    idx = list(res["classes"].index)
    prev = idx[-2] if len(idx) >= 2 else None

    out = C.DATA / "signals"
    wrote = {}
    wrote["snapshot.json"] = write_if_changed(out / "snapshot.json", snapshot_payload(res))
    wrote["summary.json"] = write_if_changed(out / "summary.json", summary_payload(res))
    wrote["changes.json"] = write_if_changed(out / "changes.json", changes_payload(res, prev))
    wrote["score_history.json"] = write_if_changed(out / "score_history.json", score_history_payload(res))
    wrote[f"liquidity/daily/{as_of.strftime('%Y-%m-%d')}.json"] = write_if_changed(
        C.DATA / "liquidity" / "daily" / f"{as_of.strftime('%Y-%m-%d')}.json", liquidity_daily_payload(res))

    counts = Counter(r["signal"] for r in res["rows"] if r["signal"])
    ent = Counter(res["entity"].values())
    log.info("as_of %s | %d stocks | eligible %d | excluded %s", as_of.date(), res["total"],
             sum(counts.values()), dict(res["excluded"]))
    log.info("classes %s", dict(counts))
    log.info("entity types %s", dict(ent))
    log.info("written: %s", {k: ("changed" if v else "unchanged") for k, v in wrote.items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
