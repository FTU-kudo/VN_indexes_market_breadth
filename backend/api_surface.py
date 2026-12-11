# backend/api_surface.py
"""Map the Yuanta web app's whole API surface instead of guessing endpoint names.

  python -m backend.api_surface                      # crawl the app (home page + its routes + their bundles), list paths
  python -m backend.api_surface --test               # ... and GET each candidate once, trying the usual API prefixes
  python -m backend.api_surface --test --out x.json --prefixes /api/v3,/api,/v2

Why: the repo uses four endpoints (index list, stock list, tradingview history, financial statements) and every one of
them had to be discovered by hand — when the statements host moved there was no way to look for the replacement. This
tool reads the URLs the live web app itself calls: it fetches the home page, follows internal routes, downloads their
script bundles, and extracts every quoted path that looks like an API call. `--test` then asks each candidate with the
configured prefixes and records the status plus the response envelope, so the shape is documented next to the path.

Same host only, at most `--max-bundles` scripts and one GET per candidate per prefix. Nothing is brute-forced: only
paths that literally appear in the app's own code are tried.
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from urllib.parse import urljoin, urlparse

from . import config as C
from .store import utc_now_iso, write_if_changed
from .yuanta_api import YuantaAPIError, YuantaClient

log = logging.getLogger("api_surface")

SCRIPT_RE = re.compile(r"""(?:src|href)\s*=\s*["']([^"']+\.js(?:\?[^"']*)?)["']""")
CHUNK_RE = re.compile(r"""["']([^"']*?(?:_next|static|assets|build|chunks?)/[^"']+?\.js)["']""")
ROUTE_RE = re.compile(r"""href\s*=\s*["'](/[A-Za-z0-9_\-/]{2,60})["']""")
QUOTED = re.compile(r"""["'`]([^"'`\n]{4,170})["'`]""")
ASSET = re.compile(r"\.(js|css|png|jpe?g|svg|gif|webp|woff2?|ttf|ico|map)$", re.I)
SKIP_PREFIX = ("/_next/", "/static/", "/images/", "/icons/", "/fonts/", "/assets/images")
KEYWORDS = ("market_data", "price_board", "vietstock", "financial", "stock", "index", "history", "intraday",
            "corporate", "dividend", "foreign", "ownership", "insider", "news", "sector", "exchange", "trading",
            "quote", "candle", "event", "calendar", "disclos", "fundament", "balance", "income", "cash", "ratio",
            "screener", "filter", "top_", "ranking", "flow", "valuation", "report", "ticker", "symbol")
DEFAULT_PREFIXES = ("", "/api/v3", "/api", "/v2")


def _same_host(url: str) -> bool:
    return urlparse(url).netloc in ("", urlparse(C.BASE).netloc)


def _scripts(html: str) -> list[str]:
    out, seen = [], set()
    for u in SCRIPT_RE.findall(html) + CHUNK_RE.findall(html):
        full = urljoin(C.BASE + "/", u)
        if full not in seen and _same_host(full):
            seen.add(full)
            out.append(full)
    return out


def _routes(html: str) -> list[str]:
    out, seen = [], set()
    for r in ROUTE_RE.findall(html):
        if r in seen or ASSET.search(r) or r.startswith(SKIP_PREFIX):
            continue
        seen.add(r)
        out.append(r)
    return out


def _candidate_paths(text: str) -> set[str]:
    """Quoted strings that look like an API path: 2+ segments, no template holes, keyword in the path."""
    out = set()
    for s in QUOTED.findall(text):
        if not s.startswith("/") or "//" in s or ASSET.search(s) or s.startswith(SKIP_PREFIX):
            continue
        if not re.fullmatch(r"/[A-Za-z0-9_\-/.]+", s) or s.count("/") < 2:
            continue
        low = s.lower()
        if any(k in low for k in KEYWORDS):
            out.add(s.rstrip("/"))
    return out


