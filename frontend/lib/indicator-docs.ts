// frontend/lib/indicator-docs.ts
// Typed, source-of-truth metadata for every indicator on the Market Analysis chart: display name,
// category, units, KaTeX formulas, variable definitions, parameters, initialisation, interpretation
// and limitations.
//
// IMPORTANT: every formula here mirrors frontend/lib/ta.ts (the browser engine that draws the lines),
// and the parameter values mirror the constants the chart passes to that engine. Where the engine
// deliberately differs from a textbook convention, the *actual* convention is documented
// (e.g. the RSI seed, the population standard deviation in Bollinger Bands, the un-shifted Ichimoku
// cloud). tools/test_indicator_docs.mjs re-checks these numbers against the engine.

export type IndicatorCategory = "Moving averages" | "Momentum" | "Trend" | "Volatility" | "Volume";

export type FormulaBlock = { label?: string; tex: string; display?: boolean };

export type IndicatorVariable = { sym: string; def: string };

export type IndicatorParameter = { name: string; value: string; note?: string };

export type IndicatorDoc = {
  key: string;                 // matches INDICATOR_DEFS[].key
  title: string;               // full name
  category: IndicatorCategory;
  unit: string;                // "" | "%" | "index"
  decimals: number;
  description: string;         // one sentence, what it measures
  formulas: FormulaBlock[];
  variables: IndicatorVariable[];
  inputs: string;
  params: IndicatorParameter[];
  init: string;                // seeding / warm-up behaviour of the engine
  interpretation: string[];
  limitations: string[];
};

const SMA_VARS: IndicatorVariable[] = [
  { sym: "C_t", def: "closing price of the index at bar t" },
  { sym: "n", def: "lookback period in trading bars" },
  { sym: "t", def: "index of the observation being plotted" },
];

const EMA_VARS: IndicatorVariable[] = [
  ...SMA_VARS,
  { sym: "\\alpha", def: "smoothing factor, 2/(n+1)" },
];

const smaDoc = (n: number): IndicatorDoc => ({
  key: `sma${n}`,
  title: `Simple Moving Average (${n})`,
  category: "Moving averages",
  unit: "",
  decimals: 2,
  description: `Arithmetic mean of the last ${n} closes; a lagging baseline for trend direction.`,
  formulas: [{ tex: String.raw`\mathrm{SMA}_{n}(t) = \frac{1}{n}\sum_{i=0}^{n-1} C_{t-i}`, display: true }],
  variables: SMA_VARS,
  inputs: "Closing price of the index only.",
  params: [
    { name: "Period (n)", value: `${n} bars`, note: "fixed by this chart's overlay" },
    { name: "Minimum observations", value: `${n}`, note: "no value is emitted before n closes exist" },
  ],
  init: `The first value appears on the ${n}th bar (index ${n - 1}); before that the overlay and the readout show N/A. Each bar weights every observation in the window equally.`,
  interpretation: [
    `Price above SMA ${n}: the latest close is above the average of the last ${n} bars.`,
    `Price below SMA ${n}: the latest close is below that average.`,
    "Comparing several SMAs shows the ordering of short-, medium- and long-term averages.",
  ],
  limitations: [
    `All ${n} observations carry equal weight, so the line reacts twice to every price (once entering, once leaving the window).`,
    `The longer the period, the later the average turns — SMA 200 is a slow reference, not a timing signal.`,
    "A single outlier leaves the average only after n bars.",
  ],
});

const emaDoc = (n: number): IndicatorDoc => ({
  key: `ema${n}`,
  title: `Exponential Moving Average (${n})`,
  category: "Moving averages",
  unit: "",
  decimals: 2,
  description: `Exponentially weighted average of closes with a ${n}-bar span; reacts faster than an SMA of the same length.`,
  formulas: [
    { tex: String.raw`\mathrm{EMA}_{t} = \alpha C_t + (1-\alpha)\,\mathrm{EMA}_{t-1}`, display: true },
    { tex: String.raw`\alpha = \frac{2}{n+1}`, display: true },
  ],
  variables: EMA_VARS,
  inputs: "Closing price of the index only.",
  params: [
    { name: "Span (n)", value: `${n} bars` },
    { name: "Smoothing (α)", value: (2 / (n + 1)).toFixed(6), note: "adjust=False, i.e. the recursive form above" },
    { name: "Minimum observations", value: `${n}` },
  ],
  init: "Seeded with the first close of the loaded window and then updated recursively with α = 2/(n+1); the value is published only once n closes have been seen (pandas ewm(adjust=False, min_periods=n)).",
  interpretation: [
    `Price above EMA ${n}: the latest close is above the exponentially weighted average.`,
    `Price below EMA ${n}: the latest close is below it.`,
    "Because recent closes dominate, an EMA turns earlier than an SMA with the same period.",
  ],
  limitations: [
    "Path dependent: the value depends on where the recursive series was seeded.",
    "More sensitive than an SMA, therefore more prone to whipsaw in sideways markets.",
  ],
});

