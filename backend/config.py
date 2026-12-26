# backend/config.py
"""Central configuration. Everything tunable lives here."""
from __future__ import annotations

import os
from datetime import date, time
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("DATA_DIR", ROOT / "data"))
TZ = ZoneInfo("Asia/Ho_Chi_Minh")

# ---- Yuanta endpoints (response shapes verified from browser captures) ----
BASE = "https://ysradar.yuanta.com.vn"
URL_INDEX_LIST = f"{BASE}/api/v3/market_data/price_board/index/list_index"
URL_STOCK_INFO = f"{BASE}/api/v3/market_data/price_board/stock/list_stock_info"
URL_HISTORY = f"{BASE}/v2/tradingview/history"

START_DATE = date(2010, 1, 1)   # requested history start; the real start per symbol is whatever the API has (see monitor/history_coverage.json)
EXCHANGES = ["HSX", "HNX", "UPCOM"]          # API codes; HSX == HOSE
EXCHANGE_LABEL = {"HSX": "HOSE", "HNX": "HNX", "UPCOM": "UPCOM"}
# SymbolType values treated as ordinary equities. The first run logs the distribution of
# every SymbolType seen (data/monitor/status.json -> universe.symbol_types); widen if needed.
EQUITY_SYMBOL_TYPES = {"ST"}
BENCHMARK = "VNINDEX"

# ---- HTTP ----
HTTP_TIMEOUT = 30
HTTP_RETRIES = 5
MAX_WORKERS = 8

# ---- Session timing ----
SESSION_FINAL_AT = time(15, 15)   # bars dated "today" are dropped before this time
OVERLAP_DAYS = 15                 # re-fetched each run to detect price adjustments
ADJUSTMENT_TOL = 1e-4             # relative close mismatch that triggers full re-download

# ---- Indicator storage ----
TRADING_DAYS = 252
INDEX_HISTORY_BARS = 500          # bars of indicator history stored per index
STOCK_HISTORY_BARS = 0            # 0 = stocks keep only the latest-row snapshot (see README)

# ---- Breadth ----
MA_WINDOWS = [10, 20, 50, 100, 200]
MIN_GROUP_SIZE = 5                # groups with fewer members that have prices are skipped
COMPOSITE_WEIGHTS = {"ma": 0.35, "ad": 0.20, "hl": 0.15, "macd": 0.15, "rsi": 0.15}

SAFE_NAME = r"^[A-Za-z0-9_.\-]{1,32}$"

# ---- Valuation (P/E, P/B) ----
PRICE_UNIT_VND = 1000.0           # Yuanta history prices look like thousand VND (VIC 51.06); verify before trusting
VALUATION_SHARES_MODE = "latest"  # "latest": adjusted prices x latest share count; "pit": raw prices x share count at filing
MAX_FILING_AGE_DAYS = 400         # a filing older than this no longer feeds valuation (company stopped reporting)
MIN_COVERAGE = 0.30             # a group statistic needs valid values for at least this share of the stocks that had a price that day
STALE_FILING_DAYS = 150           # snapshot flag: latest filing is older than a normal quarterly cycle

