---
status: accepted
date: 2026-07-16
deciders: [smk762]
supersedes: []
superseded-by: []
tags: [hosting, reproducibility]
---

# 0005. Use Hetzner cloud hosts, not the spare OVH dedicated box

## Context and problem

A spare OVH RISE-1 (Xeon-E 2386G, 64 GB ECC) was available at zero marginal cost and is far better hardware than two
CX23s.

## Decision drivers

- The workload cannot use 64 GB: Postgres holds metadata, Qdrant holds ~2.5 MB, MinIO is disk-bound (ced6d27).
- Infrastructure pinned to a specific box nobody else owns can't be reproduced by a stranger (ced6d27).

## Considered options

1. **Hetzner cloud hosts created by Terraform.** Chosen.
2. **The spare OVH RISE-1.** Rejected on the two counts above; the second is the more important (ced6d27).

## Decision

The stack runs on hosts anyone can create. `git clone && terraform apply` is the point.

## Consequences

- Good: a stranger can reproduce the deployment.
- Bad: it costs money each month where the spare box cost nothing, on weaker hardware.

## When to revisit

Not recorded.

## Sources

- ced6d27, README "Design decisions", "Why not the OVH dedicated box".
