# backend/tracker.py
"""Pure core of the track record (docs/TRACKER.md): freeze what was published, then measure what happened.

Two jobs, neither of them touching the disk:

  freeze / journal_payload   copy the facts a reader could see on one session out of the snapshot, before the next
                             run overwrites `data/signals/snapshot.json`
  pick_outcome / outcomes    measure one frozen pick at 5 / 20 / 60 / 250 **benchmark sessions** and aggregate

Rules that are enforced here rather than footnoted (docs/TRACKER.md sections 4 and 6):

* The horizon runs on the VNINDEX calendar, not on the stock's own bars: a name that misses three sessions still
  has the same five-session window as everything else.
* An outcome at t+h reads bars up to t+h only (`_bar_at_or_before`), so truncating the history cannot change a
  measured outcome - the no-look-ahead test in tests/test_tracker.py proves it.
* Nothing is dropped silently: `pending`, `no_bar`, `stale` and `ok` all count in `n`, and only `ok` enters the
  metrics. A cell with fewer than `TRACKER_MIN_SAMPLE` evaluated picks reports `insufficient` and no hit rate.
* `published` and `reconstructed` rows are aggregated apart, never pooled.
* The frozen `entry_close` is kept forever; when a later corporate-action adjustment rewrites the series the pick is
  flagged `basis_drift` and the return is reported on the *current* series (self-consistent), not on a mix of bases.
"""
from __future__ import annotations

import math
from typing import Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

from . import config as C

STATES = ("ok", "pending", "no_bar", "stale", "no_calendar")
RETURN_DIGITS = 5
# Frozen per pick. These are exactly the fields `data/signals/snapshot.json` stops carrying tomorrow.
PICK_FIELDS = ("symbol", "signal", "score", "net_score", "confidence", "rank", "liq_tier", "median_value_vnd",
               "days_to_exit", "adv20_vnd", "cost_bps", "gate_reason", "class_before_gate", "warnings", "entry_close")


# ---------------------------------------------------------------------------------------------- small numeric helpers
def num(x, nd: int = 4):
    """Finite float rounded to `nd`, else None. NaN/inf must never reach the JSON (same rule as every other file)."""
    if x is None or isinstance(x, (str, bool)):
        return x
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    return round(v, nd)


def money(x):
    """VND amount as an int (JSON stays small and readable), else None."""
    v = num(x, 0)
    return None if v is None else int(v)


def _bar_at_or_before(close: pd.Series | None, d) -> tuple[pd.Timestamp | None, float | None]:
    """The last bar at or before `d`, never a later one: this is the no-look-ahead boundary."""
    if close is None or len(close) == 0:
        return None, None
    s = close.dropna()
    if len(s) == 0:
        return None, None
    i = int(s.index.searchsorted(pd.Timestamp(d), side="right"))
    if i == 0:
        return None, None
    return pd.Timestamp(s.index[i - 1]), float(s.iloc[i - 1])


def session_pos(cal: Sequence, d) -> int:
    """Position of an exact session on the benchmark calendar, -1 when the date is not a session."""
    if cal is None or len(cal) == 0:
        return -1
    i = int(pd.DatetimeIndex(cal).searchsorted(pd.Timestamp(d), side="left"))
    return i if i < len(cal) and pd.Timestamp(cal[i]) == pd.Timestamp(d) else -1


# ------------------------------------------------------------------------------------------------- freezing a session
def freeze_row(row: Mapping) -> dict:
    """One published row -> the frozen pick. Copy, never a reference: the snapshot dict is thrown away afterwards."""
    warnings = row.get("warnings") or []
    out = {
        "symbol": str(row.get("symbol") or "").upper(),
        "signal": row.get("signal"),
        "score": num(row.get("score"), 2),
        "net_score": num(row.get("net_score"), 2),
        "confidence": num(row.get("confidence"), 2),
        "rank": num(row.get("rank"), 0),
        "liq_tier": row.get("liq_tier"),
        "median_value_vnd": money(row.get("median_value_vnd")),
        "days_to_exit": num(row.get("days_to_exit"), 2),
        "adv20_vnd": money(row.get("adv20_vnd")),
        "cost_bps": num(row.get("cost_bps"), 1),
        "gate_reason": row.get("gate_reason"),
        "class_before_gate": row.get("class_before_gate"),
        "warnings": [w.get("code") if isinstance(w, Mapping) else str(w) for w in warnings],
        "entry_close": num(row.get("close"), 4),
    }
    assert set(out) == set(PICK_FIELDS), "frozen pick fields drifted from PICK_FIELDS"
    return out


