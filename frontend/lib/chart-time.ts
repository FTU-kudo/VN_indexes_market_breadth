// frontend/lib/chart-time.ts
// Trading-date helpers shared by the price chart (crosshair label, OHLCV readout) and the tests.
//
// Why no timezone maths: the provider stores daily bars at 00:00 UTC of the *trading* date
// (see README "Data"), so the calendar date carried by the stored value already IS the Vietnamese
// trading date. Converting to Asia/Ho_Chi_Minh or adding +7 would move some bars to the next day.
// Every helper below therefore works on the calendar date only — it never builds a local Date and
// never shifts the day.
//
// ChartTime mirrors the `Time` union of lightweight-charts (`string | UTCTimestamp | BusinessDay`)
// without importing the library, so this module stays dependency-free and unit-testable in Node.

export type ChartTime = string | number | { year: number; month: number; day: number };

// English month abbreviations, the same shape lightweight-charts' own `dd MMM 'yy` dateFormat uses
// with locale "en-US" ("16 Oct '26"). Kept as a table instead of Intl so the label is identical in
// every browser and ICU version and can never fall back to the visitor's browser language.
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"] as const;

const pad2 = (n: number) => String(n).padStart(2, "0");

/**
 * Normalises any lightweight-charts time to the trading date as `YYYY-MM-DD`.
 * - string  -> the stored `YYYY-MM-DD` (the chart feeds dates as strings, so this is the hot path)
 * - number  -> UTC timestamp in seconds, read as a UTC calendar date (no +7 shift)
 * - BusinessDay -> zero padded `YYYY-MM-DD`
 */
export function timeToDateStr(t: ChartTime): string {
  if (typeof t === "string") {
    const m = /^(\d{4})-(\d{1,2})-(\d{1,2})/.exec(t);
    return m ? `${m[1]}-${pad2(Number(m[2]))}-${pad2(Number(m[3]))}` : t.slice(0, 10);
  }
  if (typeof t === "number") {
    if (!Number.isFinite(t)) return "";
    return new Date(t * 1000).toISOString().slice(0, 10);
  }
  if (t && typeof t === "object") return `${t.year}-${pad2(t.month)}-${pad2(t.day)}`;
  return "";
}

/**
 * Daily trading date for display: `30 Oct '26`.
 *
 * Deliberately not Intl-based: the string is always English regardless of the browser language, it
 * carries no time component (the old `00:00:00` suffix came from lightweight-charts' built-in
 * `dd MMM 'yy` + `timeVisible` formatter) and no timezone can shift the day.
 */
export function formatTradingDate(t: ChartTime): string {
  const iso = timeToDateStr(t);
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  if (!m) return iso;
  const month = Number(m[2]);
  if (month < 1 || month > 12) return iso;
  return `${m[3]} ${MONTHS[month - 1]} '${m[1].slice(2)}`;
}

/** `YYYY-MM-DD` that the crosshair is currently on, or null when it is off the data. */
export function dateFromChartTime(t: ChartTime | null | undefined): string | null {
  if (t === null || t === undefined) return null;
  const s = timeToDateStr(t);
  return /^\d{4}-\d{2}-\d{2}$/.test(s) ? s : null;
}
