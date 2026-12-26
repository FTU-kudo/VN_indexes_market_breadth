// frontend/lib/signals.ts
/** Types and presentation helpers for the Signal Analysis tab. No data fetching here (see lib/data.ts). */

export type SignalClass = "strong_bullish" | "bullish" | "neutral" | "bearish" | "avoid";
export type Severity = "critical" | "warning" | "info";

export type SignalWarning = { code: string; severity: Severity; text: string; value?: number | null };
/** Codes that read badly as-is in a badge; everything else is displayed verbatim (VOL_SPIKE, HIGH_LEVERAGE...). */
export const WARNING_LABEL: Record<string, string> = {
  LOW_LIQUIDITY: "LOW LIQUIDITY",
  EXIT_RISK: "ILLIQUID / EXIT RISK",
};
export const warningLabel = (code: string) => WARNING_LABEL[code] ?? code;
/** Liquidity vocabulary shared with backend/liquidity.py and the Screener. */
export const LIQUIDITY_BANDS = ["institutional", "tradeable", "low", "illiquid", "unknown"] as const;
/** Method 1.2.0 tiers: 20-session MEDIAN traded value, same lines on HOSE, HNX and UPCOM (config.LIQ_TIER_EDGES_VND). */
export const LIQ_TIERS = ["L1", "L2", "L3", "L4", "L5"] as const;
/** Only these tiers may carry a bullish label or enter the Opportunities list. */
export const LIQ_TIER_TOP: readonly string[] = ["L1", "L2", "L3"];
export const LIQ_TIER_LABEL: Record<string, string> = {
  L1: "L1 · ≥50 bn", L2: "L2 · 10–50 bn", L3: "L3 · 3–10 bn", L4: "L4 · 0.5–3 bn", L5: "L5 · <0.5 bn",
};
export const LIQ_TIER_BADGE: Record<string, string> = {
  L1: "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900/70 dark:bg-emerald-950/40 dark:text-emerald-300",
  L2: "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900/70 dark:bg-emerald-950/40 dark:text-emerald-300",
  L3: "border-sky-200 bg-sky-50 text-sky-700 dark:border-sky-900/70 dark:bg-sky-950/40 dark:text-sky-300",
  L4: "border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900/70 dark:bg-amber-950/40 dark:text-amber-300",
  L5: "border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900/70 dark:bg-rose-950/40 dark:text-rose-300",
};
/** Why the gate capped a class (backend/signals.py `liquidity_gate_panel`). */
export const GATE_REASON: Record<string, string> = {
  illiquid_tier: "Capped at Neutral: tier L5, the median traded value is below 0.5 bn VND.",
  illiquid_band: "Capped at Neutral: the liquidity band is illiquid (value, share count or dead sessions).",
  halted: "Capped at Neutral: no price bar in the last 5 sessions.",
  limit_locked_floor: "Capped at Neutral: locked at the floor in the last 5 sessions.",
  low_liquidity_tier: "Capped at Bullish: tier L4 (median traded value 0.5–3 bn VND).",
  untradeable: "Capped at Neutral: ADV20 is below the untradeable threshold.",
  critical_warning: "Capped at Neutral: a critical warning applies, whatever the score says.",
};
export const gateReasonText = (reason?: string | null) => (reason ? GATE_REASON[reason] ?? reason : "");
export const BAND_BADGE: Record<string, string> = {
  institutional: "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900/70 dark:bg-emerald-950/40 dark:text-emerald-300",
  tradeable: "border-sky-200 bg-sky-50 text-sky-700 dark:border-sky-900/70 dark:bg-sky-950/40 dark:text-sky-300",
  low: "border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900/70 dark:bg-amber-950/40 dark:text-amber-300",
  illiquid: "border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900/70 dark:bg-rose-950/40 dark:text-rose-300",
  unknown: "border-slate-700 bg-slate-950 text-slate-400",
};
export type SignalDriver = { factor: string; family: string; percentile: number | null; contribution: number | null };

