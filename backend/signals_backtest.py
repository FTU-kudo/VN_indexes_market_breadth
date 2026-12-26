# backend/signals_backtest.py
"""Walk-forward validation of the signal scores. Writes data/signals/validation.json.

  python -m backend.signals_backtest                  # full history, weekly rebalancing
  python -m backend.signals_backtest --start 2015-01-01
  python -m backend.signals_backtest --horizons 5,20

Method (deliberately simple and repeatable):
* Rebalance weekly - the last trading session of each ISO week in the VNINDEX calendar.
* On each rebalance date the composite score is computed exactly as the daily run computes it: the same engine,
  the same 1,560-session window, only prices up to that bar and filings published by that date. The history is
  processed in blocks so that memory stays flat and every date gets the same warm-up as a live run would.
* Forward returns are close-to-close over 1, 5, 20 and 60 sessions on adjusted prices; spreads are also quoted
  net of an assumed round-trip cost (config: brokerage per side + the sell-side transfer tax).
* Information coefficient = Spearman rank correlation between the score and the forward return across the
  eligible universe on that date; its t-statistic uses Newey-West standard errors because horizons overlap.
* Everything is reported, including disappointing numbers, split into 2010-2019 and 2020-today.
* Survivorship bias: only stocks listed today are in the data, so delisted losers are absent from every number
  below. Nothing here is investment advice or a prediction.
"""
from __future__ import annotations

import argparse
import logging
import sys
from collections import Counter

import numpy as np
import pandas as pd

from . import config as C
from . import liquidity as L
from . import signals as S
from .calculate_signals import (FUND_COLS, KEEP_AFTER_RANK, SECTOR_INDEX_CODES, SECTOR_RELATIVE, load_symbol_data,
                                panels_from_prices, rss_mb)
from .classification import SECTOR_INDEX_NAMES, load_classification
from .store import load_prices, read_json, write_if_changed

log = logging.getLogger("signals_backtest")
ERA = pd.Timestamp(C.ERA_SPLIT)
BLOCK = 60            # rebalance dates per block (median ~60 trading days of extra window)
LIMITATIONS = [
    "Survivorship bias: only currently listed stocks exist in the data, so delisted losers are missing and every "
    "figure is optimistic to an unknown degree.",
    "Filing dates are assumed (period end + the regulatory deadline); the vendor API carries no publication time.",
    "Share counts are approximated from contributed capital, so P/E and P/B histories before 2020 are indicative.",
    "Prices are adjusted for corporate actions; the adjustment is re-applied retroactively when a new event occurs.",
    "Costs are assumptions (config): brokerage per side plus the 0.1 % sell-side transfer tax; slippage is not modelled.",
    "The weights and thresholds were fixed before this evaluation and were not tuned on 2020+ data. No claim is made "
    "that the relationship is stable, and a positive 2010-2019 result is not evidence for today.",
    "Breadth, index membership and sector groups use current constituents.",
]


