---
status: accepted
date: 2026-07-16
deciders: [smk762]
supersedes: []
superseded-by: []
tags: [topology, security]
---

# 0001. Split the demo across two hosts, public and private

## Context and problem

The whole demo fits on one host: the tape is ~600 images, under 2 GB of blobs, a few thousand lineage rows, and
roughly 2.5 MB of Qdrant vectors. But the demo tier exposes curator's `/scan/folder` to the internet, and on one host
a compromise there lands next to the database.

## Decision drivers

- Blast radius: a compromise of the public tier should not land on the database (ced6d27, README "Design decisions").
- Not capacity, and not protecting state: both fit one host (ced6d27).

## Considered options

1. **Two hosts: a public demo host and a private core host.** Chosen.
2. **One host.** It fits, but puts the internet-facing scan route beside the stores (ced6d27).

## Decision

Two hosts. Postgres, Qdrant and MinIO bind to core's private address only. Hetzner firewalls filter the public
interface exclusively, so the stores are unreachable from outside by construction rather than by a rule that could be
edited wrong. `tests/security.tftest.hcl` and `scripts/check-cloud-init.sh` hold this (CLAUDE.md, "Must never happen").

## Consequences

- Good: a compromise of the demo tier does not reach the stores' host.
- Bad: a second host to pay for and keep converged.

## When to revisit

Not recorded.

## Sources

- ced6d27, README "Design decisions", "Why two hosts, when it all fits on one".
- smk762/argus-halo#36, which moved the entry to `docs/decisions.md`.
