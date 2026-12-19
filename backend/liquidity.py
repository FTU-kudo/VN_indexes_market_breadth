# backend/liquidity.py
"""Liquidity metrics shared by the indicator snapshot (Screener) and the signal engine.

One definition, two consumers. The Screener reads the three numbers straight off `data/indicators/snapshot_stocks.json`
(`adv20_val_bn`, `adv20_vol`, `zero_vol_days_20`); the signal engine recomputes the same series over the full price
window and uses them to gate the Opportunities list, to penalise confidence and to raise the liquidity warnings.

**Units.** Prices are stored in thousand VND (`config.PRICE_UNIT_VND = 1000`), so daily traded value is
`close x 1,000 x volume` VND. `adv_value()` returns VND; `adv_value_bn()` returns billion VND.

**Window.** Every metric is a *simple* 20-session average (not a median) with `min_periods = window`, so a symbol
with fewer than 20 sessions has `NaN` rather than a partial average. The signal engine's ranking eligibility already
requires 60 bars, so in practice the metric exists wherever it is used.

**Bands** (Vietnamese market reference thresholds, `config.LIQ_*`):

| band | rule |
|---|---|
| `institutional` | ADV20 value >= 20.0 bn VND and ADV20 volume >= 300k shares |
| `tradeable` | value >= 3.0 bn VND and volume >= 100k shares |
| `low` | value 1.0-3.0 bn VND or volume 50k-100k shares (retail caution zone) |
| `illiquid` | value < 1.0 bn VND, volume < 50k shares, or >= 3 zero-volume sessions in 20 |
| `unknown` | any input is missing |

The hard filter is applied last and wins: a stock that trades 2 bn VND but only 30k shares a day is `illiquid`, not
`low`. `tradeable`/`institutional` are value-and-volume statements; the zero-volume test only forces `illiquid` at
>= 3 sessions, so 1-2 dead sessions inside 20 do not by themselves demote a genuinely liquid name.
"""
from __future__ import annotations

import math
from typing import Mapping

import numpy as np
import pandas as pd

from . import config as C


def adv_value(close, volume, window: int | None = None, unit: float | None = None):
    """ADV20 in VND: SMA(close x 1,000 x volume, 20). Works on a Series or a whole date x symbol panel."""
    window = C.LIQ_WINDOW if window is None else int(window)
    unit = C.PRICE_UNIT_VND if unit is None else float(unit)
    return (close * unit * volume).rolling(window, min_periods=window).mean()


def adv_value_bn(close, volume, window: int | None = None, unit: float | None = None):
    """ADV20 in billion VND - the number the Screener column and the Signals `ADV20` column show."""
    return adv_value(close, volume, window=window, unit=unit) / 1e9


def adv_volume(volume, window: int | None = None):
    """ADV20 volume: SMA(shares, 20)."""
    window = C.LIQ_WINDOW if window is None else int(window)
    return volume.rolling(window, min_periods=window).mean()


def zero_volume_days(volume, window: int | None = None):
    """Count of sessions in the last `window` with no trade (volume <= 0 or missing)."""
    window = C.LIQ_WINDOW if window is None else int(window)
    dead = volume.fillna(0) <= 0
    return dead.astype("float64").rolling(window, min_periods=window).sum()


def classify(adv_vnd, adv_vol, zero_days):
    """Liquidity band per symbol. Series in -> Series out; DataFrames in -> DataFrame out."""
    frame = isinstance(adv_vnd, pd.DataFrame)

    def num(x):
        if isinstance(x, pd.DataFrame):
            return x.astype("float64")
        if isinstance(x, pd.Series):
            return pd.to_numeric(x, errors="coerce")
        return pd.Series([float(x)])

    a, v, z = num(adv_vnd), num(adv_vol), num(zero_days)
    illiquid = (a < C.LIQ_ILLIQ_ADV_VND) | (v < C.LIQ_ILLIQ_ADV_VOL) | (z >= C.LIQ_ILLIQ_ZERO_DAYS)
    institutional = (a >= C.LIQ_INST_ADV_VND) & (v >= C.LIQ_INST_ADV_VOL)
    tradeable = (a >= C.LIQ_TRADE_ADV_VND) & (v >= C.LIQ_TRADE_ADV_VOL)
    if frame:
        band = pd.DataFrame("low", index=a.index, columns=a.columns, dtype="object")
    else:
        band = pd.Series("low", index=a.index, dtype="object")
    band[tradeable.fillna(False)] = "tradeable"
    band[institutional.fillna(False)] = "institutional"
    band[illiquid.fillna(False)] = "illiquid"
    band[(a.isna() | v.isna() | z.isna())] = "unknown"
    return band


