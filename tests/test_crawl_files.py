"""robots.txt and sitemap.xml of the demo page (web/, deployed as it is)."""

import re
from pathlib import Path
from urllib.robotparser import RobotFileParser

WEB = Path(__file__).resolve().parents[1] / "web"


def test_crawlers_are_allowed_and_the_sitemap_lists_the_page():
    home = re.search(r'<link rel="canonical" href="([^"]+)"', (WEB / "index.html").read_text()).group(1)
    robots = RobotFileParser()
    robots.parse((WEB / "robots.txt").read_text().splitlines())
    assert robots.can_fetch("Googlebot", home)
    assert robots.site_maps() == [f"{home}sitemap.xml"]
    assert re.findall(r"<loc>([^<]+)</loc>", (WEB / "sitemap.xml").read_text()) == [home]
