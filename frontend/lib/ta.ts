// Client-side indicator maths for chart overlays. Mirrors backend/indicators.py (same seeding / min_periods).
export type N = number | null;

export function sma(x: number[], n: number): N[] {
  const out: N[] = new Array(x.length).fill(null);
  let s = 0;
  for (let i = 0; i < x.length; i++) {
    s += x[i];
    if (i >= n) s -= x[i - n];
    if (i >= n - 1) out[i] = s / n;
  }
  return out;
}

// pandas ewm(adjust=False, min_periods=n): seeded with the first valid value, emits after n valid observations.
export function ema(x: N[], n: number, alpha = 2 / (n + 1)): N[] {
  const out: N[] = new Array(x.length).fill(null);
  let prev: number | null = null, seen = 0;
  for (let i = 0; i < x.length; i++) {
    const v = x[i];
    if (v === null) continue;
    prev = prev === null ? v : alpha * v + (1 - alpha) * prev;
    seen++;
    if (seen >= n) out[i] = prev;
  }
  return out;
}

export function rsi(c: number[], n = 14): N[] {
  const out: N[] = new Array(c.length).fill(null);
  const a = 1 / n;
  let ag = 0, al = 0;
  for (let i = 1; i < c.length; i++) {
    const d = c[i] - c[i - 1], g = Math.max(d, 0), l = Math.max(-d, 0);
    if (i === 1) { ag = g; al = l; } else { ag = a * g + (1 - a) * ag; al = a * l + (1 - a) * al; }
    if (i >= n) out[i] = al === 0 ? (ag > 0 ? 100 : 50) : 100 - 100 / (1 + ag / al);
  }
  return out;
}

export function macd(c: number[], fast = 12, slow = 26, sig = 9) {
  const ef = ema(c, fast), es = ema(c, slow);
  const line: N[] = c.map((_, i) => (ef[i] !== null && es[i] !== null ? (ef[i] as number) - (es[i] as number) : null));
  const signal = ema(line, sig);
  const hist: N[] = line.map((v, i) => (v !== null && signal[i] !== null ? v - (signal[i] as number) : null));
  return { line, signal, hist };
}

export function bollinger(c: number[], n = 20, k = 2) {
  const mid = sma(c, n);
  const up: N[] = [], lo: N[] = [];
  for (let i = 0; i < c.length; i++) {
    const m = mid[i];
    if (m === null) { up.push(null); lo.push(null); continue; }
    let s = 0;
    for (let j = i - n + 1; j <= i; j++) s += (c[j] - m) ** 2;
    const sd = Math.sqrt(s / n);
    up.push(m + k * sd); lo.push(m - k * sd);
  }
  return { mid, up, lo };
}

export function stochastic(h: number[], l: number[], c: number[], kPeriod = 14, dPeriod = 3) {
  const k: N[] = new Array(c.length).fill(null);
  for (let i = kPeriod - 1; i < c.length; i++) {
    let hh = -Infinity, ll = Infinity;
    for (let j = i - kPeriod + 1; j <= i; j++) {
      if (h[j] > hh) hh = h[j];
      if (l[j] < ll) ll = l[j];
    }
    k[i] = hh === ll ? 50 : ((c[i] - ll) / (hh - ll)) * 100;
  }
  const d: N[] = new Array(c.length).fill(null);
  for (let i = kPeriod - 1 + dPeriod - 1; i < c.length; i++) {
    let sum = 0, cnt = 0;
    for (let j = i - dPeriod + 1; j <= i; j++) {
      if (k[j] !== null) { sum += k[j] as number; cnt++; }
    }
    if (cnt === dPeriod) d[i] = sum / dPeriod;
  }
  return { k, d };
}

export function williamsR(h: number[], l: number[], c: number[], period = 14): N[] {
  const out: N[] = new Array(c.length).fill(null);
  for (let i = period - 1; i < c.length; i++) {
    let hh = -Infinity, ll = Infinity;
    for (let j = i - period + 1; j <= i; j++) {
      if (h[j] > hh) hh = h[j];
      if (l[j] < ll) ll = l[j];
    }
    out[i] = hh === ll ? -50 : ((hh - c[i]) / (hh - ll)) * -100;
  }
  return out;
}

export function roc(c: number[], period = 12): N[] {
  const out: N[] = new Array(c.length).fill(null);
  for (let i = period; i < c.length; i++) {
    out[i] = c[i - period] !== 0 ? ((c[i] - c[i - period]) / c[i - period]) * 100 : null;
  }
  return out;
}