def band_rank(band: str) -> int:
    """0 = illiquid .. 4 = institutional, for sorting and tests. Unknown sorts with illiquid."""
    return {"illiquid": 0, "low": 1, "tradeable": 2, "institutional": 3, "unknown": 0}.get(str(band), 0)


# =====================================================================================================
# Method 1.2.0 — the liquidity tier, the gate, and the metrics behind them
# =====================================================================================================
# Everything below is pure: no file I/O, no vendor names, no look-ahead. Series in -> Series out, and a date x symbol
# DataFrame works too because every operation is a row-wise rolling window. `docs/LIQUIDITY_SCAN.md` measured the
# distribution these thresholds were frozen against; `docs/LIQUIDITY.md` documents them for the site.
def traded_value(close, volume, unit: float | None = None):
    """Daily traded value in VND: `close x 1,000 x volume`. Volume is raw shares, price is adjusted (see docs)."""
    unit = C.PRICE_UNIT_VND if unit is None else float(unit)
    return close * unit * volume


def traded_days(volume):
    """True on a session with a trade (volume > 0). The rows that fake a flat return on a dormant name."""
    return volume.fillna(0) > 0


def median_value(close, volume, window: int | None = None, unit: float | None = None):
    """Rolling MEDIAN of daily traded value in VND, zeros included. This is the series the tier reads."""
    window = C.LIQ_WINDOW if window is None else int(window)
    return traded_value(close, volume, unit).rolling(window, min_periods=window).median()


def mean_value(close, volume, window: int | None = None, unit: float | None = None):
    """The 1.1.0 definition (simple average). Kept because the Screener column and the old gate read it."""
    return adv_value(close, volume, window=window, unit=unit)


def stale_days(close, window: int | None = None):
    """Unchanged closes inside the last `window` sessions: a flat print is a non-trade, not a quiet day."""
    window = C.LIQ_WINDOW if window is None else int(window)
    flat = (close.diff() == 0).astype("float64")
    return flat.rolling(window, min_periods=window).sum()


def amihud(close, volume, window: int | None = None, unit: float | None = None):
    """Amihud illiquidity: mean of |return| / traded value, traded sessions only.

    The mean sits at 0 for most of this market (many zero-return days), so it is only ever used through a rank or as
    a display number - never as a level. Zero-volume sessions are dropped instead of counted as perfectly liquid.
    """
    window = C.LIQ_WINDOW if window is None else int(window)
    tv = traded_value(close, volume, unit).where(lambda x: x > 0)
    ret = close.pct_change().abs()
    return (ret / tv).rolling(window, min_periods=window).mean()


def corwin_schultz_spread(high, low, window: int | None = None):
    """Median Corwin-Schultz (2012) high-low spread estimate in basis points, using only sessions t-1 and t.

    beta  = ln(H_t/L_t)^2 + ln(H_{t-1}/L_{t-1})^2
    gamma = ln(max(H_t, H_{t-1}) / min(L_t, L_{t-1}))^2
    alpha = (sqrt(2 beta) - sqrt(beta)) / (3 - 2 sqrt 2) - sqrt(gamma / (3 - 2 sqrt 2))
    S     = 2 (e^alpha - 1) / (1 + e^alpha)

    Daily estimates are clamped at 0 (CS's own convention) before the median, so a dormant name reads as "no estimate"
    rather than as a suspiciously tight spread: its high equals its low for weeks, which makes beta tiny and alpha
    negative. `docs/LIQUIDITY_SCAN.md` §4.3 records that behaviour; the flag keys on the upper tail, not the median.
    """
    window = C.LIQ_WINDOW if window is None else int(window)
    k = 3.0 - 2.0 * math.sqrt(2.0)
    ln_hl = np.log((high / low).where(lambda x: x > 0))
    beta = ln_hl.pow(2) + ln_hl.shift(1).pow(2)
    hi = high.where(high >= high.shift(1), high.shift(1))
    lo = low.where(low <= low.shift(1), low.shift(1))
    gamma = np.log((hi / lo).where(lambda x: x > 0)).pow(2)
    alpha = (np.sqrt(2.0 * beta) - np.sqrt(beta)) / k - np.sqrt((gamma / k).clip(lower=0.0))
    spread = 2.0 * (np.exp(alpha) - 1.0) / (1.0 + np.exp(alpha))
    spread = spread.clip(lower=0.0) * 10_000.0        # bps
    return spread.rolling(window, min_periods=window).median()


