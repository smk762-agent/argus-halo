#!/usr/bin/env python3
"""Boot the demo tier from its real compose file and prove what it refuses.

    python3 scripts/smoke-demo.py            # boot, probe, tear down
    python3 scripts/smoke-demo.py --keep     # leave it running on :18080

Caddy passes each /api/<service>/* namespace through, so a service's own gating
is the public boundary, and moving an image pin can widen it with no diff here.
This is the check for that: same compose file, same Caddyfile, same read-only
mounts and pins as the host, with three local substitutions (data paths, the
published port, plain HTTP instead of ACME). Each refusal is probed at the edge
and, where a service has its own switch, again behind the edge, so one lock
failing is visible even while the other holds.

Routes that remove things are not called, because a regression would make the
probe itself destructive. scripts/check-cloud-init.sh asserts their edge refusal
statically instead.

Needs docker (with compose) and python3 + pyyaml.
"""
import http.client
import json
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
HOST = "argus.example.test"
EDGE = 18080
DIRECT = {"lens": 8100, "curator": 8101, "quarry": 8102, "forge": 8103, "proof": 8104, "atlas": 8105}
ENV = {
    "DOMAIN": HOST,
    "ARGUS_BACKEND": "openai-compat",
    "ARGUS_OPENAI_COMPAT_BASE_URL": "http://127.0.0.1:9/v1",
    "ARGUS_OPENAI_COMPAT_MODEL": "placeholder",
    "ARGUS_OPENAI_COMPAT_API_KEY": "smoke-caption-key",
    "ARGUS_CURATOR_SCAN_ROOT": "/srv/argus/samples",
    "ARGUS_CURATOR_EXPORT_ROOT": "",
    "QUARRY_HOME": "/srv/argus/quarry",
    "ARGUS_FORGE_EXPORT_ROOT": "/srv/argus/exports",
    "PROOF_HOME": "/srv/argus/proof",
    "ARGUS_PROOF_REPORTS_DIR": "/srv/argus/proof/reports",
    "ARGUS_PROOF_EXPORTS_DIR": "/srv/argus/proof/exports",
    "ARGUS_PROOF_RUNS_DIR": "/srv/argus/proof/runs",
}
# Service tokens (docs/adr/0011): Caddy adds each to its service's route, so the
# edge probes send none. Direct probes send it, as Caddy would, so that what they
# test is the service's own switch and not the token check in front of it.
TOKENS = {svc: f"smoke-{svc}-token" for svc in ("lens", "curator", "forge")}
ENV.update({f"ARGUS_{svc.upper()}_API_TOKEN": tok for svc, tok in TOKENS.items()})
INSPECT_TIMEOUT = 60
COMPOSE_TIMEOUT = 1800  # `up` pulls about 14 GB of images on a cold host
failures = []


def build(work: Path) -> Path:
    doc = yaml.safe_load((REPO / "stack/demo/compose.yaml").read_text())
    del doc["name"]
    services = doc["services"]
    del services["node-exporter"]  # host networking; nothing to prove here
    for name, svc in services.items():
        svc["restart"] = "no"
        svc["volumes"] = [
            v.replace("/srv/argus/", f"{work}/srv/", 1) if v.startswith("/srv/argus/")
            else v.replace("/opt/argus/", f"{work}/", 1)
            for v in svc.get("volumes", [])
        ]
        if name in DIRECT:
            svc["ports"] = [f"127.0.0.1:1{DIRECT[name]}:{DIRECT[name]}"]
    services["caddy"]["ports"] = [f"127.0.0.1:{EDGE}:80"]
    shutil.copy(REPO / "stack/demo/csp-reports/csp_sink.py", work / "csp_sink.py")  # apply.sh's install
    caddyfile = (REPO / "stack/demo/Caddyfile").read_text()
    assert "\n{$DOMAIN} {" in caddyfile
    (work / "Caddyfile").write_text(caddyfile.replace("\n{$DOMAIN} {", "\nhttp://{$DOMAIN} {"))
    for d in ("samples", "quarry", "exports", "proof/reports", "proof/exports", "proof/runs", "atlas", "dem"):
        (work / "srv" / d).mkdir(parents=True)
    for p in (work, *work.rglob("*")):
        p.chmod(0o755 if p.is_dir() else 0o644)
    (work / "compose.yaml").write_text(yaml.safe_dump(doc))
    env = work / "smoke.env"  # compose reads it; no container mounts it, so only we need to
    env.touch(mode=0o600)
    env.write_text("".join(f"{k}={v}\n" for k, v in ENV.items()))
    return work / "compose.yaml"


