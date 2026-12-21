---
status: accepted
date: 2026-11-28
deciders: [smk762]
supersedes: []
superseded-by: []
tags: [deploy, octopus]
---

# 0010. Do not deploy through Octopus Deploy while the stack is down

## Context and problem

argus-iris now deploys through Octopus Deploy (smk762/argus-iris#65). The question was whether halo, which deploys
most of the suite to one place, should follow.

## Decision drivers

All from smk762/argus-halo#53:

- **There is nothing to deploy to.** The stack is not running and the public demos are static. With no hosts up,
  Octopus would be a pipeline with nothing at the end.
- **The infrastructure half is already covered.** State, plans and run history are in HCP Terraform. Moving Terraform
  into Octopus swaps one tool for another and adds nothing.
- **A Tentacle cuts against halo's design.** The demo host is public and disposable. A Tentacle is a root agent that
  takes commands from a cloud service, and it would need a registration secret in `user_data`: attack surface and a
  secret on the one host built to have neither.
- **It would show less than iris already does.** The suite is better served by halo showing Terraform, realms showing
  Kubernetes and iris showing Octopus than by two Octopus projects.
- **Cost.** A second project deepens the dependence on a paid product before its ongoing price is known.

## Considered options

1. **Stay on HCP Terraform plus the in-place update of [ADR-0008](0008-fetch-service-definitions-not-user-data.md).**
   Chosen while the stack is down.
2. **Octopus for the whole deployment, Terraform included.** Rejected for the reasons above.
3. **A narrow slice: Octopus for the service-version rollout only.** Deferred until the stack is live. It is what
   argues for Octopus: halo is the common deploy package, and the valuable pipeline is release orchestration across
   projects (a new image, the pin updated in a staging copy, `scripts/smoke-demo.py` as the gate, an approval, the live
   host updated), which iris does not show.

## Decision

No Octopus Deploy integration while the stack is down. If the stack goes live, take the narrow slice only: keep
Terraform and HCP Terraform for the infrastructure, use Octopus for the service-version rollout with the smoke test as
the verify step, and keep Tentacles off the public host (reach it over SSH from the private core host, or run the
deploy steps from a worker there).

## Consequences

- Good: no agent or registration secret on the public host, and no second paid project.
- Bad: release orchestration across the suite's projects stays a merge and a manual in-place update.

## When to revisit

- The stack is running again, or
- version bumps to the demo become frequent enough that a merge and an in-place update is the slow part, or
- there is a second environment to promote between.

## Sources

- smk762/argus-halo#53, "Decision record: Potential Octopus Deploy integration across suite (deferred)".
- smk762/argus-iris#65, the iris Octopus deployment.