def volume_concentration(volume, window: int | None = None):
    """Share of the window's volume printed by its single busiest session (1.0 = one session is the whole window)."""
    window = C.LIQ_WINDOW if window is None else int(window)
    w = volume.rolling(window, min_periods=window)
    total = w.sum()
    return (w.max() / total.where(total > 0)).clip(upper=1.0)


def volume_cv(volume, window: int | None = None):
    """Coefficient of variation of volume: how lumpy the tape is, scale-free."""
    window = C.LIQ_WINDOW if window is None else int(window)
    w = volume.rolling(window, min_periods=window)
    return w.std(ddof=1) / w.mean().where(lambda x: x > 0)


def trend_ratio(near, far):
    """near / far with a zero or missing denominator turned into NaN (a drying tape is a ratio, not a level)."""
    return (near / far.where(lambda x: x > 0)).replace([np.inf, -np.inf], np.nan)


def limit_frame(columns, exchange, limits: Mapping[str, float] | None = None):
    """Daily price limit per column as a single-row DataFrame, ready to broadcast against a panel."""
    limits = C.SIGNAL_PRICE_LIMITS if limits is None else limits
    return pd.DataFrame([[limits.get(str(exchange.get(s, "")), np.nan) for s in columns]], columns=list(columns))


def limit_locks(high, low, close, prev_close, limit, tolerance: float | None = None, volume=None):
    """Sessions locked at the floor: the close hit the limit down and high == low, i.e. there was no way out.

    A plain limit-down close is not a lock - buyers came back inside the band. Only a session with no range at all
    means the queue was one-sided, which is what stops a position from being closed. When `volume` is given the session
    must also have traded: a dormant symbol prints an unchanged high, low and close for weeks without anyone queuing.
    """
    tolerance = C.SIGNAL_LIMIT_TOLERANCE if tolerance is None else float(tolerance)
    chg = (close / prev_close.where(prev_close > 0)) - 1.0
    if isinstance(limit, pd.DataFrame):
        per_symbol = limit.iloc[0].reindex(close.columns).astype("float64") if len(limit) else None
    elif isinstance(limit, pd.Series):
        per_symbol = limit.reindex(close.columns).astype("float64")
    else:
        per_symbol = pd.Series(float(limit), index=close.columns, dtype="float64")
    if per_symbol is None:
        lim = pd.DataFrame(np.nan, index=close.index, columns=close.columns)
    else:
        lim = pd.DataFrame(np.tile(per_symbol.to_numpy(dtype="float64"), (len(close.index), 1)),
                           index=close.index, columns=close.columns)
    at_floor = chg.le(-(lim - tolerance))
    no_range = (high - low).abs().le(1e-12) & high.notna()
    if volume is not None:
        no_range = no_range & (pd.DataFrame(volume, index=close.index, columns=close.columns) > 0).fillna(False)
    return (at_floor & no_range).astype("float64")


def lock_count(high, low, close, prev_close, limit, sessions: int = 5, volume=None):
    """Limit-locked sessions in the last `sessions` (0 on a name that trades normally)."""
    return limit_locks(high, low, close, prev_close, limit, volume=volume).rolling(sessions, min_periods=1).sum()


def days_to_exit(value_vnd, position: float | None = None, participation: float | None = None) -> float:
    """Sessions needed to sell `position` VND at `participation` of the daily traded value. inf when nothing trades."""
    position = C.LIQ_POSITION_VND if position is None else float(position)
    participation = C.LIQ_PARTICIPATION if participation is None else float(participation)
    if value_vnd is None or not np.isfinite(value_vnd) or value_vnd <= 0 or participation <= 0:
        return math.inf
    return float(position) / (participation * float(value_vnd))


def capacity_vnd(value_vnd, participation: float | None = None) -> float:
    """How much can be traded in one session at the participation cap (VND)."""
    participation = C.LIQ_PARTICIPATION if participation is None else float(participation)
    if value_vnd is None or not np.isfinite(value_vnd):
        return 0.0
    return max(0.0, participation * float(value_vnd))


