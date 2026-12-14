# backend/financials/scoring.py
"""Coverage-aware fundamental scoring.

Two ideas drive everything here:

1. **A missing metric is not a bad metric.** Scores are a weighted average over the metrics that *could* be evaluated,
   with the weights renormalised and the redistribution reported. Nothing is imputed, no missing value becomes zero,
   and no weight is silently moved between metrics.
2. **Enough data or no score.** `coverage` = reliably-evaluated weight / applicable weight. Below `COVERAGE_FLOOR`
   (60%) the result is INSUFFICIENT DATA, with the observed score still shown for transparency — never presented as a
   verdict on the company.

Industry awareness enters twice: metrics that do not describe the business model are removed before the coverage
denominator is built (see `industry.py`), and when an industry has at least `MIN_PEERS` peers with the metric, the
metric is ranked *within its industry* instead of against fixed thresholds. Threshold scores are the fallback and are
documented per metric below.
"""
from __future__ import annotations

from typing import Iterable

from .dictionary import METRICS
from .industry import applicable, profile

COVERAGE_FLOOR = 0.60
MIN_PEERS = 8

# (value, score) breakpoints, linear interpolation, clamped. Direction is built into the order of the points:
# a descending curve is a "lower is better" metric (leverage), an ascending one rewards the metric (margins).
THRESHOLDS: dict[str, list[tuple[float, float]]] = {
    "roe": [(-10, 0), (0, 20), (5, 40), (10, 60), (15, 75), (20, 88), (30, 100)],
    "roa": [(-5, 0), (0, 20), (2, 45), (4, 60), (6, 72), (10, 90), (15, 100)],
    "net_margin": [(-10, 0), (0, 20), (3, 40), (6, 50), (10, 62), (15, 75), (25, 95)],
    "gross_margin": [(0, 0), (5, 25), (10, 40), (20, 60), (30, 75), (45, 90), (60, 100)],
    "operating_margin": [(-10, 0), (0, 25), (5, 45), (10, 60), (15, 75), (25, 95)],
    "nim": [(0, 0), (1, 30), (2, 55), (3, 72), (4, 88), (5, 100)],
    "cost_to_income": [(30, 100), (40, 85), (50, 70), (60, 55), (70, 40), (80, 25), (95, 0)],
    "revenue_growth": [(-30, 0), (-10, 20), (0, 40), (5, 50), (10, 60), (20, 75), (40, 95)],
    "npat_growth": [(-50, 0), (-20, 15), (0, 40), (10, 55), (20, 70), (40, 90), (80, 100)],
    "eps_growth": [(-50, 0), (-20, 15), (0, 40), (10, 55), (20, 70), (40, 90), (80, 100)],
    "debt_to_equity": [(0, 100), (0.5, 90), (1, 75), (1.5, 60), (2, 45), (3, 25), (5, 0)],
    "net_debt_to_ebitda": [(0, 100), (1, 90), (2, 75), (3, 55), (4, 40), (6, 15), (8, 0)],
    "interest_coverage": [(0, 0), (1, 15), (2, 35), (3, 50), (5, 70), (8, 85), (15, 100)],
    "equity_multiplier": [(3, 100), (6, 85), (9, 65), (12, 45), (15, 25), (20, 0)],
    "provision_to_loans": [(0, 100), (0.3, 85), (0.6, 65), (1, 45), (1.5, 25), (2.5, 0)],
    "liabilities_to_equity": [(0.5, 100), (1, 85), (2, 60), (3, 40), (5, 15), (8, 0)],
    "ocf_to_net_income": [(0, 10), (0.5, 35), (0.8, 55), (1, 65), (1.2, 80), (1.5, 92), (2, 100)],
    "fcf_to_assets": [(-5, 0), (0, 35), (2, 55), (5, 75), (8, 90), (12, 100)],
}

DIRECTION = {m: ("lower_better" if pts[0][0] > pts[-1][0] else "higher_better") for m, pts in THRESHOLDS.items()}
LABEL = {m.id: m.label for m in METRICS.values()}


def interp(points: Iterable[tuple[float, float]], x: float) -> float:
    pts = list(points)
    if x <= pts[0][0]:
        return pts[0][1]
    if x >= pts[-1][0]:
        return pts[-1][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0) if x1 != x0 else y0
    return pts[-1][1]


def percentile_score(value: float, peers: list[float], direction: str) -> float:
    """Rank within the industry: 0 = worst peer, 100 = best (ties share the median rank)."""
    if len(peers) < MIN_PEERS:
        raise ValueError("not enough peers")
    below = sum(1 for p in peers if p < value)
    equal = sum(1 for p in peers if p == value)
    rank = (below + 0.5 * equal) / len(peers)
    return (rank if direction == "higher_better" else 1 - rank) * 100


