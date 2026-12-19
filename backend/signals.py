# backend/signals.py
"""Quantitative signal engine: cross-sectional factors, scores, signal classes, setups and risk warnings.

PURE FUNCTIONS ONLY - no file or network I/O, so everything here is unit-testable. `calculate_signals.py`
does the I/O (prices, fundamentals, statements, breadth) and `signals_backtest.py` the walk-forward validation.

Design rules (docs/SIGNALS.md is the specification)
* No look-ahead. Every panel is computed with rolling / shift operations that only look backwards, and every
  fundamental value is joined on the filing date (`published`, assumed when the API gives none), never on the
  period end. A truncation test recomputes the scores on history cut at T and compares them with the full run.
* Robust cross-sections. Raw factor values are winsorised at the 1st/99th percentile of each date and then
  converted to a percentile rank (0-100) within the eligible universe. Percentiles are comparable across
  factors and immune to outliers (illiquid micro-caps, near-zero earnings, price-limit days).
* A few understandable factors. Each factor has one direction, one weight, one missing-data rule and a test.
* Vietnamese microstructure: daily price limits differ per exchange (config), there is no retail short
  selling (a bearish class means *avoid / reduce*), and climbing the limit is treated as "no trade".

Panel convention: a "panel" is a wide DataFrame indexed by trading date with one column per symbol.
A "factor percentile panel" holds 0-100 where higher is always better (the direction is already applied).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

from . import config as C
from . import liquidity as L
from .field_map import norm, norm_en
from .indicators import parabolic_sar, supertrend
from .valuation import prepare_fundamentals

FAMILIES = ("trend", "momentum", "rel_strength", "flow", "value_quality", "risk")
FAMILY_LABELS = {"trend": "Trend", "momentum": "Momentum", "rel_strength": "Relative strength",
                 "flow": "Money flow", "value_quality": "Quality / Value", "risk": "Risk (low = good)"}
CLASSES = ("avoid", "bearish", "neutral", "bullish", "strong_bullish")
CLASS_LABELS = {"avoid": "Avoid", "bearish": "Bearish setup", "neutral": "Neutral",
                "bullish": "Bullish setup", "strong_bullish": "Strong bullish setup"}
ENTITY_TYPES = ("bank", "securities", "insurance", "other")
ENTITY_LABELS = {"bank": "Bank", "securities": "Securities firm", "insurance": "Insurer", "other": "Non-financial"}


# ===================================================================================== factor library
@dataclass(frozen=True)
class Factor:
    """One cross-sectional factor. `direction` +1 = high raw value is good, -1 = low raw value is good."""
    name: str
    family: str
    direction: int
    weight: float
    label: str
    definition: str


FACTORS: tuple[Factor, ...] = (
    # ---- trend (25 %)
    Factor("close_vs_sma50", "trend", +1, 0.10, "Close vs SMA50 (ATR units)",
           "close minus the 50-day simple moving average, divided by ATR(14); positive = above the average"),
    Factor("close_vs_sma200", "trend", +1, 0.25, "Close vs SMA200 (ATR units)",
           "close minus the 200-day simple moving average, divided by ATR(14)"),
    Factor("sma50_vs_sma200", "trend", +1, 0.15, "SMA50 above SMA200",
           "SMA50 / SMA200 - 1: the classic long-term trend stack"),
    Factor("sma200_slope20", "trend", +1, 0.15, "SMA200 slope (20 sessions)",
           "SMA200 today / SMA200 20 sessions ago - 1"),
    Factor("adx_trend", "trend", +1, 0.10, "ADX with DI+ above DI-",
           "ADX(14) signed by the dominant DI; undefined when ADX <= 20 (no trend to measure)"),
    Factor("dist_252_high", "trend", +1, 0.10, "Distance to 52-week high",
           "close / max(close, 252) - 1 (<= 0; closer to zero is stronger)"),
    Factor("supertrend", "trend", +1, 0.075, "Supertrend direction", "+1 when Supertrend(10, 3) is bullish, -1 otherwise"),
    Factor("psar", "trend", +1, 0.075, "Parabolic SAR direction", "+1 when the SAR is below the close, -1 otherwise"),
    # ---- momentum (25 %)
    Factor("mom_12_1", "momentum", +1, 0.35, "12-1 month return",
           "close 21 sessions ago / close 273 sessions ago - 1 (skips the last month to avoid short-term reversal)"),
    Factor("mom_6m", "momentum", +1, 0.30, "6-month return", "close / close 126 sessions ago - 1"),
    Factor("mom_3m", "momentum", +1, 0.20, "3-month return", "close / close 63 sessions ago - 1"),
    Factor("mom_6m_voladj", "momentum", +1, 0.15, "Volatility-adjusted 6-month return",
           "6-month return divided by the 60-day historical volatility (annualised)"),
    # ---- relative strength vs VNINDEX (15 %)
    Factor("rs_20", "rel_strength", +1, 0.25, "Relative strength 20 sessions",
           "stock 20-session return minus the VNINDEX 20-session return (percentage points)"),
    Factor("rs_50", "rel_strength", +1, 0.30, "Relative strength 50 sessions",
           "stock 50-session return minus the VNINDEX 50-session return"),
    Factor("rs_100", "rel_strength", +1, 0.25, "Relative strength 100 sessions",
           "stock 100-session return minus the VNINDEX 100-session return"),
    Factor("rs_sector_60", "rel_strength", +1, 0.20, "Relative strength vs sector index",
           "stock 63-session return minus its sector index 63-session return (undefined without sector membership)"),
    # ---- money flow (10 %)
    Factor("obv_slope20", "flow", +1, 0.30, "On-balance volume slope",
           "(OBV today - OBV 20 sessions ago) / volume traded in those 20 sessions"),
    Factor("mfi_14", "flow", +1, 0.25, "Money flow index", "MFI(14): volume-weighted RSI of the typical price"),
    Factor("ad_slope20", "flow", +1, 0.25, "Accumulation/distribution slope",
           "(A/D line today - A/D 20 sessions ago) / volume traded in those 20 sessions"),
    Factor("volume_pressure", "flow", +1, 0.20, "Signed volume pressure",
           "sum of volume x sign(daily return) over 20 sessions / total volume over 20 sessions"),
    # ---- quality / value (15 %; per-entity overrides below)
    Factor("earnings_yield", "value_quality", +1, 0.15, "Earnings yield",
           "TTM net profit / market capitalisation (= 1 / P/E); non-financials only"),
    Factor("pb_inv", "value_quality", +1, 0.15, "Book value multiple",
           "parent equity / market capitalisation (= 1 / P/B)"),
    Factor("roe_ttm", "value_quality", +1, 0.20, "Return on equity (TTM)",
           "TTM net profit / latest parent equity"),
    Factor("ni_growth_yoy", "value_quality", +1, 0.20, "TTM profit growth YoY",
           "TTM net profit / TTM net profit four quarters earlier - 1 (undefined when the base is not positive)"),
    Factor("margin_trend", "value_quality", +1, 0.10, "Net margin trend",
           "TTM net margin minus the TTM net margin four quarters earlier (percentage points); non-financials only"),
    Factor("leverage_inv", "value_quality", +1, 0.10, "Balance-sheet strength",
           "parent equity / total liabilities (inverse leverage); non-financials only"),
    Factor("pe_own_pct", "value_quality", -1, 0.05, "P/E vs own 5-year history",
           "percentile of today's P/E within the stock's own last 1,260 sessions; non-financials only"),
    Factor("pb_own_pct", "value_quality", -1, 0.05, "P/B vs own 5-year history",
           "percentile of today's P/B within the stock's own last 1,260 sessions"),
    # ---- risk (10 %; low risk = high percentile)
    Factor("hv_ratio_inv", "risk", -1, 0.25, "Volatility expansion",
           "HV20 / HV60 (annualised); a ratio above 1 means recent volatility is rising"),
    Factor("atr_pct_inv", "risk", -1, 0.25, "ATR as a share of price", "ATR(14) / close"),
    Factor("max_dd_inv", "risk", +1, 0.20, "52-week maximum drawdown",
           "deepest close-to-close drawdown inside the last 252 sessions (negative %)"),
    Factor("beta_inv", "risk", -1, 0.15, "Beta vs VNINDEX", "252-session beta of daily returns against VNINDEX"),
    Factor("downside_dev_inv", "risk", -1, 0.15, "Downside deviation",
           "annualised standard deviation of negative daily returns over 252 sessions"),
)

FACTOR_BY_NAME = {f.name: f for f in FACTORS}

# Entity-type overrides for the quality/value family (banking/securities/insurance accounting is not comparable
# with industrial accounting: no earnings yield for banks, no leverage rule for financials, no margin for banks).
FINANCIAL_VALUE_WEIGHTS: dict[str, dict[str, float]] = {
    "bank": {"pb_inv": 0.30, "roe_ttm": 0.35, "ni_growth_yoy": 0.20, "pb_own_pct": 0.15},
    "securities": {"pb_inv": 0.35, "roe_ttm": 0.25, "ni_growth_yoy": 0.25, "pb_own_pct": 0.15},
    "insurance": {"pb_inv": 0.35, "roe_ttm": 0.30, "ni_growth_yoy": 0.20, "pb_own_pct": 0.15},
}


def family_weights(entity_type: str) -> dict[str, dict[str, float]]:
    """family -> {factor name: weight} for one entity type (weights inside a family sum to 1)."""
    out: dict[str, dict[str, float]] = {f: {} for f in FAMILIES}
    for f in FACTORS:
        out[f.family][f.name] = f.weight
    if entity_type in FINANCIAL_VALUE_WEIGHTS:
        out["value_quality"] = dict(FINANCIAL_VALUE_WEIGHTS[entity_type])
    return out


# ===================================================================================== rolling helpers
def safe_div(a, b):
    """Element-wise division where a zero or missing denominator yields NaN (never inf)."""
    if isinstance(b, pd.DataFrame):
        return a / b.replace(0, np.nan)
    if isinstance(b, pd.Series):
        return a / b.replace(0, np.nan)
    return a / b if b else a * np.nan


def _qkey(period_end: pd.Series) -> pd.Series:
    d = pd.to_datetime(period_end)
    return d.dt.year * 4 + (d.dt.month - 1) // 3


def _wilder(df: pd.DataFrame, n: int) -> pd.DataFrame:
    return df.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()


def atr_wide(h: pd.DataFrame, l: pd.DataFrame, c: pd.DataFrame, n: int = 14) -> pd.DataFrame:
    pc = c.shift(1)
    tr = np.maximum(h - l, np.maximum((h - pc).abs(), (l - pc).abs()))
    tr = pd.DataFrame(tr, index=c.index, columns=c.columns)
    return _wilder(tr, n)


def adx_wide(h: pd.DataFrame, l: pd.DataFrame, c: pd.DataFrame, n: int = 14):
    up, dn = h.diff(), -l.diff()
    plus_dm = ((up > dn) & (up > 0)).astype("float64") * up
    minus_dm = ((dn > up) & (dn > 0)).astype("float64") * dn
    plus_dm = plus_dm.where(up.notna())
    minus_dm = minus_dm.where(dn.notna())
    a = atr_wide(h, l, c, n)
    pdi = safe_div(100 * _wilder(plus_dm, n), a)
    mdi = safe_div(100 * _wilder(minus_dm, n), a)
    dx = safe_div(100 * (pdi - mdi).abs(), (pdi + mdi))
    return _wilder(dx, n), pdi, mdi


def mfi_wide(h: pd.DataFrame, l: pd.DataFrame, c: pd.DataFrame, v: pd.DataFrame, n: int = 14) -> pd.DataFrame:
    tp = (h + l + c) / 3
    raw = tp * v
    prev = tp.shift(1)
    pos = raw.where(tp > prev, 0.0).where(prev.notna())
    neg = raw.where(tp < prev, 0.0).where(prev.notna())
    ps, ns = pos.rolling(n, min_periods=n).sum(), neg.rolling(n, min_periods=n).sum()
    out = 100 - 100 / (1 + safe_div(ps, ns))
    out = out.where(~((ns == 0) & (ps > 0)), 100.0).where(~((ns == 0) & (ps == 0)), 50.0)
    return out.where(ps.notna())


def mfi_from_state(ps: pd.Series, ns: pd.Series) -> pd.Series:
    """MFI from pre-computed rolling sums (vectorised helper used by the panel builder and the tests)."""
    out = 100 - 100 / (1 + safe_div(ps, ns))
    out = out.where(~((ns == 0) & (ps > 0)), 100.0).where(~((ns == 0) & (ps == 0)), 50.0)
    return out.where(ps.notna())


def ema_wide(c: pd.DataFrame, n: int) -> pd.DataFrame:
    return c.ewm(span=n, adjust=False, min_periods=n).mean()


def rsi_wide(c: pd.DataFrame, n: int = 14) -> pd.DataFrame:
    d = c.diff()
    ag, al = _wilder(d.clip(lower=0), n), _wilder((-d).clip(lower=0), n)
    out = 100 - 100 / (1 + safe_div(ag, al))
    out = out.where(~((al == 0) & (ag > 0)), 100.0).where(~((al == 0) & (ag == 0)), 50.0)
    return out.where(ag.notna() & al.notna())


def macd_wide(c: pd.DataFrame, fast: int = 12, slow: int = 26, sig: int = 9):
    line = ema_wide(c, fast) - ema_wide(c, slow)
    signal = ema_wide(line, sig)
    return line, signal, line - signal


def _down_streak(chg: pd.DataFrame) -> pd.DataFrame:
    down = (chg < 0).to_numpy(dtype="float64")
    out = np.zeros(down.shape)
    run = np.zeros(down.shape[1])
    for i in range(down.shape[0]):
        run = np.where(down[i] > 0, run + 1, 0)
        out[i] = run
    return pd.DataFrame(out, index=chg.index, columns=chg.columns)


def floor_hits_wide(chg_pct: pd.DataFrame, exchange: Mapping[str, str], sessions: int = 5) -> pd.DataFrame:
    """Number of limit-down sessions in the last `sessions` trading dates (limits from config, per exchange)."""
    limit = pd.Series({s: C.SIGNAL_PRICE_LIMITS.get(exchange.get(s, ""), np.nan) for s in chg_pct.columns})
    at_floor = chg_pct.le(-(limit - C.SIGNAL_LIMIT_TOLERANCE), axis=1).fillna(False)
    return at_floor.astype("float64").rolling(sessions, min_periods=1).sum()


def sessions_since_bar(c: pd.DataFrame) -> pd.DataFrame:
    """How many trading dates have passed since the symbol's last bar (0 = bar today)."""
    has = c.notna().to_numpy()
    out = np.zeros(has.shape)
    last = np.full(has.shape[1], -1)
    for i in range(has.shape[0]):
        last = np.where(has[i], i, last)
        out[i] = np.where(last >= 0, i - last, np.nan)
    return pd.DataFrame(out, index=c.index, columns=c.columns)