export type SignalRow = {
  symbol: string;
  exchange: string;
  sector: string;
  group: string;
  entity_type: string;
  close: number | null;
  chg_pct: number | null;
  adv20_vnd: number | null;
  adv20_vol: number | null;
  zero_vol_days_20: number | null;
  liquidity_band: string;
  /** Method 1.2.0 liquidity block (all optional so an older snapshot still renders). */
  liq_tier?: string | null;
  median_value_vnd?: number | null;
  median_value_120_vnd?: number | null;
  turnover_pct?: number | null;
  days_to_exit?: number | null;
  exit_difficult?: boolean | null;
  spread_bps?: number | null;
  volume_concentration?: number | null;
  stale_days_20?: number | null;
  liq_trend?: number | null;
  liq_score?: number | null;
  cost_bps?: number | null;
  net_score?: number | null;
  class_before_gate?: string | null;
  gate_reason?: string | null;
  score: number | null;
  signal: SignalClass | null;
  confidence: number | null;
  days_in_signal: number | null;
  sub: Record<string, number | null>;
  setups: string[];
  warnings: SignalWarning[];
  drivers: SignalDriver[];
  excluded_reason?: string | null;
  signal_cap?: string | null;
  rank?: number | null;
  data_quality?: {
    bars?: number | null;
    first_bar?: string | null;
    filing_age_days?: number | null;
    liquidity?: string | null;
    has_fundamentals?: boolean | null;
    sector_ranked?: boolean | null;
    bars_in_window?: number | null;
    completeness?: number | null;
    entity_evidence?: string[];
  };
};

export type FactorDoc = { name: string; family: string; direction: number; weight: number; label: string; definition: string };

export type SignalMethod = {
  version: string;
  family_weights: Record<string, number>;
  family_min_available: number;
  min_total_weight: number;
  class_thresholds: Record<string, number>;
  hysteresis: { margin_points: number; sessions: number };
  liquidity: {
    window?: number;
    average?: string;
    min_adv_vnd: number;
    untradeable_adv_vnd: number;
    zero_volume_days: number;
    bands?: Record<string, { adv_vnd: number; adv_vol: number; zero_volume_days?: number }>;
    opportunity_gate?: { adv_vnd: number; adv_vol: number; max_zero_volume_days: number };
    low_band_confidence?: { multiplier: number; cap: number };
    false_breakout_guard?: { adv_vnd: number; damp: number; factors: string[] };
    exit_risk_adv_vnd?: number;
    tiers?: { basis?: string; edges_vnd?: Record<string, number>; l5_below?: number; distribution?: string };
    gate?: { block_to_neutral?: { tiers?: string[]; bands?: string[]; halted?: boolean; limit_locked?: boolean };
             cap_at_bullish?: Record<string, string>; note?: string };
    position?: { size_vnd?: number; participation?: number; impact_coef?: number; assumption?: string };
    costs_assumed?: { brokerage_per_side_bps?: number; sell_tax_bps?: number; net_score?: string };
    market_regime?: { window?: number; thin_pct?: number; ample_pct?: number; states?: string[] };
    warnings?: string[];
    liquidity_is_not_alpha?: boolean;
  };
  eligibility: { min_bars_full: number; min_bars_technical: number; halted_sessions: number };
  price_limits: Record<string, number>;
  price_limits_note: string;
  warnings: Record<string, { severity: Severity; group: string; text: string }>;
  setups: Record<string, { label: string; text: string }>;
  entity_weights: Record<string, Record<string, number>>;
  factors: FactorDoc[];
  validation: { horizons: number[]; costs_bps: { brokerage_per_side: number; sell_tax: number } };
  notes: string[];
};

export type SignalSnapshot = {
  as_of: string;
  method_version: string;
  liquidity?: LiquidityBlock;
  regime: { state: string; vnindex_vs_sma200: number | null; breadth_composite: number | null };
  universe: { total: number; eligible: number; excluded: Record<string, number> };
  method: SignalMethod;
  rows: SignalRow[];
};

export type SectorHeat = { sector: string; n: number; n_scored: number; median_score: number | null; pct_bullish: number | null; pct_critical: number | null };
export type PickRow = Pick<SignalRow, "symbol" | "exchange" | "sector" | "entity_type" | "score" | "signal" | "confidence" | "setups" | "adv20_vnd" | "adv20_vol" | "zero_vol_days_20" | "liquidity_band" | "close" | "chg_pct" | "warnings"> & {
  drivers: string[]; signal_cap?: string | null;
  liq_tier?: string | null; median_value_vnd?: number | null; days_to_exit?: number | null;
  net_score?: number | null; class_before_gate?: string | null; gate_reason?: string | null;
};

/** Market-level liquidity block written by calculate_signals (method 1.2.0). */
export type LiquidityBlock = {
  market: { tv_bn: number | null; p20_bn: number | null; median_bn: number | null; percentile: number | null;
            state: string; dry?: boolean; warning?: string | null };
  tiers: Record<string, number>;
  tier_edges_vnd: Record<string, number>;
  gate: { bullish_before: number; bullish_after: number; capped: number; reasons: Record<string, number> };
  assumptions: { position_vnd?: number; participation?: number; impact_coef?: number; note?: string };
};

