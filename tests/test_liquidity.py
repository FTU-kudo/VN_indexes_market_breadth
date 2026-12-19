# tests/test_liquidity.py
"""Method 1.2.0: the liquidity tiers, the hard gate and the metrics behind them.

The unit tests pin the arithmetic and the rules; `test_the_live_snapshot_never_shows_a_thin_name_as_an_opportunity`
is the section 11.3 regression and runs against whatever is in `data/signals/` right now.
"""
import json
import math

import numpy as np
import pandas as pd
import pytest

from backend import config as C
from backend import liquidity as L

ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent
DATES = pd.bdate_range("2021-01-04", periods=260)


def panel(values, name="A"):
    return pd.DataFrame({name: values}, index=DATES[: len(values)], dtype="float64")


def flat(price=10.0, n=60, volume=1_000_000.0):
    return (panel([price] * n), panel([price * 1.01] * n), panel([price * 0.99] * n), panel([volume] * n))


# ------------------------------------------------------------------------------------------------ tiers
def test_tier_boundaries_follow_the_owner_decision():
    values = {"L1": 50e9, "L1b": 1e12, "L2": 10e9, "L3": 3e9, "L4": 0.5e9, "L5": 0.4999e9, "ZERO": 0.0}
    tiers = L.tier(pd.Series(values))
    assert tiers["L1"] == "L1" and tiers["L1b"] == "L1"
    assert tiers["L2"] == "L2"
    assert tiers["L3"] == "L3"          # 3.0 bn is the L3 floor, the same line as LIQ_TRADE_ADV_VND
    assert tiers["L4"] == "L4"
    assert tiers["L5"] == "L5" and tiers["ZERO"] == "L5"
    assert L.tier(np.nan) == "NA" and L.tier(None) == "NA"


def test_tier_keeps_the_frame_axes_it_was_given():
    frame = pd.DataFrame({"z": [5e9], "a": [1e11]}, index=[DATES[0]])
    out = L.tier(frame)
    assert list(out.columns) == ["z", "a"] and list(out.index) == [DATES[0]]
    assert out.at[DATES[0], "z"] == "L3" and out.at[DATES[0], "a"] == "L1"
    assert L.tier_rank("L1") == 6 and L.tier_rank("L5") == 2 and L.tier_rank(None) == 0


def test_the_median_and_not_the_mean_decides_the_tier():
    # 19 sessions at 1 bn VND and one 100x block print: the mean clears 5 bn, the median stays at 1 bn.
    volume = [100_000.0] * 19 + [10_000_000.0]
    c = panel([10.0] * 20)
    v = panel(volume)
    mean_v = float(L.mean_value(c, v).iloc[-1, 0])
    med_v = float(L.median_value(c, v).iloc[-1, 0])
    assert mean_v > 5 * med_v
    assert L.tier(mean_v) == "L3" and L.tier(med_v) == "L4"


# ------------------------------------------------------------------------------------------------ gate
def test_gate_caps_and_never_lifts():
    bullish, strong, bearish = 3, 4, 1
    assert L.gate(strong, "L5") == (2, "illiquid_tier")
    assert L.gate(strong, "L3", band="illiquid") == (2, "illiquid_band")
    assert L.gate(strong, "L4") == (3, "low_liquidity_tier")
    assert L.gate(strong, "L3", band="tradeable") == (strong, None)
    assert L.gate(bullish, "L4") == (bullish, None)          # already at the cap: nothing recorded
    assert L.gate(bearish, "L5") == (bearish, None)           # a bearish name is never lifted or hidden
    assert L.gate(-1, "L5") == (-1, None)                     # an excluded name stays excluded
    # halt and a floor lock outrank the tier, because they block the exit today
    assert L.gate(strong, "L1", halted=True) == (2, "halted")
    assert L.gate(strong, "L1", limit_locked=True) == (2, "limit_locked_floor")


