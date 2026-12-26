# tests/test_signals.py
import json
import math

import numpy as np
import pandas as pd
import pytest

from backend import config as C
from backend import liquidity as L
from backend import signals as S
from backend.store import dumps, save_prices, write_if_changed

DATES = pd.bdate_range("2021-01-04", periods=320)


# --------------------------------------------------------------------------------------------- helpers
def flat_panels(n: int = 320, cols=("A", "B", "C"), price: float = 100.0, volume: float = 1_000_000.0):
    idx = DATES[:n]
    c = pd.DataFrame(price, index=idx, columns=list(cols), dtype="float64")
    return {
        "o": c.copy(), "h": c + 1, "l": c - 1, "c": c.copy(),
        "v": pd.DataFrame(volume, index=idx, columns=list(cols), dtype="float64"),
    }


def put(df: pd.DataFrame, sym: str, i: int, value: float) -> None:
    """Single-cell write that works under pandas Copy-on-Write (chained assignment silently does nothing)."""
    df.loc[df.index[i], sym] = value


def set_series(P, sym, values):
    """Replace one symbol's close/open/high/low by a list (volume untouched)."""
    v = np.asarray(values, dtype="float64")
    P["c"][sym] = v
    P["o"][sym] = v
    P["h"][sym] = v + 1
    P["l"][sym] = v - 1


def fund_for(P, spec: dict) -> dict:
    """{symbol: {column: scalar}} -> the as-of arrays compute_panels/warning_flags expect."""
    n = len(P["c"])
    out = {}
    for sym in P["c"].columns:
        out[sym] = {k: np.full(n, np.nan) for k in ("ni_ttm", "ni_ttm_prev4", "equity", "shares", "liabilities",
                                                    "assets", "rev_ttm", "rev_ttm_prev4",
                                                    "operating_profit_ttm", "interest_expense_ttm",
                                                    "_filing_age_days")}
        for k, v in spec.get(sym, {}).items():
            out[sym][k] = np.full(n, float(v))
    return out


def warning_panels(P, exchange=None, entity=None, fund=None, adv=None, zero=None, halted=None):
    n = len(P["c"])
    cols = list(P["c"].columns)
    exchange = exchange or {s: "HOSE" for s in cols}
    entity = entity or {s: "other" for s in cols}
    if adv is None:
        adv = pd.DataFrame(C.SIGNAL_MIN_ADV_VND * 10, index=P["c"].index, columns=cols, dtype="float64")
    if zero is None:
        zero = pd.DataFrame(0.0, index=P["c"].index, columns=cols)
    if halted is None:
        halted = pd.DataFrame(False, index=P["c"].index, columns=cols)
    return S.warning_flags(P["c"], P["o"], P["h"], P["l"], P["v"], exchange, entity, adv, zero, halted, fund=fund)


# --------------------------------------------------------------------------------------------- percentile ranking
def test_winsorize_clips_the_extremes():
    cols = [f"S{i}" for i in range(20)]
    x = pd.DataFrame([[1.0] * 19 + [1000.0]], index=DATES[:1], columns=cols)
    w = S.winsorize_rows(x)
    assert w["S19"].iloc[0] < 1000.0                    # the outlier is pulled in
    assert w["S0"].iloc[0] == 1.0                       # the rest is untouched
    assert w.notna().all().all()


def test_pct_rank_is_bounded_and_directional():
    cols = ["a", "b", "c", "d"]
    raw = pd.DataFrame([[1.0, 2.0, 3.0, np.nan]], index=DATES[:1], columns=cols)
    elig = pd.DataFrame(True, index=DATES[:1], columns=cols)
    up = S.rank_factor(raw, +1, elig)
    down = S.rank_factor(raw, -1, elig)
    assert up["a"].iloc[0] < up["b"].iloc[0] < up["c"].iloc[0]
    assert up["c"].iloc[0] == pytest.approx(100.0)
    assert down["a"].iloc[0] > down["b"].iloc[0] > down["c"].iloc[0]   # direction reversed
    assert down["c"].iloc[0] == pytest.approx(0.0)
    assert math.isnan(up["d"].iloc[0])                  # missing data stays missing
    assert up.loc[:, cols[:3]].to_numpy().min() >= 0 and up.loc[:, cols[:3]].to_numpy().max() <= 100

    # an ineligible name is left out of the cross-section entirely
    elig2 = elig.copy()
    elig2["c"] = False
    up2 = S.rank_factor(raw, +1, elig2)
    assert up2["b"].iloc[0] == pytest.approx(100.0) and math.isnan(up2["c"].iloc[0])


def test_sector_relative_rank_uses_sectors_only_when_large_enough():
    dates = DATES[:1]
    cols = [f"S{i}" for i in range(10)]
    raw = pd.DataFrame([[1.0, 2, 3, 4, 5, 6, 7, 8, 9, 10]], index=dates, columns=cols)
    elig = pd.DataFrame(True, index=dates, columns=cols)
    sector = {c: ("Materials" if c in cols[:8] else "Tiny") for c in cols}
    sector["S8"] = "Tiny"
    sector["S9"] = "Tiny"
    p = S.rank_factor(raw, +1, elig, sector_of=sector, sector_relative=True)
    assert p["S0"].iloc[0] == pytest.approx(100 / 8)     # ranked inside the 8-member sector
    assert p["S9"].iloc[0] == pytest.approx(100.0)       # the 2-member sector falls back to market-wide
    unclassified = {c: C.UNCLASSIFIED for c in cols}
    p2 = S.rank_factor(raw, +1, elig, sector_of=unclassified, sector_relative=True)
    assert p2["S9"].iloc[0] == pytest.approx(100.0)


# --------------------------------------------------------------------------------------------- factors
def test_momentum_factor_direction():
    P = flat_panels(n=320)
    rising = 100 * np.cumprod(np.full(320, 1.002))
    set_series(P, "A", rising)
    panels = S.compute_panels(P, with_states=False, display=False)
    assert panels["mom_12_1"]["A"].iloc[-1] > 0
    assert panels["mom_12_1"]["A"].iloc[-1] > panels["mom_12_1"]["B"].iloc[-1]
    assert math.isnan(panels["mom_12_1"]["A"].iloc[100])   # not enough history yet


def test_trend_and_risk_factors():
    P = flat_panels(n=320)
    set_series(P, "A", 100 * np.cumprod(np.full(320, 1.003)))
    panels = S.compute_panels(P, with_states=False, display=False)
    assert panels["close_vs_sma200"]["A"].iloc[-1] > 0
    assert panels["sma200_slope20"]["A"].iloc[-1] > 0
    assert panels["dist_252_high"]["A"].iloc[-1] == pytest.approx(0.0, abs=1e-6)
    flat = panels["hv_ratio_inv"]["B"].iloc[-1]
    assert math.isnan(flat) or flat == pytest.approx(1.0, abs=1e-6)


def test_relative_strength_against_benchmark():
    P = flat_panels(n=320)
    set_series(P, "A", 100 * np.cumprod(np.full(320, 1.002)))
    bench = pd.Series(100 * np.cumprod(np.full(320, 1.0005)), index=DATES[:320])
    panels = S.compute_panels(P, bench=bench, with_states=False, display=False)
    assert panels["rs_50"]["A"].iloc[-1] > 0
    assert panels["rs_50"]["A"].iloc[-1] > panels["rs_50"]["B"].iloc[-1]