def call(method, path, body=None, direct=None, origin=f"http://{HOST}", token=True, auth=None):
    base = f"http://127.0.0.1:1{DIRECT[direct]}" if direct else f"http://127.0.0.1:{EDGE}"
    headers = {"Host": HOST, "Content-Type": "application/json"}
    if direct in TOKENS and token:
        headers["Authorization"] = f"Bearer {TOKENS[direct]}"
    if auth:  # what a visitor sends; at the edge Caddy must replace it
        headers["Authorization"] = auth
    if origin:
        headers["Origin"] = origin
    return fetch(base + path, method, headers, None if method == "GET" else json.dumps(body or {}).encode())


def fetch(url, method, headers, data):
    # http.client speaks only HTTP, so no file:, ftp: or data: handler is
    # reachable from here (urllib.request.urlopen would open any of them).
    # Every probe is plain HTTP to 127.0.0.1, and a redirect is returned as-is
    # rather than followed, so a refusal can't hide behind one.
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "http" or not parts.hostname:
        raise ValueError(f"refusing a non-http URL: {url!r}")
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    conn = http.client.HTTPConnection(parts.hostname, parts.port or 80, timeout=30)
    try:
        conn.request(method, path, body=data, headers=headers)
        r = conn.getresponse()
        return r.status, r.read().decode(errors="replace"), r.headers
    except (OSError, http.client.HTTPException) as e:
        # BadStatusLine and IncompleteRead are not OSErrors. Callers expect a
        # failed check, not a crash, when the other end speaks badly.
        return 0, str(e), {}
    finally:
        conn.close()


class OneOf(tuple):
    """Allowed alternatives. A plain tuple is one expected value."""


def expect(label, got, want, detail=""):
    # A tuple is one expected value. Membership would reject a correct
    # (1, 2) because a tuple is not an element of itself, and accept 1
    # when the expected value was the pair. OneOf is the set of alternatives.
    ok = got in want if isinstance(want, OneOf) else got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f": got {got!r}, want {want!r} {detail[:200]}"))
    if not ok:
        failures.append(label)


def refused(method, path, want, body=None, direct=None, contains=None):
    code, text, _ = call(method, path, body, direct)
    label = f"{method} {path}" + (f" (behind the edge, {direct})" if direct else "")
    expect(f"{label} -> {want}", code, want, text)
    if contains and code == want:
        expect(f"{label} says {contains!r}", contains in text, True, text)


def health(svc):
    code, text, _ = call("GET", f"/api/{svc}/health")
    try:
        return code, json.loads(text)
    except ValueError:
        return code, {}