def test_gate_panel_records_the_reason_and_the_class_before_the_gate():
    from backend import signals as S
    classes = pd.DataFrame([[4, 4, 1, 4]], index=[DATES[0]], columns=["A", "B", "C", "D"])
    tier = pd.Series({"A": "L5", "B": "L2", "C": "L5", "D": "L4"})
    band = pd.Series({"A": "illiquid", "B": "tradeable", "C": "illiquid", "D": "low"})
    halted = pd.Series(False, index=list("ABCD"))
    gated, cap, reason = S.liquidity_gate_panel(classes, tier, band, halted, pd.Series(False, index=list("ABCD")))
    assert gated.iloc[0].tolist() == [2, 4, 1, 3]
    assert reason["A"] == "illiquid_tier" and reason["B"] is None
    assert reason["D"] == "low_liquidity_tier"
    assert cap.iloc[0]["A"] == 2 and cap.iloc[0]["B"] == -1
    # merging with the existing critical/untradeable caps keeps the tightest one
    other = pd.DataFrame([[2, 2, -1, -1]], index=[DATES[0]], columns=list("ABCD"))
    merged = S.merge_caps(cap, other)
    assert merged.iloc[0]["B"] == 2 and merged.iloc[0]["D"] == 3


# ------------------------------------------------------------------------------------------------ metrics
def test_days_to_exit_and_capacity_use_the_participation_cap():
    one_bn = 1_000_000_000
    assert L.days_to_exit(10 * one_bn) == pytest.approx(1.0)     # 1 bn at 10% of 10 bn = one session
    assert L.days_to_exit(2 * one_bn) == pytest.approx(5.0)
    assert math.isinf(L.days_to_exit(0.0)) and math.isinf(L.days_to_exit(None))
    assert L.capacity_vnd(10 * one_bn) == pytest.approx(one_bn)
    assert L.capacity_vnd(None) == 0.0


def test_cost_and_net_score_are_monotone_and_capped():
    cheap = L.roundtrip_cost_bps(0.01)
    dear = L.roundtrip_cost_bps(0.08)
    assert cheap < dear
    assert cheap >= 2 * C.SIGNAL_COST_BROKERAGE_BPS + C.SIGNAL_COST_SELL_TAX_BPS
    assert L.net_score(80.0, 0.0) == 80.0
    assert L.net_score(80.0, 50.0) == pytest.approx(80.0 - 5.0)                 # 10 bps per point
    assert L.net_score(80.0, 10_000.0) == pytest.approx(80.0 - C.LIQ_SCORE_MAX_PENALTY)
    assert L.net_score(None, 50.0) is None


def test_corwin_schultz_is_zero_without_a_range_and_positive_with_one():
    price = panel([50.0] * 40)
    dead = price.copy()
    assert float(L.corwin_schultz_spread(dead, dead).iloc[-1, 0]) == pytest.approx(0.0)
    rng = np.random.default_rng(7)
    close = 50 * np.exp(np.cumsum(rng.normal(0, 0.01, 40)))
    high = panel(close * 1.01)
    low = panel(close * 0.99)
    spread = float(L.corwin_schultz_spread(high, low).iloc[-1, 0])
    assert spread > 0 and math.isfinite(spread)
    # a wider high-low range can only raise the estimate
    wider = float(L.corwin_schultz_spread(panel(close * 1.05), panel(close * 0.95)).iloc[-1, 0])
    assert wider > spread


def test_stale_days_counts_unchanged_closes_only():
    close = panel([10.0] * 25)
    close.iloc[-3, 0] = 10.5
    # the change at -3 and the change back at -2 both count as moves: 18 of the last 20 closes are flat
    assert float(L.stale_days(close).iloc[-1, 0]) == 18