def crawl(client: YuantaClient, max_bundles: int = 120, max_routes: int = 20) -> tuple[dict[str, set[str]], dict]:
    """Return (path -> sources) plus a description of what was read."""
    pages: dict[str, str] = {}
    try:
        pages["/"] = client.text(C.BASE + "/")
    except YuantaAPIError as e:
        raise SystemExit(f"cannot read {C.BASE}/: {e}")
    routes = _routes(pages["/"])[:max_routes]
    for r in routes:
        try:
            pages[r] = client.text(C.BASE + r)
        except YuantaAPIError as e:
            log.warning("route failed: %s (%s)", r, e)
    found: dict[str, set[str]] = {}
    for route, html in pages.items():
        for p in _candidate_paths(html):
            found.setdefault(p, set()).add(route)
    bundles = []
    for html in pages.values():
        for u in _scripts(html):
            if u not in bundles:
                bundles.append(u)
    read = 0
    for url in bundles[:max_bundles]:
        try:
            body = client.text(url)
        except YuantaAPIError as e:
            log.warning("bundle failed: %s (%s)", url, e)
            continue
        read += 1
        name = urlparse(url).path.rsplit("/", 1)[-1][:50]
        for p in _candidate_paths(body):
            found.setdefault(p, set()).add(name)
    return found, {"routes": routes, "pages": len(pages), "bundles_found": len(bundles), "bundles_read": read,
                   "bundles": bundles[:max_bundles]}


def probe(client: YuantaClient, path: str, prefixes: tuple[str, ...]) -> dict:
    """Try the same path under each usual prefix; record status and the envelope of the first answer that works.

    A 404 means "no such path", 400 "exists, wants parameters", 403 "exists, wants a token"; those codes are the whole
    point of the exercise, so they are kept as codes next to the message.
    """
    attempts = {}
    for pre in prefixes:
        url = C.BASE + pre + path
        try:
            js = client._get(url)
        except YuantaAPIError as e:
            attempts[pre or "(none)"] = {"status": e.status, "error": str(e)[:90]}
            continue
        except Exception as e:  # noqa: BLE001 - diagnostics
            attempts[pre or "(none)"] = {"status": None, "error": f"{type(e).__name__}: {e}"[:90]}
            continue
        info = {"prefix": pre}
        if isinstance(js, dict):
            info["keys"] = sorted(js)
            info["success"] = js.get("success")
            body = js.get("response", js.get("data"))
            info["sample"] = body if isinstance(body, list) else (list(body)[:12] if isinstance(body, dict) else None)
        else:
            info["type"] = type(js).__name__
        attempts[pre or "(none)"] = {"status": 200}
        return {"ok": True, "attempts": attempts, **info}
    return {"ok": False, "attempts": attempts}


DATE_HINT = re.compile(r"^(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2}T[\d:.]+)$")


def describe(value, depth: int = 0, max_keys: int = 40) -> dict:
    """Shape of one JSON value: keys, element types, sample values, and which fields look like dates or ids.

    This is the "hand me any Yuanta URL" path: paste a new endpoint, get back the envelope, the record keys, the units the
    values imply, and whether a period/filing date is finally present — instead of guessing from a screenshot.
    """
    if isinstance(value, list):
        first = value[0] if value else None
        return {"type": "list", "len": len(value),
                "item": describe(first, depth + 1, max_keys) if first is not None else None}
    if isinstance(value, dict):
        out = {}
        for k in list(value)[:max_keys]:
            v = value[k]
            if isinstance(v, (dict, list)):
                out[k] = describe(v, depth + 1, max_keys)
            else:
                sample = v if isinstance(v, (int, float, bool)) or v is None else str(v)[:60]
                hints = []
                if isinstance(v, str):
                    if DATE_HINT.match(v):
                        hints.append("date")
                    if re.fullmatch(r"-?\d+(\.\d+)?", v):
                        hints.append("numeric-string")
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    hints.append("int" if isinstance(v, int) or float(v).is_integer() else "float")
                out[k] = {"value": sample, **({"hints": hints} if hints else {})}
        return {"type": "object", "len": len(value), "keys": out}
    return {"type": type(value).__name__, "value": value if isinstance(value, (int, float, bool)) or value is None else str(value)[:60]}


