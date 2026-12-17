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
SIGNAL_METHOD_VERSION = "1.1.0"   # 1.1.0 = liquidity bands, opportunity gate, volume-factor damping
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
SIGNAL_FAMILY_WEIGHTS = {"trend": 0.25, "momentum": 0.25, "rel_strength": 0.15, "flow": 0.10,
                         "value_quality": 0.15, "risk": 0.10}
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
SIGNAL_REFERENCE_ENTITY_TYPES = DATA / "reference" / "entity_types.csv"   # optional override file
SIGNAL_REFERENCE_SECTORS = DATA / "reference" / "sectors.csv"
