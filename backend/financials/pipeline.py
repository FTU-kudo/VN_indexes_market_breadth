# backend/financials/pipeline.py
"""Per-symbol orchestration: statements in, one defensible analysis record out.

The record is the contract with the rest of the system (API, UI, tests) and it is deliberately verbose: every metric
carries its status, the period-by-period status string, its confidence, the formula, the input chain and the provider
rows it came from. A reader can therefore answer "where does this number come from, and what would make it wrong?"
without opening the code.

Nine statuses, never confused with each other:
  REPORTED            taken from a provider row whose norm_id is the documented anchor for the metric
  MAPPED              taken from a provider row matched by name (Vietnamese or English) rather than by anchor id
  DERIVED             calculated from other metrics by a documented formula
  ESTIMATED           calculated with a documented fallback (e.g. closing balance instead of the average)
  PARTIALLY_AVAILABLE some periods are present, some are not; the status of the latest period is reported too
  MISSING             no usable evidence at all — *not* zero
  NOT_APPLICABLE      the business model has no such concept (a bank's gross margin, an insurer's inventory)
  CONFLICTED          two equally strong rows disagree and the engine refuses to choose
  INVALID             the value exists but fails an accounting or range check
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .derive import Engine
from .dictionary import METRICS
from .history import PriceStore, annual_view, detect_signals, trend, valuation_history
from .industry import applicable, classify, profile
from .mapping import map_statements, unmapped_lines
from .periods import Grid, detect_cumulative
from .scoring import evaluate
from .validate import validate

STATUS = ("REPORTED", "MAPPED", "DERIVED", "ESTIMATED", "PARTIALLY_AVAILABLE", "MISSING", "NOT_APPLICABLE",
          "CONFLICTED", "INVALID")
CODE = {"REPORTED": "R", "MAPPED": "M", "DERIVED": "D", "ESTIMATED": "E", "PARTIALLY_AVAILABLE": "P",
        "MISSING": "X", "NOT_APPLICABLE": "N", "CONFLICTED": "C", "INVALID": "I"}

# Metrics whose full quarterly series travels in the record (the rest keep the latest value only: the file would
# otherwise be dominated by 15 years of niche lines nobody plots).
CORE = {
    "net_revenue", "gross_revenue", "cogs", "gross_profit", "operating_profit", "operating_income", "pbt", "npat",
    "npat_parent", "eps", "ebit", "ebitda", "total_assets", "current_assets", "cash", "inventory", "receivables",
    "total_liabilities", "current_liabilities", "short_term_debt", "long_term_debt", "interest_bearing_debt",
    "net_debt", "equity_total", "equity_parent", "charter_capital", "shares_outstanding", "ocf", "capex", "fcf",
    "depreciation", "dividends_paid", "ttm_revenue", "ttm_npat_parent", "ttm_ocf", "ttm_ebitda", "gross_margin",
    "operating_margin", "net_margin", "roe", "roa", "current_ratio", "quick_ratio", "debt_to_equity",
    "liabilities_to_equity", "equity_multiplier", "interest_coverage", "ocf_to_net_income", "fcf_to_assets",
    "revenue_growth", "npat_growth", "eps_growth", "book_value_per_share", "nim", "cost_to_income",
    "provision_to_loans", "net_interest_income", "credit_provision", "premium_revenue",
}
RECENT_WINDOW = 20           # five years: what "currently available" means for a status
SERIES_PERIODS = 28            # 7 years of quarters: enough for 5-year charts and TTM math, small enough to store
SCORING_INPUTS = ["roe", "roa", "net_margin", "gross_margin", "operating_margin", "nim", "cost_to_income",
                  "revenue_growth", "npat_growth", "eps_growth", "debt_to_equity", "net_debt_to_ebitda",
                  "interest_coverage", "equity_multiplier", "provision_to_loans", "liabilities_to_equity",
                  "ocf_to_net_income", "fcf_to_assets"]


def _latest_index(engine: Engine, mid: str) -> int | None:
    s = engine.base(mid)
    for i in range(len(s) - 1, -1, -1):
        if s[i] is not None:
            return i
    return None


def _source_chain(mid: str, m, seen: set | None = None) -> list[dict]:
    """Walk a metric's inputs down to provider rows, so a derived number can cite its evidence."""
    seen = seen or set()
    if mid in seen:
        return []
    seen.add(mid)
    spec = METRICS[mid]
    if spec.aliases:
        c = m.chosen.get(mid)
        if not c:
            return []
        periods_with_value = sum(1 for v in m.series.get(mid, []) if v is not None)
        return [{"metric": mid, "report": c["report"], "norm_id": c["norm_id"], "name_vi": c["name_vi"],
                 "name_en": c["name_en"], "mapping": c["method"], "confidence": c["confidence"],
                 "coverage": f"{periods_with_value}/{len(m.periods)} periods"}]
    out: list[dict] = []
    for inp in spec.inputs:
        for src in _source_chain(inp, m, seen):
            if src not in out:
                out.append(src)
    return out


