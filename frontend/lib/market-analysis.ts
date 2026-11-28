// Pure quantitative helpers for the Market Analysis module.
import { useEffect, useState } from "react";
import { Columnar, getJSON, PriceYear } from "./data";
import { adx, atr, bollinger, macd, mfi, obv, rsi, sma, stochastic } from "./ta";

export type IndexCategory = "Main Market" | "Broad Market" | "Sector" | "Other";

export type IndexMeta = {
  symbol: string;
  name: string;
  category: IndexCategory;
  exchange: string;
};

const INDEX_CATALOG: Record<string, { name: string; category: IndexCategory; exchange: string }> = {
  VNINDEX: { name: "VN-Index (HOSE Composite)", category: "Main Market", exchange: "HOSE" },
  VN30: { name: "VN30 Large Cap", category: "Main Market", exchange: "HOSE" },
  HNXINDEX: { name: "HNX-Index (Hanoi Composite)", category: "Main Market", exchange: "HNX" },
  UPCOMINDEX: { name: "UPCoM-Index", category: "Main Market", exchange: "UPCOM" },
  VN100: { name: "VN100 Index", category: "Broad Market", exchange: "HOSE" },
  VNALL: { name: "VNAllshare", category: "Broad Market", exchange: "HOSE" },
  VNMID: { name: "VNMidcap", category: "Broad Market", exchange: "HOSE" },
  VNSML: { name: "VNSmallcap", category: "Broad Market", exchange: "HOSE" },
  VNX50: { name: "VNX50", category: "Broad Market", exchange: "HOSE+HNX" },
  VNXALL: { name: "VNXAllshare", category: "Broad Market", exchange: "HOSE+HNX" },
  VNDIAMOND: { name: "VN Diamond", category: "Broad Market", exchange: "HOSE" },
  VNFINLEAD: { name: "VNFin Lead", category: "Sector", exchange: "HOSE" },
  VNFINSELECT: { name: "VNFin Select", category: "Sector", exchange: "HOSE" },
  VNSI: { name: "VN Sustainability", category: "Other", exchange: "HOSE" },
  VNCOND: { name: "Consumer Discretionary", category: "Sector", exchange: "HOSE" },
  VNCONS: { name: "Consumer Staples", category: "Sector", exchange: "HOSE" },
  VNENE: { name: "Energy", category: "Sector", exchange: "HOSE" },
  VNFIN: { name: "Financials", category: "Sector", exchange: "HOSE" },
  VNHEAL: { name: "Health Care", category: "Sector", exchange: "HOSE" },
  VNIND: { name: "Industrials", category: "Sector", exchange: "HOSE" },
  VNIT: { name: "Information Technology", category: "Sector", exchange: "HOSE" },
  VNMAT: { name: "Materials", category: "Sector", exchange: "HOSE" },
  VNREAL: { name: "Real Estate", category: "Sector", exchange: "HOSE" },
  VNUTI: { name: "Utilities", category: "Sector", exchange: "HOSE" },
};

export function classifyIndex(symbol: string): IndexMeta {
  const known = INDEX_CATALOG[symbol];
  if (known) return { symbol, ...known };
  return { symbol, name: symbol, category: "Other", exchange: "VN" };
}

export type OhlcvSeries = {
  dates: string[];
  o: number[];
  h: number[];
  l: number[];
  c: number[];
  v: number[];
};

export function extractOhlcv(col: Columnar | null): OhlcvSeries | null {
  if (!col || !col.dates?.length) return null;
  const s = col.series;
  const rawC = s.close ?? [];
  const dates: string[] = [];
  const o: number[] = [], h: number[] = [], l: number[] = [], c: number[] = [], v: number[] = [];
  for (let i = 0; i < col.dates.length; i++) {
    const ci = rawC[i];
    if (typeof ci !== "number" || !Number.isFinite(ci)) continue;
    const oi = typeof s.open?.[i] === "number" ? (s.open[i] as number) : ci;
    const hi = typeof s.high?.[i] === "number" ? (s.high[i] as number) : ci;
    const li = typeof s.low?.[i] === "number" ? (s.low[i] as number) : ci;
    const vi = typeof s.volume?.[i] === "number" ? (s.volume[i] as number) : 0;
    dates.push(col.dates[i]);
    o.push(oi);
    h.push(Math.max(oi, hi, li, ci));
    l.push(Math.min(oi, hi, li, ci));
    c.push(ci);
    v.push(vi);
  }
  return dates.length ? { dates, o, h, l, c, v } : null;
}