export function atr(h: number[], l: number[], c: number[], period = 14): N[] {
  const out: N[] = new Array(c.length).fill(null);
  const tr: number[] = new Array(c.length).fill(0);
  for (let i = 0; i < c.length; i++) {
    tr[i] = i === 0 ? h[i] - l[i] : Math.max(h[i] - l[i], Math.abs(h[i] - c[i - 1]), Math.abs(l[i] - c[i - 1]));
  }
  let sum = 0;
  for (let i = 0; i < c.length; i++) {
    if (i < period) {
      sum += tr[i];
      if (i === period - 1) out[i] = sum / period;
    } else {
      out[i] = ((out[i - 1] as number) * (period - 1) + tr[i]) / period;
    }
  }
  return out;
}

export function adx(h: number[], l: number[], c: number[], period = 14) {
  const len = c.length;
  const plusDI: N[] = new Array(len).fill(null);
  const minusDI: N[] = new Array(len).fill(null);
  const adxArr: N[] = new Array(len).fill(null);
  if (len < period * 2) return { adx: adxArr, plusDI, minusDI };

  const tr: number[] = new Array(len).fill(0);
  const dmPlus: number[] = new Array(len).fill(0);
  const dmMinus: number[] = new Array(len).fill(0);
  for (let i = 1; i < len; i++) {
    tr[i] = Math.max(h[i] - l[i], Math.abs(h[i] - c[i - 1]), Math.abs(l[i] - c[i - 1]));
    const up = h[i] - h[i - 1], dn = l[i - 1] - l[i];
    dmPlus[i] = up > dn && up > 0 ? up : 0;
    dmMinus[i] = dn > up && dn > 0 ? dn : 0;
  }

  let sTR = 0, sP = 0, sM = 0;
  const dx: N[] = new Array(len).fill(null);
  for (let i = 1; i < len; i++) {
    if (i <= period) {
      sTR += tr[i]; sP += dmPlus[i]; sM += dmMinus[i];
      if (i < period) continue;
    } else {
      sTR = sTR - sTR / period + tr[i];
      sP = sP - sP / period + dmPlus[i];
      sM = sM - sM / period + dmMinus[i];
    }
    const pdi = sTR > 0 ? (sP / sTR) * 100 : 0;
    const mdi = sTR > 0 ? (sM / sTR) * 100 : 0;
    plusDI[i] = pdi;
    minusDI[i] = mdi;
    dx[i] = pdi + mdi > 0 ? (Math.abs(pdi - mdi) / (pdi + mdi)) * 100 : 0;
  }

  let dxSum = 0, dxCnt = 0;
  for (let i = period; i < len; i++) {
    if (dx[i] === null) continue;
    if (dxCnt < period) {
      dxSum += dx[i] as number;
      dxCnt++;
      if (dxCnt === period) adxArr[i] = dxSum / period;
    } else {
      adxArr[i] = ((adxArr[i - 1] as number) * (period - 1) + (dx[i] as number)) / period;
    }
  }
  return { adx: adxArr, plusDI, minusDI };
}

export function obv(c: number[], v: number[]): number[] {
  const out: number[] = new Array(c.length).fill(0);
  for (let i = 1; i < c.length; i++) {
    out[i] = c[i] > c[i - 1] ? out[i - 1] + v[i] : c[i] < c[i - 1] ? out[i - 1] - v[i] : out[i - 1];
  }
  return out;
}

export function mfi(h: number[], l: number[], c: number[], v: number[], period = 14): N[] {
  const out: N[] = new Array(c.length).fill(null);
  const tp = c.map((ci, i) => (h[i] + l[i] + ci) / 3);
  const mf = tp.map((t, i) => t * v[i]);
  for (let i = period; i < c.length; i++) {
    let pos = 0, neg = 0;
    for (let j = i - period + 1; j <= i; j++) {
      if (tp[j] > tp[j - 1]) pos += mf[j];
      else if (tp[j] < tp[j - 1]) neg += mf[j];
    }
    out[i] = neg === 0 ? 100 : 100 - 100 / (1 + pos / neg);
  }
  return out;
}

export function adl(h: number[], l: number[], c: number[], v: number[]): number[] {
  const out: number[] = new Array(c.length).fill(0);
  for (let i = 0; i < c.length; i++) {
    const rng = h[i] - l[i];
    const mfm = rng > 0 ? ((c[i] - l[i]) - (h[i] - c[i])) / rng : 0;
    out[i] = (i > 0 ? out[i - 1] : 0) + mfm * v[i];
  }
  return out;
}

export function supertrend(h: number[], l: number[], c: number[], period = 10, mult = 3) {
  const a = atr(h, l, c, period);
  const line: N[] = new Array(c.length).fill(null);
  const dir: (1 | -1 | null)[] = new Array(c.length).fill(null);
  let upper = 0, lower = 0, trend: 1 | -1 = 1;
  for (let i = 0; i < c.length; i++) {
    const av = a[i];
    if (av === null) continue;
    const mid = (h[i] + l[i]) / 2;
    const bu = mid + mult * av, bl = mid - mult * av;
    if (i === period - 1) {
      upper = bu; lower = bl; trend = c[i] >= mid ? 1 : -1;
    } else {
      upper = bu < upper || c[i - 1] > upper ? bu : upper;
      lower = bl > lower || c[i - 1] < lower ? bl : lower;
      if (trend === 1 && c[i] < lower) trend = -1;
      else if (trend === -1 && c[i] > upper) trend = 1;
    }
    dir[i] = trend;
    line[i] = trend === 1 ? lower : upper;
  }
  return { line, dir };
}

