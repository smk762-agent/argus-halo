"""stack/core/apply.sh, using the host double from test_restore_scripts."""
import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "restore_scripts_for_apply", Path(__file__).with_name("test_restore_scripts.py"))
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
CORE = _mod.STACK / "core"


@pytest.fixture
def host(tmp_path):
    h = _mod.Host(tmp_path)
    # A stand-in that copies the template through: the test is about what runs
    # before the render, not envsubst itself (gettext may not be installed).
    h.fake("envsubst", "#!/usr/bin/env bash\nexec cat\n")
    return h


def apply(host):
    # The tape restore has its own tests; stub it so only apply.sh runs.
    text = (CORE / "apply.sh").read_text().replace("./restore-tape.sh", "true")
    text = text.replace("/opt/argus", str(host.opt))
    env = {"PATH": f"{host.bin}:{os.environ['PATH']}", "FAKE_LOG": str(host.log)}
    return subprocess.run(["bash", "-c", text], env=env, cwd=CORE, capture_output=True, text=True, timeout=30)


@pytest.mark.parametrize("deploy_env", [
    "TAPE_DUMP_URL=x\n",                     # DEMO_PRIVATE_IP missing
    "TAPE_DUMP_URL=x\nDEMO_PRIVATE_IP=\n",   # present but empty
])
def test_an_unset_scrape_address_stops_apply_before_anything_is_rendered_or_started(host, deploy_env):
    # Pack pack-argus-halo-193fa9624a: envsubst rendered it as "" (a `:9100` target)
    # and apply carried on, with only a warning when prometheus rejected the reload.
    (host.opt / "deploy.env").write_text(deploy_env)
    result = apply(host)
    assert result.returncode != 0
    assert "DEMO_PRIVATE_IP" in result.stderr
    assert not (host.opt / "prometheus.yml").exists()
    assert "docker" not in host.log.read_text()


def test_both_scrape_addresses_set_renders_and_starts_the_stack(host):
    (host.opt / "deploy.env").write_text("TAPE_DUMP_URL=x\nDEMO_PRIVATE_IP=127.0.0.2\n")
    result = apply(host)
    assert result.returncode == 0, result.stderr
    assert (host.opt / "prometheus.yml").is_file()
    assert "docker compose -p argus -f compose.yaml up -d" in host.log.read_text()


def test_failed_envsubst_leaves_existing_prometheus_config_intact(host):
    # Way in: apply.sh redirecting envsubst directly into /opt/argus/prometheus.yml
    # truncates the live config before envsubst runs, leaving it empty on failure.
    (host.opt / "deploy.env").write_text("TAPE_DUMP_URL=x\nDEMO_PRIVATE_IP=127.0.0.2\n")
    original = "global:\n  scrape_interval: 15s\n"
    prom = host.opt / "prometheus.yml"
    prom.write_text(original)
    host.fake("envsubst", "#!/usr/bin/env bash\nexit 1\n")
    result = apply(host)
    assert result.returncode != 0
    assert prom.read_text() == original
    assert list(host.opt.glob("prometheus.yml.*")) == []