def ttm_series(q: pd.DataFrame, col: str) -> pd.Series:
    """Four *consecutive* quarters summed; a gap yields NaN (never a partial sum)."""
    key = _qkey(q["period_end"])
    return q[col].rolling(4).sum().where(key - key.shift(3) == 3)


def yoy_series(q: pd.DataFrame, col: str) -> pd.Series:
    """Year-on-year growth of a TTM column; undefined unless the base is positive and exactly 4 quarters back."""
    key = _qkey(q["period_end"])
    prev = q[col].shift(4)
    ok = (key - key.shift(4) == 4) & (prev > 0)
    return (q[col] / prev - 1).where(ok)


# ===================================================================================== entity types
# Vietnamese Accounting Standards templates (Circular 200/2014 for enterprises, 49/2014 + 49 amendments for banks,
# 210/2014 & 334/2016 for securities firms, 232/2012 & 199/2014 for insurers). Detection uses the English line
# labels first (like backend/field_map.py); the Vietnamese label is only a fallback.
ENTITY_LABEL_PATTERNS: dict[str, list[str]] = {
    "bank": [r"^net interest income$", r"^interest income and similar income$",
             r"^loans, advances and finance leases to customers$", r"^deposits from customers$",
             r"^balances with the state bank of vietnam$", r"^placements at and loans to other credit institutions$"],
    "securities": [r"financial assets at fair value through profit or loss", r"^revenue from brokerage services$",
                   r"brokerage services", r"^gains from revaluation of fvtpl financial assets$"],
    "insurance": [r"^gross written premium$", r"reinsurance premium ceded", r"reinsurance premium assumed",
                  r"^insurance premium", r"insurance reserves", r"^net insurance premium"],
}
ENTITY_VI_PATTERNS: dict[str, list[str]] = {
    "bank": [r"^thu nhập lãi thuần$", r"^cho vay khách hàng$", r"^tiền gửi của khách hàng$"],
    "securities": [r"doanh thu.*môi giới chứng khoán", r"chứng khoán kinh doanh"],
    "insurance": [r"doanh thu phí bảo hiểm", r"^phí bảo hiểm gốc$", r"dự phòng nghiệp vụ"],
}

# Statement line items used by the quality/growth factors (values in VND million; converted with C.FUND_UNIT).
FACT_PATTERNS: dict[str, list[str]] = {
    "net_revenue": [r"^net revenue$", r"^revenue from sales and services$", r"^revenue$",
                    r"^net sales$", r"^total operating income$"],
    "operating_profit": [r"^operating profit", r"^profit from operating activities",
                         r"^operating profit before provision", r"^profit before tax$"],
    "interest_expense": [r"^interest expense$", r"^interest and similar expenses$",
                         r"^interest expenses and similar expenses$"],
    "total_liabilities": [r"^total liabilities$", r"^liabilities$"],
    "total_assets": [r"^total assets$", r"^total resources$"],
    "net_interest_income": [r"^net interest income$"],
    "gross_written_premium": [r"^gross written premium$"],
}


def _labels(statement: Mapping) -> list[str]:
    out = []
    for lines in (statement.get("reports") or {}).values():
        for ln in lines:
            if ln.get("en"):
                out.append(ln["en"])
            elif ln.get("vi"):
                out.append(ln["vi"])
    return out


def detect_entity_type(statement: Mapping | None, override: str | None = None) -> tuple[str, list[str]]:
    """(entity type, evidence). Evidence = the distinct line labels that triggered the decision.

    Order of precedence: an explicit override, then the type with the most distinct English label matches
    (ties broken bank -> securities -> insurance), then "other". A bank needs two matches because a single
    "net interest income" line can appear in an odd industrial layout.
    """
    if override in ENTITY_TYPES:
        return override, ["override: data/reference/entity_types.csv"]
    if not statement:
        return "other", []
    labels = [norm_en(x) for x in _labels(statement) if x]
    labels_vi = [norm(x) for x in _labels(statement) if x]
    hits: dict[str, list[str]] = {}
    for etype, pats in ENTITY_LABEL_PATTERNS.items():
        rx = [re.compile(p) for p in pats]
        matched = sorted({lab for lab in labels if any(r.search(lab) for r in rx)})
        if not matched:
            rx_vi = [re.compile(p) for p in ENTITY_VI_PATTERNS.get(etype, [])]
            matched = sorted({f"[vi] {lab}" for lab in labels_vi if any(r.search(lab) for r in rx_vi)})
        hits[etype] = matched
    best, best_n = "other", 0
    for etype in ("bank", "securities", "insurance"):
        n = len(hits[etype])
        need = 2 if etype == "bank" else 1
        if n >= need and n > best_n:
            best, best_n = etype, n
    return best, (hits[best] if best != "other" else [])


def statement_facts(statement: Mapping | None) -> dict[str, pd.Series]:
    """Long statement -> the few series the quality factors need, indexed by period end (VND million)."""
    if not statement or not statement.get("periods"):
        return {}
    dates = [pd.Timestamp(p["end"]) for p in statement["periods"]]
    out: dict[str, pd.Series] = {}
    for name, pats in FACT_PATTERNS.items():
        for rt in ("KQKD", "CDKT"):
            for pat in pats:
                rx = re.compile(pat)
                found = False
                for ln in (statement.get("reports") or {}).get(rt, []) or []:
                    lab = norm_en(ln.get("en") or "") if ln.get("en") else norm(ln.get("vi") or "")
                    if not lab or not rx.search(lab):
                        continue
                    vals = [np.nan if x is None else float(x) for x in ln.get("v", [])]
                    if len(vals) != len(dates) or not np.isfinite(vals).any():
                        continue
                    out[name] = pd.Series(vals, index=dates, dtype="float64")
                    found = True
                    break
                if found:
                    break
            if name in out:
                break
    return out


# ===================================================================================== fundamentals (point in time)
def symbol_fundamentals(quarters: Sequence[Mapping], facts: Mapping[str, pd.Series],
                        cumulative: bool = False) -> pd.DataFrame:
    """Per-filing table: published, period_end, ni_ttm, ni_ttm_prev4, equity, shares, liabilities, revenue TTM..."""
    f = prepare_fundamentals(list(quarters), cumulative)
    if f.empty:
        return pd.DataFrame(columns=["published", "period_end", "ni_ttm", "equity", "shares"])
    q = f.sort_values("period_end").reset_index(drop=True)
    for name, ser in facts.items():
        s = ser.copy()
        s.index = pd.to_datetime(s.index)
        q[name] = q["period_end"].map(s)
    if "net_revenue" in q:
        # Statement facts arrive in VND million (C.FUND_UNIT); ni_ttm, equity and liabilities below are already VND.
        # Without this the net margin was 1e6 times too large (a 3 pp drop showed up as 1.5 bn basis points).
        q["rev_ttm"] = ttm_series(q, "net_revenue") * C.FUND_UNIT
        q["margin"] = safe_div(q["ni_ttm"], q["rev_ttm"]) * 100
        q["margin_prev4"] = q["margin"].shift(4).where(_qkey(q["period_end"]) - _qkey(q["period_end"]).shift(4) == 4)
        q["rev_ttm_prev4"] = q["rev_ttm"].shift(4).where(_qkey(q["period_end"]) - _qkey(q["period_end"]).shift(4) == 4)
    q["ni_ttm_prev4"] = q["ni_ttm"].shift(4).where(_qkey(q["period_end"]) - _qkey(q["period_end"]).shift(4) == 4)
    q["liabilities"] = q.get("total_liabilities", pd.Series(np.nan, index=q.index)) * C.FUND_UNIT
    q["assets"] = q.get("total_assets", pd.Series(np.nan, index=q.index)) * C.FUND_UNIT
    q["operating_profit"] = q.get("operating_profit", pd.Series(np.nan, index=q.index)) * C.FUND_UNIT
    q["interest_expense_q"] = q.get("interest_expense", pd.Series(np.nan, index=q.index)) * C.FUND_UNIT
    # Quarterly statements (FUND_CUMULATIVE is False and `looks_cumulative` reported no suspect file), so a
    # trailing four-quarter sum is the annual figure for both interest expense and operating profit.
    q["interest_expense_ttm"] = q["interest_expense_q"].rolling(4, min_periods=3).sum()
    q["operating_profit_ttm"] = q["operating_profit"].rolling(4, min_periods=3).sum()
    return q.sort_values("published").drop_duplicates("published", keep="last").reset_index(drop=True)


def asof_columns(dates: pd.DatetimeIndex, q: pd.DataFrame, cols: Sequence[str],
                 max_age_days: int | None = None) -> dict[str, np.ndarray]:
    """Backward as-of join of filing values onto trading dates, with a filing-age gate.

    Only filings whose `published` date is <= the trading date are used, and a filing older than
    `max_age_days` no longer contributes (the company stopped reporting).
    """
    max_age_days = C.MAX_FILING_AGE_DAYS if max_age_days is None else max_age_days
    d = np.asarray(dates.values, dtype="datetime64[ns]")
    out = {c: np.full(len(d), np.nan) for c in cols}
    if q is None or q.empty or "published" not in q:
        return out
    qq = q.dropna(subset=["published"]).sort_values("published")
    pub = np.asarray(qq["published"].values, dtype="datetime64[ns]")
    pos = np.searchsorted(pub, d, side="right") - 1
    ok = pos >= 0
    if not ok.any():
        return out
    taken = np.where(ok, pub[np.clip(pos, 0, len(pub) - 1)], np.datetime64("NaT"))
    age = ((d - taken) / np.timedelta64(1, "D")).astype("float64")
    fresh = ok & np.isfinite(age) & (age <= max_age_days)
    out["_filing_age_days"] = np.where(fresh, age, np.nan)
    for c in cols:
        if c not in qq:
            continue
        vals = qq[c].to_numpy(dtype="float64")
        out[c] = np.where(fresh, vals[np.clip(pos, 0, len(vals) - 1)], np.nan)
    return out


