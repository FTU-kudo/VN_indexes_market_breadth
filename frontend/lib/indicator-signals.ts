// frontend/lib/indicator-signals.ts
// Neutral, purely descriptive classifications computed from actual indicator values.
//
// Deliberately NOT investment advice: these helpers only translate a number into the conventional
// vocabulary of technical analysis ("above signal", "overbought zone", "rising phase"). They never
// emit buy/sell language and they never predict. Everything is a pure function of the values passed
// in, so tools/test_indicator_docs.mjs can verify the thresholds against the engine.

export type SignalTone = "positive" | "negative" | "caution" | "neutral";

export type Signal = {
  label: string;
  tone: SignalTone;
  note?: string;
};

export type SignalContext = {
  /** close of the displayed bar */
  close: number | null;
  /** index of the displayed bar inside `series` */
  index: number;
  /** values of the indicator's parts on the displayed bar */
  parts: (number | null)[];
  /** full history per part, used for slope / band-width / average comparisons */
  series: (number | null)[][];
};

const nz = (v: number | null | undefined): v is number => typeof v === "number" && Number.isFinite(v);
const pct = (v: number) => `${v >= 0 ? "+" : ""}${v.toFixed(2)}%`;
const val = (s: (number | null)[], i: number): number | null => (i >= 0 && i < s.length && nz(s[i]) ? (s[i] as number) : null);

/** value `back` bars before `index` (null when the series is too short there) */
function back(s: (number | null)[], index: number, bars: number): number | null {
  return val(s, index - bars);
}

export function maAlignment(entries: { label: string; value: number | null }[]): Signal | null {
  const usable = entries.filter((e) => nz(e.value));
  if (usable.length < 3) return null;
  const sorted = [...usable];
  const ascending = sorted.every((e, i) => i === 0 || (e.value as number) <= (sorted[i - 1].value as number));
  const descending = sorted.every((e, i) => i === 0 || (e.value as number) >= (sorted[i - 1].value as number));
  const order = sorted.map((e) => e.value!.toFixed(2)).join(" › ");
  if (ascending) return { label: "Averages stacked short › long", note: order, tone: "neutral" };
  if (descending) return { label: "Averages stacked long › short", note: order, tone: "neutral" };
  return { label: "Averages interleaved", note: order, tone: "neutral" };
}