def test_limit_lock_needs_a_floor_close_a_flat_range_and_a_trade():
    idx = DATES[:4]
    close = pd.DataFrame({"A": [10.0, 9.3, 8.65, 8.65]}, index=idx)
    high, low = close.copy(), close.copy()
    limits = L.limit_frame(["A"], {"A": "HOSE"})
    traded = pd.DataFrame({"A": [10_000.0, 50_000.0, 50_000.0, 50_000.0]}, index=idx)
    dead = pd.DataFrame({"A": [10_000.0, 0.0, 50_000.0, 0.0]}, index=idx)
    assert L.lock_count(high, low, close, close.shift(1), limits, volume=traded)["A"].iloc[-1] == 2
    assert L.lock_count(high, low, close, close.shift(1), limits, volume=dead)["A"].iloc[-1] == 1
    # an identical fall with a real range is a limit-down close, not a lock
    ranged = high.copy()
    ranged.iloc[2, 0] = 9.0
    assert L.lock_count(ranged, low, close, close.shift(1), limits, volume=traded)["A"].iloc[-1] == 1


def test_liq_score_rewards_depth_and_penalises_a_lumpy_tape():
    deep = L.liq_score(200e9, 0.05, 0, 0, 0.1)
    mid = L.liq_score(2e9, 5.0, 2, 4, 0.4)
    dead = L.liq_score(0.0, math.inf, 18, 18, 1.0)
    assert deep > mid > dead
    assert 0.0 <= dead <= 100.0 and 0.0 <= deep <= 100.0


def test_metrics_do_not_look_ahead():
    rng = np.random.default_rng(3)
    close = 30 * np.exp(np.cumsum(rng.normal(0, 0.02, 120)))
    high = close * 1.02
    low = close * 0.98
    volume = rng.integers(10_000, 900_000, 120).astype(float)
    cut = 80
    full = [L.median_value(panel(close), panel(volume)),
            L.corwin_schultz_spread(panel(high), panel(low)),
            L.volume_concentration(panel(volume))]
    trunc = [L.median_value(panel(close[:cut]), panel(volume[:cut])),
             L.corwin_schultz_spread(panel(high[:cut]), panel(low[:cut])),
             L.volume_concentration(panel(volume[:cut]))]
    for a, b in zip(full, trunc):
        assert float(a.iloc[cut - 1, 0]) == pytest.approx(float(b.iloc[-1, 0]), nan_ok=True)


# ------------------------------------------------------------------------------------------------ warnings
def metrics(**over):
    base = {"tier": "L1", "median_value_vnd": 80e9, "days_to_exit": 0.1, "volume_concentration": 0.1,
            "stale_days": 0, "spread_bps": 20.0, "limit_locked": False, "lock_days": 0, "trend": 1.2}
    base.update(over)
    return base


def codes(ms, **kw):
    return {w["code"] for w in L.liquidity_warnings(ms, **kw)}


def test_a_clean_liquid_name_raises_nothing():
    assert codes(metrics()) == set()


def test_each_new_code_fires_on_its_own_measurement():
    assert "ILLIQUID" in codes(metrics(tier="L5", median_value_vnd=0.2e9))
    assert "LOW_LIQUIDITY" in codes(metrics(tier="L4", median_value_vnd=1.5e9))
    assert "VOLUME_CONCENTRATION" in codes(metrics(volume_concentration=0.7))
    assert "STALE_PRICE" in codes(metrics(stale_days=C.LIQ_STALE_DAYS_WARN))
    assert "WIDE_SPREAD" in codes(metrics(spread_bps=C.LIQ_WIDE_SPREAD_BPS + 1))
    assert "LIQUIDITY_DRYING_UP" in codes(metrics(trend=0.3))
    assert "LIMIT_LOCKED_FLOOR" in codes(metrics(limit_locked=True, lock_days=1))
    assert "EXIT_DIFFICULT" in codes(metrics(tier="L4", median_value_vnd=1.5e9, days_to_exit=9.0))


def test_exit_difficult_is_reserved_for_the_tiers_that_look_tradeable():
    # An L5 name is already ILLIQUID and blocked; repeating the exit warning there is noise on 1,229 rows.
    assert "EXIT_DIFFICULT" not in codes(metrics(tier="L5", median_value_vnd=0.1e9, days_to_exit=math.inf))
    assert "EXIT_DIFFICULT" in codes(metrics(tier="L3", median_value_vnd=5e9, days_to_exit=math.inf))