def score(metric: str, value: float, peers: list[float] | None = None) -> tuple[float, str]:
    """Score one metric: industry percentile when the peer group is deep enough, thresholds otherwise."""
    direction = DIRECTION.get(metric, "higher_better")
    if peers and len(peers) >= MIN_PEERS:
        return percentile_score(value, peers, direction), "industry_percentile"
    if metric in THRESHOLDS:
        return interp(THRESHOLDS[metric], value), "threshold"
    return 50.0, "neutral"          # no calibration available: neutral, and the method says so


def evaluate(industry: str, values: dict[str, float | None], peers: dict[str, list[float]] | None = None,
             as_of: str | None = None, na: set[str] | None = None,
             unavailable_dims: set[str] | None = None) -> dict:
    """Score one symbol at one period from its metric values (latest available).

    `na` carries symbol-level exclusions the industry profile cannot know: a company with no interest-bearing debt has
    no debt-to-equity to evaluate, and counting that as "missing data" would tax it for being debt-free.
    """
    prof = profile(industry)
    na = set(na or ())
    unavailable = set(unavailable_dims or ())
    redistributed: list[dict] = []
    peers = peers or {}
    dims_out: dict[str, dict] = {}
    total_w = avail_w = weighted = 0.0
    excluded, missing, unsupported = [], [], []

    for dim, dim_w in prof["dimensions"].items():
        if dim in unavailable:
            # The whole source statement is absent from the feed (e.g. no cash-flow statement at all). Scoring it as
            # "missing metric" would punish the company for the provider's gap, so the dimension is dropped and its
            # weight redistributed over the dimensions that can be evaluated. Recorded, never silent.
            redistributed.append({"dimension": dim, "weight": dim_w,
                                  "reason": "no values in the source statement for the recent periods"})
            continue
        weights = prof["metric_weights"].get(dim, {})
        rows, d_total, d_avail, d_sum = [], 0.0, 0.0, 0.0
        for metric, w in weights.items():
            if w <= 0:
                continue
            if not applicable(industry, metric) or metric in na:
                excluded.append({"metric": metric, "dimension": dim, "reason": "not applicable to this industry"})
                continue
            if metric not in THRESHOLDS:
                unsupported.append({"metric": metric, "dimension": dim, "reason": "no scoring calibration"})
                continue
            d_total += w
            v = values.get(metric)
            if v is None:
                missing.append({"metric": metric, "dimension": dim, "reason": "no reliable value at this period"})
                continue
            s, method = score(metric, v, peers.get(metric))
            rows.append({"metric": metric, "label": LABEL.get(metric, metric), "value": round(v, 3),
                         "score": round(s, 1), "weight": w, "method": method})
            d_avail += w
            d_sum += w * s
        total_w += dim_w * d_total / (d_total or 1) * (d_total or 1)     # keep dimension weight intact below
        avail_w += dim_w * d_avail
        weighted += dim_w * d_sum
        dims_out[dim] = {
            "score": round(d_sum / d_avail, 1) if d_avail else None,
            "coverage": round(d_avail / d_total, 3) if d_total else None,
            "weight": dim_w, "metrics": rows,
        }

    documented = {(e["metric"]) for e in excluded}
    for m in sorted((prof.get("not_applicable") or set()) | na):
        if m not in documented:
            excluded.append({"metric": m, "dimension": None,
                             "reason": "not applicable to this business model (excluded from the coverage denominator)"})

    cov = (avail_w / total_w) if total_w else 0.0
    raw = (weighted / avail_w) if avail_w else None
    status = "OK" if cov >= COVERAGE_FLOOR and raw is not None else "INSUFFICIENT_DATA"
    return {
        "industry": industry,
        "industry_label": prof["label"],
        "as_of": as_of,
        "score": round(raw, 1) if raw is not None else None,
        "status": status,
        "coverage": round(cov, 3),
        "coverage_floor": COVERAGE_FLOOR,
        "dimensions": dims_out,
        "excluded_not_applicable": excluded,
        "missing": missing,
        "unsupported": unsupported,
        "redistribution": (f"{len([m for d in dims_out.values() for m in d['metrics']])} of "
                           f"{len([m for d in dims_out.values() for m in d['metrics']]) + len(missing)} applicable "
                           f"metrics had a value; weights renormalised over the available ones, so missing data "
                           f"neither helps nor hurts the score (coverage {cov * 100:.0f}%)"),
        "method": ("industry-relative percentile for metrics with >= 8 peers, documented thresholds otherwise; "
                   "missing metrics excluded from the average"),
        "dimension_redistribution": redistributed,
    }
