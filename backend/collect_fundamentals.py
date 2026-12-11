# backend/collect_fundamentals.py
"""Download quarterly statements (income statement, balance sheet, cash flow, ratios) and store the valuation inputs.

  python -m backend.collect_fundamentals                 # incremental: only stocks missing the expected latest quarter
  python -m backend.collect_fundamentals --full          # walk history back to FUND_FLOOR_YEAR (2009 -> covers 2010)
  python -m backend.collect_fundamentals --full --offset 400 --limit 400   # one slice of a long backfill
  python -m backend.collect_fundamentals --symbols ANV,VCB
  python -m backend.collect_fundamentals --rebuild-only  # no downloads: re-derive the inputs from stored statements

Each report is walked separately with 6-quarter pages (the API caps a page at 6 whatever page_size asks for), so a
full history is 12 requests per report and 48 per stock. A `--full` run resumes: a stock already at the floor is only
refreshed.

Output per stock: data/fundamentals/<SYM>.json (schema documented in backend/valuation.py), money in VND.
Not in the API, so assumed: filing date (period end + regulatory deadline), shares (= contributed capital / par value).
Exit codes: 0 ok | 1 partial failures | 2 nothing usable.
"""
from __future__ import annotations

import argparse
import logging
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, timedelta

from . import config as C
from .field_map import diagnose, pick
from .fundamentals_api import (FundamentalsClient, assumed_publish, expected_latest_quarter, sane_period_end,
                               walk_back)
from .statements import build_statements, merge_statements, statements_to_rows
from .store import read_json, update_status, utc_now_iso, write_if_changed
from .universe import load_universe
from .yuanta_api import YuantaAPIError, now_vn

log = logging.getLogger("fundamentals")
CHECKED_PATH = lambda: C.DATA / "monitor" / "fundamentals_checked.json"  # noqa: E731


@dataclass
class Result:
    symbol: str
    status: str            # up_to_date | skipped_recent | updated | unchanged | empty | failed
    error: str | None = None
    missing: tuple = ()    # fields absent in the latest stored quarter
    partial: tuple = ()    # windows the API refused (a single bad quarter), everything else was stored


def build_quarters(rows: list[dict]) -> tuple[list[dict], dict]:
    """Parsed long rows (both statements) -> quarter records in VND + the line items each field came from."""
    by: dict[tuple[int, int], list[dict]] = {}
    for r in rows:
        by.setdefault((r["year"], r["term"]), []).append(r)
    out, sources = [], {}
    for (y, q), rs in sorted(by.items()):
        ni, ni_src = pick(rs, "net_income_parent")
        if ni is None:
            ni, ni_src = pick(rs, "net_income_total")
            ni_src = f"FALLBACK total profit: {ni_src}" if ni_src else None
        eq, eq_src = pick(rs, "equity_total")
        if eq is None:       # banks and odd layouts: equity = total assets - total liabilities (minority interests are subtracted below)
            ta, _ = pick(rs, "total_assets")
            tl, _ = pick(rs, "total_liabilities")
            if ta is not None and tl is not None and ta - tl > 0:
                eq, eq_src = ta - tl, "derived: total assets - total liabilities"
        mi, _ = pick(rs, "minority_interest")
        ta_, _ = pick(rs, "total_assets")
        tl_, _ = pick(rs, "total_liabilities")
        cc, cc_src = pick(rs, "charter_capital")
        if ni is None and eq is None and cc is None:
            continue
        end = rs[0]["period_end"]
        pub = next((r["published"] for r in rs if r["published"]), None) or assumed_publish(end, q)
        # Before 2015 minority interests are a separate line OUTSIDE equity (assets = liabilities + equity + minority); afterwards they are
        # INSIDE equity. Balance-sheet identity decides: if assets - liabilities - equity is closer to the minority amount than to 0, it is outside.
        minority_outside = bool(eq is not None and mi and ta_ is not None and tl_ is not None
                                and abs((ta_ - tl_ - eq) - mi) < abs(ta_ - tl_ - eq))
        out.append({"period_end": end.isoformat(), "published": pub.isoformat(),
                    "net_income_parent": None if ni is None else ni * C.FUND_UNIT,
                    "equity_parent": None if eq is None else (eq if minority_outside else eq - (mi or 0.0)) * C.FUND_UNIT,
                    "shares": None if cc is None or cc <= 0 else cc * C.FUND_UNIT / C.PAR_VALUE_VND})
        sources = {"net_income_parent": ni_src, "equity": eq_src, "charter_capital": cc_src}
    return out, sources


def merge_quarters(old: list[dict], new: list[dict]) -> list[dict]:
    """Union by period_end; fresh non-null values replace stored ones (restatements), nulls never erase data."""
    by = {q["period_end"]: dict(q) for q in old}
    for q in new:
        cur = by.setdefault(q["period_end"], dict(q))
        cur.update({k: v for k, v in q.items() if v is not None})
    return [by[k] for k in sorted(by)]


