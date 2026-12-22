# tests/test_tracker.py
"""The track record (docs/TRACKER.md): frozen picks, VNINDEX-session horizons, and the rules that keep it honest.

The arithmetic tests use synthetic series so every state is reachable in three bars; the two I/O tests at the end run
`calculate_tracker` against a temporary `DATA_DIR` to prove the journal is write-once and that a rebuild measures real
stored prices.
"""
import json

import numpy as np
import pandas as pd
import pytest

from backend import calculate_tracker as CT
from backend import config as C
from backend import tracker as T


def cal(n=40, start="2024-01-01"):
    return pd.bdate_range(start, periods=n)


def series(values, index=None, start="2024-01-01"):
    idx = cal(len(values), start) if index is None else index
    return pd.Series(np.asarray(values, dtype="float64"), index=idx)


def bench(n=40, level=1000.0, drift=0.0005):
    return series([level * (1 + drift) ** i for i in range(n)], start="2024-01-01")


def outcome(stock, bench_series, entry_pos=0, sessions=20, entry_close=None, **kw):
    dates = cal(len(bench_series))
    entry = dates[entry_pos]
    return T.horizon_outcome(dates, stock, bench_series, entry, entry_close, kw.pop("stored_entry", entry_close),
                            sessions, kw.pop("bench_entry", float(bench_series.iloc[entry_pos])), **kw)


# ---------------------------------------------------------------------------------------- horizons and states
def test_the_horizon_is_counted_in_benchmark_sessions_not_calendar_days():
    b = bench(40, level=1000.0, drift=0.0)
    stock = series([10 * 1.01 ** i for i in range(40)])
    out = outcome(stock, b, sessions=20, entry_close=10.0)
    assert out["state"] == "ok"
    assert out["exit_date"] == cal(40)[20].strftime("%Y-%m-%d")      # 20 sessions later, not 20 calendar days
    assert out["return"] == pytest.approx(1.01 ** 20 - 1, abs=1e-6)
    assert out["bench_return"] == pytest.approx(0.0, abs=1e-12)


def test_a_name_that_misses_sessions_still_has_the_same_window():
    dates = cal(40)
    stock = series([10 * 1.01 ** i for i in range(40)])
    stock = stock.drop(dates[5:8])                                  # three sessions without a bar
    out = outcome(stock, bench(40, drift=0.0), sessions=20, entry_close=10.0)
    assert out["state"] == "ok"
    assert out["exit_date"] == dates[20].strftime("%Y-%m-%d")
    assert out["return"] == pytest.approx(stock.loc[dates[20]] / 10.0 - 1, abs=1e-6)


def test_pending_while_the_window_has_not_filled():
    out = outcome(series([10.0] * 40), bench(40), sessions=60, entry_close=10.0)
    assert out["state"] == "pending"
    assert out["sessions_elapsed"] == 39
    assert out["return"] is None and out["excess"] is None


def test_no_bar_is_reported_with_the_last_print_not_dropped():
    dates = cal(40)
    stock = series([10 * 1.01 ** i for i in range(12)])             # stops printing after 12 sessions
    out = outcome(stock, bench(40), sessions=20, entry_close=10.0)
    assert out["state"] == "no_bar"
    assert out["reason"] == "no_bar_at_horizon"
    assert out["last_bar"] == dates[11].strftime("%Y-%m-%d")
    assert out["sessions_since_last_bar"] == 9
    assert out["return"] is None                                    # never a 0% return nobody could trade


def test_stale_when_the_close_has_not_moved_for_a_week():
    stock = series([10.0] * 26 + [10 * 1.01 ** i for i in range(14)])
    out = outcome(stock, bench(40, drift=0.0), sessions=20, entry_close=10.0)
    assert out["state"] == "stale"
    assert out["exit_close"] == 10.0
    assert out["return"] is None


