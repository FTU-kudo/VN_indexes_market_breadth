import { useEffect, useState } from "react";

// Primary data base URL (Cloudflare R2 / CDN in production, or GitHub raw / local in dev).
export const FALLBACK_BASE =
  "https://raw.githubusercontent.com/FTU-kudo/VN_indexes_market_breadth/main/data";

export const BASE = (process.env.NEXT_PUBLIC_DATA_BASE_URL || FALLBACK_BASE).replace(/\/$/, "");

export type Row = { symbol: string; date: string; [k: string]: number | string | null };
export type Status = {
  latest_trading_date: string | null; last_data_change_utc: string | null;
  n_indexes: number; n_stocks: number;
  universe?: { indexes_listed: number; symbols_listed: number; symbol_types: Record<string, number>; equity_types_used: string[] };
  collect?: Record<string, number>;
  failures?: { symbol: string; kind: string; error: string }[];
};
export type Validation = {
  series_checked: number; series_with_errors: number; series_with_warnings: number; series_stale_over_10d: number;
  fatal: string[]; issues: { symbol: string; level: string; msg: string }[];
};
export type StockInfo = { symbol: string; exchange: string | null; type: string | null; indexes: string[] };
export type Columnar = { dates: string[]; series: Record<string, (number | null)[]> };
export type PriceYear = { d: string[]; o: number[]; h: number[]; l: number[]; c: number[]; v: number[] };

const _cache = new Map<string, Promise<unknown>>();

async function fetchWithRetry(url: string, retries = 2): Promise<Response | null> {
  for (let i = 0; i <= retries; i++) {
    try {
      const r = await fetch(url);
      if (r.ok) return r;
      if (r.status < 500 && r.status !== 429) return null;
    } catch {}
    if (i < retries) await new Promise((res) => setTimeout(res, 250 * 2 ** i));
  }
  return null;
}

export async function getJSON<T>(path: string): Promise<T | null> {
  if (!BASE) return null;
  const hit = _cache.get(path);
  if (hit) return hit as Promise<T | null>;

  const req = (async () => {
    const primary = await fetchWithRetry(`${BASE}/${path}`);
    if (primary) return (await primary.json()) as T;
    if (BASE !== FALLBACK_BASE) {
      const fb = await fetchWithRetry(`${FALLBACK_BASE}/${path}`, 1);
      if (fb) return (await fb.json()) as T;
    }
    return null;
  })();

  _cache.set(path, req);
  const res = await req;
  if (res === null) _cache.delete(path);
  return res;
}

// Consistent domain-level data-access helpers
export const fetchIndexHistory = (symbol: string) => getJSON<Columnar>(`indicators/indexes/${symbol}.json`);
export const fetchStockHistory = (symbol: string, year: number) => getJSON<PriceYear>(`prices/stocks/${symbol}/${year}.json`);
export const fetchIndicators = (kind: "indexes" | "stocks", symbol: string) => getJSON<Columnar>(`indicators/${kind}/${symbol}.json`);
export const fetchFundamentals = (symbol: string) => getJSON<Record<string, unknown>>(`fundamentals/${symbol}.json`);
export const fetchValuation = (symbol: string) => getJSON<Record<string, unknown>>(`valuation/${symbol}.json`);

export function useJSON<T>(path: string | null): { data: T | null; loading: boolean } {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(!!path);
  useEffect(() => {
    let live = true;
    if (!path) { setData(null); setLoading(false); return; }
    setLoading(true);
    getJSON<T>(path).then((d) => { if (live) { setData(d); setLoading(false); } });
    return () => { live = false; };
  }, [path]);
  return { data, loading };
}

export const num = (r: Row | undefined | null, k: string): number | null => {
  const v = r?.[k];
  return typeof v === "number" ? v : null;
};
export const fmt = (v: number | null | undefined, d = 2) =>
  v === null || v === undefined ? "–" : v.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
export const tone = (v: number | null | undefined) =>
  v === null || v === undefined || v === 0 ? "" : v > 0 ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600 dark:text-rose-400";