def sqrt_impact_bps(participation: float, sigma_daily: float | None, coef: float | None = None) -> float:
    """Square-root market-impact estimate in bps: coef x daily vol x sqrt(participation). ASSUMPTION - VERIFY."""
    coef = C.LIQ_IMPACT_COEF if coef is None else float(coef)
    if sigma_daily is None or not np.isfinite(sigma_daily) or sigma_daily <= 0 or participation <= 0:
        return 0.0
    return float(coef * sigma_daily * math.sqrt(participation) * 10_000.0)


def roundtrip_cost_bps(sigma_daily: float | None, participation: float | None = None,
                       brokerage_bps: float | None = None, tax_bps: float | None = None,
                       coef: float | None = None) -> float:
    """Round-trip cost in bps: brokerage both ways + sell tax + the sqrt impact estimate.

    Brokerage and tax are the 1.1.0 backtest assumptions (`SIGNAL_COST_*`); the impact term is new in 1.2.0 and is
    an ASSUMPTION - VERIFY, like the position size it is derived from.
    """
    participation = C.LIQ_PARTICIPATION if participation is None else float(participation)
    brokerage_bps = C.SIGNAL_COST_BROKERAGE_BPS if brokerage_bps is None else float(brokerage_bps)
    tax_bps = C.SIGNAL_COST_SELL_TAX_BPS if tax_bps is None else float(tax_bps)
    return (2.0 * brokerage_bps + tax_bps) + sqrt_impact_bps(participation, sigma_daily, coef=coef)


def net_score(score: float | None, cost_bps: float | None, bps_per_point: float | None = None,
              max_penalty: float | None = None) -> float | None:
    """Score after trading costs, in score points. Display and ranking aid only - it never moves a class.

    One point per 10 bps of round-trip cost, capped at 20 points (ASSUMPTION - VERIFY). A 0-100 percentile score is
    not a return, so this is a documented monotone penalty rather than an attempt to convert bps into a percentile.
    """
    if score is None or cost_bps is None or not np.isfinite(score):
        return None
    bps_per_point = C.LIQ_SCORE_BPS_PER_POINT if bps_per_point is None else float(bps_per_point)
    max_penalty = C.LIQ_SCORE_MAX_PENALTY if max_penalty is None else float(max_penalty)
    if not np.isfinite(cost_bps) or bps_per_point <= 0:
        return float(score)
    penalty = min(max_penalty, max(0.0, float(cost_bps)) / bps_per_point)
    return round(float(score) - penalty, 2)


def liq_score(median_vnd, days_exit, zero_days, stale, concentration, window: int | None = None):
    """0-100 liquidity score from four monotone components (weights in `config.LIQ_SCORE_WEIGHTS`).

    value      log-scale of the median traded value between 0.1 bn (0 points) and 1 tn (100 points)
    exit       how far `days_to_exit` is from one session (0.2 day = 100, 20 days = 0), log scale
    stability  no-trade and unchanged-close sessions inside the window
    smooth     1 - volume concentration: one session carrying the window is not liquidity

    Informational only: the tier and the gate read the median traded value, never this score, so a change to these
    weights cannot move a class.
    """
    window = C.LIQ_WINDOW if window is None else int(window)
    w = C.LIQ_SCORE_WEIGHTS

    def _log_unit(x, lo, hi):
        if x is None or not np.isfinite(x) or x <= 0:
            return 0.0
        return float(np.clip((math.log10(x) - math.log10(lo)) / (math.log10(hi) - math.log10(lo)), 0.0, 1.0))

    value = _log_unit(median_vnd, 1e8, 1e12)
    if days_exit is None or not np.isfinite(days_exit):
        exit_ = 0.0
    else:
        exit_ = float(np.clip((math.log10(20.0) - math.log10(max(days_exit, 0.2))) /
                              (math.log10(20.0) - math.log10(0.2)), 0.0, 1.0))
    dead = 0.0 if zero_days is None or not np.isfinite(zero_days) else float(zero_days)
    flat = 0.0 if stale is None or not np.isfinite(stale) else float(stale)
    stability = float(np.clip(1.0 - (dead + flat) / (2.0 * window), 0.0, 1.0))
    conc = 0.0 if concentration is None or not np.isfinite(concentration) else float(np.clip(concentration, 0.0, 1.0))
    smooth = float(np.clip(1.0 - conc, 0.0, 1.0))
    total = (w["value"] * value + w["exit"] * exit_ + w["stability"] * stability + w["smooth"] * smooth)
    return round(100.0 * total, 1)