def rebalance_dates(index: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Last trading session of each ISO week."""
    iso = index.isocalendar()
    last = pd.Series(index, index=index).groupby([iso.year.values, iso.week.values]).max()
    return pd.DatetimeIndex(sorted(pd.to_datetime(last.values)))


def _stats(x: pd.Series) -> dict:
    v = pd.to_numeric(x, errors="coerce").dropna()
    return {"mean": None if v.empty else round(float(v.mean()), 5), "n": int(len(v)),
            "from": None if v.empty else v.index[0].strftime("%Y-%m-%d"),
            "to": None if v.empty else v.index[-1].strftime("%Y-%m-%d")}


def _era(x: pd.Series) -> dict:
    return {"all": _stats(x), "pre_2020": _stats(x[x.index < ERA]), "post_2020": _stats(x[x.index >= ERA])}


def ic_series(score: pd.DataFrame, fwd: pd.DataFrame, min_names: int = 0) -> pd.Series:
    """IC per rebalance date. `min_names` defaults to the config floor; small groups (banks, insurance) pass their
    own, otherwise a 28-name group could never be evaluated at all."""
    floor = min_names or C.SIGNAL_BACKTEST_MIN_NAMES
    out = {}
    for d in score.index:
        if d not in fwd.index:
            continue
        v = S.spearman_ic(score.loc[d], fwd.loc[d], min_names=floor)
        if np.isfinite(v):
            out[d] = v
    return pd.Series(out, dtype="float64")


def decile_table(score: pd.DataFrame, fwd: pd.DataFrame, dates: pd.DatetimeIndex) -> dict:
    rows, top_sets = [], []
    for d in dates:
        if d not in score.index or d not in fwd.index:
            continue
        st = S.decile_stats(score.loc[d], fwd.loc[d])
        if not st:
            continue
        rows.append(st)
        srow = score.loc[d].dropna()
        if len(srow) >= C.SIGNAL_BACKTEST_MIN_NAMES:
            k = max(1, len(srow) // 10)
            top_sets.append(set(srow.nlargest(k).index))
    if not rows:
        return {"deciles": {}, "n_dates": 0}
    df = pd.DataFrame(rows)
    means = {c: float(df[c].mean()) for c in df.columns}
    spread = means.get("d10", np.nan) - means.get("d1", np.nan)
    keep = [len(top_sets[i] & top_sets[i - 1]) / max(len(top_sets[i]), 1) for i in range(1, len(top_sets))]
    return {
        "deciles": {k: round(v, 5) for k, v in means.items()},
        "n_dates": len(rows),
        "spread_d10_d1": round(float(spread), 5),
        "spread_net_of_costs": round(float(S.net_cost_return(spread)), 5),
        "hit_rate_top_decile_beats_mid": round(float((df["d10"] > df["d5"]).mean()), 4) if "d5" in df else None,
        "turnover_top_decile": round(float(1 - np.mean(keep)), 4) if keep else None,
    }


def evaluate(score: pd.DataFrame, fwd: dict[int, pd.DataFrame], dates: pd.DatetimeIndex, h: int) -> dict:
    ic = ic_series(score, fwd[h])
    era = _era(ic)
    for key in ("all", "pre_2020", "post_2020"):
        sub = ic if key == "all" else (ic[ic.index < ERA] if key == "pre_2020" else ic[ic.index >= ERA])
        era[key]["t_stat_nw"] = round(float(S.newey_west_t(sub.to_numpy(), max(1, h // 5 + 1))), 2)
    return {"horizon_sessions": h, "ic": era, "deciles": decile_table(score, fwd[h], dates)}


def by_group(score: pd.DataFrame, fwd20: pd.DataFrame, labels: dict[str, str]) -> dict:
    out: dict[str, dict] = {}
    for g in sorted({v for v in labels.values() if v}):
        syms = [s for s, v in labels.items() if v == g and s in score.columns]
        if len(syms) < 10:
            continue
        ic = ic_series(score[syms], fwd20[syms], min_names=10)
        out[g] = {"n_names": len(syms), "n_dates": int(len(ic)),
                  "mean_ic": None if ic.empty else round(float(ic.mean()), 4),
                  "t_stat_nw": None if ic.empty else round(float(S.newey_west_t(ic.to_numpy(), 5)), 2)}
    return out


def mean_of(values: list[float]) -> float | None:
    """Mean of the finite values only: an all-NaN slice means 'not measurable' and is reported as null."""
    a = np.asarray([x for x in values if x is not None and np.isfinite(x)], dtype="float64")
    return None if a.size == 0 else round(float(a.mean()), 5)


def warning_evaluation(flags: dict[str, pd.DataFrame], fwd20: pd.DataFrame, dd20: pd.DataFrame,
                       dates: pd.DatetimeIndex) -> dict:
    out = {}
    for code, panel in sorted(flags.items()):
        wr, wor, wdd, wodd = [], [], [], []
        for d in dates:
            if d not in panel.index or d not in fwd20.index:
                continue
            f = panel.loc[d].reindex(fwd20.columns).fillna(False).astype(bool)
            r = fwd20.loc[d]
            dd = dd20.loc[d] if d in dd20.index else pd.Series(np.nan, index=fwd20.columns)
            if f.any():
                wr.append(float(r[f].mean()))
                wdd.append(float(dd[f].mean()))
            if (~f).any():
                wor.append(float(r[~f].mean()))
                wodd.append(float(dd[~f].mean()))
        out[code] = {
            "n_dates_with": len(wr),
            "mean_forward_20d_with": mean_of(wr),
            "mean_forward_20d_without": mean_of(wor),
            "mean_forward_max_dd_with": mean_of(wdd),
            "mean_forward_max_dd_without": mean_of(wodd),
        }
    return out


def sector_name_map(prices, sector_code: dict[str, str]) -> dict[str, str]:
    """Real ICB sector names only: a thematic index code is never treated as a sector."""
    cls = load_classification().set_index("symbol")
    valid = set(SECTOR_INDEX_NAMES.values())
    out = {}
    for sym in prices:
        sec = cls.at[sym, "sector"] if sym in cls.index else C.UNCLASSIFIED
        out[sym] = sec if sec in valid else C.UNCLASSIFIED
    return out


# ================================================================= attribution and the product basket
# The first full run (docs/SIGNALS.md section 9.4) found the *universe-wide* composite has a negative IC after 2020
# while the tradeable subset is positive. One headline number cannot carry that, so each run also reports:
#   * attribution - the IC of every family and every factor, whole cross-section and tradeable-only, by era. A factor
#     whose sign is negative in the population the site actually publishes should not be in the score at all.
#   * portfolio - the selection the site really publishes (tradeable, score >= bullish, best 25, equal weight) against
#     the equal-weight tradeable universe: "does the ranking add anything over simply being liquid?".
# Both are descriptive. Nothing here re-weights the score: that is a design decision with its own pre-registration.
ATTRIBUTION_NOTE = (
    "Spearman IC per weekly rebalance date. 'all' = every eligible name; 'tradeable' = the names that pass the "
    "Opportunities gate and sit in tier L1-L3 - the population the site can actually publish. Positive = a higher "
    "score (or factor percentile) preceded a higher forward return. t is Newey-West with overlapping horizons."
)


def tradeable_panel(adv: pd.DataFrame, adv_vol: pd.DataFrame, zero: pd.DataFrame):
    """The Opportunities gate as a boolean panel: tier L1-L3, >= 1 bn VND, >= 50k shares, < 2 dead sessions."""
    ok = ((adv >= C.SIGNAL_OPP_ADV_VND) & (adv_vol >= C.SIGNAL_OPP_ADV_VOL)
          & (zero < C.SIGNAL_OPP_MAX_ZERO_DAYS) & adv.notna() & adv_vol.notna() & zero.notna())
    return ok & L.tier(adv).isin(C.LIQ_TIER_TOP)


def ic_add(store: dict, key: tuple, panel: pd.DataFrame, fwd_h: pd.DataFrame, dates: pd.DatetimeIndex,
           mask: pd.DataFrame | None = None) -> None:
    """IC per date for one panel, restricted to `mask` when given. Missing dates are skipped, never zero-filled."""
    out = {}
    for d in dates:
        if d not in panel.index or d not in fwd_h.index:
            continue
        x, y = panel.loc[d], fwd_h.loc[d]
        if mask is not None:
            if d not in mask.index:
                continue
            m = mask.loc[d].reindex(x.index).fillna(False).to_numpy(dtype=bool)
            x, y = x[m], y[m]
        v = S.spearman_ic(x, y)
        if np.isfinite(v):
            out[d] = float(v)
    if out:
        # Blocks arrive in order; the same key is written once per block, so extend rather than replace.
        new = pd.Series(out, dtype="float64")
        store[key] = new if key not in store else pd.concat([store[key], new]).sort_index()


def stat_block(x: pd.Series | None, lags: int) -> dict:
    """Mean / n / Newey-West t of an IC series; null rather than 0 when it cannot be measured."""
    if x is None or len(x) == 0:
        return {"mean": None, "n": 0, "t_stat_nw": None}
    return {"mean": round(float(x.mean()), 5), "n": int(len(x)),
            "t_stat_nw": round(float(S.newey_west_t(x.to_numpy(), lags)), 2) if len(x) >= 3 else None}


def attribution_summary(store: dict) -> dict:
    """(kind, universe, name, horizon) -> nested {kind: {name: {horizon: {universe: {all, pre_2020, post_2020}}}}}."""
    out: dict = {"families": {}, "factors": {}}
    for (kind, universe, name, h), series in store.items():
        entry = out[kind].setdefault(name, {"horizons": {}})
        hb = entry["horizons"].setdefault(str(h), {"all": {}, "tradeable": {}})
        lags = max(1, h // 5 + 1)
        hb[universe] = {"all": stat_block(series, lags),
                        "pre_2020": stat_block(series[series.index < ERA], lags),
                        "post_2020": stat_block(series[series.index >= ERA], lags)}
    for name, fam in out["families"].items():
        fam["weight"] = 1.0 if name == "composite" else C.SIGNAL_FAMILY_WEIGHTS.get(name)
        fam["label"] = "Composite score" if name == "composite" else S.FAMILY_LABELS.get(name, name)
    for name, fac in out["factors"].items():
        f = S.FACTOR_BY_NAME.get(name)
        fac["family"] = f.family if f else None
        fac["label"] = f.label if f else name
        fac["weight"] = f.weight if f else None
    return out


def portfolio_rows(score: pd.DataFrame, mask: pd.DataFrame, fwd: dict[int, pd.DataFrame],
                   dates: pd.DatetimeIndex, top: int = 25) -> list[dict]:
    """The published selection on every date: tradeable names scored bullish or better, best `top` by score."""
    out = []
    for d in dates:
        if d not in score.index or d not in mask.index:
            continue
        s_all = score.loc[d]
        pool = mask.loc[d].reindex(s_all.index).fillna(False).to_numpy(dtype=bool) & s_all.notna().to_numpy()
        s = s_all[pool].dropna()
        if len(s) < C.SIGNAL_BACKTEST_MIN_NAMES:
            continue
        sel = s[s >= C.SIGNAL_CLASS_THRESHOLDS["bullish"]].nlargest(top)
        row = {"date": d, "pool": int(len(s)), "n": int(len(sel)),
               "basket": sorted(sel.index), "mirror": sorted(s.nsmallest(top).index)}
        for h, fr in fwd.items():
            if d not in fr.index:
                continue
            r = fr.loc[d]
            row[f"basket_{h}"] = float(r.reindex(sel.index).mean()) if len(sel) else None
            row[f"bench_{h}"] = float(r.reindex(s.index).mean())
            row[f"mirror_{h}"] = float(r.reindex(row["mirror"]).mean())
        out.append(row)
    return out


def portfolio_summary(rows: list[dict], horizons: tuple[int, ...]) -> dict:
    out = {
        "rule": "tradeable (tier L1-L3 + Opportunities gate) and score >= the bullish threshold, best 25 by score, "
                "equal weight, rebalanced weekly",
        "benchmark": "equal-weight tradeable universe (same gate, no score) - what 'being liquid' alone earns",
        "costs": {"round_trip_bps": C.SIGNAL_COST_BROKERAGE_BPS * 2 + C.SIGNAL_COST_SELL_TAX_BPS,
                  "note": "assumptions applied to turnover, not to the raw return"},
        "horizons": {},
    }
    if not rows:
        return out
    df = pd.DataFrame(rows)
    turnover = []
    for prev, cur in zip(df["basket"][:-1], df["basket"][1:]):
        if prev:
            turnover.append(1.0 - len(set(cur) & set(prev)) / max(len(prev), 1))
    rt = (C.SIGNAL_COST_BROKERAGE_BPS * 2 + C.SIGNAL_COST_SELL_TAX_BPS) / 10_000.0
    when = pd.to_datetime(df["date"])
    for h in horizons:
        b, m = df.get(f"basket_{h}"), df.get(f"bench_{h}")
        if b is None or m is None:
            continue
        # Index the excess by date (the rows are a RangeIndex): the era split below is a date comparison.
        ex = pd.Series(b.to_numpy(dtype="float64") - m.to_numpy(dtype="float64"), index=when).dropna()
        mir = df.get(f"mirror_{h}")
        mir_ex = (pd.Series(mir.to_numpy(dtype="float64") - m.to_numpy(dtype="float64"), index=when).dropna()
                  if mir is not None else pd.Series(dtype="float64"))
        lags = max(1, h // 5 + 1)
        drift = float(np.mean(turnover)) * rt if turnover else None
        out["horizons"][str(h)] = {
            "mean_basket": None if b.dropna().empty else round(float(b.mean()), 5),
            "mean_bench": None if m.dropna().empty else round(float(m.mean()), 5),
            "excess": {"all": stat_block(ex, lags),
                       "pre_2020": stat_block(ex[ex.index < ERA], lags),
                       "post_2020": stat_block(ex[ex.index >= ERA], lags)},
            "hit_rate": None if ex.empty else round(float((ex > 0).mean()), 4),
            "mean_mirror_excess": None if mir_ex.empty else round(float(mir_ex.mean()), 5),
            "turnover": None if not turnover else round(float(np.mean(turnover)), 4),
            "net_excess_after_turnover": None if ex.empty or drift is None else round(float(ex.mean()) - drift, 5),
            "mean_names": None if df["n"].empty else round(float(df["n"].mean()), 1),
            "mean_pool": None if df["pool"].empty else round(float(df["pool"].mean()), 1),
        }
    return out


def product_verdict(rows: list[dict], h: int = 5) -> dict:
    """The published selection against a bar declared *before* the window it is judged on.

    The observed history is reported next to it and labelled in-sample: it is the reason the bar exists, not proof that
    it is met. Until enough post-declaration dates exist the status stays "declared", which is the honest answer.
    """
    out = {
        "rule": "tradeable (tier L1-L3 + Opportunities gate) and score >= bullish, best 25 by score, equal weight",
        "benchmark": "equal-weight tradeable universe (same gate, no score)",
        "horizon_sessions": h,
        "bar": (f"{h}-session excess over the tradeable universe > 0 after the assumed turnover cost, with a "
                f"Newey-West t > 2, on dates from {C.SIGNAL_PRODUCT_JUDGED_FROM} onward"),
        "judged_from": C.SIGNAL_PRODUCT_JUDGED_FROM,
        "declared": "2026-12-26 - fixed before any date it is judged on, so the selection cannot be tuned to pass",
        "status": "declared - not yet judged",
        "observed_in_sample": None,
    }
    if not rows:
        return out
    df = pd.DataFrame(rows)
    rt = (C.SIGNAL_COST_BROKERAGE_BPS * 2 + C.SIGNAL_COST_SELL_TAX_BPS) / 10_000.0
    turnover = []
    for prev, cur in zip(df["basket"][:-1], df["basket"][1:]):
        if prev:
            turnover.append(1.0 - len(set(cur) & set(prev)) / max(len(prev), 1))
    when = pd.to_datetime(df["date"])
    b, m = df.get(f"basket_{h}"), df.get(f"bench_{h}")
    if b is None or m is None:
        return out
    ex = pd.Series(b.to_numpy(dtype="float64") - m.to_numpy(dtype="float64"), index=when).dropna()
    drift = float(np.mean(turnover)) * rt if turnover else 0.0
    out["observed_in_sample"] = {"n_dates": int(len(ex)), "mean_excess": None if ex.empty else round(float(ex.mean()), 5),
                                 "mean_excess_net": None if ex.empty else round(float(ex.mean()) - drift, 5),
                                 "t_stat_nw": None if len(ex) < 3 else round(float(S.newey_west_t(ex.to_numpy(), 2)), 2),
                                 "turnover": None if not turnover else round(float(np.mean(turnover)), 4),
                                 "post_2020": None if ex.empty else round(float(ex[ex.index >= ERA].mean()), 5)
                                 if len(ex[ex.index >= ERA]) else None}
    judged_from = pd.Timestamp(C.SIGNAL_PRODUCT_JUDGED_FROM)
    fwd = ex[ex.index >= judged_from]
    if len(fwd) >= 40:
        net = float(fwd.mean()) - drift
        t = float(S.newey_west_t(fwd.to_numpy(), 2))
        passed = net > 0 and t > 2
        out["status"] = "judged"
        out["judged"] = {"n_dates": int(len(fwd)), "mean_excess_net": round(net, 5), "t_stat_nw": round(t, 2),
                         "passed": bool(passed)}
    return out


def method_comparison(cmp_store: dict, ports: dict[str, list[dict]], weights: dict[str, dict],
                     horizons: tuple[int, ...], calibration: dict | None = None) -> dict:
    """Same panels, two weight sets: the shipped one and the calibrated one, judged on the holdout era only."""
    out = {"note": "Same factor panels and the same dates; only the family weights differ. The candidate weights were "
                   "derived from the 2010-2019 (pre-2020) tradeable-universe IC and are judged on 2020 and later, which "
                   "they never saw. A candidate that does not beat the current weights there is not shipped.",
           "judged_on": f"{ERA.date().isoformat()} to today (holdout)", "calibration": calibration, "methods": {}}
    for name, w in weights.items():
        ic = {}
        for (method, universe, h), series in cmp_store.items():
            if method != name:
                continue
            lags = max(1, h // 5 + 1)
            ic.setdefault(str(h), {})[universe] = {
                "all": stat_block(series, lags),
                "pre_2020": stat_block(series[series.index < ERA], lags),
                "post_2020": stat_block(series[series.index >= ERA], lags),
            }
        out["methods"][name] = {"weights": dict(w), "ic": ic,
                                "portfolio": portfolio_summary(ports.get(name, []), horizons)}
    return out


def score_block(Pfull: dict[str, pd.DataFrame], block: pd.DatetimeIndex, master: pd.DatetimeIndex, *,
                bench_close: pd.Series, sector_closes: dict, sector_code: dict, sector_of: dict,
                fund_q: dict, shares_latest: dict, exchange: dict, entity: dict) -> tuple[pd.DataFrame, dict, dict]:
    """Compute the score (and the warning flags) for one block of rebalance dates, using only earlier data.

    The third return value carries the per-family and per-factor panels plus the liquidity panels the attribution
    needs. They live only for the length of the block, so memory stays flat however long the history is.
    """
    first_pos, last_pos = master.get_loc(block[0]), master.get_loc(block[-1])
    span = int(last_pos - first_pos) + 1
    start = max(0, int(last_pos) - (C.SIGNAL_HISTORY_BARS + span) + 1)
    win = master[start: int(last_pos) + 1]
    P = {k: v.loc[win] for k, v in Pfull.items()}
    fund = {s: S.asof_columns(win, q, FUND_COLS) for s, q in fund_q.items()}
    panels = S.compute_panels(P, bench=bench_close.loc[win],
                              sector_closes={k: v.loc[win] for k, v in sector_closes.items()},
                              sector_of=sector_code, fund=fund, shares_latest=shares_latest,
                              exchange=exchange, display=False, dtype="float32")
    eligible = S.eligible_panel(P["c"])
    pct: dict[str, pd.DataFrame] = {}
    for f in S.FACTORS:
        raw = panels.get(f.name)
        if raw is None:
            continue
        pct[f.name] = S.rank_factor(raw.reindex(block), f.direction, eligible.reindex(block), sector_of,
                                    sector_relative=f.name in SECTOR_RELATIVE).astype("float32")
        if f.name not in KEEP_AFTER_RANK:
            panels.pop(f.name, None)
    fam_score, fam_avail = S.score_families(pct, entity)
    score, _share = S.composite_score(fam_score, fam_avail)
    adv = panels["adv20"].reindex(block) if "adv20" in panels else S.adv_panel(P["c"], P["v"]).reindex(block)
    zero = S.zero_volume_panel(P["v"]).reindex(block)
    halted = S.halted_panel(P["c"]).reindex(block)
    flags = S.warning_flags(P["c"], P["o"], P["h"], P["l"], P["v"], exchange, entity, adv, zero, halted,
                            fund=fund, pe=panels.get("_pe"), pb=panels.get("_pb"), sector_of=sector_of)
    flags = {k: v.reindex(block).fillna(False).astype(bool) for k, v in flags.items()}
    extra = {"fam": fam_score, "avail": fam_avail, "pct": pct,
             "adv": adv, "adv_vol": S.adv_volume_panel(P["v"]).reindex(block), "zero": zero}
    return score, flags, extra


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="", help="first rebalance date (YYYY-MM-DD)")
    ap.add_argument("--end", default="", help="last date (YYYY-MM-DD)")
    ap.add_argument("--horizons", default="", help="comma-separated forward horizons (default from config)")
    ap.add_argument("--no-attribution", action="store_true", help="skip the family/factor IC breakdown (faster)")
    ap.add_argument("--no-factors", action="store_true", help="attribute families only, not the 31 factors")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)
    horizons = tuple(int(x) for x in args.horizons.split(",")) if args.horizons else tuple(C.SIGNAL_BACKTEST_HORIZONS)

    stocks = read_json(C.DATA / "stocks.json", []) or []
    eq = [s for s in stocks if s.get("type") in C.EQUITY_SYMBOL_TYPES]
    bench = load_prices("indexes", C.BENCHMARK)
    if bench.empty or not eq:
        raise SystemExit("need data/stocks.json and VNINDEX prices")
    master = bench.index[bench.index <= pd.Timestamp(args.end)] if args.end else bench.index
    end = master[-1]
    log.info("history %s .. %s (%d sessions, rss %d MB)", master[0].date(), end.date(), len(master), rss_mb())

    symbols = [s["symbol"] for s in eq]
    prices, fund_q, entity, _ev, shares_latest, sector_code, meta = load_symbol_data(symbols, end, master, {})
    log.info("loaded %d symbols with prices (rss %d MB)", len(prices), rss_mb())
    Pfull = {k: v.astype("float32") for k, v in panels_from_prices(prices, master).items()}
    del prices
    bench_close = bench["c"].reindex(master).astype("float32")
    sector_closes = {}
    for code in SECTOR_INDEX_CODES:
        df = load_prices("indexes", code)
        if not df.empty:
            sector_closes[code] = df["c"].loc[df.index <= end].reindex(master).astype("float32")
    exchange = {s["symbol"]: C.EXCHANGE_LABEL.get(s["exchange"], s["exchange"]) for s in eq}
    sector_of = sector_name_map(Pfull["c"].columns, sector_code)

    reb = rebalance_dates(master)
    if args.start:
        reb = reb[reb >= pd.Timestamp(args.start)]
    if not len(reb):
        raise SystemExit("no rebalance dates in the requested range")
    log.info("%d rebalance dates in %d blocks", len(reb), (len(reb) + BLOCK - 1) // BLOCK)

    # Forward returns (and the product basket's inputs) are fixed before the loop: each block only *reads* them on
    # its own dates, which is the same no-look-ahead rule the score obeys.
    fwd = {h: S.forward_return(Pfull["c"], h).reindex(reb) for h in horizons}
    attribution = not args.no_attribution
    with_factors = attribution and not args.no_factors
    factor_horizons = tuple(h for h in horizons if h in (5, 20)) or horizons[:1]
    ic_store: dict[tuple, pd.Series] = {}
    cmp_store: dict[tuple, pd.Series] = {}
    port: list[dict] = []
    cand_port: list[dict] = []
    use_candidate = attribution and bool(C.SIGNAL_CANDIDATE_WEIGHTS)

    parts: list[pd.DataFrame] = []
    candidate_parts: list[pd.DataFrame] = []
    flag_parts: dict[str, list[pd.DataFrame]] = {}
    for i in range(0, len(reb), BLOCK):
        block = reb[i: i + BLOCK]
        sc, fl, extra = score_block(Pfull, block, master, bench_close=bench_close, sector_closes=sector_closes,
                                    sector_code=sector_code, sector_of=sector_of, fund_q=fund_q,
                                    shares_latest=shares_latest, exchange=exchange, entity=entity)
        parts.append(sc)
        for k, v in fl.items():
            flag_parts.setdefault(k, []).append(v)
        if attribution:
            mask = tradeable_panel(extra["adv"], extra["adv_vol"], extra["zero"])
            for h in horizons:
                for universe, m in (("all", None), ("tradeable", mask)):
                    ic_add(ic_store, ("families", universe, "composite", h), sc, fwd[h], block, m)
                    for fam_name, fam_panel in extra["fam"].items():
                        ic_add(ic_store, ("families", universe, fam_name, h), fam_panel, fwd[h], block, m)
                    if with_factors and h in factor_horizons:
                        for f_name, f_panel in extra["pct"].items():
                            ic_add(ic_store, ("factors", universe, f_name, h), f_panel, fwd[h], block, m)
            port.extend(portfolio_rows(sc, mask, fwd, block))
            if use_candidate:
                cand, _ = S.composite_score(extra["fam"], extra["avail"], weights=C.SIGNAL_CANDIDATE_WEIGHTS)
                candidate_parts.append(cand)
                for h in horizons:
                    ic_add(cmp_store, ("current", "tradeable", h), sc, fwd[h], block, mask)
                    ic_add(cmp_store, ("candidate", "tradeable", h), cand, fwd[h], block, mask)
                cand_port.extend(portfolio_rows(cand, mask, fwd, block))
        log.info("block %d/%d: %s .. %s (median %d scored names/date, rss %d MB)", i // BLOCK + 1,
                 (len(reb) + BLOCK - 1) // BLOCK, block[0].date(), block[-1].date(),
                 int(sc.notna().sum(axis=1).median()), rss_mb())
    score = pd.concat(parts).sort_index()
    flags = {k: pd.concat(v).sort_index() for k, v in flag_parts.items()}

    dd20 = S.forward_max_drawdown(Pfull["c"], 20).reindex(reb) if 20 in horizons else None
    results = {str(h): evaluate(score, fwd, reb, h) for h in horizons}

    last_adv = S.adv_panel(Pfull["c"], Pfull["v"]).iloc[-1]
    liquidity = S.liquidity_tier(last_adv).to_dict()
    post = results["20"] if "20" in results else results[str(horizons[0])]
    post_ic = post["ic"]["post_2020"]
    net_spread = post["deciles"].get("spread_net_of_costs")
    validated = bool(post_ic.get("mean") is not None and post_ic["mean"] > 0
                     and abs(post_ic.get("t_stat_nw") or 0) > 2 and net_spread is not None and net_spread > 0)
    counts = Counter(entity.values())
    per_date = score.notna().sum(axis=1)

    payload = {
        "as_of": end.strftime("%Y-%m-%d"),
        "method_version": C.SIGNAL_METHOD_VERSION,
        "status": "validated" if validated else "experimental",
        "status_note": ("Validated: post-2020 mean IC > 0 with |t| > 2 at the 20-session horizon and a positive "
                        "top-minus-bottom decile spread net of assumed costs."
                        if validated else
                        "Experimental - not validated: the signals did not clear the pre-registered bar "
                        "(post-2020 mean IC > 0 with |t| > 2 at 20 sessions AND a positive net decile spread). Treat "
                        "them as a structured description of the market, not as evidence of skill."),
        "period": {"from": reb[0].strftime("%Y-%m-%d"), "to": reb[-1].strftime("%Y-%m-%d"),
                   "rebalance": "last trading session of each ISO week",
                   "n_rebalance_dates": int(len(reb)), "era_split": C.ERA_SPLIT.isoformat()},
        "universe": {"symbols": int(Pfull["c"].shape[1]), "entity_types": dict(sorted(counts.items())),
                     "mean_names_per_date": round(float(per_date.mean()), 1) if len(per_date) else None},
        "costs": {"brokerage_per_side_bps": C.SIGNAL_COST_BROKERAGE_BPS, "sell_tax_bps": C.SIGNAL_COST_SELL_TAX_BPS,
                  "note": "assumptions, not observed fees"},
        "horizons": results,
        "by_entity_type_20d": by_group(score, fwd[20], entity) if 20 in horizons else {},
        "by_liquidity_20d": by_group(score, fwd[20], liquidity) if 20 in horizons else {},
        "warnings_20d": warning_evaluation(flags, fwd[20], dd20, reb) if 20 in horizons else {},
        "limitations": LIMITATIONS,
        "weights": dict(C.SIGNAL_FAMILY_WEIGHTS),
    }
    if attribution:
        attrib = attribution_summary(ic_store)
        payload["attribution"] = {"note": ATTRIBUTION_NOTE, "factor_horizons": list(factor_horizons), **attrib}
        payload["portfolio"] = portfolio_summary(port, horizons)
        payload["product"] = product_verdict(port, h=5 if 5 in horizons else horizons[0])
        if use_candidate:
            payload["method_comparison"] = method_comparison(
                cmp_store, {"current": port, "candidate": cand_port},
                {"current": dict(C.SIGNAL_FAMILY_WEIGHTS), "candidate": dict(C.SIGNAL_CANDIDATE_WEIGHTS)},
                horizons, calibration=C.SIGNAL_CANDIDATE_NOTE if hasattr(C, "SIGNAL_CANDIDATE_NOTE") else None)
        def _ic20(key: str) -> dict:
            return ((attrib["families"].get(key, {}).get("horizons", {}).get("20", {})
                     .get("tradeable", {})) or {})

        log.info("attribution: composite IC(20, tradeable) all %s / 2020+ %s",
                 (_ic20("composite").get("all") or {}).get("mean"),
                 (_ic20("composite").get("post_2020") or {}).get("mean"))
        log.info("attribution: families (tradeable, 20 sessions, all years) %s",
                 {k: (v.get("horizons", {}).get("20", {}).get("tradeable", {}).get("all") or {}).get("mean")
                  for k, v in attrib["families"].items() if k != "composite"})
        log.info("portfolio: basket minus liquid universe at 20 sessions %s",
                 (payload["portfolio"]["horizons"].get("20") or {}).get("excess", {}).get("all", {}).get("mean"))
    path = C.DATA / "signals" / "validation.json"
    changed = write_if_changed(path, payload)
    log.info("validation: %s | post-2020 IC(20) %s (t %s) | net spread %s | %s", payload["status"],
             post_ic.get("mean"), post_ic.get("t_stat_nw"), net_spread, "changed" if changed else "unchanged")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
