"""scripts/smoke-demo.py tears down what it started and fails a check rather than crash.

No docker here: subprocess.run, build and the probes are replaced, so this runs anywhere with pytest.
"""
import http.server
import importlib.util
import socket
import subprocess
import sys
import threading
import types
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "smoke-demo.py"


@pytest.fixture
def smoke(monkeypatch, tmp_path):
    if importlib.util.find_spec("yaml") is None:  # only build() needs it, and build() is replaced below
        monkeypatch.setitem(sys.modules, "yaml", types.ModuleType("yaml"))
    spec = importlib.util.spec_from_file_location("smoke_demo", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    work = tmp_path / "halo-smoke-x"
    monkeypatch.setattr(mod.tempfile, "mkdtemp", lambda **kw: (work.mkdir(), str(work))[1])

    def build(w):
        (w / "smoke.env").write_text("ARGUS_OPENAI_COMPAT_API_KEY=smoke-caption-key\n")
        (w / "compose.yaml").write_text("services: {}\n")
        return w / "compose.yaml"

    mod.real_build = mod.build
    monkeypatch.setattr(mod, "build", build)
    monkeypatch.setattr(mod, "call", lambda *a, **kw: (200, "", {}))
    monkeypatch.setattr(mod, "probe", lambda: None)
    monkeypatch.setattr(mod, "csp_sink", lambda compose: None)
    monkeypatch.setattr(mod.time, "sleep", lambda s: None)
    mod.calls = []
    mod.work = work
    mod.fail_on = None
    mod.fail_after_up = False  # fail only once `up` has run: the teardown, not the clearing `down` before it
    mod.ps_out = "abc123\n"

    def run(cmd, check=False, **kw):
        mod.calls.append(cmd)
        if mod.fail_on and mod.fail_on in cmd and (not mod.fail_after_up or "up" in verbs(mod)):
            if not check:
                return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
            raise subprocess.CalledProcessError(1, cmd)
        if cmd[:2] == ["docker", "inspect"] and len(cmd) <= 4:
            raise subprocess.CalledProcessError(1, cmd, stderr='"docker inspect" requires at least 1 argument.')
        out = mod.ps_out if "ps" in cmd else "[]"
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

    monkeypatch.setattr(mod.subprocess, "run", run)
    monkeypatch.setattr(mod.sys, "argv", ["smoke-demo.py"])
    return mod


def verbs(mod):
    return [c[c.index("-f") + 2] for c in mod.calls if "compose" in c]


def test_a_failed_up_still_tears_down_and_removes_the_work_dir(smoke):
    smoke.fail_on = "up"
    with pytest.raises(subprocess.CalledProcessError):
        smoke.main()
    assert "down" in verbs(smoke)
    assert not smoke.work.exists()


def test_teardown_is_down_with_volumes_not_stop(smoke):
    assert smoke.main() == 0
    down = [c for c in smoke.calls if "down" in c]
    assert down and {"-v", "--remove-orphans"} <= set(down[0])
    assert "stop" not in verbs(smoke)
    assert not smoke.work.exists(), "smoke.env left on disk"


def test_keep_leaves_the_stack_and_its_work_dir(smoke, monkeypatch):
    monkeypatch.setattr(smoke.sys, "argv", ["smoke-demo.py", "--keep"])
    assert smoke.main() == 0
    assert "stop" not in verbs(smoke)
    assert "down" not in verbs(smoke)[verbs(smoke).index("up"):], "torn down despite --keep"
    assert (smoke.work / "smoke.env").exists()


def test_a_stack_left_by_an_earlier_keep_run_is_cleared_not_reused(smoke):
    assert smoke.main() == 0
    first = verbs(smoke).index("down")
    assert first < verbs(smoke).index("up")
    cleared = [c for c in smoke.calls if "down" in c][0]
    assert {"-p", "halo-smoke", "-v", "--remove-orphans"} <= set(cleared)


def test_a_stack_that_cannot_be_cleared_is_not_reused(smoke):
    smoke.fail_on = "down"
    with pytest.raises(subprocess.CalledProcessError):
        smoke.main()
    assert "up" not in verbs(smoke)
    assert not smoke.work.exists()


def test_a_service_with_no_containers_is_a_failed_check_not_a_crash(smoke):
    smoke.ps_out = ""
    smoke.secrets(lambda *a, **kw: smoke.subprocess.run(["docker", "compose", "-f", "x", *a], **kw))
    assert "frontend is running" in smoke.failures
    assert len([f for f in smoke.failures if f.endswith("is running")]) == 9


def test_a_hung_docker_command_is_a_failed_check_not_a_hang(smoke, monkeypatch):
    def hang(cmd, timeout=None, **kw):
        assert timeout, f"no timeout on {cmd}"
        raise subprocess.TimeoutExpired(cmd, timeout)

    run = smoke.subprocess.run
    monkeypatch.setattr(smoke.subprocess, "run",
                        lambda cmd, **kw: hang(cmd, **kw) if cmd[:2] == ["docker", "inspect"] else run(cmd, **kw))
    smoke.secrets(lambda *a, **kw: smoke.subprocess.run(["docker", "compose", "-f", "x", *a], **kw))
    assert len([f for f in smoke.failures if f.endswith("can be inspected")]) == 9


def test_every_docker_command_has_a_timeout(smoke, monkeypatch):
    run, limits = smoke.subprocess.run, []
    monkeypatch.setattr(smoke.subprocess, "run",
                        lambda cmd, timeout=None, **kw: (limits.append(timeout), run(cmd, **kw))[1])
    assert smoke.main() == 0
    assert limits and all(limits)


def test_a_service_token_outside_its_service_and_caddy_fails(smoke, monkeypatch):
    run = smoke.subprocess.run
    leaked = '["ARGUS_LENS_API_TOKEN=%s"]' % smoke.TOKENS["lens"]

    def inspect(cmd, **kw):
        if cmd[:2] == ["docker", "inspect"]:
            return subprocess.CompletedProcess(cmd, 0, stdout=leaked, stderr="")
        return run(cmd, **kw)

    monkeypatch.setattr(smoke.subprocess, "run", inspect)
    smoke.secrets(lambda *a, **kw: smoke.subprocess.run(["docker", "compose", "-f", "x", *a], **kw))
    flagged = sorted(f.split()[0] for f in smoke.failures if f.endswith("lens's token"))
    assert flagged == ["atlas", "csp-reports", "curator", "forge", "frontend", "proof", "quarry"]


def test_a_failed_teardown_does_not_mask_the_result(smoke, capsys):
    smoke.fail_on, smoke.fail_after_up = "down", True
    assert smoke.main() == 0
    assert "teardown failed" in capsys.readouterr().out
    assert not smoke.work.exists()


def test_smoke_env_is_private(smoke, tmp_path):
    yaml = pytest.importorskip("yaml")
    if not hasattr(yaml, "safe_load"):
        pytest.skip("PyYAML is required")
    smoke.real_build(tmp_path)
    assert (tmp_path / "smoke.env").stat().st_mode & 0o077 == 0


def _record_connections(smoke, monkeypatch):
    opened = []
    monkeypatch.setattr(smoke.http.client, "HTTPConnection", lambda *a, **kw: opened.append(("http", a)))
    monkeypatch.setattr(smoke.http.client, "HTTPSConnection", lambda *a, **kw: opened.append(("https", a)))
    return opened


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://127.0.0.1/x", "data:,x", "http:///etc/passwd"])
def test_fetch_refuses_a_non_http_url(smoke, monkeypatch, url):
    opened = _record_connections(smoke, monkeypatch)
    with pytest.raises(ValueError):
        smoke.fetch(url, "GET", {}, None)
    assert not opened


def test_fetch_refuses_https_without_opening_a_connection(smoke, monkeypatch):
    opened = _record_connections(smoke, monkeypatch)
    with pytest.raises(ValueError, match="https://127.0.0.1/"):
        smoke.fetch("https://127.0.0.1/", "GET", {}, None)
    assert opened == []


def test_expect_compares_a_tuple_as_one_value(smoke):
    smoke.expect("pair", (1, 2), (1, 2))
    smoke.expect("element", 1, (1, 2))
    assert smoke.failures == ["element"]


def test_expect_one_of_accepts_either_alternative(smoke):
    smoke.expect("ok", 403, smoke.OneOf((400, 403)))
    smoke.expect("no", 500, smoke.OneOf((400, 403)))
    assert smoke.failures == ["no"]


@pytest.fixture
def server():
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(("GET", self.path, self.headers.get("Host"), None))
            if self.path == "/moved":
                self.send_response(302)
                self.send_header("Location", "/elsewhere")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("X-Probe", "yes")
            self.end_headers()
            self.wfile.write(b"hello")

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            seen.append(("POST", self.path, self.headers.get("Host"), body))
            self.send_response(403)
            self.end_headers()
            self.wfile.write(b"no")

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", seen
    srv.shutdown()
    srv.server_close()


def test_fetch_returns_status_body_and_headers(smoke, server):
    base, seen = server
    code, text, headers = smoke.fetch(base + "/api/lens//x/../y?path=/etc", "GET", {"Host": "argus.example.test"}, None)
    assert (code, text, headers.get("X-Probe")) == (200, "hello", "yes")
    assert seen == [("GET", "/api/lens//x/../y?path=/etc", "argus.example.test", None)], "path or Host rewritten"


def test_fetch_reports_a_refusal_and_does_not_follow_a_redirect(smoke, server):
    base, seen = server
    assert smoke.fetch(base + "/run", "POST", {}, b"{}")[:2] == (403, "no")
    assert smoke.fetch(base + "/moved", "GET", {}, None)[0] == 302
    assert [s[1] for s in seen] == ["/run", "/moved"]


def test_fetch_turns_a_bad_status_line_into_a_failed_check(smoke, monkeypatch):
    def boom(self, *args, **kwargs):
        raise smoke.http.client.BadStatusLine("bad")

    monkeypatch.setattr(smoke.http.client.HTTPConnection, "request", boom)
    code, text, headers = smoke.fetch("http://127.0.0.1:9/", "GET", {}, None)
    assert code == 0 and headers == {} and "bad" in text


def test_fetch_reports_a_closed_port_as_zero(smoke, server):
    base, _ = server
    port = int(base.rsplit(":", 1)[1])
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        free = s.getsockname()[1]
    assert free != port
    assert smoke.fetch(f"http://127.0.0.1:{free}/", "GET", {}, None)[0] == 0
