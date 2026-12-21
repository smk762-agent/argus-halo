"""check-cloud-init.sh's route check (the Python block it runs over the Caddyfile and waf.tf).

The block is lifted out of the script and run against altered copies of the
real Caddyfile, so the test exercises the shipped check, not a re-implementation.
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CADDY = ROOT / "stack/demo/Caddyfile"
OPENER = 'python3 - "$caddyfile" "$repo/waf.tf" <<\'PY\'\n'


def _route_check():
    script = (ROOT / "scripts/check-cloud-init.sh").read_text()
    body = script[script.index(OPENER) + len(OPENER):]
    return body[:body.index("\nPY\n")]


def check(caddyfile, tmp_path):
    path = tmp_path / "Caddyfile"
    path.write_text(caddyfile)
    return subprocess.run([sys.executable, "-c", _route_check(), str(path), str(ROOT / "waf.tf")],
                          capture_output=True, text=True)


def _block(text, name):
    """The `@name ...` matcher line and its `handle @name { ... }` block."""
    match = re.search(rf"^  @{name} .*?\n  handle @{name} \{{.*?\n  \}}\n", text, re.S | re.M)
    assert match, f"no @{name} matcher and handle block in the Caddyfile"
    return match.group(0)


def test_the_shipped_caddyfile_passes(tmp_path):
    result = check(CADDY.read_text(), tmp_path)
    assert result.returncode == 0, result.stderr


def test_a_comment_cannot_stand_in_for_an_admin_deny_after_the_routes(tmp_path):
    # Pack pack-argus-halo-d21e35831d: the check used the first "@admin" anywhere,
    # so a comment above the routes satisfied it while the real deny sat after them.
    text = CADDY.read_text()
    admin = _block(text, "admin")
    text = text.replace(admin, "  # @admin is defined further down.\n")
    first_route = text.index("  handle_path ")
    text = text[:first_route] + text[first_route:].replace("\n  }\n", "\n  }\n" + admin, 1)
    result = check(text, tmp_path)
    assert result.returncode != 0
    assert "BEFORE the handle_path routes" in result.stderr


def test_a_nested_admin_deny_is_required(tmp_path):
    # Pack pack-argus-halo-26683d71a8: /api/*/admin matches /admin only as the
    # namespace's first segment.
    text = CADDY.read_text().replace(_block(CADDY.read_text(), "admin_nested"), "")
    result = check(text, tmp_path)
    assert result.returncode != 0
    assert "@admin_nested" in result.stderr


def test_the_nested_admin_pattern_matches_admin_at_any_depth_only():
    match = re.search(r"^\s*@admin_nested\s+path_regexp\s+\w+\s+(\S+)", CADDY.read_text(), re.M)
    assert match, "no @admin_nested path_regexp matcher"
    pattern = re.compile(match.group(1))  # RE2 and Python agree on this subset
    for path in ("/api/lens/v1/admin", "/api/curator/scan/x/admin", "/api/proof/jobs/ADMIN/x",
                 "/api/atlas/a/b/c/admin/"):
        assert pattern.search(path), path
    for path in ("/api/lens/admin", "/api/lens/x/administrator", "/api/lens/x/adminfoo",
                 "/api/lens/x/myadmin", "/api/lens/scan"):
        assert not pattern.search(path), path
