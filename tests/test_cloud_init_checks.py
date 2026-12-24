"""Checks lifted out of scripts/check-cloud-init.sh and run against altered inputs.

Each test runs the shipped lines, not a copy, so it fails when the script's own check does.
"""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts/check-cloud-init.sh"
HELPERS = """
say()  { echo "$*"; }
warn() { echo "warning: $*" >&2; }
die()  { echo "error: $*" >&2; exit 1; }
"""


def between(start, end):
    text = SCRIPT.read_text()
    body = text[text.index(start):]
    return body[:body.index(end) + len(end)]


def heredoc(opener):
    """The Python block the script feeds to `opener`."""
    text = SCRIPT.read_text()
    body = text[text.index(opener) + len(opener):]
    return body[:body.index("\nPY\n")]


def run_python(code, *args):
    pytest.importorskip("yaml")
    return subprocess.run([sys.executable, "-c", code, *map(str, args)], capture_output=True, text=True, timeout=60)


def interpolation(tmp_path, line):
    """The interpolation check over a stack whose core compose file carries `line`."""
    for tier in ("core", "demo"):
        (tmp_path / "stack" / tier).mkdir(parents=True)
        (tmp_path / "stack" / tier / "compose.yaml").write_text("services: {}\n")
        (tmp_path / f"{tier}--.env").write_text("DEFINED=1\n")
        (tmp_path / f"{tier}--deploy.env").write_text("")
    (tmp_path / "stack/core/prometheus.yml.tpl").write_text("global: {}\n")
    (tmp_path / "stack/core/compose.yaml").write_text(f"services: {{}}\nx-test: '{line}'\n")
    return run_python(heredoc('python3 - "$repo" "$work" <<\'PY\'\n'), tmp_path, tmp_path)


@pytest.mark.parametrize("line", ["$MISSING", "a-$MISSING/b", "${MISSING}", "${MISSING:?must be set}", "$$$MISSING"])
def test_an_undefined_variable_fails_in_every_form_compose_expands(tmp_path, line):
    result = interpolation(tmp_path, line)
    assert result.returncode != 0 and "MISSING" in result.stderr


@pytest.mark.parametrize("line", ["$DEFINED ${DEFINED} ${DEFINED:?m}", "$$MISSING", "$${MISSING}", "${MISSING:-x}"])
def test_defined_escaped_and_defaulted_references_pass(tmp_path, line):
    result = interpolation(tmp_path, line)
    assert result.returncode == 0, result.stderr


def frontend_urls(tmp_path, extra=""):
    compose = (ROOT / "stack/demo/compose.yaml").read_text()
    known = "      - ARGUS_CURATOR_BROWSER_URL=/api/curator\n"
    assert compose.count(known) == 1
    path = tmp_path / "compose.yaml"
    path.write_text(compose.replace(known, known + extra))
    code = heredoc('python3 - "$repo/stack/demo/compose.yaml" "$caddyfile" <<\'PY\'\n')
    return run_python(code, path, ROOT / "stack/demo/Caddyfile")


def test_the_shipped_frontend_urls_pass(tmp_path):
    result = frontend_urls(tmp_path)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("key", ["ARGUS_LENS_URL", "ARGUS_LENS_REPLAY_URL"])
def test_a_server_side_peer_name_on_the_frontend_is_refused(tmp_path, key):
    result = frontend_urls(tmp_path, f"      - {key}=/api/lens\n")
    assert result.returncode != 0 and f"frontend sets {key}" in result.stderr


@pytest.mark.parametrize("path", [".env", "stack/core/.env", "stack/demo/smoke.env", "prod.tfvars"])
def test_a_tracked_secret_file_is_refused_in_any_directory(tmp_path, path):
    (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / path).write_text("KEY=x\n")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True, timeout=60)
    subprocess.run(["git", "-C", str(tmp_path), "add", "-f", path], check=True, timeout=60)
    check = between('tracked="$(git', "\n") + between('[ -z "$tracked" ]', "\n")
    result = subprocess.run(["bash", "-c", HELPERS + 'repo="$1"\n' + check, "bash", str(tmp_path)],
                            capture_output=True, text=True, timeout=60)
    assert result.returncode != 0 and path in result.stderr


def pullable(token_answer, manifest_code):
    """The pullability loop for one image, with curl answering the token and manifest requests."""
    curl = """
curl() {
  case "$*" in
    */manifests/*) printf '%s' "$MANIFEST" ;;
    *"%{http_code}"*) printf '%s' "$TOKEN" ;;
    *) case "$TOKEN" in *200) printf '%s' "${TOKEN%???}" ;; *) return 22 ;; esac ;;
  esac
}
images="ghcr.io/smk762/argus-lens:9.9.9"
"""
    loop = between("image_ref() {", 'done <<< "$images"\n')
    return subprocess.run(["bash", "-c", "set -euo pipefail\n" + HELPERS + curl + loop], capture_output=True, text=True,
                          timeout=60, env={"PATH": "/usr/bin:/bin", "TOKEN": token_answer, "MANIFEST": manifest_code})


GRANTED = '{"token":"t"}\n200'


@pytest.mark.parametrize("code", ["401", "403", "404"])
def test_a_refused_manifest_fails(code):
    result = pullable(GRANTED, code)
    assert result.returncode != 0 and "NOT pullable" in result.stderr


def test_a_refused_pull_token_fails():
    # ghcr.io answers 403 to the token request when the repository does not exist.
    result = pullable('{"errors":[{"code":"DENIED"}]}\n403', "403")
    assert result.returncode != 0 and "NOT pullable" in result.stderr


@pytest.mark.parametrize(("token", "code"), [
    (GRANTED, "000"), (GRANTED, "503"), (GRANTED, "429"), ("\n000", "000"), ("busy\n503", "000"),
])
def test_a_registry_that_does_not_answer_is_skipped(token, code):
    result = pullable(token, code)
    assert result.returncode == 0 and "warning" in result.stderr


def test_an_answered_manifest_is_pullable():
    result = pullable(GRANTED, "200")
    assert result.returncode == 0 and "pullable" in result.stdout
