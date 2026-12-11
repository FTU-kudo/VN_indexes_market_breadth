# backend/fundamentals_api.py
"""Yuanta (Vietstock) financial-statement client, response parser and walk-back pagination.

Request/response layout is taken from the ANV prototype:
  GET .../financial_statement/report?lang=vi&report_term_type=2&report_type=KQKD&stock_code=ANV
      &term_code=Q3&year_period=2026&unit=1000000&page_index=1&page_size=5
  -> {"success": true, "response": {"title": {"data": [{"year_period","term_code","period_begin","period_end",
        "audited_status_en", ...}]}, "detail": [{"report_component_name_en", "data": [{"norm_id","field_name",
        "field_name_en","value":[one per period]}]}]}}
page_index/page_size do not page: every call returns the 5 quarters ending at (year_period, term_code), so history is
fetched by re-anchoring one quarter before the oldest period received (walk_back).
"""
from __future__ import annotations

import calendar
import logging
import re
from datetime import date, datetime, timedelta, timezone

import pandas as pd

from . import config as C
from .yuanta_api import YuantaAPIError, YuantaClient

log = logging.getLogger(__name__)
_PUB_KEYS = ("publish", "release", "announc", "disclos", "submit")


# ---------------------------------------------------------------- quarter arithmetic
def prev_quarter(year: int, q: int) -> tuple[int, int]:
    return (year - 1, 4) if q == 1 else (year, q - 1)


def next_quarter(year: int, q: int) -> tuple[int, int]:
    return (year + 1, 1) if q == 4 else (year, q + 1)


def quarter_end(year: int, q: int) -> date:
    m = q * 3
    return date(year, m, calendar.monthrange(year, m)[1])


def assumed_publish(period_end: date, q: int) -> date:
    """Conservative public date: quarter end + regulatory deadline (the API exposes no filing date)."""
    return period_end + timedelta(days=C.PUBLISH_LAG_DAYS[q])


def expected_latest_quarter(today: date) -> tuple[int, int]:
    """Most recent quarter whose assumed publication date has passed."""
    y, q = today.year, (today.month - 1) // 3 + 1
    for _ in range(8):
        if assumed_publish(quarter_end(y, q), q) <= today:
            return y, q
        y, q = prev_quarter(y, q)
    return y, q


def _from_epoch(seconds: float) -> date | None:
    try:
        return datetime.fromtimestamp(seconds, C.TZ).date()
    except (OverflowError, OSError, ValueError):
        return None


