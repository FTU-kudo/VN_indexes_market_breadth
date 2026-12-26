// frontend/app/signals/page.tsx
"use client";
import { AlertTriangle, ArrowDownWideNarrow, Download, FlaskConical, History, Info, Search, ShieldCheck, TrendingUp, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import Sparkline from "@/components/Sparkline";
import SignalDrawer from "@/components/signals/SignalDrawer";
import MethodLink from "@/components/signals/MethodLink";
import TrackRecord from "@/components/signals/TrackRecord";
import { Loading, Page } from "@/components/Ui";
import { useJSON } from "@/lib/data";
import { readableHorizons, type TrackerOutcomes } from "@/lib/tracker";
import {
  CLASS_BADGE, CLASS_DOT, CLASS_LABEL, CLASS_MEANING, LIQUIDITY_BANDS, LIQ_TIERS, LIQ_TIER_BADGE, LIQ_TIER_LABEL,
  LIQ_TIER_TOP, REGIME_LABEL, SETUP_LABEL, SEVERITY_BADGE, SignalChanges, LiquidityBlock, PickRow, SignalClass, SignalRow,
  SignalSnapshot, SignalSummary, SignalValidation, ScoreHistory, classScoreTone, gateReasonText, pct, scoreSeries, vnd,
  warningLabel,
} from "@/lib/signals";

type Tab = "opportunities" | "risks";
const PAGE_SIZE = 50;
const CLASSES: SignalClass[] = ["strong_bullish", "bullish", "neutral", "bearish", "avoid"];
const SORTS = [
  { k: "score", label: "Score" },
  { k: "confidence", label: "Confidence" },
  { k: "adv20_vnd", label: "Traded value" },
  { k: "symbol", label: "Symbol" },
] as const;
type SortKey = (typeof SORTS)[number]["k"];

// Bands, not the older three-value tier: the tier still decides the class cap, the band is what a reader filters on.
const LIQUIDITY: readonly string[] = LIQUIDITY_BANDS;

export default function SignalsPage() {
  const snap = useJSON<SignalSnapshot>("signals/snapshot.json");
  const summary = useJSON<SignalSummary>("signals/summary.json");
  const changes = useJSON<SignalChanges>("signals/changes.json");
  const history = useJSON<ScoreHistory>("signals/score_history.json");
  const validation = useJSON<SignalValidation>("signals/validation.json");
  // The track record is written by backend/calculate_tracker.py after the snapshot; the tab renders without it.
  const tracker = useJSON<TrackerOutcomes>("tracker/outcomes.json");

  const [tab, setTab] = useState<Tab>("opportunities");
  const [selected, setSelected] = useState<SignalRow | null>(null);
  // screener state
  const [q, setQ] = useState("");
  const [cls, setCls] = useState("");
  // "Critical flags" is the sixth KPI card. It is a filter, not a class, so it gets its own flag.
  const [critOnly, setCritOnly] = useState(false);
  const [ex, setEx] = useState("");
  const [sector, setSector] = useState("");
  const [setup, setSetup] = useState("");
  const [warning, setWarning] = useState("");
  const [liq, setLiq] = useState("");
  // "Liquid only" is ON by default (owner decision, round 10 Q6): only tiers L1-L3 (>= 3 bn median traded value) are
  // shown, because the gate caps everything below at Bullish and those names cannot be entered or exited in size.
  const [liquidOnly, setLiquidOnly] = useState(true);
  const [sort, setSort] = useState<{ k: SortKey; dir: 1 | -1 }>({ k: "score", dir: -1 });
  const [page, setPage] = useState(0);

  // Deep links from the Overview strip and the KPI cards: /signals?class=bullish or /signals?q=FPT. Read from
  // window.location in an effect rather than useSearchParams, so the route stays statically rendered.
  useEffect(() => {
    const p = new URLSearchParams(window.location.search);
    const c = p.get("class");
    if (c && CLASSES.includes(c as SignalClass)) setCls(c);
    const setupParam = p.get("setup");
    if (setupParam) setSetup(setupParam);
    const warningParam = p.get("warning");
    if (warningParam) setWarning(warningParam);
    const qParam = p.get("q");
    if (qParam) setQ(qParam.toUpperCase());
    if (p.get("tab") === "risks") setTab("risks");
  }, []);

  const allRows = useMemo(() => snap.data?.rows ?? [], [snap.data]);
  const rows = useMemo(() => allRows.filter((r) => r.score !== null), [allRows]);
  const bySymbol = useMemo(() => new Map(allRows.map((r) => [r.symbol, r])), [allRows]);
  const currentCloses = useMemo(() => new Map(allRows.map((r) => [r.symbol, r.close ?? null])), [allRows]);
  const method = snap.data?.method;
  const validated = validation.data?.status === "validated";

  const sectors = useMemo(() => [...new Set(rows.map((r) => r.sector))].sort(), [rows]);
  const setups = useMemo(() => {
    const seen = new Set<string>();
    rows.forEach((r) => (r.setups ?? []).forEach((s) => seen.add(s)));
    return [...seen].sort();
  }, [rows]);
  const warningCodes = useMemo(() => {
    const seen = new Set<string>();
    rows.forEach((r) => (r.warnings ?? []).forEach((w) => seen.add(w.code)));
    return [...seen].sort();
  }, [rows]);

  const filtered = useMemo(() => {
    const term = q.trim().toUpperCase();
    const out = rows.filter((r) => {
      if (term && !r.symbol.includes(term)) return false;
      if (cls && r.signal !== cls) return false;
      if (critOnly && !(r.warnings ?? []).some((w) => w.severity === "critical")) return false;
      if (ex && r.exchange !== ex) return false;
      if (sector && r.sector !== sector) return false;
      if (setup && !(r.setups ?? []).includes(setup)) return false;
      if (warning && !(r.warnings ?? []).some((w) => w.code === warning)) return false;
      if (liq && (r.liquidity_band ?? "unknown") !== liq) return false;
      if (liquidOnly && !LIQ_TIER_TOP.includes(r.liq_tier ?? "")) return false;
      return true;
    });
    const dir = sort.dir;
    return out.sort((a, b) => {
      if (sort.k === "symbol") return dir * a.symbol.localeCompare(b.symbol);
      const av = a[sort.k] as number | null, bv = b[sort.k] as number | null;
      return dir * ((av ?? -Infinity) - (bv ?? -Infinity));
    });
  }, [rows, q, cls, critOnly, ex, sector, setup, warning, liq, liquidOnly, sort]);

  const pageCount = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const pageRows = filtered.slice(page * PAGE_SIZE, page * PAGE_SIZE + PAGE_SIZE);
  const reset = () => { setQ(""); setCls(""); setCritOnly(false); setEx(""); setSector(""); setSetup(""); setWarning(""); setLiq(""); setLiquidOnly(true); setPage(0); };

  const downloadCsv = () => {
    const head = ["symbol", "exchange", "sector", "entity_type", "close", "chg_pct", "adv20_vnd", "score", "signal", "confidence",
      "days_in_signal", "setups", "warnings", "trend", "momentum", "rel_strength", "flow", "value_quality", "risk", "liquidity",
      "liq_tier", "median_value_vnd", "days_to_exit", "net_score", "gate_reason"];
    const lines = filtered.map((r) => [
      r.symbol, r.exchange, r.sector, r.entity_type, r.close ?? "", r.chg_pct ?? "", r.adv20_vnd ?? "", r.score ?? "",
      r.signal ?? "", r.confidence ?? "", r.days_in_signal ?? "", (r.setups ?? []).join("|"),
      (r.warnings ?? []).map((w) => w.code).join("|"),
      r.sub.trend ?? "", r.sub.momentum ?? "", r.sub.rel_strength ?? "", r.sub.flow ?? "", r.sub.value_quality ?? "",
      r.sub.risk ?? "", r.data_quality?.liquidity ?? "", r.liq_tier ?? "", r.median_value_vnd ?? "",
      r.days_to_exit ?? "", r.net_score ?? "", r.gate_reason ?? "",
    ].map((v) => (typeof v === "string" && /[",\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : String(v))).join(","));
    const blob = new Blob([[head.join(","), ...lines].join("\n")], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `signals-${snap.data?.as_of ?? "today"}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  // A KPI card is a filter over the whole snapshot, not a different curated list: clicking "Bullish" must show the
  // bullish names in this table too, otherwise the click looks like it did nothing. The tab buttons below return to
  // the two curated top-25 lists.
  const toPick = (r: SignalRow): PickRow => ({
    symbol: r.symbol, exchange: r.exchange, sector: r.sector, entity_type: r.entity_type,
    score: r.score, signal: r.signal, confidence: r.confidence, setups: r.setups ?? [],
    adv20_vnd: r.adv20_vnd, adv20_vol: r.adv20_vol, zero_vol_days_20: r.zero_vol_days_20,
    liquidity_band: r.liquidity_band, close: r.close, chg_pct: r.chg_pct, signal_cap: r.signal_cap ?? null,
    liq_tier: r.liq_tier ?? null, median_value_vnd: r.median_value_vnd ?? null, days_to_exit: r.days_to_exit ?? null,
    net_score: r.net_score ?? null, class_before_gate: r.class_before_gate ?? null, gate_reason: r.gate_reason ?? null,
    warnings: r.warnings ?? [], drivers: (r.drivers ?? []).map((d) => d.factor),
  });
  const nCritical = (r: SignalRow) => (r.warnings ?? []).filter((w) => w.severity === "critical").length;
  const nWarnings = (r: SignalRow) => (r.warnings ?? []).filter((w) => w.severity !== "info").length;
  const byScoreDesc = (a: SignalRow, b: SignalRow) =>
    (b.score ?? -1) - (a.score ?? -1) || a.symbol.localeCompare(b.symbol);
  const byScoreAsc = (a: SignalRow, b: SignalRow) =>
    (a.score ?? 101) - (b.score ?? 101) || a.symbol.localeCompare(b.symbol);
  // A critical-flag list sorted by score descending opens on the *best* scorers, which is the opposite of what a risk
  // list is for: the names at the top (JOS 80.7, PTE 70.8) are only Neutral because the critical flag capped them.
  // Same order the backend uses for summary.risks: most criticals, then most warnings, then lowest score.
  const byRisk = (a: SignalRow, b: SignalRow) =>
    nCritical(b) - nCritical(a) || nWarnings(b) - nWarnings(a) || byScoreAsc(a, b);
  const riskSide = cls === "bearish" || cls === "avoid";
  const picks: PickRow[] = useMemo(() => {
    if (critOnly) {
      return allRows.filter((r) => nCritical(r) > 0).sort(byRisk).slice(0, 25).map(toPick);
    }
    if (cls) return rows.filter((r) => r.signal === cls).sort(riskSide ? byScoreAsc : byScoreDesc).slice(0, 25).map(toPick);
    return tab === "opportunities" ? (summary.data?.opportunities ?? []) : (summary.data?.risks ?? []);
  }, [critOnly, cls, riskSide, tab, allRows, rows, summary.data]);
  // Everything that matches the active filter, not just the 25 shown: "(922)" must not read as "(25)".
  const pickTotal = critOnly
    ? allRows.filter((r) => (r.warnings ?? []).some((w) => w.severity === "critical")).length
    : cls ? rows.filter((r) => r.signal === cls).length : picks.length;
  const counts = summary.data?.counts ?? {};
  const coverage = summary.data?.coverage;
  const critical = summary.data?.warnings?.stocks_with_critical ?? 0;
  const medianConfidence = useMemo(() => {
    const v = rows.map((r) => r.confidence).filter((x): x is number => x !== null).sort((a, b) => a - b);
    return v.length ? v[Math.floor(v.length / 2)] : null;
  }, [rows]);

  if (snap.loading) return <Page title="Signal Analysis"><Loading what="signals" /></Page>;
  if (!snap.data || !method) {
    return (
      <Page title="Signal Analysis">
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 text-sm text-slate-300">
          <p className="font-semibold text-slate-100">No signal snapshot yet.</p>
          <p className="mt-1 text-slate-400">
            The daily workflow writes <code>data/signals/snapshot.json</code> after the valuation step. Until then this tab
            stays empty rather than showing invented numbers.
          </p>
        </div>
      </Page>
    );
  }

  const regime = snap.data.regime;

  return (
    <Page title="Signal Analysis">
      {/* Header strip */}
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <Badge label="As of" value={snap.data.as_of} tone="slate" />
        <Badge
          label="Regime"
          value={REGIME_LABEL[regime.state] ?? regime.state}
          tone={regime.state === "risk-on" ? "emerald" : regime.state === "risk-off" ? "rose" : "amber"}
          title={`Breadth composite ${regime.breadth_composite ?? "–"} · VNINDEX ${regime.vnindex_vs_sma200 ?? "–"}% vs its 200-day average`}
        />
        <Link
          href="/method"
          title={validation.data?.status_note ?? "No validation run yet"}
          className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 font-bold ${
            validated
              ? "border-emerald-300 bg-emerald-50 text-emerald-800 dark:border-emerald-800/70 dark:bg-emerald-950/60 dark:text-emerald-300"
              : "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/50 dark:text-amber-200"}`}
        >
          {validated ? <ShieldCheck className="h-3.5 w-3.5" aria-hidden /> : <FlaskConical className="h-3.5 w-3.5" aria-hidden />}
          {validated ? "Walk-forward validated" : "Experimental – not validated"}
        </Link>
        <Badge label="Coverage" value={`${coverage?.eligible ?? rows.length} of ${coverage?.total ?? rows.length} scored`} tone="slate" />
        <Badge label="Method" value={`v${method.version}`} tone="slate" />
        <a
          href="#track-record"
          title="The audit trail of what this tab published: the entry price and index level frozen on the day, then the outcome at 5/20/60/250 sessions. Not the backtest."
          className="inline-flex items-center gap-1 rounded-full border border-fuchsia-300 bg-fuchsia-50 px-2.5 py-1 font-bold text-fuchsia-700 transition hover:bg-fuchsia-100 dark:border-fuchsia-800/70 dark:bg-fuchsia-950/50 dark:text-fuchsia-300"
        >
          <History className="h-3.5 w-3.5" aria-hidden />
          Track record {readableHorizons(tracker.data?.coverage?.opportunities, tracker.data?.min_sample ?? 30).length}/4
        </a>
      </div>

      {/* Survivorship caveat, always visible */}
      <p className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-[11px] leading-snug text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/40 dark:text-amber-200">
        <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
        <span>
          Only stocks listed today are in the data, so delisted losers are missing (survivorship bias) and every number here is
          optimistic by an unknown amount. Fundamentals use assumed filing dates and approximate share counts. Bearish means avoid
          or reduce — there is no retail short selling. Not investment advice.
        </span>
      </p>

      {/* KPI cards: each one filters the list below. Clicking the active card again clears the filter. */}
      <div className="grid grid-cols-2 gap-2 text-sm md:grid-cols-3 lg:grid-cols-6">
        {CLASSES.map((c) => {
          const active = cls === c && !critOnly;
          return (
            <button
              key={c}
              type="button"
              aria-pressed={active}
              onClick={() => {
                setCritOnly(false);
                setCls(active ? "" : c);
                setTab(c === "bearish" || c === "avoid" ? "risks" : "opportunities");
                setPage(0);
              }}
              className={`rounded-xl border bg-slate-900 p-2.5 text-left shadow-sm transition ${
                active
                  ? "border-blue-400 ring-2 ring-blue-500/40 dark:border-blue-500"
                  : "border-slate-800 hover:border-slate-600"
              }`}
            >
              <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-slate-400">
                <span className={`h-1.5 w-1.5 rounded-full ${CLASS_DOT[c]}`} /> {CLASS_LABEL[c]}
              </div>
              <div className="mt-0.5 text-xl font-extrabold tabular-nums text-slate-100">{counts[c] ?? "–"}</div>
              <div className="truncate text-[10px] text-slate-500">{CLASS_MEANING[c]}</div>
            </button>
          );
        })}
        <button
          type="button"
          aria-pressed={critOnly}
          onClick={() => { setCritOnly(!critOnly); setCls(""); setPage(0); }}
          className={`rounded-xl border bg-slate-900 p-2.5 text-left shadow-sm transition ${
            critOnly ? "border-rose-400 ring-2 ring-rose-500/40 dark:border-rose-500" : "border-slate-800 hover:border-slate-600"
          }`}
        >
          <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-slate-400">
            <AlertTriangle className="h-3 w-3 text-rose-500" aria-hidden /> Critical flags
          </div>
          <div className="mt-0.5 text-xl font-extrabold tabular-nums text-rose-600 dark:text-rose-400">{critical}</div>
          <div className="truncate text-[10px] text-slate-500">
            {critOnly ? "showing them below" : `median confidence ${medianConfidence === null ? "–" : medianConfidence.toFixed(0)}`}
          </div>
        </button>
      </div>

      <MarketLiquidity liq={snap.data.liquidity ?? summary.data?.liquidity} />

      {/* Track record: the audit trail of what this tab published (docs/TRACKER.md) */}
      <TrackRecord outcomes={tracker.data} current={currentCloses} />

      {/* Opportunities | Risks */}
      <section className="rounded-xl border border-slate-800 bg-slate-900 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 p-2.5">
          {cls || critOnly ? (
            <button
              type="button"
              onClick={() => { setCls(""); setCritOnly(false); setPage(0); }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-blue-300 bg-blue-50 px-2.5 py-1 text-[11px] font-bold text-blue-700 hover:bg-blue-100 dark:border-blue-800 dark:bg-blue-950/60 dark:text-blue-300"
              title="Clear the class filter and return to the curated Opportunities / Risks lists"
            >
              {critOnly ? "Critical flags" : CLASS_LABEL[cls as SignalClass]}
              <span className="tabular-nums opacity-70">({pickTotal})</span>
              <X className="h-3 w-3" aria-hidden />
            </button>
          ) : (
          <div className="inline-flex rounded-lg border border-slate-700 p-0.5 text-[11px] font-bold">
            {(["opportunities", "risks"] as Tab[]).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => { setTab(t); setCls(""); setCritOnly(false); setPage(0); }}
                className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 capitalize ${tab === t ? "bg-slate-800 text-slate-100" : "text-slate-400 hover:text-slate-200"}`}
              >
                {t === "opportunities" ? <TrendingUp className="h-3.5 w-3.5" aria-hidden /> : <ArrowDownWideNarrow className="h-3.5 w-3.5" aria-hidden />}
                {t} <span className="tabular-nums opacity-70">({picks.length})</span>
              </button>
            ))}
          </div>
          )}
          <p className="text-[10px] text-slate-500">
            {critOnly
              ? <>Worst first: the top 25 of the {critical} names carrying a critical flag, ordered by number of critical
                  warnings then lowest score. A critical flag caps the class at Neutral whatever the score says. Click a
                  row for the full breakdown.</>
              : cls
                ? <>{riskSide ? "Worst" : "Top"} 25 by score among {CLASS_LABEL[cls as SignalClass]} names ({counts[cls] ?? "–"} today);
                    the full list is in the table below. Click a row for the full breakdown.</>
                : <>Top 25 by score among names that pass the liquidity gate: tier L1–L3 (median traded value ≥ 3 bn VND),
                    ADV20 ≥ 1.0 bn, ≥ 50k shares and &lt; 2 dead sessions in 20; risks also list bearish names too thin to
                    exit. A name in tier L4 can never rise above Bullish and tier L5 is capped at Neutral. Click a row for
                    the full breakdown.</>}
          </p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr>
                <th>Symbol</th><th>Class</th><th className="text-right">Score</th><th className="text-right">Conf.</th>
                <th className="text-right">Close</th><th className="text-right">1D</th><th className="text-right">ADV20</th>
                <th>Liquidity</th><th>Setups</th><th className="w-32">120 sessions</th><th>Top warnings</th>
              </tr>
            </thead>
            <tbody>
              {picks.slice(0, 25).map((p) => {
                const row = bySymbol.get(p.symbol);
                const series = scoreSeries(history.data, p.symbol);
                return (
                  <tr key={p.symbol} className="cursor-pointer border-t border-slate-800/70 hover:bg-slate-950" onClick={() => row && setSelected(row)}>
                    <td className="font-bold text-slate-100">
                      {p.symbol} <span className="ml-1 text-[10px] font-normal text-slate-500">{p.exchange}</span>
                    </td>
                    <td>
                      {p.signal === null
                        ? <span className="text-[10px] text-slate-500">–</span>
                        : <span className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${CLASS_BADGE[p.signal]}`}>{CLASS_LABEL[p.signal]}</span>}
                      {(row?.signal_cap ?? p.signal_cap) ? (
                        <span
                          title={`${gateReasonText(row?.signal_cap ?? p.signal_cap)}${
                            row?.class_before_gate ? ` Was ${CLASS_LABEL[row.class_before_gate as SignalClass] ?? row.class_before_gate}.` : ""}`}
                          className="ml-1 rounded border border-amber-300 bg-amber-50 px-1 py-0.5 text-[9px] font-semibold text-amber-800 dark:border-amber-800/70 dark:bg-amber-950/50 dark:text-amber-300"
                        >
                          capped
                        </span>
                      ) : null}
                    </td>
                    <td className={`text-right font-bold tabular-nums ${classScoreTone(p.score)}`}>{p.score === null ? "–" : p.score.toFixed(1)}</td>
                    <td className="text-right tabular-nums text-slate-400">{p.confidence === null ? "–" : p.confidence.toFixed(0)}</td>
                    <td className="text-right tabular-nums text-slate-300">{p.close === null ? "–" : p.close.toFixed(2)}</td>
                    <td className={`text-right tabular-nums ${(p.chg_pct ?? 0) > 0 ? "text-emerald-600 dark:text-emerald-400" : (p.chg_pct ?? 0) < 0 ? "text-rose-600 dark:text-rose-400" : "text-slate-400"}`}>
                      {p.chg_pct === null ? "–" : `${p.chg_pct > 0 ? "+" : ""}${p.chg_pct.toFixed(2)}%`}
                    </td>
                    <td className="text-right tabular-nums text-slate-400" title={`${p.liquidity_band ?? "–"} · ${p.zero_vol_days_20 ?? "–"} zero-volume session(s) in 20`}>{vnd(p.adv20_vnd)}</td>
                    <td><TierBadge tier={p.liq_tier} median={p.median_value_vnd} days={p.days_to_exit} /></td>
                    <td className="text-[10px] text-cyan-700 dark:text-cyan-400">
                      {(p.setups ?? []).map((s) => SETUP_LABEL[s] ?? s).join(", ") || <span className="text-slate-600">–</span>}
                    </td>
                    <td><Sparkline values={series} up={(p.score ?? 50) >= 50} className="h-6 w-28" /></td>
                    <td className="max-w-[16rem]">
                      {(p.warnings ?? []).filter((w) => w.severity !== "info").slice(0, 2).map((w) => (
                        <span key={w.code} title={w.text} className={`mr-1 rounded border px-1 py-0.5 text-[9px] font-semibold ${SEVERITY_BADGE[w.severity]}`}>{warningLabel(w.code)}</span>
                      ))}
                      {(p.warnings ?? []).every((w) => w.severity === "info") ? <span className="text-[10px] text-slate-600">none</span> : null}
                    </td>
                  </tr>
                );
              })}
              {picks.length === 0 ? (
                <tr><td colSpan={11} className="py-4 text-center text-xs text-slate-500">
                  {critOnly ? "No stock carries a critical flag today."
                    : cls ? `No stock is classed ${CLASS_LABEL[cls as SignalClass]} today.`
                    : "No stock in this list today."}
                </td></tr>
              ) : null}
            </tbody>
          </table>
        </div>
      </section>

      {/* Changes since the previous session */}
      {changes.data && (changes.data.new_bullish.length || changes.data.new_critical.length || changes.data.downgrades.length) ? (
        <section className="grid gap-2 lg:grid-cols-3">
          <ChangeCard title="New bullish" tone="emerald" items={changes.data.new_bullish.slice(0, 6).map((c) => ({ symbol: c.symbol, text: `${c.from} → ${c.to} (${c.score.toFixed(1)})` }))} asOf={changes.data.previous_session} />
          <ChangeCard title="Downgrades" tone="rose" items={changes.data.downgrades.slice(0, 6).map((c) => ({ symbol: c.symbol, text: `${c.from} → ${c.to} (${c.score.toFixed(1)})` }))} asOf={changes.data.previous_session} />
          <ChangeCard title="New critical warnings" tone="amber" items={changes.data.new_critical.slice(0, 6).map((c) => ({ symbol: c.symbol, text: `${c.code}: ${c.text}` }))} asOf={changes.data.previous_session} />
        </section>
      ) : null}

      {/* Screener */}
      <section className="rounded-xl border border-slate-800 bg-slate-900 shadow-sm">
        <div className="flex flex-wrap items-center gap-2 border-b border-slate-800 p-2.5">
          <label className="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-xs">
            <Search className="h-3.5 w-3.5 text-slate-500" aria-hidden />
            <input value={q} onChange={(e) => { setQ(e.target.value); setPage(0); }} placeholder="Symbol" className="w-24 border-0 bg-transparent p-0 text-xs focus:ring-0" />
          </label>
          <Select value={cls} onChange={(v) => { setCls(v); setPage(0); }} options={[["", "All classes"], ...CLASSES.map((c) => [c, CLASS_LABEL[c]] as [string, string])]} />
          <Select value={ex} onChange={(v) => { setEx(v); setPage(0); }} options={[["", "All exchanges"], ["HOSE", "HOSE"], ["HNX", "HNX"], ["UPCOM", "UPCOM"]]} />
          <Select value={sector} onChange={(v) => { setSector(v); setPage(0); }} options={[["", "All sectors"], ...sectors.map((s) => [s, s] as [string, string])]} />
          <Select value={setup} onChange={(v) => { setSetup(v); setPage(0); }} options={[["", "Any setup"], ...setups.map((s) => [s, SETUP_LABEL[s] ?? s] as [string, string])]} />
          <Select value={warning} onChange={(v) => { setWarning(v); setPage(0); }} options={[["", "Any warning"], ...warningCodes.map((c) => [c, c] as [string, string])]} />
          <Select value={liq} onChange={(v) => { setLiq(v); setPage(0); }} options={[["", "Any liquidity"], ...LIQUIDITY.map((l) => [l, l] as [string, string])]} />
          <button
            type="button"
            aria-pressed={liquidOnly}
            onClick={() => { setLiquidOnly(!liquidOnly); setPage(0); }}
            title="Liquid only (default): tiers L1–L3, i.e. a median traded value of at least 3 bn VND a day. Everything below is capped at Bullish by the gate and cannot be entered or exited in size. Turn it off to see the whole universe."
            className={`inline-flex items-center gap-1 rounded border px-1.5 py-1 text-[11px] font-semibold ${liquidOnly
              ? "border-emerald-300 bg-emerald-50 text-emerald-800 dark:border-emerald-800/70 dark:bg-emerald-950/60 dark:text-emerald-300"
              : "border-slate-700 text-slate-300 hover:border-slate-500"}`}
          >
            Liquid only
          </button>
          <div className="ml-auto flex items-center gap-1.5">
            <select value={`${sort.k}:${sort.dir}`} onChange={(e) => { const [k, d] = e.target.value.split(":"); setSort({ k: k as SortKey, dir: Number(d) as 1 | -1 }); }} className="text-xs">
              {SORTS.flatMap((s) => [[`${s.k}:-1`, `${s.label} ↓`], [`${s.k}:1`, `${s.label} ↑`]] as [string, string][]).map(([v, l]) => (
                <option key={v} value={v}>{l}</option>
              ))}
            </select>
            {(q || cls || critOnly || ex || sector || setup || warning || liq) ? (
              <button type="button" onClick={reset} className="inline-flex items-center gap-1 rounded border border-slate-700 px-1.5 py-1 text-[11px] text-slate-300 hover:border-slate-500">
                <X className="h-3 w-3" aria-hidden /> Clear
              </button>
            ) : null}
            <button type="button" onClick={downloadCsv} className="inline-flex items-center gap-1 rounded border border-slate-700 px-1.5 py-1 text-[11px] font-semibold text-slate-200 hover:border-blue-400 hover:text-blue-300">
              <Download className="h-3 w-3" aria-hidden /> CSV
            </button>
          </div>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr>
                <th>Symbol</th><th>Class</th><th className="text-right">Score</th><th className="text-right">Conf.</th>
                <th className="text-right">Trend</th><th className="text-right">Mom.</th><th className="text-right">RS</th>
                <th className="text-right">Flow</th><th className="text-right">Value</th><th className="text-right">Risk</th>
                <th className="text-right">ADV20</th><th>Liquidity</th><th className="text-right">Net score</th>
                <th className="text-right">In class</th><th>Setups / warnings</th>
              </tr>
            </thead>
            <tbody>
              {pageRows.map((r) => (
                <tr key={r.symbol} className="cursor-pointer border-t border-slate-800/70 hover:bg-slate-950" onClick={() => setSelected(r)}>
                  <td className="font-bold text-slate-100">{r.symbol} <span className="ml-1 text-[10px] font-normal text-slate-500">{r.exchange}</span></td>
                  <td className="whitespace-nowrap">
                    {r.signal === null
                      ? <span className="text-[10px] text-slate-500">–</span>
                      : <span className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${CLASS_BADGE[r.signal]}`}>{CLASS_LABEL[r.signal]}</span>}
                    {r.signal_cap ? (
                      <span
                        title={`${gateReasonText(r.signal_cap)}${
                          r.class_before_gate ? ` Was ${CLASS_LABEL[r.class_before_gate as SignalClass] ?? r.class_before_gate}.` : ""}`}
                        className="ml-1 rounded border border-amber-300 bg-amber-50 px-1 py-0.5 text-[9px] font-semibold text-amber-800 dark:border-amber-800/70 dark:bg-amber-950/50 dark:text-amber-300"
                      >
                        capped
                      </span>
                    ) : null}
                  </td>
                  <td className={`text-right font-bold tabular-nums ${classScoreTone(r.score)}`}>{r.score === null ? "–" : r.score.toFixed(1)}</td>
                  <td className="text-right tabular-nums text-slate-400">{r.confidence === null ? "–" : r.confidence.toFixed(0)}</td>
                  {["trend", "momentum", "rel_strength", "flow", "value_quality", "risk"].map((k) => (
                    <td key={k} className="text-right tabular-nums text-slate-400">{r.sub[k] === null || r.sub[k] === undefined ? "–" : r.sub[k]!.toFixed(0)}</td>
                  ))}
                  <td className="text-right tabular-nums text-slate-400">{vnd(r.adv20_vnd)}</td>
                  <td><TierBadge tier={r.liq_tier} median={r.median_value_vnd} days={r.days_to_exit} /></td>
                  <td className="text-right tabular-nums text-slate-400" title="Score minus the assumed round-trip cost (brokerage, sell tax, sqrt impact). Display only: it never changes a class.">
                    {r.net_score === null || r.net_score === undefined ? "–" : r.net_score.toFixed(1)}
                  </td>
                  <td className="text-right tabular-nums text-slate-400">{r.days_in_signal ?? "–"}</td>
                  <td className="text-[10px]">
                    {(r.setups ?? []).map((s) => <span key={s} className="mr-1 text-cyan-700 dark:text-cyan-400">{SETUP_LABEL[s] ?? s}</span>)}
                    {(r.warnings ?? []).filter((w) => w.severity !== "info").slice(0, 2).map((w) => (
                      <span key={w.code} title={w.text} className={`mr-1 rounded border px-1 py-0.5 text-[9px] font-semibold ${SEVERITY_BADGE[w.severity]}`}>{warningLabel(w.code)}</span>
                    ))}
                  </td>
                </tr>
              ))}
              {pageRows.length === 0 ? <tr><td colSpan={15} className="py-4 text-center text-xs text-slate-500">Nothing matches these filters.</td></tr> : null}
            </tbody>
          </table>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-800 p-2 text-[11px] text-slate-400">
          <span>
            {filtered.length} of {rows.length} scored stocks{liquidOnly ? " · liquid only" : ""} · page {page + 1} of {pageCount}
          </span>
          <div className="flex gap-1">
            <button type="button" disabled={page === 0} onClick={() => setPage((p) => Math.max(0, p - 1))} className="rounded border border-slate-700 px-2 py-0.5 disabled:opacity-40">Prev</button>
            <button type="button" disabled={page >= pageCount - 1} onClick={() => setPage((p) => Math.min(pageCount - 1, p + 1))} className="rounded border border-slate-700 px-2 py-0.5 disabled:opacity-40">Next</button>
          </div>
        </div>
      </section>

      {/* Sector heatmap */}
      <SectorHeat summary={summary.data} />

      {/* The evidence file lives on its own tab (/method): this card keeps the verdict next to the numbers it qualifies. */}
      <MethodLink validation={validation.data} />

      <p className="pb-6 text-center text-[10px] text-slate-500">
        Signal Analysis is descriptive market statistics produced from stored daily prices and filings. It is not
        investment advice, not a recommendation and not a forecast of returns.
      </p>

      <SignalDrawer row={selected} method={method} onClose={() => setSelected(null)} />
    </Page>
  );
}

function TierBadge({ tier, median, days }: { tier?: string | null; median?: number | null; days?: number | null }) {
  if (!tier || tier === "NA") return <span className="text-[10px] text-slate-500">–</span>;
  const exit = days === null || days === undefined
    ? "no exit estimate"
    : `${days.toFixed(1)} session(s) to exit 1 bn at 10% of the daily value`;
  return (
    <span
      title={`${LIQ_TIER_LABEL[tier] ?? tier} · median traded value ${median === null || median === undefined ? "–" : vnd(median)} · ${exit}`}
      className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${LIQ_TIER_BADGE[tier] ?? "border-slate-700 text-slate-300"}`}
    >
      {tier}
    </span>
  );
}

/** Market-wide liquidity: the tape the whole tab is read against (method 1.2.0 section 7). */
function MarketLiquidity({ liq }: { liq?: LiquidityBlock }) {
  if (!liq || !liq.market) return null;
  const m = liq.market;
  const tone = m.state === "ample" ? "emerald" : m.state === "thin" ? "rose" : "amber";
  const tones: Record<string, string> = {
    emerald: "border-emerald-300 bg-emerald-50 text-emerald-800 dark:border-emerald-800/70 dark:bg-emerald-950/60 dark:text-emerald-300",
    amber: "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/50 dark:text-amber-200",
    rose: "border-rose-300 bg-rose-50 text-rose-800 dark:border-rose-800/70 dark:bg-rose-950/60 dark:text-rose-300",
  };
  const gate = liq.gate;
  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900 p-2.5 shadow-sm">
      <div className="flex flex-wrap items-center gap-2 text-[11px]">
        <h2 className="text-sm font-bold text-slate-100">Market liquidity</h2>
        <span className={`rounded-full border px-2 py-0.5 font-bold uppercase tracking-wider ${tones[tone]}`}>
          {m.state}
        </span>
        {m.dry ? (
          <span className="rounded border border-rose-300 bg-rose-50 px-1.5 py-0.5 text-[10px] font-bold text-rose-700 dark:border-rose-800/70 dark:bg-rose-950/60 dark:text-rose-300">
            MARKET LIQUIDITY DRY
          </span>
        ) : null}
        <span className="text-slate-400">
          Traded value <b className="tabular-nums text-slate-200">{m.tv_bn === null ? "–" : `${m.tv_bn.toFixed(0)} bn`}</b>
          {" "}vs the 20th percentile of {liq.market.p20_bn === null ? "–" : `${(m.p20_bn as number).toFixed(0)} bn`}
          {" "}({(m.percentile ?? 0).toFixed(0)}th percentile, {m.state === "thin" ? "below" : "above"} the dry line).
        </span>
      </div>
      <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[10px]">
        {LIQ_TIERS.map((t) => (
          <span key={t} title={LIQ_TIER_LABEL[t]} className={`rounded border px-1.5 py-0.5 font-semibold ${LIQ_TIER_BADGE[t]}`}>
            {t} <span className="tabular-nums">{liq.tiers[t] ?? 0}</span>
          </span>
        ))}
        <span className="ml-2 text-slate-400">
          Gate: bullish labels {gate.bullish_before} → <b className="text-slate-200">{gate.bullish_after}</b>
          {" "}({gate.capped} capped
          {Object.entries(gate.reasons ?? {}).length
            ? `: ${Object.entries(gate.reasons).sort((a, b) => b[1] - a[1]).map(([k, v]) => `${k.replace(/_/g, " ")} ${v}`).join(", ")}`
            : ""})
        </span>
      </div>
      <p className="mt-1 text-[10px] text-slate-500">
        Tier = 20-session median traded value, same lines on HOSE, HNX and UPCOM. L4 caps a class at Bullish, L5 caps it at
        Neutral. Market traded value is the summed HOSE tape, compared with its own trailing 250 sessions.
        Position size ({(liq.assumptions?.position_vnd ?? 1e9) / 1e9} bn), participation
        ({Math.round((liq.assumptions?.participation ?? 0.1) * 100)}%) and the impact coefficient are assumptions — verify.
      </p>
    </section>
  );
}

function Badge({ label, value, tone, title }: { label: string; value: string; tone: "slate" | "emerald" | "rose" | "amber"; title?: string }) {
  const tones = {
    slate: "border-slate-700 bg-slate-900 text-slate-300",
    emerald: "border-emerald-300 bg-emerald-50 text-emerald-800 dark:border-emerald-800/70 dark:bg-emerald-950/60 dark:text-emerald-300",
    rose: "border-rose-300 bg-rose-50 text-rose-800 dark:border-rose-800/70 dark:bg-rose-950/60 dark:text-rose-300",
    amber: "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/50 dark:text-amber-200",
  } as const;
  return (
    <span title={title} className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 ${tones[tone]}`}>
      <span className="text-[10px] font-bold uppercase tracking-wider opacity-70">{label}</span>
      <span className="font-bold tabular-nums">{value}</span>
    </span>
  );
}

function Select({ value, onChange, options }: { value: string; onChange: (v: string) => void; options: [string, string][] }) {
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)} className="text-xs">
      {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </select>
  );
}

function ChangeCard({ title, tone, items, asOf }: { title: string; tone: "emerald" | "rose" | "amber"; items: { symbol: string; text: string }[]; asOf: string | null }) {
  const tones = {
    emerald: "border-emerald-200 dark:border-emerald-900/70 text-emerald-700 dark:text-emerald-400",
    rose: "border-rose-200 dark:border-rose-900/70 text-rose-700 dark:text-rose-400",
    amber: "border-amber-200 dark:border-amber-900/70 text-amber-800 dark:text-amber-300",
  } as const;
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900 p-2.5 shadow-sm">
      <div className="flex items-baseline justify-between">
        <h3 className="text-[11px] font-bold uppercase tracking-wider text-slate-400">{title}</h3>
        <span className="text-[10px] text-slate-500">vs {asOf ?? "–"}</span>
      </div>
      {items.length === 0 ? <p className="mt-1 text-[11px] text-slate-500">Nothing today.</p> : (
        <ul className="mt-1 space-y-0.5">
          {items.map((i) => (
            <li key={i.symbol + i.text} className="flex items-baseline gap-1.5 text-[11px]">
              <Link href={`/stock/${i.symbol}`} className={`font-bold ${tones[tone]}`}>{i.symbol}</Link>
              <span className="truncate text-slate-400">{i.text}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function SectorHeat({ summary }: { summary: SignalSummary | null }) {
  const [metric, setMetric] = useState<"median_score" | "pct_bullish" | "pct_critical">("median_score");
  const tiles = useMemo(() => {
    const list = (summary?.sector_heat ?? []).filter((s) => (s.n_scored ?? 0) >= 5);
    return [...list].sort((a, b) => (b[metric] ?? -1) - (a[metric] ?? -1)).slice(0, 24);
  }, [summary, metric]);
  if (!tiles.length) return null;
  const colour = (v: number | null) => {
    if (v === null || v === undefined) return "bg-slate-800";
    if (metric === "median_score") return v >= 60 ? "bg-emerald-600/80" : v >= 50 ? "bg-emerald-500/50" : v >= 40 ? "bg-amber-500/50" : "bg-rose-600/70";
    return v >= 50 ? "bg-emerald-600/80" : v >= 25 ? "bg-emerald-500/50" : v >= 10 ? "bg-amber-500/50" : "bg-rose-600/70";
  };
  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900 p-2.5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-bold text-slate-100">Sector heatmap</h2>
        <div className="inline-flex rounded-lg border border-slate-700 p-0.5 text-[11px] font-semibold">
          {([["median_score", "Median score"], ["pct_bullish", "% bullish"], ["pct_critical", "% critical"]] as const).map(([k, l]) => (
            <button key={k} type="button" onClick={() => setMetric(k)} className={`rounded-md px-2 py-1 ${metric === k ? "bg-slate-800 text-slate-100" : "text-slate-400 hover:text-slate-200"}`}>{l}</button>
          ))}
        </div>
      </div>
      <div className="mt-2 grid grid-cols-2 gap-1.5 sm:grid-cols-4 lg:grid-cols-6">
        {tiles.map((t) => (
          <div key={t.sector} className={`rounded-lg p-2 text-slate-100 ${colour(t[metric])}`} title={`${t.n_scored} scored of ${t.n} · median ${t.median_score ?? "–"} · ${t.pct_bullish ?? "–"}% bullish · ${t.pct_critical ?? "–"}% critical`}>
            <div className="truncate text-[10px] font-bold uppercase tracking-wide">{t.sector}</div>
            <div className="text-base font-extrabold tabular-nums">{t[metric] === null ? "–" : metric === "median_score" ? t[metric]!.toFixed(0) : pct(t[metric], 0)}</div>
            <div className="text-[9px] opacity-80">{t.n_scored} stocks</div>
          </div>
        ))}
      </div>
      <p className="mt-1.5 text-[10px] text-slate-500">
        Sectors with a real classification only (the {summary?.sector_heat?.find((s) => s.sector === "Unclassified")?.n ?? 0} stocks
        labelled Unclassified are ranked market-wide, not as a sector). Colour follows the selected metric.
      </p>
    </section>
  );
}