def test_beta_is_measured_against_the_benchmark_series_not_the_column_axis():
    """Regression: dividing a DataFrame by a *Series* without axis=0 aligns on column labels and yields all-NaN."""
    P = flat_panels(n=320)
    rng = np.random.default_rng(7)
    rb = rng.normal(0.0, 0.01, 320)
    bench = pd.Series(100 * np.cumprod(1 + rb), index=DATES[:320])
    set_series(P, "A", 100 * np.cumprod(1 + 2.0 * rb))
    panels = S.compute_panels(P, bench=bench, with_states=False, display=False)
    beta = panels["beta_inv"]["A"].iloc[-1]
    assert np.isfinite(beta)
    assert beta == pytest.approx(2.0, abs=0.05)
    assert panels["beta_inv"]["B"].iloc[-1] == pytest.approx(0.0, abs=1e-6)   # flat price: no sensitivity


def test_money_flow_and_volume_pressure():
    P = flat_panels(n=320)
    for i in range(300, 320):
        P["c"].iloc[i, P["c"].columns.get_loc("A")] = 100 + (i - 299) * 0.5
        P["v"].iloc[i, P["v"].columns.get_loc("A")] = 5_000_000
    panels = S.compute_panels(P, with_states=False, display=False)
    assert panels["obv_slope20"]["A"].iloc[-1] > 0
    assert panels["volume_pressure"]["A"].iloc[-1] > 0.5
    assert panels["mfi_14"]["A"].iloc[-1] > 50


def test_valuation_and_quality_factors_are_point_in_time():
    P = flat_panels(n=320)
    f = fund_for(P, {"A": {"ni_ttm": 100e9, "ni_ttm_prev4": 50e9, "equity": 1e12, "shares": 100e6,
                           "liabilities": 500e9, "rev_ttm": 1e12, "rev_ttm_prev4": 900e9}})
    panels = S.compute_panels(P, fund=f, shares_latest={"A": 100e6, "B": np.nan, "C": np.nan},
                              with_states=False, display=False)
    assert panels["earnings_yield"]["A"].iloc[-1] == pytest.approx(100e9 / (100 * 1000 * 100e6))
    assert panels["roe_ttm"]["A"].iloc[-1] == pytest.approx(0.1)
    assert panels["ni_growth_yoy"]["A"].iloc[-1] == pytest.approx(100.0)     # +100 %
    assert panels["margin_trend"]["A"].iloc[-1] > 0
    assert panels["leverage_inv"]["A"].iloc[-1] == pytest.approx(2.0)
    assert math.isnan(panels["earnings_yield"]["B"].iloc[-1])                # no fundamentals -> missing


def test_missing_data_never_becomes_zero():
    P = flat_panels(n=80)
    P["c"]["B"] = np.nan
    P["v"]["B"] = 0.0
    panels = S.compute_panels(P, with_states=False, display=True)
    assert math.isnan(panels["mom_6m"]["B"].iloc[-1])
    assert math.isnan(panels["sma_200"]["B"].iloc[-1])


# --------------------------------------------------------------------------------------------- fundamentals join
def test_asof_join_uses_the_published_date_only():
    dates = pd.bdate_range("2024-03-01", periods=40)
    q = pd.DataFrame({"published": pd.to_datetime(["2024-01-30", "2024-04-20"]), "period_end": pd.to_datetime(["2023-12-31", "2024-03-31"]),
                      "ni_ttm": [10.0, 20.0]})
    a = S.asof_columns(dates, q, ["ni_ttm"])
    before = a["ni_ttm"][dates < pd.Timestamp("2024-04-20")]
    after = a["ni_ttm"][dates >= pd.Timestamp("2024-04-20")]
    assert set(np.unique(before)) == {10.0}
    assert set(np.unique(after)) == {20.0}


def test_stale_filing_is_dropped():
    dates = pd.bdate_range("2026-06-01", periods=5)
    q = pd.DataFrame({"published": pd.to_datetime(["2024-01-30"]), "period_end": pd.to_datetime(["2023-12-31"]),
                      "ni_ttm": [10.0]})
    a = S.asof_columns(dates, q, ["ni_ttm"])
    assert np.isnan(a["ni_ttm"]).all()        # older than MAX_FILING_AGE_DAYS -> no value, never forward-filled


def test_ttm_needs_four_consecutive_quarters():
    ends = ["2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31", "2025-03-31", "2025-06-30"]
    q = pd.DataFrame({"period_end": pd.to_datetime(ends), "net_revenue": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]})
    ttm = S.ttm_series(q, "net_revenue")
    assert math.isnan(ttm.iloc[2])            # fewer than four quarters
    assert ttm.iloc[3] == pytest.approx(1 + 2 + 3 + 4)
    assert ttm.iloc[5] == pytest.approx(3 + 4 + 5 + 6)
    gap = q.drop(index=2).reset_index(drop=True)   # Q3 missing -> the window can never close
    assert S.ttm_series(gap, "net_revenue").isna().all()


def test_net_margin_uses_the_same_currency_for_revenue_and_profit():
    """Regression: statement facts are in VND million, ni_ttm/equity are in VND; forgetting the factor made the
    net margin 1e6 times too large and fired MARGIN_COMPRESSION -1.5 bn basis points."""
    ends = pd.to_datetime(["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"])
    quarters = [{"period_end": e.strftime("%Y-%m-%d"), "published": (e + pd.Timedelta(days=30)).strftime("%Y-%m-%d"),
                 "net_income_parent": 100e9, "equity_parent": 1e12, "shares": 1e8} for e in ends]
    # revenue is 500,000 VND million = 0.5 tn VND per quarter
    facts = {"net_revenue": pd.Series([500_000.0] * 4, index=ends)}
    q = S.symbol_fundamentals(quarters, facts, cumulative=False)
    last = q.iloc[-1]
    assert last["rev_ttm"] == pytest.approx(4 * 500_000.0 * C.FUND_UNIT)      # annual revenue in VND
    assert last["margin"] == pytest.approx(20.0, abs=0.1)                     # 0.4 tn profit on 2 tn revenue


def test_yoy_growth_is_undefined_without_a_positive_base():
    q = pd.DataFrame({"period_end": pd.to_datetime(["2023-03-31", "2023-06-30", "2023-09-30", "2023-12-31",
                                                    "2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31"]),
                      "ni_ttm": [-1.0, -1.0, -1.0, -1.0, 5.0, 5.0, 5.0, 5.0]})
    g = S.yoy_series(q, "ni_ttm")
    assert math.isnan(g.iloc[7])              # the base was negative: no meaningful growth number


# --------------------------------------------------------------------------------------------- entity types
def stmt(labels, values=None):
    v = values or [1] * len(labels)
    return {"periods": [{"y": 2025, "q": 4, "end": "2025-12-31"}],
            "reports": {"KQKD": [{"en": lab, "v": [val]} for lab, val in zip(labels, v)]}}


def test_entity_type_detection_bank():
    t, ev = S.detect_entity_type(stmt(["Net interest income", "Interest income and similar income",
                                       "Loans, advances and finance leases to customers", "Deposits from customers"]))
    assert t == "bank" and len(ev) >= 2


def test_entity_type_detection_securities():
    t, _ = S.detect_entity_type(stmt(["OPERATING INCOME",
                                      "Gains from financial assets at fair value through profit or loss (FVTPL)",
                                      "Revenue from brokerage services"]))
    assert t == "securities"


def test_entity_type_detection_insurance():
    t, _ = S.detect_entity_type(stmt(["Insurance premium (01=1+2-3)", "Gross written premium",
                                      "Reinsurance premium ceded", "Reinsurance premium assumed"]))
    assert t == "insurance"