export function parabolicSar(h: number[], l: number[], step = 0.02, maxStep = 0.2): N[] {
  const out: N[] = new Array(h.length).fill(null);
  if (h.length < 2) return out;
  let bull = h[1] >= h[0], sar = bull ? l[0] : h[0], ep = bull ? h[1] : l[1], af = step;
  for (let i = 1; i < h.length; i++) {
    sar = sar + af * (ep - sar);
    if (bull) {
      if (l[i] < sar) { bull = false; sar = ep; ep = l[i]; af = step; }
      else if (h[i] > ep) { ep = h[i]; af = Math.min(af + step, maxStep); }
    } else {
      if (h[i] > sar) { bull = true; sar = ep; ep = h[i]; af = step; }
      else if (l[i] < ep) { ep = l[i]; af = Math.min(af + step, maxStep); }
    }
    out[i] = sar;
  }
  return out;
}

export function ichimoku(h: number[], l: number[]) {
  const mid = (a: number[], b: number[], idx: number, p: number): N => {
    if (idx < p - 1) return null;
    let hh = -Infinity, ll = Infinity;
    for (let j = idx - p + 1; j <= idx; j++) { if (a[j] > hh) hh = a[j]; if (b[j] < ll) ll = b[j]; }
    return (hh + ll) / 2;
  };
  const tenkan = h.map((_, i) => mid(h, l, i, 9));
  const kijun = h.map((_, i) => mid(h, l, i, 26));
  const senkouA: N[] = h.map((_, i) => (tenkan[i] !== null && kijun[i] !== null ? ((tenkan[i] as number) + (kijun[i] as number)) / 2 : null));
  const senkouB: N[] = h.map((_, i) => mid(h, l, i, 52));
  return { tenkan, kijun, senkouA, senkouB };
}

/** Rolling mean over a series that may contain leading nulls: a window is only used when it is full. */
function rollingMean(x: N[], n: number): N[] {
  const out: N[] = new Array(x.length).fill(null);
  for (let i = n - 1; i < x.length; i++) {
    let s = 0, ok = true;
    for (let j = i - n + 1; j <= i; j++) {
      const v = x[j];
      if (v === null) { ok = false; break; }
      s += v;
    }
    if (ok) out[i] = s / n;
  }
  return out;
}

/** Stochastic RSI: %K = position of RSI inside its own lookback range, %D = SMA(%K, dPeriod). */
export function stochasticRsi(c: number[], rsiPeriod = 14, stochPeriod = 14, kPeriod = 3, dPeriod = 3) {
  const r = rsi(c, rsiPeriod);
  const raw: N[] = new Array(c.length).fill(null);
  for (let i = stochPeriod - 1; i < c.length; i++) {
    let hh = -Infinity, ll = Infinity, ok = true;
    for (let j = i - stochPeriod + 1; j <= i; j++) {
      const v = r[j];
      if (v === null) { ok = false; break; }
      if (v > hh) hh = v;
      if (v < ll) ll = v;
    }
    if (!ok) continue;
    const cur = r[i] as number;
    raw[i] = hh === ll ? 50 : ((cur - ll) / (hh - ll)) * 100;
  }
  return { k: rollingMean(raw, kPeriod), d: rollingMean(rollingMean(raw, kPeriod), dPeriod) };
}

/** Annualised historical volatility (%) of log returns, sample std (ddof=1) — same as backend `hv_n`. */
export function historicalVolatility(c: number[], period = 20, tradingDays = 252): N[] {
  const out: N[] = new Array(c.length).fill(null);
  const lr: N[] = new Array(c.length).fill(null);
  for (let i = 1; i < c.length; i++) {
    if (c[i - 1] > 0 && c[i] > 0) lr[i] = Math.log(c[i] / c[i - 1]);
  }
  for (let i = period; i < c.length; i++) {
    let s = 0, ok = true;
    for (let j = i - period + 1; j <= i; j++) {
      const v = lr[j];
      if (v === null) { ok = false; break; }
      s += v;
    }
    if (!ok) continue;
    const mean = s / period;
    let ss = 0;
    for (let j = i - period + 1; j <= i; j++) ss += ((lr[j] as number) - mean) ** 2;
    out[i] = Math.sqrt(ss / (period - 1)) * Math.sqrt(tradingDays) * 100;
  }
  return out;
}