def test_a_published_row_without_its_own_entry_bar_cannot_be_priced():
    dates = cal(40)
    stock = series([10.0 * 1.01 ** i for i in range(5)])            # no bar on the publication session
    pick = {"as_of": dates[5].strftime("%Y-%m-%d"), "entry_close": 10.0, "bench_close": 1000.0,
            "list": "opportunities", "symbol": "ABC", "signal": "bullish"}
    rec = T.pick_outcome(pick, stock, bench(40), cal=dates)
    assert rec["stored_entry_close"] is None and rec["basis_drift"] is None
    assert {h["state"] for h in rec["horizons"].values()} == {"no_bar"}
    assert {h["reason"] for h in rec["horizons"].values()} == {"no_entry_price"}


def test_excess_uses_the_frozen_benchmark_level_from_the_journal():
    b = bench(40, level=1200.0, drift=0.0)                          # the stored series starts at 1200
    stock = series([10 * 1.005 ** i for i in range(40)])
    out = outcome(stock, b, sessions=20, entry_close=10.0, bench_entry=1000.0)   # ... but the journal froze 1000
    assert out["bench_return"] == pytest.approx(1200.0 / 1000.0 - 1, abs=1e-9)
    assert out["excess"] == pytest.approx(out["return"] - out["bench_return"], abs=1e-12)


def test_costs_are_subtracted_from_the_return_and_never_moved_into_the_gross():
    stock = series([10 * 1.01 ** i for i in range(40)])
    out = outcome(stock, bench(40, drift=0.0), sessions=20, entry_close=10.0, cost_bps=40.0)
    assert out["return_net"] == pytest.approx(out["return"] - 0.004, abs=1e-9)
    assert out["excess_net"] == pytest.approx(out["excess"] - 0.004, abs=1e-9)


def test_max_adverse_is_the_worst_close_inside_the_window():
    values = [10.0] * 21
    values[10] = 8.0                                                # a -20% print inside the 20-session window
    values[20] = 11.0
    out = outcome(series(values), bench(40, drift=0.0), sessions=20, entry_close=10.0)
    assert out["max_adverse"] == pytest.approx(-0.2, abs=1e-9)


# ------------------------------------------------------------------------------------- frozen facts, no look-ahead
def test_basis_drift_is_flagged_and_the_return_stays_on_one_basis():
    """A 2:1 split rewrites the stored entry; the return must not mix the frozen and the rewritten price."""
    dates = cal(40)
    stored = series(np.asarray([10 * 1.01 ** i for i in range(40)]) / 2.0)
    pick = {"as_of": dates[0].strftime("%Y-%m-%d"), "entry_close": 10.0,   # published before the adjustment
            "bench_close": 1000.0, "list": "opportunities", "symbol": "ABC", "signal": "bullish"}
    rec = T.pick_outcome(pick, stored, bench(40, drift=1.0), cal=dates)
    assert rec["basis_drift"] is True
    assert rec["entry_close"] == 10.0 and rec["stored_entry_close"] == 5.0
    assert rec["horizons"]["1m"]["return"] == pytest.approx(1.01 ** 20 - 1, abs=1e-6)


def test_no_look_ahead_truncating_the_history_does_not_change_a_measured_outcome():
    dates = cal(60)
    stock = series([10 * 1.003 ** i for i in range(60)])
    b = bench(60, drift=0.0002)
    full = T.horizon_outcome(dates, stock, b, dates[0], 10.0, 10.0, 20, float(b.iloc[0]))
    cut = dates[:21]                                                # nothing after t+h is visible
    partial = T.horizon_outcome(cut, stock.loc[cut], b.loc[cut], dates[0], 10.0, 10.0, 20, float(b.iloc[0]))
    assert full == partial