# ===================================================================================== cross-sectional ranks
def winsorize_rows(x: pd.DataFrame, lo: float = 0.01, hi: float = 0.99) -> pd.DataFrame:
    """Clip each date's cross-section at its own 1st/99th percentile (outlier guard)."""
    if x.empty:
        return x
    lower = x.quantile(lo, axis=1)
    upper = x.quantile(hi, axis=1)
    return x.clip(lower=lower, upper=upper, axis=0)


def pct_rank_rows(x: pd.DataFrame) -> pd.DataFrame:
    """Percentile rank 0-100 inside each date's cross-section; NaN stays NaN."""
    return x.rank(axis=1, pct=True, method="average") * 100.0


def rank_factor(raw: pd.DataFrame, direction: int, eligible: pd.DataFrame,
                sector_of: Mapping[str, str] | None = None, min_members: int | None = None,
                sector_relative: bool = False) -> pd.DataFrame:
    """Winsorise -> percentile rank inside the eligible universe -> apply the factor direction.

    With `sector_relative`, a date/stock whose sector ("Unclassified" never counts) has at least
    `min_members` eligible members is ranked inside that sector instead; everyone else keeps the
    market-wide percentile.
    """
    min_members = C.SIGNAL_SECTOR_MIN_MEMBERS if min_members is None else min_members
    x = raw.where(eligible)
    x = winsorize_rows(x)
    p = pct_rank_rows(x)
    if direction < 0:
        p = 100.0 - p
    if not sector_relative or not sector_of:
        return p
    groups: dict[str, list[str]] = {}
    for sym in x.columns:
        sec = sector_of.get(sym)
        if sec and sec != C.UNCLASSIFIED:
            groups.setdefault(sec, []).append(sym)
    for sec, syms in groups.items():
        if len(syms) < min_members:
            continue
        sub = x[syms]
        enough = sub.notna().sum(axis=1) >= min_members
        if not enough.any():
            continue
        sp = pct_rank_rows(sub)
        if direction < 0:
            sp = 100.0 - sp
        p.loc[enough, syms] = sp.loc[enough, syms]
    return p


# ===================================================================================== eligibility and liquidity
def adv_panel(c: pd.DataFrame, v: pd.DataFrame, n: int = 20, unit: float | None = None) -> pd.DataFrame:
    """ADV20: 20-session simple average of daily traded value in VND (close x 1,000 x volume).

    Same definition as `backend/liquidity.py` and the Screener's `adv20_val_bn` column - one number, three places.
    It replaced a 20-session *median* in method 1.1.0 so the Screener, the gate and the warnings cannot disagree.
    """
    unit = C.PRICE_UNIT_VND if unit is None else unit
    return L.adv_value(c, v, window=n, unit=unit)


def adv_volume_panel(v: pd.DataFrame, n: int = 20) -> pd.DataFrame:
    """ADV20 in shares: 20-session simple average of daily volume."""
    return L.adv_volume(v, window=n)


def zero_volume_panel(v: pd.DataFrame, n: int = 20) -> pd.DataFrame:
    """Sessions with no trade in the last `n` (volume <= 0 or missing)."""
    return L.zero_volume_days(v, window=n)


def liquidity_band(adv: pd.Series, adv_vol: pd.Series, zero_days: pd.Series) -> pd.Series:
    """Liquidity band for one date (see backend/liquidity.py: institutional / tradeable / low / illiquid)."""
    return L.classify(adv, adv_vol, zero_days)


def opportunity_gate(adv_vnd: float | None, adv_vol: float | None, zero_days: float | None) -> bool:
    """The Opportunities gate: a name must trade >= 1.0 bn VND and >= 50k shares a day with fewer than 2 dead sessions.

    Deliberately stricter on the zero-volume count than the `illiquid` band (3): a stock that already has two
    no-trade sessions in a month cannot be bought or sold in size on the day it is recommended.
    """
    if adv_vnd is None or adv_vol is None or zero_days is None:
        return False
    for x in (adv_vnd, adv_vol, zero_days):
        if isinstance(x, float) and not math.isfinite(x):
            return False
    return (float(adv_vnd) >= C.SIGNAL_OPP_ADV_VND and float(adv_vol) >= C.SIGNAL_OPP_ADV_VOL
            and float(zero_days) < C.SIGNAL_OPP_MAX_ZERO_DAYS)


def exit_risk_applies(adv_vnd: float | None, cls: int) -> bool:
    """ILLIQUID / EXIT RISK: a bearish (1) or avoid (0) name whose ADV20 is below 0.5 bn VND.

    Surfaced in the Risks list even though the stock is far too small for the Opportunities gate - that is the point:
    a position that cannot be exited is a risk, and excluding it from both lists hides it.
    """
    if adv_vnd is None or (isinstance(adv_vnd, float) and not math.isfinite(adv_vnd)) or cls < 0:
        return False
    return float(adv_vnd) < C.SIGNAL_EXIT_RISK_ADV_VND and cls <= 1


def false_breakout_mask(hv_ratio: pd.DataFrame | None, adv: pd.DataFrame | None,
                        ratio: float | None = None) -> pd.DataFrame:
    """True where VOL_SPIKE fires (HV20/HV60 > ratio) on a name trading below 3.0 bn VND a day.

    The guard exists because the two conditions mean different things apart: volatility expansion is a real event,
    but on a thin tape it is one order moving a shallow book rather than a change in who owns the stock.
    """
    if hv_ratio is None or adv is None:
        cols = [] if adv is None else list(adv.columns)
        idx = [] if adv is None else adv.index
        return pd.DataFrame(False, index=idx, columns=cols)
    ratio = C.SIGNAL_VOL_SPIKE_RATIO if ratio is None else float(ratio)
    spike = (hv_ratio > ratio).fillna(False).astype(bool)
    thin = (adv < C.SIGNAL_FBREAK_ADV_VND).fillna(False).astype(bool)
    return (spike & thin).reindex(index=adv.index, columns=adv.columns, fill_value=False)


def damp_percentiles(pct: Mapping[str, pd.DataFrame], mask: pd.DataFrame,
                     names: Iterable[str], factor: float | None = None) -> dict[str, pd.DataFrame]:
    """Shrink the distance from the neutral percentile (50) of `names` where `mask` is True.

    A volume spike on an illiquid tape is not evidence of accumulation: it is one order moving a thin book. The
    volume-derived factors are therefore pulled halfway back to neutral (p' = 50 + factor x (p - 50)) instead of
    being deleted, so the name still carries the other three flow factors and the other families unchanged.
    """
    factor = C.SIGNAL_FBREAK_DAMP if factor is None else float(factor)
    out = dict(pct)
    for name in names:
        panel = out.get(name)
        if panel is None or mask is None or mask.empty:
            continue
        m = mask.reindex(index=panel.index, columns=panel.columns).fillna(False).to_numpy(dtype=bool)
        arr = panel.to_numpy(dtype="float64", copy=True)
        arr[m] = 50.0 + factor * (arr[m] - 50.0)
        out[name] = pd.DataFrame(arr, index=panel.index, columns=panel.columns).astype(panel.dtypes.iloc[0])
    return out


def apply_liquidity_confidence_penalty(conf: pd.Series, band: pd.Series) -> pd.Series:
    """Thin-tape confidence penalty: x0.9 and never above 80 unless the name is `tradeable` or better.

    RSI, RS20 and volume signals on a thin tape produce more false positives than the same numbers on a deep one, so
    the confidence (not the score) is marked down. Anything below `tradeable` is penalised - including `illiquid`,
    which is not "already covered" by the tier weight: a name can trade 2 bn VND a day (tier `liquid`) in 30k shares
    (band `illiquid`), and that is exactly the case the confidence number must not flatter.
    """
    out = pd.to_numeric(conf, errors="coerce").copy()
    thin = ~band.reindex(out.index).isin(("tradeable", "institutional")).fillna(False)
    low = thin.fillna(False)
    out[low] = (out[low] * C.SIGNAL_LOW_LIQ_CONF_MULT).clip(upper=C.SIGNAL_LOW_LIQ_CONF_CAP)
    return out


def bar_count_panel(c: pd.DataFrame) -> pd.DataFrame:
    """Cumulative number of bars each symbol has on or before each date (uses bars, not calendar)."""
    has = c.notna().astype("float64")
    return has.cumsum()


def halted_panel(c: pd.DataFrame, sessions: int | None = None) -> pd.DataFrame:
    """True when a symbol had no bar in the last `sessions` trading dates (never forward-filled)."""
    sessions = C.SIGNAL_HALTED_SESSIONS if sessions is None else sessions
    has = c.notna().astype("float64")
    recent = has.rolling(sessions, min_periods=1).sum()
    return (recent <= 0) & (bar_count_panel(c) > 0)


def liquidity_tier(adv: pd.Series) -> pd.Series:
    """Class-cap tier: liquid (>= 1.0 bn) / illiquid / untradeable (< 0.1 bn) from ADV20 value.

    This is the tier that caps the class (untradeable -> Neutral) and feeds confidence; the five-band
    `liquidity_band()` above is the display/filter vocabulary used by both tabs.
    """
    out = pd.Series("unknown", index=adv.index, dtype="object")
    a = pd.to_numeric(adv, errors="coerce")
    out[a >= C.SIGNAL_MIN_ADV_VND] = "liquid"
    out[(a < C.SIGNAL_MIN_ADV_VND) & (a >= C.SIGNAL_UNTRADEABLE_ADV_VND)] = "illiquid"
    out[a < C.SIGNAL_UNTRADEABLE_ADV_VND] = "untradeable"
    out[a.isna()] = "unknown"
    return out


def eligible_panel(c: pd.DataFrame, min_bars: int | None = None) -> pd.DataFrame:
    """A symbol is rankable when it has at least `min_bars` bars and is not halted on that date."""
    min_bars = C.SIGNAL_MIN_BARS_TECHNICAL if min_bars is None else min_bars
    return (bar_count_panel(c) >= min_bars) & ~halted_panel(c)


