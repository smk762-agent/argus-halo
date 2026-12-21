---
status: accepted
date: 2026-07-16
deciders: [smk762]
supersedes: []
superseded-by: []
tags: [edge, tls, security]
---

# 0006. Proxy through Cloudflare, with zone TLS pinned to Full (strict)

## Context and problem

The demo host is public. Its origin address, its TLS and the probes it attracts all need an answer.

## Decision drivers

- Hide the origin address, terminate edge TLS, absorb probes (ced6d27).
- Caddy holds a real certificate at the origin. Anything less than Full (strict) either talks plaintext to an origin
  that redirects to HTTPS (Flexible, an infinite loop) or skips validating the certificate it asked us to install
  (smk762/argus-halo#17).

## Considered options

1. **Cloudflare proxied, SSL mode Full (strict), set by Terraform.** Chosen.
2. **Setting the SSL mode by hand.** Rejected: it's Terraform's to hold, not a checklist item (smk762/argus-halo#17).

An unproxied origin is not recorded as considered.

## Decision

DNS is proxied through Cloudflare. The zone's SSL mode is pinned to **Full (strict)** in `dns.tf`.
`tests/security.tftest.hcl` fails if the origin is opened unproxied or zone TLS is weakened (CLAUDE.md, "Must never
happen").

## Consequences

- Good: the origin address is hidden and the edge-to-origin hop is validated TLS.
- Bad: the deployment depends on Cloudflare.

## When to revisit

Not recorded.

## Sources

- ced6d27, README "Design decisions", "Why Cloudflare proxied".
- smk762/argus-halo#17 (5ac4a26), the SSL mode moved into `dns.tf`.
