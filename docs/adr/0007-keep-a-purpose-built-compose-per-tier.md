---
status: accepted
date: 2026-07-18
deciders: [smk762]
supersedes: []
superseded-by: []
tags: [compose, studio]
---

# 0007. Keep a purpose-built compose per tier, not argus-studio's

## Context and problem

[argus-studio](https://github.com/smk762/argus-studio) already ships suite compose orchestration, so the demo could
have reused it.

## Decision drivers

- Studio's compose is a single-host *developer* stack: `up --build` from sibling checkouts, profiles, a GPU override,
  source bind-mounts (b11a11e).
- The demo is deployment-shaped and different in kind: two hosts with a public/private split, pinned published images
  (no build context), Caddy terminating real TLS at the origin, and the core stores (postgres/qdrant/minio) bound to
  the private network. Studio's dev compose models none of these (b11a11e).

## Considered options

1. **A small, purpose-built compose per tier.** Chosen.
2. **Reuse argus-studio's root `compose.yaml`.** Rejected for the reasons above (b11a11e).

## Decision

The demo keeps its own compose per tier (`stack/demo/compose.yaml`, `stack/core/compose.yaml`) and consumes studio
only as the published `frontend` image. The suite images it references are tracked in smk762/argus-halo#2.

## Consequences

- Good: the compose files describe the deployment and nothing else.
- Bad: a service added to the suite is added here by hand (CLAUDE.md, "Adding a service").

## When to revisit

Not recorded.

## Sources

- b11a11e, "Point demo frontend at argus-studio; document compose decision".
- smk762/argus-halo#2, the suite images.
