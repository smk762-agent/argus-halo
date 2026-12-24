"""stack/demo/restore-seed.sh, using the host double from test_restore_scripts."""
import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "restore_scripts_under_test", Path(__file__).with_name("test_restore_scripts.py"))
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)


@pytest.fixture
def host(tmp_path):
    return _mod.Host(tmp_path)


def test_a_core_only_tape_is_not_fetched_again(host):
    host.pack({"MANIFEST": "core only\n"})
    first = host.run("demo/restore-seed.sh")
    assert first.returncode == 0, first.stderr
    assert (host.srv / ".seed-restored").is_file()
    host.log.write_text("")
    second = host.run("demo/restore-seed.sh")
    assert second.returncode == 0, second.stderr
    assert "curl " not in host.log.read_text()


def test_a_forced_reseed_from_a_core_only_tape_is_refused_not_marked_done(host):
    # Pack pack-argus-halo-4eb9f0e20c: SEED_FORCE=1 promises the old seed is
    # replaced, but the no-demo/ path exited 0 before any tier was touched,
    # keeping the stale seed and recording a successful restore.
    host.pack({"MANIFEST": "core only\n"})
    fresh_forced = host.run("demo/restore-seed.sh", SEED_FORCE="1")
    assert fresh_forced.returncode != 0
    assert "no demo/ subtree" in fresh_forced.stderr and "refusing" in fresh_forced.stderr
    assert not (host.srv / ".seed-restored").exists()
    assert not (host.srv / ".seed-reseed-pending").exists()
    assert not (host.srv / "tape.tar.zst").exists()

    host.pack({"MANIFEST": "with demo\n", "demo/quarry/pool.db": "old seed\n"})
    first = host.run("demo/restore-seed.sh")
    assert first.returncode == 0, first.stderr
    assert host.files("quarry") == ["pool.db"]
    marker = host.srv / ".seed-restored"
    assert marker.is_file()
    marker_mtime = marker.stat().st_mtime_ns
    host.pack({"MANIFEST": "core only\n"})
    forced = host.run("demo/restore-seed.sh", SEED_FORCE="1")
    assert forced.returncode != 0
    assert "no demo/ subtree" in forced.stderr and "refusing" in forced.stderr
    assert not (host.srv / "tape.tar.zst").exists()
    assert marker.is_file() and marker.stat().st_mtime_ns == marker_mtime
    assert not (host.srv / ".seed-reseed-pending").exists()
    assert host.files("quarry") == ["pool.db"]
    assert (host.srv / "quarry/pool.db").read_text() == "old seed\n"


def test_a_forced_reseed_that_fails_partway_is_finished_by_the_next_run(host):
    host.pack({"demo/quarry/old.db": "old"})
    assert host.run("demo/restore-seed.sh").returncode == 0
    host.pack({"demo/quarry/new.db": "new"})
    host.fake("chmod", "#!/usr/bin/env bash\nexit 1\n")
    assert host.run("demo/restore-seed.sh", SEED_FORCE="1").returncode != 0
    assert not (host.srv / ".seed-restored").exists()
    host.fake("chmod", "#!/usr/bin/env bash\nexit 0\n")
    retry = host.run("demo/restore-seed.sh")
    assert retry.returncode == 0, retry.stderr
    assert host.files("quarry") == ["new.db"]
    assert (host.srv / ".seed-restored").is_file()
    assert not (host.srv / ".seed-reseed-pending").exists()


def test_resuming_a_failed_forced_reseed_uses_the_supplied_url_not_deploy_env(host):
    # Way in: operator runs SEED_FORCE=1 with a fresh TAPE_DUMP_URL, it fails partway,
    # and the next run (without TAPE_DUMP_URL) resumes while deploy.env still holds the old URL.
    host.pack({"demo/quarry/old.db": "old"})
    assert host.run("demo/restore-seed.sh").returncode == 0
    host.pack({"demo/quarry/new.db": "new"})
    host.fake("chmod", "#!/usr/bin/env bash\nexit 1\n")
    assert host.run("demo/restore-seed.sh", SEED_FORCE="1", TAPE_DUMP_URL="http://tape/new").returncode != 0
    host.log.write_text("")
    host.fake("chmod", "#!/usr/bin/env bash\nexit 0\n")
    retry = host.run("demo/restore-seed.sh")
    assert retry.returncode == 0, retry.stderr
    assert "curl http://tape/new" in host.log.read_text()
    assert "curl http://tape/x" not in host.log.read_text()
    assert not (host.srv / ".seed-reseed-pending").exists()
