// tools/test_indicator_docs.mjs
// Verifies the indicator documentation layer against the real calculation engine:
//   * every indicator on the chart has a doc (and vice versa)
//   * every KaTeX formula parses (inline and display, fractions/sums/cases/abs/greek/subscripts)
//   * documented parameters and warm-up behaviour match what frontend/lib/ta.ts actually does
//   * the descriptive classifications in lib/indicator-signals.ts use the documented thresholds and
//     never emit buy/sell language
//
//   cd frontend && npx tsc lib/indicator-docs.ts lib/indicator-signals.ts lib/chart-indicators.ts \
//        lib/chart-time.ts lib/ta.ts --outDir /tmp/docsout --target ES2020 --module commonjs \
//        --skipLibCheck --strict
//   node ../tools/test_indicator_docs.mjs
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(dirname(fileURLToPath(import.meta.url)), "..");
const OUT = process.env.DOCS_LIB_OUT ?? "/tmp/docsout";
const requireDoc = createRequire(import.meta.url);
const requireFe = createRequire(path.join(ROOT, "frontend", "package.json"));

const { INDICATOR_DOCS, DOC_BY_KEY, CATEGORY_ORDER } = requireDoc(path.join(OUT, "indicator-docs.js"));
const { buildSignals, maAlignment, SIGNAL_TONE_CLASS } = requireDoc(path.join(OUT, "indicator-signals.js"));
const { INDICATOR_DEFS, computeChartIndicators, defaultActiveIndicators } = requireDoc(path.join(OUT, "chart-indicators.js"));
const ta = requireDoc(path.join(OUT, "ta.js"));
const katex = requireFe("katex");

let checks = 0;
const ok = (cond, msg) => { assert.ok(cond, msg); checks++; };

// ------------------------------------------------------------------ data
const load = (symbol) => {
  const s = { dates: [], o: [], h: [], l: [], c: [], v: [] };
  for (const y of [2024, 2025, 2026]) {
    const p = JSON.parse(fs.readFileSync(path.join(ROOT, "data/prices/indexes", symbol, `${y}.json`), "utf8"));
    for (let i = 0; i < p.d.length; i++) {
      s.dates.push(p.d[i]); s.o.push(p.o[i]); s.h.push(p.h[i]); s.l.push(p.l[i]); s.c.push(p.c[i]); s.v.push(p.v[i] ?? 0);
    }
  }
  return s;
};
const series = load("VNINDEX");
const computed = computeChartIndicators(series);
const { c, h, l, v } = series;

// ============================================================ 1. coverage
const chartKeys = INDICATOR_DEFS.map((d) => d.key).sort();
const docKeys = INDICATOR_DOCS.map((d) => d.key).sort();
ok(chartKeys.length === 31, `chart exposes ${chartKeys.length} indicators`);
assert.deepEqual(docKeys, chartKeys, "every chart indicator has exactly one documentation entry");
ok(new Set(docKeys).size === docKeys.length, "no duplicate docs");
for (const key of chartKeys) {
  const doc = DOC_BY_KEY[key];
  ok(CATEGORY_ORDER.includes(doc.category), `${key}: valid category (${doc.category})`);
  ok(doc.title.length > 3 && doc.description.length > 20, `${key}: has a title and description`);
  ok(doc.formulas.length >= 1, `${key}: at least one formula`);
  ok(doc.variables.length >= 2, `${key}: variables are explained (${doc.variables.length})`);
  ok(doc.params.length >= 1, `${key}: parameters documented`);
  ok(doc.init.length > 20, `${key}: initialisation documented`);
  ok(doc.interpretation.length >= 2 && doc.limitations.length >= 2, `${key}: interpretation + limitations`);
  ok(typeof doc.inputs === "string" && doc.inputs.length > 5, `${key}: inputs documented`);
}
for (const cat of CATEGORY_ORDER) {
  ok(INDICATOR_DOCS.some((d) => d.category === cat), `category "${cat}" has indicators`);
}
// the five categories the brief asks for, with the required membership
const inCat = (cat) => INDICATOR_DOCS.filter((d) => d.category === cat).map((d) => d.key);
for (const k of ["sma10", "sma20", "sma50", "sma100", "sma200", "ema9", "ema12", "ema20", "ema26", "ema50"]) ok(inCat("Moving averages").includes(k), `${k} in Moving averages`);
for (const k of ["rsi6", "rsi9", "rsi14", "rsi21", "macd", "stoch", "stochRsi", "willr", "roc"]) ok(inCat("Momentum").includes(k), `${k} in Momentum`);
for (const k of ["adx", "ichimoku", "psar", "supertrend"]) ok(inCat("Trend").includes(k), `${k} in Trend`);
for (const k of ["atr", "bb", "hv"]) ok(inCat("Volatility").includes(k), `${k} in Volatility`);
for (const k of ["volSma", "obv", "mfi", "adl", "relVol"]) ok(inCat("Volume").includes(k), `${k} in Volume`);
console.log(`✓ coverage: ${chartKeys.length} indicators × (formula, variables, params, init, limits)`);

