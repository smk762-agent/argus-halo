"""scripts/check-plan.py: what counts as losing state, and a usage error instead of a crash."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def check(*args):
    return subprocess.run([sys.executable, str(ROOT / "scripts/check-plan.py"), *args],
                          capture_output=True, text=True, cwd=ROOT)


def test_a_destroyed_volume_is_refused():
    result = check("tests/plans/volume.txt")
    assert result.returncode != 0 and "hcloud_volume.data will be destroyed" in result.stdout


def test_no_plan_is_a_usage_error_not_a_traceback():
    result = check()
    assert result.returncode != 0
    assert "usage:" in result.stderr and "Traceback" not in result.stderr
