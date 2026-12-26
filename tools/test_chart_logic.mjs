// tools/test_chart_logic.mjs
// Deterministic tests for the Market Analysis price chart: trading-date formatting, the date-keyed
// crosshair readout and the indicator wiring. Runs against the real committed datasets so it also
// proves every registered index resolves to its own data.
//
//   cd frontend && npx tsc lib/chart-time.ts lib/chart-indicators.ts lib/ta.ts \
//        --outDir /tmp/chartout --target ES2020 --module commonjs --skipLibCheck --strict
//   node ../tools/test_chart_logic.mjs
//
// Run it twice (TZ=UTC and TZ=Asia/Ho_Chi_Minh) — the dates must not move.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(dirname(fileURLToPath(import.meta.url)), "..");
const OUT = process.env.CHART_LIB_OUT ?? "/tmp/chartout";
const require = createRequire(import.meta.url);
const { timeToDateStr, formatTradingDate, dateFromChartTime, dayChange, formatDayChange, signedNumber } =
  require(path.join(OUT, "chart-time.js"));
const {
  DEFAULT_ENABLED_KEYS, INDICATOR_DEFS, buildPartLookup, computeChartIndicators, defaultActiveIndicators,
  formatIndicatorValue, valueOn, partId,
} = require(path.join(OUT, "chart-indicators.js"));
const ta = require(path.join(OUT, "ta.js"));

let checks = 0;
const ok = (cond, msg) => { assert.ok(cond, msg); checks++; };

// ---------------------------------------------------------------- helpers
const readJSON = (rel) => JSON.parse(fs.readFileSync(path.join(ROOT, rel), "utf8"));

/** Exactly what the browser loads today: curYear-2 .. curYear (see lib/market-analysis.ts useIndexOhlcv). */
function loadFrontendSeries(symbol, curYear = 2026) {
  const s = { dates: [], o: [], h: [], l: [], c: [], v: [] };
  const seen = new Set();
  for (const y of [curYear - 2, curYear - 1, curYear]) {
    const p = readJSON(`data/prices/indexes/${symbol}/${y}.json`);
    if (!p?.d?.length) continue;
    for (let i = 0; i < p.d.length; i++) {
      const d = p.d[i];
      if (seen.has(d)) continue;
      const [o, h, l, c] = [p.o[i], p.h[i], p.l[i], p.c[i]];
      if (![o, h, l, c].every((x) => typeof x === "number" && Number.isFinite(x) && x > 0)) continue;
      seen.add(d);
      s.dates.push(d); s.o.push(o); s.h.push(Math.max(o, h, l, c)); s.l.push(Math.min(o, h, l, c)); s.c.push(c); s.v.push(p.v[i] ?? 0);
    }
  }
  return s;
}

/** Every price year file, i.e. the same lookback the backend indicator job uses. */
function loadFullSeries(symbol) {
  const dir = path.join(ROOT, "data/prices/indexes", symbol);
  const s = { dates: [], o: [], h: [], l: [], c: [], v: [] };
  for (const f of fs.readdirSync(dir).filter((x) => x.endsWith(".json")).sort()) {
    const p = JSON.parse(fs.readFileSync(path.join(dir, f), "utf8"));
    if (!p?.d?.length) continue;
    for (let i = 0; i < p.d.length; i++) {
      s.dates.push(p.d[i]); s.o.push(p.o[i]); s.h.push(p.h[i]); s.l.push(p.l[i]); s.c.push(p.c[i]); s.v.push(p.v[i] ?? 0);
    }
  }
  return s;
}

const near = (a, b, abs = 6e-5) => typeof a === "number" && typeof b === "number" && (Math.abs(a - b) <= abs || Math.abs(a - b) / Math.max(1e-12, Math.abs(b)) <= 1e-9);

// ================================================================ 1. dates
// 1a. the stored trading date is displayed unchanged (the chart feeds "YYYY-MM-DD" strings)
for (const d of ["2024-11-22", "2025-06-30", "2026-01-05", "2026-09-30", "2026-10-30", "2026-11-27"]) {
  ok(timeToDateStr(d) === d, `timeToDateStr must keep ${d}`);
}
ok(formatTradingDate("2026-10-30") === "30 Oct '26", "English daily format");
ok(formatTradingDate("2026-09-30") === "30 Sep '26", "English daily format (September)");
ok(formatTradingDate("2026-01-05") === "05 Jan '26", "zero padded day");

