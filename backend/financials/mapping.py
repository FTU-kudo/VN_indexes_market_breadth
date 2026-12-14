# backend/financials/mapping.py
"""Line items -> metric evidence, with the reason for every decision.

Resolution order, strongest evidence first (the score is stored with the metric, so any number can be defended):

  1.00  template-id   the norm_id is the documented anchor for this metric in this statement template
  0.95  alias-id      the text matched an alias *and* the row carries one of that alias's known norm_ids
  0.70-0.92 alias     a Vietnamese or English alias matched after normalisation (enumerators, formula codes,
                      spacing and apostrophes removed) and no guard pattern rejected the row
  0.50-0.68 semantic  token overlap with the metric's lexicon, only when it clearly beats the runner-up

Two rows that mean the same thing are not a conflict. The provider repeats a few aggregates in a second block
(`TEMPLATE_DUPLICATES`); the canonical id wins, the twin is recorded with its value so the disagreement stays visible.
Two *different* concepts that match one metric equally well — current vs deferred tax, gross vs net premium,
loans vs loans-and-finance-leases — are a real conflict: the period is marked CONFLICTED (value withheld) unless one
side carries a template anchor.

Rejected candidates are kept in `Mapping.rejected`, so a missing metric can be explained ("we saw this line and did not
use it") instead of silently vanishing.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..field_map import norm, norm_en
from .dictionary import FAMILY_MARKERS, METRICS, TEMPLATE_DUPLICATES, TEMPLATE_IDS, Alias, Metric

FAMILY_LABEL = {
    "corporate": "Corporate (general)",
    "bank": "Bank",
    "securities": "Securities",
    "insurance": "Insurance",
}
SEMANTIC_FLOOR = 0.72
SEMANTIC_MARGIN = 0.06
CONFLICT_FLOOR = 0.85          # both sides at least this strong ...
CONFLICT_TIE = 0.05            # ... and within this margin of each other -> CONFLICTED, not a silent pick

_STOP = {
    "cua", "va", "cac", "khoan", "trong", "cho", "tu", "ve", "tai", "theo", "voi", "la", "co", "khi",
    "the", "of", "and", "for", "from", "to", "in", "on", "per", "total", "current", "net", "other",
}
_NUM = re.compile(r"[\d.,%]+")


def _tokens(text: str) -> set[str]:
    t = _NUM.sub(" ", (text or "").lower())
    return {w for w in re.split(r"[^0-9a-zà-ỹ]+", t) if len(w) > 1 and w not in _STOP}


def _dice(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return 2 * len(a & b) / (len(a) + len(b))


def _norm_id(row: dict) -> int:
    try:
        return int(row.get("id"))
    except (TypeError, ValueError):
        return -1


def detect_family(st: dict) -> tuple[str, list[int]]:
    """Which statement template this symbol uses, from the norm_ids present (not from the names)."""
    ids = {_norm_id(row) for lines in (st.get("reports") or {}).values() for row in lines}
    for family, metrics in FAMILY_MARKERS.items():
        hits = [i for m in metrics for i in TEMPLATE_IDS[family].get(m, ()) if i in ids]
        if hits:
            return family, sorted(hits)
    return "corporate", []


@dataclass
class Candidate:
    row: dict
    report: str
    score: float
    method: str
    pos: int                    # position of the row inside its report: the primary block comes first
    alias: str | None = None
    rejected: str | None = None

    @property
    def key(self) -> tuple:
        return (self.report, self.row.get("id"), self.row.get("vi"))

    @property
    def id(self) -> int:
        return _norm_id(self.row)


@dataclass
class Mapping:
    symbol: str
    family: str
    family_evidence: list[int]
    periods: list[dict]
    series: dict[str, list[float | None]] = field(default_factory=dict)
    chosen: dict[str, dict] = field(default_factory=dict)     # metric -> evidence record
    status: dict[str, str] = field(default_factory=dict)      # REPORTED | MAPPED | MISSING | CONFLICTED
    conflicts: list[dict] = field(default_factory=list)
    duplicates: list[dict] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)

    def values(self, metric: str) -> list[float | None]:
        return self.series.get(metric, [None] * len(self.periods))

    def last(self, metric: str) -> float | None:
        for v in reversed(self.values(metric)):
            if v is not None:
                return v
        return None


def _row_text(row: dict) -> tuple[str, str]:
    return norm(row.get("vi")), norm_en(row.get("en"))


def _alias_score(metric: Metric, row: dict, family: str) -> tuple[float, str, Alias | None]:
    """Best alias evidence for one row: (score, method, alias); (0, 'guarded', None) when a guard rejected it."""
    vi, en = _row_text(row)
    joined = f"{vi} {en}"
    for g in metric.guards:
        if re.search(g, joined, re.I):
            return 0.0, "guarded", None
    rid = _norm_id(row)
    if rid in TEMPLATE_IDS.get(family, {}).get(metric.id, ()):
        return 1.0, "template-id", None
    best: tuple[float, str, Alias | None] = (0.0, "", None)
    for a in metric.aliases:
        if a.families and family not in a.families:
            continue
        text = vi if a.lang == "vi" else en
        if not text:
            continue
        if rid in a.ids:
            score, method = 0.95, "alias-id"
        elif re.search(a.text, text, re.I):
            score, method = a.confidence, "alias-regex"
        else:
            continue
        if score > best[0]:
            best = (score, method, a)
    return best


def _semantic_score(metric: Metric, row: dict, family: str) -> float:
    vi, en = _row_text(row)
    lex = (_tokens(metric.label) | _tokens(metric.id.replace("_", " "))
           | _tokens((metric.note or "")))
    for a in metric.aliases:
        if a.families and family not in a.families:
            continue
        lex |= _tokens(re.sub(r"[\^$?()|]", " ", a.text))
    return _dice(_tokens(f"{vi} {en}"), lex)


def _candidates_for(metric: Metric, st: dict, family: str) -> list[Candidate]:
    out: list[Candidate] = []
    for report, lines in (st.get("reports") or {}).items():
        if metric.statement and report != metric.statement:
            continue
        for pos, row in enumerate(lines):
            if not any(v is not None for v in row.get("v") or []):
                continue
            score, method, alias = _alias_score(metric, row, family)
            if score == 0.0:
                if method == "guarded":
                    out.append(Candidate(row, report, 0.0, method, pos, rejected=f"guard matched ({metric.id})"))
                    continue
                s = _semantic_score(metric, row, family)
                if s >= SEMANTIC_FLOOR:
                    score, method = 0.50 + 0.18 * min(1.0, (s - SEMANTIC_FLOOR) / 0.28), "semantic"
                else:
                    continue
            out.append(Candidate(row, report, score, method, pos, alias.text if alias else None))
    out.sort(key=lambda c: (-c.score, c.pos))
    return out


def _coverage(c: Candidate) -> int:
    return sum(1 for v in c.row.get("v") or [] if v is not None)


def map_statements(st: dict, symbol: str | None = None) -> Mapping:
    """Resolve every source metric in the dictionary against one stored statement file."""
    periods = st.get("periods") or []
    family, fam_evidence = detect_family(st)
    m = Mapping(symbol=symbol or st.get("symbol") or "?", family=family, family_evidence=fam_evidence, periods=periods)

    for metric in METRICS.values():
        if not metric.aliases:
            continue                      # derived metrics are computed later from these series
        cands = _candidates_for(metric, st, family)
        usable = [c for c in cands if c.score > 0]
        for c in cands:
            if c.score == 0 and c.rejected:
                m.rejected.append({"metric": metric.id, "report": c.report, "id": c.row.get("id"),
                                   "vi": c.row.get("vi"), "en": c.row.get("en"), "reason": c.rejected})
        if not usable:
            m.series[metric.id] = [None] * len(periods)
            m.status[metric.id] = "MISSING"
            continue

        primary = max(usable, key=lambda c: (c.score, _coverage(c), -c.pos))
        rivals = [c for c in usable if c.key != primary.key]
        dup_ids = set(TEMPLATE_DUPLICATES.get(family, {}).get(metric.id, ()))
        duplicate = next((r for r in rivals if r.id in dup_ids), None)
        # A genuine rival: different concept, comparable strength, and not a known duplicate block.
        hard = next((r for r in rivals if r.id not in dup_ids and r.score >= CONFLICT_FLOOR
                     and primary.score - r.score <= CONFLICT_TIE), None)

        if primary.method == "semantic":
            other = hard or next((r for r in rivals if r.score > 0), None)
            if other is not None and primary.score - other.score < SEMANTIC_MARGIN:
                m.series[metric.id] = [None] * len(periods)
                m.status[metric.id] = "MISSING"
                m.rejected.append({"metric": metric.id, "report": primary.report, "id": primary.row.get("id"),
                                   "vi": primary.row.get("vi"), "en": primary.row.get("en"),
                                   "reason": f"ambiguous semantic match ({primary.score:.2f} vs {other.score:.2f})"})
                continue

        vals = list(primary.row.get("v") or [])[: len(periods)]
        vals += [None] * (len(periods) - len(vals))
        status = "REPORTED" if primary.method in ("template-id", "alias-id") else "MAPPED"

        if duplicate is not None:
            dvals = list(duplicate.row.get("v") or [])
            diffs = [(periods[i].get("end"), a, b) for i, (a, b) in enumerate(zip(vals, dvals))
                     if a is not None and b is not None and abs(a - b) > 0.005 * max(abs(a), abs(b), 1e-9)]
            m.duplicates.append({
                "metric": metric.id, "kept": {"report": primary.report, "id": primary.row.get("id"),
                                              "vi": primary.row.get("vi")},
                "twin": {"report": duplicate.report, "id": duplicate.row.get("id"),
                         "vi": duplicate.row.get("vi")},
                "periods_differing": len(diffs), "example": diffs[-1] if diffs else None,
                "resolution": "canonical id kept (provider duplicate block); twin value recorded, not used",
            })

        if hard is not None:
            rvals = list(hard.row.get("v") or [])
            conflicting = 0
            for i, (a, b) in enumerate(zip(vals, rvals)):
                if a is None or b is None:
                    continue
                if abs(a - b) > 0.005 * max(abs(a), abs(b), 1e-9):
                    conflicting += 1
                    m.conflicts.append({
                        "metric": metric.id, "period": periods[i].get("end"), "kept": a, "rival": b,
                        "kept_source": {"report": primary.report, "id": primary.row.get("id"),
                                        "vi": primary.row.get("vi")},
                        "rival_source": {"report": hard.report, "id": hard.row.get("id"),
                                         "vi": hard.row.get("vi")},
                        "resolution": "withheld (two equally strong, different concepts)",
                    })
                    vals[i] = None
            if conflicting:
                status = "CONFLICTED"

        m.series[metric.id] = vals
        m.chosen[metric.id] = {
            "report": primary.report,
            "norm_id": primary.row.get("id"),
            "name_vi": primary.row.get("vi"),
            "name_en": primary.row.get("en"),
            "method": primary.method,
            "confidence": round(min(0.99, primary.score * (0.95 if duplicate else 1.0)), 3),
            "alias": primary.alias,
            "rows_considered": len(cands),
            "runner_up": None if not rivals else {
                "norm_id": rivals[0].row.get("id"), "name_vi": rivals[0].row.get("vi"),
                "score": round(rivals[0].score, 3), "method": rivals[0].method},
        }
        m.status[metric.id] = status

    return m


def unmapped_lines(st: dict, m: Mapping) -> list[dict]:
    """Rows with data that no metric claimed — the raw material for dictionary maintenance."""
    used = {(c["report"], c.get("norm_id"), c.get("name_vi")) for c in m.chosen.values()}
    used |= {(d["twin"]["report"], d["twin"]["id"], d["twin"]["vi"]) for d in m.duplicates}
    out = []
    for report, lines in (st.get("reports") or {}).items():
        for row in lines:
            if any(v is not None for v in row.get("v") or []) and (report, row.get("id"), row.get("vi")) not in used:
                out.append({"report": report, "id": row.get("id"), "vi": row.get("vi"), "en": row.get("en")})
    return out
