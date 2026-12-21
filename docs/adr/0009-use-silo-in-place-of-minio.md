---
status: accepted
date: 2026-11-24
deciders: [smk762]
supersedes: []
superseded-by: []
tags: [storage, dependencies]
---

# 0009. Use Silo as the object store in place of MinIO

## Context and problem

MinIO's community edition went source-only in October 2025, then into maintenance, and its repository was archived in
April 2026. The images this repo pinned no longer pull.

## Decision drivers

- The pinned images are gone (smk762/argus-halo#36).
- Nothing about the tape needs a different store, so the replacement should keep the S3 API and the `MINIO_*`
  environment (smk762/argus-halo#36).

## Considered options

1. **[Silo](https://github.com/pgsty/silo), an AGPL fork of MinIO.** Chosen: it keeps the S3 API, `MINIO_*`
   environment, health and metrics paths.

Other stores are not recorded as considered.

## Decision

The stack runs Silo. The service is still called `minio` in compose because clients and scrape targets address it by
that name.

## Consequences

- Good: the tape, the clients and the scrape config did not change.
- Bad: trusting a small third-party maintainer, which is acceptable for a private-network store whose contents can be
  rebuilt from R2.

## When to revisit

Not recorded.

## Sources

- smk762/argus-halo#36 (edcb09e), "Refresh for the current suite: pins, tests, hardening, docs, project page".