def _confidence(mid: str, m, engine: Engine, depth: int = 0) -> float | None:
    spec = METRICS[mid]
    if spec.aliases:
        c = m.chosen.get(mid)
        return c["confidence"] if c else None
    confs = [c for c in (_confidence(i, m, engine, depth + 1) for i in spec.inputs) if c is not None]
    if not confs:
        return None
    base = min(confs) * 0.98
    latest = _latest_index(engine, mid)
    if latest is not None and mid in engine.estimated and latest in engine.estimated[mid]:
        base *= 0.9
    return round(base, 3)


def _period_status(mid: str, m, engine: Engine, val, industry: str, n: int, na: set[str]) -> str:
    spec = METRICS[mid]
    values = engine.base(mid)
    invalid = val.invalid_periods.get(mid, set())
    est = engine.estimated.get(mid, set())
    letters = []
    for i in range(n):
        v = values[i] if i < len(values) else None
        if not applicable(industry, mid) or mid in na:
            letters.append("N")
        elif v is None:
            letters.append("I" if i in invalid else "X")
        elif i in invalid:
            letters.append("I")
        elif i in est:
            letters.append("E")
        elif spec.aliases:
            letters.append(CODE.get(m.status.get(mid, "MAPPED"), "M"))
        else:
            letters.append("D")
    return "".join(letters)


def _metric_status(mid: str, m, engine: Engine, val, industry: str, letters: str, na: set[str]) -> str:
    spec = METRICS[mid]
    if not applicable(industry, mid) or mid in na:
        return "NOT_APPLICABLE"
    values = engine.base(mid)
    if all(v is None for v in values):
        return "CONFLICTED" if m.status.get(mid) == "CONFLICTED" else "MISSING"
    latest = _latest_index(engine, mid)
    code = letters[latest] if latest is not None and latest < len(letters) else "X"
    base = {"R": "REPORTED", "M": "MAPPED", "D": "DERIVED", "E": "ESTIMATED", "C": "CONFLICTED",
            "I": "INVALID", "X": "MISSING", "N": "NOT_APPLICABLE"}.get(code, "MISSING")
    if spec.aliases and m.status.get(mid) == "CONFLICTED":
        return "CONFLICTED"
    # A line introduced in 2018 is not "partial" today: judge recent coverage, not the whole 15-year history.
    window = values[-RECENT_WINDOW:]
    present = sum(1 for v in window if v is not None)
    if present < len(window) * 0.8 and base in ("REPORTED", "MAPPED", "DERIVED"):
        return "PARTIALLY_AVAILABLE"
    return base


def _metric_record(mid: str, m, engine: Engine, val, industry: str, grid: Grid, with_series: bool,
                   na: set[str]) -> dict:
    spec = METRICS[mid]
    values = engine.base(mid)
    n = len(grid)
    letters = _period_status(mid, m, engine, val, industry, n, na)
    status = _metric_status(mid, m, engine, val, industry, letters, na)
    latest = _latest_index(engine, mid)
    skips = engine.skips.get(mid, {})
    explanations = [skips[i] for i in sorted(skips)[-4:]] if skips else []
    rec = {
        "label": spec.label,
        "unit": spec.unit,
        "kind": spec.kind,
        "statement": spec.statement or "derived",
        "status": status,
        "confidence": _confidence(mid, m, engine),
        "method": (m.chosen[mid]["method"] if mid in m.chosen else "derived"),
        "formula": spec.formula,
        "inputs": list(spec.inputs),
        "latest": None if latest is None else {"period": grid.periods[latest].end,
                                               "value": round(values[latest], 4)},
        "period_status": letters,
        "sources": _source_chain(mid, m),
    }
    if with_series:
        rec["values"] = [None if v is None else round(v, 4) for v in values[-SERIES_PERIODS:]]
    if explanations:
        rec["explanations"] = explanations
    if not with_series:
        rec.pop("period_status", None)          # derivable from `status`; only core metrics keep the full string
        rec.pop("sources", None)
     # why the metric has no value where it has none
    if status in ("MISSING", "NOT_APPLICABLE"):
        rec["reason"] = (("no interest-bearing debt is reported for this company, so this metric has no denominator"
                          if mid in na else "not applicable to this business model")
                         if status == "NOT_APPLICABLE" else _missing_reason(mid, m, spec))
    return rec