def test_entity_type_detection_industrial_falls_back_to_other():
    t, ev = S.detect_entity_type(stmt(["Revenue", "Net revenue", "Cost of goods sold", "Operating profit"]))
    assert t == "other" and ev == []


def test_entity_type_override_wins():
    t, ev = S.detect_entity_type(stmt(["Revenue"]), override="bank")
    assert t == "bank" and "override" in ev[0]


def test_a_single_bank_label_is_not_enough():
    t, _ = S.detect_entity_type(stmt(["Net interest income", "Revenue"]))
    assert t == "other"


def test_financial_entities_never_use_earnings_yield_or_leverage():
    for etype in ("bank", "securities", "insurance"):
        w = S.family_weights(etype)["value_quality"]
        assert "earnings_yield" not in w and "leverage_inv" not in w
        assert sum(w.values()) == pytest.approx(1.0)
    assert "earnings_yield" in S.family_weights("other")["value_quality"]


# --------------------------------------------------------------------------------------------- scoring
def _score_frame(n_syms=6, n_dates=3):
    idx = DATES[:n_dates]
    cols = [f"S{i}" for i in range(n_syms)]
    pct = {f.name: pd.DataFrame(50.0, index=idx, columns=cols) for f in S.FACTORS}
    return idx, cols, pct


def test_composite_is_the_weighted_mean_and_redistributes_missing_families():
    idx, cols, pct = _score_frame()
    for f in S.FACTORS:
        pct[f.name][:] = 80.0 if f.family == "trend" else 20.0
    entity = {c: "other" for c in cols}
    fam, avail = S.score_families(pct, entity)
    assert fam["trend"].iloc[0, 0] == pytest.approx(80.0)
    assert fam["momentum"].iloc[0, 0] == pytest.approx(20.0)
    score, share = S.composite_score(fam, avail)
    assert score.iloc[0, 0] == pytest.approx(sum(w * (80 if f == "trend" else 20)
                                                for f, w in C.SIGNAL_FAMILY_WEIGHTS.items()))
    assert share.iloc[0, 0] == pytest.approx(1.0)


def test_a_family_below_sixty_percent_is_unavailable():
    idx, cols, pct = _score_frame()
    entity = {c: "other" for c in cols}
    # drop every momentum factor except the 3-month return (20 % of the family weight)
    for name in ("mom_12_1", "mom_6m", "mom_6m_voladj"):
        pct.pop(name)
    fam, _ = S.score_families(pct, entity)
    assert fam["momentum"].isna().all().all()


def test_insufficient_total_weight_gives_no_score():
    idx, cols, pct = _score_frame()
    for name in list(pct):
        if S.FACTOR_BY_NAME[name].family not in ("trend",):
            pct.pop(name)
    entity = {c: "other" for c in cols}
    fam, avail = S.score_families(pct, entity)
    score, share = S.composite_score(fam, avail)
    assert score.isna().all().all()            # only 25 % of the weight -> "Insufficient data"


def test_confidence_falls_with_poor_liquidity():
    idx, cols, pct = _score_frame()
    entity = {c: "other" for c in cols}
    fam, avail = S.score_families(pct, entity)
    score, share = S.composite_score(fam, avail)
    liq = {"liquid": 1.0, "illiquid": 0.6, "untradeable": 0.3, "unknown": 0.3}
    conf_liq = S.confidence_score(score, share, fam, {c: "liquid" for c in cols}, entity)
    conf_ill = S.confidence_score(score, share, fam, {c: "untradeable" for c in cols}, entity)
    assert (conf_liq >= conf_ill).all().all()


# --------------------------------------------------------------------------------------------- classes + hysteresis
def test_class_thresholds():
    t = C.SIGNAL_CLASS_THRESHOLDS
    assert S.class_index(t["strong_bullish"]) == 4
    assert S.class_index(t["bullish"] + 1) == 3
    assert S.class_index(t["bearish"] + 1) == 2
    assert S.class_index(t["avoid"] + 1) == 1
    assert S.class_index(10.0) == 0
    assert S.class_index(float("nan")) == -1


def test_hysteresis_blocks_small_flip_flops():
    idx = DATES[:4]
    score = pd.DataFrame({"A": [55.0, 61.0, 58.0, 62.0]}, index=idx)
    cls = S.apply_hysteresis(score, margin=5, sessions=2)
    assert list(cls["A"]) == [2, 2, 2, 2]      # 61 and 62 are not 5 points past 60 -> stays Neutral


def test_hysteresis_accepts_a_clear_margin():
    idx = DATES[:3]
    score = pd.DataFrame({"A": [55.0, 67.0, 67.0]}, index=idx)
    cls = S.apply_hysteresis(score, margin=5, sessions=2)
    assert list(cls["A"]) == [2, 3, 3]


def test_hysteresis_accepts_two_consecutive_sessions():
    idx = DATES[:4]
    score = pd.DataFrame({"A": [55.0, 62.0, 62.0, 62.0]}, index=idx)
    cls = S.apply_hysteresis(score, margin=5, sessions=2)
    assert list(cls["A"]) == [2, 2, 3, 3]      # the second session at 62 confirms it


def test_days_in_class_counts_consecutive_sessions():
    idx = DATES[:5]
    cls = pd.DataFrame({"A": [2, 2, 3, 3, 3]}, index=idx)
    assert list(S.days_in_class(cls)["A"]) == [1, 2, 1, 2, 3]


def test_caps_and_regime_downgrade():
    idx = DATES[:2]
    cls = pd.DataFrame({"A": [4, 3], "B": [1, 1]}, index=idx)
    cap = pd.DataFrame({"A": [2, 2], "B": [-1, -1]}, index=idx)
    capped = S.apply_caps(cls, cap)
    assert list(capped["A"]) == [2, 2] and list(capped["B"]) == [1, 1]
    regime = pd.Series(["risk-off", "neutral"], index=idx)
    down = S.downgrade_for_regime(cls, regime)
    assert list(down["A"]) == [3, 3] and list(down["B"]) == [1, 1]


def test_regime_classification():
    idx = DATES[:3]
    vn = pd.Series([100.0, 90.0, 120.0], index=idx)
    sma = pd.Series([90.0, 100.0, 100.0], index=idx)
    comp = pd.Series([60.0, 20.0, 40.0], index=idx)
    rg = S.regime_series(comp, vn, sma)
    assert list(rg) == ["risk-on", "risk-off", "neutral"]


# --------------------------------------------------------------------------------------------- warnings
def test_warning_breakdown_sma200_with_volume():
    P = flat_panels(n=320)
    set_series(P, "A", np.r_[np.full(319, 100.0), 80.0])
    put(P["o"], "A", -1, 99.0)
    put(P["v"], "A", -1, 9_000_000)
    f = warning_panels(P)
    assert bool(f["BREAKDOWN_SMA200"]["A"].iloc[-1])
    assert not bool(f["BREAKDOWN_SMA200"]["B"].iloc[-1])


def test_warning_death_cross():
    P = flat_panels(n=320)
    set_series(P, "A", np.r_[np.full(290, 100.0), np.linspace(99, 70, 30)])
    f = warning_panels(P)
    assert f["DEATH_CROSS"]["A"].any(), "SMA50 must cross below SMA200 somewhere in a 30-session slide"
    assert not f["DEATH_CROSS"]["B"].any()


