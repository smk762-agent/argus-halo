"""stack/demo/Caddyfile edge refusals."""
import re
from pathlib import Path

CADDY = Path(__file__).resolve().parent.parent / "stack/demo/Caddyfile"


def offlimits_paths(text):
    """Every path of every `@offlimits path` line: Caddy merges repeated lines of one
    named matcher, so a list split across lines must be read whole."""
    lines = re.findall(r"^\s*@offlimits\s+path\s+([^\n]+)", text, re.M)
    assert lines, "no @offlimits path matcher"
    return {p for line in lines for p in line.split()}


def test_offlimits_paths_are_read_across_every_matcher_line():
    split = "@offlimits path /api/x/a /api/x/a/\n  @offlimits path /api/atlas/osm /api/atlas/osm/\n"
    assert offlimits_paths(split) == {"/api/x/a", "/api/x/a/", "/api/atlas/osm", "/api/atlas/osm/"}


def test_offlimits_exact_paths_have_a_trailing_slash_twin():
    paths = offlimits_paths(CADDY.read_text())
    exact = [p for p in paths if not p.endswith("*") and not p.endswith("/")]
    missing = [p for p in exact if f"{p}/" not in paths]
    assert missing == []


def test_lens_caps_the_caption_body():
    # Way in: POST /api/lens/caption. The lens handle_path had no request_body max_size,
    # so an unbounded body reached lens:8100.
    block = re.search(r"handle_path /api/lens/\* \{(.+?)\n  \}", CADDY.read_text(), re.S)
    assert block and re.search(r"max_size\s+\d+", block.group(1))


def test_atlas_refusals_cover_their_sub_routes():
    # atlas's CPU routes are refused as prefixes, so a later release's /tiles/<x> cannot slip through to it.
    paths = offlimits_paths(CADDY.read_text())
    atlas = {p.rstrip("/") for p in paths if p.startswith("/api/atlas/") and not p.endswith("*")}
    assert atlas, "no atlas refusals found"
    assert sorted(p for p in atlas if f"{p}/*" not in paths) == []
