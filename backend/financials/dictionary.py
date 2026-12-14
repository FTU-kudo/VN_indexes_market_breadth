# backend/financials/dictionary.py
"""The metric dictionary: what we measure, what it may be called, and how strongly each signal counts.

Three layers, all data-driven from the 1,341 real statement files in `data/statements/`:

1. `TEMPLATE_IDS` — Vietstock ships four statement templates, each with its own stable `norm_id`s:
   corporate (KQKD 22xx / CDKT 29xx-30xx / LCTT 22xx), bank (43xx), securities (44xx-54xx) and insurance (3xxx/53xx).
   A norm_id is the strongest possible evidence: "lợi nhuận gộp" is 2217 in the corporate template and 4592 in the
   securities one, and 2217 can never mean anything else. Aliases are matched only where no template id applies.
2. `Alias` — text patterns, Vietnamese and English, with the families they are valid in and optional ids that confirm
   them. `guard` patterns reject look-alikes (e.g. "nợ phải trả và vốn chủ sở hữu" must never become equity).
3. `Metric` — the canonical definition: statement, flow vs stock, unit, applicable industries, and either the alias list
   (source metrics) or a formula and its inputs (derived ones).

Nothing here guesses: a metric with no evidence is MISSING, and an industry the metric does not apply to is
NOT_APPLICABLE — both are reported as such, never as zero.
"""
from __future__ import annotations

from dataclasses import dataclass

# --------------------------------------------------------------------------- templates
# norm_id anchors, observed in the corpus (counts at the time of writing).
TEMPLATE_IDS: dict[str, dict[str, tuple[int, ...]]] = {
    "corporate": {
        "gross_revenue": (2206,), "net_revenue": (2216,), "cogs": (2207,), "gross_profit": (2217,),
        "operating_profit": (2208,), "interest_expense": (2223,), "pbt": (2211,), "npat": (2212,),
        "minority_income": (2213,), "npat_parent": (2214,), "eps": (2215,), "eps_diluted": (5316,),
        "total_assets": (2996,), "total_liabilities": (2997,), "equity_total": (2998, 3015),
        "current_assets": (3000,), "current_liabilities": (3014,), "cash": (3003,), "receivables": (3005,),
        "inventory": (3006,), "short_term_debt": (3077,), "long_term_debt": (3078,),
        "ocf": (2234,), "capex": (2254,), "depreciation": (2242,), "dividends_paid": (2266,),
        "tax_expense_current": (2219,), "tax_expense_deferred": (2220,), "minority_interest_bs": (3002,),
    },
    "bank": {
        "interest_income": (4399,), "interest_expense": (4396,), "net_interest_income": (4385,),
        "operating_expenses": (4391,), "credit_provision": (4392,), "operating_profit": (4376,),
        "pbt": (4377,), "npat_parent": (4380,), "eps": (4381,), "total_assets": (4375,),
        "total_liabilities": (4304,), "equity_total": (4325,), "customer_loans": (4315,),
        "ocf": (4110,), "capex": (4172, 4118), "minority_interest_bs": (4306,),
        "tax_expense_current": (4383,), "tax_expense_deferred": (4384,), "depreciation": (4195,),
        "dividends_paid": (4153,), "charter_capital": (4337,), "npat": (4378,),
    },
    "securities": {
        "operating_income": (5409,), "gross_profit": (4592,), "brokerage_revenue": (4599,),
        "interest_expense": (5433,), "pbt": (4584,), "npat": (4585,), "npat_parent": (4587,),
        "eps": (4588,), "total_assets": (4476,), "total_liabilities": (4477,), "equity_total": (4478,),
        "current_assets": (4480,), "cash": (4774,), "ocf": (4735, 4696), "capex": (4753, 4704),
        "depreciation": (4744,), "charter_capital": (4542,), "tax_expense_current": (4594,),
        "minority_interest_bs": (4482,), "net_revenue": (4590,),
    },
    "insurance": {
        "premium_revenue": (5335,), "net_premium": (5336,), "gross_profit": (3205,),
        "pbt": (3224,), "npat": (3200,), "npat_parent": (3202,), "eps": (3203,),
        "total_assets": (3095,), "total_liabilities": (3096,), "equity_total": (3097,),
        "current_assets": (3099,), "current_liabilities": (3113,), "cash": (3102,),
        "receivables": (3104,), "inventory": (3105,), "short_term_debt": (3177,),
        "long_term_debt": (3178,), "minority_interest_bs": (3101,), "charter_capital": (3161,),
        "ocf": (3646,), "capex": (3666,), "depreciation": (3654,), "dividends_paid": (3678,),
        "tax_expense_current": (3228,), "tax_expense_deferred": (3229,), "minority_income": (3201,),
    },
}
# The provider repeats a few aggregates in a second block with different ids (and sometimes slightly different values).
# Those are duplicates of one concept, not two concepts: keep the canonical id, record the twin instead of crying
# "conflict". Observed in HPG (3006/3027 inventory), VCB (4315/4348 loans, 4306/5699 minority), SSI (4542/5422 capital,
# 5433/5441 interest, 4594/5479 tax), BVH (3097/3114 equity, 3224/3226 PBT, 3205/5351 gross profit).
TEMPLATE_DUPLICATES: dict[str, dict[str, tuple[int, ...]]] = {
    "corporate": {"inventory": (3027,), "minority_interest_bs": (5320,), "equity_total": (3015,),
                  "npat": (5310,), "total_liabilities": (5328,)},
    "bank": {"customer_loans": (4348,), "minority_interest_bs": (5699,), "ocf": (4163, 4169)},
    "securities": {"charter_capital": (5422,), "interest_expense": (5441,), "tax_expense_current": (5479,),
                   "ocf": (4696,), "capex": (4704,), "depreciation": (4195,)},
    "insurance": {"equity_total": (3114,), "pbt": (3226,), "gross_profit": (5351,), "total_assets": (3094,)},
}