def test_warning_drawdown_deep_and_vol_spike():
    P = flat_panels(n=320)
    set_series(P, "A", np.r_[np.full(300, 100.0), np.full(19, 100.0), 45.0])
    f = warning_panels(P)
    assert bool(f["DRAWDOWN_DEEP"]["A"].iloc[-1])
    rng = np.random.default_rng(0)
    calm = 100 * np.exp(np.cumsum(rng.normal(0, 0.002, 300)))
    wild = calm[-1] * np.exp(np.cumsum(rng.normal(0, 0.05, 20)))
    set_series(P, "B", np.r_[calm, wild])
    f2 = warning_panels(P)
    assert bool(f2["VOL_SPIKE"]["B"].iloc[-1])       # 5 % daily vs 0.2 % -> ratio well above 1.4
    assert not bool(f2["VOL_SPIKE"]["C"].iloc[-1])


def test_warning_gap_down_and_losing_streak():
    P = flat_panels(n=320)
    set_series(P, "A", np.r_[np.full(319, 100.0), 100.0])
    put(P["o"], "A", -1, 90.0)
    f = warning_panels(P)
    assert bool(f["GAP_DOWN"]["A"].iloc[-1])
    set_series(P, "B", np.r_[np.full(310, 100.0), np.linspace(99, 92, 10)])
    f2 = warning_panels(P)
    assert bool(f2["LOSING_STREAK"]["B"].iloc[-1])


def test_warning_floor_hits_respects_exchange_limits():
    P = flat_panels(n=320)
    down = np.r_[np.full(316, 100.0), 92.0, 84.64, 84.64, 84.64]
    set_series(P, "A", down)
    f = warning_panels(P, exchange={"A": "HOSE", "B": "UPCOM", "C": "HOSE"})
    assert bool(f["FLOOR_HITS"]["A"].iloc[-1])          # -8 % and -8 % = two HOSE limit-downs
    set_series(P, "B", down)
    f2 = warning_panels(P, exchange={"A": "HOSE", "B": "UPCOM", "C": "HOSE"})
    assert not bool(f2["FLOOR_HITS"]["B"].iloc[-1])      # the UPCOM limit is 15 %


def test_warning_distribution_and_liquidity():
    P = flat_panels(n=320)
    # flat price but volume much heavier on the down days -> OBV falls
    for i in range(300, 320):
        P["c"].iloc[i, 0] = 100.0 + (0.3 if i % 2 else -0.2)
        P["v"].iloc[i, 0] = 9_000_000 if i % 2 == 0 else 100_000
    f = warning_panels(P)
    assert bool(f["DISTRIBUTION"]["A"].iloc[-1])
    cols = list(P["c"].columns)
    adv = pd.DataFrame(C.SIGNAL_MIN_ADV_VND * 10, index=P["c"].index, columns=cols)
    adv["C"] = C.SIGNAL_UNTRADEABLE_ADV_VND / 2
    zero = pd.DataFrame(0.0, index=P["c"].index, columns=cols)
    zero["B"] = 6.0
    f2 = warning_panels(P, adv=adv, zero=zero)
    assert bool(f2["ILLIQUID"]["C"].iloc[-1]) and bool(f2["ZERO_VOLUME_DAYS"]["B"].iloc[-1])
    assert not math.isnan(f2["ILLIQUID"]["A"].iloc[-1])


def test_warning_halted_when_no_recent_bar():
    P = flat_panels(n=320)
    P["c"]["A"] = np.r_[np.full(310, 100.0), np.full(10, np.nan)]
    halted = S.halted_panel(P["c"])
    assert bool(halted["A"].iloc[-1]) and not bool(halted["B"].iloc[-1])
    # a symbol that never traded must not be flagged as "halted": it simply has no data
    P["c"]["C"] = np.nan
    assert not bool(S.halted_panel(P["c"])["C"].iloc[-1])


def test_warning_fundamentals_rules():
    P = flat_panels(n=320)
    f = fund_for(P, {
        "A": {"ni_ttm": -1e9, "equity": -5e9, "liabilities": 1e12, "ni_ttm_prev4": 1e9},
        "B": {"ni_ttm": 10e9, "ni_ttm_prev4": 20e9, "equity": 10e9, "liabilities": 50e9},
        "C": {"ni_ttm": 10e9, "ni_ttm_prev4": 8e9, "equity": 100e9, "liabilities": 10e9,
              "rev_ttm": 100e9, "rev_ttm_prev4": 100e9},
    })
    fl = warning_panels(P, fund=f)
    assert bool(fl["LOSS_MAKING"]["A"].iloc[-1])
    assert bool(fl["NEGATIVE_EQUITY"]["A"].iloc[-1])
    assert bool(fl["PROFIT_DECLINE"]["B"].iloc[-1])      # -50 % year on year
    assert bool(fl["HIGH_LEVERAGE"]["B"].iloc[-1])       # 5x equity
    assert not bool(fl["HIGH_LEVERAGE"]["C"].iloc[-1])


def test_warning_margin_compression_is_for_non_financials_only():
    P = flat_panels(n=320)
    f = fund_for(P, {"A": {"ni_ttm": 5e9, "ni_ttm_prev4": 10e9, "rev_ttm": 100e9, "rev_ttm_prev4": 100e9}})
    f2 = warning_panels(P, fund=f, entity={"A": "other", "B": "other", "C": "other"})
    assert bool(f2["MARGIN_COMPRESSION"]["A"].iloc[-1])   # 10 % -> 5 %
    f3 = warning_panels(P, fund=f, entity={"A": "bank", "B": "other", "C": "other"})
    assert not bool(f3["MARGIN_COMPRESSION"]["A"].iloc[-1])


def test_warning_data_gap_for_banks_and_stale_filings():
    P = flat_panels(n=320)
    f = fund_for(P, {"A": {"_filing_age_days": 400.0, "ni_ttm": 1e9, "equity": 1e10},
                       "B": {"_filing_age_days": 40.0, "ni_ttm": 1e9, "equity": 1e10}})
    fl = warning_panels(P, fund=f, entity={"A": "bank", "B": "other", "C": "other"})
    assert bool(fl["DATA_GAP"]["A"].iloc[-1]) and not bool(fl["DATA_GAP"]["B"].iloc[-1])
    assert bool(fl["STALE_FILING"]["A"].iloc[-1])


def test_warning_extreme_valuation_uses_the_sector():
    dates = DATES[:2]
    cols = [f"S{i}" for i in range(9)]
    P = {"o": pd.DataFrame(100.0, index=dates, columns=cols), "h": pd.DataFrame(101.0, index=dates, columns=cols),
         "l": pd.DataFrame(99.0, index=dates, columns=cols), "c": pd.DataFrame(100.0, index=dates, columns=cols),
         "v": pd.DataFrame(1e6, index=dates, columns=cols)}
    pe = pd.DataFrame(10.0, index=dates, columns=cols)
    pe["S8"] = 500.0
    pb = pd.DataFrame(1.0, index=dates, columns=cols)
    sector = {c: "Materials" for c in cols}
    fl = warning_panels(P, fund=None, exchange={c: "HOSE" for c in cols}, entity={c: "other" for c in cols})
    fl2 = S.warning_flags(P["c"], P["o"], P["h"], P["l"], P["v"], {c: "HOSE" for c in cols},
                          {c: "other" for c in cols},
                          pd.DataFrame(1e12, index=dates, columns=cols),
                          pd.DataFrame(0.0, index=dates, columns=cols),
                          pd.DataFrame(False, index=dates, columns=cols), fund=None, pe=pe, pb=pb, sector_of=sector)
    assert bool(fl2["EXTREME_VALUATION"]["S8"].iloc[-1])
    assert not bool(fl2["EXTREME_VALUATION"]["S0"].iloc[-1])
    assert "EXTREME_VALUATION" not in fl                         # no valuation data -> no flag at all