# ===================================================================================== factor panels
def _state_panels(c: pd.DataFrame, h: pd.DataFrame, l: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Parabolic SAR / Supertrend direction per symbol (loop-based, exactly like backend/indicators.py)."""
    psar_out, st_out = {}, {}
    for sym in c.columns:
        cc = c[sym]
        mask = cc.notna().to_numpy()
        ps = pd.Series(np.nan, index=c.index, dtype="float64")
        st = pd.Series(np.nan, index=c.index, dtype="float64")
        if mask.sum() >= 20:
            # Series (not arrays): backend.indicators.supertrend internally calls atr(), which uses .shift()
            hh, ll, ccc = h[sym][mask], l[sym][mask], cc[mask]
            _, d1 = parabolic_sar(hh, ll, ccc)
            _, d2 = supertrend(hh, ll, ccc)
            ps.iloc[np.flatnonzero(mask)] = np.where(d1 == 0, np.nan, d1)
            st.iloc[np.flatnonzero(mask)] = np.where(d2 == 0, np.nan, d2)
        psar_out[sym], st_out[sym] = ps, st
    return pd.DataFrame(psar_out), pd.DataFrame(st_out)


def compute_panels(P: Mapping[str, pd.DataFrame], bench: pd.Series | None = None,
                   sector_closes: Mapping[str, pd.Series] | None = None,
                   sector_of: Mapping[str, str] | None = None,
                   fund: Mapping[str, Mapping[str, np.ndarray]] | None = None,
                   shares_latest: Mapping[str, float] | None = None,
                   price_unit: float | None = None,
                   with_states: bool = True,
                   exchange: Mapping[str, str] | None = None,
                   display: bool = True,
                   dtype: str = "float64") -> dict[str, pd.DataFrame]:
    """Raw (unranked) factor panels from wide OHLCV matrices.

    `P` holds "o","h","l","c","v" panels on a common date index. `fund[symbol]` maps column names produced by
    `asof_columns` (ni_ttm, ni_ttm_prev4, equity, liabilities, revenue...) to arrays aligned with the date index.
    """
    price_unit = C.PRICE_UNIT_VND if price_unit is None else price_unit
    o, h, l, c, v = (P[k].astype(dtype) for k in "ohlcv")
    out: dict[str, pd.DataFrame] = {}
    lr = np.log(c.where(c > 0) / c.shift(1).where(c.shift(1) > 0))
    hv20 = lr.rolling(20, min_periods=20).std(ddof=1) * math.sqrt(C.TRADING_DAYS) * 100
    hv60 = lr.rolling(60, min_periods=60).std(ddof=1) * math.sqrt(C.TRADING_DAYS) * 100
    atr = atr_wide(h, l, c, 14)

    # ---- momentum
    out["mom_12_1"] = safe_div(c.shift(21), c.shift(273)) - 1
    out["mom_6m"] = safe_div(c, c.shift(126)) - 1
    out["mom_3m"] = safe_div(c, c.shift(63)) - 1
    out["mom_6m_voladj"] = safe_div(out["mom_6m"], hv60)

    # ---- trend
    sma20 = c.rolling(20, min_periods=20).mean()
    sma50 = c.rolling(50, min_periods=50).mean()
    sma200 = c.rolling(200, min_periods=200).mean()
    out["close_vs_sma50"] = safe_div(c - sma50, atr)
    out["close_vs_sma200"] = safe_div(c - sma200, atr)
    out["sma50_vs_sma200"] = safe_div(sma50, sma200) - 1
    out["sma200_slope20"] = safe_div(sma200, sma200.shift(20)) - 1
    adx, pdi, mdi = adx_wide(h, l, c, 14)
    signed = adx.where(pdi > mdi, -adx)
    out["adx_trend"] = signed.where(adx > 20)
    out["dist_252_high"] = safe_div(c, c.rolling(C.TRADING_DAYS, min_periods=120).max()) - 1
    if with_states:
        psar, st = _state_panels(c, h, l)
        out["supertrend"], out["psar"] = st.astype(dtype), psar.astype(dtype)
    # Ichimoku position (cloud shifted 26 bars, i.e. as plotted - no look-ahead) folded into dist_252_high's
    # family is not needed for scoring, but it is kept for the detail panel.
    tenkan = (h.rolling(9).max() + l.rolling(9).min()) / 2
    kijun = (h.rolling(26).max() + l.rolling(26).min()) / 2
    senkou_a = ((tenkan + kijun) / 2).shift(26)
    senkou_b = ((h.rolling(52).max() + l.rolling(52).min()) / 2).shift(26)
    top, bot = np.maximum(senkou_a, senkou_b), np.minimum(senkou_a, senkou_b)
    out["ichi_pos"] = np.where(c > top, 1.0, np.where(c < bot, -1.0, 0.0))
    out["ichi_pos"] = pd.DataFrame(out["ichi_pos"], index=c.index, columns=c.columns).where(top.notna() & bot.notna())

    # ---- relative strength
    if bench is not None and len(bench):
        b = bench.reindex(c.index).astype("float64")
        for n in (20, 50, 100):
            # .sub(..., axis=0): a DataFrame minus a Series would otherwise align on the symbol columns
            out[f"rs_{n}"] = safe_div(c, c.shift(n)).sub(safe_div(b, b.shift(n)), axis=0) * 100
        if sector_closes and sector_of:
            rs_sec = pd.DataFrame(np.nan, index=c.index, columns=c.columns)
            for sec, sc in sector_closes.items():
                s = sc.reindex(c.index).astype("float64")
                members = [x for x in c.columns if sector_of.get(x) == sec]
                if not members or len(members) < C.SIGNAL_SECTOR_MIN_MEMBERS:
                    continue
                sub = safe_div(c[members], c[members].shift(63)).sub(safe_div(s, s.shift(63)), axis=0) * 100
                rs_sec[members] = sub
            out["rs_sector_60"] = rs_sec

    # ---- money flow
    obv = (np.sign(c.diff()).fillna(0) * v).fillna(0).cumsum()
    rng = (h - l).replace(0, np.nan)
    ad = ((((c - l) - (h - c)) / rng).fillna(0) * v).fillna(0).cumsum()
    vol20 = v.rolling(20, min_periods=10).sum()
    out["obv_slope20"] = safe_div(obv - obv.shift(20), vol20)
    out["ad_slope20"] = safe_div(ad - ad.shift(20), vol20)
    out["mfi_14"] = mfi_wide(h, l, c, v, 14)
    signed_vol = (np.sign(c.diff()).fillna(0) * v).fillna(0).rolling(20, min_periods=10).sum()
    out["volume_pressure"] = safe_div(signed_vol, vol20)

    # ---- risk
    out["hv_ratio_inv"] = safe_div(hv20, hv60)
    out["atr_pct_inv"] = safe_div(atr, c)
    out["max_dd_inv"] = (safe_div(c, c.rolling(C.TRADING_DAYS, min_periods=60).max()) - 1).rolling(
        C.TRADING_DAYS, min_periods=60).min() * 100
    if bench is not None and len(bench):
        b = bench.reindex(c.index).astype("float64")
        br = safe_div(b, b.shift(1)) - 1
        cov = (c.pct_change().mul(br, axis=0)).rolling(252, min_periods=120).mean() - (
            c.pct_change().rolling(252, min_periods=120).mean().mul(br.rolling(252, min_periods=120).mean(), axis=0))
        var = br.rolling(252, min_periods=120).var()
        out["beta_inv"] = cov.div(var, axis=0)     # axis=0: dividing by a *Series* must align on dates, not names
    neg2 = (c.pct_change().where(c.pct_change() < 0, 0.0) ** 2)
    out["downside_dev_inv"] = np.sqrt(neg2.rolling(252, min_periods=120).mean()) * math.sqrt(C.TRADING_DAYS) * 100

    # ---- valuation and quality (point in time; NaN when there is no filing or no market cap)
    if fund and shares_latest:
        shares = pd.Series({s: shares_latest.get(s, np.nan) for s in c.columns}, dtype="float64")
        mcap = c.mul(price_unit * shares, axis=1)
        ni = pd.DataFrame({s: fund.get(s, {}).get("ni_ttm", np.full(len(c), np.nan)) for s in c.columns},
                          index=c.index)
        eq = pd.DataFrame({s: fund.get(s, {}).get("equity", np.full(len(c), np.nan)) for s in c.columns},
                          index=c.index)
        ni_prev = pd.DataFrame({s: fund.get(s, {}).get("ni_ttm_prev4", np.full(len(c), np.nan)) for s in c.columns},
                               index=c.index)
        liab = pd.DataFrame({s: fund.get(s, {}).get("liabilities", np.full(len(c), np.nan)) for s in c.columns},
                            index=c.index)
        rev = pd.DataFrame({s: fund.get(s, {}).get("rev_ttm", np.full(len(c), np.nan)) for s in c.columns},
                           index=c.index)
        rev_prev = pd.DataFrame({s: fund.get(s, {}).get("rev_ttm_prev4", np.full(len(c), np.nan)) for s in c.columns},
                                index=c.index)
        out["earnings_yield"] = safe_div(ni, mcap)
        out["pb_inv"] = safe_div(eq, mcap)
        out["roe_ttm"] = safe_div(ni, eq)
        out["ni_growth_yoy"] = (safe_div(ni, ni_prev) - 1) * 100
        margin = safe_div(ni, rev) * 100
        margin_prev = safe_div(ni_prev, rev_prev) * 100
        out["margin_trend"] = margin - margin_prev
        out["leverage_inv"] = safe_div(eq, liab)
        pe = safe_div(mcap, ni)
        pb = safe_div(mcap, eq)
        out["_pe"] = pe.where(ni > 0)
        out["_pb"] = pb.where(eq > 0)
        out["_mcap"] = mcap
        out["_ni_ttm"] = ni
        out["_equity"] = eq
        out["_liabilities"] = liab
        out["_revenue_ttm"] = rev
        win = 1260
        out["pe_own_pct"] = out["_pe"].rolling(win, min_periods=252).rank(pct=True) * 100
        out["pb_own_pct"] = out["_pb"].rolling(win, min_periods=252).rank(pct=True) * 100

    if display:
        # Panels used only to explain warnings/setups and to draw the stock detail - they never enter the score.
        out["close"] = c
        out["sma_20"], out["sma_50"], out["sma_200"] = sma20, sma50, sma200
        out["adx_14"] = adx
        out["rsi_14"] = rsi_wide(c, 14)
        out["macd_hist"] = macd_wide(c)[2]
        out["atr_14"] = atr
        out["bb_lower"] = sma20 - 2 * c.rolling(20, min_periods=20).std(ddof=0)
        out["vol_ratio_20"] = safe_div(v, v.rolling(20, min_periods=10).mean())
        out["mfi_14"] = out.get("mfi_14", mfi_wide(h, l, c, v, 14))
        out["obv_slope20"] = out.get("obv_slope20", safe_div(obv - obv.shift(20), vol20))
        out["ret_20"] = (safe_div(c, c.shift(20)) - 1) * 100
        out["ret_60"] = (safe_div(c, c.shift(63)) - 1) * 100
        out["high_252"] = c.rolling(C.TRADING_DAYS, min_periods=120).max()
        out["prior_high_252"] = c.shift(1).rolling(C.TRADING_DAYS, min_periods=120).max()
        out["prior_high_55"] = c.shift(1).rolling(55, min_periods=20).max()
        out["drawdown"] = (safe_div(c, c.rolling(C.TRADING_DAYS, min_periods=60).max()) - 1) * 100
        out["hv_ratio"] = safe_div(hv20, hv60)
        out["gap_pct"] = (safe_div(o, c.shift(1)) - 1) * 100
        out["down_streak"] = _down_streak(safe_div(c, c.shift(1)) - 1)
        out["adv20"] = adv_panel(c, v)
        out["adv20_vol"] = adv_volume_panel(v)
        out["zero_volume_days"] = zero_volume_panel(v)
        out["sessions_since_bar"] = sessions_since_bar(c)
        if exchange:
            out["floor_hits"] = floor_hits_wide((safe_div(c, c.shift(1)) - 1) * 100, exchange)
        if with_states:
            out["supertrend_dir"] = out["supertrend"]
        if fund:
            eq2 = out.get("_equity")
            lb = out.get("_liabilities")
            if eq2 is not None and lb is not None:
                out["de_ratio"] = safe_div(lb, eq2)
            op = pd.DataFrame({s_: fund.get(s_, {}).get("operating_profit_ttm", np.full(len(c), np.nan)) for s_ in c.columns}, index=c.index)
            ie = pd.DataFrame({s_: fund.get(s_, {}).get("interest_expense_ttm", np.full(len(c), np.nan)) for s_ in c.columns}, index=c.index)
            out["interest_coverage"] = safe_div(op, ie)
            out["filing_age_days"] = pd.DataFrame(
                {s_: fund.get(s_, {}).get("_filing_age_days", np.full(len(c), np.nan)) for s_ in c.columns}, index=c.index)
    return out


# ===================================================================================== scoring
def _weights_for(entity: Mapping[str, str]) -> dict[str, dict[str, dict[str, float]]]:
    return {e: family_weights(e) for e in set(entity.values())}


def score_families(pct: Mapping[str, pd.DataFrame], entity: Mapping[str, str],
                   min_available: float | None = None) -> tuple[dict[str, pd.DataFrame], dict[str, pd.DataFrame]]:
    """family -> score (0-100) and family -> available share of its weight (0-1)."""
    min_available = C.SIGNAL_FAMILY_MIN_AVAILABLE if min_available is None else min_available
    fam_score: dict[str, pd.DataFrame] = {}
    fam_avail: dict[str, pd.DataFrame] = {}
    by_entity: dict[str, list[str]] = {}
    for sym, et in entity.items():
        by_entity.setdefault(et, []).append(sym)
    for fam in FAMILIES:
        score = pd.DataFrame(np.nan, index=next(iter(pct.values())).index, columns=list(entity))
        avail = pd.DataFrame(0.0, index=score.index, columns=score.columns)
        for et, syms in by_entity.items():
            w = family_weights(et).get(fam, {})
            if not w:
                continue
            total_w = sum(w.values())
            num = pd.DataFrame(0.0, index=score.index, columns=syms)
            den = pd.DataFrame(0.0, index=score.index, columns=syms)
            for name, wt in w.items():
                if name not in pct:
                    continue
                x = pct[name][syms]
                present = x.notna()
                num += x.fillna(0.0) * wt
                den += present.astype("float64") * wt
            got = safe_div(num, den)
            share = safe_div(den, total_w)
            score[syms] = got.where(share >= min_available)
            avail[syms] = share
        fam_score[fam] = score
        fam_avail[fam] = avail
    return fam_score, fam_avail


def composite_score(fam_score: Mapping[str, pd.DataFrame], fam_avail: Mapping[str, pd.DataFrame],
                    weights: Mapping[str, float] | None = None,
                    min_total: float | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Weighted mean over the available families; the weight of missing families is redistributed.

    Returns (score 0-100, available share of the total weight). Below `min_total` the score is NaN
    ("Insufficient data") rather than a number built from one family.
    """
    weights = dict(C.SIGNAL_FAMILY_WEIGHTS if weights is None else weights)
    min_total = C.SIGNAL_MIN_TOTAL_WEIGHT if min_total is None else min_total
    index = next(iter(fam_score.values())).index
    cols = next(iter(fam_score.values())).columns
    num = pd.DataFrame(0.0, index=index, columns=cols)
    den = pd.DataFrame(0.0, index=index, columns=cols)
    for fam, wt in weights.items():
        s = fam_score[fam]
        ok = s.notna()
        num += s.fillna(0.0) * wt
        den += ok.astype("float64") * wt
    share = safe_div(den, sum(weights.values()))
    score = safe_div(num, den).where(share >= min_total)
    return score, share


def confidence_score(score: pd.DataFrame, total_share: pd.DataFrame, fam_score: Mapping[str, pd.DataFrame],
                     liquidity: Mapping[str, str] | None, entity: Mapping[str, str],
                     regime_series: pd.Series | None = None,
                     weights: Mapping[str, float] | None = None) -> pd.DataFrame:
    """0-100 confidence: data completeness, liquidity, agreement between families, regime alignment."""
    weights = dict(C.SIGNAL_FAMILY_WEIGHTS if weights is None else weights)
    liq = {"liquid": 1.0, "illiquid": 0.6, "untradeable": 0.3, "unknown": 0.3}
    # agreement: share of the available family weight whose score sits on the same side of 50 as the composite
    agree_num = pd.DataFrame(0.0, index=score.index, columns=score.columns)
    agree_den = pd.DataFrame(0.0, index=score.index, columns=score.columns)
    for fam, wt in weights.items():
        s = fam_score[fam]
        sign_ok = (s >= 50) == (score >= 50)
        agree_num += sign_ok.astype("float64").where(s.notna(), 0.0) * wt
        agree_den += s.notna().astype("float64") * wt
    agreement = safe_div(agree_num, agree_den).fillna(0.5)
    liq_vec = pd.Series({s: liq.get((liquidity or {}).get(s, "unknown"), 0.3) for s in score.columns})
    s = score.to_numpy(dtype="float64")
    a = np.full(s.shape, 0.8)
    if regime_series is not None:
        rg = regime_series.reindex(score.index)
        ro = (rg == "risk-on").to_numpy()[:, None]
        rf = (rg == "risk-off").to_numpy()[:, None]
        a[ro & (s >= 50)] = 1.0
        a[rf & (s < 50)] = 1.0
    align = a
    conf = 100.0 * (0.40 * total_share.fillna(0.0) + 0.20 * liq_vec.reindex(score.columns)
                    + 0.25 * agreement + 0.15 * align)
    return conf.where(score.notna()).clip(lower=0, upper=100)


# ===================================================================================== classes
def class_index(score: pd.Series | float) -> int:
    """0 avoid .. 4 strong bullish, -1 = no class (NaN)."""
    t = C.SIGNAL_CLASS_THRESHOLDS
    if isinstance(score, pd.Series):
        s = pd.to_numeric(score, errors="coerce")
        out = pd.Series(-1, index=s.index, dtype="int64")
        out[s >= t["strong_bullish"]] = 4
        out[(s >= t["bullish"]) & (s < t["strong_bullish"])] = 3
        out[(s >= t["bearish"]) & (s < t["bullish"])] = 2
        out[(s >= t["avoid"]) & (s < t["bearish"])] = 1
        out[s < t["avoid"]] = 0
        return out
    if score is None or (isinstance(score, float) and not math.isfinite(score)):
        return -1
    if score >= t["strong_bullish"]:
        return 4
    if score >= t["bullish"]:
        return 3
    if score >= t["bearish"]:
        return 2
    if score >= t["avoid"]:
        return 1
    return 0


def apply_hysteresis(score: pd.DataFrame, margin: float | None = None, sessions: int | None = None) -> pd.DataFrame:
    """Score panel -> class index panel with hysteresis (stops day-to-day flip-flopping).

    A class changes only when the score clears the boundary between the current and the new class by at least
    `margin` points, or when the new raw class has already held for `sessions` consecutive sessions.
    """
    margin = C.SIGNAL_HYSTERESIS_MARGIN if margin is None else margin
    sessions = C.SIGNAL_HYSTERESIS_SESSIONS if sessions is None else sessions
    t = C.SIGNAL_CLASS_THRESHOLDS
    upper = np.array([t["avoid"], t["bearish"], t["bullish"], t["strong_bullish"], np.inf])
    lower = np.array([-np.inf, t["avoid"], t["bearish"], t["bullish"], t["strong_bullish"]])
    s = score.to_numpy(dtype="float64")
    out = np.full(s.shape, -1, dtype="int64")
    cur = np.full(s.shape[1], -1, dtype="int64")
    prev_raw = np.full(s.shape[1], -1, dtype="int64")
    streak = np.zeros(s.shape[1], dtype="int64")
    for i in range(s.shape[0]):
        row = s[i]
        raw = np.full(s.shape[1], -1, dtype="int64")
        fin = np.isfinite(row)
        raw[fin & (row >= t["strong_bullish"])] = 4
        raw[fin & (row >= t["bullish"]) & (row < t["strong_bullish"])] = 3
        raw[fin & (row >= t["bearish"]) & (row < t["bullish"])] = 2
        raw[fin & (row >= t["avoid"]) & (row < t["bearish"])] = 1
        raw[fin & (row < t["avoid"])] = 0
        streak = np.where(raw == prev_raw, streak + 1, 1)
        prev_raw = raw
        fresh = (cur < 0) & (raw >= 0)
        cur = np.where(fresh, raw, cur)
        up = raw > cur
        down = (raw < cur) & (cur >= 0)
        cidx = np.clip(cur, 0, 4)
        beyond = (up & (row >= upper[cidx] + margin)) | (down & (row <= lower[cidx] - margin))
        held = (raw != cur) & (streak >= sessions) & (raw >= 0)
        cur = np.where((beyond | held) & (raw >= 0), raw, cur)
        # a stock that loses its score entirely (halted / no data) loses its class but keeps its state
        cur = np.where(fin, cur, -1)
        out[i] = cur
    return pd.DataFrame(out, index=score.index, columns=score.columns)


def days_in_class(classes: pd.DataFrame) -> pd.DataFrame:
    """Consecutive sessions (including today) the stock has held its current class; 0 when there is no class."""
    s = classes.to_numpy(dtype="int64")
    out = np.zeros(s.shape, dtype="int64")
    run = np.zeros(s.shape[1], dtype="int64")
    prev = np.full(s.shape[1], -2, dtype="int64")
    for i in range(s.shape[0]):
        run = np.where(s[i] == prev, run + 1, 1)
        prev = s[i]
        out[i] = np.where(s[i] >= 0, run, 0)
    return pd.DataFrame(out, index=classes.index, columns=classes.columns)


def regime_series(composite: pd.Series, vnindex: pd.Series, sma200: pd.Series,
                  risk_on: float | None = None, risk_off: float | None = None) -> pd.Series:
    """risk-on / neutral / risk-off from the breadth composite and VNINDEX vs its 200-day average."""
    risk_on = C.SIGNAL_REGIME_RISK_ON if risk_on is None else risk_on
    risk_off = C.SIGNAL_REGIME_RISK_OFF if risk_off is None else risk_off
    c = pd.to_numeric(composite, errors="coerce").reindex(vnindex.index)
    above = vnindex > sma200
    out = pd.Series("neutral", index=vnindex.index, dtype="object")
    out[(c >= risk_on) & above] = "risk-on"
    out[(c < risk_off) & ~above] = "risk-off"
    return out.where(c.notna(), "neutral")


def apply_caps(classes: pd.DataFrame, cap: pd.DataFrame) -> pd.DataFrame:
    """Cap a class at the value in `cap` (-1 = no cap). Critical warnings and untradeable stocks cap at Neutral (2)."""
    s = classes.to_numpy(dtype="int64")
    k = cap.reindex(index=classes.index, columns=classes.columns).fillna(-1).to_numpy(dtype="int64")
    use = (k >= 0) & (s >= 0)
    out = np.where(use, np.minimum(s, k), s)
    return pd.DataFrame(out, index=classes.index, columns=classes.columns)


def liquidity_gate_panel(classes: pd.DataFrame, tier: pd.Series, band: pd.Series,
                         halted: pd.Series, locked: pd.Series) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series]:
    """Apply the method 1.2.0 hard liquidity gate to one row of classes.

    Returns (gated classes, cap frame for `apply_caps`, per-symbol reason). L5 / illiquid band / halted / limit-locked
    caps at Neutral; L4 caps at Bullish. A bearish or avoid name is returned unchanged by `L.gate`, so the gate can
    never lift a class and never hides a thin name from the Risks list.
    """
    row = classes.to_numpy(dtype="int64")[0]
    caps = np.full(len(row), -1, dtype="int64")
    reasons: list[str | None] = [None] * len(row)
    for i, sym in enumerate(classes.columns):
        capped, reason = L.gate(int(row[i]), tier.get(sym), band.get(sym),
                                halted=bool(halted.get(sym, False)), limit_locked=bool(locked.get(sym, False)))
        if reason is not None:
            caps[i] = capped
            reasons[i] = reason
    cap_frame = pd.DataFrame(caps.reshape(1, -1), index=classes.index, columns=classes.columns)
    out = classes.copy()
    out.iloc[0] = np.minimum(row, np.where(caps >= 0, caps, row))
    return out, cap_frame, pd.Series(reasons, index=classes.columns, dtype="object")