def journal_payload(as_of, lists: Mapping[str, Iterable[Mapping]], bench_close, method_version: str | None = None,
                    recorded: str = "published", horizons: Mapping[str, int] | None = None) -> dict:
    """The journal file for one session: the lists as published, the benchmark level, and nothing that can change.

    `lists` is keyed by list name (`opportunities`, `strong`, ...) and keeps the caller's order - the published rank
    order is part of what was shown, so it is not re-sorted here.
    """
    if recorded not in ("published", "reconstructed"):
        raise ValueError(f"recorded must be 'published' or 'reconstructed', not {recorded!r}")
    stamp = pd.Timestamp(as_of).strftime("%Y-%m-%d")
    body = {name: [freeze_row(r) for r in rows] for name, rows in lists.items()}
    return {
        "as_of": stamp,
        "method_version": method_version or C.SIGNAL_METHOD_VERSION,
        "benchmark": C.BENCHMARK,
        "bench_close": num(bench_close, 4),
        "recorded": recorded,
        "horizons": {k: int(v) for k, v in (horizons or C.TRACKER_HORIZONS).items()},
        "lists": body,
    }


# -------------------------------------------------------------------------------------------------- one horizon
def horizon_outcome(cal, close: pd.Series | None, bench: pd.Series | None, entry_date, entry_close,
                    stored_entry, sessions: int, bench_entry, stale_sessions: int | None = None,
                    cost_bps: float | None = None) -> dict:
    """What one pick did over the next `sessions` benchmark sessions (docs/TRACKER.md section 4).

    States: `pending` (the window has not filled yet), `ok`, `no_bar` (the symbol did not print on the horizon
    session, or had no entry bar), `stale` (the close did not move over a week: a non-trade, not a 0% return) and
    `no_calendar` (the entry date is not a benchmark session - a data error, reported as such).
    """
    stale_sessions = C.TRACKER_STALE_SESSIONS if stale_sessions is None else int(stale_sessions)
    out = {"sessions": int(sessions), "state": None, "exit_date": None, "exit_close": None,
           "sessions_elapsed": None, "return": None, "return_net": None, "bench_return": None,
           "excess": None, "excess_net": None, "max_adverse": None, "reason": None,
           "last_bar": None, "sessions_since_last_bar": None}

    entry_date = pd.Timestamp(entry_date)
    pos = session_pos(cal, entry_date)
    if pos < 0:
        out["state"] = "no_calendar"
        return out
    last = len(cal) - 1
    out["sessions_elapsed"] = last - pos

    if stored_entry is None or entry_close is None:
        out["state"] = "no_bar"
        out["reason"] = "no_entry_price"
        return out
    if pos + sessions > last:
        out["state"] = "pending"
        return out

    target = pd.Timestamp(cal[pos + sessions])
    out["sessions_elapsed"] = int(sessions)
    exit_date, exit_close = _bar_at_or_before(close, target)
    if exit_date is None or exit_date != target:
        out["state"] = "no_bar"
        out["reason"] = "no_bar_at_horizon"
        if exit_date is not None:
            out["last_bar"] = exit_date.strftime("%Y-%m-%d")
            p = session_pos(cal, exit_date)
            out["sessions_since_last_bar"] = (pos + sessions) - p if p >= 0 else None
        return out
    out["exit_date"] = target.strftime("%Y-%m-%d")
    out["exit_close"] = num(exit_close, 4)

    ref = pos + sessions - stale_sessions
    if ref > pos:
        ref_date, ref_close = _bar_at_or_before(close, cal[ref])
        if ref_close is not None and abs(exit_close - ref_close) <= 1e-12 * max(1.0, abs(exit_close)):
            out["state"] = "stale"
            return out

    gross = exit_close / float(stored_entry) - 1.0
    cost = 0.0 if cost_bps is None else float(cost_bps) / 10_000.0
    out["state"] = "ok"
    out["return"] = num(gross, RETURN_DIGITS)
    out["return_net"] = num(gross - cost, RETURN_DIGITS)

    _, bench_exit = _bar_at_or_before(bench, target)
    if bench_exit is not None and bench_entry not in (None, 0):
        bench_ret = bench_exit / float(bench_entry) - 1.0
        out["bench_return"] = num(bench_ret, RETURN_DIGITS)
        out["excess"] = num(gross - bench_ret, RETURN_DIGITS)
        out["excess_net"] = num(gross - cost - bench_ret, RETURN_DIGITS)

    window = close.loc[(close.index > entry_date) & (close.index <= target)].dropna() if close is not None else None
    if window is not None and len(window):
        out["max_adverse"] = num(float(window.min()) / float(stored_entry) - 1.0, RETURN_DIGITS)
    return out