# ---- Fundamentals (Yuanta -> Vietstock financial statements) ----
# The statements API moved onto the main ysradar host; the old ysradarapi host no longer resolves (every request
# timed out and the Fundamentals workflow produced nothing). Same path, same parameters.
URL_FIN_REPORT = f"{BASE}/api/v3/vietstock/financial_statement/report"
# The API caps one response at 6 quarters whatever page_size asks for (measured: 10, 20 and 40 all return 6), so a
# page is 6 and the walk re-anchors from there. 2010 -> today is 67 quarters = 12 requests per report.
FUND_PAGE_SIZE = 6
# report_type=BCTT ("Báo cáo tài chính") also exists, but it is a condensed dashboard view — 20 balance-sheet lines
# instead of 143, 14 income-statement lines instead of 25, no cash flow at all — so the four full reports are requested
# separately. BCTT is still parsed correctly (each block is tagged from its own name) in case the API is probed with it.
FUND_REPORT_ALL = "BCTT"
FUND_REPORTS = ["KQKD", "CDKT", "LCTT", "CSTC"]   # income, balance sheet, cash flow, ratios (all stored for display; P/E and P/B use only KQKD + CDKT)
# Component labels the API uses per block (Vietnamese and English). One report_type can return several blocks: cash flow
# comes back as "CashFlow Indirect" + "CashFlow Direct", ratios as ten separate blocks, BCTT as one block per statement.
FUND_COMPONENT_TYPES = {
    "kết quả kinh doanh": "KQKD", "income statement": "KQKD", "results of operations": "KQKD",
    "cân đối kế toán": "CDKT", "balance sheet": "CDKT", "financial position": "CDKT",
    "lưu chuyển tiền tệ": "LCTT", "cash flow": "LCTT", "cash flows": "LCTT", "cashflow": "LCTT",
    "chỉ số tài chính": "CSTC", "financial ratios": "CSTC", "ratios": "CSTC",
}
FUND_FLOOR_YEAR = 2009            # statements floor; one year before START_DATE so TTM earnings can exist from the first 2010 trading days
FUND_MAX_BATCHES = 16             # each request returns 5 quarters -> up to 80 quarters (2009Q1..2026Q4 is 72)
FUND_UNIT = 1_000_000             # request unit: statement values come back in VND million
FUND_CUMULATIVE = False           # True if quarterly figures turn out to be year-to-date (see discover_fields)
PAR_VALUE_VND = 10_000            # shares outstanding ~= contributed capital / par value
PUBLISH_LAG_DAYS = {1: 30, 2: 45, 3: 30, 4: 90}   # assumed filing deadline after quarter end (API gives no filing date)
FUND_RECHECK_DAYS = 3             # do not re-request a symbol that is still missing the expected quarter more often than this

# ---- Valuation groups (the partition used for "exclude group" analysis) ----
# Stocks listed here form their own group and are removed from their sector, so groups never overlap.
SPECIAL_GROUPS = {"Vingroup Ecosystem": ["VIC", "VHM", "VRE", "VPL"]}
UNCLASSIFIED = "Unclassified"

# ---- Eras for the before/after comparison
ERA_SPLIT = date(2020, 1, 1)

# ---- Signals (Signal Analysis tab) -------------------------------------------------------------
# All thresholds are theory/literature defaults frozen BEFORE looking at any evaluation result.
# Change one here, re-run `python -m backend.calculate_signals`, and the method block in the output
# records the new value (docs/SIGNALS.md explains each one).
SIGNAL_METHOD_VERSION = "1.2.0"   # 1.2.0 = liquidity tiers L1-L5, hard liquidity gate, cost-aware net score
# 1.1.0 = liquidity bands, opportunity gate, volume-factor damping
SIGNAL_SCORE_SESSIONS = 260          # sessions of scores computed each run (hysteresis + score history)
SIGNAL_SCORE_HISTORY_DAYS = 120      # written to data/signals/score_history.json
SIGNAL_HISTORY_BARS = 1560           # price window used by the daily run (~5 years: own-history percentiles + 12m momentum)
SIGNAL_MIN_BARS_FULL = 120           # fewer bars -> no composite; technical families only
SIGNAL_MIN_BARS_TECHNICAL = 60       # fewer bars -> no signal at all
SIGNAL_HALTED_SESSIONS = 5           # no bar in the last N sessions -> HALTED
SIGNAL_MIN_ADV_VND = 1_000_000_000   # 20-session median traded value below this -> ILLIQUID warning
SIGNAL_UNTRADEABLE_ADV_VND = 100_000_000  # below this the class is capped at Neutral (owner decision Q1)
SIGNAL_ILLIQ_ZERO_VOL_DAYS = 4       # zero-volume sessions in 20 -> ILLIQUID