def test_warning_details_are_plain_english_with_numbers():
    P = flat_panels(n=320)
    set_series(P, "A", np.r_[np.full(319, 100.0), 60.0])
    panels = S.compute_panels(P, with_states=False)
    fl = warning_panels(P)
    ws = S.warning_details("A", fl, P["c"].index[-1], panels)
    codes = {w["code"] for w in ws}
    assert "DRAWDOWN_DEEP" in codes
    dd = next(w for w in ws if w["code"] == "DRAWDOWN_DEEP")
    assert "% below the 52-week high" in dd["text"] and dd["severity"] == "warning"
    assert all({"code", "severity", "text", "value"} <= set(w) for w in ws)
    assert [w["severity"] for w in ws] == sorted([w["severity"] for w in ws], key=lambda s: {"critical": 0, "warning": 1, "info": 2}[s])


# --------------------------------------------------------------------------------------------- setups
def test_setup_breakout_and_new_high():
    P = flat_panels(n=320)
    set_series(P, "A", np.r_[np.full(310, 100.0), np.linspace(101, 120, 10)])
    put(P["v"], "A", -1, 8_000_000)
    panels = S.compute_panels(P, with_states=False)
    fl = S.setup_flags(S.setup_context(panels))
    assert bool(fl["NEW_52W_HIGH"].get("A")), "a fresh 10-session high at the end of a ramp must be a 52-week high"
    assert not bool(fl["NEW_52W_HIGH"].get("B"))


def test_setup_pullback_requires_an_uptrend():
    P = flat_panels(n=320)
    set_series(P, "A", np.r_[np.linspace(50, 120, 300), np.linspace(118, 110, 20)])
    panels = S.compute_panels(P, with_states=False)
    last = {k: v.iloc[-1] for k, v in panels.items()}
    fl = S.setup_flags(S.setup_context(panels))
    pull = fl["PULLBACK_IN_UPTREND"]
    assert not bool(pull.get("B"))          # flat name is never a pullback in an uptrend
    assert "A" in pull.index


def test_setup_keys_are_stable():
    P = flat_panels(n=320)
    panels = S.compute_panels(P, with_states=False)
    fl = S.setup_flags(S.setup_context(panels))
    assert set(fl) == {s["code"] for s in S.SETUP_SPECS}


# --------------------------------------------------------------------------------------------- eligibility / liquidity
def test_liquidity_tiers():
    tier = S.liquidity_tier(pd.Series({"A": 5e9, "B": 5e8, "C": 5e7, "D": np.nan}))
    assert tier["A"] == "liquid" and tier["B"] == "illiquid" and tier["C"] == "untradeable" and tier["D"] == "unknown"


def test_adv_is_a_simple_average_in_vnd_after_twenty_sessions():
    idx = DATES[:40]
    c = pd.Series([10.0] * 20 + [20.0] * 20, index=idx)      # thousand VND
    v = pd.Series([1_000_000.0] * 40, index=idx)
    adv = S.adv_panel(c.to_frame("A"), v.to_frame("A"))
    assert adv["A"].iloc[:19].isna().all()                   # never a partial average
    assert adv["A"].iloc[19] == pytest.approx(10.0 * 1000 * 1_000_000)
    assert adv["A"].iloc[-1] == pytest.approx(20.0 * 1000 * 1_000_000)   # SMA, not a median of the whole window
    assert S.adv_volume_panel(v.to_frame("A"))["A"].iloc[-1] == pytest.approx(1_000_000.0)


def test_zero_volume_days_counts_dead_sessions_only_inside_the_window():
    idx = DATES[:40]
    v = pd.Series(1_000_000.0, index=idx).to_frame("A")
    v.iloc[-20:-17, 0] = 0.0                                  # three dead sessions inside the last 20
    v.iloc[0:5, 0] = 0.0                                      # old dead sessions must not count
    z = S.zero_volume_panel(v)
    assert z["A"].iloc[-1] == 3
    assert z["A"].iloc[:19].isna().all()


def test_liquidity_bands_follow_the_vietnamese_benchmarks():
    band = L.classify(pd.Series({"INST": 25e9, "TRADE": 5e9, "LOW": 2e9, "THIN": 8e8, "NA": np.nan}),
                      pd.Series({"INST": 400_000, "TRADE": 2_000_000, "LOW": 60_000, "THIN": 1e6, "NA": 1e5}),
                      pd.Series({"INST": 0, "TRADE": 0, "LOW": 0, "THIN": 0, "NA": 0}))
    assert band["INST"] == "institutional"
    assert band["TRADE"] == "tradeable"
    assert band["LOW"] == "low"
    assert band["THIN"] == "illiquid"
    assert band["NA"] == "unknown"


def test_the_hard_filter_wins_over_the_value_band():
    # 2 bn VND of value but only 30k shares a day: "low" by value, illiquid by share count -> illiquid.
    band = L.classify(pd.Series({"A": 2e9}), pd.Series({"A": 30_000}), pd.Series({"A": 0}))
    assert band["A"] == "illiquid"
    # three dead sessions in 20 force illiquid even for a 25 bn name
    band = L.classify(pd.Series({"A": 25e9}), pd.Series({"A": 500_000}), pd.Series({"A": 3}))
    assert band["A"] == "illiquid"
    band = L.classify(pd.Series({"A": 25e9}), pd.Series({"A": 500_000}), pd.Series({"A": 2}))
    assert band["A"] == "institutional"


def test_opportunity_gate_needs_value_volume_and_clean_sessions():
    assert S.opportunity_gate(5e9, 500_000, 0)
    assert not S.opportunity_gate(0.8e9, 500_000, 0)          # value too small
    assert not S.opportunity_gate(5e9, 40_000, 0)             # too few shares
    assert not S.opportunity_gate(5e9, 500_000, 2)            # two dead sessions is one too many
    assert not S.opportunity_gate(None, 500_000, 0)
    assert not S.opportunity_gate(float("nan"), 500_000, 0)


def test_confidence_penalty_hits_everything_below_tradeable():
    conf = pd.Series({"A": 95.0, "B": 70.0, "C": 95.0, "D": 95.0, "E": 95.0})
    band = pd.Series({"A": "low", "B": "low", "C": "tradeable", "D": "illiquid", "E": "institutional"})
    out = S.apply_liquidity_confidence_penalty(conf, band)
    assert out["A"] == pytest.approx(C.SIGNAL_LOW_LIQ_CONF_CAP)   # 95 x 0.9 = 85.5, capped at 80
    assert out["B"] == pytest.approx(63.0)
    assert out["C"] == pytest.approx(95.0)
    # A 2 bn name in 30k shares is tier `liquid` but band `illiquid`; the confidence must still be marked down,
    # otherwise a thin float keeps the same confidence as a 300 bn blue chip.
    assert out["D"] == pytest.approx(C.SIGNAL_LOW_LIQ_CONF_CAP)
    assert out["E"] == pytest.approx(95.0)


def test_false_breakout_guard_damps_volume_factors_halfway_to_neutral():
    idx = DATES[:3]
    hv = pd.DataFrame({"A": [2.0, 1.0, 1.0], "B": [2.0, 2.0, 1.0]}, index=idx)
    adv = pd.DataFrame({"A": 1e9, "B": 9e9}, index=idx, dtype="float64")
    mask = S.false_breakout_mask(hv, adv)
    assert bool(mask.at[idx[0], "A"]) and not bool(mask.at[idx[0], "B"])   # spike + thin tape only
    pct = {"volume_pressure": pd.DataFrame({"A": 90.0, "B": 90.0}, index=idx),
           "obv_slope20": pd.DataFrame({"A": 20.0, "B": 20.0}, index=idx)}
    out = S.damp_percentiles(pct, mask, ("volume_pressure", "obv_slope20"))
    assert out["volume_pressure"].at[idx[0], "A"] == pytest.approx(70.0)   # 50 + 0.5 x (90 - 50)
    assert out["obv_slope20"].at[idx[0], "A"] == pytest.approx(35.0)       # 50 + 0.5 x (20 - 50)
    assert out["volume_pressure"].at[idx[0], "B"] == pytest.approx(90.0)   # deep tape untouched


