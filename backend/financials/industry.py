# backend/financials/industry.py
"""Industry classification and per-industry methodology.

Classification, strongest signal first:
 1. the statement template (a bank template is a bank, whatever index it sits in),
 2. the VN sector index the symbol belongs to (VNFIN, VNREAL, VNMAT, ...),
 3. otherwise `diversified`, and the analysis says so instead of pretending it knows.

Applicability is explicit and conservative: a bank has no gross margin and no current ratio, an insurer has no
inventory, a securities firm's "revenue" is operating income and its asset turnover compares a trading book to fees.
Metrics that do not describe the business model are NOT_APPLICABLE — excluded from scoring entirely, not scored zero.
Each industry also carries the dimension weights used by the scorer and the extra metrics that matter for it.
"""
from __future__ import annotations

FAMILY_INDUSTRY = {"bank": "bank", "securities": "securities", "insurance": "insurance"}

SECTOR_INDEXES = {
    "VNREAL": "real_estate", "VNMAT": "materials", "VNCONS": "consumer_staples",
    "VNCOND": "consumer_discretionary", "VNIND": "industrials", "VNUTI": "utilities",
    "VNIT": "technology", "VNHEAL": "healthcare", "VNENE": "energy", "VNSI": "services",
}

# Metrics that make no sense for a business model. The reason is stated once per industry in `WHY` below.
_BANK_NA = {
    "gross_revenue", "net_revenue", "cogs", "gross_profit", "gross_margin", "operating_margin", "net_margin",
    "current_assets", "current_liabilities", "current_ratio", "quick_ratio", "working_capital",
    "inventory", "inventory_turnover", "receivables", "receivables_turnover", "asset_turnover",
    "interest_coverage", "net_debt_to_ebitda", "revenue_growth", "fcf", "operating_income",
    "dso", "dio", "dpo", "cash_conversion_cycle", "payables",
}
_INSURANCE_NA = {
    "cogs", "inventory", "inventory_turnover", "current_ratio", "quick_ratio", "working_capital",
    "interest_coverage", "receivables_turnover", "asset_turnover", "operating_income",
    "dio", "dpo", "cash_conversion_cycle",
}
_SECURITIES_NA = {
    "inventory_turnover", "receivables_turnover", "asset_turnover", "operating_profit",
    "dso", "dio", "dpo", "cash_conversion_cycle",
}
_REAL_ESTATE_LOW = {"inventory_turnover", "receivables_turnover", "asset_turnover"}