# ---- liquidity metrics and bands (docs/LIQUIDITY.md; shared by the Screener and the signal engine)
# ADV20 = 20-session *simple* average (value in VND, volume in shares). A symbol with fewer than 20 sessions in the
# window has no ADV20 at all (NaN), never a partial average.
LIQ_WINDOW = 20
LIQ_ILLIQ_ADV_VND = 1_000_000_000     # < 1.0 bn traded value  -> illiquid
LIQ_ILLIQ_ADV_VOL = 50_000            # < 50k shares            -> illiquid
LIQ_ILLIQ_ZERO_DAYS = 3               # >= 3 zero-volume sessions in 20 -> illiquid
LIQ_TRADE_ADV_VND = 3_000_000_000     # tradeable needs >= 3.0 bn ...
LIQ_TRADE_ADV_VOL = 100_000           # ... and >= 100k shares
LIQ_INST_ADV_VND = 20_000_000_000     # institutional: >= 20.0 bn ...
LIQ_INST_ADV_VOL = 300_000            # ... and >= 300k shares
SIGNAL_OPP_ADV_VND = 1_000_000_000    # Opportunity gate: >= 1.0 bn ...
SIGNAL_OPP_ADV_VOL = 50_000           # ... >= 50k shares ...
SIGNAL_OPP_MAX_ZERO_DAYS = 2          # ... and fewer than 2 zero-volume sessions in 20
SIGNAL_LOW_LIQ_ADV_VND = 3_000_000_000   # 1.0-3.0 bn = "low": LOW_LIQUIDITY warning + confidence penalty
SIGNAL_LOW_LIQ_ADV_VOL = 100_000
SIGNAL_LOW_LIQ_CONF_MULT = 0.9        # confidence x 0.9 ...
SIGNAL_LOW_LIQ_CONF_CAP = 80.0        # ... and never above 80 in the low band
SIGNAL_FBREAK_ADV_VND = 3_000_000_000   # false-breakout guard: below this, a VOL_SPIKE halves the volume factors
SIGNAL_FBREAK_DAMP = 0.5
SIGNAL_EXIT_RISK_ADV_VND = 500_000_000  # bearish/avoid below this -> ILLIQUID / EXIT RISK in the Risks list

# ---- Liquidity tiers L1-L5 (method 1.2.0; docs/LIQUIDITY_SCAN.md measures the distribution before these were frozen)
# The tier comes from the 20-session MEDIAN traded value (VND), not the mean: within one name the mean is 1.3x the
# median for a typical HOSE symbol and 46x at p99, so a single block print can lift a dormant name over a value line.
# Boundaries are the owner's decision (round 10, Q3). The starting guess of a 2.0 bn L3 floor put 81% of the market in
# L5; measured, the 3.0 bn floor is the same line as LIQ_TRADE_ADV_VND, so the tiers and the bands cannot disagree.
# The same value lines apply on HOSE, HNX and UPCOM: a per-board table would make "L3" mean something different on each.
LIQ_TIER_EDGES_VND = (("L1", 50_000_000_000), ("L2", 10_000_000_000), ("L3", 3_000_000_000), ("L4", 500_000_000))
LIQ_TIERS = ("L1", "L2", "L3", "L4", "L5")
LIQ_TIER_TOP = ("L1", "L2", "L3")        # the only tiers allowed to carry a bullish or strong-bullish label
# Hard gate (method 1.2.0): L5 / illiquid band / halted / limit-locked -> Neutral, L4 -> at most Bullish.
LIQ_GATE_BLOCK_TIERS = ("L5",)
LIQ_GATE_CAP_TIERS = {"L4": 3}          # class index 3 = bullish; a bearish or avoid name is never moved up by this
# Position and cost assumptions. ASSUMPTION - VERIFY with the owner's own numbers before trusting net_score or
# days_to_exit; both feed the Exit column and the cost-adjusted score only, never the class.
LIQ_POSITION_VND = 1_000_000_000        # ASSUMPTION - VERIFY: 1 bn VND position (round 10, Q2: kept as the default)
LIQ_PARTICIPATION = 0.10                # ASSUMPTION - VERIFY: at most 10% of a session's traded value per day
LIQ_IMPACT_COEF = 0.10                  # ASSUMPTION - VERIFY: sqrt impact = coef x daily vol x sqrt(participation)
LIQ_EXIT_WARN_DAYS = 5.0                # days_to_exit above this -> EXIT_DIFFICULT
LIQ_STALE_DAYS_WARN = 10                # unchanged closes inside 20 -> STALE_PRICE. Measured 2026-12-18: a
                                        # threshold of 4 fires on 80% of the universe (243 symbols are flat on
                                        # all 20 sessions), 10 fires on 850 and still means "mostly non-trades"
