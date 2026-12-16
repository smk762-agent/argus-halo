"""stack/demo/Caddyfile edge refusals."""
import re
from pathlib import Path

CADDY = Path(__file__).resolve().parent.parent / "stack/demo/Caddyfile"


def test_offlimits_exact_paths_have_a_trailing_slash_twin():
    match = re.search(r"^\s*@offlimits path ([^\n]+)", CADDY.read_text(), re.M)
    assert match, "no @offlimits path matcher"
    paths = set(match.group(1).split())
    exact = [p for p in paths if not p.endswith("*") and not p.endswith("/")]
    missing = [p for p in exact if f"{p}/" not in paths]
    assert missing == []