# Which template a symbol uses: the first family whose anchors appear in its statements.
FAMILY_MARKERS = {
    "bank": ("interest_income", "net_interest_income", "credit_provision"),
    "securities": ("operating_income", "brokerage_revenue"),
    "insurance": ("premium_revenue", "net_premium"),
}


@dataclass(frozen=True)
class Alias:
    """A way a line item may be named. Regex on normalised text (see `mapping.norm`), never on raw text."""
    text: str
    lang: str = "vi"
    families: tuple[str, ...] = ()          # empty = any template
    ids: tuple[int, ...] = ()               # norm_ids that confirm this alias
    confidence: float = 0.85                # how sure a pure text match is


@dataclass(frozen=True)
class Metric:
    id: str
    label: str
    statement: str                          # KQKD | CDKT | LCTT | "" for derived
    kind: str                               # flow (period flow) | stock (balance at period end) | ratio
    unit: str                               # VND | VND/share | count | ratio | pct
    aliases: tuple[Alias, ...] = ()
    formula: str | None = None
    inputs: tuple[str, ...] = ()
    guards: tuple[str, ...] = ()             # reject a candidate whose text matches these
    industries: tuple[str, ...] | None = None   # None = every industry
    note: str = ""


CORP = ("corporate",)
SEC = ("securities",)
BANK = ("bank",)
INS = ("insurance",)
ALL_FAMILIES = ("corporate", "securities", "bank", "insurance")

_VI = Alias
_EN = lambda text, **kw: Alias(text, lang="en", **kw)   # noqa: E731 - keeps the table readable

