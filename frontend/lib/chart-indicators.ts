// frontend/lib/chart-indicators.ts
// Everything the price chart needs to (a) draw an overlay and (b) print the value of the *hovered*
// historical bar for that overlay. All maths come from lib/ta.ts — this file only wires the existing
// engine to chart colours/labels and builds the date-indexed lookup used by the crosshair readout.
import { N, adl, adx, atr, bollinger, ema, historicalVolatility, ichimoku, macd, mfi, obv, parabolicSar, roc, rsi, sma, stochastic, stochasticRsi, supertrend, williamsR } from "./ta";

export type OhlcvLike = { dates: string[]; o: number[]; h: number[]; l: number[]; c: number[]; v: number[] };

export type IndicatorGroup = "overlay" | "momentum" | "trend" | "volatility" | "volume";
export type ValueFormat = "price" | "int" | "pct" | "ratio";

export type IndicatorPart = {
  label: string;
  color: string;
  format?: ValueFormat;
  width?: 1 | 2;
};

export type IndicatorDef = {
  key: string;
  label: string;
  color: string;
  group: IndicatorGroup;
  /** true = line series on the price scale; false = readout-only (an oscillator does not belong on a price axis) */
  draw: boolean;
  parts: IndicatorPart[];
};

// Colours are the ones already used by the overlays (SMA 20 orange, SMA 50 purple, EMA 12 cyan, ...).
export const INDICATOR_DEFS: IndicatorDef[] = [
  { key: "sma10", label: "SMA 10", color: "#38bdf8", group: "overlay", draw: true, parts: [{ label: "SMA 10", color: "#38bdf8" }] },
  { key: "sma20", label: "SMA 20", color: "#f59e0b", group: "overlay", draw: true, parts: [{ label: "SMA 20", color: "#f59e0b" }] },
  { key: "sma50", label: "SMA 50", color: "#a855f7", group: "overlay", draw: true, parts: [{ label: "SMA 50", color: "#a855f7" }] },
  { key: "sma100", label: "SMA 100", color: "#ec4899", group: "overlay", draw: true, parts: [{ label: "SMA 100", color: "#ec4899" }] },
  // Teal, width 2: red sat on top of the down-candles (also #f43f5e-ish) and the slow line needs to read as a reference.
  { key: "sma200", label: "SMA 200", color: "#2dd4bf", group: "overlay", draw: true, parts: [{ label: "SMA 200", color: "#2dd4bf", width: 2 }] },
  { key: "ema9", label: "EMA 9", color: "#22d3ee", group: "overlay", draw: true, parts: [{ label: "EMA 9", color: "#22d3ee" }] },
  { key: "ema12", label: "EMA 12", color: "#10b981", group: "overlay", draw: true, parts: [{ label: "EMA 12", color: "#10b981" }] },
  { key: "ema20", label: "EMA 20", color: "#fbbf24", group: "overlay", draw: true, parts: [{ label: "EMA 20", color: "#fbbf24" }] },
  { key: "ema26", label: "EMA 26", color: "#8b5cf6", group: "overlay", draw: true, parts: [{ label: "EMA 26", color: "#8b5cf6" }] },
  { key: "ema50", label: "EMA 50", color: "#f43f5e", group: "overlay", draw: true, parts: [{ label: "EMA 50", color: "#f43f5e" }] },
  {
    key: "bb", label: "Bollinger (20,2)", color: "#64748b", group: "overlay", draw: true,
    parts: [
      { label: "BB Upper", color: "#64748b" },
      { label: "BB Middle", color: "#94a3b8" },
      { label: "BB Lower", color: "#64748b" },
    ],
  },
  {
    key: "ichimoku", label: "Ichimoku", color: "#14b8a6", group: "overlay", draw: true,
    parts: [
      { label: "Tenkan", color: "#38bdf8" },
      { label: "Kijun", color: "#f43f5e" },
      { label: "Senkou A", color: "#10b981" },
      { label: "Senkou B", color: "#f59e0b" },
    ],
  },
  { key: "psar", label: "Parabolic SAR", color: "#eab308", group: "overlay", draw: true, parts: [{ label: "PSAR", color: "#eab308" }] },
  { key: "supertrend", label: "Supertrend", color: "#22c55e", group: "overlay", draw: true, parts: [{ label: "Supertrend", color: "#22c55e", width: 2 }] },

  { key: "rsi6", label: "RSI 6", color: "#fb7185", group: "momentum", draw: false, parts: [{ label: "RSI 6", color: "#fb7185" }] },
  { key: "rsi9", label: "RSI 9", color: "#f472b6", group: "momentum", draw: false, parts: [{ label: "RSI 9", color: "#f472b6" }] },
  { key: "rsi14", label: "RSI 14", color: "#e879f9", group: "momentum", draw: false, parts: [{ label: "RSI 14", color: "#e879f9" }] },
  { key: "rsi21", label: "RSI 21", color: "#c084fc", group: "momentum", draw: false, parts: [{ label: "RSI 21", color: "#c084fc" }] },
  {
    key: "macd", label: "MACD (12,26,9)", color: "#3b82f6", group: "momentum", draw: false,
    parts: [
      { label: "MACD", color: "#3b82f6" },
      { label: "MACD Signal", color: "#f59e0b" },
      { label: "MACD Hist", color: "#22c55e" },
    ],
  },
  {
    key: "stoch", label: "Stochastic (14,3)", color: "#38bdf8", group: "momentum", draw: false,
    parts: [
      { label: "Stoch %K", color: "#38bdf8" },
      { label: "Stoch %D", color: "#f59e0b" },
    ],
  },
  {
    key: "stochRsi", label: "Stoch RSI (14)", color: "#a78bfa", group: "momentum", draw: false,
    parts: [
      { label: "StochRSI %K", color: "#a78bfa" },
      { label: "StochRSI %D", color: "#7c3aed" },
    ],
  },
  { key: "willr", label: "Williams %R (14)", color: "#f97316", group: "momentum", draw: false, parts: [{ label: "Williams %R", color: "#f97316" }] },
  { key: "roc", label: "ROC (12)", color: "#06b6d4", group: "momentum", draw: false, parts: [{ label: "ROC 12", color: "#06b6d4", format: "pct" }] },

  {
    key: "adx", label: "ADX (14)", color: "#eab308", group: "trend", draw: false,
    parts: [
      { label: "ADX 14", color: "#eab308" },
      { label: "+DI", color: "#22c55e" },
      { label: "−DI", color: "#f43f5e" },
    ],
  },

  { key: "atr", label: "ATR (14)", color: "#fb923c", group: "volatility", draw: false, parts: [{ label: "ATR 14", color: "#fb923c" }] },
  { key: "hv", label: "Hist Vol (20)", color: "#8b5cf6", group: "volatility", draw: false, parts: [{ label: "Hist Vol 20", color: "#8b5cf6", format: "pct" }] },

  {
    key: "volSma", label: "Volume SMA", color: "#94a3b8", group: "volume", draw: false,
    parts: [
      { label: "Vol SMA 10", color: "#38bdf8", format: "int" },
      { label: "Vol SMA 20", color: "#f59e0b", format: "int" },
      { label: "Vol SMA 50", color: "#a855f7", format: "int" },
    ],
  },
  { key: "obv", label: "OBV", color: "#22d3ee", group: "volume", draw: false, parts: [{ label: "OBV", color: "#22d3ee", format: "int" }] },
  { key: "mfi", label: "MFI (14)", color: "#a3e635", group: "volume", draw: false, parts: [{ label: "MFI 14", color: "#a3e635" }] },
  { key: "adl", label: "A/D Line", color: "#34d399", group: "volume", draw: false, parts: [{ label: "A/D Line", color: "#34d399", format: "int" }] },
  { key: "relVol", label: "Rel Volume", color: "#fbbf24", group: "volume", draw: false, parts: [{ label: "Rel Vol", color: "#fbbf24", format: "ratio" }] },
];