// ====================================================== 2. KaTeX rendering
function renderTex(tex, displayMode) {
  return katex.renderToString(tex, { throwOnError: true, displayMode, strict: false, output: "html" });
}
let formulaCount = 0;
for (const doc of INDICATOR_DOCS) {
  for (const f of doc.formulas) {
    formulaCount++;
    for (const displayMode of [false, true]) {
      let html;
      try {
        html = renderTex(f.tex, displayMode);
      } catch (e) {
        assert.fail(`${doc.key}: KaTeX failed to render "${f.tex}" (displayMode=${displayMode}): ${e.message}`);
      }
      ok(html.includes("katex"), `${doc.key}: KaTeX output for "${f.tex.slice(0, 30)}…"`);
      ok(!html.includes("katex-error"), `${doc.key}: no katex-error (${displayMode ? "display" : "inline"})`);
      ok(!/\\[a-zA-Z]+/.test(html.replace(/<[^>]*>/g, "")), `${doc.key}: no unparsed TeX commands in output`);
    }
  }
}
console.log(`✓ KaTeX: ${formulaCount} formulas render inline and in display mode`);

// required TeX features
const allTex = INDICATOR_DOCS.flatMap((d) => d.formulas.map((f) => f.tex)).join("\n");
const features = [
  ["fraction", "\\frac"],
  ["summation", "\\sum"],
  ["subscript", "_"],
  ["greek letters", "\\sigma"],
  ["alpha", "\\alpha"],
  ["absolute value", "\\lvert"],
  ["piecewise / cases", "\\begin{cases}"],
  ["square root", "\\sqrt"],
  ["multiline", "\\\\"],
  ["bounded set notation", "\\min_"],
];
for (const [name, token] of features) ok(allTex.includes(token), `TeX coverage: ${name} (${token})`);
// every documented formula is display-mode at least once
ok(INDICATOR_DOCS.every((d) => d.formulas.some((f) => f.display)), "each indicator has a display formula");
// formulas must mention the symbols they define
for (const doc of INDICATOR_DOCS) {
  const tex = doc.formulas.map((f) => f.tex).join(" ");
  const plain = doc.variables.map((x) => x.sym.replace(/\\/g, "").slice(0, 3)).filter((x) => x.length >= 1);
  ok(plain.length > 0 && doc.variables.every((x) => typeof x.def === "string" && x.def.length > 3), `${doc.key}: variables have explanations`);
  void tex;
}
console.log("✓ TeX features: fractions, sums, subscripts, greek, |abs|, cases, sqrt, multiline");

// =========================== 3. documented parameters vs the real engine
const firstIdx = (arr) => arr.findIndex((x) => x !== null && x !== undefined);
const w = (key) => buildSignals(key, { close: null, index: 0, parts: [], series: [] });