def tier(value_vnd):
    """Liquidity tier from a 20-session median traded value: L1 >= 50 bn, L2 10-50, L3 3-10, L4 0.5-3, L5 < 0.5 bn.

    Series or DataFrame in, the same shape and axes of strings out ("NA" where the value is missing). The boundaries
    are `config.LIQ_TIER_EDGES_VND`; the L3 floor is the same 3.0 bn line as `LIQ_TRADE_ADV_VND` on purpose.
    """
    if isinstance(value_vnd, (pd.Series, pd.DataFrame)):
        arr = value_vnd.to_numpy(dtype="float64", na_value=np.nan)
        names = [name for name, _ in C.LIQ_TIER_EDGES_VND]
        edges = [edge for _, edge in C.LIQ_TIER_EDGES_VND]
        out = np.select([arr >= e for e in edges], names, default="L5").astype(object)
        out[~np.isfinite(arr)] = "NA"
        if isinstance(value_vnd, pd.DataFrame):
            return pd.DataFrame(out, index=value_vnd.index, columns=value_vnd.columns)
        return pd.Series(out, index=value_vnd.index, dtype="object")
    if value_vnd is None:
        return "NA"
    try:
        v = float(value_vnd)
    except (TypeError, ValueError):
        return "NA"
    if not np.isfinite(v):
        return "NA"
    for name, edge in C.LIQ_TIER_EDGES_VND:
        if v >= edge:
            return name
    return "L5"


def tier_rank(name) -> int:
    """6 = L1 (deepest) .. 1 = L5; 0 for NA. Descending, so sorting by -rank puts the liquid names first."""
    try:
        return len(C.LIQ_TIERS) + 1 - C.LIQ_TIERS.index(str(name))
    except ValueError:
        return 0


def gate(class_index: int, tier_name: str | None, band: str | None = None,
         halted: bool = False, limit_locked: bool = False) -> tuple[int, str | None]:
    """The hard liquidity gate: cap a class, never lift one. Returns (class_index, reason).

    L5 / illiquid band / halted / limit-locked -> Neutral (2); L4 -> at most Bullish (3). A bearish or avoid name is
    returned unchanged: the gate exists to stop thin names being sold to the reader as opportunities, not to hide
    them, and there is no retail short selling in Vietnam.
    """
    if class_index < 0:
        return class_index, None
    reason = None
    cap = -1
    if halted:
        cap, reason = 2, "halted"
    elif limit_locked:
        cap, reason = 2, "limit_locked_floor"
    elif str(tier_name) in C.LIQ_GATE_BLOCK_TIERS:
        cap, reason = 2, "illiquid_tier"
    elif str(band) == "illiquid":
        cap, reason = 2, "illiquid_band"
    elif str(tier_name) in C.LIQ_GATE_CAP_TIERS:
        cap, reason = C.LIQ_GATE_CAP_TIERS[str(tier_name)], "low_liquidity_tier"
    if cap < 0 or class_index <= cap:
        return class_index, None
    return cap, reason


def market_state(series, window: int | None = None):
    """Market traded-value regime from the daily total: ample / normal / thin, plus the numbers behind it.

    `series` is the daily market traded value in VND, one row per session, ending on the evaluated session. The
    percentile is measured inside the trailing `window` sessions only, so the state never sees the future.
    """
    window = C.LIQ_MARKET_WINDOW if window is None else int(window)
    s = pd.to_numeric(pd.Series(series), errors="coerce").dropna()
    if s.empty:
        return {"tv_bn": None, "p20_bn": None, "median_bn": None, "percentile": None, "state": "unknown"}
    tail = s.tail(window)
    now = float(s.iloc[-1])
    pct = float((tail < now).mean() * 100.0)
    if pct >= C.LIQ_MARKET_AMPLE_PCT:
        state = "ample"
    elif pct >= C.LIQ_MARKET_THIN_PCT:
        state = "normal"
    else:
        state = "thin"
    return {"tv_bn": round(now / 1e9, 2), "p20_bn": round(float(tail.quantile(0.2)) / 1e9, 2),
            "median_bn": round(float(tail.median()) / 1e9, 2), "percentile": round(pct, 1), "state": state}