const rsiDoc = (n: number): IndicatorDoc => ({
  key: `rsi${n}`,
  title: `Relative Strength Index (${n})`,
  category: "Momentum",
  unit: "index",
  decimals: 2,
  description: `Bounded 0–100 oscillator comparing the magnitude of recent gains with recent losses over ${n} bars.`,
  formulas: [
    { tex: String.raw`\mathrm{RSI}_t = 100 - \frac{100}{1 + RS_t}`, display: true },
    { tex: String.raw`RS_t = \frac{\overline{G}_t}{\overline{L}_t}`, display: true },
    { tex: String.raw`\overline{G}_t = \tfrac{1}{n}G_t + \left(1-\tfrac{1}{n}\right)\overline{G}_{t-1}`, display: true },
  ],
  variables: [
    { sym: "G_t", def: "max(C_t − C_{t−1}, 0): the gain of the bar" },
    { sym: "L_t", def: "max(C_{t−1} − C_t, 0): the loss of the bar" },
    { sym: "\\overline{G}, \\overline{L}", def: "Wilder-smoothed average gain and average loss" },
    { sym: "n", def: "lookback period" },
  ],
  inputs: "Closing price of the index only (first differences).",
  params: [
    { name: "Period (n)", value: `${n} bars` },
    { name: "Smoothing", value: "Wilder (α = 1/n)" },
    { name: "First value", value: `bar ${n + 1}` },
  ],
  init: "Wilder smoothing seeded with the first observed gain and loss (bar 2), not with an SMA of the first n bars; the first RSI is published at bar index n. If the smoothed loss is zero the engine returns 100 (or 50 when both are zero).",
  interpretation: [
    "70 and above: the recent gains dominate — conventionally labelled an overbought zone.",
    "30 and below: the recent losses dominate — conventionally labelled an oversold zone.",
    "30–70: no conventional extreme.",
  ],
  limitations: [
    "Bounded by construction, so it can stay in an extreme zone for a long time during a strong trend.",
    "Zone labels are descriptive statistics, not reversal forecasts.",
    "Depends on the seed above: values differ slightly from engines that seed with an SMA.",
  ],
});