def test_freeze_row_copies_instead_of_referencing_the_snapshot():
    row = {"symbol": "abb", "signal": "strong_bullish", "score": 79.77, "net_score": 75.28, "confidence": 94.0,
           "liq_tier": "L2", "median_value_vnd": 10003215067.0, "days_to_exit": 1.0, "adv20_vnd": 13583742976.0,
           "cost_bps": 48.6, "gate_reason": None, "class_before_gate": "strong_bullish", "close": 15.0,
           "warnings": [{"code": "VOL_SPIKE", "severity": "warning", "text": "x"}], "rank": 3}
    frozen = T.freeze_row(row)
    row["score"] = 0.0
    row["warnings"].append({"code": "DATA_GAP"})
    assert frozen["score"] == 79.77 and frozen["warnings"] == ["VOL_SPIKE"]
    assert frozen["symbol"] == "ABB" and frozen["median_value_vnd"] == 10003215067
    assert set(frozen) == set(T.PICK_FIELDS)


def test_freeze_row_turns_nan_into_null_never_into_a_number():
    frozen = T.freeze_row({"symbol": "ABC", "score": float("nan"), "close": float("inf"),
                           "median_value_vnd": None, "net_score": np.float64(62.5)})
    assert frozen["score"] is None and frozen["entry_close"] is None
    assert frozen["median_value_vnd"] is None and frozen["net_score"] == 62.5


def test_the_journal_keeps_the_published_rank_order_and_the_recorded_label():
    rows = [{"symbol": "B", "score": 70, "close": 1.0}, {"symbol": "A", "score": 80, "close": 2.0}]
    j = T.journal_payload("2026-12-18", {"opportunities": rows}, 1643.33, recorded="published")
    assert [r["symbol"] for r in j["lists"]["opportunities"]] == ["B", "A"]
    assert j["bench_close"] == 1643.33 and j["benchmark"] == C.BENCHMARK and j["recorded"] == "published"
    with pytest.raises(ValueError):
        T.journal_payload("2026-12-18", {}, 1.0, recorded="guessed")


# ------------------------------------------------------------------------------------------------- aggregation
def pick(day, ret=0.05, state="ok", recorded="published", signal="strong_bullish", tier="L2", lst="opportunities"):
    horizons = {name: {"state": state, "sessions": h, "return": ret if state == "ok" else None,
                       "return_net": ret if state == "ok" else None, "excess": ret if state == "ok" else None,
                       "max_adverse": -0.02 if state == "ok" else None} for name, h in C.TRACKER_HORIZONS.items()}
    return {"list": lst, "as_of": day, "symbol": f"S{day}", "signal": signal, "liq_tier": tier,
            "method_version": "1.2.0", "recorded": recorded, "entry_close": 10.0, "stored_entry_close": 10.0,
            "basis_drift": False, "horizons": horizons}


def test_a_cell_below_the_minimum_sample_prints_no_hit_rate():
    rows = T.group_rows([pick(f"2026-01-{i:02d}") for i in range(1, 6)])
    top = [r for r in rows if r["signal"] == "all" and r["liq_tier"] == "all" and r["horizon"] == "1w"][0]
    assert top["n"] == 5 and top["n_ok"] == 5
    assert top["sample"] == "insufficient"
    assert top["hit_rate"] is None and top["mean_excess"] is None and top["t_stat"] is None


def test_a_cell_at_the_minimum_sample_prints_it():
    rows = T.group_rows([pick(f"2026-01-{i:02d}") for i in range(1, 31)])
    top = [r for r in rows if r["signal"] == "all" and r["liq_tier"] == "all" and r["horizon"] == "1m"][0]
    assert top["sample"] == "ok" and top["n"] == 30 and top["hit_rate"] == 1.0
    assert top["mean_excess"] == pytest.approx(0.05, abs=1e-9)


def test_published_and_reconstructed_never_share_a_row():
    rows = T.group_rows([pick(f"2025-01-{i:02d}", recorded="reconstructed") for i in range(1, 41)] +
                        [pick(f"2026-01-{i:02d}", recorded="published") for i in range(1, 41)])
    tops = [r for r in rows if r["signal"] == "all" and r["liq_tier"] == "all" and r["horizon"] == "1w"]
    assert {r["recorded"] for r in tops} == {"published", "reconstructed"}
    assert {r["recorded"]: r["n"] for r in tops} == {"published": 40, "reconstructed": 40}


