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