// 1b. no time component anywhere, whatever the source representation
for (const t of ["2026-10-30", "2026-10-30T00:00:00Z", { year: 2026, month: 10, day: 30 }]) {
  const s = formatTradingDate(t);
  ok(!s.includes(":") && !s.includes("00:00") && !/\d{2}:\d{2}/.test(s), `no clock in "${s}"`);
  ok(s === "30 Oct '26", `all time shapes format alike (${JSON.stringify(t)})`);
}

// 1c. a UTC-midnight provider timestamp stays on the same Vietnamese trading date (no +7 shift)
const utcMidnight = Date.UTC(2026, 9, 30) / 1000; // 2026-10-30T00:00:00Z
ok(timeToDateStr(utcMidnight) === "2026-10-30", "UTC midnight -> same calendar date");
ok(formatTradingDate(utcMidnight) === "30 Oct '26", "UTC midnight -> 30 Oct '26");
ok(timeToDateStr(Date.UTC(2026, 0, 5) / 1000) === "2026-01-05", "January timestamp not shifted by 7h");

// 1c2. the whole timeline is English: no Vietnamese month names, ASCIi only, stable shape
const MONTH_ABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
for (let m = 1; m <= 12; m++) {
  const iso = `2026-${String(m).padStart(2, "0")}-15`;
  const out = formatTradingDate(iso);
  ok(out === `15 ${MONTH_ABBR[m - 1]} '26`, `month ${m} renders as ${MONTH_ABBR[m - 1]} (got ${out})`);
}
for (const d of ["2024-12-31", "2025-02-03", "2026-07-01", "2026-11-27"]) {
  const out = formatTradingDate(d);
  ok(/^\d{2} [A-Z][a-z]{2} '\d{2}$/.test(out), `date shape is "DD Mon 'YY": ${out}`);
  ok(!/[^\x20-\x7E]/.test(out), `date label is pure ASCII (browser-language proof): ${out}`);
}

// 1d. identity over a whole year of real bars (catches any off-by-one, in any timezone)
const vn = loadFrontendSeries("VNINDEX");
const year2026 = vn.dates.filter((d) => d.startsWith("2026"));
ok(year2026.length > 200, "2026 bars loaded");
for (const d of year2026) ok(timeToDateStr(d) === d && formatTradingDate(d).startsWith(d.slice(8)), `round trip ${d}`);

// 1e. ordering + crosshair plumbing
const sorted = [...vn.dates].sort();
ok(JSON.stringify(sorted) === JSON.stringify(vn.dates), "trading dates stay in chronological order");
ok(new Set(vn.dates).size === vn.dates.length, "no duplicate trading dates");
ok(dateFromChartTime(null) === null && dateFromChartTime(undefined) === null, "off-chart crosshair -> null (component then shows the last bar)");
ok(dateFromChartTime("2026-10-30") === "2026-10-30", "crosshair time -> trading date");
ok(typeof timeToDateStr("not-a-date") === "string", "garbage time never throws");

// ------------------------------------------------- 1f. the day's move (crosshair readout)
// "How much did it move that day" = close against the PREVIOUS session's close. Down is negative, flat is 0,
// and a missing/zero previous close is null (never 0%, never Infinity).
const up = dayChange(110, 100);
ok(up !== null && near(up.abs, 10) && near(up.pct, 10), "a 100 -> 110 session is +10 (+10%)");
const down = dayChange(90, 100);
ok(down !== null && near(down.abs, -10) && near(down.pct, -10), "a 100 -> 90 session is -10 (-10%)");
const flat = dayChange(100, 100);
ok(flat !== null && flat.abs === 0 && flat.pct === 0, "an unchanged session is exactly 0, not null");
ok(dayChange(100, null) === null, "no previous bar -> null");
ok(dayChange(100, undefined) === null, "missing previous close -> null");
ok(dayChange(null, 100) === null, "missing close -> null");
ok(dayChange(Number.NaN, 100) === null && dayChange(100, Number.NaN) === null, "NaN never leaks into the readout");
ok(dayChange(100, 0) === null, "a zero previous print -> null (no divide by zero)");
ok(dayChange(100, -5) === null, "a negative previous close -> null");

// 1f2. formatting: always signed, always two decimals, ASCII minus, en dash when unknown
ok(signedNumber(2.3) === "+2.30", `signedNumber up (got ${signedNumber(2.3)})`);
ok(signedNumber(-1.3) === "-1.30", `signedNumber down (got ${signedNumber(-1.3)})`);
ok(signedNumber(0) === "0.00", "signedNumber flat has no sign");
ok(signedNumber(null) === "–", "signedNumber of nothing is the en dash");
ok(formatDayChange(up) === "+10.00%", `pct up (got ${formatDayChange(up)})`);
ok(formatDayChange(down) === "-10.00%", `pct down (got ${formatDayChange(down)})`);
ok(formatDayChange(flat) === "0.00%", `pct flat (got ${formatDayChange(flat)})`);
ok(formatDayChange(null) === "–", "pct of nothing is the en dash, not 0.00%");
ok(formatDayChange(dayChange(100.001, 100)) === "+0.00%", "a sub-precision move never prints a sign with a zero");
ok(!/[^\x20-\x7E]/.test(formatDayChange(down) + signedNumber(-1)), "the readout stays ASCII apart from the en dash");

// 1f3. real data: the bar the owner asked about. NTP on 2026-12-10 closes at 56.10 after 53.80 the session before.
const ntp = readJSON("data/prices/stocks/NTP/2026.json");
const ntpIdx = ntp.d.indexOf("2026-12-10");
ok(ntpIdx > 0, "NTP has a 2026-12-10 bar with a session before it");
const ntpChange = dayChange(ntp.c[ntpIdx], ntp.c[ntpIdx - 1]);
ok(ntpChange !== null && near(ntpChange.abs, 2.3), `NTP 10 Dec '26 move is +2.30 (got ${ntpChange && ntpChange.abs})`);
ok(ntpChange !== null && near(Number(formatDayChange(ntpChange).replace("%", "")), 4.28),
   `NTP 10 Dec '26 is +4.28% (got ${ntpChange && formatDayChange(ntpChange)})`);
ok(ntp.d[ntpIdx - 1] === "2026-12-09", "the baseline is the previous trading session, not the previous calendar day");
// and every bar of the file with a predecessor gets a finite change
let checkedBars = 0;
for (let i = 1; i < ntp.d.length; i++) {
  const c = dayChange(ntp.c[i], ntp.c[i - 1]);
  ok(c !== null && Number.isFinite(c.pct), `NTP ${ntp.d[i]} has a finite day change`);
  checkedBars++;
}
ok(checkedBars > 200, `checked ${checkedBars} NTP bars`);

// ======================================== 2. crosshair readout, date keyed
const ind = computeChartIndicators(vn);
const lookup = buildPartLookup(vn.dates, ind);
const at = (d) => vn.dates.indexOf(d);
const expectedParts = INDICATOR_DEFS.reduce((n, d) => n + d.parts.length, 0);
ok(Object.keys(lookup).length === expectedParts, `one date map per indicator part (${expectedParts})`);
ok(expectedParts === 44, "required indicator coverage: 44 value slots");

const latest = vn.dates[vn.dates.length - 1];
// 2a. hovering the last bar shows that bar's values
ok(valueOn(lookup, "sma20", 0, latest) === ind.sma20[0][at(latest)], "latest SMA 20 from its own bar");
ok(valueOn(lookup, "sma50", 0, latest) === ind.sma50[0][at(latest)], "latest SMA 50 from its own bar");
ok(valueOn(lookup, "rsi14", 0, latest) === ind.rsi14[0][at(latest)], "latest RSI 14");
ok(valueOn(lookup, "adx", 1, latest) === ind.adx[1][at(latest)], "latest +DI");

// 2b. hovering an older bar shows the historical values, not the latest ones
const older = "2025-06-30";
ok(valueOn(lookup, "sma20", 0, older) === ind.sma20[0][at(older)], "historical SMA 20");
ok(valueOn(lookup, "sma20", 0, older) !== valueOn(lookup, "sma20", 0, latest), "SMA 20 changes between bars");
for (const [key, part] of [["sma50", 0], ["ema12", 0], ["rsi14", 0], ["macd", 0], ["macd", 1], ["macd", 2], ["adx", 0], ["atr", 0], ["bb", 0], ["ichimoku", 1]]) {
  ok(valueOn(lookup, key, part, older) !== valueOn(lookup, key, part, latest), `${key}[${part}] updates when the cursor moves`);
}

// 2c. every bar exposes its own value (walk the whole series)
for (const d of [vn.dates[250], vn.dates[300], vn.dates[400], latest]) {
  const i = at(d);
  ok(valueOn(lookup, "sma20", 0, d) === ind.sma20[0][i], `SMA 20 exactly on ${d}`);
  ok(valueOn(lookup, "relVol", 0, d) === ind.relVol[0][i], `Rel Volume exactly on ${d}`);
}

// 2d. gaps are honest: warm-up and non-trading days are N/A, never forward filled
ok(valueOn(lookup, "sma200", 0, vn.dates[10]) === null, "SMA 200 before warm-up -> null");
ok(formatIndicatorValue(null) === "N/A", "null renders as N/A");
ok(valueOn(lookup, "sma20", 0, "2026-09-27") === null, "weekend date -> null (no forward fill)");
ok(valueOn(lookup, "sma20", 0, "1999-01-01") === null, "date outside the dataset -> null");
ok(valueOn(lookup, "sma20", 0, null) === null, "no hovered date -> null");
ok(valueOn(lookup, "doesNotExist", 0, latest) === null, "unknown indicator -> null");

// 2e. Ichimoku: displayed value == the value plotted on that date (calculation vs plotting alignment)
for (const d of [vn.dates[60], vn.dates[200], latest]) {
  ok(valueOn(lookup, "ichimoku", 2, d) === ind.ichimoku[2][at(d)], `Senkou A on ${d} matches the plotted array`);
}
ok(valueOn(lookup, "ichimoku", 2, vn.dates[5]) === null, "Senkou A before warm-up -> N/A");

// 2f. only the enabled indicators are listed (defaults + toggling)
const defaults = defaultActiveIndicators();
ok(defaults.sma20 === true && defaults.sma50 === true && defaults.sma200 === true,
  "SMA 20 / 50 / 200 on by default: short, medium and the long-term reference");
ok(INDICATOR_DEFS.filter((d) => defaults[d.key]).length === 3, "exactly three indicators on by default");
ok(DEFAULT_ENABLED_KEYS.join(",") === "sma20,sma50,sma200", "the default set is declared in one place");
const enabled = { ...defaults, rsi14: true, macd: true };
const shownDefs = INDICATOR_DEFS.filter((d) => enabled[d.key]);
ok(shownDefs.map((d) => d.key).join(",") === "sma20,sma50,sma200,rsi14,macd", "enabled list follows the chips");
// the SMA 200 card exists whenever the overlay is on, and its line must not share the down-candle colour
const sma200 = INDICATOR_DEFS.find((d) => d.key === "sma200");
ok(Boolean(sma200) && sma200.parts.length === 1 && sma200.parts[0].width === 2, "SMA 200 is drawn as one thicker reference line");
ok(sma200.color !== "#f43f5e" && sma200.color !== "#ef4444", "SMA 200 is not drawn in the down-candle red");
const disabled = { ...enabled, rsi14: false };
ok(!INDICATOR_DEFS.filter((d) => disabled[d.key]).some((d) => d.key === "rsi14"), "disabling removes the value from the readout");
ok(INDICATOR_DEFS.every((d) => d.parts.every((p) => typeof p.color === "string" && p.color.startsWith("#"))), "every value keeps a colour");
ok(INDICATOR_DEFS.find((d) => d.key === "sma20").parts[0].color === "#f59e0b", "SMA 20 stays orange");
ok(INDICATOR_DEFS.find((d) => d.key === "sma50").parts[0].color === "#a855f7", "SMA 50 stays purple");
ok(INDICATOR_DEFS.find((d) => d.key === "ema12").parts[0].color === "#10b981", "EMA 12 stays cyan");

// ==================================== 3. indicator maths = existing engine
const { c, h, l, v } = vn;
const direct = {
  sma20: ta.sma(c, 20), sma50: ta.sma(c, 50), sma100: ta.sma(c, 100), sma200: ta.sma(c, 200),
  ema9: ta.ema(c, 9), ema12: ta.ema(c, 12), ema26: ta.ema(c, 26),
  rsi14: ta.rsi(c, 14), rsi6: ta.rsi(c, 6),
};
for (const [k, arr] of Object.entries(direct)) ok(ind[k][0] === arr || JSON.stringify(ind[k][0]) === JSON.stringify(arr), `${k} comes from lib/ta.ts`);

const macdD = ta.macd(c, 12, 26, 9);
for (const [p, arr] of [[0, macdD.line], [1, macdD.signal], [2, macdD.hist]]) ok(JSON.stringify(ind.macd[p]) === JSON.stringify(arr), `MACD part ${p} from the engine`);
const bbD = ta.bollinger(c, 20, 2);
ok(JSON.stringify(ind.bb[0]) === JSON.stringify(bbD.up) && JSON.stringify(ind.bb[1]) === JSON.stringify(bbD.mid) && JSON.stringify(ind.bb[2]) === JSON.stringify(bbD.lo), "Bollinger bands from the engine");
const ichiD = ta.ichimoku(h, l);
for (const [p, arr] of [[0, ichiD.tenkan], [1, ichiD.kijun], [2, ichiD.senkouA], [3, ichiD.senkouB]]) ok(JSON.stringify(ind.ichimoku[p]) === JSON.stringify(arr), `Ichimoku part ${p} from the engine`);
ok(JSON.stringify(ind.psar[0]) === JSON.stringify(ta.parabolicSar(h, l)), "PSAR from the engine");
ok(JSON.stringify(ind.supertrend[0]) === JSON.stringify(ta.supertrend(h, l, c, 10, 3).line), "Supertrend from the engine");
ok(JSON.stringify(ind.adx[0]) === JSON.stringify(ta.adx(h, l, c, 14).adx), "ADX from the engine");
ok(JSON.stringify(ind.obv[0]) === JSON.stringify(ta.obv(c, v)), "OBV from the engine");
ok(JSON.stringify(ind.mfi[0]) === JSON.stringify(ta.mfi(h, l, c, v, 14)), "MFI from the engine");
ok(JSON.stringify(ind.adl[0]) === JSON.stringify(ta.adl(h, l, c, v)), "A/D line from the engine");
ok(JSON.stringify(ind.hv[0]) === JSON.stringify(ta.historicalVolatility(c, 20)), "historical volatility from the engine");
ok(JSON.stringify(ind.stochRsi[0]) === JSON.stringify(ta.stochasticRsi(c, 14, 14, 3, 3).k), "Stoch RSI from the engine");

// 3b. every part is index aligned with the dates (no short/long arrays feeding the lookup)
for (const d of INDICATOR_DEFS) {
  const arrays = ind[d.key];
  ok(Array.isArray(arrays) && arrays.length === d.parts.length, `${d.key} has one array per part`);
  for (const arr of arrays) ok(arr.length === vn.dates.length, `${d.key} arrays match the trading dates`);
}

// 3c. parity with the backend indicator dataset (recomputed over the same full history)
const full = loadFullSeries("VNINDEX");
const indFull = computeChartIndicators(full);
const backend = readJSON("data/indicators/indexes/VNINDEX.json");
const bIdx = new Map(backend.dates.map((d, i) => [d, i]));
const parity = [
  ["sma10", 0, "sma_10"], ["sma20", 0, "sma_20"], ["sma50", 0, "sma_50"], ["sma100", 0, "sma_100"], ["sma200", 0, "sma_200"],
  ["ema20", 0, "ema_20"], ["ema50", 0, "ema_50"],
  ["bb", 0, "bb_upper"], ["bb", 1, "bb_mid"], ["bb", 2, "bb_lower"],
  ["rsi6", 0, "rsi_6"], ["rsi14", 0, "rsi_14"], ["rsi21", 0, "rsi_21"],
  ["macd", 0, "macd"], ["macd", 1, "macd_signal"], ["macd", 2, "macd_hist"],
  ["stoch", 0, "stoch_k"], ["stoch", 1, "stoch_d"], ["willr", 0, "willr_14"], ["roc", 0, "roc_12"],
  ["adx", 0, "adx_14"], ["adx", 1, "plus_di_14"], ["adx", 2, "minus_di_14"],
  ["atr", 0, "atr_14"], ["hv", 0, "hv_20"], ["obv", 0, "obv"], ["mfi", 0, "mfi_14"], ["adl", 0, "ad_line"],
  ["volSma", 0, "vol_sma_10"], ["volSma", 1, "vol_sma_20"], ["relVol", 0, "vol_ratio_20"],
];
for (const [key, part, bkey] of parity) {
  for (const d of ["2025-06-30", "2026-03-31", "2026-11-27"]) {
    const fi = full.dates.indexOf(d), bi = bIdx.get(d);
    assert.ok(fi >= 0 && bi !== undefined, `date ${d} present in both sources`);
    ok(near(indFull[key][part][fi], backend.series[bkey][bi]), `${key}[${part}] == backend ${bkey} on ${d} (${indFull[key][part][fi]} vs ${backend.series[bkey][bi]})`);
  }
}

// 3d. required indicator coverage by name
const names = INDICATOR_DEFS.flatMap((d) => d.parts.map((p) => p.label));
for (const required of [
  "SMA 10", "SMA 20", "SMA 50", "SMA 100", "SMA 200", "EMA 9", "EMA 12", "EMA 20", "EMA 26", "EMA 50",
  "RSI 6", "RSI 9", "RSI 14", "RSI 21", "MACD", "MACD Signal", "MACD Hist", "Stoch %K", "Stoch %D",
  "StochRSI %K", "Williams %R", "ROC 12", "ADX 14", "+DI", "−DI",
  "Tenkan", "Kijun", "Senkou A", "Senkou B", "PSAR", "Supertrend", "ATR 14",
  "BB Upper", "BB Middle", "BB Lower", "Hist Vol 20",
  "Vol SMA 10", "Vol SMA 20", "Vol SMA 50", "OBV", "MFI 14", "A/D Line", "Rel Vol",
]) ok(names.includes(required), `readout covers ${required}`);

// ============================================= 4. multi-index independence
const symbols = fs.readdirSync(path.join(ROOT, "data/prices/indexes")).filter((f) => fs.statSync(path.join(ROOT, "data/prices/indexes", f)).isDirectory()).sort();
ok(symbols.length >= 10, `dynamically discovered indices (${symbols.length})`);
const vnindexSma20 = valueOn(lookup, "sma20", 0, latest);
for (const sym of symbols) {
  const s = loadFrontendSeries(sym);
  if (!s.dates.length) { ok(false, `${sym}: no price data`); continue; }
  const li = computeChartIndicators(s);
  const lk = buildPartLookup(s.dates, li);
  const d = s.dates[s.dates.length - 1];
  ok(valueOn(lk, "sma20", 0, d) === li.sma20[0][s.dates.length - 1], `${sym}: SMA 20 on its own last bar`);
  ok(valueOn(lk, "adx", 0, d) !== null, `${sym}: ADX available on last bar`);
  if (sym !== "VNINDEX") ok(valueOn(lk, "sma20", 0, d) !== vnindexSma20, `${sym}: values come from its own series, not VNINDEX`);
}
for (const required of ["VNINDEX", "VN30", "VN100", "VNMID", "VNSML", "VNALL", "HNXINDEX", "UPCOMINDEX", "VNDIAMOND"]) {
  ok(symbols.includes(required), `${required} is chartable`);
}

// ====================================================== 5. performance
const t0 = process.hrtime.bigint();
const lookupPerf = buildPartLookup(vn.dates, computeChartIndicators(vn));
const buildMs = Number(process.hrtime.bigint() - t0) / 1e6;
ok(buildMs < 400, `one-time build of ${Object.keys(lookupPerf).length} date maps took ${buildMs.toFixed(1)}ms`);

const hoverDates = vn.dates.slice(-60);
const t1 = process.hrtime.bigint();
let acc = 0;
for (let rep = 0; rep < 2000; rep++) {
  for (const d of hoverDates) acc += valueOn(lookupPerf, "sma20", 0, d) ?? 0;
}
const perHoverMs = Number(process.hrtime.bigint() - t1) / 1e6 / 2000;
ok(Number.isFinite(acc), "hover lookups return numbers");
ok(perHoverMs < 0.5, `one crosshair move (all 60 dates) costs ${(perHoverMs * 1000).toFixed(1)}µs of lookup — no recalculation`);

console.log(`chart logic: ${checks} checks passed (TZ=${process.env.TZ ?? "system"}, build ${buildMs.toFixed(1)}ms)`);
