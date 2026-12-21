"""Doc and edge claims the audit packs check against the files they name."""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def test_the_rate_limit_covers_noncanonical_metered_paths_and_not_the_sink():
    # Way in: waf.tf's expression. A literal path match misses /api/lens//caption,
    # and /api/csp-reports on the same rule shares the caption counter.
    text = (ROOT / "waf.tf").read_text()
    expr = re.search(r'^\s*expression\s*=\s*"(.*)"\s*$', text, re.M).group(1)
    for path in ("/api/lens/caption", "/api/curator/scan", "/api/curator/upload"):
        assert path in expr
    assert "/api/csp-reports" not in expr
    assert " matches " not in expr  # Business plan and up; this zone is Free
    assert 'contains \\"//\\"' in expr or 'contains "//"' in expr


def test_admin_ip_rejects_a_prefix_broader_than_24():
    text = (ROOT / "variables.tf").read_text()
    assert re.search(r"tonumber\(regex\([^)]+\)\) >= \(strcontains\(var\.admin_ip, \":\"\) \? 48 : 24\)", text)


def test_runbook_counts_match_the_demo_compose():
    demo = yaml.safe_load((ROOT / "stack/demo/compose.yaml").read_text())["services"]
    runbook = (ROOT / "docs/runbook.md").read_text()
    section = runbook.split("## 3. Deploy", 1)[1].split("\n## ", 1)[0]
    assert f"runs {len(demo)} containers" in section
    for name in demo:
        assert f"`{name}`" in section
    ghcr = [name for name, svc in demo.items() if str(svc.get("image", "")).startswith("ghcr.io/")]
    trouble = runbook.split("## 8. Troubleshooting", 1)[1]
    assert f"{len(ghcr)} GHCR" in trouble or "seven GHCR" in trouble and len(ghcr) == 7
    assert "`python`" in trouble


def test_the_tape_docs_keep_the_url_presigned():
    for path in ("docs/runbook.md", "docs/tape.md"):
        text = (ROOT / path).read_text()
        assert "publish the tape at a stable address" not in text


def test_environment_records_that_a_secret_rotation_destroys_host_disks():
    text = (ROOT / "docs/environment.md").read_text()
    assert "replacement destroys them" in text
    assert "tape_dump_url" in text


def test_an_older_pin_has_no_service_token_check():
    text = (ROOT / "docs/security.md").read_text()
    assert "edge refusals are the only write barrier" in text


def test_enforcing_trusted_types_is_a_persons_decision():
    text = (ROOT / "docs/adr/0012-host-the-csp-report-sink-in-halo.md").read_text()
    assert "does not flip enforcement" in text
    assert "GET /api/csp-reports/" in text and "405" in text
