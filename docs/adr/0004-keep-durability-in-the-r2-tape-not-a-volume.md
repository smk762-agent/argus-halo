---
status: accepted
date: 2026-07-16
deciders: [smk762]
supersedes: []
superseded-by: []
tags: [storage, durability]
---

# 0004. Keep durability in the R2 tape, not a block volume

## Context and problem

Core's stores hold the tape after it is restored. The question was whether that data needs an `hcloud_volume` that
outlives the host.

## Decision drivers

- The tape is a build artifact with a long build time, not precious data: expensive to regenerate (GPU hours) but
  fully reproducible (ced6d27).
- It is about 2 GB on a 40 GB disk (ced6d27).

## Considered options

1. **No volume; durability lives in the R2 dump.** Chosen.
2. **`hcloud_volume` + `prevent_destroy`.** Rejected: for 2 GB on a 40 GB disk it would be theatre (ced6d27).

## Decision

No volume. Durability lives in the R2 dump, not in a block device. `prevent_destroy` sits on the R2 bucket instead
(`dns.tf`), which is where durability actually lives: a plain `terraform destroy` refuses rather than taking the one
artifact that costs GPU hours to regenerate (smk762/argus-halo#17).

## Consequences

- Good: a host is disposable, and core is rebuilt from the tape on first boot.
- Bad: replacing a host loses whatever its disk held that the tape does not (smk762/argus-halo#18 was one such loss;
  [ADR-0008](0008-fetch-service-definitions-not-user-data.md) is the answer to it).

## When to revisit

If the tape outgrows the root disk.

## Sources

- ced6d27, README "Design decisions", "Why no volume".
- smk762/argus-halo#17 (5ac4a26), `prevent_destroy` on the R2 bucket.