export function useIndexOhlcv(symbol: string): { data: OhlcvSeries | null; loading: boolean } {
  const [data, setData] = useState<OhlcvSeries | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let live = true;
    setLoading(true);
    const curYear = new Date().getFullYear();
    const years = [curYear - 2, curYear - 1, curYear];
    Promise.all(years.map((y) => getJSON<PriceYear>(`prices/indexes/${symbol}/${y}.json`))).then((parts) => {
      if (!live) return;
      const dates: string[] = [];
      const o: number[] = [], h: number[] = [], l: number[] = [], c: number[] = [], v: number[] = [];
      const seen = new Set<string>();
      for (const p of parts) {
        if (!p?.d?.length) continue;
        for (let i = 0; i < p.d.length; i++) {
          const dt = p.d[i];
          if (seen.has(dt)) continue;
          const oi = p.o[i], hi = p.h[i], li = p.l[i], ci = p.c[i], vi = p.v[i] ?? 0;
          if (![oi, hi, li, ci].every((x) => typeof x === "number" && Number.isFinite(x) && x > 0)) continue;
          seen.add(dt);
          dates.push(dt);
          o.push(oi);
          h.push(Math.max(oi, hi, li, ci));
          l.push(Math.min(oi, hi, li, ci));
          c.push(ci);
          v.push(typeof vi === "number" && Number.isFinite(vi) ? vi : 0);
        }
      }
      setData(dates.length ? { dates, o, h, l, c, v } : null);
      setLoading(false);
    });
    return () => { live = false; };
  }, [symbol]);

  return { data, loading };
}

export type PerfStats = {
  latestClose: number;
  dailyChangePts: number | null;
  dailyChangePct: number | null;
  r1d: number | null;
  r5d: number | null;
  r10d: number | null;
  r20d: number | null;
  r60d: number | null;
  r120d: number | null;
  r252d: number | null;
  ytd: number | null;
  high52w: number | null;
  low52w: number | null;
  dist52wHighPct: number | null;
  annVol252d: number | null;
  maxDrawdown: number | null;
  sharpe252d: number | null;
  bestDay: { date: string; pct: number } | null;
  worstDay: { date: string; pct: number } | null;
  posDaysPct: number | null;
  avgVol20d: number | null;
};