def probe():
    print("routing")
    code, page, headers = call("GET", "/")
    expect("frontend serves through Caddy", code, 200)
    expect("frontend sends its CSP", "script-src" in (headers.get("Content-Security-Policy") or ""), True)
    for svc in DIRECT:
        # The browser's config is rendered into the page; a stale variable name
        # would silently leave it on the localhost default.
        expect(f"page points {svc} at /api/{svc}", f"/api/{svc}" in page, True)
        expect(f"/api/{svc}/health answers", health(svc)[0], 200)

    print("declared posture")
    expect("proof read_only", health("proof")[1].get("read_only"), True)
    expect("forge training disabled", health("forge")[1].get("training"), "disabled")
    expect("quarry fetch off", health("quarry")[1].get("fetch_allowed"), False)
    expect("lens read_only", health("lens")[1].get("read_only"), True)
    expect("lens backends pinned", health("lens")[1].get("allowed_backends"), ["openai-compat"])
    expect("curator export root unset", health("curator")[1].get("export_root", "missing"), None)
    expect("curator move off", health("curator")[1].get("allow_move"), False)
    expect("curator delete off", health("curator")[1].get("delete_any"), False)
    expect("atlas read_only", health("atlas")[1].get("read_only"), True)
    expect("atlas delete off", health("atlas")[1].get("delete_allowed"), False)

    print("refused at the edge")
    for path in ("/api/lens/v1/chat/completions", "/api/lens/immich/pull", "/api/lens/caption/folder",
                 "/api/lens/caption/folder/", "/api/lens/caption/url", "/api/lens/caption/url/",
                 "/api/LENS/v1/chat/completions", "/api/lens//v1/chat/completions",
                 "/api/lens/x/../v1/chat/completions", "/api/lens/%761/chat/completions",
                 "/api/quarry/archives/pd12m/fetch", "/api/quarry/archives/pd12m/fetch/",
                 "/api/forge/run", "/api/forge/run/",
                 "/api/proof/run/stream", "/api/proof/score", "/api/proof/score/",
                 "/api/atlas/osm", "/api/atlas/osm/", "/api/atlas/bake/stream",
                 "/api/atlas/controls", "/api/atlas/controls/", "/api/atlas/controls/x",
                 "/api/atlas/tiles", "/api/atlas/tiles/", "/api/atlas/tiles/x", "/api/atlas/osm/x"):
        refused("POST", path, 403, contains="not available on the public demo")
    for path in ("/api/lens/admin/unload", "/api/curator/scan/x/admin", "/api/proof/jobs/ADMIN/x",
                 "/api/quarry/a/b/%61dmin"):
        refused("POST", path, 404, contains="admin endpoints are not exposed")

    print("refused by the service itself")
    refused("POST", "/run", 403, direct="forge")
    for method, path in (("POST", "/run/stream"), ("POST", "/score"), ("PUT", "/report/x"),
                         ("POST", "/report/x/hitl"), ("POST", "/report/x/refine")):
        refused(method, path, 403, direct="proof")
    refused("POST", "/osm", 403, direct="atlas")
    refused("POST", "/bake/stream", 403, direct="atlas")
    refused("POST", "/archives/pd12m/fetch", 403, {"archive": "pd12m", "subject": "x"}, direct="quarry")

    print("curator containment")
    for d in ("/etc", "/", "../../etc", "/srv/argus/samples/../../etc"):
        refused("POST", "/api/curator/scan/folder", 400, {"folder": d}, contains="escapes the mount root")
        for route in (f"folders?path={d}", f"thumb?path={d}/hostname", f"image?path={d}/hostname"):
            refused("GET", f"/api/curator/{route}", 400, contains="escapes the mount root")
    code, text, _ = call("POST", "/api/curator/scan/folder", {"folder": "/srv/argus/samples"})
    expect("a scan inside the root works", code, 200, text)
    if code == 200:
        scan = json.loads(text)["scan_id"]
        for dest in ("/tmp/out", "out", "../../tmp/out"):  # noqa: S108 -- a dest curator must refuse, never written
            refused("POST", "/api/curator/export", 400, {"scan_id": scan, "dest": dest})
        refused("POST", "/api/curator/export", OneOf((400, 403)), {"scan_id": scan, "dest": "out", "mode": "move"})

    print("service tokens")
    # A write through the edge carries Caddy's token, even when the visitor sends
    # an Authorization of their own: header_up replaces it. Anything but 401/503
    # means the service's token check passed and the body was judged on its merits.
    for svc, path, body in (("lens", "/caption", {}), ("curator", "/scan/folder", {"folder": "/srv/argus/samples"}),
                            ("forge", "/config", {})):
        # A pin from before the token release reports nothing and checks nothing.
        required = health(svc)[1].get("api_token_required")
        if required is None:
            print(f"  skip {svc}: this pin predates service tokens")
            continue
        expect(f"{svc} requires its token", required, True)
        code, text, _ = call("POST", path, direct=svc, token=False)
        expect(f"POST {path} without the token -> 401 (behind the edge, {svc})", code, 401, text)
        code, text, _ = call("POST", f"/api/{svc}{path}", body, auth="Bearer visitor-guess")
        expect(f"POST /api/{svc}{path} with a visitor's own token passes {svc}'s token check",
               code not in (0, 401, 503), True, f"{code} {text}")
        # A same-origin write that the token check accepted can still be 403
        # from the DNS-rebinding guard when TRUSTED_HOSTS omits $DOMAIN. That
        # 403 is not 401/503, so the check above would miss it.
        expect(f"POST /api/{svc}{path} is not refused as cross-site",
               "cross-site" not in text, True, f"{code} {text}")

    print("cross-site writes")
    for svc, path, body in (("curator", "/api/curator/scan/folder", {"folder": "/srv/argus/samples"}),
                            ("lens", "/api/lens/caption", {}),
                            ("forge", "/api/forge/config", {})):
        code, text, _ = call("POST", path, body, origin="https://evil.example")
        expect(f"{svc} refuses a foreign Origin", code, 403, text)