METRICS: dict[str, Metric] = {m.id: m for m in [
    # ---------------------------------------------------------------- income statement
    Metric("gross_revenue", "Gross revenue", "KQKD", "flow", "VND", (
        _VI(r"^doanh thu bán hàng và cung cấp dịch vụ$", ids=(2206,)),
        _VI(r"^doanh thu bán hàng", ids=(2206,)),
        _EN(r"^(net )?sales( of goods and services)?$"),
        _EN(r"^(gross )?revenue( from sales( of goods)? and services)?$"),
    ), guards=(r"thuần", r"hoạt động tài chính", r"khác")),

    Metric("net_revenue", "Net revenue", "KQKD", "flow", "VND", (
        _VI(r"^doanh thu thuần( về bán hàng và cung cấp dịch vụ)?$", ids=(2216,)),
        _VI(r"^doanh thu thuần", ids=(2216,)),
        _EN(r"^net (revenue|sales)$"),
        _EN(r"^revenue, net$"),
    ), guards=(r"chưa thực hiện",)),

    Metric("operating_income", "Operating income (securities)", "KQKD", "flow", "VND", (
        _VI(r"^doanh thu hoạt động$", ids=(5409,), families=SEC),
        _EN(r"^operating income$", families=SEC),
    ), industries=("securities",), note="Securities template's total income line; not comparable to corporate revenue."),

    Metric("premium_revenue", "Insurance premium revenue (gross)", "KQKD", "flow", "VND", (
        _VI(r"^doanh thu phí bảo hiểm( gốc)?$", ids=(5335,), families=INS),
        _EN(r"^gross insurance premium", families=INS),
    ), guards=(r"thuần", r"nhượng tái"), industries=("insurance",)),

    Metric("net_premium", "Net retained premium", "KQKD", "flow", "VND", (
        _VI(r"^doanh thu phí bảo hiểm thuần$", ids=(5336,), families=INS),
        _EN(r"^net (retained )?(insurance )?premium", families=INS),
    ), industries=("insurance",)),

    Metric("cogs", "Cost of goods sold", "KQKD", "flow", "VND", (
        _VI(r"^giá vốn( hàng bán)?$", ids=(2207,), families=("corporate",)),
        _VI(r"^giá vốn", ids=(2207,), families=("corporate", "securities")),
        _EN(r"^cost of (goods sold|sales)$", families=("corporate", "securities")),
        _EN(r"^cost of providing", families=SEC),
    ), guards=(r"hoạt động tài chính", r"dịch vụ khác", r"bất động sản")),

    Metric("gross_profit", "Gross profit", "KQKD", "flow", "VND", (
        _VI(r"^lợi nhuận gộp", ids=(2217, 4592)),
        _EN(r"^gross (profit|margin)", ids=(2217, 4592)),
    ), formula="net_revenue - cogs", inputs=("net_revenue", "cogs")),

    Metric("operating_profit", "Operating profit (EBIT proxy)", "KQKD", "flow", "VND", (
        _VI(r"^lợi nhuận thuần từ hoạt động kinh doanh$", ids=(2208,)),
        _VI(r"^lợi nhuận thuần từ hoạt động kinh doanh( trước| sau)", ids=(4376,), families=BANK),
        _VI(r"^lợi nhuận từ hoạt động kinh doanh$"),
        _EN(r"^operating (profit|income)$", families=("corporate", "bank")),
        _EN(r"^profit from operating activities$"),
    ), guards=(r"trước thay đổi", r"chứng khoán")),

    Metric("interest_income", "Interest income (bank)", "KQKD", "flow", "VND", (
        _VI(r"^thu nhập lãi( và các khoản thu nhập tương tự)?$", ids=(4399,), families=BANK),
    ), industries=("bank",)),

    Metric("net_interest_income", "Net interest income (bank)", "KQKD", "flow", "VND", (
        _VI(r"^thu nhập lãi thuần$", ids=(4385,), families=BANK),
        _EN(r"^net interest income$", families=BANK),
    ), industries=("bank",)),

    Metric("interest_expense", "Interest expense", "KQKD", "flow", "VND", (
        _VI(r"^(trong đó:?)? ?chi phí lãi vay$", ids=(2223, 4396, 5441)),
        _VI(r"^chi phí lãi và các chi phí tương tự$", ids=(4396,), families=BANK),
        _VI(r"^chi phí lãi vay", ids=(5441, 5433)),
        _EN(r"^(of which:? ?)?interest expenses?$"),
        _EN(r"^borrowing costs$"),
    )),

    Metric("operating_expenses", "Operating expenses (bank)", "KQKD", "flow", "VND", (
        _VI(r"^chi phí hoạt động$", ids=(4391,), families=BANK),
    ), industries=("bank",)),

    Metric("credit_provision", "Provision for credit losses", "KQKD", "flow", "VND", (
        _VI(r"^chi phí dự phòng rủi ro tín dụng$", ids=(4392,), families=BANK),
    ), industries=("bank",)),

    Metric("pbt", "Profit before tax", "KQKD", "flow", "VND", (
        _VI(r"^tổng lợi nhuận kế toán trước thuế$", ids=(2211, 4584, 4377, 3224)),
        _VI(r"^tổng lợi nhuận trước thuế", ids=(4377, 3226)),
        _VI(r"^lợi nhuận trước thuế$", ids=(2211,)),
        _EN(r"^(total )?(profit|income) before tax$"),
    )),

    Metric("tax_expense_current", "Current corporate income tax", "KQKD", "flow", "VND", (
        _VI(r"^chi phí thuế tndn hiện hành$", ids=(2219, 4383, 4594, 3228)),
        _VI(r"^chi phí thuế thu nhập doanh nghiệp hiện hành$"),
        _VI(r"^chi phí thuế thu nhập hiện hành$", ids=(3228,)),
        _EN(r"^current (corporate )?income tax expenses?$"),
    ), guards=(r"hoãn lại", r"deferred")),

    Metric("tax_expense_deferred", "Deferred corporate income tax", "KQKD", "flow", "VND", (
        _VI(r"^chi phí thuế tndn hoãn lại$", ids=(2220, 4384)),
        _VI(r"^chi phí thuế thu nhập doanh nghiệp hoãn lại$"),
        _VI(r"^chi phí thuế thu nhập hoãn lại$", ids=(3229,)),
        _EN(r"^deferred (corporate )?income tax expenses?$"),
    )),

    Metric("tax_expense", "Corporate income tax (current + deferred)", "", "flow", "VND",
           formula="tax_expense_current + tax_expense_deferred",
           inputs=("tax_expense_current", "tax_expense_deferred")),

    Metric("npat", "Net profit after tax (total)", "KQKD", "flow", "VND", (
        _VI(r"^lợi nhuận sau thuế thu nhập doanh nghiệp$", ids=(2212,)),
        _VI(r"^lợi nhuận kế toán sau thuế", ids=(4585,)),
        _VI(r"^lợi nhuận sau thuế( tndn)?$", ids=(2212,)),
        _EN(r"^(net )?(profit|income) after (corporate income )?tax$", ids=(2212, 4585)),
        _EN(r"^(net )?profit for the (period|year)$"),
    ), guards=(r"cổ đông", r"chủ sở hữu", r"phân bổ", r"chưa phân phối")),

    Metric("minority_income", "Non-controlling interest in profit", "KQKD", "flow", "VND", (
        _VI(r"^lợi ích của cổ đông (thiểu số|không kiểm soát)$", ids=(2213,)),
        _EN(r"^(minoritys?|non-?controlling) interests?$"),
    )),

    Metric("npat_parent", "Net profit attributable to the parent", "KQKD", "flow", "VND", (
        _VI(r"^lợi nhuận sau thuế của cổ đông (của )?công ty mẹ$", ids=(2214, 4587, 3202)),
        _VI(r"^lợi nhuận sau thuế của cổ đông (của )?ngân hàng mẹ$", ids=(4380,), families=BANK),
        _VI(r"^lợi nhuận sau thuế (phân bổ cho|thuộc về) chủ sở hữu", ids=(4587,)),
        _VI(r"^lnst của cổ đông (công ty )?mẹ$"),
        _EN(r"(profit|income) after tax .*(shareholders of (the )?parent|attributable to (the )?(owners|shareholders|equity holders))"),
        _EN(r"^(net )?(profit|income) attributable to (the )?parent"),
    ), guards=(r"thiểu số", r"không kiểm soát", r"non-?controlling", r"minority")),

    Metric("eps", "Basic earnings per share", "KQKD", "flow", "VND/share", (
        _VI(r"^lãi cơ bản trên cổ phiếu", ids=(2215, 4588, 4381, 3203)),
        _EN(r"^(basic )?earnings? per share$"),
    )),

    Metric("eps_diluted", "Diluted earnings per share", "KQKD", "flow", "VND/share", (
        _VI(r"^lãi suy giảm trên cổ phiếu", ids=(5316,)),
        _EN(r"^diluted earnings? per share$"),
    )),

    # ---------------------------------------------------------------- balance sheet
    Metric("total_assets", "Total assets", "CDKT", "stock", "VND", (
        _VI(r"^tổng cộng tài sản$", ids=(2996, 4375, 4476, 3095)),
        _VI(r"^tổng tài sản$", ids=(2996,)),
        _EN(r"^total assets$", ids=(2996, 4476)),
    ), guards=(r"và vốn chủ sở hữu",)),

    Metric("current_assets", "Current assets", "CDKT", "stock", "VND", (
        _VI(r"^tài sản ngắn hạn$", ids=(3000, 4480)),
        _EN(r"^(total )?short[- ]term assets$", ids=(3000, 4480)),
        _EN(r"^current assets$"),
    ), industries=("corporate", "securities", "insurance")),

    Metric("cash", "Cash and cash equivalents", "CDKT", "stock", "VND", (
        _VI(r"^tiền và các khoản tương đương tiền$", ids=(3003, 4774, 3102)),
        _EN(r"^cash and cash equivalents$"),
    ), guards=(r"đầu kỳ", r"cuối kỳ")),

    Metric("receivables", "Short-term receivables", "CDKT", "stock", "VND", (
        _VI(r"^các khoản phải thu ngắn hạn$", ids=(3005, 4484)),
        _EN(r"^short[- ]term receivables$"),
        _EN(r"^(trade )?accounts receivable", families=("corporate",)),
    )),

    Metric("inventory", "Inventories", "CDKT", "stock", "VND", (
        _VI(r"^hàng tồn kho$", ids=(3006, 4485)),
        _EN(r"^inventor(y|ies)$"),
    ), guards=(r"dự phòng",)),

    Metric("total_liabilities", "Total liabilities", "CDKT", "stock", "VND", (
        _VI(r"^(tổng cộng )?nợ phải trả$", ids=(2997, 4304, 4477, 3096)),
        _EN(r"^total liabilities$", ids=(2997, 4477)),
    ), guards=(r"và vốn chủ sở hữu", r"nguồn vốn")),

    Metric("current_liabilities", "Current liabilities", "CDKT", "stock", "VND", (
        _VI(r"^nợ ngắn hạn$", ids=(3014, 4493)),
        _EN(r"^(total )?short[- ]term liabilities$"),
        _EN(r"^current liabilities$"),
    ), industries=("corporate", "securities")),

    Metric("short_term_debt", "Short-term interest-bearing debt", "CDKT", "stock", "VND", (
        _VI(r"^vay và nợ( thuê tài chính)? ngắn hạn$", ids=(3077, 4558)),
        _VI(r"^vay ngắn hạn$", ids=(5414,)),
        _EN(r"^short[- ]term borrowings", ids=(3077, 4558)),
    )),

    Metric("long_term_debt", "Long-term interest-bearing debt", "CDKT", "stock", "VND", (
        _VI(r"^vay và nợ( thuê tài chính)? dài hạn$", ids=(3078, 4562)),
        _VI(r"^vay dài hạn$", ids=(5420,)),
        _EN(r"^long[- ]term borrowings", ids=(3078, 4562)),
    )),

    Metric("equity_total", "Total equity", "CDKT", "stock", "VND", (
        _VI(r"^vốn chủ sở hữu$", ids=(2998, 3015, 4478, 3097)),
        _VI(r"^vốn và các quỹ$", ids=(4325,), families=BANK),
        _VI(r"^vốn và quỹ$"),
        _EN(r"^(total )?(owners|shareholders) ?equity$", ids=(2998, 4478)),
        _EN(r"^capital and reserves$", ids=(4325,), families=BANK),
        _EN(r"^equity$"),
    ), guards=(r"nợ phải trả", r"liabilit", r"nguồn vốn")),

    Metric("minority_interest_bs", "Non-controlling interests (balance sheet)", "CDKT", "stock", "VND", (
        _VI(r"^lợi ích (của )?cổ đông (không kiểm soát|thiểu số)$"),
        _VI(r"^cổ đông (không kiểm soát|thiểu số)$"),
        _EN(r"^(minoritys?|non-?controlling) interests?$"),
    )),

    Metric("non_current_assets", "Non-current assets", "CDKT", "stock", "VND", (
        _VI(r"^tài sản dài hạn$", ids=(3001,)),
        _EN(r"^(total )?(long|non)[- ]term assets$"),
    )),

    Metric("non_current_liabilities", "Non-current liabilities", "CDKT", "stock", "VND", (
        _VI(r"^nợ dài hạn$", ids=(3017,)),
        _EN(r"^(total )?(long|non)[- ]term liabilities$"),
    )),

    Metric("payables", "Trade payables", "CDKT", "stock", "VND", (
        _VI(r"^phải trả (cho )?người bán( ngắn hạn)?$", ids=(3013,)),
        _EN(r"^(trade )?(accounts )?payables?( to suppliers)?$"),
    ), guards=(r"dài hạn", r"long[- ]term")),

    Metric("tangible_fixed_assets", "Tangible fixed assets", "CDKT", "stock", "VND", (
        _VI(r"^tài sản cố định hữu hình$", ids=(3016,)),
        _VI(r"^- tài sản cố định hữu hình$"),
        _EN(r"^tangible fixed assets$"),
    )),

    Metric("retained_earnings", "Retained earnings", "CDKT", "stock", "VND", (
        _VI(r"^lợi nhuận sau thuế chưa phân phối$"),
        _EN(r"^retained earnings$"),
    )),

    Metric("charter_capital", "Charter (contributed) capital", "CDKT", "stock", "VND", (
        _VI(r"^vốn góp của chủ sở hữu$"),
        _VI(r"^vốn đầu tư của chủ sở hữu$"),
        _VI(r"^vốn điều lệ$"),
        _EN(r"^(owners )?(contributed|invested|paid-?in|charter|share) capital$"),
        _EN(r"^common (stock|shares)( with voting rights)?$"),
    )),

    # ---------------------------------------------------------------- cash flow
    Metric("ocf", "Operating cash flow", "LCTT", "flow", "VND", (
        _VI(r"^lưu chuyển tiền thuần từ hoạt động kinh doanh$", ids=(2234, 4163, 4169)),
        _VI(r"^lưu chuyển tiền thuần từ hoạt động kinh doanh (chứng khoán|trước)", ids=(4735, 4696)),
        _EN(r"^net cash (flows?|provided by|from).*(operating activities)", ids=(2234,)),
    ), guards=(r"trước (những )?(thay đổi|khi thay đổi)", r"before changes")),

    Metric("capex", "Capital expenditure", "LCTT", "flow", "VND", (
        _VI(r"^tiền chi để mua sắm, xây dựng tscđ", ids=(2254, 4753, 4704)),
        _VI(r"^mua sắm (tscđ|tài sản cố định)", ids=(4172, 4118)),
        _EN(r"^(payments?|purchase) for (the )?(purchase of )?(fixed assets|property, plant)", ids=(2254,)),
    )),

    Metric("depreciation", "Depreciation and amortisation", "LCTT", "flow", "VND", (
        _VI(r"^khấu hao tscđ( và bđsđt)?$", ids=(2242,)),
        _VI(r"^khấu hao tscđ, bất động sản đầu tư$", ids=(4195,)),
        _EN(r"^depreciation (of fixed assets|and amortization)", ids=(2242, 4744)),
    ), guards=(r"lũy kế",)),

    Metric("dividends_paid", "Dividends paid", "LCTT", "flow", "VND", (
        _VI(r"^cổ tức, lợi nhuận đã trả cho chủ sở hữu$", ids=(2266, 2290)),
        _VI(r"^cổ tức trả cho cổ đông"),
        _EN(r"^dividends paid"),
    )),

    # ---------------------------------------------------------------- derived (formulas live in derive.py)
    Metric("npat_total_from_parent", "Net profit including minorities", "", "flow", "VND",
           formula="npat_parent + minority_income", inputs=("npat_parent", "minority_income")),
    Metric("equity_parent", "Equity attributable to the parent", "", "stock", "VND",
           formula="equity_total - minority_interest_bs", inputs=("equity_total", "minority_interest_bs")),
    Metric("interest_bearing_debt", "Interest-bearing debt", "", "stock", "VND",
           formula="short_term_debt + long_term_debt", inputs=("short_term_debt", "long_term_debt")),
    Metric("net_debt", "Net debt", "", "stock", "VND",
           formula="interest_bearing_debt - cash", inputs=("interest_bearing_debt", "cash")),
    Metric("ebit", "EBIT (earnings before interest and tax)", "", "flow", "VND",
           formula="pbt + interest_expense", inputs=("pbt", "interest_expense")),
    Metric("ebitda", "EBITDA", "", "flow", "VND",
           formula="ebit + depreciation", inputs=("ebit", "depreciation")),
    Metric("working_capital", "Working capital", "", "stock", "VND",
           formula="current_assets - current_liabilities", inputs=("current_assets", "current_liabilities")),
    Metric("fcf", "Free cash flow", "", "flow", "VND",
           formula="ocf - abs(capex)", inputs=("ocf", "capex")),
    Metric("ttm_fcf", "TTM free cash flow", "", "flow", "VND",
           formula="sum(last 4 quarters of fcf)", inputs=("fcf",)),
    Metric("fcf_to_assets", "Free cash flow to assets", "", "ratio", "pct",
           formula="ttm_fcf / avg_total_assets * 100", inputs=("ttm_fcf", "avg_total_assets")),
    Metric("shares_outstanding", "Shares outstanding", "", "stock", "count",
           formula="charter_capital / par_value", inputs=("charter_capital",)),
    Metric("ttm_npat_parent", "TTM net profit (parent)", "", "flow", "VND",
           formula="sum(last 4 quarters of npat_parent)", inputs=("npat_parent",)),
    Metric("ttm_revenue", "TTM net revenue", "", "flow", "VND",
           formula="sum(last 4 quarters of net_revenue)", inputs=("net_revenue",)),
    Metric("ttm_ocf", "TTM operating cash flow", "", "flow", "VND",
           formula="sum(last 4 quarters of ocf)", inputs=("ocf",)),
    Metric("avg_equity_parent", "Average equity (parent)", "", "stock", "VND",
           formula="mean(equity_parent at t, equity_parent at t-4)", inputs=("equity_parent",)),
    Metric("avg_total_assets", "Average total assets", "", "stock", "VND",
           formula="mean(total_assets at t, total_assets at t-4)", inputs=("total_assets",)),
    Metric("avg_inventory", "Average inventory", "", "stock", "VND",
           formula="mean(inventory at t, inventory at t-4)", inputs=("inventory",)),
    Metric("avg_receivables", "Average receivables", "", "stock", "VND",
           formula="mean(receivables at t, receivables at t-4)", inputs=("receivables",)),
    Metric("avg_payables", "Average trade payables", "", "stock", "VND",
           formula="mean(payables at t, payables at t-4)", inputs=("payables",)),
    Metric("dso", "Days sales outstanding", "", "ratio", "days",
           formula="avg_receivables / ttm_revenue * 365", inputs=("avg_receivables", "ttm_revenue")),
    Metric("dio", "Days inventory outstanding", "", "ratio", "days",
           formula="avg_inventory / ttm_cogs * 365", inputs=("avg_inventory", "ttm_cogs")),
    Metric("dpo", "Days payables outstanding", "", "ratio", "days",
           formula="avg_payables / ttm_cogs * 365", inputs=("avg_payables", "ttm_cogs")),
    Metric("cash_conversion_cycle", "Cash conversion cycle", "", "ratio", "days",
           formula="dso + dio - dpo", inputs=("dso", "dio", "dpo")),

    # ---------------------------------------------------------------- ratios
    Metric("gross_margin", "Gross margin", "", "ratio", "pct",
           formula="gross_profit / net_revenue * 100", inputs=("gross_profit", "net_revenue")),
    Metric("operating_margin", "Operating margin", "", "ratio", "pct",
           formula="ebit / net_revenue * 100", inputs=("ebit", "net_revenue")),
    Metric("net_margin", "Net margin", "", "ratio", "pct",
           formula="npat_parent / net_revenue * 100", inputs=("npat_parent", "net_revenue")),
    Metric("roa", "Return on assets", "", "ratio", "pct",
           formula="ttm_npat_total / avg_total_assets * 100", inputs=("ttm_npat_total", "avg_total_assets")),
    Metric("roe", "Return on equity", "", "ratio", "pct",
           formula="ttm_npat_parent / avg_equity_parent * 100", inputs=("ttm_npat_parent", "avg_equity_parent")),
    Metric("current_ratio", "Current ratio", "", "ratio", "x",
           formula="current_assets / current_liabilities", inputs=("current_assets", "current_liabilities")),
    Metric("quick_ratio", "Quick ratio", "", "ratio", "x",
           formula="(current_assets - inventory) / current_liabilities",
           inputs=("current_assets", "inventory", "current_liabilities")),
    Metric("debt_to_equity", "Debt to equity (interest-bearing)", "", "ratio", "x",
           formula="interest_bearing_debt / equity_parent", inputs=("interest_bearing_debt", "equity_parent")),
    Metric("equity_multiplier", "Equity multiplier (assets / equity)", "", "ratio", "x",
           formula="total_assets / equity_total", inputs=("total_assets", "equity_total")),
    Metric("liabilities_to_equity", "Total liabilities to equity", "", "ratio", "x",
           formula="total_liabilities / equity_total", inputs=("total_liabilities", "equity_total")),
    Metric("interest_coverage", "Interest coverage", "", "ratio", "x",
           formula="ebit / interest_expense", inputs=("ebit", "interest_expense")),
    Metric("net_debt_to_ebitda", "Net debt to EBITDA", "", "ratio", "x",
           formula="net_debt / ttm_ebitda", inputs=("net_debt", "ttm_ebitda")),
    Metric("ocf_to_net_income", "Operating cash flow to net income", "", "ratio", "x",
           formula="ttm_ocf / ttm_npat_total", inputs=("ttm_ocf", "ttm_npat_total")),
    Metric("asset_turnover", "Asset turnover", "", "ratio", "x",
           formula="ttm_revenue / avg_total_assets", inputs=("ttm_revenue", "avg_total_assets")),
    Metric("inventory_turnover", "Inventory turnover", "", "ratio", "x",
           formula="ttm_cogs / avg_inventory", inputs=("ttm_cogs", "avg_inventory")),
    Metric("receivables_turnover", "Receivables turnover", "", "ratio", "x",
           formula="ttm_revenue / avg_receivables", inputs=("ttm_revenue", "avg_receivables")),
    Metric("revenue_growth", "Revenue growth (YoY)", "", "ratio", "pct",
           formula="(revenue_t / revenue_t-4 - 1) * 100", inputs=("net_revenue",)),
    Metric("npat_growth", "Net profit growth (YoY)", "", "ratio", "pct",
           formula="(npat_parent_t / npat_parent_t-4 - 1) * 100", inputs=("npat_parent",)),
    Metric("eps_growth", "EPS growth (YoY)", "", "ratio", "pct",
           formula="(eps_t / eps_t-4 - 1) * 100", inputs=("eps",)),
    Metric("book_value_per_share", "Book value per share", "", "ratio", "VND/share",
           formula="equity_parent / shares_outstanding", inputs=("equity_parent", "shares_outstanding")),
    Metric("ttm_ebitda", "TTM EBITDA", "", "flow", "VND",
           formula="sum(last 4 quarters of ebitda)", inputs=("ebitda",)),
    Metric("ttm_npat_total", "TTM net profit (total)", "", "flow", "VND",
           formula="sum(last 4 quarters of npat_total)", inputs=("npat",)),
    Metric("ttm_cogs", "TTM cost of goods sold", "", "flow", "VND",
           formula="sum(last 4 quarters of cogs)", inputs=("cogs",)),
    Metric("npat_total", "Net profit after tax (total)", "", "flow", "VND",
           formula="npat", inputs=("npat",)),
    Metric("payout_ratio", "Dividend payout ratio", "", "ratio", "pct",
           formula="abs(dividends_paid) / ttm_npat_parent * 100", inputs=("dividends_paid", "ttm_npat_parent")),
    Metric("nim", "Net interest margin (bank)", "", "ratio", "pct",
           formula="ttm_net_interest_income / avg_total_assets * 100", inputs=("ttm_net_interest_income", "avg_total_assets"),
           industries=("bank",)),
    Metric("ttm_net_interest_income", "TTM net interest income (bank)", "", "flow", "VND",
           formula="sum(last 4 quarters of net_interest_income)", inputs=("net_interest_income",), industries=("bank",)),
    Metric("cost_to_income", "Cost to income (bank)", "", "ratio", "pct",
           formula="ttm_operating_expenses / ttm_operating_income_bank * 100",
           inputs=("ttm_operating_expenses", "ttm_operating_income_bank"), industries=("bank",)),
    Metric("ttm_operating_expenses", "TTM operating expenses (bank)", "", "flow", "VND",
           formula="sum(last 4 quarters of operating_expenses)", inputs=("operating_expenses",), industries=("bank",)),
    Metric("ttm_operating_income_bank", "TTM total operating income (bank)", "", "flow", "VND",
           formula="sum(last 4 quarters of bank_operating_income)", inputs=("bank_operating_income",), industries=("bank",)),
    Metric("bank_operating_income", "Total operating income (bank)", "", "flow", "VND",
           formula="net_interest_income + ...", inputs=(), industries=("bank",),
           note="Only available when the template exposes the total; kept separate from corporate revenue."),
    Metric("provision_to_loans", "Credit provision to loans (bank)", "", "ratio", "pct",
           formula="ttm_credit_provision / customer_loans * 100", inputs=("ttm_credit_provision", "customer_loans"),
           industries=("bank",)),
    Metric("ttm_credit_provision", "TTM credit provision (bank)", "", "flow", "VND",
           formula="sum(last 4 quarters of credit_provision)", inputs=("credit_provision",), industries=("bank",)),
    Metric("customer_loans", "Customer loans (bank)", "", "stock", "VND", (
        _VI(r"^cho vay (khách hàng|và cho thuê tài chính khách hàng)$", ids=(4315,), families=BANK),
        _EN(r"^loans, advances (and finance leases )?to customers", families=BANK),
    ), guards=(r"dự phòng", r"provision"), industries=("bank",)),
]}
