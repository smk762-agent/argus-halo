"""stack/demo/apply.sh must not report success when caddy is not running."""
import os
import subprocess
from pathlib import Path

DEMO = Path(__file__).resolve().parent.parent / "stack/demo"

DOCKER = """#!/usr/bin/env bash
echo "docker $*" >> "$FAKE_LOG"
if [ "${CADDY_DOWN:-}" = 1 ]; then
  exit 0
fi
case "$*" in
  *" up -d"*) [ "${UP_FAILS:-}" != 1 ] || exit 1 ;;
  *ps*caddy*) printf 'cid\\n' ;;
esac
exit 0
"""


def run(tmp_path, caddy_down, up_fails=False):
    opt, srv, log, bindir = tmp_path / "opt", tmp_path / "srv", tmp_path / "calls.log", tmp_path / "bin"
    opt.mkdir(exist_ok=True)
    srv.mkdir(exist_ok=True)
    bindir.mkdir(exist_ok=True)
    log.touch()
    (opt / ".env").write_text("DOMAIN=demo.example\n")
    (opt / "deploy.env").write_text("STACK_REF=dev\n")
    docker = bindir / "docker"
    docker.write_text(DOCKER)
    docker.chmod(0o755)
    text = (DEMO / "apply.sh").read_text().replace("./restore-seed.sh", "true")
    text = text.replace("/opt/argus", str(opt)).replace("/srv/argus", str(srv))
    env = {"PATH": f"{bindir}:{os.environ['PATH']}", "FAKE_LOG": str(log),
           "CADDY_DOWN": "1" if caddy_down else "",
           "UP_FAILS": "1" if up_fails else ""}
    result = subprocess.run(["bash", "-c", text], cwd=DEMO, env=env, capture_output=True, text=True, timeout=30)
    return result, log.read_text()


def test_apply_fails_when_caddy_is_not_running(tmp_path):
    # Way in: apply.sh after compose up. The reload ran only when `ps` showed
    # caddy running, so a stopped caddy exited 0 with the new Caddyfile unapplied.
    result, log = run(tmp_path, caddy_down=True)
    assert result.returncode != 0
    assert "not running" in result.stderr
    assert "caddy reload" not in log


def test_apply_reloads_when_caddy_is_running_and_the_file_changed(tmp_path):
    result, log = run(tmp_path, caddy_down=False)
    assert result.returncode == 0, result.stderr
    assert "caddy reload" in log


def test_a_reload_missed_by_a_failed_run_happens_on_the_retry(tmp_path):
    # The first run writes the Caddyfile and fails; the retry sees no difference.
    first, _ = run(tmp_path, caddy_down=False, up_fails=True)
    assert first.returncode != 0
    (tmp_path / "calls.log").write_text("")
    retry, log = run(tmp_path, caddy_down=False)
    assert retry.returncode == 0, retry.stderr
    assert "caddy reload" in log and "restart csp-reports" in log