export type SignalSummary = {
  as_of: string;
  method_version: string;
  liquidity?: LiquidityBlock;
  counts: Record<string, number>;
  coverage: { total: number; eligible: number; excluded: Record<string, number>; illiquid: number; untradeable: number;
              bands?: Record<string, number>; opportunity_eligible?: number };
  warnings: { by_code: Record<string, number>; by_severity: Record<string, number>; stocks_with_critical: number };
  sector_heat: SectorHeat[];
  opportunities: PickRow[];
  risks: PickRow[];
  regime_history: { date: string; state: string }[];
};

export type SignalChanges = {
  as_of: string;
  previous_session: string | null;
  new_bullish: { symbol: string; from: string; to: string; score: number }[];
  upgrades: { symbol: string; from: string; to: string; score: number }[];
  downgrades: { symbol: string; from: string; to: string; score: number }[];
  new_critical: { symbol: string; code: string; text: string }[];
};

export type ScoreHistory = { as_of: string; dates: string[]; symbols: string[]; scores: (number | null)[][] };

export type EraStats = { mean: number | null; n: number; from: string | null; to: string | null; t_stat_nw?: number | null };
export type HorizonResult = {
  horizon_sessions: number;
  ic: { all: EraStats; pre_2020: EraStats; post_2020: EraStats };
  deciles: {
    deciles: Record<string, number>;
    n_dates: number;
    spread_d10_d1?: number;
    spread_net_of_costs?: number;
    hit_rate_top_decile_beats_mid?: number | null;
    turnover_top_decile?: number | null;
  };
};

/** One IC statistic: null when it could not be measured, never 0. */
export type IcStat = { mean: number | null; n: number; t_stat_nw: number | null };
export type IcEra = { all: IcStat; pre_2020: IcStat; post_2020: IcStat };
/** The same IC on every eligible name ("all") and only on the names the site can publish ("tradeable"). */
export type IcHorizon = { all: IcEra; tradeable: IcEra };

/** Which part of the score carried the relationship, at which horizon. */
export type AttributionEntry = {
  weight: number | null;
  label: string;
  family?: string | null;
  horizons: Record<string, IcHorizon>;
};
export type Attribution = {
  note: string;
  factor_horizons: number[];
  families: Record<string, AttributionEntry>;
  factors: Record<string, AttributionEntry>;
};

/** The rule the Opportunities tab publishes, measured against the tradeable universe with no score at all. */
export type PortfolioHorizon = {
  mean_basket: number | null;
  mean_bench: number | null;
  excess: IcEra;
  hit_rate: number | null;
  mean_mirror_excess: number | null;
  turnover: number | null;
  net_excess_after_turnover: number | null;
  mean_names: number | null;
  mean_pool: number | null;
};
export type Portfolio = {
  rule: string;
  benchmark: string;
  costs: { round_trip_bps: number; note: string };
  horizons: Record<string, PortfolioHorizon>;
};

/** A second weight set recomposed from the same panels and judged on the holdout era only. */
export type MethodComparison = {
  note: string;
  judged_on: string;
  calibration: string | null;
  methods: Record<string, {
    weights: Record<string, number>;
    ic: Record<string, { tradeable: IcEra }>;
    portfolio: Portfolio;
  }>;
};

/** The published selection against a bar declared before the window it is judged on. */
export type ProductVerdict = {
  rule: string;
  benchmark: string;
  horizon_sessions: number;
  bar: string;
  judged_from: string;
  declared: string;
  status: string;
  observed_in_sample: { n_dates: number; mean_excess: number | null; mean_excess_net: number | null;
                         t_stat_nw: number | null; turnover: number | null; post_2020: number | null } | null;
  judged?: { n_dates: number; mean_excess_net: number; t_stat_nw: number; passed: boolean };
};

export type SignalValidation = {
  as_of: string;
  method_version: string;
  status: "validated" | "experimental";
  status_note: string;
  period: { from: string; to: string; rebalance: string; n_rebalance_dates: number; era_split: string };
  universe: { symbols: number; entity_types: Record<string, number>; mean_names_per_date: number | null };
  costs: { brokerage_per_side_bps: number; sell_tax_bps: number; note: string };
  horizons: Record<string, HorizonResult>;
  by_entity_type_20d: Record<string, { n_names: number; n_dates: number; mean_ic: number | null; t_stat_nw: number | null }>;
  by_liquidity_20d: Record<string, { n_names: number; n_dates: number; mean_ic: number | null; t_stat_nw: number | null }>;
  warnings_20d: Record<string, { n_dates_with: number; mean_forward_20d_with: number | null; mean_forward_20d_without: number | null; mean_forward_max_dd_with: number | null; mean_forward_max_dd_without: number | null }>;
  limitations: string[];
  weights: Record<string, number>;
  attribution?: Attribution;
  portfolio?: Portfolio;
  method_comparison?: MethodComparison;
  product?: ProductVerdict;
};