def liquidity_warnings(metrics: Mapping[str, object], band: str | None = None,
                       class_index: int = -1) -> list[dict]:
    """Warning dicts for one symbol from its measured liquidity metrics (method 1.2.0 codes).

    Pure: the caller decides severity ordering and merges them with the engine's own warnings. Every text is a
    statement about the measured number, never a prediction, and every threshold comes from `config`.
    """
    out: list[dict] = []

    def add(code: str, text: str, value=None):
        out.append({"code": code, "severity": _WARN_SEVERITY.get(code, "warning"), "text": text,
                    "value": None if value is None else round(float(value), 2)})

    tier_name = metrics.get("tier")
    med = metrics.get("median_value_vnd")
    if str(tier_name) == "L5" and med is not None:
        add("ILLIQUID", f"Median 20-session traded value is {med / 1e9:.2f} bn VND (tier L5, below "
                        f"{C.LIQ_TIER_EDGES_VND[-1][1] / 1e9:.1f} bn): the class is capped at Neutral.", med)
    elif str(tier_name) == "L4" and med is not None:
        add("LOW_LIQUIDITY", f"Median 20-session traded value is {med / 1e9:.2f} bn VND (tier L4): a bullish label "
                             f"is capped at Bullish.", med)
    conc = metrics.get("volume_concentration")
    if conc is not None and np.isfinite(conc) and float(conc) >= C.LIQ_CONCENTRATION_WARN:
        add("VOLUME_CONCENTRATION", f"{float(conc) * 100:.0f}% of the volume in the last {C.LIQ_WINDOW} sessions came "
                                    f"from a single session: the tape is not continuous.", conc)
    stale = metrics.get("stale_days")
    if stale is not None and np.isfinite(stale) and float(stale) >= C.LIQ_STALE_DAYS_WARN:
        add("STALE_PRICE", f"The close was unchanged on {int(stale)} of the last {C.LIQ_WINDOW} sessions: momentum and "
                           f"volatility are computed on non-trades.", stale)
    spread = metrics.get("spread_bps")
    if spread is not None and np.isfinite(spread) and float(spread) >= C.LIQ_WIDE_SPREAD_BPS:
        add("WIDE_SPREAD", f"Estimated high-low spread is {float(spread):.0f} bps: crossing the book costs more than "
                           f"the signal is worth.", spread)
    if metrics.get("limit_locked"):
        add("LIMIT_LOCKED_FLOOR", "Locked at the floor in the last 5 sessions: a position cannot be closed while the "
                                  "queue is one-sided.", metrics.get("lock_days"))
    # EXIT_DIFFICULT is reserved for the tiers where the reader could reasonably think otherwise: an L5 name is
    # already ILLIQUID and blocked, so repeating "you cannot exit" there would only add a second, weaker flag to
    # 1,229 rows. Measured on 2026-12-18 this fires on the L4 band (97 names) and never on L1-L3.
    dte = metrics.get("days_to_exit")
    in_scope = str(tier_name) in ("L1", "L2", "L3", "L4")
    if dte is not None and in_scope and (not np.isfinite(dte) or float(dte) > C.LIQ_EXIT_WARN_DAYS):
        shown = "never (no trade)" if not np.isfinite(dte) else f"{float(dte):.1f} sessions"
        add("EXIT_DIFFICULT", f"A {C.LIQ_POSITION_VND / 1e9:.1f} bn VND position needs {shown} to exit at "
                              f"{C.LIQ_PARTICIPATION * 100:.0f}% of the daily value.", dte if np.isfinite(dte) else None)
    trend = metrics.get("trend")
    if trend is not None and np.isfinite(trend) and float(trend) < C.LIQ_DRY_TREND:
        add("LIQUIDITY_DRYING_UP", f"Median traded value over the last {C.LIQ_WINDOW} sessions is "
                                   f"{float(trend) * 100:.0f}% of the previous 120: the tape is thinning.", trend)
    return out


_WARN_SEVERITY = {
    "ILLIQUID": "warning", "LOW_LIQUIDITY": "warning", "LIQUIDITY_DRYING_UP": "warning",
    "VOLUME_CONCENTRATION": "warning", "STALE_PRICE": "warning", "WIDE_SPREAD": "info",
    "LIMIT_LOCKED_FLOOR": "warning", "EXIT_DIFFICULT": "warning", "MARKET_LIQUIDITY_DRY": "warning",
}
