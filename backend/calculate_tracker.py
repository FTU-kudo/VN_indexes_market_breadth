# backend/calculate_tracker.py
"""I/O for the track record (docs/TRACKER.md): freeze today's published lists, then re-measure every older pick.

  python -m backend.calculate_tracker                    # freeze the latest snapshot, rebuild the outcomes
  python -m backend.calculate_tracker --no-journal       # only rebuild data/tracker/outcomes.json and picks/
  python -m backend.calculate_tracker --date 2026-12-18  # a specific session (the signals files must be for it)

Outputs (deterministic, no run timestamps; every file goes through `store.write_if_changed`):

  data/tracker/journal/<as_of>.json  the published lists, frozen facts, ~4 KB. Written **once and never rewritten**:
                                     a correction is a new `erratum` entry that points at the original (section 11).
  data/tracker/picks/<as_of>.json    the outcome of every pick in that journal day at 5/20/60/250 sessions. Rewritten
                                     as the windows fill (pending -> ok / no_bar): a measurement, not a fact.
  data/tracker/episodes.json         the same picks collapsed into positions: one row per continuous spell on the
                                     lists, entry price from the first day, exit when the tab stops listing it.
  data/tracker/outcomes.json         aggregates per list/class/tier/horizon/method version/recorded, plus coverage.

The nightly step runs after `calculate_signals` and reads only its two JSON files plus the stored prices, so it never
re-runs the engine. `--date` cannot reconstruct a missing journal day on its own: re-run `calculate_signals --date`
first, and it will be frozen with `recorded: "published"` - the labelled `reconstructed` backfill is phase 3.
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import pandas as pd

from . import config as C
from . import tracker as T
from .store import load_prices, read_json, write_if_changed

log = logging.getLogger("tracker")


# ------------------------------------------------------------------------------------------------------- paths
def tracker_dir() -> Path:
    return C.DATA / "tracker"


def journal_path(as_of: str) -> Path:
    return tracker_dir() / "journal" / f"{as_of}.json"


def picks_path(as_of: str) -> Path:
    return tracker_dir() / "picks" / f"{as_of}.json"


def journal_dates() -> list[str]:
    d = tracker_dir() / "journal"
    return sorted(p.stem for p in d.glob("*.json")) if d.exists() else []


# ------------------------------------------------------------------------------------------------ the journal
def build_journal(as_of: str) -> dict:
    """Freeze the summary lists for `as_of`, filling in the facts that only the snapshot row carries."""
    summary = read_json(C.DATA / "signals" / "summary.json", {}) or {}
    snapshot = read_json(C.DATA / "signals" / "snapshot.json", {}) or {}
    stamp = pd.Timestamp(as_of).strftime("%Y-%m-%d")
    for name, doc in (("summary", summary), ("snapshot", snapshot)):
        if not doc:
            raise SystemExit(f"data/signals/{name}.json is missing - run 'python -m backend.calculate_signals' first")
        if doc.get("as_of") != stamp:
            raise SystemExit(f"data/signals/{name}.json is for {doc.get('as_of')}, not {stamp}: "
                             f"run 'python -m backend.calculate_signals --date {stamp}' first")

    rows = {r.get("symbol"): r for r in snapshot.get("rows") or []}

    def merged(brief: dict) -> dict:
        """The published brief (what the reader saw) on top of the snapshot row (cost_bps, rank, ...)."""
        return {**rows.get(brief.get("symbol"), {}), **brief}

    opportunities = [merged(b) for b in summary.get("opportunities") or []]
    strong = sorted([r for r in snapshot.get("rows") or [] if r.get("signal") == "strong_bullish"],
                    key=lambda r: (-(r.get("score") or 0), r.get("symbol") or ""))

    bench = load_prices("indexes", C.BENCHMARK)["c"].dropna()
    bench_close = T.num(bench.get(pd.Timestamp(stamp)), 4)
    if bench_close is None:
        raise SystemExit(f"{C.BENCHMARK} has no bar on {stamp}: the journal cannot record a benchmark level")

    return T.journal_payload(stamp, {"opportunities": opportunities, "strong": strong}, bench_close,
                             method_version=summary.get("method_version"), recorded="published")


def save_journal(as_of: str, payload: dict) -> str:
    """Create the journal file, or refuse to touch it. Append-only means append-only."""
    p = journal_path(as_of)
    if p.exists():
        if read_json(p, {}) == payload:
            return "unchanged"
        log.warning("journal %s already exists and differs - not rewritten (an erratum entry is the only way to "
                    "correct a frozen day)", p.name)
        return "exists (differs, kept)"
    write_if_changed(p, payload)
    return "created"


# -------------------------------------------------------------------------------------------------- the outcomes
def _close_series(symbol: str, cache: dict) -> pd.Series | None:
    if symbol not in cache:
        try:
            df = load_prices("stocks", symbol)
            cache[symbol] = df["c"].astype("float64").dropna() if len(df) else None
        except (AssertionError, FileNotFoundError, KeyError, ValueError):
            cache[symbol] = None
    return cache[symbol]


def rebuild() -> dict | None:
    """Re-measure every frozen pick, rewrite the per-day picks files and the aggregate."""
    dates = journal_dates()
    if not dates:
        log.info("no journal yet - nothing to measure")
        return None
    bench = load_prices("indexes", C.BENCHMARK)["c"].astype("float64").dropna()
    cal = pd.DatetimeIndex(bench.index)
    cache: dict[str, pd.Series | None] = {}
    all_picks: list[dict] = []
    picks_by_day: dict[str, list[dict]] = {}

    for stamp in dates:
        journal = read_json(journal_path(stamp), {}) or {}
        picks: list[dict] = []
        for name, rows in (journal.get("lists") or {}).items():
            for row in rows:
                pick = {**row, "list": name, "as_of": stamp,
                        "method_version": journal.get("method_version"),
                        "recorded": journal.get("recorded", "published"),
                        "bench_close": journal.get("bench_close")}
                picks.append(T.pick_outcome(pick, _close_series(pick.get("symbol") or "", cache), bench, cal=cal))
        write_if_changed(picks_path(stamp), {
            "as_of": stamp, "benchmark": C.BENCHMARK, "method_version": journal.get("method_version"),
            "recorded": journal.get("recorded", "published"), "horizons": journal.get("horizons"),
            "picks": picks})
        all_picks.extend(picks)
        picks_by_day[stamp] = picks

    payload = T.outcomes_payload(all_picks, as_of=dates[-1])
    write_if_changed(tracker_dir() / "outcomes.json", payload)

    # Positions: the same picks, collapsed per stock, so a name that stays on the list for three weeks is one row and
    # not fifteen. The aggregates above stay on purpose in name-days (that is the published sample).
    positions = T.episodes_payload(T.episodes(picks_by_day, cal, bench), as_of=dates[-1])
    write_if_changed(tracker_dir() / "episodes.json", positions)
    c = positions["counts"]
    log.info("positions | %d episodes (%d open, %d closed, %d re-picks) from %d name-days",
             c["episodes"], c["open"], c["closed"], c["re_picks"], c["name_days"])
    counts = {name: sum(1 for p in all_picks if p["list"] == name) for name in C.TRACKER_LISTS}
    log.info("track record | %d sessions (%s .. %s) | picks %s", len(dates), dates[0], dates[-1], counts)
    for row in payload["groups"]:
        if row["signal"] == "all" and row["liq_tier"] == "all":
            verdict = row["sample"]
            if verdict == "ok":
                verdict = f"hit {row['hit_rate']:.0%} excess {row['mean_excess']:+.2%}"
                if row["t_stat"] is not None:
                    verdict += f" t {row['t_stat']:+.2f}"
            log.info("  %-9s %-3s n=%3d ok=%3d pending=%3d no_bar=%2d stale=%2d %s",
                     row["list"], row["horizon"], row["n"], row["n_ok"], row["n_pending"], row["n_no_bar"],
                     row["n_stale"], verdict)
    return payload


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Freeze the published lists and measure their forward outcomes.")
    ap.add_argument("--date", default="", help="journal this session (YYYY-MM-DD); default = the signals snapshot")
    ap.add_argument("--no-journal", action="store_true", help="only rebuild the outcomes from existing journals")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)

    if not args.no_journal:
        summary = read_json(C.DATA / "signals" / "summary.json", {}) or {}
        as_of = args.date or summary.get("as_of")
        if not as_of:
            raise SystemExit("no data/signals/summary.json - run 'python -m backend.calculate_signals' first")
        payload = build_journal(as_of)
        state = save_journal(pd.Timestamp(as_of).strftime("%Y-%m-%d"), payload)
        log.info("journal %s: %s | %s", as_of, state,
                 {k: len(v) for k, v in payload["lists"].items()})

    rebuild()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
