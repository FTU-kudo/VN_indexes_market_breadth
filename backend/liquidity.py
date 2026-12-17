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