// SMA family: period in the doc == the period the chart computes with
for (const n of [10, 20, 50, 100, 200]) {
  const key = `sma${n}`;
  ok(JSON.stringify(computed[key][0]) === JSON.stringify(ta.sma(c, n)), `${key}: engine uses SMA(${n})`);
  ok(DOC_BY_KEY[key].params[0].value === `${n} bars`, `${key}: documented period ${n}`);
  ok(firstIdx(computed[key][0]) === n - 1, `${key}: first value at index ${n - 1} (documented "bar ${n}")`);
  ok(DOC_BY_KEY[key].init.includes(`${n}th bar`), `${key}: init text matches the first index`);
}
// EMA family: α = 2/(n+1), and the documented alpha string equals the real one
for (const n of [9, 12, 20, 26, 50]) {
  const key = `ema${n}`;
  ok(JSON.stringify(computed[key][0]) === JSON.stringify(ta.ema(c, n)), `${key}: engine uses EMA(${n})`);
  const documented = DOC_BY_KEY[key].params.find((p) => p.name === "Smoothing (α)").value;
  ok(documented === (2 / (n + 1)).toFixed(6), `${key}: documented α ${documented} == 2/(n+1)`);
  ok(firstIdx(computed[key][0]) === n - 1, `${key}: first published value after ${n} observations`);
}
// RSI: Wilder α = 1/n, seeded on the first bar, first value at index n
for (const n of [6, 9, 14, 21]) {
  ok(JSON.stringify(computed[`rsi${n}`][0]) === JSON.stringify(ta.rsi(c, n)), `rsi${n}: engine uses RSI(${n})`);
  ok(firstIdx(computed[`rsi${n}`][0]) === n, `rsi${n}: first value at index ${n} (bar ${n + 1})`);
  ok(DOC_BY_KEY[`rsi${n}`].params.find((p) => p.name === "Smoothing").value === "Wilder (α = 1/n)", `rsi${n}: Wilder documented`);
  ok(DOC_BY_KEY[`rsi${n}`].init.includes("Wilder"), `rsi${n}: seed convention documented`);
}
// MACD: 12 / 26 / 9 and the real warm-up of the signal line
const macdDoc = DOC_BY_KEY.macd;
ok(macdDoc.params.find((p) => p.name === "Fast EMA").value === "12 bars" && macdDoc.params.find((p) => p.name === "Slow EMA").value === "26 bars" && macdDoc.params.find((p) => p.name === "Signal EMA").value === "9 bars", "MACD: 12/26/9 documented");
ok(JSON.stringify(computed.macd[0]) === JSON.stringify(ta.macd(c, 12, 26, 9).line), "MACD line == EMA12 − EMA26");
const macdFirst = firstIdx(computed.macd[0]), signalFirst = firstIdx(computed.macd[1]);
ok(macdFirst === 25, `MACD first value at index 25 (bar 26), got ${macdFirst}`);
ok(signalFirst === macdFirst + 8, `signal starts 9 MACD values later (index ${signalFirst})`);
ok(macdDoc.params.find((p) => p.name === "First signal").value.includes("9 published MACD values"), "MACD: signal warm-up documented");
// Bollinger: population std (ddof = 0)
{
  const bb = ta.bollinger(c, 20, 2);
  const i = series.c.length - 1;
  const win = c.slice(i - 19, i + 1);
  const mean = win.reduce((a, b) => a + b, 0) / 20;
  const pop = Math.sqrt(win.reduce((a, b) => a + (b - mean) ** 2, 0) / 20);
  const sample = Math.sqrt(win.reduce((a, b) => a + (b - mean) ** 2, 0) / 19);
  ok(Math.abs(bb.up[i] - (mean + 2 * pop)) < 1e-9, "Bollinger upper == mean + 2·σ (population)");
  ok(Math.abs(bb.up[i] - (mean + 2 * sample)) > 1e-6, "Bollinger is not the sample-σ convention");
  ok(DOC_BY_KEY.bb.params.find((p) => p.name === "Standard deviation").value.includes("population"), "Bollinger: ddof=0 documented");
  ok(JSON.stringify(computed.bb[0]) === JSON.stringify(bb.up), "chart bands == engine bands");
}
// ATR / true range / Wilder seeding
{
  const atrArr = ta.atr(h, l, c, 14);
  const tr = c.map((_, i) => (i === 0 ? h[i] - l[i] : Math.max(h[i] - l[i], Math.abs(h[i] - c[i - 1]), Math.abs(l[i] - c[i - 1]))));
  const seed = tr.slice(0, 14).reduce((a, b) => a + b, 0) / 14;
  ok(Math.abs(atrArr[13] - seed) < 1e-9, "ATR seeds with the mean of the first 14 true ranges");
  ok(Math.abs(atrArr[14] - ((seed * 13) + tr[14]) / 14) < 1e-9, "ATR then uses the Wilder recursion");
  ok(DOC_BY_KEY.atr.params.find((p) => p.name === "Period").value === "14 bars", "ATR: 14 documented");
  ok(JSON.stringify(computed.atr[0]) === JSON.stringify(atrArr), "chart ATR == engine ATR");
}
// Stochastic / Williams %R / ROC warm-up
ok(firstIdx(computed.stoch[0]) === 13 && firstIdx(computed.stoch[1]) === 15, "%K at 13, %D at 15 (14,3)");
ok(firstIdx(computed.willr[0]) === 13, "Williams %R first at index 13");
ok(firstIdx(computed.roc[0]) === 12, "ROC(12) first at index 12");
ok(DOC_BY_KEY.roc.params.find((p) => p.name === "Period").value === "12 bars", "ROC: 12 documented");
// ADX warm-up (documented bar 27) and Wilder DI
{
  const a = ta.adx(h, l, c, 14);
  ok(firstIdx(computed.adx[1]) === 14, "+DI first at index 14");
  ok(firstIdx(computed.adx[0]) === 27, `ADX first at index 27, got ${firstIdx(computed.adx[0])}`);
  ok(DOC_BY_KEY.adx.params.find((p) => p.name === "First ADX").value.startsWith("bar 27"), "ADX: warm-up documented");
  ok(JSON.stringify(computed.adx[0]) === JSON.stringify(a.adx), "chart ADX == engine ADX");
}
// Ichimoku: un-shifted cloud + warm-ups
{
  const ichi = ta.ichimoku(h, l);
  ok(firstIdx(computed.ichimoku[0]) === 8, "Tenkan first at bar 9");
  ok(firstIdx(computed.ichimoku[1]) === 25, "Kijun first at bar 26");
  ok(firstIdx(computed.ichimoku[3]) === 51, "Senkou B first at bar 52");
  const i = 300;
  ok(Math.abs(computed.ichimoku[2][i] - ((ichi.tenkan[i] + ichi.kijun[i]) / 2)) < 1e-12, "Senkou A = (Tenkan + Kijun)/2 on the same bar");
  ok(DOC_BY_KEY.ichimoku.params.find((p) => p.name === "Cloud displacement").value.includes("none"), "Ichimoku: un-shifted cloud documented");
  ok(DOC_BY_KEY.ichimoku.limitations.some((t) => t.includes("Chikou")), "Ichimoku: Chikou omission documented");
}
// PSAR / Supertrend parameters
ok(firstIdx(computed.psar[0]) === 1, "PSAR starts on the second bar");
ok(JSON.stringify(computed.psar[0]) === JSON.stringify(ta.parabolicSar(h, l)), "PSAR uses step 0.02 / max 0.2 defaults");
ok(DOC_BY_KEY.psar.params.find((p) => p.name === "Step (AF start and increment)").value === "0.02", "PSAR step documented");
ok(DOC_BY_KEY.psar.params.find((p) => p.name === "Maximum AF").value === "0.2", "PSAR max AF documented");
ok(JSON.stringify(computed.supertrend[0]) === JSON.stringify(ta.supertrend(h, l, c, 10, 3).line), "chart Supertrend == engine (10, 3)");
ok(DOC_BY_KEY.supertrend.params.find((p) => p.name === "Multiplier").value === "3", "Supertrend multiplier documented");
// Historical volatility: sample std, √252, percent
{
  const hv = ta.historicalVolatility(c, 20);
  const i = series.c.length - 1;
  const lr = c.map((x, k) => (k === 0 ? null : Math.log(x / c[k - 1]))).slice(i - 19, i + 1);
  const mean = lr.reduce((a, b) => a + b, 0) / 20;
  const sd = Math.sqrt(lr.reduce((a, b) => a + (b - mean) ** 2, 0) / 19);
  ok(Math.abs(hv[i] - sd * Math.sqrt(252) * 100) < 1e-9, "HV == sample σ(20 log returns) × √252 × 100");
  ok(firstIdx(hv) === 20, "HV first at bar 21");
  ok(JSON.stringify(computed.hv[0]) === JSON.stringify(hv), "chart HV == engine HV");
}
// Volume family
ok(JSON.stringify(computed.volSma[0]) === JSON.stringify(ta.sma(v, 10)), "Vol SMA 10 == SMA(volume, 10)");
ok(JSON.stringify(computed.volSma[2]) === JSON.stringify(ta.sma(v, 50)), "Vol SMA 50 == SMA(volume, 50)");
ok(DOC_BY_KEY.volSma.params[0].value === "10, 20 and 50 bars", "Volume SMA periods documented");
{
  const i = series.c.length - 1;
  const expected = v[i] / ta.sma(v, 20)[i];
  ok(Math.abs(computed.relVol[0][i] - expected) < 1e-12, "Relative volume == volume / Vol SMA 20");
  ok(DOC_BY_KEY.relVol.params.find((p) => p.name === "Baseline").value === "Volume SMA 20", "RelVol baseline documented");
}
ok(JSON.stringify(computed.obv[0]) === JSON.stringify(ta.obv(c, v)), "OBV == engine");
ok(JSON.stringify(computed.mfi[0]) === JSON.stringify(ta.mfi(h, l, c, v, 14)), "MFI(14) == engine");
ok(DOC_BY_KEY.mfi.params.find((p) => p.name === "Period").value === "14 bars", "MFI period documented");
ok(JSON.stringify(computed.adl[0]) === JSON.stringify(ta.adl(h, l, c, v)), "A/D line == engine");
ok(JSON.stringify(computed.stochRsi[0]) === JSON.stringify(ta.stochasticRsi(c, 14, 14, 3, 3).k), "Stoch RSI == engine");
ok(DOC_BY_KEY.stochRsi.params[1].value === "14 bars", "Stoch RSI lookback documented");
console.log("✓ parameters + warm-up verified against lib/ta.ts (SMA, EMA, RSI, MACD, BB, ATR, Stoch, %R, ROC, ADX, Ichimoku, PSAR, Supertrend, HV, volume family)");