def looks_cumulative(quarters: list[dict]) -> bool:
    """Heuristic: net income rising Q1<Q2<Q3<Q4 within most years suggests year-to-date figures."""
    years: dict[str, dict[int, float]] = {}
    for q in quarters:
        if q["net_income_parent"] is not None:
            years.setdefault(q["period_end"][:4], {})[(int(q["period_end"][5:7]) - 1) // 3 + 1] = q["net_income_parent"]
    full = [v for v in years.values() if len(v) == 4 and all(x > 0 for x in v.values())]
    return bool(full) and sum(v[1] < v[2] < v[3] < v[4] for v in full) / len(full) >= 0.8


SAMPLE_SYMBOLS = ["VIC", "VCB", "SSI", "ANV", "HPG", "FPT", "VNM", "BVH"]   # shown in Data monitor -> Field matching


def history_floor(stmt: dict | None) -> int | None:
    """Oldest year actually stored for a symbol (None when nothing is stored)."""
    years = [p.get("y") for p in (stmt or {}).get("periods") or [] if isinstance(p.get("y"), int)]
    return min(years) if years else None


def history_complete(stmt: dict | None, floor_year: int | None = None) -> bool:
    """True when the stored history already reaches (close to) the requested floor year.

    A resumed `--full` backfill uses this to skip stocks that were finished in an earlier slice instead of
    downloading twenty years again: 1,516 stocks x 15 windows is several hours, so the job has to be restartable.
    """
    floor = C.FUND_FLOOR_YEAR if floor_year is None else floor_year
    first = history_floor(stmt)
    return first is not None and first <= floor + 1


def floor_marker() -> int | None:
    m = read_json(C.DATA / "monitor" / "history_start.json", {}) or {}
    return m.get("fundamentals_floor_year")


def mark_floor() -> None:
    m = read_json(C.DATA / "monitor" / "history_start.json", {}) or {}
    m["fundamentals_floor_year"] = C.FUND_FLOOR_YEAR
    m["fundamentals_downloaded_utc"] = utc_now_iso()
    write_if_changed(C.DATA / "monitor" / "history_start.json", m)


def rebuild_symbol(sym: str, stmt: dict | None = None) -> tuple[str, ...]:
    """Derive data/fundamentals/<SYM>.json from data/statements/<SYM>.json. No API calls, so matching fixes apply instantly."""
    stmt = stmt or read_json(C.DATA / "statements" / f"{sym}.json")
    if not stmt or not stmt.get("periods"):
        return ("no_statements",)
    healed = False
    for p in stmt["periods"]:                      # repair period dates written by an earlier parser (e.g. 1970-01-01)
        good = sane_period_end(p["y"], p["q"], date.fromisoformat(p["end"]) if p.get("end") else None).isoformat()
        if p.get("end") != good:
            p["end"], healed = good, True
        if p.get("pub") and p["pub"] < "1990":
            del p["pub"]
            healed = True
    if healed:
        write_if_changed(C.DATA / "statements" / f"{sym}.json", stmt)
    quarters, sources = build_quarters(statements_to_rows(stmt))
    if not quarters:
        return ("net_income_parent", "equity_parent", "shares")
    write_if_changed(C.DATA / "fundamentals" / f"{sym}.json", {
        "symbol": sym, "basis": "as returned by Vietstock (consolidated vs separate not verified)",
        "published_basis": "API filing date when provided, otherwise assumed: period end + regulatory deadline",
        "unit": "VND", "sources": sources, "quarters": quarters})
    latest = quarters[-1]
    return tuple(k for k in ("net_income_parent", "equity_parent", "shares") if latest.get(k) is None)


def sync_symbol(client, sym: str, today: date, full: bool = False, checked: dict | None = None) -> Result:
    path = C.DATA / "fundamentals" / f"{sym}.json"
    stmt_path = C.DATA / "statements" / f"{sym}.json"
    try:
        old = read_json(path) or {}
        quarters = old.get("quarters", [])
        expected = expected_latest_quarter(today)
        have = max(((int(q["period_end"][:4]), (int(q["period_end"][5:7]) - 1) // 3 + 1) for q in quarters
                    if q.get("net_income_parent") is not None), default=None)
        stmt = read_json(stmt_path) or {}
        deep = full and not history_complete(stmt)
        if have and have >= expected and stmt_path.exists() and not deep:
            return Result(sym, "up_to_date")
        last_check = (checked or {}).get(sym)
        # throttle repeat requests only for stocks that already have statements (a missing statements file always downloads)
        if not full and stmt_path.exists() and last_check and (today - date.fromisoformat(last_check)).days < C.FUND_RECHECK_DAYS:
            return Result(sym, "skipped_recent")
        # The four full reports (income statement, balance sheet, cash flow, ratios) are requested separately: the
        # all-in-one BCTT report type is a condensed view without the cash flow and most balance-sheet lines.
        max_batches = None if (deep or not stmt_path.exists()) else 1
        rows: list[dict] = []
        skipped: list[str] = []
        for rtype in C.FUND_REPORTS:
            rows += walk_back(client, sym, rtype, expected, max_batches=max_batches, errors=skipped)
        if not rows:
            return Result(sym, "empty")
        stmt = merge_statements(stmt, build_statements(rows))
        changed = write_if_changed(stmt_path, {"symbol": sym, "unit": "VND million (ratios as provided)", **stmt})
        missing = rebuild_symbol(sym, stmt)
        return Result(sym, "updated" if changed else "unchanged", missing=missing, partial=tuple(skipped))
    except (YuantaAPIError, OSError, KeyError, ValueError) as e:
        return Result(sym, "failed", error=str(e)[:300])


def rebuild_all(symbols: list[str]) -> dict:
    """Rebuild every stock's valuation inputs from stored statements; return coverage numbers for the Data monitor."""
    miss: Counter = Counter()
    built = 0
    for sym in symbols:
        if not (C.DATA / "statements" / f"{sym}.json").exists():
            miss["no_statements"] += 1
            continue
        built += 1
        for m in rebuild_symbol(sym):
            miss[m] += 1
    samples = {}
    for sym in SAMPLE_SYMBOLS:
        st = read_json(C.DATA / "statements" / f"{sym}.json")
        if st and st.get("periods"):
            last = st["periods"][-1]
            rows = [r for r in statements_to_rows(st) if (r["year"], r["term"]) == (last["y"], last["q"])]
            samples[sym] = {"period": f"Q{last['q']} {last['y']}", "fields": diagnose(rows)}
    write_if_changed(C.DATA / "monitor" / "field_samples.json", {"samples": samples})
    return {"rebuilt": built, "missing_latest": dict(miss)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--symbols", default="")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0, help="first N symbols only (trial runs)")
    ap.add_argument("--offset", type=int, default=0,
                    help="skip the first N symbols: lets a long --full backfill run in slices that each commit")
    ap.add_argument("--rebuild-only", action="store_true", help="no downloads: rebuild fundamentals from stored statements")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)

    uni = load_universe()
    syms = list(uni["symbol"])
    if args.symbols:
        want = {s.strip().upper() for s in args.symbols.split(",") if s.strip()}
        syms = [s for s in syms if s in want] or sorted(want)
    if args.offset:
        syms = syms[args.offset:]
    if args.limit:
        syms = syms[: args.limit]
    if not syms:
        log.error("no stocks in data/stocks.json - run collect_data first")
        return 2

    if args.rebuild_only:
        info = rebuild_all(syms)
        log.info("rebuild: %s", info)
        update_status({"fundamentals_rebuild": info})
        return 0

    fm = floor_marker()
    if not args.symbols and not args.full and (fm is None or fm > C.FUND_FLOOR_YEAR):
        log.info("statements floor moved to %s -> one full re-download", C.FUND_FLOOR_YEAR)
        args.full = True
    today = now_vn().date()
    checked = read_json(CHECKED_PATH(), {}) or {}
    client, results = FundamentalsClient(), []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        futs = [ex.submit(sync_symbol, client, s, today, args.full, checked) for s in syms]
        for i, f in enumerate(as_completed(futs), 1):
            results.append(f.result())
            if i % 100 == 0:
                log.info("progress %d/%d", i, len(syms))

    info = rebuild_all(syms)
    log.info("rebuild: %s", info)
    cnt = Counter(r.status for r in results)
    for r in results:
        if r.status in ("updated", "unchanged", "empty", "failed"):   # symbols we actually requested today
            checked[r.symbol] = today.isoformat()
    write_if_changed(CHECKED_PATH(), dict(sorted(checked.items())))
    miss = Counter(m for r in results for m in r.missing)
    fails = sorted(({"symbol": r.symbol, "error": r.error} for r in results if r.status == "failed"), key=lambda x: x["symbol"])
    suspect = sum(looks_cumulative((read_json(C.DATA / "fundamentals" / f"{r.symbol}.json") or {}).get("quarters", []))
                  for r in results if r.status in ("updated", "unchanged"))
    # Symbols that stored a full history except for a window the API refuses on its side (error_code 5001). They are
    # not failures — the data is there — but they must be visible, or a one-quarter hole looks like complete history.
    partial = sorted(({"symbol": r.symbol, "skipped": list(r.partial)} for r in results if r.partial), key=lambda x: x["symbol"])
    log.info("results %s | partial windows on %d symbols | missing fields %s | looks-cumulative %d",
             dict(cnt), len(partial), dict(miss), suspect)
    update_status({"fundamentals": {"universe": len(syms), **dict(cnt), "missing_fields": dict(miss), "rebuild": info,
                                    "suspect_cumulative": suspect, "failed_list": fails[:100],
                                    "partial_list": partial[:100]}})
    ok = cnt["updated"] + cnt["unchanged"] + cnt["up_to_date"] + cnt["skipped_recent"]
    # The floor marker means "every stock has been walked back to FUND_FLOOR_YEAR", so a sliced or limited run must
    # never set it. Without it the next incremental run stays incremental instead of re-downloading the world.
    if (args.full and not args.symbols and not args.limit and not args.offset
            and cnt["failed"] <= 0.05 * max(len(syms), 1)):
        mark_floor()
    if ok == 0:
        return 2
    return 1 if cnt["failed"] / max(len(syms) - cnt["up_to_date"] - cnt["skipped_recent"], 1) > 0.2 else 0


if __name__ == "__main__":
    raise SystemExit(main())