def test_every_pick_is_counted_exactly_once_in_each_group():
    picks = [pick(f"2026-01-{i:02d}", state="ok" if i % 3 else "pending") for i in range(1, 16)]
    picks.append(pick("2026-01-20", state="no_bar", tier="L4"))
    for row in T.group_rows(picks):
        assert row["n"] == row["n_ok"] + row["n_pending"] + row["n_no_bar"] + row["n_stale"] + row["n_no_calendar"]


def test_the_aggregate_has_a_total_row_per_list_and_keeps_the_method_version_as_a_column():
    rows = T.group_rows([pick("2026-01-01")])
    total = [r for r in rows if r["signal"] == "all" and r["liq_tier"] == "all"]
    assert {r["list"] for r in total} == {"opportunities"}
    assert all(r["method_version"] == "1.2.0" for r in rows)


def test_newsey_west_tstat_is_none_when_there_is_no_variance():
    assert T.newey_west_tstat([0.01] * 40, 5) is None
    assert T.newey_west_tstat([0.01, 0.02], 1) is None
    t = T.newey_west_tstat([0.01, 0.02, 0.03, 0.01, 0.02, 0.03] * 6, 4)
    assert t is not None and t > 0


def test_coverage_so_an_empty_column_is_never_mistaken_for_a_good_one():
    picks = [pick("2026-01-01"), pick("2026-01-02", state="pending")]
    cov = T.coverage(picks)["opportunities"]
    assert cov["sessions"] == 2 and cov["picks"] == 2
    assert cov["evaluated"]["1w"] == 1                      # only the measured pick counts as evaluated


# ----------------------------------------------------------------------------------------------- positions
def ep_pick(symbol, day, close=10.0, list_="opportunities", signal="bullish", score=70.0, **over):
    return {"list": list_, "as_of": day, "symbol": symbol, "signal": signal, "liq_tier": "L2", "score": score,
            "method_version": "1.2.0", "recorded": "published", "entry_date": day, "entry_close": close,
            "stored_entry_close": close, "basis_drift": False, "cost_bps": 40.0,
            "horizons": {h: {"state": "pending", "sessions": n, "excess": None} for h, n in C.TRACKER_HORIZONS.items()},
            **over}


CAL = pd.bdate_range("2026-12-01", periods=30)
D = [d.strftime("%Y-%m-%d") for d in CAL[:8]]
FLAT_BENCH = pd.Series([1000.0] * 30, index=CAL)


def book(**days):
    """book(d1=["ABC"], d2=["ABC"]) -> {day: [picks]} with the synthetic calendar dates in order."""
    out = {}
    for i, (key, symbols) in enumerate(sorted(days.items())):
        out[D[i]] = [ep_pick(s, D[i]) for s in symbols]
    return out


def test_a_repeat_pick_is_the_same_position_not_a_new_one():
    eps = T.episodes(book(d1=["ABC"], d2=["ABC"], d3=["ABC"]), CAL, FLAT_BENCH)
    assert len(eps) == 1
    e = eps[0]
    assert e["symbol"] == "ABC" and e["episode_number"] == 1
    assert e["entry_date"] == D[0] and e["sessions_listed"] == 3 and e["name_days"] == 3
    assert e["last_listed"] == D[2] and e["status"] == "open" and e["exit_date"] is None


def test_absence_closes_it_and_a_return_opens_a_numbered_episode():
    days = book(d1=["ABC"], d2=["ABC"], d3=[], d4=["ABC"])
    days[D[3]] = [ep_pick("ABC", D[3], close=11.0)]
    eps = T.episodes(days, CAL, FLAT_BENCH)
    assert [e["episode_number"] for e in eps] == [2, 1]          # newest first
    first, second = eps[1], eps[0]
    assert first["status"] == "closed" and first["exit_reason"] == "left_list"
    assert first["exit_date"] == D[1] and first["exit_close"] == 10.0
    assert second["entry_date"] == D[3] and second["entry_close"] == 11.0
    assert second["previous"]["id"] == first["id"] and second["re_pick_after"] == 2


