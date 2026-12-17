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


CRASHES_ON_BAD = '''import sys
args = [a for a in sys.argv[1:] if not a.startswith("--")]
if args and (args[0].endswith("safe.txt") or ("--allow-replace" in sys.argv and args[0].endswith("replace.txt"))):
    sys.exit(0)
raise RuntimeError("crash, not a refusal")
'''


def test_the_shell_suite_does_not_take_a_crash_for_a_refusal(tmp_path):
    # Pack pack-argus-halo-15992c0a32: under pipefail `check-plan.py | grep -q Traceback`
    # takes the crash's exit status, so the traceback guard never fired, and `run`
    # counted any non-zero exit (a crash included) as a correct refusal.
    (tmp_path / "tests").mkdir()
    (tmp_path / "scripts").mkdir()
    suite = tmp_path / "tests/check_plan_test.sh"
    suite.write_text((ROOT / "tests/check_plan_test.sh").read_text())
    (tmp_path / "scripts/check-plan.py").write_text(CRASHES_ON_BAD)
    result = subprocess.run(["bash", str(suite)], capture_output=True, text=True, cwd=tmp_path)
    assert result.returncode != 0, result.stdout
    assert "check-plan: ok" not in result.stdout


def test_the_shell_suite_passes_the_real_script():
    result = subprocess.run(["bash", str(ROOT / "tests/check_plan_test.sh")], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "check-plan: ok" in result.stdout