/** key -> one array per `parts` entry, index-aligned with `dates`. Values that cannot be computed are null. */
export type ComputedIndicators = Record<string, (N[])[]>;

export function computeChartIndicators(s: OhlcvLike): ComputedIndicators {
  const { h, l, c, v } = s;
  const macdRes = macd(c, 12, 26, 9);
  const stochRes = stochastic(h, l, c, 14, 3);
  const stochRsiRes = stochasticRsi(c, 14, 14, 3, 3);
  const adxRes = adx(h, l, c, 14);
  const bbRes = bollinger(c, 20, 2);
  const ichiRes = ichimoku(h, l);
  const stRes = supertrend(h, l, c, 10, 3);
  const volSma20 = sma(v, 20);

  return {
    sma10: [sma(c, 10)],
    sma20: [sma(c, 20)],
    sma50: [sma(c, 50)],
    sma100: [sma(c, 100)],
    sma200: [sma(c, 200)],
    ema9: [ema(c, 9)],
    ema12: [ema(c, 12)],
    ema20: [ema(c, 20)],
    ema26: [ema(c, 26)],
    ema50: [ema(c, 50)],
    bb: [bbRes.up, bbRes.mid, bbRes.lo],
    ichimoku: [ichiRes.tenkan, ichiRes.kijun, ichiRes.senkouA, ichiRes.senkouB],
    psar: [parabolicSar(h, l)],
    supertrend: [stRes.line],

    rsi6: [rsi(c, 6)],
    rsi9: [rsi(c, 9)],
    rsi14: [rsi(c, 14)],
    rsi21: [rsi(c, 21)],
    macd: [macdRes.line, macdRes.signal, macdRes.hist],
    stoch: [stochRes.k, stochRes.d],
    stochRsi: [stochRsiRes.k, stochRsiRes.d],
    willr: [williamsR(h, l, c, 14)],
    roc: [roc(c, 12)],

    adx: [adxRes.adx, adxRes.plusDI, adxRes.minusDI],

    atr: [atr(h, l, c, 14)],
    hv: [historicalVolatility(c, 20)],

    volSma: [sma(v, 10), volSma20, sma(v, 50)],
    obv: [obv(c, v)],
    mfi: [mfi(h, l, c, v, 14)],
    adl: [adl(h, l, c, v)],
    relVol: [volSma20.map((m, i) => (m !== null && m > 0 ? v[i] / m : null))],
  };
}