def inspect_url(client: YuantaClient, url: str, params: dict, out_path: str = "") -> int:
    """GET one URL and print/record what it returns. The intake tool for a newly supplied endpoint."""
    if not url.startswith("https://"):
        url = C.BASE + ("" if url.startswith("/") else "/") + url
    if urlparse(url).netloc not in ("", urlparse(C.BASE).netloc, "ysradarapi.yuanta.com.vn"):
        print(f"refusing to call a different host: {urlparse(url).netloc}")
        return 2
    try:
        js = client._get(url, params or None)
    except YuantaAPIError as e:
        print(f"FAILED (status {e.status}): {e}")
        return 1
    body = js.get("response", js.get("data")) if isinstance(js, dict) else js
    report = {"url": url, "params": params, "envelope": describe(js), "records": describe(body)}
    print(f"GET {url} {params or ''}")
    if isinstance(js, dict):
        print(f"envelope keys: {sorted(js)}  success={js.get('success')}  error={str(js.get('error'))[:120]}")
    if isinstance(body, list):
        print(f"records: {len(body)}")
    print(json.dumps(report["records"], ensure_ascii=False, indent=1)[:6000])
    if out_path:
        write_if_changed(C.ROOT / out_path, report)
        print(f"wrote {out_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true", help="GET each candidate once per prefix and record the answer")
    ap.add_argument("--max-bundles", type=int, default=120)
    ap.add_argument("--max-routes", type=int, default=20)
    ap.add_argument("--max-probes", type=int, default=200)
    ap.add_argument("--prefixes", default=",".join(DEFAULT_PREFIXES),
                    help="comma-separated URL prefixes to try, e.g. '/api/v3,/api,/v2' (empty string = no prefix)")
    ap.add_argument("--match", default="", help="only report paths containing this substring")
    ap.add_argument("--url", default="", help="inspect one URL instead of crawling (paste a newly supplied endpoint)")
    ap.add_argument("--params", default="", help="query string for --url, e.g. 'lang=vi&level=1'")
    ap.add_argument("--out", default="", help="write the full result as JSON here")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s", stream=sys.stdout)
    prefixes = tuple(p.strip() for p in args.prefixes.split(","))

    client = YuantaClient()
    if args.url:
        params = dict(kv.split("=", 1) for kv in args.params.split("&") if "=" in kv)
        return inspect_url(client, args.url, params, args.out)
    found, meta = crawl(client, args.max_bundles, args.max_routes)
    paths = sorted(p for p in found if not args.match or args.match.lower() in p.lower())
    print(f"read {meta['pages']} pages, {meta['bundles_read']}/{meta['bundles_found']} bundles -> "
          f"{len(found)} candidate paths, {len(paths)} listed")
    result = {"generated_utc": utc_now_iso(), "base": C.BASE, "crawl": meta,
              "paths": {p: {"sources": sorted(found[p])} for p in paths}}
    if args.test:
        todo = paths[: args.max_probes] if args.max_probes else paths
        for i, p in enumerate(todo, 1):
            info = probe(client, p, prefixes)
            result["paths"][p]["probe"] = info
            log.info("%3d/%d %-80s %s", i, len(todo), p,
                     "OK " + str(info.get("prefix")) + " keys=" + str(info.get("keys")) if info["ok"]
                     else "no answer: " + str(info["attempts"])[:70])
    for p in paths:
        print(f"  {p}   <- {', '.join(sorted(found[p])[:3])}")
    if args.out:
        write_if_changed(C.ROOT / args.out, result)
        print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