def merge_caps(*frames: pd.DataFrame) -> pd.DataFrame:
    """Combine cap frames: -1 means "no cap", so the tightest real cap wins."""
    out = frames[0].to_numpy(dtype="int64").copy()
    for f in frames[1:]:
        k = f.reindex(index=frames[0].index, columns=frames[0].columns).fillna(-1).to_numpy(dtype="int64")
        out = np.where(out < 0, k, np.where(k < 0, out, np.minimum(out, k)))
    return pd.DataFrame(out, index=frames[0].index, columns=frames[0].columns)


def downgrade_for_regime(classes: pd.DataFrame, regime: pd.Series) -> pd.DataFrame:
    """In a risk-off market every bullish class moves down one level (strong bullish -> bullish, bullish -> neutral)."""
    off = (regime.reindex(classes.index) == "risk-off").to_numpy()
    s = classes.to_numpy(dtype="int64").copy()
    s[off] = np.where(s[off] >= 3, s[off] - 1, s[off])
    return pd.DataFrame(s, index=classes.index, columns=classes.columns)


# ===================================================================================== warnings
WARNING_SPECS: tuple[dict, ...] = (
    {"code": "BREAKDOWN_SMA200", "group": "Trend", "severity": "warning",
     "text": "Close fell below the 200-day average within the last 5 sessions on heavy volume."},
    {"code": "DEATH_CROSS", "group": "Trend", "severity": "warning",
     "text": "The 50-day average crossed below the 200-day average within the last 10 sessions."},
    {"code": "DRAWDOWN_DEEP", "group": "Trend", "severity": "warning",
     f"text": f"Close is at least {C.SIGNAL_DRAWDOWN_WARN:.0f}% below its 52-week high "
             f"({C.SIGNAL_DRAWDOWN_CRITICAL:.0f}% or more is critical)."},
    {"code": "VOL_SPIKE", "group": "Volatility", "severity": "warning",
     f"text": f"20-day volatility is more than {C.SIGNAL_VOL_SPIKE_RATIO:.1f}x the 60-day volatility."},
    {"code": "GAP_DOWN", "group": "Price action", "severity": "warning",
     f"text": f"The session opened at least {C.SIGNAL_GAP_DOWN_PCT:.0f}% below the previous close."},
    {"code": "FLOOR_HITS", "group": "Price action", "severity": "critical",
     f"text": f"{C.SIGNAL_FLOOR_HITS} or more limit-down sessions in the last 5 sessions."},
    {"code": "LOSING_STREAK", "group": "Price action", "severity": "info",
     f"text": f"{C.SIGNAL_LOSING_STREAK} or more consecutive lower closes."},
    {"code": "DISTRIBUTION", "group": "Money flow", "severity": "warning",
     "text": "On-balance volume fell while the price was flat: selling into strength."},
    {"code": "ILLIQUID", "group": "Liquidity", "severity": "warning",
     f"text": f"Median 20-session traded value is below {C.SIGNAL_MIN_ADV_VND / 1e9:.1f} billion VND."},
    {"code": "ZERO_VOLUME_DAYS", "group": "Liquidity", "severity": "warning",
     f"text": f"{C.SIGNAL_ILLIQ_ZERO_VOL_DAYS} or more zero-volume sessions in the last 20."},
    {"code": "LOW_LIQUIDITY", "group": "Liquidity", "severity": "warning",
     f"text": f"ADV20 is below {C.SIGNAL_LOW_LIQ_ADV_VND / 1e9:.1f} bn VND or {C.SIGNAL_LOW_LIQ_ADV_VOL:,} shares "
             f"a day: technical levels and volume signals are less reliable and slippage is higher."},
    {"code": "EXIT_RISK", "group": "Liquidity", "severity": "warning",
     f"text": f"Bearish or avoid with ADV20 below {C.SIGNAL_EXIT_RISK_ADV_VND / 1e9:.1f} bn VND: a position cannot "
             f"be exited in size without moving the price."},
    {"code": "LIQUIDITY_DRYING_UP", "group": "Liquidity", "severity": "warning",
     f"text": f"Median traded value over the last {C.LIQ_WINDOW} sessions is below "
             f"{C.LIQ_DRY_TREND:.0%} of the previous 120: the tape is thinning."},
    {"code": "VOLUME_CONCENTRATION", "group": "Liquidity", "severity": "warning",
     f"text": f"One session carried at least {C.LIQ_CONCENTRATION_WARN:.0%} of the volume in the last "
             f"{C.LIQ_WINDOW} sessions: the liquidity is a single print, not a continuous market."},
    {"code": "STALE_PRICE", "group": "Liquidity", "severity": "warning",
     f"text": f"The close was unchanged on {C.LIQ_STALE_DAYS_WARN} or more of the last {C.LIQ_WINDOW} sessions: "
             f"momentum and volatility are computed on non-trades."},
    {"code": "WIDE_SPREAD", "group": "Liquidity", "severity": "info",
     f"text": f"Estimated high-low spread is above {C.LIQ_WIDE_SPREAD_BPS:.0f} bps."},
    {"code": "LIMIT_LOCKED_FLOOR", "group": "Liquidity", "severity": "warning",
     f"text": f"Locked at the floor in the last {C.LIQ_LIMIT_LOCK_DAYS + 4} sessions: high equal to low, so a "
             f"position could not be closed."},
    {"code": "EXIT_DIFFICULT", "group": "Liquidity", "severity": "warning",
     f"text": f"A {C.LIQ_POSITION_VND / 1e9:.1f} bn VND position needs more than {C.LIQ_EXIT_WARN_DAYS:.0f} sessions "
             f"to exit at {C.LIQ_PARTICIPATION:.0%} of the daily traded value."},
    {"code": "MARKET_LIQUIDITY_DRY", "group": "Liquidity", "severity": "warning",
     f"text": f"Market-wide traded value is below the {C.LIQ_MARKET_THIN_PCT:.0f}th percentile of the last "
             f"{C.LIQ_MARKET_WINDOW} sessions. Raised once for the market, not per stock."},
    {"code": "HALTED", "group": "Status", "severity": "critical",
     f"text": f"No price bar in the last {C.SIGNAL_HALTED_SESSIONS} sessions."},
    {"code": "TRADING_STATUS", "group": "Status", "severity": "critical",
     "text": "Administrative trading status is not normal (not evaluated: the field is not collected yet)."},
    {"code": "LOSS_MAKING", "group": "Earnings", "severity": "warning",
     "text": "Trailing twelve-month net profit is negative."},
    {"code": "PROFIT_DECLINE", "group": "Earnings", "severity": "warning",
     f"text": f"Trailing twelve-month net profit fell {abs(C.SIGNAL_PROFIT_DECLINE_PCT):.0f}% or more year on year."},
    {"code": "MARGIN_COMPRESSION", "group": "Earnings", "severity": "warning",
     f"text": f"Net margin fell {C.SIGNAL_MARGIN_COMPRESSION_BP:.0f} basis points or more year on year "
             f"(non-financials)."},
    {"code": "NEGATIVE_EQUITY", "group": "Balance sheet", "severity": "critical",
     "text": "Parent equity is zero or negative."},
    {"code": "HIGH_LEVERAGE", "group": "Balance sheet", "severity": "warning",
     f"text": f"Liabilities exceed {C.SIGNAL_HIGH_LEVERAGE:.1f}x equity, or interest coverage is below "
             f"{C.SIGNAL_INTEREST_COVERAGE:.1f}x (non-financials)."},
    {"code": "EXTREME_VALUATION", "group": "Valuation", "severity": "info",
     f"text": f"P/E or P/B is above the {C.SIGNAL_EXTREME_VALUATION_PCT:.0f}th percentile of the stock's sector."},
    {"code": "STALE_FILING", "group": "Data", "severity": "info",
     f"text": f"The latest financial report is more than {C.STALE_FILING_DAYS} days old."},
    {"code": "DATA_GAP", "group": "Data", "severity": "info",
     "text": "A rule for this entity type could not be evaluated because the data is not available."},
)
WARNING_BY_CODE = {w["code"]: w for w in WARNING_SPECS}
CRITICAL = {w["code"] for w in WARNING_SPECS if w["severity"] == "critical"}