def _touches(mid: str, report: str, seen: set | None = None) -> bool:
    """True when a metric (directly or through its inputs) comes from the given statement."""
    seen = seen or set()
    if mid in seen:
        return False
    seen.add(mid)
    spec = METRICS.get(mid)
    if spec is None:
        return False
    if spec.statement == report:
        return True
    return any(_touches(i, report, seen) for i in spec.inputs)


def _missing_reason(mid: str, m, spec) -> str:
    if spec.aliases:
        rejected = [r for r in m.rejected if r["metric"] == mid]
        if rejected:
            return f"no authoritative line found; {len(rejected)} row(s) were seen and rejected"
        return "no line in the provider statements matches this metric for this template"
    return "at least one input is missing for every period"


def analyze_symbol(symbol: str, statements: dict, *, indexes=(), published: dict | None = None,
                   prices: PriceStore | None = None, with_series: bool = True) -> dict:
    """Build the full analysis record for one symbol from its stored statements."""
    m = map_statements(statements, symbol)
    grid = Grid(statements.get("periods") or [])
    flow_series = {k: v for k, v in m.series.items() if METRICS[k].kind != "stock"}
    cumulative = detect_cumulative(grid, flow_series)
    engine = Engine(grid, m.series, m.status, cumulative, {k: v["confidence"] for k, v in m.chosen.items()})

    # materialise every metric once (derived metrics compute lazily on first access)
    for mid in METRICS:
        engine.base(mid)
    val = validate(grid, engine)
    industry, industry_source = classify(symbol, m.family, indexes)

    if published:
        for i, p in enumerate(grid.periods):
            if p.end in published and not p.pub:
                grid.periods[i] = type(p)(p.y, p.q, p.end, published[p.end])

    # A company with no borrowings line has no leverage to evaluate; say so instead of scoring it as "missing".
    no_debt = (all(v is None for v in engine.base("interest_bearing_debt"))
               and any(v is not None for v in engine.base("total_liabilities")))
    na_extra = {"interest_bearing_debt", "net_debt", "debt_to_equity", "net_debt_to_ebitda",
                "interest_coverage"} if no_debt else set()

    metrics = {}
    for mid in METRICS:
        metrics[mid] = _metric_record(mid, m, engine, val, industry, grid, with_series and mid in CORE, na_extra)

    latest = max((i for i in range(len(grid)) if engine.v("total_assets", i) is not None), default=len(grid) - 1)
    # Score from the newest value available in the last four quarters, not from the last quarter alone: the latest
    # filing can be thin (a Q3 with no capex line yet) and that must not read as an incomplete company.
    scoring_values, scoring_periods = {}, {}
    for k in SCORING_INPUTS:
        for i in range(latest, max(-1, latest - 4), -1):
            v = engine.v(k, i)
            if v is not None:
                scoring_values[k] = v
                scoring_periods[k] = grid.periods[i].end
                break
    # Which statements actually carry values in the recent periods? The feed reports the cash-flow statement for Q1
    # only for most symbols, which makes cash-quality metrics structurally unavailable — that is a provider gap, not a
    # company weakness, so the dimension is redistributed instead of scored as zero.
    recent = range(max(0, len(grid) - 8), len(grid))
    stmt_coverage = {}
    for report in ("KQKD", "CDKT", "LCTT", "CSTC"):
        lines = (statements.get("reports") or {}).get(report) or []
        cells = sum(1 for ln in lines for v in (ln.get("v") or []) if v is not None)
        recent_cells = sum(1 for ln in lines for i in recent if i < len(ln.get("v") or []) and ln["v"][i] is not None)
        quarters = {}
        for i in recent:
            if i < len(grid) and any(i < len(ln.get("v") or []) and ln["v"][i] is not None for ln in lines):
                quarters[grid.periods[i].q] = quarters.get(grid.periods[i].q, 0) + 1
        stmt_coverage[report] = {"cells": cells, "cells_last_8_quarters": recent_cells,
                                 "quarters_with_data_last_8": quarters}
    unavailable = {dim for dim, report in (("cash", "LCTT"), ("leverage", "CDKT"), ("profitability", "KQKD"),
                                           ("growth", "KQKD"))
                   if stmt_coverage[report]["cells_last_8_quarters"] == 0}
    score = evaluate(industry, scoring_values, peers=None, as_of=grid.periods[latest].end if len(grid) else None,
                     na=na_extra, unavailable_dims=unavailable)
    score["values"] = {k: {"value": round(v, 4), "period": scoring_periods[k]} for k, v in scoring_values.items()}

    hist = annual_view(engine, grid)
    years = hist["years"]
    trends = {k: trend({r["year"]: r.get(k) for r in hist["rows"]}, years)
              for k in ("net_revenue", "npat_parent", "gross_margin", "net_margin", "roe", "roa",
                        "debt_to_equity", "interest_coverage", "ocf_to_net_income")}
    signals = detect_signals(engine, grid, industry, hist["rows"])
    valuation = (valuation_history(symbol, engine, grid, prices) if prices is not None
                 else {"status": "MISSING", "reason": "price store not provided", "series": []})

    # The provider reports the cash-flow statement for Q1 only for most symbols; say so where it bites.
    lctt_quarters = stmt_coverage["LCTT"]["quarters_with_data_last_8"]
    if len(lctt_quarters) <= 1:
        for mid, rec in metrics.items():
            if _touches(mid, "LCTT") and rec["status"] in ("MISSING", "PARTIALLY_AVAILABLE", "ESTIMATED"):
                rec["reason"] = ("the feed reports the cash-flow statement for one quarter of the year only "
                                 f"({sorted(lctt_quarters) or '—'}), so no four-quarter window can be built")

    status_counts: dict[str, int] = {s: 0 for s in STATUS}
    for rec in metrics.values():
        status_counts[rec["status"]] += 1

    return {
        "symbol": symbol,
        "generated": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "unit": statements.get("unit") or "VND million (ratios as provided)",
        "template": {"family": m.family, "label": {"corporate": "Corporate (general)", "bank": "Bank",
                                                  "securities": "Securities firm", "insurance": "Insurer"}[m.family],
                     "evidence_norm_ids": m.family_evidence},
        "industry": {"id": industry, "label": profile(industry)["label"], "source": industry_source,
                     "focus": profile(industry)["focus"]},
        "basis": ("as returned by the provider; consolidated and separate statements are not distinguished in the feed"
                  " and are not verified"),
        "periods": [{"period_end": p.end, "year": p.y, "quarter": p.q, "published": p.pub} for p in grid.periods],
        "flags": {
            "cumulative_source": cumulative,
            "periods": len(grid),
            "first_period": grid.periods[0].end if len(grid) else None,
            "last_period": grid.periods[-1].end if len(grid) else None,
            "status_counts": status_counts,
            "statement_coverage": stmt_coverage,
            "notes_checked": False,
            "notes_reason": val.notes_reason,
        },
        "metrics": metrics,
        "provenance": {
            "mapping": {k: v for k, v in m.chosen.items()},
            "duplicates": m.duplicates,
            "conflicts": m.conflicts,
            "rejected": m.rejected[:20],
            "unmapped_rows": len(unmapped_lines(statements, m)),
        },
        "validation": {
            "identity": {"ok": sum(1 for x in val.identity if x["status"] == "OK"),
                         "warn": sum(1 for x in val.identity if x["status"] == "WARN"),
                         "invalid": sum(1 for x in val.identity if x["status"] == "INVALID"),
                         "worst": max(val.identity, key=lambda x: x["gap_pct"]) if val.identity else None},
            "warnings": val.warnings[:20],
            "warning_count": len(val.warnings),
            "gross_profit_gap_periods": len(val.gross_profit_gap),
            "notes_checked": val.notes_checked,
        },
        "score": score,
        "history": {"annual": hist, "trends": trends, "signals": signals, "valuation": valuation},
    }


