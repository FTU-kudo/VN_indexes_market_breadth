# backend/analyze_fundamentals.py
"""Build the fundamental-analysis records for the universe.

  python -m backend.analyze_fundamentals                     # every symbol with stored statements
  python -m backend.analyze_fundamentals --symbols HPG,VCB    # a few
  python -m backend.analyze_fundamentals --limit 50 --offset 100
  python -m backend.analyze_fundamentals --no-prices          # skip the valuation-history block
  python -m backend.analyze_fundamentals --summary-only       # do not write per-symbol files

Input  : data/statements/<SYM>.json (provider rows), data/fundamentals/<SYM>.json (filing dates),
         data/prices/stocks/<SYM>/<YEAR>.json (closes), data/stocks.json (sector index membership).
Output : data/financials/<SYM>.json (schema in backend/financials/pipeline.py) and data/financials/summary.json.

The run is deterministic: same inputs produce byte-identical values, and every number carries its provenance. Two
passes are needed because industry-relative scoring must see the whole industry before it can rank a member; the
per-symbol pass runs first, the peer pass rewrites only the `score` block.

Exit codes: 0 ok | 1 some symbols produced no usable metric (they are listed) | 2 nothing to do.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import config as C
from .financials.history import PriceStore
from .financials.industry import profile
from .financials.dictionary import METRICS
from .financials.pipeline import STATUS, analyze_symbol, write_record
from .financials.scoring import evaluate

log = logging.getLogger("financials")
OUT_DIR = lambda: C.DATA / "financials"  # noqa: E731


def _published(symbol: str) -> dict[str, str]:
    path = C.DATA / "fundamentals" / f"{symbol}.json"
    if not path.exists():
        return {}
    try:
        j = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return {q["period_end"]: q["published"] for q in j.get("quarters", []) if q.get("published")}


def _indexes() -> dict[str, list[str]]:
    path = C.DATA / "stocks.json"
    if not path.exists():
        return {}
    try:
        return {s["symbol"]: list(s.get("indexes") or []) for s in json.loads(path.read_text())}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def load_universe(only: list[str] | None = None) -> list[str]:
    if only:
        return sorted({s.strip().upper() for s in only if s.strip()})
    return sorted(p.stem for p in (C.DATA / "statements").glob("*.json"))


def build(symbols: list[str], prices: PriceStore | None, jobs: int = 1) -> dict[str, dict]:
    idx = _indexes()
    out: dict[str, dict] = {}

    def one(sym: str) -> tuple[str, dict | None, str | None]:
        path = C.DATA / "statements" / f"{sym}.json"
        if not path.exists():
            return sym, None, "no stored statements"
        try:
            st = json.loads(path.read_text())
        except (OSError, ValueError) as exc:
            return sym, None, f"unreadable statements: {exc}"
        try:
            return sym, analyze_symbol(sym, st, indexes=idx.get(sym, ()), published=_published(sym),
                                       prices=prices), None
        except Exception as exc:                                    # one bad symbol must not sink the run
            return sym, None, f"{type(exc).__name__}: {exc}"

    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        futures = [pool.submit(one, s) for s in symbols]
        for fut in as_completed(futures):
            sym, rec, err = fut.result()
            if rec is None:
                log.warning("%s: %s", sym, err)
                continue
            out[sym] = rec
    return out


def peer_distributions(records: dict[str, dict], metrics: list[str]) -> dict[str, dict[str, list[float]]]:
    peers: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for rec in records.values():
        ind = rec["industry"]["id"]
        values = (rec.get("score") or {}).get("values") or {}
        for m in metrics:
            v = values.get(m) or {}
            if v.get("value") is not None:
                peers[ind][m].append(float(v["value"]))
    return {k: dict(v) for k, v in peers.items()}


def rescore(records: dict[str, dict], metrics: list[str]) -> None:
    peers = peer_distributions(records, metrics)
    for rec in records.values():
        ind = rec["industry"]["id"]
        before = rec["score"]
        values = {m: float(v["value"]) for m, v in (before.get("values") or {}).items() if v.get("value") is not None}
        after = evaluate(ind, values, peers=peers.get(ind, {}), as_of=before.get("as_of"),
                         na={e["metric"] for e in before.get("excluded_not_applicable", [])
                             if e["reason"].startswith("no interest-bearing debt")},
                         unavailable_dims={d["dimension"] for d in before.get("dimension_redistribution", [])})
        after["peer_counts"] = {m: len(peers.get(ind, {}).get(m, [])) for m in values}
        after["values"] = before.get("values")
        after["previous_threshold_score"] = before.get("score")
        rec["score"] = after


def summary(records: dict[str, dict]) -> dict:
    status = Counter()
    industries = Counter()
    coverage: list[float] = []
    scores: list[float] = []
    insufficient = 0
    identity_flags = 0
    conflicts = 0
    for rec in records.values():
        for s, n in rec["flags"]["status_counts"].items():
            status[s] += n
        industries[rec["industry"]["id"]] += 1
        sc = rec["score"]
        if sc.get("coverage") is not None:
            coverage.append(sc["coverage"])
        if sc.get("status") == "OK" and sc.get("score") is not None:
            scores.append(sc["score"])
        else:
            insufficient += 1
        identity_flags += rec["validation"]["identity"]["warn"] + rec["validation"]["identity"]["invalid"]
        conflicts += len(rec["provenance"]["conflicts"])

    coverage.sort()
    scores.sort()

    def q(xs: list[float], p: float) -> float | None:
        return None if not xs else round(xs[min(len(xs) - 1, int(p * (len(xs) - 1)))], 3)

    ranked = sorted(((r["score"]["score"], s) for s, r in records.items()
                     if r["score"].get("status") == "OK" and r["score"].get("score") is not None), reverse=True)
    return {
        "symbols": len(records),
        "industries": dict(industries),
        "metric_status_counts": dict(status),
        "coverage": {"median": q(coverage, 0.5), "p10": q(coverage, 0.1), "p90": q(coverage, 0.9)},
        "scored": len(scores),
        "insufficient_data": insufficient,
        "score": {"median": q(scores, 0.5), "p10": q(scores, 0.1), "p90": q(scores, 0.9),
                  "top": ranked[:10], "bottom": ranked[-10:]},
        "validation": {"balance_identity_flags": identity_flags, "conflicted_metrics": conflicts},
        "industries_covered": sorted({profile(r["industry"]["id"])["label"] for r in records.values()}),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--symbols", help="comma separated")
    ap.add_argument("--limit", type=int, help="only the first N symbols (with --offset)")
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--no-prices", action="store_true", help="skip valuation history")
    ap.add_argument("--summary-only", action="store_true", help="do not write per-symbol files")
    ap.add_argument("--write-only", help="build the whole universe for peer scoring, but write only these symbols")
    ap.add_argument("--compact", action="store_true", help="publish-size records (statuses kept, long series dropped)")
    ap.add_argument("--index", action="store_true", help="also write index.json describing the published set")
    ap.add_argument("--summary-out", type=Path, help="where summary.json goes (default: <out>/summary.json)")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")

    symbols = load_universe(args.symbols.split(",") if args.symbols else None)[args.offset:]
    if args.limit:
        symbols = symbols[: args.limit]
    if not symbols:
        print("nothing to do: no stored statements found", file=sys.stderr)
        return 2

    prices = None if args.no_prices else PriceStore(C.DATA / "prices")
    records = build(symbols, prices, args.jobs)
    if not records:
        print("no symbol produced a record", file=sys.stderr)
        return 1

    from .financials.pipeline import SCORING_INPUTS
    rescore(records, SCORING_INPUTS)

    out_dir = args.out or OUT_DIR()
    write_symbols = ({s.strip().upper() for s in args.write_only.split(",") if s.strip()}
                     if args.write_only else set(records))
    smry = summary(records)
    smry["generated"] = max((r["generated"] for r in records.values()), default=None)

    if not args.summary_only:
        from .financials.pipeline import compact_record
        out_dir.mkdir(parents=True, exist_ok=True)
        published = sorted(write_symbols & set(records))
        for sym in published:
            write_record(compact_record(records[sym]) if args.compact else records[sym], out_dir)
        if args.index:
            (out_dir / "index.json").write_text(json.dumps({
                "generated": smry["generated"],
                "engine": "backend/financials",
                "symbols": published,
                "count": len(published),
                "scored": sum(1 for s in published if records[s]["score"].get("status") == "OK"),
                "peer_universe": len(records),
                "peer_note": "scores use the peer set of the whole analysed universe, not only the published symbols",
                "record": "one file per symbol: <SYM>.json (compact: statuses, provenance and chart series)",
                "missing_is_zero": False,
                "labels": {m.id: m.label for m in METRICS.values()},
                "statuses": list(STATUS),
                "docs": "docs/FUNDAMENTALS_ENGINE.md",
            }, ensure_ascii=False, indent=1) + "\n")
        print(f"  wrote {len(published)} records to {out_dir}")

    summary_path = getattr(args, "summary_out", None) or (out_dir / "summary.json")
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(smry, ensure_ascii=False, indent=1) + "\n")

    print(f"analysed {len(records)}/{len(symbols)} symbols -> {out_dir}")
    print(f"  median coverage {smry['coverage']['median']} | scored {smry['scored']} | "
          f"insufficient data {smry['insufficient_data']}")
    print(f"  median score {smry['score']['median']} | industries {len(smry['industries'])}")
    empty = [s for s, r in records.items() if sum(r["flags"]["status_counts"].values()) and
             r["flags"]["status_counts"]["MISSING"] == sum(r["flags"]["status_counts"].values())]
    if empty:
        print(f"  {len(empty)} symbols had no usable metric: {empty[:10]}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