export function buildSignals(key: string, ctx: SignalContext): Signal[] {
  const { close, parts, series, index } = ctx;
  const out: Signal[] = [];
  const v0 = parts[0] ?? null;

  const priceVs = (label: string, level: number | null, unitSuffix = "") => {
    if (!nz(close) || !nz(level)) return;
    const diff = close - level;
    const relative = level !== 0 ? (diff / level) * 100 : null;
    out.push({
      label: diff >= 0 ? `Price above ${label}` : `Price below ${label}`,
      tone: diff >= 0 ? "positive" : "negative",
      note: relative === null ? undefined : `${pct(relative)}${unitSuffix}`,
    });
  };

  if (/^(sma|ema)\d+$/.test(key)) {
    priceVs(key.replace(/^(sma|ema)(\d+)$/, (_, type, period) => `${type.toUpperCase()} ${period}`), v0);
    return out;
  }

  if (key.startsWith("rsi")) {
    if (!nz(v0)) return out;
    if (v0 >= 70) out.push({ label: "Overbought zone", tone: "caution", note: "≥ 70" });
    else if (v0 <= 30) out.push({ label: "Oversold zone", tone: "caution", note: "≤ 30" });
    else out.push({ label: "Neutral zone", tone: "neutral", note: "30–70" });
    return out;
  }

  switch (key) {
    case "macd": {
      const [line, signal, hist] = parts;
      if (nz(line) && nz(signal)) {
        out.push({ label: line >= signal ? "Above signal line" : "Below signal line", tone: line >= signal ? "positive" : "negative" });
      }
      if (nz(hist)) out.push({ label: hist >= 0 ? "Positive histogram" : "Negative histogram", tone: hist >= 0 ? "positive" : "negative" });
      const prevHist = back(series[2] ?? [], index, 1);
      if (nz(hist) && nz(prevHist) && Math.sign(hist) !== Math.sign(prevHist)) {
        out.push({ label: "Histogram crossed zero", tone: "neutral", note: "vs previous bar" });
      }
      return out;
    }
    case "stoch": {
      const [k, d] = parts;
      if (nz(k)) {
        if (k >= 80) out.push({ label: "Upper zone", tone: "caution", note: "≥ 80" });
        else if (k <= 20) out.push({ label: "Lower zone", tone: "caution", note: "≤ 20" });
        else out.push({ label: "Middle zone", tone: "neutral", note: "20–80" });
      }
      if (nz(k) && nz(d)) out.push({ label: k >= d ? "%K above %D" : "%K below %D", tone: "neutral" });
      return out;
    }
    case "stochRsi": {
      if (!nz(v0)) return out;
      if (v0 >= 80) out.push({ label: "Upper zone", tone: "caution", note: "≥ 80" });
      else if (v0 <= 20) out.push({ label: "Lower zone", tone: "caution", note: "≤ 20" });
      else out.push({ label: "Middle zone", tone: "neutral", note: "20–80" });
      return out;
    }
    case "willr": {
      if (!nz(v0)) return out;
      if (v0 >= -20) out.push({ label: "Upper zone", tone: "caution", note: "≥ −20" });
      else if (v0 <= -80) out.push({ label: "Lower zone", tone: "caution", note: "≤ −80" });
      else out.push({ label: "Middle zone", tone: "neutral", note: "−80 … −20" });
      return out;
    }
    case "roc": {
      if (!nz(v0)) return out;
      out.push({ label: v0 >= 0 ? "Positive over 12 bars" : "Negative over 12 bars", tone: v0 >= 0 ? "positive" : "negative" });
      return out;
    }
    case "adx": {
      const [adx, plus, minus] = parts;
      if (nz(adx)) {
        const zone = adx >= 25 ? "Strong trend" : adx >= 20 ? "Developing trend" : "Weak trend";
        out.push({ label: zone, tone: "neutral", note: adx >= 25 ? "ADX ≥ 25" : adx >= 20 ? "20 ≤ ADX < 25" : "ADX < 20" });
      }
      if (nz(plus) && nz(minus)) {
        out.push({ label: plus >= minus ? "+DI above −DI" : "−DI above +DI", tone: plus >= minus ? "positive" : "negative" });
      }
      return out;
    }
    case "ichimoku": {
      const [tenkan, kijun, spanA, spanB] = parts;
      if (nz(close) && nz(spanA) && nz(spanB)) {
        const top = Math.max(spanA, spanB), bottom = Math.min(spanA, spanB);
        if (close > top) out.push({ label: "Price above cloud", tone: "positive" });
        else if (close < bottom) out.push({ label: "Price below cloud", tone: "negative" });
        else out.push({ label: "Price inside cloud", tone: "neutral" });
      }
      if (nz(tenkan) && nz(kijun)) out.push({ label: tenkan >= kijun ? "Tenkan above Kijun" : "Tenkan below Kijun", tone: "neutral" });
      return out;
    }
    case "psar": {
      if (nz(close) && nz(v0)) out.push({ label: close >= v0 ? "Price above PSAR" : "Price below PSAR", tone: close >= v0 ? "positive" : "negative" });
      return out;
    }
    case "supertrend": {
      if (nz(close) && nz(v0)) out.push({ label: close >= v0 ? "Rising phase" : "Falling phase", tone: close >= v0 ? "positive" : "negative" });
      return out;
    }
    case "atr": {
      if (!nz(v0)) return out;
      if (nz(close) && close > 0) out.push({ label: "Absolute range", tone: "neutral", note: `${((v0 / close) * 100).toFixed(2)}% of price` });
      const prev20 = back(series[0] ?? [], index, 20);
      if (nz(prev20)) out.push({ label: v0 >= prev20 ? "Above 20-bar average" : "Below 20-bar average", tone: "neutral" });
      return out;
    }
    case "bb": {
      const [upper, mid, lower] = parts;
      if (nz(close) && nz(upper) && nz(lower) && upper > lower) {
        const pctB = (close - lower) / (upper - lower);
        const label = pctB >= 0.6667 ? "Upper third of bands" : pctB <= 0.3333 ? "Lower third of bands" : "Middle third of bands";
        out.push({ label, tone: "neutral", note: `%B ${pctB.toFixed(2)}` });
      }
      if (nz(upper) && nz(lower) && nz(mid) && mid !== 0) {
        const width = ((upper - lower) / mid) * 100;
        const prev = { u: back(series[0] ?? [], index, 20), m: back(series[1] ?? [], index, 20), l: back(series[2] ?? [], index, 20) };
        const prevWidth = nz(prev.u) && nz(prev.l) && nz(prev.m) && prev.m !== 0 ? ((prev.u - prev.l) / prev.m) * 100 : null;
        out.push({
          label: nz(prevWidth) ? (width >= prevWidth ? "Width expanding" : "Width contracting") : "Band width",
          tone: "neutral",
          note: `${width.toFixed(2)}% of middle band`,
        });
      }
      return out;
    }
    case "hv": {
      if (!nz(v0)) return out;
      const prev20 = back(series[0] ?? [], index, 20);
      out.push({ label: nz(prev20) ? (v0 >= prev20 ? "Above its level 20 bars ago" : "Below its level 20 bars ago") : "Annualised realised volatility", tone: "neutral" });
      return out;
    }
    case "volSma": {
      const [s10, s20, s50] = parts;
      if (nz(s10) && nz(s20)) out.push({ label: s10 >= s20 ? "10-bar above 20-bar" : "10-bar below 20-bar", tone: "neutral" });
      if (nz(s20) && nz(s50)) out.push({ label: s20 >= s50 ? "20-bar above 50-bar" : "20-bar below 50-bar", tone: "neutral" });
      return out;
    }
    case "obv": {
      if (!nz(v0)) return out;
      const prev20 = back(series[0] ?? [], index, 20);
      if (nz(prev20)) out.push({ label: v0 >= prev20 ? "Rising over 20 bars" : "Falling over 20 bars", tone: v0 >= prev20 ? "positive" : "negative", note: `${Math.round(Math.abs(v0 - prev20)).toLocaleString("en-US")} shares` });
      return out;
    }
    case "mfi": {
      if (!nz(v0)) return out;
      if (v0 >= 80) out.push({ label: "Upper zone", tone: "caution", note: "≥ 80" });
      else if (v0 <= 20) out.push({ label: "Lower zone", tone: "caution", note: "≤ 20" });
      else out.push({ label: "Middle zone", tone: "neutral", note: "20–80" });
      return out;
    }
    case "adl": {
      if (!nz(v0)) return out;
      const prev20 = back(series[0] ?? [], index, 20);
      if (nz(prev20)) out.push({ label: v0 >= prev20 ? "Rising over 20 bars" : "Falling over 20 bars", tone: v0 >= prev20 ? "positive" : "negative" });
      return out;
    }
    case "relVol": {
      if (!nz(v0)) return out;
      const label = v0 >= 1.3 ? "Well above average" : v0 >= 1 ? "Above average" : v0 <= 0.7 ? "Well below average" : "Near average";
      out.push({ label, tone: "neutral", note: `${v0.toFixed(2)}× the 20-bar average` });
      return out;
    }
    default:
      return out;
  }
}

export const SIGNAL_TONE_CLASS: Record<SignalTone, string> = {
  positive: "border-emerald-500/25 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400",
  negative: "border-rose-500/25 bg-rose-500/10 text-rose-600 dark:text-rose-400",
  caution: "border-amber-500/25 bg-amber-500/10 text-amber-600 dark:text-amber-400",
  neutral: "border-slate-700/60 bg-slate-800/60 text-slate-300",
};