CSP_BATCH = [{
    "type": "csp-violation", "age": 10, "url": f"https://{HOST}/curator?visitor=private#frag",
    "user_agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.6778.85 Safari/537.36",
    "body": {"documentURL": f"https://{HOST}/curator?visitor=private#frag", "blockedURL": "trusted-types-sink",
             "effectiveDirective": "require-trusted-types-for", "disposition": "report",
             "sample": "Element innerHTML|<b>x</b>", "sourceFile": f"https://{HOST}/_next/app.js?v=private",
             "lineNumber": 7, "columnNumber": 3},
}, {
    "type": "csp-violation", "age": 10, "url": f"https://{HOST}/",
    "user_agent": "Mozilla/5.0 Firefox/115.0",
    "body": {"documentURL": f"https://{HOST}/", "blockedURL": "chrome-extension://abcdef/inject.js?private",
             "effectiveDirective": "script-src-elem", "disposition": "report"},
}]


def csp_sink(compose):
    # The report sink (#35): POST in, 204 out, nothing echoed; every other method
    # refused at the edge; and what it keeps holds no query string, fragment or
    # full user agent. Its read side is a command on the host, not a route.
    print("csp report sink")
    url = f"http://127.0.0.1:{EDGE}/api/csp-reports/"
    headers = {"Host": HOST, "Content-Type": "application/reports+json", "X-Forwarded-For": "203.0.113.9"}
    body = json.dumps(CSP_BATCH).encode()
    for _ in range(10):  # the container may still be binding
        code, text, _ = fetch(url, "POST", headers, body)
        if code != 502:
            break
        time.sleep(1)
    expect("POST /api/csp-reports/ -> 204", code, 204, text)
    expect("the sink echoes nothing", text, "")
    code, text, _ = fetch(url, "GET", {"Host": HOST}, None)
    expect("GET /api/csp-reports/ -> 405 at the edge", code, 405, text)
    code, _, _ = fetch(url, "POST", headers, b"[" + b" " * 100_000 + b"]")
    expect("an oversized report body -> 413", code, 413)
    code, _, _ = fetch(url, "POST", dict(headers, **{"Content-Type": "text/plain"}), body)
    expect("a non-report content type -> 415", code, 415)
    out = compose("exec", "-T", "csp-reports", "python", "-I", "/app/csp_sink.py", "summary",
                  "--json", "--include-noise", capture_output=True, text=True, check=False)
    expect("summary runs on the host", out.returncode, 0, out.stderr)
    if out.returncode:
        return
    summary = json.loads(out.stdout)
    sinks = {v["sink"]: v for v in summary["violations"]}
    expect("a Trusted Types sink is counted", sinks.get("Element innerHTML", {}).get("count"), 1, out.stdout)
    expect("the browser is family and major only",
           list(sinks.get("Element innerHTML", {}).get("browsers", {})), ["Chrome 131"], out.stdout)
    for leak in ("private", "frag", "203.0.113.9", "537.36", "inject.js"):
        expect(f"the store does not keep {leak!r}", leak in out.stdout, False)
    noise = compose("exec", "-T", "csp-reports", "python", "-I", "/app/csp_sink.py", "summary", "--json",
                    capture_output=True, text=True, check=False)
    expect("extension reports are filtered by default",
           json.loads(noise.stdout or "{}").get("filtered", {}).get("extension"), 1, noise.stdout)