def pick_outcome(pick: Mapping, close: pd.Series | None, bench: pd.Series | None, cal=None,
                 horizons: Mapping[str, int] | None = None, stale_sessions: int | None = None) -> dict:
    """A frozen pick (plus `as_of`, `list`, `recorded`, `method_version`, `bench_close`) and its four horizons."""
    horizons = dict(C.TRACKER_HORIZONS if horizons is None else horizons)
    bench = bench.dropna() if bench is not None else None
    cal = pd.DatetimeIndex(bench.index) if (cal is None and bench is not None) else cal
    entry_date = pd.Timestamp(pick["as_of"])
    entry_close = num(pick.get("entry_close"), 4)
    bar_date, stored_entry = _bar_at_or_before(close, entry_date)
    if bar_date is not None and bar_date != entry_date:
        # The name did not print on the session it was published on: the snapshot close came from an older bar, so
        # there is no tradable entry price. Reported as no_bar, never measured against a price nobody could pay.
        stored_entry = None
    drift = None
    if stored_entry is not None and entry_close not in (None, 0):
        drift = bool(abs(stored_entry / float(entry_close) - 1.0) > C.TRACKER_BASIS_DRIFT_TOL)

    rec = {
        "list": pick.get("list"),
        "as_of": entry_date.strftime("%Y-%m-%d"),
        "symbol": pick.get("symbol"),
        "signal": pick.get("signal"),
        "liq_tier": pick.get("liq_tier"),
        "score": num(pick.get("score"), 2),
        "net_score": num(pick.get("net_score"), 2),
        "method_version": pick.get("method_version") or C.SIGNAL_METHOD_VERSION,
        "recorded": pick.get("recorded") or "published",
        "entry_date": entry_date.strftime("%Y-%m-%d"),
        "entry_close": entry_close,
        "stored_entry_close": num(stored_entry, 4),
        "basis_drift": drift,
        "cost_bps": num(pick.get("cost_bps"), 1),
        "bench_entry": num(pick.get("bench_close"), 4),
        "horizons": {name: horizon_outcome(cal, close, bench, entry_date, entry_close, stored_entry, int(h),
                                           pick.get("bench_close"), stale_sessions=stale_sessions,
                                           cost_bps=pick.get("cost_bps"))
                     for name, h in horizons.items()},
    }
    return rec


