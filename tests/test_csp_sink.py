"""stack/demo/csp-reports/csp_sink.py: what it accepts, what it keeps, and what it never keeps (#35)."""
import http.client
import importlib.util
import io
import json
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "stack/demo/csp-reports/csp_sink.py"
spec = importlib.util.spec_from_file_location("csp_sink", SCRIPT)
sink = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sink)

CHROME = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/131.0.6778.85 Safari/537.36")


def tt_report(**body):
    base = {"documentURL": "https://demo.test/curator?user=alice#top", "blockedURL": "trusted-types-sink",
            "effectiveDirective": "require-trusted-types-for", "disposition": "report",
            "sample": "Element innerHTML|<b>alice</b>", "sourceFile": "https://demo.test/_next/a.js?v=1",
            "lineNumber": 12}
    return {"type": "csp-violation", "url": base["documentURL"], "user_agent": CHROME, "body": base | body}


@pytest.fixture
def server(tmp_path):
    sink.Handler.store = sink.Store(str(tmp_path / "db.sqlite3"))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), sink.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv, tmp_path / "db.sqlite3"
    srv.shutdown()
    srv.server_close()


def post(srv, body, ctype="application/reports+json", path="/", method="POST", headers=None):
    conn = http.client.HTTPConnection(*srv.server_address, timeout=5)
    conn.request(method, path, body=body, headers={"Content-Type": ctype, **(headers or {})})
    r = conn.getresponse()
    out = r.status, r.read()
    conn.close()
    return out


def summarise(db, *argv):
    out = io.StringIO()
    args = sink.argparse.Namespace(db=str(db), days=14, origin="", min_count=1, min_version=None,
                                   include_noise=False, json=True)
    for k, v in (a.split("=", 1) for a in argv):
        setattr(args, k, json.loads(v))
    return sink.summary(args, out=out)


def test_urls_keep_origin_and_path_only():
    assert sink.strip_url("https://u:p@demo.test:8443/a/b?q=1#f") == "https://demo.test:8443/a/b"
    assert sink.strip_url("inline") == "inline"
    assert sink.strip_url("data:text/html;base64,PHNjcmlwdD4=") == "data"
    assert sink.strip_url("chrome-extension://abc/x.js?y") == "chrome-extension://abc"
    assert sink.strip_url("") == ""


def test_browser_is_family_and_major_only():
    assert sink.browser(CHROME) == "Chrome 131"
    assert sink.browser(CHROME + " Edg/131.0.2903.51") == "Edge 131"
    assert sink.browser("Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0") == "Firefox 133"
    assert sink.browser("Mozilla/5.0 (Macintosh) AppleWebKit/605.1.15 Version/18.1 Safari/605.1.15") == "Safari 18"
    assert sink.browser("curl/8") == "other"
    assert sink.browser(None) == "unknown"


def test_a_trusted_types_report_keeps_the_sink_and_drops_pii():
    row = sink.normalise(tt_report(), CHROME)
    assert row["sink"] == "Element innerHTML"
    assert row["document"] == "https://demo.test/curator"
    assert row["source"] == "https://demo.test/_next/a.js"
    assert row["location"] == "https://demo.test/_next/a.js:12"
    assert row["browser"] == "Chrome 131"
    assert "user=" not in json.dumps(row) and "537.36" not in json.dumps(row)


def test_a_policy_report_names_the_policy():
    row = sink.normalise(tt_report(blockedURL="trusted-types-policy", effectiveDirective="trusted-types",
                                   sample="dompurify"), None)
    assert row["sink"] == "policy dompurify"


def test_the_legacy_format_is_accepted():
    rows = sink.parse(json.dumps({"csp-report": {
        "document-uri": "https://demo.test/x?y", "blocked-uri": "https://cdn.test/s.js?t",
        "violated-directive": "script-src-elem 'self'", "disposition": "enforce"}}),
        "application/csp-report", CHROME)
    assert rows[0]["directive"] == "script-src-elem"
    assert rows[0]["blocked"] == "https://cdn.test/s.js"
    assert rows[0]["browser"] == "Chrome 131"


def test_other_report_types_are_ignored():
    assert sink.parse(json.dumps([{"type": "deprecation", "body": {}}]), "application/reports+json", "") == []


def test_post_answers_204_with_nothing_echoed_and_counts(server):
    srv, db = server
    assert post(srv, json.dumps([tt_report(), tt_report()])) == (204, b"")
    got = summarise(db)
    assert got["total"] == 2
    assert got["violations"][0]["sink"] == "Element innerHTML"
    assert got["violations"][0]["samples"] == [{"sample": "Element innerHTML|<b>alice</b>",
                                                "location": "https://demo.test/_next/a.js:12"}]


@pytest.mark.parametrize(("kwargs", "want"), [
    ({"method": "GET"}, 405), ({"method": "PUT"}, 405), ({"method": "OPTIONS"}, 405),
    ({"path": "/other"}, 404), ({"ctype": "text/plain"}, 415),
])
def test_everything_but_a_report_post_is_refused(server, kwargs, want):
    body = None if kwargs.get("method") == "GET" else b"[]"
    assert post(server[0], body, **kwargs)[0] == want


def test_bad_and_oversized_bodies_are_refused(server):
    srv, _ = server
    assert post(srv, b"{not json")[0] == 400
    assert post(srv, b"[" * 100_000)[0] == 413
    assert post(srv, b"[" * 50_000)[0] == 400  # deep nesting under the cap: a refusal, not a crash


def test_unique_junk_cannot_grow_the_store(tmp_path, monkeypatch):
    monkeypatch.setattr(sink, "MAX_KEYS_PER_DAY", 3)
    store = sink.Store(str(tmp_path / "db"))
    store.add([sink.normalise(tt_report(blockedURL=f"https://x.test/{i}"), "") for i in range(10)])
    (keys,) = store.db.execute("SELECT count(*) FROM counts").fetchone()
    (total,) = store.db.execute("SELECT sum(n) FROM counts").fetchone()
    assert (keys, total) == (4, 10)  # three real keys and the overflow row


def test_noise_is_filtered_unless_asked_for(server):
    srv, db = server
    ext = tt_report(blockedURL="moz-extension://abc/x.js", effectiveDirective="script-src-elem")
    foreign = tt_report(documentURL="https://elsewhere.test/")
    old = dict(tt_report(), user_agent=CHROME.replace("Chrome/131", "Chrome/99"))
    post(srv, json.dumps([tt_report(), ext, foreign, old]))
    got = summarise(db, 'origin="https://demo.test"', 'min_version=["Chrome=120"]')
    assert got["total"] == 1
    assert got["filtered"] == {"extension": 1, "foreign": 1, "old browser": 1}
    assert summarise(db, "include_noise=true")["total"] == 4
    assert summarise(db, "min_count=5")["total"] == 0
