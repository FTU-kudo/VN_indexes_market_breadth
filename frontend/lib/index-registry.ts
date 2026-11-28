// Centralized dynamic index registry shared across Overview and Market Analysis.
import { Row, num } from "./data";
import { classifyIndex, IndexMeta, OhlcvSeries } from "./market-analysis";

export type DataAvailability = "AVAILABLE" | "PARTIAL" | "UNAVAILABLE" | "STALE";

export type IndexRegistryEntry = IndexMeta & {
  latestClose: number | null;
  dailyChangePct: number | null;
  latestDate: string | null;
};

export const PRIORITY_INDEX_ORDER = ["VNINDEX", "VN30", "HNXINDEX", "HNX30", "UPCOMINDEX"] as const;

export function sortIndexesForDisplay<T extends { symbol: string }>(indexes: T[]): T[] {
  return [...indexes].sort((a, b) => {
    const aP = PRIORITY_INDEX_ORDER.indexOf(a.symbol as (typeof PRIORITY_INDEX_ORDER)[number]);
    const bP = PRIORITY_INDEX_ORDER.indexOf(b.symbol as (typeof PRIORITY_INDEX_ORDER)[number]);
    if (aP !== -1 || bP !== -1) {
      if (aP === -1) return 1;
      if (bP === -1) return -1;
      return aP - bP;
    }
    return a.symbol.localeCompare(b.symbol);
  });
}

export function getAvailableIndexes(overviewRows: Row[]): IndexRegistryEntry[] {
  const seen = new Set<string>();
  const out: IndexRegistryEntry[] = [];
  for (const r of overviewRows) {
    const sym = String(r.symbol ?? "").trim();
    if (!sym || seen.has(sym)) continue;
    seen.add(sym);
    const meta = classifyIndex(sym);
    out.push({
      ...meta,
      latestClose: num(r, "close"),
      dailyChangePct: num(r, "pct_change") ?? num(r, "change_pct"),
      latestDate: typeof r.date === "string" ? r.date : null,
    });
  }
  return out;
}

export function getIndexAvailability(
  series: OhlcvSeries | null,
  referenceDate?: string | null
): { status: DataAvailability; reason: string } {
  if (!series || series.c.length === 0) {
    return { status: "UNAVAILABLE", reason: "Historical OHLCV data could not be retrieved for this index." };
  }
  const lastDate = series.dates[series.dates.length - 1];
  if (referenceDate && lastDate < referenceDate) {
    const diffDays = (new Date(referenceDate).getTime() - new Date(lastDate).getTime()) / 86400000;
    if (diffDays > 10) {
      return { status: "STALE", reason: `Latest bar (${lastDate}) is more than 10 days behind ${referenceDate}.` };
    }
  }
  if (series.c.length < 200) {
    return { status: "PARTIAL", reason: `Only ${series.c.length} bars available; long-period indicators (e.g. SMA200) are unavailable.` };
  }
  return { status: "AVAILABLE", reason: `${series.c.length} trading sessions available.` };
}
