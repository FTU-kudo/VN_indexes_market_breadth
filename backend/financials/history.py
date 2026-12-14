# backend/financials/history.py
"""Historical analysis: annual trends, deterioration/recovery signals, valuation multiples through time.

Rules that keep this honest:

* **No look-ahead.** Every value used for a period is the value *of* that period, and the valuation multiple at a
  quarter end uses the TTM known one publication cycle earlier (`lag=1` quarter): the price at 31 March cannot know
  the Q1 report that was published in April. The lag is recorded in the output.
* **Trends need points.** A slope is only reported with at least three usable years; two points are a line through
  noise, and the trend table says "insufficient" instead of inventing a direction.
* **Signals cite their evidence.** Each signal carries the period, the metric values behind it and a plain-language
  interpretation. They are observations, not investment advice, and never fire on missing data.
* **Valuation needs a price.** When no price series exists for the symbol the block is `MISSING` with the reason;
  nothing is estimated from a sector average.
"""
from __future__ import annotations

import json
from bisect import bisect_right
from datetime import date
from pathlib import Path

from .derive import Engine
from .periods import Grid, annual, add_quarters

TREND_YEARS = 6
PRICE_UNIT = 1000.0            # the price store quotes thousands of VND (see valuation.METHOD)

# How a metric becomes a fiscal-year figure. Summing four quarterly *ratios* is meaningless (it produced a 162% "annual
# ROE" for HPG in 2021 in the first draft), so ratios are recomputed from annual components and point-in-time metrics
# take the year-end balance. `growth` compares two fiscal years of the same series.
ANNUAL_RECIPES: dict[str, tuple] = {
    "gross_margin": ("ratio", "gross_profit", "net_revenue", 100),
    "operating_margin": ("ratio", "ebit", "net_revenue", 100),
    "net_margin": ("ratio", "npat_parent", "net_revenue", 100),
    "roe": ("ratio", "npat_parent", "equity_parent", 100),
    "roa": ("ratio", "npat_total", "total_assets", 100),
    "ocf_to_net_income": ("ratio", "ocf", "npat_total", 1),
    "interest_coverage": ("ratio", "ebit", "interest_expense", 1),
    "debt_to_equity": ("ratio", "interest_bearing_debt", "equity_parent", 1),
    "revenue_growth": ("growth", "net_revenue"),
}


def _series_annual(engine: Engine, grid: Grid, metric: str) -> dict[int, float | None]:
    recipe = ANNUAL_RECIPES.get(metric)
    if recipe is None:
        kind = "stock" if metric in engine.stocks else "flow"
        return annual(grid, engine.base(metric), kind)
    if recipe[0] == "growth":
        base = annual(grid, engine.base(recipe[1]), "flow")
        years = sorted(base)
        return {y: (None if (base.get(y) is None or not base.get(y - 1) or base.get(y - 1) <= 0)
                    else (base[y] / base[y - 1] - 1) * 100) for y in years}
    _, num, den, scale = recipe
    n = annual(grid, engine.base(num), "flow" if num in engine.flows else "stock")
    d = annual(grid, engine.base(den), "flow" if den in engine.flows else "stock")
    return {y: (None if (n.get(y) is None or not d.get(y) or d.get(y) <= 0) else n[y] / d[y] * scale)
            for y in sorted(set(n) | set(d))}


def annual_view(engine: Engine, grid: Grid, years: int = TREND_YEARS) -> dict:
    metrics = ["net_revenue", "gross_profit", "npat_parent", "npat_total", "ocf", "fcf", "total_assets",
               "equity_parent", "interest_bearing_debt", "ebit", "ebitda", "gross_margin", "operating_margin",
               "net_margin", "roe", "roa", "debt_to_equity", "interest_coverage", "ocf_to_net_income",
               "revenue_growth", "eps", "book_value_per_share"]
    table: dict[str, dict[int, float | None]] = {}
    for m in metrics:
        table[m] = _series_annual(engine, grid, m)
    all_years = sorted({y for s in table.values() for y, v in s.items() if v is not None})
    keep = all_years[-years:]
    rows = []
    for y in keep:
        quarters = sum(1 for p in grid.periods if p.y == y and any(
            engine.base(m)[grid.index[p.key]] is not None for m in ("total_assets", "net_revenue", "npat_parent")))
        row = {"year": y, "partial": quarters < 4}
        for m in metrics:
            v = table[m].get(y)
            row[m] = None if v is None else round(v, 3)
        rows.append(row)
    return {"years": keep, "rows": rows}


