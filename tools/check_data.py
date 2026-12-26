# tools/check_data.py
"""Verifies the data the website reads: dates, TTM profit, P/E and P/B for sample stocks and for the whole market.

  python tools/check_data.py        (runs in GitHub Actions: "Check frontend")
Exit code 1 when the data would make the Fundamentals / Valuation pages blank or wrong.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
SAMPLE = ["VIC", "VCB", "ANV", "HPG", "FPT", "VNM", "SSI"]


def load(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


SIGNAL_FILES = ("snapshot", "summary", "changes", "score_history")
SIGNAL_CLASSES = {"strong_bullish", "bullish", "neutral", "bearish", "avoid"}
WARNING_SEVERITIES = {"critical", "warning", "info"}


def check_signals() -> list[str]:
    """The Signal Analysis tab fails soft, so these checks warn rather than break the other pages."""
    out: list[str] = []
    sdir = DATA / "signals"
    snap = load(sdir / "snapshot.json")
    if not snap:
        print("\nsignals: data/signals/snapshot.json is missing - run 'python -m backend.calculate_signals'")
        return out          # optional output: never block the data check on it
    rows = snap.get("rows", [])
    as_of = snap.get("as_of")
    rows_as_of = sorted({r.get("as_of") for r in rows if r.get("as_of")}) if any(r.get("as_of") for r in rows) else []
    print(f"\nsignals: as_of {as_of}, {len(rows)} stocks, method {snap.get('method_version')}"
          + (f", rows dated {rows_as_of}" if rows_as_of else ""))
    if not rows:
        out.append("data/signals/snapshot.json has no rows")
        return out
    if not snap.get("method") or "factors" not in (snap.get("method") or {}):
        out.append("data/signals/snapshot.json has no method block (the page cannot explain its own numbers)")
    bad_class = [r["symbol"] for r in rows if r.get("signal") and r["signal"] not in SIGNAL_CLASSES]
    if bad_class:
        out.append(f"{len(bad_class)} signal rows carry an unknown class (e.g. {', '.join(bad_class[:6])})")
    scored = [r for r in rows if r.get("score") is not None]
    if not scored:
        out.append("no stock in data/signals/snapshot.json has a score")
    else:
        out_of_range = [r["symbol"] for r in scored if not (0 <= float(r["score"]) <= 100)]
        if out_of_range:
            out.append(f"{len(out_of_range)} scores are outside 0-100 (e.g. {', '.join(out_of_range[:6])})")
        missing_class = [r["symbol"] for r in scored if not r.get("signal")]
        if missing_class:
            out.append(f"{len(missing_class)} scored stocks have no class (e.g. {', '.join(missing_class[:6])})")
        conf = [r["confidence"] for r in scored if r.get("confidence") is not None]
        if len(conf) < len(scored):
            out.append(f"{len(scored) - len(conf)} scored stocks have no confidence value")
        elif any(not (0 <= float(c) <= 100) for c in conf):
            out.append("some confidence values are outside 0-100")
    bad_sev = {w["code"] for r in rows for w in (r.get("warnings") or []) if w.get("severity") not in WARNING_SEVERITIES}
    if bad_sev:
        out.append(f"unknown warning severity on {', '.join(sorted(bad_sev))}")
    no_text = {w["code"] for r in rows for w in (r.get("warnings") or []) if not w.get("text")}
    if no_text:
        out.append(f"warnings without an explanation: {', '.join(sorted(no_text))}")
    # a warning the page cannot explain, or a setup code missing from the method block
    method = snap.get("method") or {}
    known = set((method.get("warnings") or {}))
    seen = {w["code"] for r in rows for w in (r.get("warnings") or [])}
    if known and seen - known:
        out.append(f"warnings used but not described in the method block: {', '.join(sorted(seen - known))}")
    setups = set((method.get("setups") or {}))
    used = {code for r in rows for code in (r.get("setups") or [])}
    if setups and used - setups:
        out.append(f"setup codes used but not described in the method block: {', '.join(sorted(used - setups))}")
    if any(r.get("signal") in ("buy", "sell") for r in rows):
        out.append("a row is labelled 'buy'/'sell': the UI must say Bullish/Bearish/Avoid")
    ends = [q.get("as_of") for q in [snap] if q.get("as_of")]
    if ends and len(ends[0]) != 10:
        out.append(f"as_of is not an ISO date: {ends[0]}")

    summary = load(sdir / "summary.json") or {}
    if not summary:
        out.append("data/signals/summary.json is missing")
    elif summary.get("as_of") != as_of:
        out.append(f"summary.json is dated {summary.get('as_of')} but snapshot.json is dated {as_of}")
    else:
        counts = summary.get("counts") or {}
        if sum(counts.values()) != len(scored):
            out.append(f"summary counts total {sum(counts.values())} but {len(scored)} stocks are scored")
        sev = summary.get("warnings", {}).get("by_severity") or {}
        print(f"  classes {counts} | coverage {summary.get('coverage', {}).get('eligible')} eligible"
              f" | warnings {' '.join(f'{k}={v}' for k, v in sev.items())}")
    hist = load(sdir / "score_history.json") or {}
    if hist:
        dates, syms, scores = hist.get("dates") or [], hist.get("symbols") or [], hist.get("scores") or []
        # scores is one row per symbol, one value per date (compact, and the page reads it that way)
        if len(scores) != len(syms):
            out.append(f"score_history: {len(scores)} rows for {len(syms)} symbols")
        if scores and any(len(r) != len(dates) for r in scores):
            out.append(f"score_history: rows of {len(scores[0]) if scores else 0} values for {len(dates)} dates")
        bad = {v for row in scores for v in row if v is not None and not (-1 <= int(v) <= 100)}
        if bad:
            out.append(f"score_history has values outside -1..100 ({sorted(bad)[:5]})")
        if dates and dates != sorted(dates):
            out.append("score_history dates are not in ascending order")
    ch = load(sdir / "changes.json") or {}
    if not ch:
        out.append("data/signals/changes.json is missing")
    elif ch.get("as_of") != as_of:
        out.append(f"changes.json is dated {ch.get('as_of')} but snapshot.json is dated {as_of}")

    val = load(sdir / "validation.json")
    if not val:
        print("  validation: no validation.json yet -> the tab shows 'Experimental - not validated'")
    else:
        status = val.get("status")
        print(f"  validation: {status} (period {val.get('period', {}).get('from')} .. {val.get('period', {}).get('to')}, "
              f"{val.get('period', {}).get('n_rebalance_dates')} rebalance dates)")
        if status not in ("validated", "experimental"):
            out.append(f"validation.json has an unknown status '{status}'")
        h20 = (val.get("horizons") or {}).get("20", {}).get("ic", {}).get("post_2020", {})
        if status == "validated" and (h20.get("mean") is None or h20.get("mean") <= 0):
            out.append("validation.json claims 'validated' but the post-2020 20-session mean IC is not positive")
        if not val.get("limitations"):
            out.append("validation.json lists no limitations (survivorship bias must be stated)")
        # Attribution and the product basket are optional (an older run predates them) but must be honest when present.
        attrib = val.get("attribution") or {}
        for fam, entry in (attrib.get("families") or {}).items():
            h = (entry.get("horizons") or {}).get("20") or {}
            for universe in ("all", "tradeable"):
                block = h.get(universe) or {}
                for era in ("pre_2020", "post_2020"):
                    st = block.get(era)
                    if st and st.get("n") == 0 and st.get("mean") is not None:
                        out.append(f"attribution: {fam}/{universe}/{era} has n=0 but a mean - must be null")
        port = val.get("portfolio") or {}
        for h, d in (port.get("horizons") or {}).items():
            ex = (d.get("excess") or {}).get("all") or {}
            if d.get("mean_basket") is not None and ex.get("mean") is not None and d.get("mean_bench") is not None:
                if abs((d["mean_basket"] - d["mean_bench"]) - ex["mean"]) > 1e-6:
                    out.append(f"portfolio: horizon {h} excess does not equal basket minus benchmark")
            if d.get("n", 1) == 0 and d.get("mean_basket") is not None:
                out.append(f"portfolio: horizon {h} has no basket but reports a return")
        prod = val.get("product") or {}
        if prod:
            if prod.get("status") not in ("declared - not yet judged", "judged"):
                out.append(f"product bar has an unknown status '{prod.get('status')}'")
            if not prod.get("judged_from"):
                out.append("product bar has no judged_from date - a bar without a window is a claim")
            if prod.get("status") == "judged" and not (prod.get("judged") or {}).get("passed") in (True, False):
                out.append("product bar says 'judged' but carries no verdict")
            print(f"  product bar: {prod.get('status')} from {prod.get('judged_from')} "
                  f"(in-sample excess 5s {((prod.get('observed_in_sample') or {}).get('mean_excess'))})")
        cmp = val.get("method_comparison") or {}
        for name, m in (cmp.get("methods") or {}).items():
            w = m.get("weights") or {}
            if w and abs(sum(w.values()) - 1.0) > 1e-6:
                out.append(f"method_comparison: {name} weights sum to {sum(w.values()):.3f}, not 1")
        if port.get("horizons"):
            h5 = port["horizons"].get("5") or {}
            print(f"  portfolio: published rule minus tradeable universe at 5 sessions "
                  f"{h5.get('excess', {}).get('all', {}).get('mean')} "
                  f"(t {h5.get('excess', {}).get('all', {}).get('t_stat_nw')}, "
                  f"hit {h5.get('hit_rate')}, turnover {h5.get('turnover')})")
    for name in SIGNAL_FILES:
        f = sdir / f"{name}.json"
        if f.exists() and f.stat().st_size > 4_000_000:
            out.append(f"data/signals/{name}.json is {f.stat().st_size / 1e6:.1f} MB (the site budget is 4 MB per file)")
    return out


def check_tracker() -> list[str]:
    """The track record (docs/TRACKER.md) is optional and write-once: these checks catch a journal that lies."""
    out: list[str] = []
    tdir = DATA / "tracker"
    files = sorted((tdir / "journal").glob("*.json")) if (tdir / "journal").exists() else []
    if not files:
        print("\ntracker: no journal yet - the first 'python -m backend.calculate_tracker' run creates it")
        return out
    for f in files:
        j = load(f) or {}
        if j.get("as_of") != f.stem:
            out.append(f"data/tracker/journal/{f.name} says as_of {j.get('as_of')}, not {f.stem}")
        if not j.get("bench_close"):
            out.append(f"data/tracker/journal/{f.name} has no benchmark level: excess returns cannot be computed")
        if j.get("recorded") not in ("published", "reconstructed"):
            out.append(f"data/tracker/journal/{f.name} has an unknown recorded label {j.get('recorded')!r}")
        for name, rows in (j.get("lists") or {}).items():
            bad = [r for r in rows if not r.get("symbol") or r.get("entry_close") is None]
            if bad:
                out.append(f"data/tracker/journal/{f.name}: {len(bad)} pick(s) in {name} have no symbol or no "
                           f"frozen entry price")
    o = load(tdir / "outcomes.json")
    if not o:
        out.append("data/tracker/outcomes.json is missing - run 'python -m backend.calculate_tracker --no-journal'")
    else:
        if o.get("as_of") != files[-1].stem:
            out.append(f"data/tracker/outcomes.json is for {o.get('as_of')}, but the last journal day is "
                       f"{files[-1].stem} - rerun 'python -m backend.calculate_tracker --no-journal'")
        for row in o.get("groups") or []:
            total = sum(row.get(k) or 0 for k in ("n_ok", "n_pending", "n_no_bar", "n_stale", "n_no_calendar"))
            if row.get("n") != total:
                out.append(f"tracker group {row.get('list')}/{row.get('horizon')} counts {total} states for "
                           f"n={row.get('n')}")
            if row.get("sample") == "ok" and row.get("hit_rate") is None:
                out.append(f"tracker group {row.get('list')}/{row.get('horizon')} claims a sample but prints no "
                           f"hit rate")
    stamps = {f.stem for f in files}
    ep = load(tdir / "episodes.json")
    if not ep:
        out.append("data/tracker/episodes.json is missing - run 'python -m backend.calculate_tracker --no-journal'")
    else:
        rows = ep.get("episodes") or []
        opened: dict[str, int] = {}
        for e in rows:
            sym = e.get("symbol") or "?"
            if e.get("status") not in ("open", "closed"):
                out.append(f"tracker: position {sym} has status {e.get('status')!r}")
            if e.get("status") == "open":
                opened[sym] = opened.get(sym, 0) + 1
            if e.get("status") == "closed" and (not e.get("exit_date") or e.get("exit_close") is None):
                out.append(f"tracker: closed position {sym} has no exit date or price")
            if e.get("entry_date") not in stamps:
                out.append(f"tracker: position {sym} entered on {e.get('entry_date')}, which is not a journal day")
            if int(e.get("name_days") or 0) < int(e.get("sessions_listed") or 0):
                out.append(f"tracker: position {sym} counts {e.get('name_days')} name-days over "
                           f"{e.get('sessions_listed')} sessions")
        for sym, n in opened.items():
            if n > 1:
                out.append(f"tracker: {n} open positions for {sym} - a stock can only be held once")
        c = ep.get("counts") or {}
        if c.get("episodes") != len(rows):
            out.append(f"tracker: episodes.json says {c.get('episodes')} positions but lists {len(rows)}")
        if (c.get("open", 0) + c.get("closed", 0)) not in (0, len(rows)):
            out.append("tracker: episodes.json open + closed does not add up")
        print(f"positions: {c.get('episodes', len(rows))} episodes ({c.get('open', 0)} open, "
              f"{c.get('closed', 0)} closed, {c.get('re_picks', 0)} re-picks) from {c.get('name_days', 0)} name-days")

    cov = (o or {}).get("coverage") or {}
    print(f"\ntracker: {len(files)} session(s) {files[0].stem} .. {files[-1].stem}, "
          f"{sum(v['picks'] for v in cov.values())} picks")
    for name, c in sorted(cov.items()):
        ev = ", ".join(f"{h} {n}" for h, n in c["evaluated"].items())
        print(f"  {name:14} {c['picks']:4d} picks over {c['sessions']} session(s) {c['first_date']} .. "
              f"{c['last_date']} [{c['published']} published, {c['reconstructed']} reconstructed] evaluated: {ev}")
    return out


def main() -> int:
    problems: list[str] = []
    fdir = DATA / "fundamentals"
    files = sorted(fdir.glob("*.json")) if fdir.exists() else []
    if not files:
        print("No data/fundamentals yet - run the Fundamentals update workflow first.")
        return 1
    bad_dates, dup_dates, few_q = [], [], []
    for f in files:
        j = load(f) or {}
        ends = [q["period_end"] for q in j.get("quarters", [])]
        if any(e < "1990-01-01" for e in ends):
            bad_dates.append(f.stem)
        if len(set(ends)) != len(ends):
            dup_dates.append(f.stem)
        if 0 < len(ends) < 8:
            few_q.append(f.stem)
    print(f"{len(files)} stocks with fundamentals; {len(bad_dates)} with impossible dates; {len(few_q)} with fewer than 8 quarters")
    if bad_dates:
        problems.append(f"{len(bad_dates)} stocks have report dates before 1990 (e.g. {', '.join(bad_dates[:8])}). "
                        "Run 'Fundamentals update' with rebuild_only ticked.")
    if dup_dates:
        problems.append(f"{len(dup_dates)} stocks have duplicate report dates (e.g. {', '.join(dup_dates[:8])})")

    snap = load(DATA / "valuation" / "snapshot.json")
    rows = {r["symbol"]: r for r in (snap or {}).get("rows", [])}
    if not rows:
        problems.append("data/valuation/snapshot.json is missing or empty")
    else:
        n = len(rows)
        pe = sum(1 for r in rows.values() if r.get("pe") is not None)
        pb = sum(1 for r in rows.values() if r.get("pb") is not None)
        loss = sum(1 for r in rows.values() if r.get("loss"))
        print(f"{n} valued stocks: valid P/E {pe} ({pe / n:.0%}), valid P/B {pb} ({pb / n:.0%}), loss-making {loss}")
        if pe / n < 0.40:
            problems.append(f"only {pe}/{n} stocks have a valid P/E (expected most profitable stocks)")
        if pb / n < 0.50:
            problems.append(f"only {pb}/{n} stocks have a valid P/B")
        print(f"\n{'stock':6} {'latest period':14} {'quarters':9} {'P/E':>8} {'P/B':>8}  group")
        for s in SAMPLE:
            j = load(fdir / f"{s}.json")
            r = rows.get(s)
            if not j:
                print(f"{s:6} (no fundamentals file)")
                continue
            qs = j["quarters"]
            last = qs[-1]["period_end"] if qs else "-"
            pe = f"{r['pe']:.2f}" if r and r.get("pe") is not None else "-"
            pb = f"{r['pb']:.2f}" if r and r.get("pb") is not None else "-"
            print(f"{s:6} {last:14} {len(qs):<9} {pe:>8} {pb:>8}  {r['group'] if r else ''}")
    hc = load(DATA / "monitor" / "history_coverage.json")
    if hc:
        a = hc["actual_start_year"]
        print(f"\nhistory: requested start {hc['requested_start']}; prices {a['prices']}, statements {a['statements']}, valuation (whole market) {a['valuation']} "
              f"[market {hc.get('valuation_start_market')}, HOSE {hc.get('valuation_start_hose')}]")
        fy = hc["fundamentals"].get("first_year_counts", {})
        late = sum(n for y, n in fy.items() if int(y) > int(hc["requested_start"][:4]) + 3)
        if fy and late > 0.5 * sum(fy.values()):
            print(f"WARNING: {late} of {sum(fy.values())} stocks have statements that start after {int(hc['requested_start'][:4]) + 3}: "
                  "run 'Fundamentals update' with full ticked to download the older reports.")
    samples = (load(DATA / "monitor" / "field_samples.json") or {}).get("samples", {})
    if samples:
        print("\nfield matching (sample stocks):")
        for sym, d in samples.items():
            miss = [f for f, x in d["fields"].items() if not x["matched"] and f not in ("net_income_total", "minority_interest", "total_assets", "total_liabilities")]
            langs = {x["matched"].split("]")[0] + "]" for x in d["fields"].values() if x["matched"]}
            print(f"  {sym:5} {d['period']}: {'MISSING ' + ', '.join(miss) if miss else 'ok'}  via {', '.join(sorted(langs))}")
    problems += check_signals()
    problems += check_tracker()

    if problems:
        print("\nPROBLEMS:\n" + "\n".join(" - " + p for p in problems))
        return 1
    print("\nOK: dates, TTM profit and valuations look healthy.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