def warning_flags(c: pd.DataFrame, o: pd.DataFrame,
                  h: pd.DataFrame, l: pd.DataFrame, v: pd.DataFrame,
                  exchange: Mapping[str, str], entity: Mapping[str, str],
                  adv: pd.DataFrame, zero_days: pd.DataFrame, halted: pd.DataFrame,
                  adv_vol: pd.DataFrame | None = None,
                  fund: Mapping[str, Mapping[str, np.ndarray]] | None = None,
                  pe: pd.DataFrame | None = None, pb: pd.DataFrame | None = None,
                  sector_of: Mapping[str, str] | None = None) -> dict[str, pd.DataFrame]:
    """All warning rules as boolean panels (dates x symbols). `True` = the warning applies on that date."""
    flags: dict[str, pd.DataFrame] = {}
    sma50 = c.rolling(50, min_periods=50).mean()
    sma200 = c.rolling(200, min_periods=200).mean()
    vol_ratio = safe_div(v, v.rolling(20, min_periods=10).mean())
    below = c < sma200
    cross_dn = below & (c.shift(1) >= sma200.shift(1))
    flags["BREAKDOWN_SMA200"] = (cross_dn.astype("float64").rolling(5, min_periods=1).max().fillna(0) > 0) & (
        vol_ratio >= 1.5).fillna(False)
    death = (sma50 < sma200) & (sma50.shift(1) >= sma200.shift(1))
    flags["DEATH_CROSS"] = death.astype("float64").rolling(10, min_periods=1).max().fillna(0) > 0
    dd = (safe_div(c, c.rolling(C.TRADING_DAYS, min_periods=60).max()) - 1) * 100
    flags["DRAWDOWN_DEEP"] = (dd <= -C.SIGNAL_DRAWDOWN_WARN).fillna(False)
    hv20 = np.log(c.where(c > 0) / c.shift(1).where(c.shift(1) > 0)).rolling(20, min_periods=20).std(ddof=1) * math.sqrt(C.TRADING_DAYS) * 100
    hv60 = np.log(c.where(c > 0) / c.shift(1).where(c.shift(1) > 0)).rolling(60, min_periods=60).std(ddof=1) * math.sqrt(C.TRADING_DAYS) * 100
    flags["VOL_SPIKE"] = (safe_div(hv20, hv60) > C.SIGNAL_VOL_SPIKE_RATIO).fillna(False)
    flags["GAP_DOWN"] = (safe_div(o, c.shift(1)) - 1 <= -C.SIGNAL_GAP_DOWN_PCT / 100).fillna(False)
    chg = safe_div(c, c.shift(1)) - 1
    limit = pd.Series({s: C.SIGNAL_PRICE_LIMITS.get(exchange.get(s, ""), np.nan) for s in c.columns})
    floor = chg.le(-(limit - C.SIGNAL_LIMIT_TOLERANCE), axis=1)
    flags["FLOOR_HITS"] = (floor.astype("float64").rolling(5, min_periods=1).sum() >= C.SIGNAL_FLOOR_HITS)
    down = (chg < 0).astype("float64")
    # longest run of negative daily returns ending today
    streak = pd.DataFrame(0.0, index=down.index, columns=down.columns)
    run = np.zeros(down.shape[1])
    dv = down.to_numpy(dtype="float64")
    for i in range(dv.shape[0]):
        run = np.where(dv[i] > 0, run + 1, 0)
        streak.iloc[i] = run
    flags["LOSING_STREAK"] = streak >= C.SIGNAL_LOSING_STREAK
    obv = (np.sign(c.diff()).fillna(0) * v).fillna(0).cumsum()
    ret20 = safe_div(c, c.shift(20)) - 1
    flags["DISTRIBUTION"] = ((obv - obv.shift(20) < 0) & (ret20 >= -0.03)).fillna(False)
    flags["ILLIQUID"] = ((adv < C.SIGNAL_MIN_ADV_VND) | (zero_days >= C.SIGNAL_ILLIQ_ZERO_VOL_DAYS)).fillna(False)
    # LOW_LIQUIDITY is the milder, share-aware flag: it covers the 1.0-3.0 bn band and names whose value looks
    # adequate but whose share count is thin. EXIT_RISK needs the class, so it is added per row in the pipeline.
    low = (adv < C.SIGNAL_LOW_LIQ_ADV_VND).fillna(False)
    if adv_vol is not None:
        low = low | (adv_vol < C.SIGNAL_LOW_LIQ_ADV_VOL).fillna(False)
    flags["LOW_LIQUIDITY"] = low
    flags["ZERO_VOLUME_DAYS"] = (zero_days >= C.SIGNAL_ILLIQ_ZERO_VOL_DAYS).fillna(False)
    flags["HALTED"] = halted.fillna(False)
    if fund:
        ni = pd.DataFrame({s: fund.get(s, {}).get("ni_ttm", np.full(len(c), np.nan)) for s in c.columns}, index=c.index)
        nip = pd.DataFrame({s: fund.get(s, {}).get("ni_ttm_prev4", np.full(len(c), np.nan)) for s in c.columns}, index=c.index)
        eq = pd.DataFrame({s: fund.get(s, {}).get("equity", np.full(len(c), np.nan)) for s in c.columns}, index=c.index)
        liab = pd.DataFrame({s: fund.get(s, {}).get("liabilities", np.full(len(c), np.nan)) for s in c.columns}, index=c.index)
        rev = pd.DataFrame({s: fund.get(s, {}).get("rev_ttm", np.full(len(c), np.nan)) for s in c.columns}, index=c.index)
        revp = pd.DataFrame({s: fund.get(s, {}).get("rev_ttm_prev4", np.full(len(c), np.nan)) for s in c.columns}, index=c.index)
        flags["LOSS_MAKING"] = (ni <= 0).fillna(False)
        growth = (safe_div(ni, nip) - 1) * 100
        flags["PROFIT_DECLINE"] = (growth <= C.SIGNAL_PROFIT_DECLINE_PCT).fillna(False)
        margin = safe_div(ni, rev) * 100
        margin_p = safe_div(nip, revp) * 100
        nonfin = [s for s in c.columns if entity.get(s, "other") == "other"]
        # A holding company with almost no revenue can show a margin of thousands of percent; the comparison is only
        # meaningful when both periods have revenue and a plausible margin, otherwise the rule stays unevaluated.
        sane = (rev > 0) & (revp > 0) & margin.abs().le(500) & margin_p.abs().le(500)
        mc = ((margin - margin_p).le(-C.SIGNAL_MARGIN_COMPRESSION_BP / 100.0) & sane)
        flags["MARGIN_COMPRESSION"] = pd.DataFrame(False, index=c.index, columns=c.columns)
        if nonfin:
            flags["MARGIN_COMPRESSION"][nonfin] = mc[nonfin].fillna(False)
        flags["NEGATIVE_EQUITY"] = (eq <= 0).fillna(False)
        de = safe_div(liab, eq)
        op = pd.DataFrame({s: fund.get(s, {}).get("operating_profit_ttm", np.full(len(c), np.nan)) for s in c.columns}, index=c.index)
        ie = pd.DataFrame({s: fund.get(s, {}).get("interest_expense_ttm", np.full(len(c), np.nan)) for s in c.columns}, index=c.index)
        cover = safe_div(op, ie)
        high = (de > C.SIGNAL_HIGH_LEVERAGE) | ((cover < C.SIGNAL_INTEREST_COVERAGE) & (ie > 0))
        flags["HIGH_LEVERAGE"] = pd.DataFrame(False, index=c.index, columns=c.columns)
        if nonfin:
            flags["HIGH_LEVERAGE"][nonfin] = high[nonfin].fillna(False)
        # stale filings and data gaps
        stale = pd.DataFrame({s: fund.get(s, {}).get("_filing_age_days", np.full(len(c), np.nan)) for s in c.columns}, index=c.index)
        flags["STALE_FILING"] = (stale > C.STALE_FILING_DAYS).fillna(False)
        gap = pd.DataFrame(False, index=c.index, columns=c.columns)
        for s in c.columns:
            if entity.get(s) in ("bank", "insurance"):
                gap[s] = True     # NPL/NIM/CASA and underwriting splits are not in the data set
            elif not np.isfinite(ni[s].to_numpy(dtype="float64")).any():
                gap[s] = True     # no trailing profit at all, so no valuation/quality rule can run
        flags["DATA_GAP"] = gap
    if pe is not None and pb is not None and sector_of:
        extreme = pd.DataFrame(False, index=c.index, columns=c.columns)
        for sec_members in _sector_members(c.columns, sector_of, C.SIGNAL_SECTOR_MIN_MEMBERS):
            for src in (pe, pb):
                sub = src[sec_members]
                pct = sub.rank(axis=1, pct=True) * 100
                extreme[sec_members] = extreme[sec_members] | (pct > C.SIGNAL_EXTREME_VALUATION_PCT).fillna(False)
        flags["EXTREME_VALUATION"] = extreme
    return flags