def test_a_journal_day_that_does_not_exist_closes_nothing():
    # ABC on d1 and d4 with d2/d3 missing: no journal day saw it absent, so the position stays open.
    eps = T.episodes({D[0]: [ep_pick("ABC", D[0])], D[3]: [ep_pick("ABC", D[3])]}, CAL, FLAT_BENCH)
    assert len(eps) == 1 and eps[0]["sessions_listed"] == 2 and eps[0]["status"] == "open"
    # ... but a real next day without it does close it, at the last listed day's close.
    eps = T.episodes({D[0]: [ep_pick("ABC", D[0])], D[3]: []}, CAL, FLAT_BENCH)
    assert eps[0]["status"] == "closed" and eps[0]["exit_date"] == D[0]


def test_one_stock_on_two_lists_is_one_position():
    day = [ep_pick("ABC", D[0], list_="opportunities"), ep_pick("ABC", D[0], list_="strong", signal="strong_bullish")]
    eps = T.episodes({D[0]: day}, CAL, FLAT_BENCH)
    assert len(eps) == 1
    assert eps[0]["name_days"] == 2 and eps[0]["sessions_listed"] == 1
    assert eps[0]["lists"] == ["opportunities", "strong"] and eps[0]["entry_list"] == "opportunities"
    assert eps[0]["entry_signal"] == "bullish", "the headline list supplies the entry facts"


def test_the_exit_uses_frozen_closes_and_the_index_level():
    days = {D[0]: [ep_pick("ABC", D[0], close=10.0)], D[1]: [ep_pick("ABC", D[1], close=9.0)], D[2]: []}
    e = T.episodes(days, CAL, FLAT_BENCH)[0]
    assert e["status"] == "closed" and e["exit_close"] == 9.0 and e["sessions_held"] == 1
    assert e["exit_return"] == pytest.approx(-0.1, abs=1e-9)
    assert e["exit_excess"] == pytest.approx(-0.1, abs=1e-9)     # flat benchmark, so excess = return


def test_closed_positions_are_reported_not_removed():
    days = book(d1=["ABC", "XYZ"], d2=["ABC"])
    payload = T.episodes_payload(T.episodes(days, CAL, FLAT_BENCH), as_of=D[1])
    assert payload["counts"] == {"episodes": 2, "open": 1, "closed": 1, "re_picks": 0,
                                 "name_days": 3, "listed_sessions": 3}
    assert {e["symbol"] for e in payload["episodes"]} == {"ABC", "XYZ"}, "a dropped name keeps its row"
    assert payload["as_of"] == D[1] and payload["benchmark"] == C.BENCHMARK


def test_episode_horizons_start_at_the_first_pick():
    first = ep_pick("ABC", D[0])
    first["horizons"] = {h: {"state": "ok", "sessions": n, "excess": 0.01} for h, n in C.TRACKER_HORIZONS.items()}
    later = ep_pick("ABC", D[2])
    eps = T.episodes({D[0]: [first], D[1]: [ep_pick("ABC", D[1])], D[2]: [later]}, CAL, FLAT_BENCH)
    assert eps[0]["horizons"] == first["horizons"], "the 5/20/60/250 clocks start when the stock first appeared"


# --------------------------------------------------------------------------------------------------------- I/O
def write_prices(root, kind, symbol, close: pd.Series):
    d = root / "prices" / kind / symbol
    d.mkdir(parents=True, exist_ok=True)
    years = {}
    for ts, v in close.items():
        years.setdefault(ts.year, []).append((ts, float(v)))
    for year, rows in years.items():
        j = {"d": [t.strftime("%Y-%m-%d") for t, _ in rows],
             "o": [v for _, v in rows], "h": [v for _, v in rows], "l": [v for _, v in rows],
             "c": [v for _, v in rows], "v": [1_000_000.0] * len(rows)}
        (d / f"{year}.json").write_text(json.dumps(j), encoding="utf-8")