LIQ_WIDE_SPREAD_BPS = 100.0             # Corwin-Schultz estimate above this -> WIDE_SPREAD (measured p90 is 120)
LIQ_CONCENTRATION_WARN = 0.50           # one session carrying half the window's volume -> VOLUME_CONCENTRATION
LIQ_DRY_TREND = 0.50                    # median value(20) / median value(120) below this -> LIQUIDITY_DRYING_UP
LIQ_LIMIT_LOCK_DAYS = 1                 # a limit-locked session in the last 5 -> LIMIT_LOCKED_FLOOR
LIQ_MARKET_WINDOW = 250                 # sessions of market traded value kept for the regime percentile
LIQ_MARKET_THIN_PCT = 20.0              # market traded value below this percentile -> thin (MARKET_LIQUIDITY_DRY)
LIQ_MARKET_AMPLE_PCT = 50.0             # ... above this -> ample, in between -> normal
LIQ_SCORE_BPS_PER_POINT = 10.0          # ASSUMPTION - VERIFY: net_score loses 1 point per 10 bps of round-trip cost
LIQ_SCORE_MAX_PENALTY = 20.0            # net_score is never more than this many points below score
LIQ_SCORE_WEIGHTS = {"value": 0.45, "exit": 0.25, "stability": 0.15, "smooth": 0.15}   # liq_score components

SIGNAL_FAMILY_WEIGHTS = {"trend": 0.25, "momentum": 0.25, "rel_strength": 0.15, "flow": 0.10,
                         "value_quality": 0.15, "risk": 0.10}

# Method 1.3.0 candidate weights - EMPTY means "do not run the experiment". The walk-forward backtest recomposes the
# score with these weights (same factor panels, same dates) and reports both in validation.json["method_comparison"].
# They must be derived from a calibration window that ends before the era the result is judged on, and the calibration
# window is written next to them: a weight set tuned on the evaluation period proves nothing.
#   SIGNAL_CANDIDATE_WEIGHTS = {"trend": 0.30, ...}; SIGNAL_CANDIDATE_NOTE = "calibrated on 2010-2019 tradeable IC(20)"
SIGNAL_CANDIDATE_WEIGHTS: dict[str, float] = {
    # Proportional to the 2010-2019 (pre-2020) tradeable-universe IC(20) of each family, floored at zero and rounded to
    # 0.01: no optimiser, no horizon grid, no holdout data. Risk carries 0.28 because it was the strongest family in the
    # calibration era; flow and quality nearly vanish because they were not measurable there.
    "trend": 0.24, "momentum": 0.22, "rel_strength": 0.18, "flow": 0.05, "value_quality": 0.03, "risk": 0.28,
}
SIGNAL_CANDIDATE_NOTE = ("calibrated on 2010-2019 tradeable IC(20) only; judged on 2020+ which it never saw")

