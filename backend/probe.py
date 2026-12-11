"""Connectivity probe: exercises the real client against every endpoint (indexes, stocks, history, statements)."""
from __future__ import annotations

import logging
import sys
from datetime import date, timedelta

from .fundamentals_api import FundamentalsClient, expected_latest_quarter, walk_back
from .yuanta_api import YuantaClient, history_end_epoch, now_vn


def _statement_page() -> str:
    """One statements request: which blocks come back and how many line items each one has."""
    anchor = expected_latest_quarter(now_vn().date())
    js = FundamentalsClient().report("BSR", "CDKT", *anchor)
    periods = (js.get("title") or {}).get("data") or []
    blocks = [(c.get("report_component_name_en"), len(c.get("data") or [])) for c in js.get("detail") or []]
    return f"anchor {anchor[0]}Q{anchor[1]}: {len(periods)} periods, blocks {blocks}"


def _statement_walk() -> str:
    """Paging floor: how far back a full walk reaches, and how many requests it took."""
    client = FundamentalsClient()
    calls = []
    report = client.report

    def counting(stock, rtype, y, q):
        calls.append((y, q))
        return report(stock, rtype, y, q)

    client.report = counting
    rows = walk_back(client, "HPG", "KQKD", expected_latest_quarter(now_vn().date()))
    oldest = min((r["year"], r["term"]) for r in rows)
    return f"{len({(r['year'], r['term']) for r in rows})} quarters back to {oldest[0]}Q{oldest[1]} in {len(calls)} requests"


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s", stream=sys.stdout)
    c, ok = YuantaClient(), True
    steps = [
        ("list_index", lambda: (lambda r: f"{len(r)} indexes, first: {[x['code'] for x in r[:6]]}")(c.list_indexes())),
        ("list_stock_info HSX", lambda: f"{len(c.list_stocks(exchange='HSX'))} stocks"),
        ("list_stock_info HNX", lambda: f"{len(c.list_stocks(exchange='HNX'))} stocks"),
        ("list_stock_info UPCOM", lambda: f"{len(c.list_stocks(exchange='UPCOM'))} stocks"),
        ("list_stock_info index_code=VN100", lambda: f"{len(c.list_stocks(index_code='VN100'))} stocks"),
        ("history VNINDEX", lambda: (lambda b: f"{len(b)} bars, last: {b[-1] if b else None}")(c.history("VNINDEX", now_vn().date() - timedelta(days=30)))),
        ("history VNINDEX, to=now", lambda: (lambda b: f"last bar {b[-1]['date'] if b else None}")(c.history("VNINDEX", now_vn().date() - timedelta(days=10), int(now_vn().timestamp())))),
        ("history VNINDEX, to=future", lambda: (lambda b: f"last bar {b[-1]['date'] if b else None}")(c.history("VNINDEX", now_vn().date() - timedelta(days=10), history_end_epoch()))),
        ("history VIC", lambda: (lambda b: f"{len(b)} bars, last: {b[-1] if b else None}")(c.history("VIC", date(2020, 1, 1)))),
        ("financial_statement CDKT BSR", lambda: _statement_page()),
        ("financial_statement KQKD HPG back to 2010", lambda: _statement_walk()),
    ]
    for name, fn in steps:
        try:
            print(f"OK   {name}: {fn()}")
        except Exception as e:  # noqa: BLE001 - diagnostic tool
            ok = False
            print(f"FAIL {name}: {e}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