def run(cmd, timeout, **kw):
    """subprocess.run with a limit. An unchecked command that hangs reads as a failed one (124)."""
    try:
        return subprocess.run(cmd, timeout=timeout, **kw)
    except subprocess.TimeoutExpired:
        if kw.get("check"):
            raise
        return subprocess.CompletedProcess(cmd, 124, stdout="", stderr=f"timed out after {timeout} s")


def secrets(compose):
    print("secrets")
    for svc in ("frontend", "caddy", "lens", "curator", "quarry", "forge", "proof", "atlas", "csp-reports"):
        ps = compose("ps", "-q", svc, capture_output=True, text=True, check=False)
        ids = ps.stdout.split() if ps.returncode == 0 else []
        expect(f"{svc} is running", bool(ids), True, ps.stderr or "")
        if not ids:
            continue
        env = run(["docker", "inspect", "-f", "{{json .Config.Env}}", *ids], INSPECT_TIMEOUT,
                  capture_output=True, text=True, check=False)
        expect(f"{svc} can be inspected", env.returncode, 0, env.stderr or "")
        if env.returncode == 0:
            if svc != "lens":
                expect(f"{svc} does not hold the caption key", "smoke-caption-key" in env.stdout, False)
            for owner, tok in TOKENS.items():
                if svc not in (owner, "caddy"):
                    expect(f"{svc} does not hold {owner}'s token", tok in env.stdout, False)


def main():
    keep = "--keep" in sys.argv
    work = Path(tempfile.mkdtemp(prefix="halo-smoke-"))

    def compose(*args, **kw):
        kw.setdefault("check", True)
        return run(["docker", "compose", "-p", "halo-smoke", "--env-file", str(work / "smoke.env"),
                    "-f", str(work / "compose.yaml"), *args], COMPOSE_TIMEOUT, **kw)

    # smoke.env holds the generated settings: the work dir goes with the stack
    # unless --keep needs both (its bind mounts point into it).
    try:
        build(work)
        try:
            # Inside the try: a half-failed `up` still leaves containers and
            # the published port behind, and the teardown must reach them.
            # Before `up`: an earlier --keep run leaves this project running,
            # and `up` would reuse its containers, whose bind mounts point
            # into that run's work dir, so this run would test old config.
            # Checked: a stack that can't be cleared must not be reused.
            compose("down", "-v", "--remove-orphans", "-t", "3")
            compose("up", "-d", "--quiet-pull")
            deadline = time.time() + 180
            while time.time() < deadline:
                if call("GET", "/")[0] == 200 and all(health(s)[0] == 200 for s in DIRECT):
                    break
                time.sleep(3)
            probe()
            csp_sink(compose)
            secrets(compose)
            if failures:
                compose("ps", "-a")
                compose("logs", "--tail", "30")
        finally:
            if keep:
                print(f"left running on http://127.0.0.1:{EDGE} (Host: {HOST}); project halo-smoke; files in {work}")
            else:
                # `down -v`, not `stop`: the project name is fixed, so anything
                # left (containers, network, caddy_data) would carry into the
                # next run. The project is the smoke test's own; nothing else
                # lives in it. Unchecked, so a failing teardown can't hide why
                # the run failed.
                down = compose("down", "-v", "--remove-orphans", "-t", "3", check=False)
                if down.returncode:
                    print(f"teardown failed ({down.returncode}); run: docker compose -p halo-smoke down -v")
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)
    print(f"\n{len(failures)} failure(s)" if failures else "\nall probes passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
