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


def _matches_ghcr_count(text: str, count: int) -> bool:
    return bool(re.search(rf"(?<!\d){count} GHCR\b", text)) or (count == 7 and "seven GHCR" in text)


def test_runbook_counts_match_the_demo_compose():
    demo = yaml.safe_load((ROOT / "stack/demo/compose.yaml").read_text())["services"]
    runbook = (ROOT / "docs/runbook.md").read_text()
    section = runbook.split("## 3. Deploy", 1)[1].split("\n## ", 1)[0]
    assert f"runs {len(demo)} containers" in section
    for name in demo:
        assert f"`{name}`" in section
    ghcr = [name for name, svc in demo.items() if str(svc.get("image", "")).startswith("ghcr.io/")]
    trouble = runbook.split("## 8. Troubleshooting", 1)[1]
    assert _matches_ghcr_count(trouble, len(ghcr))
    assert "`python`" in trouble


def test_ghcr_count_assertion_does_not_match_substrings():
    assert _matches_ghcr_count("7 GHCR images", 7)
    assert not _matches_ghcr_count("17 GHCR images", 7)
    assert not _matches_ghcr_count("27 GHCR images", 7)


def test_check_cloud_init_docker_caddy_validate_uses_caddyfile_adapter():
    text = (ROOT / "scripts/check-cloud-init.sh").read_text()
    assert "caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile" in text


def test_runbook_reseed_restart_sets_compose_file_and_env():
    runbook = (ROOT / "docs/runbook.md").read_text()
    idx = runbook.index("export TAPE_DUMP_URL SEED_FORCE=1")
    snippet = runbook[idx:idx + 300]
    assert "-f /opt/argus/stack/compose.yaml restart" in snippet
    assert ". /opt/argus/.env" in snippet and ". /opt/argus/deploy.env" in snippet


def test_check_plan_test_requires_exact_refusal_contract():
    text = (ROOT / "tests/check_plan_test.sh").read_text()
    assert 'expect_refuse "would be lost"' in text
    assert 'expect_refuse "no plan summary found"' in text
    assert 'expect_refuse "usage: check-plan.py"' in text
    assert '"$rc" -ne 1' in text


def test_the_tape_docs_keep_the_url_presigned():
    for path in ("docs/runbook.md", "docs/tape.md"):
        text = (ROOT / path).read_text()
        assert "publish the tape at a stable address" not in text
        assert re.search(r"keep the (url|tape) presigned", " ".join(text.split()), re.I), path
        assert re.search(r"presigned url expires\W+r2 caps them at 7 days", " ".join(text.split()), re.I), path


def test_the_changelog_rate_matches_waf():
    waf = (ROOT / "waf.tf").read_text()
    period, limit = (int(re.search(rf"^\s*{key}\s*=\s*(\d+)", waf, re.M).group(1))
                     for key in ("period", "requests_per_period"))
    entry = " ".join((ROOT / "CHANGELOG.md").read_text().split("**The edge rate limit is", 1)[1]
                     .split("\n- ", 1)[0].split())
    assert f"{limit} requests per {period} seconds" in entry
    assert f"about {limit * 60 // period} per minute, slightly looser" in entry


def test_runbook_resource_counts_match_the_configuration():
    found = []
    for path in [*ROOT.glob("*.tf"), *ROOT.glob("modules/*/*.tf")]:
        for kind, name, body in re.findall(r'^resource "(\w+)" "(\w+)" \{\n(.*?)^\}', path.read_text(), re.S | re.M):
            each = re.search(r"^  for_each\s*=\s*toset\(\[([^\]]*)\]\)", body, re.M)
            assert each or not re.search(r"^  (for_each|count)\s*=", body, re.M), f"{kind}.{name}: count it here"
            found += [f"{kind}.{name}"] * (len(each.group(1).split(",")) if each else 1)
    runbook = (ROOT / "docs/runbook.md").read_text()
    section = runbook.split("## 3. Deploy", 1)[1].split("\n## ", 1)[0]
    assert f"({len(found)} resources)" in section
    assert f"destroys all {len(found) - 1} other resources" in runbook
    for address in set(found):
        assert f"`{address}`" in section, address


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
