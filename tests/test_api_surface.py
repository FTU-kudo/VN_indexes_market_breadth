# tests/test_api_surface.py
"""The API-surface mapper: path extraction, status classification, schema description, and the one-URL intake."""
import pytest

from backend import api_surface as A
from backend import config as C
from backend.yuanta_api import YuantaAPIError, YuantaClient, challenge_redirect

HTML = '''<a href="/price-board">s</a><a href="/market/news">n</a>
<script src="/_next/static/chunks/a.js"></script>
<script>fetch("/api/v3/market_data/price_board/stock/list_stock_info", {})</script>
<script>const p = "/ysw/api/v3/sector/valuation"; const q = `/api/v3/x/${id}`;</script>
<script>var img = "/static/img/logo.png"; var css="/_next/static/chunks/a.css";</script>'''


def test_extracts_api_paths_and_skips_templates_and_assets():
    paths = A._candidate_paths(HTML)
    assert "/api/v3/market_data/price_board/stock/list_stock_info" in paths
    assert "/ysw/api/v3/sector/valuation" in paths
    assert not any("${" in p for p in paths)                 # template literal: the path is not literal
    assert not any(p.endswith((".png", ".css", ".js")) for p in paths)


def test_extracts_routes_but_not_assets():
    routes = A._routes(HTML)
    assert "/price-board" in routes and "/market/news" in routes
    assert not any(r.startswith(("/_next", "/static")) for r in routes)


class FakeResp:
    def __init__(self, js=None, status=200, text=""):
        self._js, self.status_code, self.reason, self.text, self.url = js, status, "Reason", text, "u"

    def json(self):
        if self._js is None:
            raise ValueError("no json")
        return self._js


class FakeSession:
    """Answers by URL suffix so a probe can be exercised without a network."""

    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        for suffix, answer in self.answers.items():
            if url.endswith(suffix):
                return FakeResp(*answer) if isinstance(answer, tuple) else FakeResp(answer)
        return FakeResp(None, 404, '{"detail":"Not Found"}')


def test_probe_distinguishes_missing_from_gated_endpoints():
    s = FakeSession({
        "/ysw/api/v3/sector/info": ({"success": True, "data": [{"SectorCode": "x", "PE": 1.0}]}, 200, ""),
        "/ysw/api/v3/screener/query": (None, 403, '{"success":false}'),
        "/ysw/api/v3/sector/growth": (None, 400, '{"success":false}'),
    })
    c = YuantaClient(session=s)
    ok = A.probe(c, "/sector/info", ("/ysw/api/v3", "/api/v3"))
    assert ok["ok"] and ok["prefix"] == "/ysw/api/v3" and ok["keys"] == ["data", "success"]
    gated = A.probe(c, "/screener/query", ("/ysw/api/v3", "/api/v3"))
    assert not gated["ok"] and gated["attempts"]["/ysw/api/v3"]["status"] == 403
    assert gated["attempts"]["/api/v3"]["status"] == 404       # same name, different base
    assert A.probe(c, "/sector/growth", ("/ysw/api/v3",))["attempts"]["/ysw/api/v3"]["status"] == 400


def test_error_carries_the_http_status():
    c = YuantaClient(session=FakeSession({}))
    with pytest.raises(YuantaAPIError) as e:
        c._get(C.BASE + "/api/v3/nope")
    assert e.value.status == 404
    # the statements host move was exactly this: a dead host, not a 404
    assert challenge_redirect("x jskey=1 window.location.href='https://ysradar.yuanta.com.vn/a?jskey=1'") is not None


def test_describe_marks_dates_ids_and_numeric_strings():
    d = A.describe({"success": True, "data": [{"SectorCode": "tai_chinh_l1", "PE": 14.6, "CloseDate": "2026-12-10",
                                               "TradingValue": "3245000000000"}]})
    item = d["keys"]["data"]["item"]["keys"]
    assert item["CloseDate"]["hints"] == ["date"]
    assert item["TradingValue"]["hints"] == ["numeric-string"]
    assert item["PE"]["hints"] == ["float"]
    assert A.describe([1, 2, 3]) == {"type": "list", "len": 3,
                                     "item": {"type": "int", "value": 1}}


def test_inspect_url_refuses_foreign_hosts_and_reports_shape(capsys, tmp_path):
    c = YuantaClient(session=FakeSession({"/ysw/api/v3/sector/valuation": ({"success": True, "data": [{"PE": 3.2}]}, 200, "")}))
    assert A.inspect_url(c, "https://evil.example.com/api", {}) == 2
    assert "refusing" in capsys.readouterr().out
    code = A.inspect_url(c, "/ysw/api/v3/sector/valuation", {"lang": "vi"}, str(tmp_path / "x.json"))
    assert code == 0
    assert (tmp_path / "x.json").exists() and "PE" in (tmp_path / "x.json").read_text()
