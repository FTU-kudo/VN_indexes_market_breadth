# backend/financials/suggest.py
"""Dictionary maintenance: propose candidate mappings for frequently unmapped provider rows.

This is the *only* place where a heuristic is allowed to guess, and it never changes the engine: it writes a proposal
file for a human (or an AI assistant) to review, with the evidence needed to accept or reject it. Nothing is applied
automatically — a proposal becomes a real mapping only when it is added to `dictionary.py` and covered by a test.

  python -m backend.financials.suggest --limit 400        # scan 400 statement files
  python -m backend.financials.suggest --out data/financials/mapping_proposals.json

Scoring of a proposal: token overlap (Dice) between the row's Vietnamese/English name and a metric's lexicon, plus a
known norm_id hitting an alias id. Rows that match two metrics almost equally well are reported as ambiguous instead
of being proposed.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from .. import config as C
from .dictionary import METRICS, TEMPLATE_IDS
from .mapping import _norm_id, _semantic_score, map_statements, unmapped_lines

MIN_SCORE = 0.85          # conservative on purpose: a wrong suggestion is worse than a listed unknown
MIN_MARGIN = 0.10
# A component ("Tài sản ngắn hạn khác", "Nợ dài hạn") must never be proposed for its aggregate: those rows are the
# raw material of the *formula* (sum of components), not of a mapping. This is the same trap the dictionary guards
# against with `guards`, applied to proposals.
COMPONENT_MARKERS = ("khác", "dài hạn", "ngắn hạn", "trong đó", "chi tiết", "dự phòng", "other", "long-term",
                     "short-term", "of which", "provision")
# CSTC is the provider's pre-computed ratio report ("Tăng trưởng lợi nhuận trước thuế", "Tài sản ngắn hạn/Tổng tài sản").
# Its rows describe *derived* concepts, so proposing them as raw statement lines would map two different things to one
# metric — the exact mistake the dictionary exists to prevent. They are cross-checks, not inputs.
SKIP_REPORTS = {"CSTC"}
SKIP_TEXT = ("tăng trưởng", "tỷ suất", "tỷ số", "biên", "growth", "ratio", "margin", "/")


def scan(symbols: list[str]) -> dict:
    freq: Counter = Counter()
    meta: dict[tuple, dict] = {}
    for sym in symbols:
        path = C.DATA / "statements" / f"{sym}.json"
        if not path.exists():
            continue
        try:
            st = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        m = map_statements(st, sym)
        for row in unmapped_lines(st, m):
            if row["report"] in SKIP_REPORTS or any(t in (row["vi"] or "").lower() for t in SKIP_TEXT):
                continue
            key = (row["report"], row["id"], row["vi"])
            freq[key] += 1
            meta.setdefault(key, {"report": row["report"], "id": row["id"], "vi": row["vi"], "en": row["en"],
                                  "family": m.family, "example": sym})

    proposals, ambiguous, unmatched = [], [], []
    for key, n in freq.most_common():
        info = meta[key]
        row = {"id": info["id"], "vi": info["vi"], "en": info["en"]}
        scored = []
        for metric in METRICS.values():
            if not metric.aliases:
                continue
            s = _semantic_score(metric, row, info["family"])
            rid = _norm_id(row)
            if any(rid in a.ids for a in metric.aliases):
                s = max(s, 0.9)
            if s > 0:
                scored.append((s, metric.id))
        scored.sort(reverse=True)
        if not scored:
            unmatched.append({**info, "symbols": n})
            continue
        best_s, best_m = scored[0]
        second = scored[1] if len(scored) > 1 else (0.0, None)
        record = {**info, "symbols": n, "proposed_metric": best_m, "score": round(best_s, 3),
                  "runner_up": {"metric": second[1], "score": round(second[0], 3)} if second[1] else None,
                  "review_required": True}
        component = any(c in (info["vi"] or "").lower() for c in COMPONENT_MARKERS)
        # If the metric already has a template anchor in this family, a second row for it is a component or a
        # duplicate block, not a new mapping.
        already_mapped = best_m in TEMPLATE_IDS.get(info["family"], {})
        if best_s >= MIN_SCORE and best_s - second[0] >= MIN_MARGIN and not component and not already_mapped:
            proposals.append(record)
        elif best_s >= 0.45:
            ambiguous.append(record)
        else:
            unmatched.append({**info, "symbols": n})

    return {
        "scanned_symbols": len(symbols),
        "unmapped_row_kinds": len(freq),
        "proposals": sorted(proposals, key=lambda r: -r["symbols"])[:200],
        "ambiguous": sorted(ambiguous, key=lambda r: -r["symbols"])[:100],
        "note": ("proposals are triage only: components ('... khác', 'nợ dài hạn') and rows whose metric is already "
                 "mapped in that template are deliberately not proposed"),
        "unmatched": sorted(unmatched, key=lambda r: -r["symbols"])[:50],
        "how_to_apply": ("add the row's norm_id (and a Vietnamese/English alias) to the metric in "
                         "backend/financials/dictionary.py, then add a test in tests/test_financials.py — proposals are "
                         "never applied automatically"),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=300)
    ap.add_argument("--symbols", help="comma separated")
    ap.add_argument("--out", type=Path, default=C.DATA / "financials" / "mapping_proposals.json")
    args = ap.parse_args(argv)
    if args.symbols:
        symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    else:
        symbols = [p.stem for p in sorted((C.DATA / "statements").glob("*.json"))[: args.limit]]
    result = scan(symbols)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    print(f"scanned {result['scanned_symbols']} symbols, {result['unmapped_row_kinds']} distinct unmapped rows")
    print(f"  {len(result['proposals'])} proposals, {len(result['ambiguous'])} ambiguous -> {args.out}")
    for p in result["proposals"][:8]:
        print(f"   {p['symbols']:4d}x {p['report']:4s} id={p['id']:<5} {str(p['vi'])[:48]!r} -> {p['proposed_metric']} "
              f"({p['score']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
