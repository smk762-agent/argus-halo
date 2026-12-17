---
status: proposed
date: 2026-12-17
deciders: [smk762]
supersedes: []
superseded-by: []
tags: [security, csp, caddy, privacy]
---

# 0012. Run the CSP report sink as a stdlib script in `stack/demo/`, on a stock image

## Context and problem

Studio runs Trusted Types as a dry run under `ARGUS_CSP=report-only`
([studio ADR 0007](https://github.com/smk762/argus-studio/blob/dev/docs/adr/0007-a-per-request-nonce-csp-and-trusted-types-report-only-first.md)).
Enforcing it (argus-studio#198) should rest on violation reports from real traffic, collected over days to weeks,
and the enforced policy should keep reporting afterwards. Browsers send those reports to a `Reporting-Endpoints`
URL (argus-studio#224). Nothing receives them today, so they appear only in each visitor's console (#35).

Until now halo has held no application code: every service is a pinned suite image. A report sink is new code, and
it must live somewhere.

## Decision drivers

- Reports must not leave the demo's own infrastructure, and the store must hold nothing that identifies a visitor.
- The sink takes unauthenticated writes from the public internet, so it should be small enough to review whole, and
  as confined as the other services.
- A change to it should ride `argus-update` like a pin or route edit, not replace the host
  ([ADR-0008](0008-fetch-service-definitions-not-user-data.md)).
- The work is blocking studio, and the demo is not deployed
  ([ADR-0010](0010-no-octopus-deploy-while-the-stack-is-down.md)).

## Considered options

1. **A third-party collector** (report-uri.com, Sentry and similar). This needs no code, but it sends visitor data
   to another origin, so the visitor's data leaves our hands. Studio's issue (argus-studio#224) rules it out unless
   a privacy review clears it.
2. **A new suite service with its own repo, image and release.** This fits the suite's usual shape. It adds a repo,
   a CI pipeline, an image to publish and a pin to bump, all for about 400 lines that only this deployment uses.
3. **Caddy's access log.** This needs no new container. Caddy cannot parse the body, though, so the log either holds
   nothing useful or holds the raw body with full URLs. It also keeps client IPs unless further configured, and it
   produces no counts.
4. **A stdlib Python script in `stack/demo/csp-reports/`, run on a pinned stock `python` image.** The service is
   one file that ships with the stack, with no dependencies to pin or audit.

## Decision

Option 4. `csp_sink.py` accepts `POST` reports (`application/reports+json`, and the legacy `application/csp-report`),
answers `204`, and keeps only per-day counts and a few samples. URLs keep only their origin and path, user agents
keep only browser family and major version, and the access log is off. The container runs `read_only`, with
`cap_drop: [ALL]` and `no-new-privileges`, its code mounted `:ro` and its store in a named volume. Caddy forwards
only `POST`, with a 64 KB body cap. The sink limits posts per client in process, so that limit does not
share Cloudflare's single rate-limit rule with caption, scan and upload. The counts are read with a `summary`
command on the host, and nothing routes to them. `GET /api/csp-reports/` is refused at the edge (`405`); the
path is a POST target for browsers, not a read API.

These counts are not the go/no-go for enforcing Trusted Types (argus-studio#198). Anyone can post a report, so
a person reviews `summary` (its samples, and `--origin`, `--min-count`, `--min-version`) before that policy is
enforced. The sink does not flip enforcement on its own.

`apply.sh` installs the script outside the swapped stack tree, as it does the Caddyfile, and restarts the
container when the script changes.

## Consequences

- Good: no visitor data leaves the deployment, and the store holds counts, not records of visitors.
- Good: a change to the sink is a PR to `stack/` and an `argus-update`, gated by `check-cloud-init.sh` (posture,
  POST-only route), the smoke test (status codes, nothing identifying stored) and `tests/test_csp_sink.py`.
- Bad: halo now holds application code. `CLAUDE.md` says so, and the code stays standard-library only so that it
  needs no dependency management.
- Bad: the free plan allows one rate-limit rule. The sink keeps its own counter so a flood of reports does not
  spend the caption, scan and upload budget. The in-process limit is per client address as Cloudflare reports it.
- Bad: anyone can post fabricated reports. The per-client limit and a cap on distinct keys per day bound the store,
  but forged reports can still skew the counts. The `summary` filters (`--origin`, `--min-count`, `--min-version`)
  help separate real reports from forged ones; they do not prevent forgery. Enforcing Trusted Types is a person's
  decision after that review, not a threshold on these counts.

## When to revisit

- Another suite component needs a report sink, which makes option 2 worth its cost, or
- the sink grows past what one reviewable file can hold, or needs a dependency, or
- argus-studio#198 has decided and enforced, and reports should go to longer-term monitoring instead (Grafana on
  core).

## Sources

- smk762/argus-halo#35, smk762/argus-studio#224, smk762/argus-studio#198
- [Reporting API](https://www.w3.org/TR/reporting-1/), [CSP3 violation reports](https://www.w3.org/TR/CSP3/#reporting),
  [Trusted Types](https://www.w3.org/TR/trusted-types/)