def write_signals(root, as_of, rows, opportunities):
    sdir = root / "signals"
    sdir.mkdir(parents=True, exist_ok=True)
    (sdir / "snapshot.json").write_text(json.dumps({
        "as_of": as_of, "method_version": "1.2.0", "rows": rows}), encoding="utf-8")
    (sdir / "summary.json").write_text(json.dumps({
        "as_of": as_of, "method_version": "1.2.0", "opportunities": opportunities, "risks": []}),
        encoding="utf-8")


def test_the_journal_is_written_once_and_never_rewritten(data_dir):
    as_of = "2026-12-18"
    write_prices(data_dir, "indexes", C.BENCHMARK, series([1000.0] * 40, start="2026-11-01"))
    write_signals(data_dir, as_of, [{"symbol": "ABB", "signal": "strong_bullish", "score": 79.77,
                                     "cost_bps": 48.6, "liq_tier": "L2", "close": 15.0}],
                  [{"symbol": "ABB", "signal": "strong_bullish", "score": 79.77, "liq_tier": "L2", "close": 15.0}])

    payload = CT.build_journal(as_of)
    assert CT.save_journal(as_of, payload) == "created"
    first = CT.journal_path(as_of).read_text(encoding="utf-8")
    assert payload["lists"]["strong"][0]["cost_bps"] == 48.6          # snapshot fact kept
    assert payload["lists"]["opportunities"][0]["entry_close"] == 15.0
    assert CT.save_journal(as_of, payload) == "unchanged"

    write_signals(data_dir, as_of, [{"symbol": "ABB", "signal": "bullish", "score": 61.0, "close": 16.0}],
                  [{"symbol": "ABB", "signal": "bullish", "score": 61.0, "close": 16.0}])
    assert CT.save_journal(as_of, CT.build_journal(as_of)).startswith("exists")
    assert CT.journal_path(as_of).read_text(encoding="utf-8") == first


def test_rebuild_measures_frozen_picks_against_stored_prices(data_dir):
    dates = cal(40)
    as_of = dates[0].strftime("%Y-%m-%d")
    b = bench(40, level=1000.0, drift=0.0)
    write_prices(data_dir, "indexes", C.BENCHMARK, b)
    write_prices(data_dir, "stocks", "ABB", series([10 * 1.01 ** i for i in range(40)]))
    write_signals(data_dir, as_of, [{"symbol": "ABB", "signal": "strong_bullish", "score": 79.77,
                                     "cost_bps": 0.0, "liq_tier": "L2", "close": 10.0}],
                  [{"symbol": "ABB", "signal": "strong_bullish", "score": 79.77, "liq_tier": "L2", "close": 10.0}])
    CT.save_journal(as_of, CT.build_journal(as_of))

    payload = CT.rebuild()
    assert payload["as_of"] == as_of
    assert payload["coverage"]["opportunities"]["picks"] == 1
    assert payload["coverage"]["strong"]["picks"] == 1
    assert payload["days"] == [as_of]      # the site card needs the journal dates to fetch picks/<day>.json
    picks = json.loads(CT.picks_path(as_of).read_text(encoding="utf-8"))["picks"]
    opp = [p for p in picks if p["list"] == "opportunities"][0]
    assert opp["horizons"]["1w"]["state"] == "ok"
    assert opp["horizons"]["1w"]["return"] == pytest.approx(1.01 ** 5 - 1, abs=1e-6)
    assert opp["horizons"]["1w"]["excess"] == pytest.approx(1.01 ** 5 - 1, abs=1e-6)
    assert opp["horizons"]["1y"]["state"] == "pending"
    saved = json.loads((CT.tracker_dir() / "outcomes.json").read_text(encoding="utf-8"))
    total = [r for r in saved["groups"] if r["signal"] == "all" and r["liq_tier"] == "all" and r["horizon"] == "1w"]
    assert {r["list"] for r in total} == {"opportunities", "strong"}
    assert all(r["sample"] == "insufficient" for r in total)          # 2 picks can never print a hit rate
