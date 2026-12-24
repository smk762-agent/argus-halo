"""stack/demo/csp-reports/csp_sink.py: what it accepts, what it keeps, and what it never keeps (#35)."""
import http.client
import importlib.util
import io
import json
import socket
import threading
import time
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
    sink.Handler.hits = {}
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
    assert sink.strip_url("//user:secret@demo.test/a/b?q=1#f") == "demo.test/a/b"
    assert sink.strip_url("user:pass@demo.test/a") == "demo.test/a"
    assert "secret" not in sink.strip_url("//user:secret@demo.test/a")
    assert sink.strip_url("localhost:8080/app") == "localhost:8080/app"
    assert sink.strip_url("example.com:443") == "example.com:443"


def test_schemeless_url_with_url_in_query_strips_userinfo_and_query():
    # Way in: a scheme-less blocked-uri/document-uri whose query contains "://".
    # Matching "://" anywhere skipped the "//" prefix and let urlsplit treat
    # "user" or "localhost" as the scheme.
    got = sink.strip_url("user:secret@host/app?next=https://x")
    assert got == "host/app"
    assert "secret" not in got
    assert sink.strip_url("localhost:8080/app?r=http://y") == "localhost:8080/app"
    assert sink.strip_url("//user:secret@host/app?next=https://x") == "host/app"


def test_an_unparsable_url_keeps_no_userinfo():
    for value in ("user:secret@", ":secret@/path", "user:secret@host.test:port/a", "user:se?cret@host.test"):
        assert sink.strip_url(value) == "(unparsable)", value
    assert sink.strip_url("/_next/a.js?v=1") == "/_next/a.js"  # no host, and nothing to hide


def test_an_ipv6_host_keeps_its_brackets():
    assert sink.strip_url("https://[2001:db8::1]:8443/x?q") == "https://[2001:db8::1]:8443/x"
    assert sink.strip_url("https://u:p@[2001:db8::1]/x") == "https://[2001:db8::1]/x"
    assert sink.strip_url("//[2001:db8::1]:8443/x") == "[2001:db8::1]:8443/x"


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


def test_a_csp_report_batch_is_not_wrapped_into_one_list():
    # Way in: POST body that is a JSON array with Content-Type application/csp-report.
    # parse() used to wrap every legacy body in another list, so normalise saw a list and dropped the batch.
    one = {"csp-report": {"document-uri": "https://demo.test/a", "blocked-uri": "inline",
                          "violated-directive": "script-src", "disposition": "enforce"}}
    two = {"csp-report": {"document-uri": "https://demo.test/b", "blocked-uri": "eval",
                          "violated-directive": "script-src", "disposition": "enforce"}}
    rows = sink.parse(json.dumps([one, two]), "application/csp-report", CHROME)
    assert [r["blocked"] for r in rows] == ["inline", "eval"]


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


def test_samples_follow_the_same_filters_as_the_counts(server):
    # Way in: two reports that share directive, sink and blocked but differ in
    # disposition and document. summary() used to attach every sample to the group.
    srv, db = server
    enforce = tt_report(disposition="enforce", sample="Element innerHTML|kept")
    report_only = tt_report(disposition="report", sample="Element innerHTML|report-only")
    foreign = tt_report(disposition="enforce", sample="Element innerHTML|foreign",
                        documentURL="https://elsewhere.test/x")
    assert post(srv, json.dumps([enforce, report_only, foreign]))[0] == 204
    got = summarise(db, 'origin="https://demo.test"')
    groups = {(v["disposition"], v["blocked"]): v for v in got["violations"]}
    kept = [s["sample"] for s in groups[("enforce", "trusted-types-sink")]["samples"]]
    assert kept == ["Element innerHTML|kept"]
    assert [s["sample"] for s in groups[("report", "trusted-types-sink")]["samples"]] == [
        "Element innerHTML|report-only"]


@pytest.mark.parametrize("noisy", [
    {"documentURL": "https://elsewhere.test/x"},
    {"sourceFile": "chrome-extension://abc/x.js"},
])
def test_filtered_reports_do_not_use_up_the_sample_slots(server, noisy):
    # Way in: a POST whose first SAMPLES_PER_KEY reports are ones summary() drops.
    srv, db = server
    noise = [tt_report(sample=f"Element innerHTML|noise {i}", **noisy) for i in range(sink.SAMPLES_PER_KEY)]
    assert post(srv, json.dumps([*noise, tt_report(sample="Element innerHTML|real")]))[0] == 204
    (group,) = summarise(db, 'origin="https://demo.test"')["violations"]
    assert [s["sample"] for s in group["samples"]] == ["Element innerHTML|real"]


@pytest.mark.parametrize("line", ["Infinity", "-Infinity", "NaN", "1e999"])
def test_a_non_finite_line_number_does_not_drop_the_batch(server, line):
    # json.loads reads these as floats that int() refuses.
    srv, db = server
    body = json.dumps([tt_report(lineNumber="LINE"), tt_report()]).replace('"LINE"', line)
    assert post(srv, body)[0] == 204
    assert summarise(db)["total"] == 2


def test_a_stalled_post_body_does_not_pin_the_handler(server):
    # Way in: POST with Content-Length and no body. do_POST used to block in rfile.read forever.
    srv, _ = server
    started = time.monotonic()
    sock = socket.create_connection(srv.server_address, timeout=8)
    try:
        sock.sendall(
            b"POST / HTTP/1.1\r\nHost: t\r\nContent-Type: application/reports+json\r\n"
            b"Content-Length: 20\r\nConnection: close\r\n\r\n")
        sock.settimeout(8)
        try:
            sock.recv(64)
        except (TimeoutError, OSError):
            pass
    finally:
        sock.close()
    assert time.monotonic() - started < 7


def test_a_client_past_the_sink_limit_is_refused(server):
    srv, _ = server
    body = json.dumps([tt_report()])
    for _ in range(sink.RATE_MAX):
        assert post(srv, body)[0] == 204
    assert post(srv, body, headers={"CF-Connecting-IP": "203.0.113.9"})[0] == 204
    assert post(srv, body)[0] == 429


def test_summary_closes_its_connection(tmp_path, monkeypatch):
    store = sink.Store(str(tmp_path / "db"))
    store.add([sink.normalise(tt_report(), "")])
    closed = []
    real = sink.sqlite3.connect

    class Tracking:
        def __init__(self, db):
            self._db = db

        def close(self):
            closed.append(True)
            self._db.close()

        def __getattr__(self, name):
            return getattr(self._db, name)

    monkeypatch.setattr(sink.sqlite3, "connect", lambda *a, **k: Tracking(real(*a, **k)))
    summarise(tmp_path / "db")
    assert closed == [True]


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


def test_a_sample_keeps_no_query_string_or_fragment():
    row = sink.normalise(tt_report(sample="Element innerHTML|<a href='/x?token=abc#frag'>"), "")
    assert row["sample"] == "Element innerHTML|<a href='/x'>"
    assert row["sink"] == "Element innerHTML"


def test_expired_clients_do_not_fill_the_rate_table():
    handler = sink.Handler.__new__(sink.Handler)
    handler.hits = {f"10.0.{i // 256}.{i % 256}": [float("-inf")] for i in range(4097)}
    handler.client_ip = lambda: "192.0.2.1"
    assert handler.over_rate() is False
    assert list(handler.hits) == ["192.0.2.1"]
