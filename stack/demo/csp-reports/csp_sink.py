#!/usr/bin/env python3
"""CSP / Trusted Types report sink for the demo origin (argus-halo#35).

    csp_sink.py serve [--host H] [--port P] [--db PATH]
    csp_sink.py summary [--db PATH] [--days N] [--include-noise] [--min-count K]
                        [--min-version Chrome=120 ...] [--json]

Studio names this sink in `Reporting-Endpoints` / `report-to` (argus-studio#224),
so browsers POST violation reports here through Caddy's /api/csp-reports/*. The
sink answers 204 and keeps only counts per day, keyed by disposition, effective
directive, Trusted Types sink or policy, blocked origin + path, document origin
+ path, source file and browser family + major version, plus a few samples for
each key. Nothing else from a report or its request is stored or logged: no
IP, no full user agent, no query string or fragment.

`summary` is the read side. It is not routed: run it on the host with
`cd /opt/argus/stack && set -a && . /opt/argus/.env && . /opt/argus/deploy.env &&
set +a && docker compose -p argus exec csp-reports python -I /app/csp_sink.py summary`.

Stdlib only: the image is a stock pinned Python, and this file is the service.
"""
import argparse
import json
import os
import re
import sqlite3
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_BODY = 64 * 1024  # Caddy caps the body at the edge too; this is the second lock
MAX_REPORTS = 100  # per POST; a Reporting API batch is a handful
MAX_KEYS_PER_DAY = 5000  # distinct count rows per day; past it, reports fold into one overflow row
SAMPLES_PER_KEY = 5
KEEP_DAYS = 90
FIELD_MAX = 200
SAMPLE_MAX = 80
READ_TIMEOUT = 5  # a stalled body must not pin a worker thread
# The sink's own counter. Cloudflare's single rule stays on caption, scan and
# upload, so a flood of reports cannot hold those off.
RATE_WINDOW = 10
RATE_MAX = 3

REPORT_TYPES = ("application/reports+json", "application/csp-report", "application/json")
EXTENSION_SCHEMES = ("chrome-extension", "moz-extension", "safari-extension", "safari-web-extension",
                     "ms-browser-extension", "edge-extension")
