# backend/financials/derive.py
"""The calculation engine: derived metrics from mapped ones, with every refusal recorded.

Design rules (they matter more than the formulas):

* A derived metric exists only when **all** of its inputs exist for that period, and only when the result is
  economically meaningful. Dividing by zero, by a negative revenue, or by a non-positive equity is refused — the
  period stays empty and the reason is stored. A missing input is never treated as zero.
* Inputs are single-quarter values (see `periods.discrete`); ratios that need a trailing year use the TTM of those
  quarters, and ROE/ROA divide by the *average* of the balance now and four quarters ago. Using the closing balance
  alone would flatter a company that raised capital during the year, so when the opening balance is missing we fall
  back to the closing one and mark the metric ESTIMATED instead of pretending it is standard.
* Confidence is the weakest input's confidence (times 0.98, and 0.9 when a fallback was used): one unvalidated input
  cannot produce a validated output.
* Sign conventions: capex is an outflow in the provider's data (negative) or a positive "payments for" figure,
  depending on the template, so FCF subtracts the absolute value. `interest_coverage` needs a positive interest
  expense, otherwise it is not applicable (an interest *income* line is not a coverage denominator).
* Growth from a non-positive base is undefined, not "+300%": comparing losses produces nonsense. Those periods are
  refused with reason `base<=0`; the raw values remain available so the UI can say "back to profit".
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .dictionary import METRICS
from .periods import Grid, discrete

INF = float("inf")
STALE_TTM_MAX = 4          # a TTM window may be at most a year old before we refuse to call it "current"


@dataclass
class Derived:
    values: dict[str, list[float | None]] = field(default_factory=dict)
    status: dict[str, str] = field(default_factory=dict)
    skips: dict[str, dict[int, str]] = field(default_factory=dict)     # metric -> period index -> reason
    estimated: dict[str, set[int]] = field(default_factory=dict)       # metric -> periods that used a fallback


def _is_ttm(metric_id: str, formula: str | None) -> bool:
    return bool(formula and formula.startswith("sum(last 4 quarters"))


def _is_avg(metric_id: str, formula: str | None) -> bool:
    return bool(formula and formula.startswith("mean("))


def _ok(x: float | None) -> bool:
    return x is not None and not (isinstance(x, float) and (math.isnan(x) or math.isinf(x)))


class Engine:
    """Evaluates every derived metric for one symbol, lazily and with cycle protection."""

    def __init__(self, grid: Grid, mapped: dict[str, list[float | None]], status: dict[str, str], cumulative: bool,
                 confidence: dict[str, float] | None = None):
        self.grid = grid
        self.mapped = mapped
        self.map_status = status
        self.cumulative = cumulative
        self.confidence = confidence or {}
        self.stock_metrics = {m.id for m in METRICS.values() if m.kind == "stock"}
        self.flows = {mid: discrete(grid, vals, cumulative)
                      for mid, vals in mapped.items() if mid not in self.stock_metrics}
        self.stocks = {mid: list(vals) for mid, vals in mapped.items() if mid in self.stock_metrics}
        self.cache: dict[str, list[float | None]] = {}
        self.skips: dict[str, dict[int, str]] = {}
        self.estimated: dict[str, set[int]] = {}
        self._busy: set[str] = set()

    # ------------------------------------------------------------------ series access
    def base(self, metric_id: str) -> list[float | None]:
        """Single-quarter (flows) or period-end (stocks) series, already discrete."""
        if metric_id in self.cache:
            return self.cache[metric_id]
        if metric_id in self.mapped:
            return self.flows.get(metric_id) or self.stocks.get(metric_id) or [None] * len(self.grid)
        spec = METRICS.get(metric_id)
        if spec is None:
            return [None] * len(self.grid)
        self._busy.add(metric_id)
        try:
            series = self._evaluate(spec)
        finally:
            self._busy.discard(metric_id)
        self.cache[metric_id] = series
        return series

    def ttm(self, metric_id: str) -> list[float | None]:
        from .periods import ttm as _ttm
        return _ttm(self.grid, self.base(metric_id))

    def skip(self, metric_id: str, i: int, reason: str) -> None:
        self.skips.setdefault(metric_id, {})[i] = reason

    def mark_estimated(self, metric_id: str, i: int) -> None:
        self.estimated.setdefault(metric_id, set()).add(i)

    # ------------------------------------------------------------------ evaluation
    def _evaluate(self, spec) -> list[float | None]:
        mid, formula = spec.id, spec.formula or ""
        n = len(self.grid)
        out: list[float | None] = [None] * n
        if _is_ttm(mid, formula):
            src = spec.inputs[0] if spec.inputs else mid[4:]
            strict = self.ttm(src)
            vals = list(strict)
            if any(v is not None for v in vals):
                # The newest quarters often lack a full window (a provider that reports cash flow only at year end, or a
                # quarter not filed yet). Reuse the most recent complete window, at most a year old, and say so.
                for i in range(n):
                    if vals[i] is not None:
                        continue
                    for back in range(1, STALE_TTM_MAX + 1):
                        j = self.grid.at(*__import__("backend.financials.periods",
                                                     fromlist=["add_quarters"]).add_quarters(
                            self.grid.periods[i].y, self.grid.periods[i].q, -back))
                        if j is not None and j < len(strict) and strict[j] is not None:
                            vals[i] = strict[j]
                            self.mark_estimated(mid, i)
                            self.skip(mid, i, f"TTM window ends {self.grid.periods[j].end}: four consecutive quarters "
                                              f"are not available for this period (ESTIMATED)")
                            break
                    else:
                        self.skip(mid, i, f"fewer than 4 consecutive quarters of {src}")
                return vals
            for i in range(n):
                self.skip(mid, i, f"fewer than 4 consecutive quarters of {src}")
            return vals
        if _is_avg(mid, formula):
            src = spec.inputs[0] if spec.inputs else ""
            base = self.base(src)
            for i in range(n):
                out[i], used_fallback = self._avg(i, base)
                if used_fallback:
                    self.mark_estimated(mid, i)
                    self.skip(mid, i, f"opening {src} unavailable: closing balance used (ESTIMATED)")
            return out
        fn = DERIVERS.get(mid)
        if fn is None:
            for i in range(n):
                self.skip(mid, i, "no deriver registered")
            return out
        for i in range(n):
            val = fn(self, i)
            out[i] = val
        return out

    def _avg(self, i: int, base: list[float | None]) -> tuple[float | None, bool]:
        now = base[i] if i < len(base) else None
        j = self.grid.at(*__import__("backend.financials.periods", fromlist=["add_quarters"])
                         .add_quarters(self.grid.periods[i].y, self.grid.periods[i].q, -4))
        then = base[j] if j is not None and j < len(base) else None
        if now is None:
            return None, False
        if then is None:
            return now, True
        return (now + then) / 2, False

    # ------------------------------------------------------------------ helpers used by derivers
    def v(self, metric_id: str, i: int) -> float | None:
        s = self.base(metric_id)
        return s[i] if i < len(s) else None

    def ratio(self, mid: str, i: int, num: str, den: str, scale: float = 1.0, positive_den: bool = True,
              why: str | None = None) -> float | None:
        a = self.v(num, i)
        b = self.v(den, i)
        if not _ok(a) or not _ok(b):
            self.skip(mid, i, f"missing {num if not _ok(a) else den}")
            return None
        if b == 0 or (positive_den and b < 0):
            self.skip(mid, i, why or f"{den} <= 0")
            return None
        val = a / b * scale
        if not _ok(val):
            self.skip(mid, i, "non-finite result")
            return None
        if any(i in self.estimated.get(src, set()) for src in (num, den)):
            self.mark_estimated(mid, i)          # a ratio over a stale TTM is not a reported figure either
        return val


def _div(a: float | None, b: float | None) -> float | None:
    if not _ok(a) or not _ok(b) or b == 0:
        return None
    return a / b


DERIVERS = {}
def deriver(mid: str):
    def deco(fn):
        DERIVERS[mid] = fn
        return fn
    return deco


# ---------------------------------------------------------------------- identities / totals
@deriver("npat_total_from_parent")
def _npat_total(e: Engine, i: int):
    a, b = e.v("npat_parent", i), e.v("minority_income", i)
    if _ok(a) and _ok(b):
        return a + b
    e.skip("npat_total_from_parent", i, "needs both parent profit and minority interest")
    return None


@deriver("npat_total")
def _npat_alias(e: Engine, i: int):
    a = e.v("npat", i)
    if _ok(a):
        return a
    b = e.v("npat_total_from_parent", i)
    if _ok(b):
        e.skip("npat_total", i, "provider total missing: parent + minority reconstructed")
        return b
    e.skip("npat_total", i, "missing net profit")
    return None


@deriver("equity_parent")
def _equity_parent(e: Engine, i: int):
    total = e.v("equity_total", i)
    minority = e.v("minority_interest_bs", i)
    if not _ok(total):
        e.skip("equity_parent", i, "missing total equity")
        return None
    if not _ok(minority):
        e.skip("equity_parent", i, "no non-controlling interest line: total equity used as parent equity")
        e.mark_estimated("equity_parent", i)
        return total
    return total - minority


@deriver("interest_bearing_debt")
def _debt(e: Engine, i: int):
    a, b = e.v("short_term_debt", i), e.v("long_term_debt", i)
    if _ok(a) and _ok(b):
        return a + b
    if _ok(a) or _ok(b):
        e.skip("interest_bearing_debt", i, "only one of short/long-term borrowings reported")
        e.mark_estimated("interest_bearing_debt", i)
        return a if _ok(a) else b
    e.skip("interest_bearing_debt", i, "no interest-bearing borrowings line")
    return None


@deriver("net_debt")
def _net_debt(e: Engine, i: int):
    d, c = e.v("interest_bearing_debt", i), e.v("cash", i)
    if _ok(d) and _ok(c):
        return d - c
    e.skip("net_debt", i, "needs both debt and cash")
    return None


@deriver("ebit")
def _ebit(e: Engine, i: int):
    pbt, interest = e.v("pbt", i), e.v("interest_expense", i)
    if _ok(pbt) and _ok(interest):
        return pbt + interest
    # Without an interest line, PBT is a defensible EBIT only when there is no debt to pay interest on. With debt in
    # the balance sheet a missing interest line means the proxy would overstate EBIT, so we refuse instead.
    debt = e.v("interest_bearing_debt", i)
    if _ok(pbt) and (debt is None or debt <= 0):
        e.skip("ebit", i, "no interest expense and no borrowings: EBIT approximated by profit before tax (ESTIMATED)")
        e.mark_estimated("ebit", i)
        return pbt
    e.skip("ebit", i, "missing interest expense while the company carries debt: EBIT not approximated")
    return None


@deriver("ebitda")
def _ebitda(e: Engine, i: int):
    ebit, dep = e.v("ebit", i), e.v("depreciation", i)
    if _ok(ebit) and _ok(dep):
        return ebit + dep
    e.skip("ebitda", i, "needs EBIT and depreciation (depreciation comes from the cash-flow statement)")
    return None


@deriver("working_capital")
def _wc(e: Engine, i: int):
    a, b = e.v("current_assets", i), e.v("current_liabilities", i)
    if _ok(a) and _ok(b):
        return a - b
    e.skip("working_capital", i, "needs current assets and current liabilities")
    return None


@deriver("fcf")
def _fcf(e: Engine, i: int):
    ocf, capex = e.v("ocf", i), e.v("capex", i)
    if not _ok(ocf):
        e.skip("fcf", i, "missing operating cash flow")
        return None
    if not _ok(capex):
        e.skip("fcf", i, "no capital expenditure line: FCF equals OCF (ESTIMATED)")
        e.mark_estimated("fcf", i)
        return ocf
    return ocf - abs(capex)          # capex is a negative outflow in some templates, positive in others


@deriver("fcf_to_assets")
def _fcf_assets(e: Engine, i: int):
    return e.ratio("fcf_to_assets", i, "ttm_fcf", "avg_total_assets", 100, why="average assets <= 0")


@deriver("shares_outstanding")
def _shares(e: Engine, i: int):
    cap = e.v("charter_capital", i)
    if not _ok(cap) or cap <= 0:
        e.skip("shares_outstanding", i, "no positive contributed capital")
        return None
    e.mark_estimated("shares_outstanding", i)
    e.skip("shares_outstanding", i, "derived from contributed capital / 10,000 VND par value (ESTIMATED)")
    return cap * 1_000_000 / 10_000          # VND million -> shares


@deriver("tax_expense")
def _tax(e: Engine, i: int):
    a, b = e.v("tax_expense_current", i), e.v("tax_expense_deferred", i)
    if _ok(a) and _ok(b):
        return a + b
    if _ok(a):
        e.skip("tax_expense", i, "deferred tax not reported: current tax used")
        return a
    e.skip("tax_expense", i, "no tax line")
    return None


@deriver("bank_operating_income")
def _bank_income(e: Engine, i: int):
    e.skip("bank_operating_income", i, "the bank template does not expose total operating income as one line")
    return None


# ---------------------------------------------------------------------- ratios (with refusal rules)
@deriver("gross_margin")
def _gross_margin(e: Engine, i: int):
    return e.ratio("gross_margin", i, "gross_profit", "net_revenue", 100, why="net revenue <= 0")


@deriver("operating_margin")
def _op_margin(e: Engine, i: int):
    return e.ratio("operating_margin", i, "ebit", "net_revenue", 100, why="net revenue <= 0")


@deriver("net_margin")
def _net_margin(e: Engine, i: int):
    return e.ratio("net_margin", i, "npat_parent", "net_revenue", 100, why="net revenue <= 0")


@deriver("roa")
def _roa(e: Engine, i: int):
    return e.ratio("roa", i, "ttm_npat_total", "avg_total_assets", 100, why="average total assets <= 0")


@deriver("roe")
def _roe(e: Engine, i: int):
    return e.ratio("roe", i, "ttm_npat_parent", "avg_equity_parent", 100, why="average equity <= 0")


@deriver("current_ratio")
def _current(e: Engine, i: int):
    return e.ratio("current_ratio", i, "current_assets", "current_liabilities", 1, why="current liabilities <= 0")


@deriver("quick_ratio")
def _quick(e: Engine, i: int):
    ca, inv, cl = e.v("current_assets", i), e.v("inventory", i), e.v("current_liabilities", i)
    if not (_ok(ca) and _ok(cl)):
        e.skip("quick_ratio", i, "needs current assets and current liabilities")
        return None
    if not _ok(inv):
        e.skip("quick_ratio", i, "no inventory line: quick ratio equals current ratio (ESTIMATED)")
        e.mark_estimated("quick_ratio", i)
        return None if cl <= 0 else ca / cl
    return None if cl <= 0 else (ca - inv) / cl


@deriver("debt_to_equity")
def _d2e(e: Engine, i: int):
    return e.ratio("debt_to_equity", i, "interest_bearing_debt", "equity_parent", 1, why="equity <= 0")


@deriver("equity_multiplier")
def _em(e: Engine, i: int):
    return e.ratio("equity_multiplier", i, "total_assets", "equity_total", 1, why="equity <= 0")


@deriver("liabilities_to_equity")
def _l2e(e: Engine, i: int):
    return e.ratio("liabilities_to_equity", i, "total_liabilities", "equity_total", 1, why="equity <= 0")


@deriver("interest_coverage")
def _icr(e: Engine, i: int):
    num, den = e.v("ebit", i), e.v("interest_expense", i)
    if not _ok(den) or den <= 0:
        e.skip("interest_coverage", i, "no positive interest expense: not applicable")
        return None
    if not _ok(num):
        e.skip("interest_coverage", i, "missing EBIT")
        return None
    return num / den


@deriver("net_debt_to_ebitda")
def _nd2e(e: Engine, i: int):
    return e.ratio("net_debt_to_ebitda", i, "net_debt", "ttm_ebitda", 1, why="TTM EBITDA <= 0")


@deriver("ocf_to_net_income")
def _ocf_ni(e: Engine, i: int):
    num, den = e.v("ttm_ocf", i), e.v("ttm_npat_total", i)
    if not _ok(den):
        e.skip("ocf_to_net_income", i, "missing TTM net income")
        return None
    if den <= 0:
        e.skip("ocf_to_net_income", i, "net income <= 0: the ratio is not interpretable, cash conversion is not 'bad'")
        return None
    if not _ok(num):
        e.skip("ocf_to_net_income", i, "missing TTM operating cash flow")
        return None
    return num / den


@deriver("asset_turnover")
def _turn(e: Engine, i: int):
    return e.ratio("asset_turnover", i, "ttm_revenue", "avg_total_assets", 1, why="average total assets <= 0")


@deriver("inventory_turnover")
def _inv_turn(e: Engine, i: int):
    return e.ratio("inventory_turnover", i, "ttm_cogs", "avg_inventory", 1, why="average inventory <= 0")


@deriver("receivables_turnover")
def _rec_turn(e: Engine, i: int):
    return e.ratio("receivables_turnover", i, "ttm_revenue", "avg_receivables", 1, why="average receivables <= 0")


@deriver("dso")
def _dso(e: Engine, i: int):
    return e.ratio("dso", i, "avg_receivables", "ttm_revenue", 365, why="TTM revenue <= 0")


@deriver("dio")
def _dio(e: Engine, i: int):
    return e.ratio("dio", i, "avg_inventory", "ttm_cogs", 365, why="TTM cost of goods sold <= 0")


@deriver("dpo")
def _dpo(e: Engine, i: int):
    return e.ratio("dpo", i, "avg_payables", "ttm_cogs", 365, why="TTM cost of goods sold <= 0")


@deriver("cash_conversion_cycle")
def _ccc(e: Engine, i: int):
    parts = [e.v("dso", i), e.v("dio", i), e.v("dpo", i)]
    if any(p is None for p in parts):
        e.skip("cash_conversion_cycle", i, "needs days sales, inventory and payables outstanding")
        return None
    return parts[0] + parts[1] - parts[2]


@deriver("book_value_per_share")
def _bvps(e: Engine, i: int):
    # equity is stored in VND million, the share count is a number of shares -> scale back to VND per share
    return e.ratio("book_value_per_share", i, "equity_parent", "shares_outstanding", 1_000_000,
                   why="no share count")


@deriver("payout_ratio")
def _payout(e: Engine, i: int):
    paid, ni = e.v("dividends_paid", i), e.v("ttm_npat_parent", i)
    if not _ok(paid):
        e.skip("payout_ratio", i, "no dividend line")
        return None
    if not _ok(ni) or ni <= 0:
        e.skip("payout_ratio", i, "TTM profit <= 0: payout ratio not meaningful")
        return None
    return abs(paid) / ni * 100


@deriver("nim")
def _nim(e: Engine, i: int):
    return e.ratio("nim", i, "ttm_net_interest_income", "avg_total_assets", 100, why="average assets <= 0")


@deriver("cost_to_income")
def _cti(e: Engine, i: int):
    return e.ratio("cost_to_income", i, "ttm_operating_expenses", "ttm_operating_income_bank", 100,
                   why="total operating income unavailable")


@deriver("provision_to_loans")
def _p2l(e: Engine, i: int):
    return e.ratio("provision_to_loans", i, "ttm_credit_provision", "customer_loans", 100, why="no loan book")


def _growth(e: Engine, mid: str, src: str, i: int) -> float | None:
    cur = e.v(src, i)
    j = e.grid.year_ago(i)
    prev = e.v(src, j) if j is not None else None
    if not _ok(cur) or not _ok(prev):
        e.skip(mid, i, f"missing {src} for the comparable quarter")
        return None
    if prev <= 0:
        e.skip(mid, i, f"base period {src} <= 0: growth undefined (turnaround)")
        return None
    return (cur / prev - 1) * 100


@deriver("revenue_growth")
def _rev_g(e: Engine, i: int):
    return _growth(e, "revenue_growth", "net_revenue", i)


@deriver("npat_growth")
def _npat_g(e: Engine, i: int):
    return _growth(e, "npat_growth", "npat_parent", i)


@deriver("eps_growth")
def _eps_g(e: Engine, i: int):
    return _growth(e, "eps_growth", "eps", i)