def trend(series: dict[int, float | None], years: list[int] | None = None) -> dict:
    pts = [(y, series[y]) for y in sorted(series) if series.get(y) is not None and (years is None or y in years)]
    if len(pts) < 3:
        return {"points": len(pts), "direction": "insufficient", "slope_per_year": None,
                "first": pts[0][1] if pts else None, "last": pts[-1][1] if pts else None}
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    den = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den if den else 0.0
    scale = abs(my) if abs(my) > 1e-9 else 1.0
    norm = slope / scale
    direction = "improving" if norm > 0.03 else ("deteriorating" if norm < -0.03 else "stable")
    return {"points": n, "slope_per_year": round(slope, 4), "direction": direction,
            "first": ys[0], "last": ys[-1], "change_pct": round((ys[-1] / ys[0] - 1) * 100, 2) if ys[0] else None}


def _v(engine: Engine, metric: str, i: int) -> float | None:
    s = engine.base(metric)
    return s[i] if i < len(s) else None


def detect_signals(engine: Engine, grid: Grid, industry: str, annual_rows: list[dict]) -> list[dict]:
    """Rule-based deterioration / recovery signals on the latest period, each with its evidence."""
    out: list[dict] = []
    n = len(grid)
    i = n - 1
    end = grid.periods[i].end

    def add(code: str, severity: str, message: str, evidence: dict) -> None:
        out.append({"code": code, "severity": severity, "period": end, "message": message, "evidence": evidence})

    npat = _v(engine, "npat_parent", i)
    if npat is not None and npat < 0:
        add("loss_making", "alert", "the company reported a loss in the latest period", {"npat_parent": round(npat, 1)})

    growth = _v(engine, "revenue_growth", i)
    prev_growth = _v(engine, "revenue_growth", i - 1) if i >= 1 else None
    profit_growth = _v(engine, "npat_growth", i)
    divergence = (growth is not None and profit_growth is not None and growth < -10 and profit_growth > 10)
    if divergence:
        add("revenue_profit_divergence", "data_quality",
            "revenue fell more than 10% while profit rose: check for a revenue definition change or restatement "
            "before reading this as a demand problem",
            {"revenue_growth": round(growth, 2), "npat_growth": round(profit_growth, 2)})
    elif growth is not None and growth < -10 and prev_growth is not None and prev_growth < 0:
        add("revenue_contraction", "alert", "revenue has fallen two periods in a row (year on year)",
            {"revenue_growth": round(growth, 2), "previous": round(prev_growth, 2)})

    gm, gm_prev = _v(engine, "gross_margin", i), _v(engine, "gross_margin", i - 4) if i >= 4 else None
    if gm is not None and gm_prev is not None and gm - gm_prev < -3:
        add("margin_compression", "warning", "gross margin is down more than 3 percentage points year on year",
            {"gross_margin": round(gm, 2), "year_ago": round(gm_prev, 2)})

    de, de_prev = _v(engine, "debt_to_equity", i), _v(engine, "debt_to_equity", i - 4) if i >= 4 else None
    if de is not None and de_prev is not None and de_prev > 0 and de / de_prev > 1.3:
        add("leverage_rising", "warning", "interest-bearing debt to equity has risen more than 30% year on year",
            {"debt_to_equity": round(de, 3), "year_ago": round(de_prev, 3)})

    icr = _v(engine, "interest_coverage", i)
    if icr is not None and icr < 2 and (de or 0) > 1:
        add("coverage_stress", "alert", "EBIT covers interest less than twice while leverage is above 1x",
            {"interest_coverage": round(icr, 2), "debt_to_equity": round(de, 3) if de else None})

    ocf_ni = _v(engine, "ocf_to_net_income", i)
    if ocf_ni is not None and ocf_ni < 0.5 and (npat or 0) > 0:
        add("weak_cash_conversion", "warning", "operating cash flow is below half of reported profit",
            {"ocf_to_net_income": round(ocf_ni, 3)})

    # recovery: profit growth turned positive after a decline, or margin rebuilt after two down years
    npat_g, npat_g_prev = _v(engine, "npat_growth", i), _v(engine, "npat_growth", i - 1) if i >= 1 else None
    if npat_g is not None and npat_g > 20 and npat_g_prev is not None and npat_g_prev < 0:
        add("profit_recovery", "info", "profit growth turned positive after a decline",
            {"npat_growth": round(npat_g, 2), "previous": round(npat_g_prev, 2)})
    if gm is not None and gm_prev is not None and gm - gm_prev > 3 and len(annual_rows) >= 3:
        prior = [r.get("gross_margin") for r in annual_rows[-3:-1]]
        if all(p is not None and p < gm for p in prior):
            add("margin_recovery", "info", "gross margin is rebuilding after weaker years",
                {"gross_margin": round(gm, 2), "year_ago": round(gm_prev, 2)})

    for sig in out:
        sig["industry"] = industry
    return out