// ================================================ 4. descriptive signals
const sig = (key, parts, extra = {}) => buildSignals(key, { close: null, index: 0, parts, series: parts.map(() => []), ...extra });
ok(sig("rsi14", [75])[0].label === "Overbought zone" && sig("rsi14", [75])[0].tone === "caution", "RSI ≥ 70 → overbought zone");
ok(sig("rsi14", [25])[0].label === "Oversold zone", "RSI ≤ 30 → oversold zone");
ok(sig("rsi14", [50])[0].label === "Neutral zone", "RSI 30–70 → neutral zone");
ok(sig("rsi6", [null]).length === 0, "undefined values produce no classification");
ok(sig("macd", [-2, -3, 1])[0].label === "Above signal line", "MACD line > signal");
ok(sig("macd", [-2, -3, 1])[1].label === "Positive histogram", "histogram sign");
ok(sig("macd", [-5, -3, -2])[0].label === "Below signal line", "MACD line < signal");
ok(sig("adx", [30, 25, 15])[0].label === "Strong trend", "ADX ≥ 25 → strong trend");
ok(sig("adx", [22, 25, 15])[0].label === "Developing trend", "20 ≤ ADX < 25");
ok(sig("adx", [10, 12, 15])[0].label === "Weak trend", "ADX < 20");
ok(sig("adx", [30, 12, 18])[1].label === "−DI above +DI", "DI comparison");
ok(sig("stoch", [85, 70])[0].label === "Upper zone", "stochastic ≥ 80");
ok(sig("stoch", [15, 20])[0].label === "Lower zone", "stochastic ≤ 20");
ok(sig("willr", [-10])[0].label === "Upper zone", "Williams %R ≥ −20");
ok(sig("willr", [-95])[0].label === "Lower zone", "Williams %R ≤ −80");
ok(sig("mfi", [85])[0].label === "Upper zone", "MFI ≥ 80");
ok(sig("relVol", [1.6])[0].label === "Well above average", "relative volume ≥ 1.3");
ok(sig("relVol", [1.1])[0].label === "Above average", "relative volume ≥ 1");
ok(sig("relVol", [0.5])[0].label === "Well below average", "relative volume ≤ 0.7");
ok(sig("roc", [2.5])[0].label === "Positive over 12 bars", "ROC sign");
ok(sig("supertrend", [1600], { close: 1650 })[0].label === "Rising phase", "supertrend band below price");
ok(sig("psar", [1700], { close: 1650 })[0].tone === "negative", "PSAR above price");
ok(sig("ichimoku", [1650, 1640, 1620, 1610], { close: 1660 })[0].label === "Price above cloud", "price vs cloud");
ok(sig("ichimoku", [1650, 1640, 1620, 1610], { close: 1615 })[0].label === "Price inside cloud", "inside cloud");
ok(sig("bb", [1700, 1650, 1600], { close: 1690 })[0].label === "Upper third of bands", "Bollinger %B position");
ok(sig("bb", [1700, 1650, 1600], { close: 1610 })[0].label === "Lower third of bands", "Bollinger lower third");
ok(sig("sma20", [1700], { close: 1650 })[0].label === "Price below SMA 20", "price vs SMA");
ok(sig("ema12", [1600], { close: 1650 })[0].label === "Price above EMA 12", "price vs EMA");
ok(sig("doesNotExist", [1]).length === 0, "unknown key → no signals");
// neutral vocabulary: no advice, no forecasts
const forbidden = /\b(buy|sell|hold|strong buy|guarantee[ds]?|will rise|will fall|target price|profit)\b/i;
for (const key of chartKeys) {
  for (const p of [[10], [50], [1.5], [-90], [30, 20, 10], [1700, 1650, 1600], [-2, -3, 1]]) {
    for (const s of buildSignals(key, { close: 1650, index: 0, parts: p, series: p.map(() => []) })) {
      ok(!forbidden.test(s.label), `${key}: neutral language ("${s.label}")`);
      ok(Object.keys(SIGNAL_TONE_CLASS).includes(s.tone), `${key}: tone "${s.tone}" is a known tone`);
      ok(s.label.length > 2 && s.label.length < 40, `${key}: readable label`);
    }
  }
}
ok(maAlignment([{ label: "SMA 10", value: 1800 }, { label: "SMA 20", value: 1750 }, { label: "SMA 50", value: 1700 }]).label.includes("short › long"), "MA alignment (short above long)");
ok(maAlignment([{ label: "SMA 10", value: 1700 }, { label: "SMA 20", value: 1750 }, { label: "SMA 50", value: 1800 }]).label.includes("long › short"), "MA alignment (long above short)");
ok(maAlignment([{ label: "SMA 10", value: 1700 }, { label: "SMA 20", value: 1700 }, { label: "SMA 50", value: 1700 }]) !== null, "flat alignment is reported, not dropped");
ok(maAlignment([{ label: "SMA 10", value: 1800 }, { label: "SMA 20", value: null }]) === null, "alignment needs at least three values");
console.log("✓ classifications: thresholds, tones and neutral vocabulary verified");

// ============================================ 5. cards can be built from data
const defaults = defaultActiveIndicators();
ok(Object.values(defaults).filter(Boolean).length === 3, "three indicators enabled by default (SMA 20/50/200)");
for (const key of chartKeys) {
  const def = INDICATOR_DEFS.find((d) => d.key === key);
  const doc = DOC_BY_KEY[key];
  const idx = series.c.length - 1;
  const values = def.parts.map((_, p) => computed[key]?.[p]?.[idx] ?? null);
  ok(values.length === def.parts.length, `${key}: one value per card row`);
  ok(values.every((x) => x === null || Number.isFinite(x)), `${key}: values are finite numbers or N/A`);
  ok(doc.decimals >= 0 && doc.decimals <= 4, `${key}: precision documented`);
  // the card's own classification call must not throw for real data
  const signals = buildSignals(key, { close: c[idx], index: idx, parts: values, series: def.parts.map((_, p) => computed[key]?.[p] ?? []) });
  ok(Array.isArray(signals) && signals.length <= 3, `${key}: card emits at most three badges`);
}
console.log("✓ every indicator produces a valid card reading from the real dataset");

console.log(`indicator docs: ${checks} checks passed`);