export type PartLookup = Record<string, Map<string, number | null>>;

export const partId = (key: string, part: number) => `${key}#${part}`;

/**
 * Date-keyed lookup: `partId(key, part)` -> Map(trading date -> value).
 * The crosshair only ever does `Map.get(date)`, so nothing depends on array positions matching and a
 * date that is absent (or a part whose array is shorter) resolves to null -> "N/A" instead of a
 * neighbouring bar's value. Built once per dataset, never per mouse move.
 */
export function buildPartLookup(dates: string[], computed: ComputedIndicators): PartLookup {
  const out: PartLookup = {};
  for (const def of INDICATOR_DEFS) {
    const arrays = computed[def.key];
    if (!arrays) continue;
    def.parts.forEach((_, p) => {
      const arr = arrays[p];
      const m = new Map<string, number | null>();
      if (arr) {
        for (let i = 0; i < dates.length; i++) {
          const val = arr[i];
          m.set(dates[i], val === undefined || (typeof val === "number" && !Number.isFinite(val)) ? null : val);
        }
      }
      out[partId(def.key, p)] = m;
    });
  }
  return out;
}

/** Value of `key`'s `part` on the exact trading date, or null (-> N/A). No forward fill, no index maths. */
export function valueOn(lookup: PartLookup, key: string, part: number, date: string | null): number | null {
  if (!date) return null;
  const m = lookup[partId(key, part)];
  if (!m) return null;
  const v = m.get(date);
  return v === undefined ? null : v;
}

export function formatIndicatorValue(v: number | null, format: ValueFormat = "price"): string {
  if (v === null || !Number.isFinite(v)) return "N/A";
  switch (format) {
    case "int":
      return Math.round(v).toLocaleString("en-US");
    case "pct":
      return `${v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}%`;
    case "ratio":
      return `${v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}×`;
    default:
      return v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
}

/** The overlays a fresh chart starts with: SMA 20 + SMA 50 (short/medium) and SMA 200 (the long-term reference). */
export const DEFAULT_ENABLED_KEYS = ["sma20", "sma50", "sma200"] as const;

export function defaultActiveIndicators(): Record<string, boolean> {
  const out: Record<string, boolean> = {};
  for (const def of INDICATOR_DEFS) out[def.key] = (DEFAULT_ENABLED_KEYS as readonly string[]).includes(def.key);
  return out;
}

export const GROUP_LABELS: Record<IndicatorGroup, string> = {
  overlay: "Overlays",
  momentum: "Momentum",
  trend: "Trend",
  volatility: "Volatility",
  volume: "Volume & flow",
};