# -------------------------------------------------------------------------------------------------- episodes
def episodes(picks_by_day: Mapping[str, Sequence[Mapping]], cal, bench: pd.Series | None = None) -> list[dict]:
    """Collapse name-days into holding episodes: one entry per continuous spell on the published lists.

    A stock stays on the list for days or weeks: the three sessions 2026-12-18..22 published 75 name-days for **31
    distinct stocks**. Name-days are the right sample for "does the published list work" (each one is what the tab
    showed that day, and the aggregates keep using them), but they are the wrong unit for "what would I be holding":
    you buy once, not once a day.

    Rules (docs/TRACKER.md section 14) - the picks are never edited, episodes are derived from them:

    * an episode opens on the first journal day the symbol appears on any tracked list, at that day's frozen close;
    * a repeat while it is still listed is the same position: `name_days` counts the rows, `sessions_listed` the days;
    * it closes on the first journal day the symbol is **absent**, at the frozen close of the last day it was listed.
      A later appearance is a new episode (`episode_number`, `previous`), with its own entry price and cost;
    * a journal day that does not exist (a run that did not happen) closes nothing - absence only counts on a real day.

    `left_list` means exactly that: the tab stopped listing the name, whether because the class fell, the liquidity gate
    bit or it was pushed out by the 25-name cap. The journal does not keep the reason, so none is guessed.
    """
    cal = None if cal is None else pd.DatetimeIndex(cal)

    def gap(start, end) -> int | None:
        if cal is None:
            return None
        a, b = session_pos(cal, start), session_pos(cal, end)
        return None if a < 0 or b < 0 else b - a

    def bench_at(d):
        return _bar_at_or_before(bench, d)[1]

    out: list[dict] = []
    open_by_symbol: dict[str, dict] = {}
    last_closed: dict[str, dict] = {}
    number: dict[str, int] = {}

    for day in sorted(picks_by_day):
        by_symbol: dict[str, list[Mapping]] = {}
        for pick in picks_by_day[day]:
            by_symbol.setdefault(pick["symbol"], []).append(pick)

        for sym, rows in by_symbol.items():
            # The entry row is the headline list first (Opportunities before Strong bullish), then the best score.
            first = sorted(rows, key=lambda r: (r["list"] != C.TRACKER_LISTS[0], -(r.get("score") or 0)))[0]
            ep = open_by_symbol.get(sym)
            if ep is None:
                n = number.get(sym, 0) + 1
                number[sym] = n
                prev = last_closed.get(sym)
                ep = {
                    "id": f"{sym}-{day}", "symbol": sym, "episode_number": n,
                    "entry_list": first["list"], "lists": [first["list"]],
                    "entry_date": first["entry_date"], "entry_close": num(first.get("entry_close"), 4),
                    "entry_signal": first.get("signal"), "entry_score": num(first.get("score"), 2),
                    "liq_tier": first.get("liq_tier"), "cost_bps": num(first.get("cost_bps"), 1),
                    "method_version": first.get("method_version"), "recorded": first.get("recorded"),
                    "basis_drift": first.get("basis_drift"),
                    "sessions_listed": 0, "name_days": 0, "first_listed": day, "last_listed": day,
                    "last_close": None, "status": "open", "exit_reason": None,
                    "exit_date": None, "exit_close": None, "exit_return": None, "exit_excess": None,
                    "re_pick_after": None if prev is None else gap(prev["exit_date"], day),
                    "previous": None if prev is None else {
                        "id": prev["id"], "exit_date": prev["exit_date"], "exit_reason": prev["exit_reason"],
                        "exit_return": prev.get("exit_return")},
                    "horizons": first.get("horizons") or {},
                }
                open_by_symbol[sym] = ep
                out.append(ep)
            ep["sessions_listed"] += 1
            ep["name_days"] += len(rows)
            ep["last_listed"] = day
            ep["last_close"] = num(first.get("entry_close"), 4)
            for r in rows:
                if r["list"] not in ep["lists"]:
                    ep["lists"].append(r["list"])

        for sym in [s for s in open_by_symbol if s not in by_symbol]:
            ep = open_by_symbol.pop(sym)
            ep["status"] = "closed"
            ep["exit_reason"] = "left_list"
            ep["exit_date"] = ep["last_listed"]
            ep["exit_close"] = ep["last_close"]
            last_closed[sym] = ep

    for ep in out:
        ep["sessions_held"] = gap(ep["entry_date"], ep["exit_date"] or ep["last_listed"])
        if ep["status"] == "closed" and ep.get("entry_close") and ep.get("exit_close") is not None:
            gross = ep["exit_close"] / float(ep["entry_close"]) - 1.0
            ep["exit_return"] = num(gross, RETURN_DIGITS)
            b0, b1 = bench_at(ep["entry_date"]), bench_at(ep["exit_date"])
            ep["exit_excess"] = num(gross - (b1 / b0 - 1.0), RETURN_DIGITS) if b0 and b1 else None
    out.sort(key=lambda e: (e["entry_date"], e["symbol"]), reverse=True)
    return out