def _sector_members(columns: Iterable[str], sector_of: Mapping[str, str], min_members: int) -> list[list[str]]:
    groups: dict[str, list[str]] = {}
    for s in columns:
        sec = sector_of.get(s)
        if sec and sec != C.UNCLASSIFIED:
            groups.setdefault(sec, []).append(s)
    return [v for v in groups.values() if len(v) >= min_members]


def _fmt_vnd(x: float | None) -> str:
    if x is None or not math.isfinite(x):
        return "-"
    for unit, suffix in ((1e12, "tn"), (1e9, "bn"), (1e6, "m")):
        if abs(x) >= unit:
            return f"{x / unit:,.1f} {suffix} VND"
    return f"{x:,.0f} VND"


def warning_details(symbol: str, flags: Mapping[str, pd.DataFrame], date: pd.Timestamp,
                    values: Mapping[str, pd.DataFrame], entity_type: str = "other") -> list[dict]:
    """Render the warnings that apply to one symbol on one date, with the numbers that triggered them."""
    out = []
    for code, panel in flags.items():
        if symbol not in panel.columns or date not in panel.index:
            continue
        if not bool(panel.at[date, symbol]):
            continue
        spec = WARNING_BY_CODE[code]

        def g(key: str) -> float | None:
            p = values.get(key)
            if p is None or symbol not in p.columns or date not in p.index:
                return None
            x = p.at[date, symbol]
            return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else float(x)

        cls_close, sma200, sma50 = g("close"), g("sma_200"), g("sma_50")
        text = spec["text"]
        value = None
        if code == "BREAKDOWN_SMA200":
            value = g("vol_ratio_20")
            text = f"Close {cls_close:.2f} fell below the 200-day average {sma200:.2f} on {value:.2f}x average volume." if None not in (cls_close, sma200, value) else text
        elif code == "DEATH_CROSS":
            text = f"The 50-day average {sma50:.2f} is below the 200-day average {sma200:.2f}." if None not in (sma50, sma200) else text
        elif code == "DRAWDOWN_DEEP":
            value = g("drawdown")
            text = f"Close is {abs(value):.1f}% below the 52-week high." if value is not None else text
        elif code == "VOL_SPIKE":
            value = g("hv_ratio")
            text = f"20-day volatility is {value:.2f}x the 60-day volatility." if value is not None else text
        elif code == "GAP_DOWN":
            value = g("gap_pct")
            text = f"The session opened {abs(value):.1f}% below the previous close." if value is not None else text
        elif code == "FLOOR_HITS":
            value = g("floor_hits")
            text = f"{int(value)} limit-down sessions in the last 5." if value is not None else text
        elif code == "LOSING_STREAK":
            value = g("down_streak")
            text = f"{int(value)} consecutive lower closes." if value is not None else text
        elif code == "DISTRIBUTION":
            value = g("ret_20")
            text = f"On-balance volume fell over 20 sessions while the price moved {value:+.1f}%." if value is not None else text
        elif code == "ILLIQUID":
            # Two independent routes set this flag: low traded value, or too many sessions without a trade. The text
            # must name the route that actually fired, otherwise it reads "traded value is 2.6 bn" next to a 1 bn rule.
            value = g("adv20")
            z = g("zero_volume_days")
            if value is not None and value < C.SIGNAL_MIN_ADV_VND:
                text = f"Median 20-session traded value is {_fmt_vnd(value)}."
            elif z is not None:
                text = f"Only {int(20 - z)} of the last 20 sessions had a trade (median traded value {_fmt_vnd(value)})."
            else:
                text = f"Median 20-session traded value is {_fmt_vnd(value)}." if value is not None else text
        elif code == "ZERO_VOLUME_DAYS":
            value = g("zero_volume_days")
            text = f"{int(value)} zero-volume sessions in the last 20." if value is not None else text
        elif code == "LOW_LIQUIDITY":
            value = g("adv20")
            vol = g("adv20_vol")
            if value is not None and vol is not None:
                text = (f"ADV20 is {_fmt_vnd(value)} ({vol:,.0f} shares a day): inside the "
                        f"{C.SIGNAL_LOW_LIQ_ADV_VND / 1e9:.0f} bn caution band.")
            elif value is not None:
                text = f"ADV20 is {_fmt_vnd(value)}."
        elif code == "EXIT_RISK":
            value = g("adv20")
            text = (f"Bearish or avoid with ADV20 of {_fmt_vnd(value)}: too thin to exit a position in size."
                    if value is not None else text)
        elif code == "HALTED":
            value = g("sessions_since_bar")
            text = f"No price bar in the last {int(value)} sessions." if value is not None else text
        elif code == "LOSS_MAKING":
            value = g("ni_ttm")
            text = f"Trailing twelve-month net profit is {_fmt_vnd(value)}." if value is not None else text
        elif code == "PROFIT_DECLINE":
            value = g("ni_growth_yoy")
            text = f"Trailing twelve-month net profit fell {abs(value):.1f}% year on year." if value is not None else text
        elif code == "MARGIN_COMPRESSION":
            value = g("margin_trend")
            text = f"Net margin fell {abs(value) * 100:.0f} basis points year on year." if value is not None else text
        elif code == "NEGATIVE_EQUITY":
            value = g("equity")
            text = f"Parent equity is {_fmt_vnd(value)}." if value is not None else text
        elif code == "HIGH_LEVERAGE":
            value = g("de_ratio")
            cover = g("interest_coverage")
            if value is not None and value > C.SIGNAL_HIGH_LEVERAGE:
                text = f"Liabilities are {value:.1f}x equity."
            elif cover is not None:
                value = cover
                text = f"Operating profit covers interest expense {cover:.2f}x."
        elif code == "EXTREME_VALUATION":
            text = spec["text"]
        elif code == "DATA_GAP":
            if entity_type == "bank":
                text = ("Bank rule set: NPL, NIM, CASA and loan-loss coverage are not in the data, so a low P/B "
                        "may be a book-value trap.")
            elif entity_type == "insurance":
                text = ("Underwriting profit and technical reserves are not split out in the data, so P/B and ROE "
                        "are the only usable measures.")
            else:
                text = ("No trailing twelve-month profit in the stored statements: the valuation and quality "
                        "factors cannot be computed and the score rests on technical data only.")
        elif code == "STALE_FILING":
            value = g("filing_age_days")
            text = f"The latest financial report is {int(value)} days old." if value is not None else text
        out.append({"code": code, "severity": spec["severity"], "text": text,
                    "value": None if value is None else round(float(value), 4)})
    out.sort(key=lambda w: ({"critical": 0, "warning": 1, "info": 2}[w["severity"]], w["code"]))
    return out


# ===================================================================================== setups
SETUP_SPECS: tuple[dict, ...] = (
    {"code": "BREAKOUT", "label": "Breakout",
     "text": "Close above the prior 55-session high on volume at least 1.5x its 20-session average, with ADX rising."},
    {"code": "PULLBACK_IN_UPTREND", "label": "Pullback in uptrend",
     "text": "Intact uptrend (SMA50 above SMA200), price back to its 20/50-day average, RSI 40-55, MACD improving."},
    {"code": "TREND_REVERSAL_UP", "label": "Trend reversal up",
     "text": "Close crossed above a rising SMA50 and Supertrend flipped to bullish."},
    {"code": "OVERSOLD_BOUNCE", "label": "Oversold bounce",
     "text": "Oversold on RSI or the lower Bollinger band and now an up close on above-average volume (counter-trend)."},
    {"code": "ACCUMULATION", "label": "Accumulation",
     "text": "OBV rising, MFI above 60 and the price flat within 3% over 20 sessions."},
    {"code": "NEW_52W_HIGH", "label": "New 52-week high", "text": "Close at a new 252-session high."},
    {"code": "RS_LEADER", "label": "Relative-strength leader", "text": "Top decile of 50-session relative strength above the 200-day average."},
)


def setup_flags(last: Mapping[str, pd.Series], rs50_pct: pd.Series | None = None) -> dict[str, pd.Series]:
    """Setup tags for one date. `last` maps panel names to the latest row (Series indexed by symbol)."""
    def s(key: str) -> pd.Series:
        v = last.get(key)
        if v is None:
            return pd.Series(np.nan, index=next(iter(last.values())).index, dtype="float64")
        return pd.to_numeric(v, errors="coerce")

    c, sma20, sma50, sma200 = s("close"), s("sma_20"), s("sma_50"), s("sma_200")
    rsi, volr, adx, adx5 = s("rsi_14"), s("vol_ratio_20"), s("adx_14"), s("adx_5")
    hist, hist1 = s("macd_hist"), s("macd_hist_1")
    prior55, prior252 = s("prior_high_55"), s("prior_high_252")
    bb_low, ret60 = s("bb_lower"), s("ret_60")
    st_dir, st_prev = s("supertrend_dir"), s("supertrend_1")
    sma50_prev = s("sma_50_1")
    obv_slope, mfi, ret20 = s("obv_slope20"), s("mfi_14"), s("ret_20")
    prev_close, prev_rsi, prev_bb = s("close_1"), s("rsi_14_1"), s("bb_lower_1")
    out: dict[str, pd.Series] = {}
    out["BREAKOUT"] = (c > prior55) & (volr >= 1.5) & (adx > adx5)
    out["PULLBACK_IN_UPTREND"] = ((sma50 > sma200) & (c.between(sma50 * 0.97, sma50 * 1.01) | c.between(sma20 * 0.97, sma20 * 1.01))
                                  & rsi.between(40, 55) & (ret60 >= 10) & (hist > hist1))
    out["TREND_REVERSAL_UP"] = (c > sma50) & (s("sma_50_1").notna()) & (s("close_1") <= sma50_prev) & (sma50 > sma50_prev) & (st_dir > 0) & (st_prev < 0)
    out["OVERSOLD_BOUNCE"] = ((prev_rsi < 30) | (s("close_1") < prev_bb)) & (c > prev_close) & (volr > 1)
    out["ACCUMULATION"] = (obv_slope > 0) & (mfi > 60) & (ret20.abs() <= 3)
    # "new high" = above the highest close of the *previous* 252 sessions (a flat line is never a new high)
    out["NEW_52W_HIGH"] = c > prior252
    rs = rs50_pct if rs50_pct is not None else pd.Series(np.nan, index=c.index, dtype="float64")
    out["RS_LEADER"] = (rs.reindex(c.index) >= 90) & (c > sma200)
    return {k: v.fillna(False).astype(bool) for k, v in out.items()}


