# Changelog

All notable changes to argus-halo. Versions follow [Semantic Versioning](https://semver.org/); before 1.0 a minor
bump may break things.

## [Unreleased]

### Changed

- The demo host's `.env` no longer carries the reserved `CORTEX_*` keys, two of them store credentials nothing there
  reads. Rotating the Postgres or MinIO password now rebuilds core alone, unless the same apply picks up a new
  `tape_dump_url`, which both hosts carry. The key set is part of `user_data`, so the next apply **replaces the demo
  host**.

### Fixed

- Core's compose file refuses to start when `PRIVATE_IP` is unset, instead of publishing the stores on every interface.
- The CSP report sink keeps no userinfo from a URL it can't parse, brackets IPv6 hosts, accepts a report whose line
  number is `Infinity`, and no longer lets filtered reports use up the sample slots of real ones.
- `check-cloud-init.sh` fails on a registry's 401 or 403 for a pinned image, reads `$VAR` as well as `${VAR}`, and
  finds a committed `.env` in any directory.
- The project page's CSP lets Cloudflare Web Analytics send its data.
- The demo forge lists `$DOMAIN` in `ARGUS_FORGE_TRUSTED_HOSTS`, so a same-origin
  `POST /config` from the studio frontend is not refused as cross-site.

## [0.1.0] - 2026-12-21

The first tagged release. It lists what changed since `main` was last advanced (`7bd9bf0`, 2026-11-25).

### Breaking changes

These matter to anyone running the stack. The public stack is not running.

- **lens, curator and forge now need a service token for every write** (ADR 0011). Terraform generates the three
  tokens and Caddy adds each to its service's route. **Migrate:** `terraform apply` before `argus-update`. The new
  `.env` keys change `user_data`, so the apply **replaces the demo host** (a new IPv4 and a new Caddy
  certificate). A host that only runs `argus-update` gets the new services without their tokens.
- **`admin_ip` must be a /24 or narrower** (it was /8), or a /48 or narrower for IPv6. Narrow the HCP workspace variable before the next plan.
- **The edge rate limit is 3 requests per 10 seconds** per IP on caption, scan and upload (it was 15 per minute).
  That is about 18 per minute, slightly looser: Cloudflare's free plan allows only a 10-second period.
- **A forced re-seed (`SEED_FORCE=1`) now removes what the new tape lacks**, and is refused when the tape has no
  `demo/` subtree.
- **The restore stops when it can't read the running Qdrant version**, instead of skipping the version check.

### Added

- A CSP and Trusted Types report sink behind `POST /api/csp-reports/` (ADR 0012). It keeps per-day counts and
  nothing that identifies a visitor; read them on the host (runbook).
- `check_stock` variable: CI's plans warn when a server type is out of stock instead of failing.
- Project page: `robots.txt`, `sitemap.xml`, its own link preview card, IndexNow submission and a real 404.

### Changed

- The project page deploys through the suite's Pages workflow: a `v*` tag is production, and a `dev` commit that
  changes `web/` is staging.
- Pins: studio 0.6.0 to 0.7.1 (with its `ARGUS_*_BROWSER_URL` names), lens 0.15.0 to 0.19.1, curator 0.24.0 to
  0.27.0, proof 0.8.0 to 0.9.0, Grafana 13.3.1 to 13.4.0, and newer Terraform providers.
- Decisions are numbered records in `docs/adr/`.
- The cost estimate is about €12 a month plus VAT.

### Fixed

- The project page's CSP no longer blocks Cloudflare Web Analytics.
- A Caddyfile change reloads Caddy, and an apply with Caddy not running now fails.
- The restore no longer reports a present `demo/` subtree as absent, and loads the lineage dump in one transaction.
- A core update stops if a private address is unset, instead of writing an empty Prometheus target.

### Security

- The edge refuses `/admin` at any depth, the trailing-slash forms of refused routes, and atlas's `/osm`,
  `/controls` and `/tiles` sub-routes.
- The rate limit also matches the non-canonical lens and curator paths that Caddy still routes.
- node-exporter listens only on the private address.
- Restores keep the database password and the presigned tape URL off command lines.
- The CI plan job takes its token from the `terraform-plan` environment, which needs a required reviewer before the
  token is added (runbook §1).