export const INDICATOR_DOCS: IndicatorDoc[] = [
  smaDoc(10), smaDoc(20), smaDoc(50), smaDoc(100), smaDoc(200),
  emaDoc(9), emaDoc(12), emaDoc(20), emaDoc(26), emaDoc(50),
  rsiDoc(6), rsiDoc(9), rsiDoc(14), rsiDoc(21),

  {
    key: "macd",
    title: "Moving Average Convergence Divergence (12, 26, 9)",
    category: "Momentum",
    unit: "",
    decimals: 2,
    description:
      "Difference between a fast and a slow EMA, with a signal EMA of that difference and a histogram. Values are index points, not percentages.",
    formulas: [
      { tex: String.raw`\mathrm{MACD}_t = \mathrm{EMA}_{12}(C_t) - \mathrm{EMA}_{26}(C_t)`, display: true },
      { tex: String.raw`\mathrm{Signal}_t = \mathrm{EMA}_{9}(\mathrm{MACD}_t)`, display: true },
      { tex: String.raw`\mathrm{Hist}_t = \mathrm{MACD}_t - \mathrm{Signal}_t`, display: true },
    ],
    variables: [
      { sym: "\\mathrm{EMA}_{n}", def: "exponential moving average with span n (see EMA card)" },
      { sym: "C_t", def: "closing price of the index" },
      { sym: "\\mathrm{Hist}_t", def: "histogram bar at bar t" },
    ],
    inputs: "Closing price of the index only.",
    params: [
      { name: "Fast EMA", value: "12 bars" },
      { name: "Slow EMA", value: "26 bars" },
      { name: "Signal EMA", value: "9 bars" },
      { name: "First MACD", value: "bar 26 (both EMAs published)" },
      { name: "First signal", value: "9 published MACD values later" },
    ],
    init: "Both EMAs use the same recursive seeding as the EMA cards; the signal EMA skips bars where MACD is undefined, so it starts once nine MACD values exist.",
    interpretation: [
      "MACD above its signal line: the fast average is pulling away from the slow one.",
      "MACD below its signal line: the fast average is converging on the slow one.",
      "Histogram sign matches MACD − Signal; its magnitude shows how far apart the two lines are.",
    ],
    limitations: [
      "All three components react to the same closes; the histogram is a difference of differences and flips sign often in sideways markets.",
      "Absolute levels are index-point dependent, so MACD values are not comparable across different indices.",
      "Lagging by construction (two nested EMAs).",
    ],
  },

  {
    key: "stoch",
    title: "Stochastic Oscillator (14, 3)",
    category: "Momentum",
    unit: "index",
    decimals: 2,
    description: "Position of the close inside the high–low range of the last 14 bars, smoothed into %K and %D.",
    formulas: [
      { tex: String.raw`\%K_t = 100 \cdot \frac{C_t - L_n}{H_n - L_n}`, display: true },
      { tex: String.raw`\%D_t = \mathrm{SMA}_{3}(\%K_t)`, display: true },
    ],
    variables: [
      { sym: "C_t", def: "closing price of the index" },
      { sym: "H_n", def: "highest high of the last n bars" },
      { sym: "L_n", def: "lowest low of the last n bars" },
      { sym: "n, m", def: "lookback (%K) and smoothing (%D) periods" },
    ],
    inputs: "High, low and close of the index.",
    params: [
      { name: "%K period", value: "14 bars" },
      { name: "%D smoothing", value: "SMA of %K, 3 bars" },
      { name: "First %K", value: "bar 14" },
      { name: "First %D", value: "bar 16" },
    ],
    init: "No smoothing of the raw %K (fast stochastic). A completely flat range returns 50 for %K instead of dividing by zero; %D requires three valid %K values.",
    interpretation: [
      "80 and above: the close sits near the top of its 14-bar range.",
      "20 and below: the close sits near the bottom of its 14-bar range.",
      "%K crossing %D is the classic short-term trigger, shown here as an observation only.",
    ],
    limitations: [
      "Range-bound by construction; can stay pinned at an extreme during a trend.",
      "Uses highs and lows, so a single spike distorts the window until it leaves it.",
    ],
  },

  {
    key: "stochRsi",
    title: "Stochastic RSI (14, 14, 3, 3)",
    category: "Momentum",
    unit: "index",
    decimals: 2,
    description: "The stochastic oscillator applied to RSI values instead of prices, normalising RSI into its own recent range.",
    formulas: [
      { tex: String.raw`\%K^{RSI}_t = 100 \cdot \frac{\mathrm{RSI}_t - \min_{14}(\mathrm{RSI})}{\max_{14}(\mathrm{RSI}) - \min_{14}(\mathrm{RSI})}`, display: true },
      { tex: String.raw`\%D^{RSI}_t = \mathrm{SMA}_{3}(\%K^{RSI}_t)`, display: true },
    ],
    variables: [
      { sym: "\\mathrm{RSI}_t", def: "RSI with the 14-bar period defined on the RSI cards" },
      { sym: "\\min_{14}, \\max_{14}", def: "lowest and highest RSI of the last 14 bars" },
      { sym: "\\%D^{RSI}", def: "3-bar SMA of the normalised %K" },
    ],
    inputs: "Closing price of the index (RSI is derived from it first).",
    params: [
      { name: "RSI period", value: "14 bars" },
      { name: "Stochastic lookback", value: "14 bars" },
      { name: "%K smoothing", value: "SMA, 3 bars" },
      { name: "%D smoothing", value: "SMA, 3 bars" },
    ],
    init: "Uses the engine's RSI(14) series; a window containing an undefined RSI stays undefined, and a flat RSI range returns 50.",
    interpretation: [
      "High values mean RSI itself is near the top of its recent range, not that price is overbought in absolute terms.",
      "Low values mean RSI is near the bottom of its recent range.",
    ],
    limitations: [
      "Highly sensitive: double normalisation makes spikes common.",
      "Needs 14 RSI values before it can start, so it warms up later than plain RSI.",
    ],
  },

  {
    key: "willr",
    title: "Williams %R (14)",
    category: "Momentum",
    unit: "index",
    decimals: 2,
    description: "Inverted position of the close inside the 14-bar high–low range, scaled from −100 to 0.",
    formulas: [{ tex: String.raw`\%R_t = -100 \cdot \frac{H_n - C_t}{H_n - L_n}`, display: true }],
    variables: [
      { sym: "C_t", def: "closing price of the index" },
      { sym: "H_n", def: "highest high of the last n bars" },
      { sym: "L_n", def: "lowest low of the last n bars" },
      { sym: "n", def: "lookback period" },
    ],
    inputs: "High, low and close of the index.",
    params: [
      { name: "Period", value: "14 bars" },
      { name: "Range", value: "−100 … 0" },
    ],
    init: "First value at bar 14; a flat range returns −50 instead of dividing by zero.",
    interpretation: [
      "−20 and above: the close is near the top of the 14-bar range.",
      "−80 and below: the close is near the bottom of the 14-bar range.",
      "It is the mirror of the stochastic %K scaled to negative values.",
    ],
    limitations: [
      "Bounded and range-based, so it saturates in strong trends.",
      "Sensitive to single-bar highs and lows inside the window.",
    ],
  },

  {
    key: "roc",
    title: "Rate of Change (12)",
    category: "Momentum",
    unit: "%",
    decimals: 2,
    description: "Percentage change of the close versus 12 bars ago — a pure momentum reading with no smoothing.",
    formulas: [{ tex: String.raw`\mathrm{ROC}_n(t) = \frac{C_t - C_{t-n}}{C_{t-n}} \times 100`, display: true }],
    variables: [
      { sym: "C_t", def: "closing price of the index at bar t" },
      { sym: "C_{t-n}", def: "closing price n bars earlier" },
      { sym: "n", def: "lookback period" },
    ],
    inputs: "Closing price of the index only.",
    params: [
      { name: "Period", value: "12 bars" },
      { name: "Unit", value: "percent" },
    ],
    init: "First value at bar 12; no smoothing and no seeding required.",
    interpretation: [
      "Positive: the close is higher than 12 bars ago.",
      "Negative: the close is lower than 12 bars ago.",
      "Crossing zero marks the point where the 12-bar comparison flips sign.",
    ],
    limitations: [
      "No smoothing, so it is noisy and dominated by the base-bar price.",
      "A single large move falls out of the window abruptly after n bars.",
    ],
  },

  {
    key: "adx",
    title: "Directional Movement: ADX, +DI, −DI (14)",
    category: "Trend",
    unit: "index",
    decimals: 2,
    description:
      "Three related series: +DI and −DI measure directional pressure, ADX measures how strong the trend is regardless of direction.",
    formulas: [
      { tex: String.raw`+DM_t = \max(H_t - H_{t-1}, 0)\ \text{if}\ (H_t - H_{t-1}) > (L_{t-1} - L_t)`, display: true },
      { tex: String.raw`-DM_t = \max(L_{t-1} - L_t, 0)\ \text{if}\ (L_{t-1} - L_t) > (H_t - H_{t-1})`, display: true },
      { tex: String.raw`+DI = 100 \cdot \frac{\widetilde{+DM}}{\widetilde{TR}}, \quad -DI = 100 \cdot \frac{\widetilde{-DM}}{\widetilde{TR}}`, display: true },
      { tex: String.raw`DX_t = 100 \cdot \frac{\lvert +DI_t - (-DI_t)\rvert}{+DI_t + (-DI_t)}`, display: true },
      { tex: String.raw`ADX_t = \tfrac{1}{n}DX_t + \left(1 - \tfrac{1}{n}\right)ADX_{t-1}`, display: true },
    ],
    variables: [
      { sym: "H_t, L_t", def: "high and low of the index" },
      { sym: "\\widetilde{X}", def: "Wilder-smoothed running sum of X (α = 1/n)" },
      { sym: "TR", def: "true range (see ATR card)" },
      { sym: "n", def: "period" },
    ],
    inputs: "High, low and close of the index.",
    params: [
      { name: "Period", value: "14 bars" },
      { name: "Smoothing", value: "Wilder (α = 1/n)" },
      { name: "First +DI / −DI", value: "bar 14" },
      { name: "First ADX", value: "bar 27 (14 DX values accumulated after the DIs start)" },
    ],
    init: "Directional movement and true range are accumulated over the first 14 bars, then rolled forward with the Wilder running-sum form; ADX is seeded with the arithmetic mean of the first 14 DX values and smoothed afterwards.",
    interpretation: [
      "ADX below 20: little directional strength — the market is often described as trendless.",
      "ADX between 20 and 25: a trend may be developing.",
      "ADX at 25 or above: strong directional movement by the conventional threshold.",
      "+DI above −DI: upward directional pressure dominates (and vice versa).",
      "ADX describes strength only; its direction must be read from the DI lines.",
    ],
    limitations: [
      "Long warm-up (27 bars) and heavy smoothing — it turns slowly.",
      "A high ADX in a falling market is just as 'strong' as in a rising one.",
      "Thresholds such as 20/25 are conventions, not statistically derived cut-offs.",
    ],
  },

  {
    key: "ichimoku",
    title: "Ichimoku Kinko Hyo (9, 26, 52)",
    category: "Trend",
    unit: "",
    decimals: 2,
    description:
      "Four plotted components: Tenkan-sen, Kijun-sen and the two Senkou spans of the 'cloud'. Plotted at the bar where this engine computes them.",
    formulas: [
      { tex: String.raw`\mathrm{Tenkan}_t = \frac{\max_{9}(H) + \min_{9}(L)}{2}`, display: true },
      { tex: String.raw`\mathrm{Kijun}_t = \frac{\max_{26}(H) + \min_{26}(L)}{2}`, display: true },
      { tex: String.raw`\mathrm{Senkou\ A}_t = \frac{\mathrm{Tenkan}_t + \mathrm{Kijun}_t}{2}`, display: true },
      { tex: String.raw`\mathrm{Senkou\ B}_t = \frac{\max_{52}(H) + \min_{52}(L)}{2}`, display: true },
    ],
    variables: [
      { sym: "\\max_k(H)", def: "highest high of the last k bars" },
      { sym: "\\min_k(L)", def: "lowest low of the last k bars" },
      { sym: "\\mathrm{Senkou\\ A/B}", def: "cloud boundary at the bar shown" },
    ],
    inputs: "High and low of the index.",
    params: [
      { name: "Tenkan / conversion", value: "9 bars" },
      { name: "Kijun / base", value: "26 bars" },
      { name: "Senkou B / lagging", value: "52 bars" },
      { name: "Cloud displacement", value: "none in this chart" },
    ],
    init: "Each component starts once its own window is full (9, 26 and 52 bars). The engine plots Senkou A and B at the bar where they are calculated rather than displacing them 26 bars forward.",
    interpretation: [
      "Price above the cloud (above both Senkou spans): price is above both forward-looking ranges.",
      "Price inside the cloud: the two spans disagree — a mixed picture.",
      "Tenkan above Kijun: the short-term midpoint is above the medium-term midpoint.",
    ],
    limitations: [
      "Chikou Span (close shifted 26 bars back) is intentionally not computed: it would display future prices and leak look-ahead information.",
      "Senkou spans are drawn un-shifted, which differs from platforms that displace the cloud by 26 bars — the readout always matches the line drawn here.",
      "The 52-bar component needs a long warm-up.",
    ],
  },

  {
    key: "psar",
    title: "Parabolic SAR (0.02, 0.2)",
    category: "Trend",
    unit: "",
    decimals: 2,
    description: "Trailing stop-and-reverse curve that accelerates towards price within a trend and flips when price crosses it.",
    formulas: [
      { tex: String.raw`SAR_t = SAR_{t-1} + AF\,(EP - SAR_{t-1})`, display: true },
      { tex: String.raw`AF \leftarrow \min(AF + 0.02,\ 0.2)`, display: true },
    ],
    variables: [
      { sym: "SAR_t", def: "current stop-and-reverse level" },
      { sym: "EP", def: "extreme point of the current trend (highest high / lowest low)" },
      { sym: "AF", def: "acceleration factor, starting at 0.02" },
    ],
    inputs: "High and low of the index.",
    params: [
      { name: "Step (AF start and increment)", value: "0.02" },
      { name: "Maximum AF", value: "0.2" },
      { name: "First value", value: "bar 2" },
    ],
    init: "The initial trend is inferred from the first two highs; the curve is then updated per bar, resetting AF to 0.02 on every reversal.",
    interpretation: [
      "Dots below price: the engine is in its rising phase.",
      "Dots above price: the engine is in its falling phase.",
      "A flip marks where the previous trailing level was exceeded.",
    ],
    limitations: [
      "Very sensitive in sideways markets — frequent reversals.",
      "The first bars depend on a two-bar seed.",
    ],
  },

  {
    key: "supertrend",
    title: "Supertrend (10, 3)",
    category: "Trend",
    unit: "",
    decimals: 2,
    description: "ATR-based trailing band that switches between a lower (support) and an upper (resistance) band.",
    formulas: [
      { tex: String.raw`U_t = \frac{H_t + L_t}{2} + 3\,ATR_{10}` , display: true },
      { tex: String.raw`L_t = \frac{H_t + L_t}{2} - 3\,ATR_{10}`, display: true },
      { tex: String.raw`ST_t = \begin{cases} L_t & C_t \ge U^{final}_{t-1}\ \text{or trend up}\\ U_t & \text{otherwise} \end{cases}`, display: true },
    ],
    variables: [
      { sym: "ATR_{10}", def: "Wilder average true range with a 10-bar period" },
      { sym: "U_t, L_t", def: "basic upper and lower bands around the bar midpoint" },
      { sym: "ST_t", def: "the plotted Supertrend line (lower band in an uptrend, upper in a downtrend)" },
    ],
    inputs: "High, low and close of the index.",
    params: [
      { name: "ATR period", value: "10 bars" },
      { name: "Multiplier", value: "3" },
      { name: "First value", value: "bar 10 (first ATR)" },
    ],
    init: "Bands are carried forward with the standard 'ratchet' rule (a band only tightens while the trend holds); the initial direction compares the close with the bar midpoint on the first ATR bar.",
    interpretation: [
      "Line below price: rising phase, the lower band acts as a trailing support.",
      "Line above price: falling phase, the upper band acts as trailing resistance.",
      "The flip point is where price closes beyond the active band.",
    ],
    limitations: [
      "Driven by a single ATR length and multiplier; results change materially with both.",
      "Choppy markets produce repeated band flips.",
    ],
  },

  {
    key: "atr",
    title: "Average True Range (14)",
    category: "Volatility",
    unit: "",
    decimals: 2,
    description: "Wilder-smoothed average of the true range, in index points — an absolute volatility measure, unlike percentage measures.",
    formulas: [
      { tex: String.raw`TR_t = \max\begin{cases} H_t - L_t \\ \lvert H_t - C_{t-1}\rvert \\ \lvert L_t - C_{t-1}\rvert \end{cases}`, display: true },
      { tex: String.raw`ATR_t = \frac{(n-1)\,ATR_{t-1} + TR_t}{n}`, display: true },
    ],
    variables: [
      { sym: "H_t, L_t, C_t", def: "high, low and close of the index" },
      { sym: "C_{t-1}", def: "previous close (used for the gap component)" },
      { sym: "n", def: "smoothing period" },
    ],
    inputs: "High, low and close of the index.",
    params: [
      { name: "Period", value: "14 bars" },
      { name: "Smoothing", value: "Wilder (α = 1/n)" },
      { name: "Unit", value: "index points" },
    ],
    init: "The first ATR is the simple mean of the first 14 true ranges (bar 13), then the Wilder recursion above is applied.",
    interpretation: [
      "Higher ATR: bars are ranging further, in index points.",
      "Lower ATR: bars are compressing.",
      "Express it as a share of price to compare it with percentage-based volatility.",
    ],
    limitations: [
      "Absolute, not relative: a 20-point ATR means different things at 1,000 and at 2,000 points.",
      "Counts gaps as volatility (through the previous close).",
    ],
  },

  {
    key: "bb",
    title: "Bollinger Bands (20, 2)",
    category: "Volatility",
    unit: "",
    decimals: 2,
    description: "A 20-bar moving average with bands two population standard deviations above and below it.",
    formulas: [
      { tex: String.raw`\mathrm{Middle}_t = \mathrm{SMA}_{20}(C_t)`, display: true },
      { tex: String.raw`\mathrm{Upper}_t = \mathrm{Middle}_t + 2\sigma_t, \quad \mathrm{Lower}_t = \mathrm{Middle}_t - 2\sigma_t`, display: true },
      { tex: String.raw`\sigma_t = \sqrt{\frac{1}{n}\sum_{i=0}^{n-1}\left(C_{t-i} - \mathrm{Middle}_t\right)^2}`, display: true },
    ],
    variables: [
      { sym: "C_t", def: "closing price of the index" },
      { sym: "\\sigma_t", def: "population standard deviation of the last n closes (divides by n)" },
      { sym: "n, k", def: "window length and band multiplier" },
    ],
    inputs: "Closing price of the index only.",
    params: [
      { name: "Period (n)", value: "20 bars" },
      { name: "Multiplier (k)", value: "2" },
      { name: "Standard deviation", value: "population (ddof = 0)" },
    ],
    init: "Bands start at bar 20; the deviation is measured around the same 20-bar mean, so the bands are symmetric by construction.",
    interpretation: [
      "Close near the upper band: price is far above its 20-bar mean.",
      "Close near the lower band: price is far below it.",
      "Band width tracks dispersion; widening means volatility expansion, narrowing means contraction.",
      "Touching a band is common in trends — it is not by itself a reversal signal.",
    ],
    limitations: [
      "The population standard deviation is slightly narrower than the sample (ddof = 1) convention used by some platforms.",
      "The bands lag by construction (20-bar window).",
      "Width is not comparable between indices with different price levels.",
    ],
  },

  {
    key: "hv",
    title: "Historical Volatility (20)",
    category: "Volatility",
    unit: "%",
    decimals: 2,
    description: "Annualised standard deviation of daily log returns over 20 bars, expressed in percent.",
    formulas: [
      { tex: String.raw`r_t = \ln\!\left(\frac{C_t}{C_{t-1}}\right)`, display: true },
      { tex: String.raw`\sigma_{20} = \sqrt{\frac{1}{n-1}\sum_{i=0}^{n-1}\left(r_{t-i} - \bar r\right)^2} \cdot \sqrt{252} \cdot 100`, display: true },
    ],
    variables: [
      { sym: "r_t", def: "daily log return" },
      { sym: "\\bar r", def: "mean log return of the window" },
      { sym: "n", def: "window length (20 bars)" },
    ],
    inputs: "Closing price of the index only.",
    params: [
      { name: "Window", value: "20 bars" },
      { name: "Annualisation", value: "√252 trading days" },
      { name: "Standard deviation", value: "sample (ddof = 1)" },
      { name: "Unit", value: "percent per year" },
    ],
    init: "First value once 20 returns exist (bar 20); returns are taken on consecutive stored trading bars, so holidays are not filled.",
    interpretation: [
      "Higher values: realised daily moves have been larger, expressed as an annual rate.",
      "Lower values: calmer realised behaviour.",
      "It describes past dispersion only, not expected future volatility.",
    ],
    limitations: [
      "Backward-looking; it reacts after volatility has already changed.",
      "Depends on the 252-day annualisation convention and the chosen window.",
    ],
  },

  {
    key: "volSma",
    title: "Volume Moving Averages (10, 20, 50)",
    category: "Volume",
    unit: "shares",
    decimals: 0,
    description: "Simple moving averages of traded volume over 10, 20 and 50 bars — the baseline a day's volume is compared with.",
    formulas: [{ tex: String.raw`\overline{V}_n(t) = \frac{1}{n}\sum_{i=0}^{n-1} V_{t-i}`, display: true }],
    variables: [
      { sym: "V_t", def: "volume of the index's constituents at bar t" },
      { sym: "n", def: "window: 10, 20 or 50 bars" },
    ],
    inputs: "Volume series of the index.",
    params: [
      { name: "Periods", value: "10, 20 and 50 bars" },
      { name: "Unit", value: "shares" },
    ],
    init: "Each average starts once its own window is full (10, 20 and 50 bars respectively).",
    interpretation: [
      "Today's volume above the 20-bar average: activity above its recent norm.",
      "Below it: activity below the norm.",
    ],
    limitations: [
      "Volume is not comparable across indices of different size; use relative volume for that.",
      "A single huge session shifts the average for the whole window.",
    ],
  },

  {
    key: "obv",
    title: "On-Balance Volume",
    category: "Volume",
    unit: "shares",
    decimals: 0,
    description: "Cumulative volume signed by the direction of the close — a running total, so only its change matters.",
    formulas: [{ tex: String.raw`OBV_t = OBV_{t-1} + \begin{cases} V_t & C_t > C_{t-1}\\ 0 & C_t = C_{t-1}\\ -V_t & C_t < C_{t-1}\end{cases}`, display: true }],
    variables: [
      { sym: "V_t", def: "volume at bar t" },
      { sym: "C_t, C_{t-1}", def: "close and the previous close" },
    ],
    inputs: "Close and volume of the index.",
    params: [
      { name: "Start", value: "0 at the first bar of the loaded window" },
      { name: "Unit", value: "shares (cumulative)" },
    ],
    init: "Seeded at 0 on the first bar of the loaded window, so the absolute level depends on the window start; compare changes, not levels.",
    interpretation: [
      "Rising OBV: up-day volume outweighs down-day volume over the period.",
      "Falling OBV: down-day volume outweighs up-day volume.",
    ],
    limitations: [
      "Ignores the size of the price move (a +0.01% bar counts as much as +5%).",
      "Absolute values are arbitrary; only the shape is meaningful.",
    ],
  },

  {
    key: "mfi",
    title: "Money Flow Index (14)",
    category: "Volume",
    unit: "index",
    decimals: 2,
    description: "Volume-weighted, bounded 0–100 oscillator — a volume-aware counterpart to RSI.",
    formulas: [
      { tex: String.raw`TP_t = \frac{H_t + L_t + C_t}{3}, \quad MF_t = TP_t \cdot V_t`, display: true },
      { tex: String.raw`MFI_t = 100 - \frac{100}{1 + \frac{\sum_{14} MF^{+}}{\sum_{14} MF^{-}}}`, display: true },
    ],
    variables: [
      { sym: "TP_t", def: "typical price of the bar" },
      { sym: "MF_t", def: "money flow of the bar" },
      { sym: "MF^{+}, MF^{-}", def: "money flow of bars with a rising / falling typical price" },
    ],
    inputs: "High, low, close and volume of the index.",
    params: [
      { name: "Period", value: "14 bars" },
      { name: "Range", value: "0 … 100" },
      { name: "First value", value: "bar 14" },
    ],
    init: "Needs 14 comparisons of consecutive typical prices; when no negative money flow exists in the window the engine returns 100.",
    interpretation: [
      "80 and above: money flow is concentrated in rising bars.",
      "20 and below: money flow is concentrated in falling bars.",
    ],
    limitations: [
      "Sensitive to volume spikes inside the window.",
      "The bounded range invites over-reading in trending markets.",
    ],
  },

  {
    key: "adl",
    title: "Accumulation / Distribution Line",
    category: "Volume",
    unit: "shares",
    decimals: 0,
    description: "Cumulative volume weighted by where the close sits inside each bar's range.",
    formulas: [
      { tex: String.raw`MFM_t = \frac{(C_t - L_t) - (H_t - C_t)}{H_t - L_t}`, display: true },
      { tex: String.raw`A/D_t = A/D_{t-1} + MFM_t \cdot V_t`, display: true },
    ],
    variables: [
      { sym: "MFM_t", def: "money flow multiplier in [−1, 1]" },
      { sym: "H_t, L_t, C_t", def: "high, low and close of the bar" },
      { sym: "V_t", def: "volume of the bar" },
    ],
    inputs: "High, low, close and volume of the index.",
    params: [
      { name: "Start", value: "0 at the first bar of the loaded window" },
      { name: "Flat bar", value: "contributes 0 (H = L)" },
    ],
    init: "Seeded at 0 on the first bar of the loaded window; a bar with no range contributes nothing instead of dividing by zero.",
    interpretation: [
      "Rising line: closes have been finishing near the tops of their ranges on volume.",
      "Falling line: closes have been finishing near the lows.",
    ],
    limitations: [
      "Cumulative, so the level depends on the window start.",
      "Uses index-level aggregates, not order-flow data.",
    ],
  },

  {
    key: "relVol",
    title: "Relative Volume (20)",
    category: "Volume",
    unit: "×",
    decimals: 2,
    description: "Volume divided by its own 20-bar average — a scale-free measure of how active the session was.",
    formulas: [{ tex: String.raw`RV_t = \frac{V_t}{\overline{V}_{20}(t)}`, display: true }],
    variables: [
      { sym: "V_t", def: "volume at bar t" },
      { sym: "\\overline{V}_{20}", def: "20-bar simple moving average of volume" },
    ],
    inputs: "Volume series of the index.",
    params: [
      { name: "Baseline", value: "Volume SMA 20" },
      { name: "Unit", value: "× (multiple of the average)" },
    ],
    init: "Undefined until the 20-bar volume average exists (bar 20).",
    interpretation: [
      "Above 1: the session traded more than its 20-bar average.",
      "Around 1: in line with the average.",
      "Below 1: quieter than the average.",
    ],
    limitations: [
      "The baseline itself includes the bar being measured.",
      "Index-level volume aggregates constituent volumes, which can double-count baskets.",
    ],
  },
];

export const DOC_BY_KEY: Record<string, IndicatorDoc> = Object.fromEntries(INDICATOR_DOCS.map((d) => [d.key, d]));

export const CATEGORY_ORDER: IndicatorCategory[] = ["Moving averages", "Momentum", "Trend", "Volatility", "Volume"];

export function docFor(key: string): IndicatorDoc | undefined {
  return DOC_BY_KEY[key];
}