# Metrics that a chart or table actually reads. Everything else keeps its status, formula and latest value but not its
# 60-quarter series: that cuts a record from ~90 KB to ~30 KB without losing any decision the reader can check.
CHART_METRICS = {
    "net_revenue", "gross_profit", "npat_parent", "eps", "total_assets", "equity_parent", "interest_bearing_debt",
    "ocf", "fcf", "gross_margin", "operating_margin", "net_margin", "roe", "roa", "debt_to_equity",
    "interest_coverage", "ocf_to_net_income", "revenue_growth", "npat_growth", "book_value_per_share",
    "current_ratio", "net_debt_to_ebitda", "ttm_revenue", "ttm_npat_parent", "nim",
}


ANNUAL_KEEP = ("net_revenue", "npat_parent", "gross_margin", "net_margin", "roe", "roa", "debt_to_equity",
               "interest_coverage", "ocf_to_net_income", "eps", "book_value_per_share", "ebitda")


def compact_record(rec: dict, chart_metrics: set[str] | None = None, series: int = 20,
                   max_sources: int = 2, reason_chars: int = 120, valuation_points: int = 8) -> dict:
    """Shrink a record for publication without weakening any claim it makes.

    Kept in full: every status, confidence, formula and latest value; the value series of the charted metrics; the
    mapping provenance; the duplicates/conflicts; the score with its coverage and redistribution; validation flags.
    Compressed: periods become a list of end dates (filing dates in a side map), metrics with no value anywhere move to
    `missing` (id -> reason, truncated) or `not_applicable` (ids), annual history keeps the twelve charted series, and
    the valuation history keeps the last eight points. Metric labels for the compressed ids travel once, in the set's
    `index.json`, instead of in every record.
    """
    chart = CHART_METRICS if chart_metrics is None else chart_metrics
    out = {k: v for k, v in rec.items()
           if k not in ("metrics", "provenance", "validation", "history", "periods")}
    periods = rec.get("periods") or []
    out["periods"] = [p["period_end"] for p in periods]
    pubs = {p["period_end"]: p["published"] for p in periods if p.get("published")}
    if pubs:
        out["periods_published"] = pubs

    metrics: dict[str, dict] = {}
    missing: dict[str, str] = {}
    not_applicable: list[str] = []
    for mid, m in rec["metrics"].items():
        status = m.get("status")
        if status == "NOT_APPLICABLE":
            not_applicable.append(mid)
            continue
        if status == "MISSING" and not m.get("latest"):
            missing[mid] = (m.get("reason") or "")[:reason_chars]
            continue
        keep = {k: m[k] for k in ("unit", "status", "confidence", "method", "formula", "latest")
                if m.get(k) is not None}
        if mid in chart:
            keep["label"] = m.get("label")
            if "values" in m:
                keep["values"] = [None if v is None else round(v, 2) for v in m["values"][-series:]]
            if "period_status" in m:
                keep["period_status"] = m["period_status"][-series:]
            if m.get("sources"):
                keep["sources"] = [{**{k: s[k] for k in ("report", "norm_id") if s.get(k) is not None},
                                    **({"name": (s["name_vi"] or "")[:44]} if s.get("name_vi") else {})}
                                   for s in m["sources"][:max_sources]]
        elif m.get("reason"):
            keep["reason"] = m["reason"][:reason_chars]
        metrics[mid] = keep
    out["metrics"] = metrics
    out["missing"] = missing
    out["not_applicable"] = sorted(not_applicable)

    prov = dict(rec.get("provenance") or {})
    prov["mapping"] = {k: {kk: v[kk] for kk in ("report", "norm_id", "method", "confidence") if kk in v}
                       for k, v in (prov.get("mapping") or {}).items()}
    prov["rejected"] = (prov.get("rejected") or [])[:5]
    out["provenance"] = prov

    val = dict(rec.get("validation") or {})
    val["warnings"] = (val.get("warnings") or [])[:5]
    out["validation"] = val

    hist = dict(rec.get("history") or {})
    annual = hist.get("annual")
    if isinstance(annual, dict) and annual.get("rows"):
        hist["annual"] = {**annual, "rows": [{k: r[k] for k in ("year", "partial", *ANNUAL_KEEP) if k in r}
                                             for r in annual["rows"]]}
    valuation = hist.get("valuation")
    if isinstance(valuation, dict) and valuation.get("series"):
        hist["valuation"] = {**valuation, "series": valuation["series"][-valuation_points:]}
    out["history"] = hist
    return out


def write_record(record: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{record['symbol']}.json"
    path.write_text(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
    return path