def test_every_warning_text_is_present_and_no_vendor_is_named():
    ms = metrics(tier="L5", median_value_vnd=0.2e9, volume_concentration=0.8, stale_days=12,
                 spread_bps=300.0, limit_locked=True, trend=0.2, days_to_exit=math.inf)
    ws = L.liquidity_warnings(ms)
    assert len(ws) >= 6
    for w in ws:
        assert w["text"] and w["severity"] in ("critical", "warning", "info")
        assert "yuanta" not in w["text"].lower()


# ------------------------------------------------------------------------------------------------ market
def test_market_state_reads_the_trailing_percentile_only():
    low_then_high = pd.Series(np.linspace(1e9, 50e9, 300))
    assert L.market_state(low_then_high)["state"] == "ample"
    high_then_low = pd.Series(np.linspace(50e9, 1e9, 300))
    out = L.market_state(high_then_low)
    assert out["state"] == "thin" and out["percentile"] < C.LIQ_MARKET_THIN_PCT
    flat_series = pd.Series(np.r_[np.full(299, 10e9), 10e9])
    assert L.market_state(flat_series)["state"] in ("ample", "normal", "thin")
    assert L.market_state(pd.Series([], dtype="float64"))["state"] == "unknown"


# ------------------------------------------------------------------------------------------------ live regression
@pytest.mark.skipif(not (ROOT / "data" / "signals" / "snapshot.json").exists(),
                    reason="no generated signals in this checkout")
def test_the_live_snapshot_never_shows_a_thin_name_as_an_opportunity():
    """Section 11.3: no illiquid / L5 / halted name may be bullish, and none may enter the top list."""
    snap = json.loads((ROOT / "data" / "signals" / "snapshot.json").read_text(encoding="utf-8"))
    summary = json.loads((ROOT / "data" / "signals" / "summary.json").read_text(encoding="utf-8"))
    rows = {r["symbol"]: r for r in snap["rows"]}
    for sym, r in rows.items():
        if r["signal"] not in ("bullish", "strong_bullish"):
            continue
        assert r["liq_tier"] != "L5", f"{sym} is {r['signal']} in tier L5"
        assert r["liquidity_band"] != "illiquid", f"{sym} is {r['signal']} on an illiquid band"
        assert not r.get("limit_locked"), f"{sym} is {r['signal']} while locked at the floor"
        # L4 is allowed to stay at Bullish but can never be Strong bullish
        if r["signal"] == "strong_bullish":
            assert r["liq_tier"] in C.LIQ_TIER_TOP, f"{sym} is strong bullish in tier {r['liq_tier']}"
    for item in summary["opportunities"]:
        assert item["liq_tier"] in C.LIQ_TIER_TOP, item["symbol"]
        assert item["signal"] in ("bullish", "strong_bullish")
    # the gate must be recorded, not silent
    assert "gate" in summary["liquidity"] and summary["liquidity"]["tiers"]["L5"] > 0
    assert snap["method_version"] == C.SIGNAL_METHOD_VERSION


@pytest.mark.skipif(not (ROOT / "data" / "liquidity" / "daily").exists(),
                    reason="no liquidity snapshot in this checkout")
def test_the_daily_liquidity_snapshot_is_columnar_and_dated():
    latest = sorted((ROOT / "data" / "liquidity" / "daily").glob("*.json"))[-1]
    payload = json.loads(latest.read_text(encoding="utf-8"))
    assert payload["as_of"] == latest.stem
    assert payload["window_sessions"] == C.LIQ_WINDOW
    assert len(payload["rows"]) == len(payload["symbols"])
    assert all(len(row) == len(payload["fields"]) for row in payload["rows"])
    assert set(payload["tier_edges_vnd"]) == {"L1", "L2", "L3", "L4"}
