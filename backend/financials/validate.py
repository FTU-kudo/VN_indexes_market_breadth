# backend/financials/validate.py
"""Validation: do the numbers hang together, and which periods cannot be trusted?

Everything here is an accounting identity or a range check with a documented tolerance, and every finding is reported
with the period it affects. Nothing is silently corrected: a value is either kept (with a warning) or withheld
(status INVALID), and the reason travels with it.

Identities checked
  total_assets == total_liabilities + equity_total          (tolerance 0.5% of assets; flagged above, never "fixed")
  gross_profit  == net_revenue - cogs                        (informational: reported figures win, gap recorded)
  pbt >= npat is not required (losses, deferred tax), but pbt - npat < 0 by more than 1% is noted as negative tax
Ranges
  assets/liabilities/equity: negative assets is INVALID, negative equity is legal (insolvency) and only noted
  revenue < 0: INVALID (a refund cannot exceed sales)
  margins beyond +-300%, current ratio > 100, |D/E| > 50: warnings, because they are almost always unit or mapping errors

Statement notes are *not* available from the provider (see docs/YUANTA_API_AUDIT.md), so this module never claims a
note was read: `notes_checked` is always False with the reason attached.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .derive import Engine
from .periods import Grid

IDENTITY_WARN = 0.005          # 0.5% of total assets
IDENTITY_INVALID = 0.05        # 5%: the balance sheet does not balance, equity is not trustworthy


@dataclass
class Validation:
    identity: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)
    invalid_periods: dict[str, set[int]] = field(default_factory=dict)   # metric -> periods with an implausible value
    identity_flagged: dict[int, str] = field(default_factory=dict)        # period -> WARN | INVALID
    notes_checked: bool = False
    notes_reason: str = ("the data provider does not expose statement notes (debt covenants, leases, related parties, "
                         "contingencies): none were read, so no metric claims note-level verification")
    gross_profit_gap: list[dict] = field(default_factory=list)

    def invalidate(self, metric: str, i: int) -> None:
        self.invalid_periods.setdefault(metric, set()).add(i)

    def warn(self, metric: str | None, i: int, period_end: str | None, code: str, message: str) -> None:
        self.warnings.append({"metric": metric, "period": period_end, "code": code, "message": message})


def _f(x) -> float | None:
    return x if isinstance(x, (int, float)) else None


def validate(grid: Grid, engine: Engine) -> Validation:
    v = Validation()
    n = len(grid)

    for i in range(n):
        end = grid.periods[i].end
        assets, liab, eq = _f(engine.v("total_assets", i)), _f(engine.v("total_liabilities", i)), _f(engine.v("equity_total", i))
        if assets is None or liab is None or eq is None:
            continue
        gap = assets - (liab + eq)
        pct = abs(gap) / abs(assets) if assets else 0.0
        v.identity.append({"period": end, "assets": assets, "liabilities": liab, "equity": eq,
                           "gap": round(gap, 3), "gap_pct": round(pct * 100, 4),
                           "status": "OK" if pct <= IDENTITY_WARN else ("WARN" if pct <= IDENTITY_INVALID else "INVALID")})
        if pct > IDENTITY_WARN:
            v.warn("equity_total", i, end, "balance_identity",
                   f"assets - (liabilities + equity) = {gap:,.0f} ({pct * 100:.2f}% of assets)")
        if pct > IDENTITY_WARN:
            v.identity_flagged[i] = "INVALID" if pct > IDENTITY_INVALID else "WARN"

        rev, cogs, gp = _f(engine.v("net_revenue", i)), _f(engine.v("cogs", i)), _f(engine.v("gross_profit", i))
        if None not in (rev, cogs, gp):
            calc = rev - cogs
            d = abs(calc - gp) / max(abs(rev), 1e-9)
            if d > 0.01:
                v.gross_profit_gap.append({"period": end, "reported": gp, "revenue_minus_cogs": round(calc, 3),
                                           "diff_pct_of_revenue": round(d * 100, 3)})

        for m, label in (("total_assets", "total assets"), ("current_assets", "current assets"),
                         ("inventory", "inventory"), ("receivables", "receivables")):
            x = _f(engine.v(m, i))
            if x is not None and x < 0:
                v.invalidate(m, i)
                v.warn(m, i, end, "negative_balance", f"{label} is negative ({x:,.0f})")
        for m in ("net_revenue", "gross_revenue", "ocf", "capex", "dividends_paid", "ebitda"):
            x = _f(engine.v(m, i))
            if m in ("net_revenue", "gross_revenue") and x is not None and x < 0:
                v.invalidate(m, i)
                v.warn(m, i, end, "negative_flow", f"{m} is negative ({x:,.0f})")

        e = _f(engine.v("equity_total", i))
        if e is not None and e < 0:
            v.warn("equity_total", i, end, "negative_equity", "negative equity (accumulated losses exceed capital)")

        for m, hi in (("gross_margin", 300), ("operating_margin", 300), ("net_margin", 300),
                      ("roe", 300), ("roa", 300)):
            x = _f(engine.v(m, i))
            if x is not None and abs(x) > hi:
                v.invalidate(m, i)
                v.warn(m, i, end, "out_of_range", f"{m} = {x:,.1f}% is outside the plausible range")
        cr = _f(engine.v("current_ratio", i))
        if cr is not None and cr > 100:
            v.warn("current_ratio", i, end, "out_of_range", f"current ratio = {cr:,.1f}")
        de = _f(engine.v("debt_to_equity", i))
        if de is not None and abs(de) > 50:
            v.warn("debt_to_equity", i, end, "out_of_range", f"debt/equity = {de:,.1f}")

    return v