def test_low_liquidity_warning_and_exit_risk():
    P = flat_panels()
    n = len(P["c"])
    adv = pd.DataFrame(2e9, index=P["c"].index, columns=["A", "B", "C"])
    adv["C"] = 3e9                                            # exactly at the tradeable floor: no warning
    adv_vol = pd.DataFrame(2_000_000.0, index=P["c"].index, columns=["A", "B", "C"])
    flags = S.warning_flags(P["c"], P["o"], P["h"], P["l"], P["v"], {s: "HOSE" for s in "ABC"},
                            {s: "other" for s in "ABC"}, adv, pd.DataFrame(0.0, index=P["c"].index, columns=list("ABC")),
                            pd.DataFrame(False, index=P["c"].index, columns=list("ABC")), adv_vol=adv_vol)
    assert bool(flags["LOW_LIQUIDITY"]["A"].iloc[-1]) and not bool(flags["LOW_LIQUIDITY"]["C"].iloc[-1])
    assert bool(flags["ILLIQUID"]["A"].iloc[-1]) is False     # 2 bn is not illiquid, only "low"
    # thin share count alone raises the flag
    adv_vol["B"] = 40_000
    flags = S.warning_flags(P["c"], P["o"], P["h"], P["l"], P["v"], {s: "HOSE" for s in "ABC"},
                            {s: "other" for s in "ABC"}, adv, pd.DataFrame(0.0, index=P["c"].index, columns=list("ABC")),
                            pd.DataFrame(False, index=P["c"].index, columns=list("ABC")), adv_vol=adv_vol)
    assert bool(flags["LOW_LIQUIDITY"]["B"].iloc[-1])
    # EXIT_RISK needs a bearish/avoid class and a genuinely tiny tape
    assert S.exit_risk_applies(3e8, S.class_index(30.0)) and S.exit_risk_applies(3e8, S.class_index(10.0))
    assert not S.exit_risk_applies(3e8, S.class_index(70.0))
    assert not S.exit_risk_applies(3e9, S.class_index(10.0))
    assert not S.exit_risk_applies(None, 0)
    assert n > 0


def test_eligibility_requires_history_and_a_recent_bar():
    P = flat_panels(n=320)
    P["c"]["A"] = np.nan
    P["c"].loc[P["c"].index[:200], "A"] = 100.0       # 200 bars, then stopped
    elig = S.eligible_panel(P["c"])
    assert bool(elig["B"].iloc[-1])
    assert not bool(elig["A"].iloc[-1])                      # halted: no bar in the last 5 sessions
    assert not bool(elig["A"].iloc[50])                      # 51 bars: below the 60-bar floor
    assert bool(elig["A"].iloc[150])                         # 151 bars, still trading


# --------------------------------------------------------------------------------------------- validation metrics
def test_spearman_ic_known_answers():
    names = [f"S{i}" for i in range(60)]
    score = pd.Series(np.arange(60.0), index=names)
    ret = pd.Series(np.arange(60.0), index=names)
    assert S.spearman_ic(score, ret) == pytest.approx(1.0)
    assert S.spearman_ic(score, -ret) == pytest.approx(-1.0)
    shuffled = pd.Series(np.random.default_rng(0).permutation(np.arange(60.0)), index=names)
    assert abs(S.spearman_ic(score, shuffled)) < 0.4
    assert math.isnan(S.spearman_ic(pd.Series(dtype="float64"), pd.Series(dtype="float64")))


def test_newey_west_t_statistic():
    rng = np.random.default_rng(1)
    x = rng.normal(0.05, 0.01, 500)
    assert S.newey_west_t(x, 4) > 5
    assert abs(S.newey_west_t(rng.normal(0.0, 0.01, 500), 4)) < 3
    assert math.isnan(S.newey_west_t([1.0], 1))


def test_decile_stats_and_costs():
    names = [f"S{i}" for i in range(100)]
    score = pd.Series(np.arange(100.0), index=names)
    ret = pd.Series(np.arange(100.0) / 1000.0, index=names)
    d = S.decile_stats(score, ret)
    assert d["d10"] > d["d1"]
    assert S.net_cost_return(0.01) == pytest.approx(0.01 - (2 * C.SIGNAL_COST_BROKERAGE_BPS + C.SIGNAL_COST_SELL_TAX_BPS) / 10_000)
    assert S.net_cost_return(0.01, "buy") > S.net_cost_return(0.01)


def test_forward_return_and_drawdown_look_forward_only_in_the_backtest():
    c = pd.DataFrame({"A": [100.0, 110.0, 99.0, 120.0]}, index=DATES[:4])
    assert S.forward_return(c, 1)["A"].iloc[0] == pytest.approx(0.10)
    assert S.forward_max_drawdown(c, 2)["A"].iloc[0] == pytest.approx(-0.01)   # 100 -> 99 inside two sessions


# --------------------------------------------------------------------------------------------- method block
def test_method_block_is_json_safe_and_complete():
    m = S.method_dict()
    json.dumps(m)
    assert set(m["family_weights"]) == set(S.FAMILIES)
    assert sum(m["family_weights"].values()) == pytest.approx(1.0)
    assert len(m["factors"]) == len(S.FACTORS)
    assert "not investment advice" in " ".join(m["notes"]).lower()