export function computePerfStats(s: OhlcvSeries): PerfStats {
  const n = s.c.length;
  const last = s.c[n - 1];
  const prev = n >= 2 ? s.c[n - 2] : null;
  const ret = (k: number) => (n > k && s.c[n - 1 - k] > 0 ? ((last - s.c[n - 1 - k]) / s.c[n - 1 - k]) * 100 : null);

  const yr = s.dates[n - 1].slice(0, 4);
  const ytdIdx = s.dates.findIndex((d) => d.startsWith(yr));
  const ytd = ytdIdx > 0 && s.c[ytdIdx - 1] > 0 ? ((last - s.c[ytdIdx - 1]) / s.c[ytdIdx - 1]) * 100 : null;

  const win52 = Math.min(252, n);
  let h52 = -Infinity, l52 = Infinity;
  for (let i = n - win52; i < n; i++) {
    if (s.h[i] > h52) h52 = s.h[i];
    if (s.l[i] < l52) l52 = s.l[i];
  }

  const rets: number[] = [];
  let bestDay: { date: string; pct: number } | null = null;
  let worstDay: { date: string; pct: number } | null = null;
  let pos = 0;
  for (let i = 1; i < n; i++) {
    const r = s.c[i - 1] > 0 ? (s.c[i] - s.c[i - 1]) / s.c[i - 1] : 0;
    rets.push(r);
    const pct = r * 100;
    if (r > 0) pos++;
    if (!bestDay || pct > bestDay.pct) bestDay = { date: s.dates[i], pct };
    if (!worstDay || pct < worstDay.pct) worstDay = { date: s.dates[i], pct };
  }

  const recentRets = rets.slice(-252);
  let annVol252d: number | null = null;
  let sharpe252d: number | null = null;
  if (recentRets.length >= 20) {
    const mean = recentRets.reduce((a, b) => a + b, 0) / recentRets.length;
    const varr = recentRets.reduce((a, b) => a + (b - mean) ** 2, 0) / (recentRets.length - 1);
    const sd = Math.sqrt(varr);
    annVol252d = sd * Math.sqrt(252) * 100;
    const annRet = mean * 252;
    sharpe252d = sd > 0 ? (annRet - 0.04) / (sd * Math.sqrt(252)) : null; // rf = 4.0% p.a.
  }

  let peak = s.c[0], maxDD = 0;
  for (let i = 1; i < n; i++) {
    if (s.c[i] > peak) peak = s.c[i];
    const dd = peak > 0 ? ((s.c[i] - peak) / peak) * 100 : 0;
    if (dd < maxDD) maxDD = dd;
  }

  const volSlice = s.v.slice(-20);
  const avgVol20d = volSlice.length ? volSlice.reduce((a, b) => a + b, 0) / volSlice.length : null;

  return {
    latestClose: last,
    dailyChangePts: prev !== null ? last - prev : null,
    dailyChangePct: prev !== null && prev > 0 ? ((last - prev) / prev) * 100 : null,
    r1d: ret(1), r5d: ret(5), r10d: ret(10), r20d: ret(20), r60d: ret(60), r120d: ret(120), r252d: ret(252),
    ytd,
    high52w: h52 > -Infinity ? h52 : null,
    low52w: l52 < Infinity ? l52 : null,
    dist52wHighPct: h52 > 0 ? ((last - h52) / h52) * 100 : null,
    annVol252d,
    maxDrawdown: maxDD,
    sharpe252d,
    bestDay,
    worstDay,
    posDaysPct: rets.length ? (pos / rets.length) * 100 : null,
    avgVol20d,
  };
}

export function findSupportResistance(s: OhlcvSeries, lookback = 120, pivot = 5) {
  const start = Math.max(pivot, s.c.length - lookback);
  const end = s.c.length - pivot;
  const last = s.c[s.c.length - 1];
  const supports: { level: number; date: string; distPct: number }[] = [];
  const resistances: { level: number; date: string; distPct: number }[] = [];
  for (let i = start; i < end; i++) {
    let isHigh = true, isLow = true;
    for (let j = i - pivot; j <= i + pivot; j++) {
      if (j === i) continue;
      if (s.h[j] >= s.h[i]) isHigh = false;
      if (s.l[j] <= s.l[i]) isLow = false;
    }
    if (isHigh && s.h[i] > last) resistances.push({ level: s.h[i], date: s.dates[i], distPct: ((s.h[i] - last) / last) * 100 });
    if (isLow && s.l[i] < last) supports.push({ level: s.l[i], date: s.dates[i], distPct: ((s.l[i] - last) / last) * 100 });
  }
  supports.sort((a, b) => b.level - a.level);
  resistances.sort((a, b) => a.level - b.level);
  return { supports: supports.slice(0, 3), resistances: resistances.slice(0, 3) };
}

export type SignalSummary = {
  score: number;
  trend: "Strong Bullish" | "Bullish" | "Neutral" | "Bearish" | "Strong Bearish";
  momentum: "Positive" | "Neutral" | "Negative";
  rsiState: "Oversold" | "Neutral" | "Overbought";
  macdState: "Bullish" | "Bearish" | "Neutral";
  maState: "Bullish" | "Bearish" | "Mixed";
  volumeState: "Strong" | "Normal" | "Weak";
  volatilityState: "Low" | "Normal" | "High";
  contributions: { name: string; weight: number; points: number; detail: string }[];
};

