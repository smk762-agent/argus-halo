---
status: accepted
date: 2026-07-21
deciders: [smk762]
supersedes: []
superseded-by: []
tags: [compute, sizing]
---

# 0003. Keep the full suite on 2 × CX23 by serving it read-only

## Context and problem

Quarry, forge, proof and atlas joined the demo. The question was whether the demo CX23 holds the full suite, or
whether a larger or GPU host is needed (smk762/argus-halo#10).

## Decision drivers

- The deciding weight is proof: its `[score]` stack pulls torch and insightface, several GB of image and a
  resident-memory tax a CX23 can't absorb alongside the rest (smk762/argus-halo#12).
- Cost: 2 × CX23 is about €12/mo (€5.49 each plus €0.50 per IPv4, excluding VAT) (c9749c3).

## Considered options

1. **Read-only/replay for the added services, on the same 2 × CX23.** Chosen.
2. **Live training, eval or bake.** Rejected as a re-scope, not a resize (smk762/argus-halo#12).

## Decision

Quarry, forge, proof and atlas run **read-only/replay**: no live training, no live eval and no live bake. The
footprint stays 2 × CX23 and no GPU host is provisioned. The demo's proof image ships **without** the scorer and
serves canned reports instead (smk762/argus-proof#45). Atlas is the GDAL image (about 190 MB compressed, no torch);
`POST /bake` stays 403. Same posture as [ADR-0002](0002-replay-recorded-gpu-work-no-gpu-host.md): the GPU work is
replayed from what the real run recorded, not recomputed on the demo box. `scripts/smoke-demo.py` probes the refusals.

## Consequences

- Good: the full suite is shown at the cost of the two-service demo.
- Bad: no live `/forge run`, `/proof` eval or `/atlas` bake.

## When to revisit

Only if live `/forge run`, live `/proof` eval, or live `/atlas` bake becomes a demo requirement, and that's a
re-scope, not a resize.

## Sources

- smk762/argus-halo#10, the sizing question; smk762/argus-halo#12 (574eb86), the recorded posture.
- smk762/argus-proof#45, the scorer-free proof image.
- smk762/argus-halo#36 (edcb09e), atlas joining; c9749c3, the cost including IPv4.