# ---------------------------------------------------------------------------- valuation through time
class PriceStore:
    """Daily closes from data/prices/stocks/<SYM>/<YEAR>.json, quoted in thousands of VND."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.cache: dict[tuple[str, int], tuple[list[str], list[float]]] = {}

    def _year(self, symbol: str, year: int) -> tuple[list[str], list[float]]:
        key = (symbol, year)
        if key in self.cache:
            return self.cache[key]
        path = self.root / "stocks" / symbol / f"{year}.json"
        if not path.exists():
            self.cache[key] = ([], [])
            return self.cache[key]
        try:
            j = json.loads(path.read_text())
            dates, closes = list(j.get("d") or []), [float(x) for x in (j.get("c") or [])]
        except (OSError, ValueError, TypeError):
            dates, closes = [], []
        self.cache[key] = (dates, closes)
        return dates, closes

    def close_on(self, symbol: str, day: str | date) -> float | None:
        d = day if isinstance(day, str) else day.isoformat()
        year = int(d[:4])
        for y in (year, year - 1):        # a holiday-heavy start of January can fall back into December
            dates, closes = self._year(symbol, y)
            if not dates:
                continue
            k = bisect_right(dates, d) - 1
            if k >= 0 and k < len(closes):
                return closes[k]
        return None


def valuation_history(symbol: str, engine: Engine, grid: Grid, prices: PriceStore, lag: int = 1,
                      years: int = 5) -> dict:
    """P/E and P/B at quarter ends, using the TTM published one quarter earlier (no look-ahead)."""
    n = len(grid)
    start = max(0, n - 4 * years)
    rows = []
    for i in range(start, n):
        q = grid.periods[i]
        price = prices.close_on(symbol, q.end)
        if price is None:
            continue
        px = price * PRICE_UNIT
        shares = _v(engine, "shares_outstanding", i)
        equity = _v(engine, "equity_parent", i)
        j = grid.at(*add_quarters(q.y, q.q, -lag))
        ttm_ni = _v(engine, "ttm_npat_parent", j) if j is not None else None
        cap = px * shares / 1_000_000 if shares else None      # VND -> VND million, like the statements
        pe = cap / ttm_ni if (cap and ttm_ni and ttm_ni > 0) else None
        pb = cap / equity if (cap and equity and equity > 0) else None
        rows.append({"period": q.end, "price": round(px, 1), "pe": None if pe is None else round(pe, 2),
                     "pb": None if pb is None else round(pb, 2), "ttm_basis": ("quarter " + grid.periods[j].label)
                     if j is not None else None})
    if not rows:
        return {"status": "MISSING", "reason": "no price series for this symbol in data/prices", "series": []}

    def pct(metric: str, current: float | None) -> float | None:
        vals = [r[metric] for r in rows if r[metric] is not None]
        if current is None or len(vals) < 8:
            return None
        return round(sum(1 for v in vals if v < current) / len(vals) * 100, 1)

    last_pe = next((r["pe"] for r in reversed(rows) if r["pe"] is not None), None)
    last_pb = next((r["pb"] for r in reversed(rows) if r["pb"] is not None), None)
    return {
        "status": "REPORTED",
        "lag_quarters": lag,
        "note": ("the multiple at a quarter end uses the TTM known one quarter earlier, so it is observable on that "
                 "date; earnings are not restated for splits (no corporate-action data from the provider)"),
        "latest": {"period": rows[-1]["period"], "pe": last_pe, "pb": last_pb},
        "percentile_5y": {"pe": pct("pe", last_pe), "pb": pct("pb", last_pb)},
        "series": rows,
    }
