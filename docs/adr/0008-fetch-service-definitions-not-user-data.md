---
status: accepted
date: 2026-07-24
deciders: [smk762]
supersedes: []
superseded-by: []
tags: [deploy, cloud-init]
---

# 0008. Fetch service definitions from `stack/`, not `user_data`

## Context and problem

`hcloud_server.user_data` is ForceNew, so anything living there can only change by replacing the host, and the things
that change most (image pins, Caddy routes, monitoring configs) were exactly what lived there. That inverted the pins'
own rationale: the Grafana pin protects a version-bound data volume, and bumping it destroyed that volume
(smk762/argus-halo#18).

## Decision drivers

- A pin bump or route edit must not replace a host or lose its volumes (smk762/argus-halo#18).

## Considered options

1. **`user_data` carries only config and a fetcher; the structural files are fetched from the repo.** Chosen.
2. **Keep the definitions in `user_data`.** Rejected: every edit replaces the host (smk762/argus-halo#18).

## Decision

`user_data` carries only config (`.env`, `deploy.env`) and a tiny fetcher (`argus-update`). The structural files live
in [`stack/`](../../stack/) and are fetched at boot and on demand from the tracked ref (`stack_ref`, default `main`).
A pin bump is a merge to `dev`, a fast-forward of `main` (see [Branches](../../README.md#branches)), plus running
`argus-update` on the host. See runbook §4b. `scripts/check-cloud-init.sh` limits `write_files`, and
`scripts/check-plan.py` fails a `user_data` value edit that is not labelled `replace-hosts`.

## Consequences

- Good: volumes, certificates and the host's IP survive an update.
- Bad: advancing `main` **is** the deploy channel, and first boot depends on GitHub being reachable.

## When to revisit

Not recorded.

## Sources

- smk762/argus-halo#18, the lost Grafana volume.
- smk762/argus-halo#23 (c830bc1), "Move the service definitions out of user_data: fetched stack/, in-place updates".