def parse_date(v) -> date | None:
    """Any date the API might send: ISO text, dd/mm/yyyy, 20260930, epoch seconds / milliseconds, "/Date(1790726400000)/".

    Never returns 1970-01-01 for a number that is really an epoch value (pandas would read it as nanoseconds).
    """
    if v is None or (isinstance(v, float) and v != v):
        return None
    if isinstance(v, str):
        t = v.strip()
        m = re.search(r"/Date\((-?\d+)", t)
        if m:
            return _from_epoch(int(m.group(1)) / 1000)
        if re.fullmatch(r"\d{8,13}", t):
            v = int(t)
        else:
            m = re.match(r"(\d{4})-(\d{2})-(\d{2})", t)
            if m:
                try:
                    return date(int(m[1]), int(m[2]), int(m[3]))
                except ValueError:
                    return None
            m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", t)
            if m:
                try:
                    return date(int(m[3]), int(m[2]), int(m[1]))
                except ValueError:
                    return None
            return None
    if isinstance(v, (int, float)):
        n = int(v)
        if 19000101 <= n <= 21001231:
            try:
                return date(n // 10000, n // 100 % 100, n % 100)
            except ValueError:
                return None
        if n >= 10**11:
            return _from_epoch(n / 1000)
        if n >= 10**8:
            return _from_epoch(n)
    return None


def sane_period_end(year: int, q: int, candidate: date | None) -> date:
    """The (year, quarter) label is authoritative; a parsed date is kept only if it is plausible for that quarter."""
    ref = quarter_end(year, q)
    if candidate is not None and 1990 <= candidate.year <= 2100 and abs((candidate - ref).days) <= 120:
        return candidate
    return ref


def _date(v) -> date | None:
    d = parse_date(v)
    return d if d is not None and 1990 <= d.year <= 2100 else None


# ---------------------------------------------------------------- parsing
def component_type(comp: dict, default: str) -> str:
    """Component code (KQKD/CDKT/LCTT/CSTC) for one block of a BCTT response; `default` when the label is unknown.

    A BCTT ("Báo cáo tài chính") response carries every statement at once. The storage schema — and the valuation
    field matcher — are keyed by report type, so each block has to be tagged with its own code instead of the code
    that was requested.
    """
    for key in ("report_component_name_en", "report_component_name"):
        name = str(comp.get(key) or "").strip().lower()
        if not name:
            continue
        hit = C.FUND_COMPONENT_TYPES.get(name)
        if hit:
            return hit
        for label, code in C.FUND_COMPONENT_TYPES.items():     # "Income statement (KQKD)" style labels
            if label in name:
                return code
    return default


def is_consolidated(period: dict) -> bool:
    """True unless the period explicitly says it is the separate (parent-only) statement."""
    en = str(period.get("united_en") or "").strip().lower()
    vi = str(period.get("united") or "").strip().lower()
    if en:
        return en.startswith("consolidated")
    if vi:
        return "hợp nhất" in vi
    return True


def parse_report(resp: dict, report_type: str) -> list[dict]:
    """Long rows: one per (period, line item). Missing values stay None.

    `report_type` is the code that was requested. With BCTT each row is re-tagged from its own component, so the
    stored statements keep the KQKD/CDKT/LCTT/CSTC buckets the rest of the app reads.
    """
    periods = ((resp or {}).get("title") or {}).get("data") or []
    meta: list[dict | None] = []
    by_period: dict[tuple[int, int], int] = {}
    for p in periods:
        term = str(p.get("term_code", ""))
        if not (term.startswith("Q") and term[1:].isdigit()) or not str(p.get("year_period", "")).isdigit():
            meta.append(None)
            continue
        y, q = int(p["year_period"]), int(term[1:])
        pub = next((_date(v) for k, v in p.items() if any(t in k.lower() for t in _PUB_KEYS) and _date(v)), None)
        m = {"year": y, "term": q, "period_end": sane_period_end(y, q, parse_date(p.get("period_end"))),
             "published": pub, "audited": p.get("audited_status_en")}
        idx = len(meta)
        meta.append(m)
        # The same quarter can come back twice (consolidated + separate). Keep the consolidated column and blank the
        # other one, otherwise the two bases would overwrite each other in the stored series.
        prev = by_period.get((y, q))
        if prev is None:
            by_period[(y, q)] = idx
        else:
            keep, drop = (prev, idx) if is_consolidated(periods[prev]) or not is_consolidated(p) else (idx, prev)
            by_period[(y, q)] = keep
            meta[drop] = None
    rows = []
    for comp in (resp or {}).get("detail") or []:
        rtype = component_type(comp, report_type)
        for item in comp.get("data") or []:
            vals = item.get("value") or []
            for i, m in enumerate(meta):
                if m is None:
                    continue
                v = pd.to_numeric(vals[i], errors="coerce") if i < len(vals) else None
                rows.append({**m, "report_type": rtype, "component": comp.get("report_component_name_en"),
                             "norm_id": item.get("norm_id"), "name_vi": item.get("field_name"), "name_en": item.get("field_name_en"),
                             "value": None if v is None or pd.isna(v) else float(v)})
    return rows


# ---------------------------------------------------------------- client
class FundamentalsClient(YuantaClient):
    def report(self, stock: str, report_type: str, year: int, q: int) -> dict:
        js = self._get(C.URL_FIN_REPORT, {
            "lang": "vi", "page_index": 1, "page_size": C.FUND_PAGE_SIZE, "report_term_type": 2, "report_type": report_type,
            "stock_code": stock, "term_code": f"Q{q}", "unit": C.FUND_UNIT, "year_period": year})
        if not isinstance(js, dict) or not js.get("success"):
            raise YuantaAPIError(f"{report_type} {stock} {year}Q{q}: {str(js)[:200]}")
        return js.get("response") or {}


MAX_ERROR_HOPS = 2      # consecutive failed windows before the rest of the history is abandoned


def walk_back(client, stock: str, report_type: str, anchor: tuple[int, int],
              floor_year: int | None = None, max_batches: int | None = None,
              errors: list | None = None) -> list[dict]:
    """Fetch 6-quarter windows, each anchored one quarter before the oldest period already seen.

    The API 500s on a handful of individual quarters (error_code 5001, a server-side SQL error — HAG 2022Q1 and
    friends). Aborting the walk on the first one costs that symbol its *entire* history, so once a window has
    succeeded a failing one is skipped by hopping a quarter back and recorded in `errors`; the symbol keeps
    everything else. A failure on the very first window is still raised: that is the symbol failing, not one quarter.
    """
    floor_year = C.FUND_FLOOR_YEAR if floor_year is None else floor_year
    max_batches = C.FUND_MAX_BATCHES if max_batches is None else max_batches
    out, seen, prev, sink = [], set(), None, (errors if errors is not None else [])
    y, q = anchor
    batches = bad_streak = 0
    retried = False
    guard = 0
    while batches < max_batches and guard < max_batches + 4 * MAX_ERROR_HOPS:
        guard += 1
        try:
            rows = parse_report(client.report(stock, report_type, y, q), report_type)
        except YuantaAPIError as e:
            if not out:
                raise
            bad_streak += 1
            sink.append(f"{report_type} {y}Q{q}: {str(e)[:120]}")
            log.warning("%s %s %dQ%d failed (%s); keeping %d rows", stock, report_type, y, q, str(e)[:80], len(out))
            if bad_streak >= MAX_ERROR_HOPS:
                break
            # The error is tied to the anchor, not to the data: the window anchored one quarter *later* still contains
            # the refused period, so ask from there before giving up on that column.
            y, q = next_quarter(y, q) if not retried else prev_quarter(y, q)
            retried = not retried
            continue
        bad_streak, retried = 0, False
        periods = sorted({(r["year"], r["term"]) for r in rows})
        if not periods or periods == prev:
            break
        prev = periods
        new = [p for p in periods if p not in seen]
        if not new:
            break
        seen.update(periods)
        out.extend(r for r in rows if (r["year"], r["term"]) in new)
        batches += 1
        if periods[0][0] <= floor_year:
            break
        y, q = prev_quarter(*periods[0])
    return out