export const CLASS_LABEL: Record<SignalClass, string> = {
  strong_bullish: "Strong bullish",
  bullish: "Bullish",
  neutral: "Neutral",
  bearish: "Bearish",
  avoid: "Avoid",
};

/** Never "buy"/"sell": a bearish class means avoid or reduce (no retail short selling in Vietnam). */
export const CLASS_MEANING: Record<SignalClass, string> = {
  strong_bullish: "Several independent families agree on strength",
  bullish: "Setup is constructive, not a recommendation",
  neutral: "No meaningful edge either way",
  bearish: "Weak structure: reduce exposure, do not add",
  avoid: "Weak structure plus risk flags: avoid",
};

export const CLASS_BADGE: Record<SignalClass, string> = {
  strong_bullish: "border-emerald-300 bg-emerald-50 text-emerald-800 dark:border-emerald-800/70 dark:bg-emerald-950/60 dark:text-emerald-300",
  bullish: "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900/70 dark:bg-emerald-950/40 dark:text-emerald-400",
  neutral: "border-slate-300 bg-slate-100 text-slate-600 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-300",
  bearish: "border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900/70 dark:bg-rose-950/40 dark:text-rose-400",
  avoid: "border-rose-300 bg-rose-50 text-rose-800 dark:border-rose-800/70 dark:bg-rose-950/60 dark:text-rose-300",
};

export const CLASS_DOT: Record<SignalClass, string> = {
  strong_bullish: "bg-emerald-500",
  bullish: "bg-emerald-400",
  neutral: "bg-slate-400",
  bearish: "bg-rose-400",
  avoid: "bg-rose-500",
};

export const SEVERITY_BADGE: Record<Severity, string> = {
  critical: "border-rose-300 bg-rose-50 text-rose-800 dark:border-rose-800/70 dark:bg-rose-950/60 dark:text-rose-300",
  warning: "border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-800/70 dark:bg-amber-950/50 dark:text-amber-300",
  info: "border-slate-300 bg-slate-100 text-slate-600 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-400",
};

export const FAMILY_LABEL: Record<string, string> = {
  trend: "Trend",
  momentum: "Momentum",
  rel_strength: "Relative strength",
  flow: "Money flow",
  value_quality: "Value & quality",
  risk: "Risk",
};

export const REGIME_LABEL: Record<string, string> = {
  "risk-on": "Risk-on",
  neutral: "Neutral",
  "risk-off": "Risk-off",
};

export const SETUP_LABEL: Record<string, string> = {
  BREAKOUT: "Breakout",
  PULLBACK_IN_UPTREND: "Pullback in uptrend",
  TREND_REVERSAL_UP: "Trend reversal up",
  OVERSOLD_BOUNCE: "Oversold bounce",
  ACCUMULATION: "Accumulation",
  NEW_52W_HIGH: "New 52-week high",
  RS_LEADER: "RS leader",
};

/** VND with a unit that fits: 1,234,567,890 -> "1.2 bn". */
export function vnd(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "–";
  if (v >= 1e12) return `${(v / 1e12).toFixed(2)} tn`;
  if (v >= 1e9) return `${(v / 1e9).toFixed(1)} bn`;
  if (v >= 1e6) return `${(v / 1e6).toFixed(0)} m`;
  return v.toFixed(0);
}

export function pct(v: number | null | undefined, d = 1): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "–";
  return `${v.toFixed(d)}%`;
}

export const classScoreTone = (s: number | null | undefined) =>
  s === null || s === undefined ? "text-slate-400" : s >= 60 ? "text-emerald-600 dark:text-emerald-400" : s <= 40 ? "text-rose-600 dark:text-rose-400" : "text-slate-200";

/** Score history for one symbol as a plottable series (nulls dropped). */
export function scoreSeries(hist: ScoreHistory | null, symbol: string): number[] {
  if (!hist) return [];
  const i = hist.symbols.indexOf(symbol);
  if (i < 0) return [];
  return (hist.scores[i] ?? []).map((v) => (v === null || v === undefined || v === -1 ? null : v)).filter((v): v is number => v !== null);
}
