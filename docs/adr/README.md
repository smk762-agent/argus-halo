# Architecture decision records

Why argus-halo's infrastructure is shaped this way, one decision per file, in the MADR format of
[argus-cortex ADR-0001](https://github.com/smk762/argus-cortex/blob/dev/docs/adr/0001-record-architecture-decisions.md).
Suite-wide decisions live in argus-cortex's `docs/adr/`. For the overview see the [README](../../README.md).

Start a new record from
[cortex's template](https://github.com/smk762/argus-cortex/blob/dev/docs/adr/0000-template.md) with the next free
number, and add it to this table. An accepted ADR is never edited: a change of mind is a new ADR that supersedes it,
and only the old one's `status` and `superseded-by` change. An agent may draft an ADR; a person accepts it.

| ADR | Title | Status | Date |
|---|---|---|---|
| [0001](0001-split-the-demo-across-two-hosts.md) | Split the demo across two hosts, public and private | accepted | 2026-07-16 |
| [0002](0002-replay-recorded-gpu-work-no-gpu-host.md) | Replay recorded GPU work instead of provisioning a GPU | accepted | 2026-07-16 |
| [0003](0003-keep-the-full-suite-on-two-cx23-read-only.md) | Keep the full suite on 2 × CX23 by serving it read-only | accepted | 2026-07-21 |
| [0004](0004-keep-durability-in-the-r2-tape-not-a-volume.md) | Keep durability in the R2 tape, not a block volume | accepted | 2026-07-16 |
| [0005](0005-use-hetzner-cloud-not-the-spare-ovh-box.md) | Use Hetzner cloud hosts, not the spare OVH dedicated box | accepted | 2026-07-16 |
| [0006](0006-proxy-through-cloudflare-full-strict-tls.md) | Proxy through Cloudflare, with zone TLS pinned to Full (strict) | accepted | 2026-07-16 |
| [0007](0007-keep-a-purpose-built-compose-per-tier.md) | Keep a purpose-built compose per tier, not argus-studio's | accepted | 2026-07-18 |
| [0008](0008-fetch-service-definitions-not-user-data.md) | Fetch service definitions from `stack/`, not `user_data` | accepted | 2026-07-24 |
| [0009](0009-use-silo-in-place-of-minio.md) | Use Silo as the object store in place of MinIO | accepted | 2026-11-24 |
| [0010](0010-no-octopus-deploy-while-the-stack-is-down.md) | Do not deploy through Octopus Deploy while the stack is down | accepted | 2026-11-28 |
| [0011](0011-caddy-holds-the-service-tokens.md) | Caddy holds the service tokens and sends them on the writes it routes | proposed | 2026-12-09 |
| [0012](0012-host-the-csp-report-sink-in-halo.md) | Run the CSP report sink as a stdlib script in `stack/demo/`, on a stock image | proposed | 2026-12-17 |