def setup_context(panels: Mapping[str, pd.DataFrame]) -> dict[str, pd.Series]:
    """Latest-row context for `setup_flags`, including the one-session and five-session lagged values it uses."""
    keys = ("close", "sma_20", "sma_50", "sma_200", "rsi_14", "vol_ratio_20", "adx_14", "macd_hist",
            "prior_high_55", "prior_high_252", "high_252", "bb_lower", "ret_60", "supertrend_dir",
            "obv_slope20", "mfi_14", "ret_20")
    ctx: dict[str, pd.Series] = {}
    for k in keys:
        if k in panels and len(panels[k]):
            ctx[k] = panels[k].iloc[-1]
    for k in ("close", "sma_50", "rsi_14", "bb_lower", "macd_hist", "supertrend_dir"):
        if k in panels and len(panels[k]) > 1:
            ctx[f"{k}_1"] = panels[k].iloc[-2]
    if "adx_14" in panels and len(panels["adx_14"]) > 5:
        ctx["adx_5"] = panels["adx_14"].iloc[-6]
    return ctx


# ===================================================================================== validation metrics
def forward_return(c: pd.DataFrame, h: int) -> pd.DataFrame:
    """Close-to-close return over the next h sessions (backtest only: deliberately looks forward)."""
    return safe_div(c.shift(-h), c) - 1


def forward_max_drawdown(c: pd.DataFrame, h: int) -> pd.DataFrame:
    """Worst close-to-close move inside the next h sessions after each date (negative).

    Rolling minimum over the *next* h bars, i.e. the window is reversed, rolled and reversed back, then shifted
    one bar so that the current close is excluded. Vectorised on purpose: the row-wise version over the full
    4,000 x 1,500 grid is both slow and memory-hungry.
    """
    fut_min = c.iloc[::-1].rolling(h, min_periods=1).min().iloc[::-1].shift(-1)
    return safe_div(fut_min, c) - 1


def spearman_ic(score_row: pd.Series, fwd_row: pd.Series, min_names: int | None = None) -> float:
    """Spearman rank correlation between one date's scores and forward returns (NaN when too few names)."""
    d = pd.concat([pd.to_numeric(score_row, errors="coerce"), pd.to_numeric(fwd_row, errors="coerce")], axis=1).dropna()
    if len(d) < (C.SIGNAL_BACKTEST_MIN_NAMES if min_names is None else min_names):
        return float("nan")
    r1, r2 = d.iloc[:, 0].rank(), d.iloc[:, 1].rank()
    if r1.std() == 0 or r2.std() == 0:
        return float("nan")
    return float(np.corrcoef(r1, r2)[0, 1])


def newey_west_t(x: Sequence[float], lags: int) -> float:
    """t-statistic of the mean with Newey-West (Bartlett) standard errors; overlapping horizons need this."""
    a = np.asarray([v for v in x if v is not None and np.isfinite(v)], dtype="float64")
    n = len(a)
    if n < 3:
        return float("nan")
    mu = a.mean()
    d = a - mu
    gamma0 = float((d * d).mean())
    var = gamma0
    for k in range(1, min(lags, n - 1) + 1):
        w = 1.0 - k / (lags + 1.0)
        gamma = float((d[k:] * d[:-k]).mean())
        var += 2.0 * w * gamma
    var = max(var, 0.0)
    se = math.sqrt(var / n)
    return float(mu / se) if se > 0 else float("nan")


def decile_stats(score_row: pd.Series, fwd_row: pd.Series, deciles: int = 10) -> dict[str, float] | None:
    """Mean forward return per score decile (1 = lowest score) for one date."""
    d = pd.concat([pd.to_numeric(score_row, errors="coerce").rename("s"),
                   pd.to_numeric(fwd_row, errors="coerce").rename("r")], axis=1).dropna()
    if len(d) < C.SIGNAL_BACKTEST_MIN_NAMES:
        return None
    d["q"] = pd.qcut(d["s"].rank(method="first"), deciles, labels=False) + 1
    means = d.groupby("q")["r"].mean()
    return {f"d{int(k)}": float(v) for k, v in means.items()}


def net_cost_return(gross: float, side: str = "roundtrip") -> float:
    """Subtract the assumed trading costs (config, labelled as assumptions) from a return."""
    bps = C.SIGNAL_COST_BROKERAGE_BPS * (2 if side == "roundtrip" else 1) + C.SIGNAL_COST_SELL_TAX_BPS
    return gross - bps / 10_000.0


def S_CLASS_NAME(cap: int) -> str:
    """Class name for a class index (used in the method block, e.g. the L4 cap -> "bullish")."""
    return CLASSES[int(cap)] if 0 <= int(cap) < len(CLASSES) else ""


def method_dict() -> dict:
    """The exact method block written into every output file (weights, thresholds, parameters)."""
    return {
        "version": C.SIGNAL_METHOD_VERSION,
        "family_weights": dict(C.SIGNAL_FAMILY_WEIGHTS),
        "family_min_available": C.SIGNAL_FAMILY_MIN_AVAILABLE,
        "min_total_weight": C.SIGNAL_MIN_TOTAL_WEIGHT,
        "class_thresholds": dict(C.SIGNAL_CLASS_THRESHOLDS),
        "hysteresis": {"margin_points": C.SIGNAL_HYSTERESIS_MARGIN, "sessions": C.SIGNAL_HYSTERESIS_SESSIONS},
        "liquidity": {"window": C.LIQ_WINDOW, "average": "simple",
                      "min_adv_vnd": C.SIGNAL_MIN_ADV_VND, "untradeable_adv_vnd": C.SIGNAL_UNTRADEABLE_ADV_VND,
                      "zero_volume_days": C.SIGNAL_ILLIQ_ZERO_VOL_DAYS,
                      "bands": {"illiquid": {"adv_vnd": C.LIQ_ILLIQ_ADV_VND, "adv_vol": C.LIQ_ILLIQ_ADV_VOL,
                                             "zero_volume_days": C.LIQ_ILLIQ_ZERO_DAYS},
                                "tradeable": {"adv_vnd": C.LIQ_TRADE_ADV_VND, "adv_vol": C.LIQ_TRADE_ADV_VOL},
                                "institutional": {"adv_vnd": C.LIQ_INST_ADV_VND, "adv_vol": C.LIQ_INST_ADV_VOL}},
                      "opportunity_gate": {"adv_vnd": C.SIGNAL_OPP_ADV_VND, "adv_vol": C.SIGNAL_OPP_ADV_VOL,
                                           "max_zero_volume_days": C.SIGNAL_OPP_MAX_ZERO_DAYS},
                      "low_band_confidence": {"multiplier": C.SIGNAL_LOW_LIQ_CONF_MULT, "cap": C.SIGNAL_LOW_LIQ_CONF_CAP},
                      "false_breakout_guard": {"adv_vnd": C.SIGNAL_FBREAK_ADV_VND, "damp": C.SIGNAL_FBREAK_DAMP,
                                               "factors": ["volume_pressure", "obv_slope20"]},
                      "exit_risk_adv_vnd": C.SIGNAL_EXIT_RISK_ADV_VND,
                      "tiers": {"basis": "20-session median traded value (VND), same lines on HOSE, HNX and UPCOM",
                                "edges_vnd": {name: edge for name, edge in C.LIQ_TIER_EDGES_VND},
                                "l5_below": C.LIQ_TIER_EDGES_VND[-1][1],
                                "distribution": "docs/LIQUIDITY_SCAN.md (measured 2026-12-18 before the lines froze)"},
                      "gate": {"block_to_neutral": {"tiers": list(C.LIQ_GATE_BLOCK_TIERS), "bands": ["illiquid"],
                                                     "halted": True, "limit_locked": True},
                               "cap_at_bullish": {t: S_CLASS_NAME(c) for t, c in C.LIQ_GATE_CAP_TIERS.items()},
                               "note": "the gate caps a class and records class_before_gate + gate_reason; it never "
                                       "lifts one, and the score is untouched"},
                      "position": {"size_vnd": C.LIQ_POSITION_VND, "participation": C.LIQ_PARTICIPATION,
                                    "impact_coef": C.LIQ_IMPACT_COEF,
                                    "assumption": "ASSUMPTION - VERIFY: position size, participation cap and the sqrt "
                                                    "impact coefficient are not exchange-published values"},
                      "costs_assumed": {"brokerage_per_side_bps": C.SIGNAL_COST_BROKERAGE_BPS,
                                         "sell_tax_bps": C.SIGNAL_COST_SELL_TAX_BPS,
                                         "net_score": f"score - min({C.LIQ_SCORE_MAX_PENALTY:.0f}, "
                                                        f"cost_bps / {C.LIQ_SCORE_BPS_PER_POINT:.0f}) points"},
                      "market_regime": {"window": C.LIQ_MARKET_WINDOW, "thin_pct": C.LIQ_MARKET_THIN_PCT,
                                         "ample_pct": C.LIQ_MARKET_AMPLE_PCT,
                                         "states": ["ample", "normal", "thin"]},
                      "warnings": ["ILLIQUID", "LOW_LIQUIDITY", "LIQUIDITY_DRYING_UP", "VOLUME_CONCENTRATION",
                                    "STALE_PRICE", "WIDE_SPREAD", "LIMIT_LOCKED_FLOOR", "EXIT_DIFFICULT",
                                    "MARKET_LIQUIDITY_DRY"],
                      "liquidity_is_not_alpha": True},
        "eligibility": {"min_bars_full": C.SIGNAL_MIN_BARS_FULL, "min_bars_technical": C.SIGNAL_MIN_BARS_TECHNICAL,
                        "halted_sessions": C.SIGNAL_HALTED_SESSIONS},
        "price_limits": dict(C.SIGNAL_PRICE_LIMITS),
        "price_limits_note": "verify against current exchange rules; limits are config values, not exchange lookups",
        "warnings": {w["code"]: {"severity": w["severity"], "group": w["group"], "text": w["text"]} for w in WARNING_SPECS},
        "setups": {s["code"]: {"label": s["label"], "text": s["text"]} for s in SETUP_SPECS},
        "entity_weights": {e: FINANCIAL_VALUE_WEIGHTS.get(e, {}) for e in ENTITY_TYPES},
        "factors": [{"name": f.name, "family": f.family, "direction": f.direction, "weight": f.weight,
                     "label": f.label, "definition": f.definition} for f in FACTORS],
        "validation": {"horizons": list(C.SIGNAL_BACKTEST_HORIZONS),
                       "costs_bps": {"brokerage_per_side": C.SIGNAL_COST_BROKERAGE_BPS,
                                     "sell_tax": C.SIGNAL_COST_SELL_TAX_BPS}},
        "notes": ["Percentile ranks are computed inside the eligible universe on each date after winsorising at the "
                  "1st/99th percentile.",
                  "Sector-relative ranks are used where a sector has at least 8 eligible members; 'Unclassified' is "
                  "never treated as a sector.",
                  "Market capitalisation uses today's share count with adjusted prices (same convention as the "
                  "Valuation tab), so historical P/E and P/B are indicative before 2020.",
                  "A bearish class means avoid or reduce: there is no retail short selling in Vietnam.",
                  "Liquidity is measured with a 20-session simple average of traded value and of share volume for the "
                  "Screener column and the Opportunity gate; the 1.2.0 tier reads the 20-session MEDIAN, because "
                  "inside one name the mean is 1.3x the median and 46x at p99 (docs/LIQUIDITY_SCAN.md).",
                  "The 1.2.0 gate is a cap and never a lift: L5, an illiquid band, a halt or a floor lock caps the "
                  "class at Neutral, L4 at Bullish, and the row keeps class_before_gate and gate_reason so the UI can "
                  "show both numbers.",
                  "Liquidity is information, not an alpha weight: no liquidity metric enters the composite score. "
                  "net_score is a documented cost penalty for display and ranking, and it never changes a class.",
                  "Position size (1 bn VND), participation (10%) and the square-root impact coefficient are "
                  "ASSUMPTIONS - VERIFY; they feed days_to_exit, the costs and net_score only.",
                  "The score is not moved by liquidity: bands gate the Opportunities list, damp the two volume factors "
                  "when a volatility spike happens on a thin tape, and adjust confidence. A warning never silently "
                  "changes the class.",
                  "Not investment advice and not a prediction."],
    }