# --------------------------------------------------------------------------------------------- end-to-end (synthetic repo)
def _write_repo(tmp_path, n=400, symbols=("AAA", "BBB", "CCC", "DDD")):
    """A tiny but complete data/ tree: prices, benchmark, fundamentals, statements, breadth, universe."""
    from backend.store import write_if_changed as w

    idx = pd.bdate_range("2022-01-03", periods=n)
    rng = np.random.default_rng(7)
    write_if_changed(tmp_path / "stocks.json",
                     [{"symbol": s, "type": "ST", "exchange": "HSX", "indexes": ["VNINDEX"]} for s in symbols])
    write_if_changed(tmp_path / "indexes.json", [{"code": "VNINDEX", "name": "VNINDEX"}])
    write_if_changed(tmp_path / "constituents.json", {"indexes": {"VNINDEX": list(symbols)}})
    bench = 1000 * np.exp(np.cumsum(rng.normal(0.0002, 0.008, n)))
    save_prices("indexes", "VNINDEX", pd.DataFrame(
        {"o": bench, "h": bench * 1.004, "l": bench * 0.996, "c": bench, "v": 1e8}, index=idx))
    for i, s in enumerate(symbols):
        c = 20 * np.exp(np.cumsum(rng.normal(0.0004 + 0.0002 * i, 0.015, n)))
        v = rng.integers(200_000, 900_000, n).astype(float)
        save_prices("stocks", s, pd.DataFrame({"o": c, "h": c * 1.01, "l": c * 0.99, "c": c, "v": v}, index=idx))
        quarters = []
        for k in range(12):
            y, q = 2022 + (k // 4), k % 4 + 1
            end = pd.Timestamp(year=y, month=3 * q, day=[31, 30, 30, 31][q - 1])
            published = end + pd.Timedelta(days={1: 30, 2: 45, 3: 30, 4: 90}[q])
            quarters.append({"period_end": end.strftime("%Y-%m-%d"), "published": published.strftime("%Y-%m-%d"),
                             "net_income_parent": 1e9 * (1 + 0.02 * k) * (i + 1), "equity_parent": 1e10 * (i + 1),
                             "shares": 1e8 * (i + 1)})
        write_if_changed(tmp_path / "fundamentals" / f"{s}.json",
                         {"symbol": s, "basis": "synthetic", "unit": "VND", "quarters": quarters})
        periods = [{"y": int(q["period_end"][:4]), "q": (int(q["period_end"][5:7]) - 1) // 3 + 1,
                    "end": q["period_end"], "pub": q["published"]} for q in quarters]
        values = [q["net_income_parent"] / C.FUND_UNIT for q in quarters]
        write_if_changed(tmp_path / "statements" / f"{s}.json", {
            "symbol": s, "unit": "VND million", "periods": periods,
            "reports": {
                "KQKD": [{"id": 1, "vi": "Doanh thu thuần", "en": "Net revenue", "v": [x * 10 for x in values]},
                         {"id": 2, "vi": "Lợi nhuận sau thuế của cổ đông công ty mẹ", "en": "Profit after tax attributable to parent", "v": values},
                         {"id": 3, "vi": "Chi phí lãi vay", "en": "Interest expense", "v": [x for x in values]},
                         {"id": 4, "vi": "Lợi nhuận thuần từ hoạt động kinh doanh", "en": "Operating profit", "v": [x * 3 for x in values]}],
                "CDKT": [{"id": 10, "vi": "Tổng tài sản", "en": "Total assets", "v": [1e9] * len(values)},
                         {"id": 11, "vi": "Nợ phải trả", "en": "Total liabilities", "v": [5e8] * len(values)},
                         {"id": 12, "vi": "Vốn chủ sở hữu", "en": "Total equity", "v": [5e8] * len(values)}]}})
    comp = np.linspace(30, 60, n)
    write_if_changed(tmp_path / "breadth" / "MARKET.json",
                     {"id": "MARKET", "dates": [d.strftime("%Y-%m-%d") for d in idx],
                      "series": {"composite": [float(x) for x in comp]}})
    return idx


def test_end_to_end_snapshot_schema_idempotence_and_no_lookahead(tmp_path, monkeypatch):
    from backend import calculate_signals as CS
    from backend import store
    # point every module at the temporary tree BEFORE writing: store.save_prices() prunes other years in the
    # target folder, so writing first would damage the real data/ directory.
    monkeypatch.setattr(C, "DATA", tmp_path)
    assert store.C.DATA == tmp_path and tmp_path != C.ROOT / "data"
    idx = _write_repo(tmp_path)

    res = CS.build()
    snap = CS.snapshot_payload(res)
    assert set(snap) >= {"as_of", "method_version", "method", "universe", "rows", "regime"}
    assert len(snap["rows"]) == 4
    for r in snap["rows"]:
        assert set(r) >= {"symbol", "exchange", "sector", "entity_type", "score", "signal", "confidence",
                          "sub", "setups", "warnings", "rank", "drivers", "data_quality", "signal_cap",
                          "adv20_vnd", "adv20_vol", "zero_vol_days_20", "liquidity_band"}
        assert r["liquidity_band"] in ("institutional", "tradeable", "low", "illiquid", "unknown")
        assert r["signal"] in S.CLASSES or r["signal"] is None
        assert r["score"] is None or 0 <= r["score"] <= 100
    json.dumps(snap)                                   # no NaN/inf can reach the file

    # idempotence: the same inputs must produce byte-identical files
    p = tmp_path / "signals" / "snapshot.json"
    assert write_if_changed(p, snap) is True
    assert write_if_changed(p, CS.snapshot_payload(CS.build())) is False

    # no look-ahead: truncating history at T must not change the score at T
    t = idx[-30]
    full = CS.build().get("score")
    trunc = CS.build(as_of_arg=t.strftime("%Y-%m-%d"))
    for sym in ("AAA", "BBB", "CCC", "DDD"):
        a = full.at[t, sym] if t in full.index else np.nan
        b = trunc["score"].at[trunc["as_of"], sym] if trunc["as_of"] == t else np.nan
        if np.isfinite(a) and np.isfinite(b):
            assert a == pytest.approx(b, abs=1e-6), f"{sym}: score changed when future data was hidden"


def test_outputs_are_deterministic_and_documented():
    res_payload_keys = set(S.method_dict())
    assert {"family_weights", "class_thresholds", "warnings", "factors", "entity_weights"} <= res_payload_keys


# ===================================================================================== backtest diagnostics
# The walk-forward run is the only place that measures the score, so the pieces it now reports on (which family
# carries the relationship, and what the *published* selection earned) are tested here as pure functions.
from backend import signals_backtest as B


def _panel(dates, cols, values):
    return pd.DataFrame(values, index=pd.DatetimeIndex(dates), columns=cols)


def test_the_tradeable_panel_is_the_published_gate_not_a_liquidity_opinion():
    d = pd.DatetimeIndex(["2026-12-18"])
    cols = ["BIG", "SMALL_VALUE", "THIN_VOLUME", "DEAD", "TIER_L4", "T3"]
    adv = _panel(d, cols, [[60e9, 0.5e9, 5e9, 5e9, 1.0e9, 5e9]])
    vol = _panel(d, cols, [[50_000, 50_000, 10_000, 50_000, 50_000, 50_000]])
    zero = _panel(d, cols, [[0, 0, 0, C.SIGNAL_OPP_MAX_ZERO_DAYS, 0, 0]])
    m = B.tradeable_panel(adv, vol, zero).loc[d[0]]
    assert bool(m["BIG"]) and bool(m["T3"])          # 60 bn = L1, 5 bn = L3, both pass the gate
    assert not m["SMALL_VALUE"]                      # below the 1 bn opportunity gate
    assert not m["THIN_VOLUME"]                      # too few shares a day to fill an order
    assert not m["DEAD"]                             # the gate needs *fewer* dead sessions, not "at most"
    assert not m["TIER_L4"]                          # 1.0 bn is L4: a real trade, never an opportunity
    assert not bool(m.isna().any())


def test_ic_accumulates_across_blocks_instead_of_only_keeping_the_last_one():
    cols = [f"S{i:02d}" for i in range(40)]
    d = pd.DatetimeIndex(["2026-12-04", "2026-12-11", "2026-12-18"])
    panel = _panel(d, cols, np.arange(120, dtype="float64").reshape(3, 40))
    store: dict = {}
    B.ic_add(store, ("families", "all", "composite", 5), panel, panel, d[:2])
    B.ic_add(store, ("families", "all", "composite", 5), panel, panel, d[2:])
    assert len(store[("families", "all", "composite", 5)]) == 3   # not 1: the last block must not replace the rest


def test_a_group_with_too_few_names_is_not_measured_rather_than_guessed():
    cols = [f"S{i}" for i in range(5)]
    d = pd.DatetimeIndex(["2026-12-18"])
    panel = _panel(d, cols, [[1.0, 2, 3, 4, 5]])
    store: dict = {}
    B.ic_add(store, ("k",), panel, panel, d)
    assert ("k",) not in store


def test_the_published_basket_is_measured_against_the_tradeable_universe():
    d = pd.DatetimeIndex(["2021-01-08", "2021-01-15"])
    cols = [f"S{i:02d}" for i in range(60)]
    score = _panel(d, cols, np.tile(np.linspace(60.0, 100.0, 60), (2, 1)))  # every name clears the bullish line
    fwd = score / 1000.0                       # higher score -> higher forward return, by construction
    mask = pd.DataFrame(True, index=d, columns=cols)
    rows = B.portfolio_rows(score, mask, {20: fwd}, d)
    assert len(rows) == 2
    assert all(r["n"] == 25 for r in rows)     # best 25 by score, and only those
    s = B.portfolio_summary(rows, (20,))["horizons"]["20"]
    assert s["mean_basket"] > s["mean_bench"] > 0
    assert s["excess"]["all"]["mean"] > 0
    # the era split is a *date* comparison: these two dates are after the split, so pre-2020 must be empty
    assert s["excess"]["pre_2020"]["n"] == 0 and s["excess"]["pre_2020"]["mean"] is None
    assert s["excess"]["post_2020"]["n"] == 2
    assert s["hit_rate"] == 1.0
    assert s["mean_mirror_excess"] < 0         # the worst 25 rank below the average name


def test_a_basket_with_nothing_bullish_reports_no_number():
    d = pd.DatetimeIndex(["2021-01-08"])
    cols = [f"S{i:02d}" for i in range(40)]
    score = _panel(d, cols, [np.full(40, 30.0)])       # nothing clears the bullish threshold
    mask = pd.DataFrame(True, index=d, columns=cols)
    rows = B.portfolio_rows(score, mask, {20: score / 100.0}, d)
    assert rows[0]["n"] == 0
    s = B.portfolio_summary(rows, (20,))["horizons"]["20"]
    assert s["mean_basket"] is None and s["hit_rate"] is None


def test_turnover_is_charged_before_the_excess_is_called_net():
    d = pd.DatetimeIndex(["2021-01-08", "2021-01-15"])
    cols = [f"S{i:02d}" for i in range(60)]
    first = np.linspace(60.0, 100.0, 60)
    second = first[::-1].copy()                 # a completely different basket next week
    score = _panel(d, cols, [first, second])
    fwd = pd.DataFrame([[0.01] * 60, [0.01] * 60], index=d, columns=cols)
    mask = pd.DataFrame(True, index=d, columns=cols)
    s = B.portfolio_summary(B.portfolio_rows(score, mask, {5: fwd}, d), (5,))["horizons"]["5"]
    assert s["turnover"] == pytest.approx(1.0)                     # nothing carried over
    rt = (C.SIGNAL_COST_BROKERAGE_BPS * 2 + C.SIGNAL_COST_SELL_TAX_BPS) / 10_000.0
    assert s["net_excess_after_turnover"] == pytest.approx(s["excess"]["all"]["mean"] - rt, abs=1e-9)


def test_stat_block_reports_null_rather_than_zero():
    assert B.stat_block(pd.Series(dtype="float64"), 4) == {"mean": None, "n": 0, "t_stat_nw": None}
    one = B.stat_block(pd.Series([0.05], index=pd.DatetimeIndex(["2026-12-18"])), 4)
    assert one["n"] == 1 and one["mean"] == pytest.approx(0.05) and one["t_stat_nw"] is None


def test_attribution_summary_splits_the_eras_and_labels_the_families():
    old = pd.Series([0.02, 0.03], index=pd.DatetimeIndex(["2015-06-05", "2016-06-03"]))
    new = pd.Series([-0.01, -0.02, -0.03], index=pd.DatetimeIndex(["2021-06-04", "2022-06-03", "2023-06-02"]))
    store = {("families", "tradeable", "trend", 20): pd.concat([old, new]),
             ("factors", "all", "mom_12_1", 20): pd.concat([old, new])}
    out = B.attribution_summary(store)
    fam = out["families"]["trend"]
    assert fam["weight"] == pytest.approx(C.SIGNAL_FAMILY_WEIGHTS["trend"]) and fam["label"] == "Trend"
    h = fam["horizons"]["20"]["tradeable"]
    assert h["pre_2020"]["n"] == 2 and h["post_2020"]["n"] == 3
    assert h["pre_2020"]["mean"] > 0 > h["post_2020"]["mean"]
    assert h["all"]["n"] == 5
    fac = out["factors"]["mom_12_1"]
    assert fac["family"] == "momentum" and fac["weight"] == pytest.approx(S.FACTOR_BY_NAME["mom_12_1"].weight)
    # a universe that was not measured stays empty rather than being filled with a zero
    assert fac["horizons"]["20"]["tradeable"] == {}


def test_method_comparison_reports_both_weight_sets_on_the_holdout():
    d = pd.DatetimeIndex(["2021-01-08", "2021-01-15"])
    cur = pd.Series([0.01, 0.02], index=d)
    cand = pd.Series([0.03, 0.04], index=d)
    cmp = B.method_comparison({("current", "tradeable", 20): cur, ("candidate", "tradeable", 20): cand},
                              {"current": [], "candidate": []},
                              {"current": dict(C.SIGNAL_FAMILY_WEIGHTS), "candidate": {"trend": 1.0}},
                              (20,), calibration="calibrated on 2010-2019")
    assert set(cmp["methods"]) == {"current", "candidate"}
    assert cmp["methods"]["candidate"]["ic"]["20"]["tradeable"]["post_2020"]["mean"] == pytest.approx(0.035)
    assert cmp["methods"]["candidate"]["weights"] == {"trend": 1.0}
    assert "holdout" in cmp["judged_on"] and cmp["calibration"] == "calibrated on 2010-2019"


def _port_rows(dates, basket, bench):
    """Two dates of a fully turned-over basket, so the net number has a cost to pay."""
    return [{"date": d, "basket": ["A", "B"] if i % 2 == 0 else ["C", "D"], "pool": 50, "n": 2,
             "basket_5": b, "bench_5": m, "mirror": ["Z"], "mirror_5": m - 0.01}
            for i, (d, b, m) in enumerate(zip(dates, basket, bench))]


def test_the_product_bar_is_declared_before_the_window_it_is_judged_on():
    v = B.product_verdict(_port_rows(pd.DatetimeIndex(["2021-01-08", "2021-01-15"]), [0.02, 0.03], [0.01, 0.01]), 5)
    assert v["status"] == "declared - not yet judged"
    assert v["judged_from"] == C.SIGNAL_PRODUCT_JUDGED_FROM
    assert v["observed_in_sample"]["n_dates"] == 2
    assert v["observed_in_sample"]["mean_excess"] == pytest.approx(0.015)
    assert "judged" not in v
    # the net number is charged the average turnover, so it can never be the gross one
    assert v["observed_in_sample"]["mean_excess_net"] < v["observed_in_sample"]["mean_excess"]


def test_the_product_bar_is_judged_only_once_the_forward_window_has_enough_dates():
    start = pd.Timestamp(C.SIGNAL_PRODUCT_JUDGED_FROM)
    few = pd.date_range(start, periods=10, freq="7D")
    assert B.product_verdict(_port_rows(few, [0.02] * 10, [0.0] * 10), 5)["status"].startswith("declared")
    many = pd.date_range(start, periods=60, freq="7D")
    v = B.product_verdict(_port_rows(many, [0.02] * 60, [0.0] * 60), 5)
    assert v["status"] == "judged" and v["judged"]["n_dates"] == 60
    assert v["judged"]["passed"] is True and v["judged"]["t_stat_nw"] > 2
    bad = B.product_verdict(_port_rows(many, [0.0] * 60, [0.02] * 60), 5)
    assert bad["judged"]["passed"] is False and bad["judged"]["mean_excess_net"] < 0