# The product bar: declared BEFORE the forward window it is judged on, so the published selection cannot be tuned into a
# passing grade. Judged on the 5-session excess over the equal-weight tradeable universe, net of assumed turnover cost.
SIGNAL_PRODUCT_JUDGED_FROM = "2027-01-01"
SIGNAL_FAMILY_MIN_AVAILABLE = 0.60   # a family needs this share of its weight, else n/a
SIGNAL_MIN_TOTAL_WEIGHT = 0.60       # less than this available -> "Insufficient data"
SIGNAL_CLASS_THRESHOLDS = {"strong_bullish": 75.0, "bullish": 60.0, "bearish": 40.0, "avoid": 25.0}
SIGNAL_HYSTERESIS_MARGIN = 5.0       # move a class only when the score clears the boundary by this much
SIGNAL_HYSTERESIS_SESSIONS = 2       # ... or when the new raw class has held for this many sessions
SIGNAL_PRICE_LIMITS = {"HOSE": 0.07, "HNX": 0.10, "UPCOM": 0.15}   # daily limits; VERIFY against current exchange rules
SIGNAL_LIMIT_TOLERANCE = 0.002       # a limit hit is a move within 0.2 pp of the limit (tick rounding)
SIGNAL_DRAWDOWN_WARN = 35.0          # % below the 252-day high
SIGNAL_DRAWDOWN_CRITICAL = 50.0
# HV20 is inside HV60, so the ratio is bounded by sqrt(60/20) = 1.73: a threshold of 1.8 could never fire.
SIGNAL_VOL_SPIKE_RATIO = 1.4         # HV20 / HV60 (see docs/SIGNALS.md: the 1.8 in the brief is unreachable)
SIGNAL_GAP_DOWN_PCT = 5.0            # open this far below the previous close
SIGNAL_FLOOR_HITS = 2                # limit-down sessions in 5
SIGNAL_LOSING_STREAK = 7
SIGNAL_PROFIT_DECLINE_PCT = -30.0    # TTM profit growth year on year
SIGNAL_MARGIN_COMPRESSION_BP = 300   # net margin down this many basis points year on year
SIGNAL_HIGH_LEVERAGE = 3.0           # liabilities / equity (non-financials only)
SIGNAL_INTEREST_COVERAGE = 1.5       # operating profit / interest expense
SIGNAL_EXTREME_VALUATION_PCT = 95    # percentile of the sector distribution
SIGNAL_SECTOR_MIN_MEMBERS = 8        # sector-relative ranks need this many members, else market-wide
SIGNAL_REGIME_RISK_ON = 50.0         # breadth composite >= this and VNINDEX > SMA200 -> risk-on
SIGNAL_REGIME_RISK_OFF = 30.0        # composite < this and VNINDEX < SMA200 -> risk-off
SIGNAL_COST_BROKERAGE_BPS = 15.0     # ASSUMPTION: brokerage per side, basis points
SIGNAL_COST_SELL_TAX_BPS = 10.0      # ASSUMPTION: Vietnamese sell-side transfer tax
SIGNAL_BACKTEST_HORIZONS = (1, 5, 20, 60)   # forward sessions
SIGNAL_BACKTEST_MIN_NAMES = 30       # a rebalance date needs this many scored names
SIGNAL_BACKTEST_MIN_IC_DATES = 30    # ... and this many dates per era for the IC t-stat
# ---- track record (docs/TRACKER.md): the published lists frozen on the day, and what happened next
TRACKER_HORIZONS = {"1w": 5, "1m": 20, "3m": 60, "1y": 250}   # benchmark trading sessions, never calendar days
TRACKER_MIN_SAMPLE = 30          # fewer evaluated picks -> "insufficient" and no hit rate is printed
TRACKER_STALE_SESSIONS = 5       # a close unchanged over this many sessions is a non-trade, not a return
TRACKER_BASIS_DRIFT_TOL = 0.005  # stored entry close off the frozen one by more than this -> basis_drift
TRACKER_LISTS = ("opportunities", "strong")   # phase 1; `shadow` and `risks` follow in phase 2
SIGNAL_REFERENCE_ENTITY_TYPES = DATA / "reference" / "entity_types.csv"   # optional override file
SIGNAL_REFERENCE_SECTORS = DATA / "reference" / "sectors.csv"
