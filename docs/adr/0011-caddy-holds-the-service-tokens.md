---
status: proposed
date: 2026-12-09
deciders: [smk762]
supersedes: []
superseded-by: []
tags: [security, tokens, caddy]
---

# 0011. Caddy holds the service tokens and sends them on the writes it routes

## Context and problem

argus-cortex 0.20.0 added service tokens
([cortex ADR-0012](https://github.com/smk762/argus-cortex/blob/dev/docs/adr/0012-services-bind-loopback-by-default-write-routes-need-a-service-token-off-loopback.md)). lens, curator
and forge now refuse every write (any method but `GET`, `HEAD`, `OPTIONS`) without
`Authorization: Bearer <token>`: `ARGUS_LENS_API_TOKEN`, `ARGUS_CURATOR_API_TOKEN` and `ARGUS_FORGE_API_TOKEN`. With
the token unset, a service that listens beyond loopback answers every write with `503`. Every container here listens
on `0.0.0.0`, because Caddy reaches it across the compose network.

The demo is read-only in what it keeps, not in what a visitor may send. Captioning (`POST /api/lens/caption`),
scanning and uploading (`/api/curator/scan/folder`, `/upload`) and the forge config dry-run (`POST /api/forge/config`)
are the interactive part of the demo. Edge refusals, the services' own read-only switches, `:ro` mounts and the
`waf.tf` rate limit keep those writes harmless. Visitors have no token, and the demo has no login to give them one.

## Decision drivers

- Once the pins pass the token release, the demo's interactive writes must keep working.
- No new write may become possible. The edge refusals (`@admin`, `@offlimits`, `@delete`, body caps) stay the
  only route in.
- Each container holds only the secrets it uses (#15).
- Changing `.env` changes `user_data`, which replaces the host. The tokens should go in once, not on each pin
  bump.

## Considered options

1. **Leave the tokens unset.** Every write to lens, curator and forge answers `503`. This is the simplest option and
   the strictest read-only posture, but it takes captioning, scanning, upload and the config dry-run out of the demo.
   That change belongs in its own decision, not in a side effect of a dependency bump.
2. **Generate a token per service and have Caddy send it.** `random_password` generates each token. Each service
   receives only its own token. Caddy receives all three and sets `Authorization` on the route to the matching
   service, after the refusals.
3. **Give visitors a token.** The token would then be a public value, which defeats its purpose.

## Decision

Option 2. Terraform generates one token per service with `random_password`, renders it into the demo `.env`, and
compose hands each service its own token and Caddy all three. Each `/api/<service>/*` route sends
`header_up Authorization "Bearer {env.ARGUS_<SERVICE>_API_TOKEN}"`, which replaces any `Authorization` header a
client sends. `{env.*}` is read at request time, so the token never appears in Caddy's adapted config.

What a visitor can do is unchanged: a write the edge allows reaches the service authorized, and a write the edge
refuses never reaches it. The gain is behind the edge: no other container on the compose network (frontend, quarry,
proof, atlas) can write to lens, curator or forge directly, for example to lens's `/v1` or `/caption/url`, which
`@offlimits` refuses at the edge.

`ARGUS_PLAIN_HTTP_KEY_HOSTS` is not set. That allow-list governs argus-cortex clients that send a token, and no
cortex client in this deployment sends one. Caddy adds the header itself, over the compose network.

## Consequences

- Good: the demo behaves the same before and after the token release. Pins from before the release ignore the
  header and the variable, so this lands ahead of the pin bumps.
- Good: `check-cloud-init.sh` asserts who holds each token and that each route sends only its own; the smoke test
  checks the containers and, on a pin that reports `api_token_required`, that a write without the token gets
  `401` behind the edge.
- Bad: Caddy holds three write credentials. If Caddy is compromised, so is every write path, but Caddy already
  decides which writes reach the services.
- Bad: the tokens are new `.env` keys, so this change replaces the demo host on the next apply. The stack is not
  running ([ADR-0010](0010-no-octopus-deploy-while-the-stack-is-down.md)), so the replacement costs nothing now.
  Rotating a token later is also a host replacement.

## When to revisit

- The demo drops its interactive writes (option 1 becomes the simpler answer), or
- a caller inside the deployment starts sending a token itself (set `ARGUS_PLAIN_HTTP_KEY_HOSTS` for its compose
  host names), or
- the tokens move out of `user_data`.

## Sources

- [argus-cortex ADR-0012](https://github.com/smk762/argus-cortex/blob/dev/docs/adr/0012-services-bind-loopback-by-default-write-routes-need-a-service-token-off-loopback.md)
- smk762/argus-lens#242 (lens ADR 0020), smk762/argus-curator#287, smk762/argus-forge#97
