---
status: accepted
date: 2026-07-16
deciders: [smk762]
supersedes: []
superseded-by: []
tags: [compute, gpu]
---

# 0002. Replay recorded GPU work instead of provisioning a GPU

## Context and problem

Parts of the suite's pipeline need a GPU. A public demo that ran them live would need a GPU host.

## Decision drivers

- The real pipeline's output is already captured: cortex's lineage store records
  `source_asset → caption → human_edit → dataset_membership`, and that DAG *is* the recording (ced6d27).
- `argus-curator[server]` never needed a GPU; the `gpu` extra is only for optional detectors and embeddings (ced6d27).

## Considered options

1. **Run the GPU work once on local hardware and replay it.** Chosen.
2. **Simulate the GPU operations.** Rejected: GPU operations are re-enacted, not simulated; the demo replays genuine
   captured output (ced6d27).

A GPU host is not recorded as considered here; [ADR-0003](0003-keep-the-full-suite-on-two-cx23-read-only.md) records
that none is provisioned.

## Decision

No GPU. The real pipeline runs once on local hardware, and the demo replays what it recorded. CPU paths (curator
scans, dedup, export) run live. `scripts/check-cloud-init.sh` refuses a GPU image (`-train`, `-score`, `-gpu`).

## Consequences

- Good: no GPU host to provision or pay for, and what the demo shows is real output.
- Bad: the GPU steps on the demo are a recording, not a live run.

## When to revisit

Not recorded here; see [ADR-0003](0003-keep-the-full-suite-on-two-cx23-read-only.md).

## Sources

- ced6d27, README "Design decisions", "Why no GPU".
- smk762/argus-halo#36, which moved the entry to `docs/decisions.md`.