PROFILES: dict[str, dict] = {
    "bank": {
        "label": "Bank",
        "focus": "net interest margin, cost efficiency, provisioning, capital and leverage",
        "not_applicable": _BANK_NA,
        "why": "bank templates have no cost of goods sold, no gross profit, no current ratio (assets are loans and "
               "deposits are funding, not working capital), and 'revenue' is a total-income concept the template does "
               "not expose as one line",
        "dimensions": {"profitability": 0.40, "growth": 0.15, "leverage": 0.30, "cash": 0.15},
        "metric_weights": {
            "profitability": {"roe": 0.45, "roa": 0.30, "nim": 0.25},
            "growth": {"npat_growth": 0.60, "eps_growth": 0.40},
            "leverage": {"equity_multiplier": 0.30, "debt_to_equity": 0.30, "provision_to_loans": 0.25,
                         "liabilities_to_equity": 0.15},
            "cash": {"ocf_to_net_income": 0.70, "fcf": 0.30},
        },
    },
    "securities": {
        "label": "Securities firm",
        "focus": "return on equity, margin-lending exposure, leverage, earnings stability",
        "not_applicable": _SECURITIES_NA,
        "why": "securities firms live on a trading book: inventory and receivables turnover describe brokerage "
               "settlement, not merchandise, and asset turnover mixes a balance sheet of client funds with fee income",
        "dimensions": {"profitability": 0.40, "growth": 0.20, "leverage": 0.25, "cash": 0.15},
        "metric_weights": {
            "profitability": {"roe": 0.45, "roa": 0.25, "net_margin": 0.20, "gross_margin": 0.10},
            "growth": {"revenue_growth": 0.35, "npat_growth": 0.35, "eps_growth": 0.30},
            "leverage": {"debt_to_equity": 0.55, "liabilities_to_equity": 0.25, "interest_coverage": 0.20},
            "cash": {"ocf_to_net_income": 0.70, "fcf": 0.30},
        },
    },
    "insurance": {
        "label": "Insurer",
        "focus": "underwriting result, combined cost base, investment income, solvency",
        "not_applicable": _INSURANCE_NA,
        "why": "an insurer has no inventory and no working-capital cycle; interest expense is not an operating cost "
               "but an investment-portfolio item, so interest coverage says nothing about the business",
        "dimensions": {"profitability": 0.40, "growth": 0.20, "leverage": 0.20, "cash": 0.20},
        "metric_weights": {
            "profitability": {"roe": 0.40, "roa": 0.25, "net_margin": 0.20, "gross_margin": 0.15},
            "growth": {"revenue_growth": 0.40, "npat_growth": 0.30, "eps_growth": 0.30},
            "leverage": {"debt_to_equity": 0.55, "equity_multiplier": 0.25, "liabilities_to_equity": 0.20},
            "cash": {"ocf_to_net_income": 0.70, "fcf": 0.30},
        },
    },
    "real_estate": {
        "label": "Real estate",
        "focus": "inventory (projects) quality, leverage, interest coverage, operating cash flow",
        "not_applicable": set(),
        "why": "",
        "dimensions": {"profitability": 0.30, "growth": 0.20, "leverage": 0.30, "cash": 0.20},
        "metric_weights": {
            "profitability": {"roe": 0.35, "roa": 0.25, "net_margin": 0.25, "gross_margin": 0.15},
            "growth": {"revenue_growth": 0.40, "npat_growth": 0.40, "eps_growth": 0.20},
            "leverage": {"debt_to_equity": 0.40, "net_debt_to_ebitda": 0.30, "interest_coverage": 0.30},
            "cash": {"ocf_to_net_income": 0.60, "fcf": 0.40},
        },
    },
    "materials": {
        "label": "Materials",
        "focus": "gross margin through commodity cycles, leverage, cash conversion, capex",
        "not_applicable": set(), "why": "",
        "dimensions": {"profitability": 0.35, "growth": 0.20, "leverage": 0.25, "cash": 0.20},
        "metric_weights": {
            "profitability": {"roe": 0.30, "roa": 0.20, "gross_margin": 0.25, "operating_margin": 0.25},
            "growth": {"revenue_growth": 0.40, "npat_growth": 0.40, "eps_growth": 0.20},
            "leverage": {"debt_to_equity": 0.40, "net_debt_to_ebitda": 0.30, "interest_coverage": 0.30},
            "cash": {"ocf_to_net_income": 0.50, "fcf": 0.50},
        },
    },
    "utilities": {
        "label": "Utilities",
        "focus": "regulated cash flows, leverage, capex funding, dividend capacity",
        "not_applicable": set(), "why": "",
        "dimensions": {"profitability": 0.30, "growth": 0.15, "leverage": 0.30, "cash": 0.25},
        "metric_weights": {
            "profitability": {"roe": 0.35, "roa": 0.25, "net_margin": 0.25, "gross_margin": 0.15},
            "growth": {"revenue_growth": 0.40, "npat_growth": 0.40, "eps_growth": 0.20},
            "leverage": {"debt_to_equity": 0.40, "net_debt_to_ebitda": 0.35, "interest_coverage": 0.25},
            "cash": {"ocf_to_net_income": 0.50, "fcf": 0.50},
        },
    },
    "diversified": {
        "label": "Diversified / unclassified",
        "focus": "standard corporate analysis (no sector index membership)",
        "not_applicable": set(), "why": "",
        "dimensions": {"profitability": 0.35, "growth": 0.20, "leverage": 0.25, "cash": 0.20},
        "metric_weights": {
            "profitability": {"roe": 0.35, "roa": 0.20, "net_margin": 0.20, "gross_margin": 0.15, "operating_margin": 0.10},
            "growth": {"revenue_growth": 0.40, "npat_growth": 0.40, "eps_growth": 0.20},
            "leverage": {"debt_to_equity": 0.40, "net_debt_to_ebitda": 0.30, "interest_coverage": 0.30},
            "cash": {"ocf_to_net_income": 0.50, "fcf": 0.50},
        },
    },
}
for _generic in ("consumer_staples", "consumer_discretionary", "industrials", "technology", "healthcare", "energy",
                 "services"):
    PROFILES[_generic] = {**PROFILES["diversified"], "label": _generic.replace("_", " ").title()}
# Retail-like models care about inventory turnover and cash conversion.
PROFILES["consumer_discretionary"] = {
    **PROFILES["consumer_discretionary"],
    "focus": "inventory turnover, gross margin, operating leverage, cash conversion",
    "metric_weights": {
        "profitability": {"roe": 0.30, "gross_margin": 0.30, "net_margin": 0.20, "operating_margin": 0.20},
        "growth": {"revenue_growth": 0.40, "npat_growth": 0.40, "eps_growth": 0.20},
        "leverage": {"debt_to_equity": 0.40, "net_debt_to_ebitda": 0.30, "interest_coverage": 0.30},
        "cash": {"ocf_to_net_income": 0.60, "fcf": 0.40},
    },
}
PROFILES["real_estate"]["metric_weights"]["profitability"]["inventory_turnover"] = 0.0   # long project cycles


def classify(symbol: str, family: str, indexes: list[str] | tuple[str, ...] = ()) -> tuple[str, str]:
    """(industry, how it was determined) — never a silent guess."""
    if family in FAMILY_INDUSTRY:
        return FAMILY_INDUSTRY[family], f"statement template ({family})"
    for idx in indexes or ():
        if idx in SECTOR_INDEXES:
            return SECTOR_INDEXES[idx], f"sector index {idx}"
    return "diversified", "no sector index membership: generic corporate methodology"


def profile(industry: str) -> dict:
    return PROFILES.get(industry, PROFILES["diversified"])


def applicable(industry: str, metric_id: str) -> bool:
    return metric_id not in profile(industry)["not_applicable"]


def why(metric_id: str, industry: str) -> str:
    return f"{metric_id} does not apply to this business model: {profile(industry)['why']}"