export function computeTechnicalSignals(s: OhlcvSeries): SignalSummary {
  const n = s.c.length - 1;
  const last = s.c[n];
  const s20 = sma(s.c, 20)[n], s50 = sma(s.c, 50)[n], s200 = sma(s.c, 200)[n];
  const r14 = rsi(s.c, 14)[n];
  const mc = macd(s.c);
  const mcHist = mc.hist[n], mcLine = mc.line[n], mcSig = mc.signal[n];
  const adxRes = adx(s.h, s.l, s.c, 14);
  const adxV = adxRes.adx[n], pdi = adxRes.plusDI[n], mdi = adxRes.minusDI[n];
  const bb = bollinger(s.c, 20, 2);
  const bbWidth = bb.up[n] && bb.lo[n] && bb.mid[n] ? ((bb.up[n]! - bb.lo[n]!) / bb.mid[n]!) * 100 : null;
  const v20 = sma(s.v, 20)[n];
  const volRatio = v20 && v20 > 0 ? s.v[n] / v20 : 1;

  // 1. Trend (30 pts): ADX + DI direction + price vs SMA50
  let trendPts = 15;
  if (pdi !== null && mdi !== null) {
    if (pdi > mdi) trendPts = adxV !== null && adxV >= 25 ? 28 : 22;
    else if (mdi > pdi) trendPts = adxV !== null && adxV >= 25 ? 2 : 8;
  }
  const trend: SignalSummary["trend"] =
    trendPts >= 26 ? "Strong Bullish" : trendPts >= 20 ? "Bullish" : trendPts <= 4 ? "Strong Bearish" : trendPts <= 10 ? "Bearish" : "Neutral";

  // 2. MA Alignment (25 pts): Price > SMA20 > SMA50 > SMA200
  let maPts = 12.5;
  let maChecks = 0, maTotal = 0;
  if (s20 !== null) { maTotal++; if (last > s20) maChecks++; }
  if (s50 !== null) { maTotal++; if (last > s50) maChecks++; }
  if (s200 !== null) { maTotal++; if (last > s200) maChecks++; }
  if (maTotal > 0) maPts = (maChecks / maTotal) * 25;
  const maState: SignalSummary["maState"] = maChecks === maTotal && maTotal > 0 ? "Bullish" : maChecks === 0 && maTotal > 0 ? "Bearish" : "Mixed";

  // 3. Momentum (25 pts): RSI(14) + MACD histogram
  let momPts = 12.5;
  if (r14 !== null) {
    momPts = r14 >= 50 ? 12.5 + Math.min(12.5, ((r14 - 50) / 25) * 12.5) : 12.5 - Math.min(12.5, ((50 - r14) / 25) * 12.5);
  }
  const rsiState: SignalSummary["rsiState"] = r14 === null ? "Neutral" : r14 >= 70 ? "Overbought" : r14 <= 30 ? "Oversold" : "Neutral";
  const macdState: SignalSummary["macdState"] = mcLine !== null && mcSig !== null ? (mcLine > mcSig ? "Bullish" : "Bearish") : "Neutral";
  const momentum: SignalSummary["momentum"] = momPts >= 16 ? "Positive" : momPts <= 9 ? "Negative" : "Neutral";

  // 4. Volume (20 pts): Volume ratio vs 20D SMA + price direction
  const upDay = n > 0 ? s.c[n] >= s.c[n - 1] : true;
  let volPts = 10;
  if (volRatio >= 1.2) volPts = upDay ? 18 : 4;
  else if (volRatio <= 0.8) volPts = 8;
  const volumeState: SignalSummary["volumeState"] = volRatio >= 1.2 ? "Strong" : volRatio <= 0.8 ? "Weak" : "Normal";
  const volatilityState: SignalSummary["volatilityState"] = bbWidth === null ? "Normal" : bbWidth > 12 ? "High" : bbWidth < 5 ? "Low" : "Normal";

  const score = Math.round(trendPts + maPts + momPts + volPts);
  return {
    score,
    trend,
    momentum,
    rsiState,
    macdState,
    maState,
    volumeState,
    volatilityState,
    contributions: [
      { name: "Trend (ADX/DI)", weight: 30, points: Math.round(trendPts), detail: `ADX ${adxV?.toFixed(1) ?? "–"}, +DI ${pdi?.toFixed(1) ?? "–"} / -DI ${mdi?.toFixed(1) ?? "–"}` },
      { name: "MA Alignment", weight: 25, points: Math.round(maPts), detail: `${maChecks}/${maTotal} MAs below price` },
      { name: "Momentum (RSI)", weight: 25, points: Math.round(momPts), detail: `RSI(14) ${r14?.toFixed(1) ?? "–"}, MACD ${macdState}` },
      { name: "Volume (20D)", weight: 20, points: Math.round(volPts), detail: `${volRatio.toFixed(2)}x 20D avg` },
    ],
  };
}
