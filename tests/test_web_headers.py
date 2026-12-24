"""web/_headers: the project page's Content-Security-Policy."""
from pathlib import Path

HEADERS = Path(__file__).resolve().parent.parent / "web/_headers"


def test_the_analytics_beacon_may_send_where_its_script_reports():
    # static.cloudflareinsights.com serves the script; it posts to cloudflareinsights.com.
    line = next(ln for ln in HEADERS.read_text().splitlines() if "Content-Security-Policy:" in ln)
    policy = {d.split()[0]: d.split()[1:] for d in line.split(":", 1)[1].split(";") if d.strip()}
    assert "https://static.cloudflareinsights.com" in policy["script-src"]
    assert policy["connect-src"] == ["'self'", "https://cloudflareinsights.com"]
