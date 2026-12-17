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
  *ps*caddy*) printf 'cid\\n' ;;
esac
exit 0
"""


def run(tmp_path, caddy_down):
    opt, srv, log, bindir = tmp_path / "opt", tmp_path / "srv", tmp_path / "calls.log", tmp_path / "bin"
    opt.mkdir()
    srv.mkdir()
    bindir.mkdir()
    log.touch()
    (opt / ".env").write_text("DOMAIN=demo.example\n")
    (opt / "deploy.env").write_text("STACK_REF=dev\n")
    docker = bindir / "docker"
    docker.write_text(DOCKER)
    docker.chmod(0o755)
    text = (DEMO / "apply.sh").read_text().replace("./restore-seed.sh", "true")
    text = text.replace("/opt/argus", str(opt)).replace("/srv/argus", str(srv))
    env = {"PATH": f"{bindir}:{os.environ['PATH']}", "FAKE_LOG": str(log),
           "CADDY_DOWN": "1" if caddy_down else ""}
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