def episodes_payload(rows: Sequence[Mapping], as_of, horizons: Mapping[str, int] | None = None) -> dict:
    """`data/tracker/episodes.json`: one row per position, derived from the journal every run, never edited by hand."""
    horizons = dict(C.TRACKER_HORIZONS if horizons is None else horizons)
    closed = [e for e in rows if e["status"] == "closed"]
    return {
        "as_of": pd.Timestamp(as_of).strftime("%Y-%m-%d"),
        "benchmark": C.BENCHMARK,
        "horizons": {k: int(v) for k, v in horizons.items()},
        "counts": {
            "episodes": len(rows), "open": len(rows) - len(closed), "closed": len(closed),
            "re_picks": sum(1 for e in rows if e["episode_number"] > 1),
            "name_days": sum(int(e["name_days"]) for e in rows),
            "listed_sessions": sum(int(e["sessions_listed"]) for e in rows),
        },
        "episodes": list(rows),
    }


# -------------------------------------------------------------------------------------------------- aggregation
def newey_west_tstat(values: Sequence[float | None], lags: int) -> float | None:
    """t-stat of the mean with a Newey-West correction for the overlapping windows the horizons create.

    Overlapping h-session windows are not independent, so a plain t-stat overstates significance. Lags are capped at
    `lags` (h-1) and at half the sample, since beyond that the estimator is noise.
    """
    x = np.asarray([float(v) for v in values if v is not None and math.isfinite(float(v))], dtype="float64")
    n = len(x)
    if n < 3:
        return None
    lag = int(min(max(int(lags), 0), n // 2))
    e = x - x.mean()
    var = float(e @ e) / n
    for l in range(1, lag + 1):
        gamma = float(e[l:] @ e[:-l]) / n
        var += 2.0 * (1.0 - l / (lag + 1.0)) * gamma
    if var <= 0:
        return None
    return round(float(x.mean() / math.sqrt(var / n)), 2)


def _metrics(items: list[dict], sessions: int, min_sample: int) -> dict:
    """Metrics for one bucket at one horizon. Only `ok` enters them; every state is still counted."""
    states = [it["state"] for it in items]
    ok = [it for it in items if it["state"] == "ok"]
    out = {"sessions": int(sessions), "n": len(items), "n_ok": len(ok),
           "n_pending": states.count("pending"), "n_no_bar": states.count("no_bar"),
           "n_stale": states.count("stale"), "n_no_calendar": states.count("no_calendar"),
           "sample": "ok" if len(ok) >= min_sample else "insufficient",
           "hit_rate": None, "mean_excess": None, "median_excess": None, "mean_return": None,
           "mean_return_net": None, "mean_max_adverse": None, "t_stat": None}
    if out["sample"] != "ok":
        return out
    excess = [it["excess"] for it in ok if it.get("excess") is not None]
    rets = [it["return"] for it in ok if it.get("return") is not None]
    nets = [it["return_net"] for it in ok if it.get("return_net") is not None]
    adverse = [it["max_adverse"] for it in ok if it.get("max_adverse") is not None]
    if excess:
        out["hit_rate"] = round(sum(1 for v in excess if v > 0) / len(excess), 4)
        out["mean_excess"] = round(float(np.mean(excess)), RETURN_DIGITS)
        out["median_excess"] = round(float(np.median(excess)), RETURN_DIGITS)
        out["t_stat"] = newey_west_tstat(excess, sessions - 1)
    if rets:
        out["mean_return"] = round(float(np.mean(rets)), RETURN_DIGITS)
    if nets:
        out["mean_return_net"] = round(float(np.mean(nets)), RETURN_DIGITS)
    if adverse:
        out["mean_max_adverse"] = round(float(np.mean(adverse)), RETURN_DIGITS)
    return out


def group_rows(picks: Sequence[Mapping], min_sample: int | None = None) -> list[dict]:
    """Aggregate rows: one per (list, class, tier), one per class across tiers, one total per list.

    The key deliberately contains the method version and `recorded`: a change to the engine starts a new row, and a
    reconstructed backfill never shares a row with the live record (docs/TRACKER.md section 6).
    """
    min_sample = C.TRACKER_MIN_SAMPLE if min_sample is None else int(min_sample)
    buckets: dict[tuple, list[dict]] = {}
    for p in picks:
        signal = p.get("signal") or "NA"
        tier = p.get("liq_tier") or "NA"
        base = (p["list"], p["method_version"], p["recorded"])
        for gkey in ((*base, signal, tier), (*base, signal, "all"), (*base, "all", "all")):
            buckets.setdefault(gkey, []).append(p)

    rows: list[dict] = []
    for gkey in sorted(buckets, key=lambda k: tuple(str(x) for x in k)):
        lst, version, recorded, signal, tier = gkey
        bucket = buckets[gkey]
        for name in C.TRACKER_HORIZONS:
            items = [p["horizons"].get(name) for p in bucket if p["horizons"].get(name)]
            if not items:
                continue
            row = {"list": lst, "signal": signal, "liq_tier": tier,
                   "method_version": version, "recorded": recorded, "horizon": name,
                   "n_basis_drift": sum(1 for p in bucket if p.get("basis_drift"))}
            row.update(_metrics(items, C.TRACKER_HORIZONS[name], min_sample))
            rows.append(row)
    return rows


def coverage(picks: Sequence[Mapping], horizons: Mapping[str, int] | None = None) -> dict:
    """How much history exists per list - so an empty column is never mistaken for a good one."""
    horizons = dict(C.TRACKER_HORIZONS if horizons is None else horizons)
    lists: dict[str, dict] = {}
    for p in picks:
        c = lists.setdefault(p["list"], {"picks": 0, "dates": set(), "evaluated": {k: 0 for k in horizons},
                                         "published": 0, "reconstructed": 0})
        c["picks"] += 1
        c["dates"].add(p["as_of"])
        c[p.get("recorded") or "published"] += 1
        for name in horizons:
            if (p["horizons"].get(name) or {}).get("state") == "ok":
                c["evaluated"][name] += 1
    out = {}
    for name, c in sorted(lists.items()):
        dates = sorted(c["dates"])
        out[name] = {"sessions": len(dates), "first_date": dates[0] if dates else None,
                     "last_date": dates[-1] if dates else None, "picks": c["picks"],
                     "published": c["published"], "reconstructed": c["reconstructed"],
                     "evaluated": c["evaluated"]}
    return out


def outcomes_payload(picks: Sequence[Mapping], as_of, min_sample: int | None = None,
                     horizons: Mapping[str, int] | None = None) -> dict:
    """`data/tracker/outcomes.json`: aggregates plus coverage. The per-pick rows live in picks/<as_of>.json."""
    horizons = dict(C.TRACKER_HORIZONS if horizons is None else horizons)
    min_sample = C.TRACKER_MIN_SAMPLE if min_sample is None else int(min_sample)
    days = sorted({p["as_of"] for p in picks})
    return {
        "as_of": pd.Timestamp(as_of).strftime("%Y-%m-%d"),
        # The journal dates, so a reader (the site card) can fetch the per-day picks it wants without guessing them.
        "days": days,
        "benchmark": C.BENCHMARK,
        "horizons": {k: int(v) for k, v in horizons.items()},
        "min_sample": int(min_sample),
        "method_versions": sorted({p["method_version"] for p in picks}),
        "coverage": coverage(picks, horizons),
        "groups": group_rows(picks, min_sample),
    }