# blockedURL values that are keywords, not URLs (CSP3 §5.3, Trusted Types §4.8).
KEYWORDS = {"inline", "eval", "wasm-eval", "self", "trusted-types-sink", "trusted-types-policy"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS counts (
  day TEXT NOT NULL, disposition TEXT NOT NULL, directive TEXT NOT NULL, sink TEXT NOT NULL,
  blocked TEXT NOT NULL, document TEXT NOT NULL, source TEXT NOT NULL, browser TEXT NOT NULL,
  noise TEXT NOT NULL, n INTEGER NOT NULL,
  PRIMARY KEY (day, disposition, directive, sink, blocked, document, source, browser, noise)
);
CREATE TABLE IF NOT EXISTS samples (
  day TEXT NOT NULL, disposition TEXT NOT NULL, directive TEXT NOT NULL, sink TEXT NOT NULL,
  blocked TEXT NOT NULL, document TEXT NOT NULL, browser TEXT NOT NULL, noise TEXT NOT NULL,
  sample TEXT NOT NULL, location TEXT NOT NULL,
  PRIMARY KEY (day, disposition, directive, sink, blocked, document, browser, noise, sample, location)
);
"""


QUERY_OR_FRAGMENT = re.compile(r"""[?#][^\s'"<>|]+""")
SCHEME_PREFIX = re.compile(r"^[a-z][a-z0-9+.-]*://", re.I)


def clamp(value, limit=FIELD_MAX):
    text = value if isinstance(value, str) else ("" if value is None else str(value))
    text = "".join(ch for ch in text if ch.isprintable())
    return text[:limit]


def _origin(parts, scheme):
    """Host and port only. urlsplit's hostname drops userinfo; '@' left over is refused."""
    try:
        host = parts.hostname or ""
        port = f":{parts.port}" if parts.port else ""
    except ValueError:
        return None
    if not host or "@" in host:
        return None
    if ":" in host:
        host = f"[{host}]"  # hostname drops an IPv6 literal's brackets; without them the port is ambiguous
    path = parts.path if "@" not in parts.path else ""
    if scheme in EXTENSION_SCHEMES:
        return f"{scheme}://{host}"  # the extension id is the useful part, its paths are not
    prefix = f"{scheme}://" if scheme else ""
    return clamp(f"{prefix}{host}{port}{path}")


def strip_url(value):
    """Origin + path only: no userinfo, query or fragment. Keywords pass as-is.

    A scheme counts only when it is written `scheme://`. `urlsplit` otherwise
    treats `localhost:8080/app` and `user:pass@host` as schemes, and a
    scheme-less `//user:secret@host/path` used to be returned with the secret
    still in it.
    """
    text = clamp(value, 2048).strip()
    if not text:
        return ""
    if text.lower() in KEYWORDS:
        return text.lower()
    head = text.lower().split(":", 1)[0]
    if not SCHEME_PREFIX.match(text):
        if head in ("data", "blob", "filesystem", "about", "javascript"):
            return head
        legacy = text[2:] if text.startswith("//") else text
        try:
            parts = urllib.parse.urlsplit("//" + legacy)
        except ValueError:
            return "(unparsable)"
        kept = _origin(parts, "")
        if kept:
            return kept
        if "@" in text:
            return "(unparsable)"  # no host to keep, and what is left may be userinfo
        return clamp(text.split("?", 1)[0].split("#", 1)[0].lower(), 40)
    try:
        parts = urllib.parse.urlsplit(text)
    except ValueError:
        return "(unparsable)"
    scheme = parts.scheme.lower()
    if scheme in ("data", "blob", "filesystem", "about", "javascript"):
        return scheme
    kept = _origin(parts, scheme)
    return kept if kept is not None else "(unparsable)"


def browser(user_agent):
    """Browser family + major version, nothing more."""
    ua = clamp(user_agent, 1024)
    for family, pattern in (("Edge", r"Edg(?:e|A|iOS)?/(\d+)"), ("Opera", r"OPR/(\d+)"),
                            ("Samsung", r"SamsungBrowser/(\d+)"), ("Firefox", r"(?:Firefox|FxiOS)/(\d+)"),
                            ("Chrome", r"(?:Chrome|CriOS)/(\d+)"), ("Safari", r"Version/(\d+)[.\d]* .*Safari/")):
        m = re.search(pattern, ua)
        if m:
            return f"{family} {m.group(1)}"
    return "other" if ua else "unknown"


def noise_of(*urls):
    return "extension" if any(u.split("://", 1)[0] in EXTENSION_SCHEMES for u in urls if u) else ""


def normalise(report, header_ua):
    """One stored row from one report, in either format; None if it is not a CSP violation."""
    if not isinstance(report, dict):
        return None
    if "csp-report" in report:  # legacy report-uri body
        body = report["csp-report"]
        if not isinstance(body, dict):
            return None
        get = body.get
        directive = get("effective-directive") or get("violated-directive") or ""
        doc, blocked = get("document-uri"), get("blocked-uri")
        sample, source = get("script-sample"), get("source-file")
        line, disposition, ua = get("line-number"), get("disposition"), header_ua
    else:  # Reporting API entry
        if report.get("type") != "csp-violation" or not isinstance(report.get("body"), dict):
            return None
        get = report["body"].get
        directive = get("effectiveDirective") or ""
        doc = get("documentURL") or report.get("url")
        blocked, sample, source = get("blockedURL"), get("sample"), get("sourceFile")
        line, disposition = get("lineNumber"), get("disposition")
        ua = report.get("user_agent") or header_ua
    directive = clamp(directive, 64).split(" ", 1)[0].lower()
    blocked = strip_url(blocked)
    # A sample is page markup or script, so URLs inside it keep no query or fragment.
    sample = clamp(QUERY_OR_FRAGMENT.sub("", clamp(sample, 4096)), SAMPLE_MAX)
    sink = ""
    if blocked == "trusted-types-sink":
        # The sample starts with the sink, e.g. "Element innerHTML|<p>...".
        sink = clamp(sample.split("|", 1)[0], 64)
    elif blocked == "trusted-types-policy":
        sink = "policy " + clamp(sample, 64)  # the policy name is the whole sample
    source = strip_url(source)
    try:
        location = f"{source}:{int(line)}" if source and line else source
    except (TypeError, ValueError, OverflowError):  # json.loads reads Infinity as a float
        location = source
    doc = strip_url(doc)
    return {
        "disposition": clamp(disposition, 16).lower() or "unknown",
        "directive": directive or "unknown",
        "sink": sink,
        "blocked": blocked,
        "document": doc,
        "source": source,
        "browser": browser(ua),
        "noise": noise_of(blocked, source, doc),
        "sample": sample,
        "location": clamp(location),
    }


def parse(body, content_type, header_ua):
    # content_type is admitted by the handler (REPORT_TYPES). A JSON object is
    # one report in either type; a JSON array is a batch and must not be wrapped.
    del content_type
    data = json.loads(body)
    # A legacy application/csp-report body is one object. Wrap that object only.
    # An array is already a batch; wrapping it again makes normalise drop every row.
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        raise ValueError("not a report list")
    rows = (normalise(r, header_ua) for r in data[:MAX_REPORTS])
    return [r for r in rows if r]


class Store:
    def __init__(self, path):
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        self._upgrade_samples()
        self.pruned = ""

    def _upgrade_samples(self):
        # Rows from before samples carried disposition and the count filters
        # cannot be attributed, so they are dropped rather than shown on the
        # wrong group. Counts are untouched.
        cols = [row[1] for row in self.db.execute("PRAGMA table_info(samples)")]
        if cols and "disposition" not in cols:
            self.db.execute("DROP TABLE samples")
            self.db.executescript(SCHEMA)

    def add(self, rows, day=None):
        day = day or time.strftime("%Y-%m-%d", time.gmtime())
        with self.lock:
            self.db.execute("BEGIN")
            try:
                if self.pruned != day:
                    cutoff = time.strftime("%Y-%m-%d", time.gmtime(time.time() - KEEP_DAYS * 86400))
                    self.db.execute("DELETE FROM counts WHERE day < ?", (cutoff,))
                    self.db.execute("DELETE FROM samples WHERE day < ?", (cutoff,))
                for r in rows:
                    self._add_one(day, r)
                self.db.execute("COMMIT")
                self.pruned = day
            except BaseException:
                self.db.execute("ROLLBACK")
                raise

    def _add_one(self, day, r):
        key = (day, r["disposition"], r["directive"], r["sink"], r["blocked"], r["document"],
               r["source"], r["browser"], r["noise"])
        cur = self.db.execute(
            "UPDATE counts SET n = n + 1 WHERE day=? AND disposition=? AND directive=? AND sink=? AND blocked=?"
            " AND document=? AND source=? AND browser=? AND noise=?", key)
        if not cur.rowcount:
            (keys,) = self.db.execute("SELECT count(*) FROM counts WHERE day=?", (day,)).fetchone()
            if keys >= MAX_KEYS_PER_DAY:
                # Unique junk cannot grow the store without bound; it lands in one row.
                key = (day, "overflow", "overflow", "", "", "", "", "", "overflow")
                r = dict(r, directive="overflow", sink="", blocked="", sample="", location="")
            self.db.execute(
                "INSERT INTO counts VALUES (?,?,?,?,?,?,?,?,?,1)"
                " ON CONFLICT DO UPDATE SET n = n + 1", key)
        if r["sample"] or r["location"]:
            # Capped per document, browser and noise too: summary() filters on those,
            # so reports it drops must not use up the slots of the ones it keeps.
            (have,) = self.db.execute(
                "SELECT count(*) FROM samples WHERE day=? AND disposition=? AND directive=? AND sink=? AND blocked=?"
                " AND document=? AND browser=? AND noise=?",
                (day, r["disposition"], r["directive"], r["sink"], r["blocked"], r["document"],
                 r["browser"], r["noise"])).fetchone()
            if have < SAMPLES_PER_KEY:
                self.db.execute(
                    "INSERT OR IGNORE INTO samples VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (day, r["disposition"], r["directive"], r["sink"], r["blocked"], r["document"],
                     r["browser"], r["noise"], r["sample"], r["location"]))


class Handler(BaseHTTPRequestHandler):
    server_version = "csp-sink"
    sys_version = ""
    timeout = READ_TIMEOUT  # StreamRequestHandler applies this in setup(); serve() does not override it
    store = None  # set by serve()
    hits = {}
    hits_lock = threading.Lock()

    def log_message(self, *args):
        pass  # the default access log writes the client address: keep no PII

    def reply(self, code):
        self.send_response(code)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def do_GET(self):
        if self.path == "/health":  # compose network only; Caddy forwards POST alone
            body = b'{"status":"ok"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.reply(405)

    def client_ip(self):
        # Caddy overwrites this with Cloudflare's client address. It is a
        # rate-limit key only: it is not stored and not logged.
        forwarded = (self.headers.get("CF-Connecting-IP") or "").split(",")[0].strip()
        return forwarded or self.client_address[0]

    def over_rate(self):
        now = time.monotonic()
        ip = self.client_ip()
        with self.hits_lock:
            if ip not in self.hits and len(self.hits) > 4096:
                # Forget clients whose window has passed, or the cap fills for good.
                for old in [k for k, v in self.hits.items() if not v or now - v[-1] >= RATE_WINDOW]:
                    del self.hits[old]
                if len(self.hits) > 4096:
                    return True
            recent = [t for t in self.hits.get(ip, ()) if now - t < RATE_WINDOW]
            if len(recent) >= RATE_MAX:
                self.hits[ip] = recent
                return True
            recent.append(now)
            self.hits[ip] = recent
            return False

    def do_POST(self):
        if urllib.parse.urlsplit(self.path).path != "/":
            return self.reply(404)
        if self.over_rate():
            self.close_connection = True
            return self.reply(429)
        if self.headers.get("Transfer-Encoding"):
            return self.reply(411)
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self.reply(411)
        if length < 0 or length > MAX_BODY:
            self.close_connection = True
            return self.reply(413)
        ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if ctype not in REPORT_TYPES:
            return self.reply(415)
        try:
            body = self.rfile.read(length)
        except (TimeoutError, OSError):
            self.close_connection = True
            return
        try:
            rows = parse(body, ctype, self.headers.get("User-Agent"))
        except (ValueError, RecursionError):
            return self.reply(400)
        if rows:
            self.store.add(rows)
        self.reply(204)

    def refuse(self):
        self.reply(405)

    # OPTIONS too: reports come from the same origin, so no CORS preflight is granted.
    do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = refuse


def serve(args):
    Handler.store = Store(args.db)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    print(f"csp-sink listening on {args.host}:{args.port}, store {args.db}", flush=True)
    server.serve_forever()


def summary(args, out=sys.stdout):
    db = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    try:
        return _summary(args, out, db)
    finally:
        db.close()


def _summary(args, out, db):
    since = time.strftime("%Y-%m-%d", time.gmtime(time.time() - (args.days - 1) * 86400))
    floors = {}
    for item in args.min_version or []:
        family, _, version = item.partition("=")
        floors[family.strip().lower()] = int(version)

    def old(name):
        family, _, major = name.rpartition(" ")
        return family.lower() in floors and major.isdigit() and int(major) < floors[family.lower()]

    origin = (args.origin or "").rstrip("/")

    def reason_for(noise, doc, ua):
        if noise:
            return noise
        if origin and doc and not doc.startswith(origin + "/") and doc != origin:
            return "foreign"
        if old(ua):
            return "old browser"
        return ""

    rows = db.execute("SELECT day, disposition, directive, sink, blocked, document, source, browser, noise, n"
                      " FROM counts WHERE day >= ?", (since,)).fetchall()
    kept, dropped = [], {"extension": 0, "foreign": 0, "old browser": 0, "overflow": 0, "below min-count": 0}
    for row in rows:
        day, disp, directive, sink, blocked, doc, source, ua, noise, n = row
        reason = reason_for(noise, doc, ua)
        if reason and not args.include_noise:
            dropped[reason] = dropped.get(reason, 0) + n
            continue
        kept.append(row)

    groups = {}
    for day, disp, directive, sink, blocked, doc, source, ua, noise, n in kept:
        g = groups.setdefault((disp, directive, sink, blocked), {"n": 0, "days": set(), "browsers": {},
                                                                 "documents": {}})
        g["n"] += n
        g["days"].add(day)
        g["browsers"][ua] = g["browsers"].get(ua, 0) + n
        g["documents"][doc] = g["documents"].get(doc, 0) + n
    for key, g in list(groups.items()):
        if g["n"] < args.min_count:
            dropped["below min-count"] += g["n"]
            del groups[key]

    def samples(disp, directive, sink, blocked):
        found = []
        rows = db.execute(
            "SELECT sample, location, document, browser, noise FROM samples"
            " WHERE day >= ? AND disposition=? AND directive=? AND sink=? AND blocked=?",
            (since, disp, directive, sink, blocked))
        for sample, loc, doc, ua, noise in rows:
            if reason_for(noise, doc, ua) and not args.include_noise:
                continue
            item = {"sample": sample, "location": loc}
            if item not in found:
                found.append(item)
            if len(found) >= SAMPLES_PER_KEY:
                break
        return found

    result = []
    for (disp, directive, sink, blocked), g in sorted(groups.items(), key=lambda kv: -kv[1]["n"]):
        top = lambda d: sorted(d.items(), key=lambda kv: -kv[1])[:5]  # noqa: E731
        result.append({"disposition": disp, "directive": directive, "sink": sink, "blocked": blocked,
                       "count": g["n"], "days": len(g["days"]), "browsers": dict(top(g["browsers"])),
                       "documents": dict(top(g["documents"])), "samples": samples(disp, directive, sink, blocked)})
    report = {"since": since, "total": sum(r["count"] for r in result),
              "filtered": {k: v for k, v in dropped.items() if v}, "violations": result}
    if args.json:
        json.dump(report, out, indent=2)
        out.write("\n")
        return report
    print(f"CSP reports since {report['since']} (UTC): {report['total']} kept", file=out)
    if report["filtered"]:
        print("filtered out: " + ", ".join(f"{k} {v}" for k, v in report["filtered"].items())
              + "  (--include-noise to keep)", file=out)
    for r in result:
        what = r["sink"] or r["blocked"] or "-"
        print(f"\n{r['count']:>7}  {r['disposition']:<7} {r['directive']:<28} {what}  ({r['days']} day(s))", file=out)
        print("         browsers:  " + ", ".join(f"{k} {v}" for k, v in r["browsers"].items()), file=out)
        print("         documents: " + ", ".join(f"{k} {v}" for k, v in r["documents"].items()), file=out)
        for s in r["samples"]:
            print(f"         sample:    {s['sample']!r} at {s['location'] or '?'}", file=out)
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--host", default="0.0.0.0")  # noqa: S104 -- reached across the compose network
    s.add_argument("--port", type=int, default=8106)
    s.add_argument("--db", default=os.environ.get("CSP_REPORTS_DB", "/data/csp-reports.sqlite3"))
    q = sub.add_parser("summary")
    q.add_argument("--db", default=os.environ.get("CSP_REPORTS_DB", "/data/csp-reports.sqlite3"))
    q.add_argument("--days", type=int, default=14)
    q.add_argument("--origin", default=os.environ.get("CSP_REPORTS_ORIGIN", ""),
                   help="drop reports whose document is not on this origin (default: $CSP_REPORTS_ORIGIN)")
    q.add_argument("--min-count", type=int, default=1, help="drop keys seen fewer times than this (one-offs)")
    q.add_argument("--min-version", action="append", metavar="FAMILY=MAJOR",
                   help="drop browsers older than this, e.g. Chrome=120 (repeatable)")
    q.add_argument("--include-noise", action="store_true", help="keep extension, foreign and old-browser reports")
    q.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    if args.cmd == "serve":
        serve(args)
    else:
        summary(args)


if __name__ == "__main__":
    main()
