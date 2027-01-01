# Project roadmap

## Current state

- **Current phase:** M7 — Reusable guest and service configuration
- **Milestone state:** M1 through M6 are complete. M6 delivered VLAN [#85](https://github.com/mlznlv/proxmox-iac-toolkit/issues/85), ordered additional attachments [#98](https://github.com/mlznlv/proxmox-iac-toolkit/issues/98), primary-attachment DHCP [#100](https://github.com/mlznlv/proxmox-iac-toolkit/issues/100), static IPv6 [#101](https://github.com/mlznlv/proxmox-iac-toolkit/issues/101) and an explicit consumer-owned VM DNS search domain [#132](https://github.com/mlznlv/proxmox-iac-toolkit/issues/132) under ADRs 0009, 0012–0014 and [0019](decisions/0019-explicit-vm-dns-search-domain.md), and LXC [#99](https://github.com/mlznlv/proxmox-iac-toolkit/issues/99) under [ADR 0015](decisions/0015-first-lxc-lifecycle-and-dns-contract.md). Retrospective Architecture audits in [#119](https://github.com/mlznlv/proxmox-iac-toolkit/issues/119) accept the DHCP and LXC merges, and correction [#112](https://github.com/mlznlv/proxmox-iac-toolkit/issues/112) recorded the consumption-minimum evidence [ADR 0016](decisions/0016-module-cli-minimum-and-evidence-policy.md) requires.
- **Implementation state:** [ADR 0020](decisions/0020-exact-package-pins-role.md) selects the first M7 capability, the `pinned_packages` role, specified in [#160](https://github.com/mlznlv/proxmox-iac-toolkit/issues/160). No other M7 Developer work is Ready. Corrective [#133](https://github.com/mlznlv/proxmox-iac-toolkit/issues/133) merged through [PR #134](https://github.com/mlznlv/proxmox-iac-toolkit/pull/134), outside milestone state.
- **Current blocker:** [#104](https://github.com/mlznlv/proxmox-iac-toolkit/issues/104) requires demonstrated demand and an accepted boundary for any other new guest capability. Additional VM data disks remain independently blocked in [#80](https://github.com/mlznlv/proxmox-iac-toolkit/issues/80).
- **Next action:** Beyond the `pinned_packages` role, compare proposals with the existing guest-agent role and the separate consumer example. Record the smallest justified extension or a decision to retain consumer ownership.

## Reuse and staged adoption

1. **Check the existing contract.** Start with [Using the toolkit](using.md) and the [consumer example](../examples/separate-consumer-repository/README.md). Compare supported inputs, defaults, ownership and upgrade behavior before adding another module or role.
2. **Assess gaps separately.** [#104](https://github.com/mlznlv/proxmox-iac-toolkit/issues/104) covers the guest baseline, and [ADR 0020](decisions/0020-exact-package-pins-role.md) settles exact package pins separately. [#158](https://github.com/mlznlv/proxmox-iac-toolkit/issues/158) assessed VM image and template ownership independently of M7, and [ADR 0023](decisions/0023-vm-template-preparation-ownership.md) proposes to leave the preparation of templates with the consumer. Neither assessment authorizes implementation. [ADR 0022](decisions/0022-encrypted-backup-role.md) proposes a role for encrypted backups outside the host. [ADR 0024](decisions/0024-proxmox-host-baseline-ownership.md) proposes to leave the first steps on a new Proxmox VE host, its package sources and checks, with the consumer. Neither proposal authorizes implementation. Keep [provider qualification](https://github.com/mlznlv/proxmox-iac-toolkit/issues/151) separate from adoption.
3. **Prove the public contract.** Require an accepted decision and focused specification for new behavior. Demonstrate compatibility, repeat use, failure handling and rollback with fictional fixtures. Keep existing defaults stable unless an approved migration explicitly changes them.
4. **Adopt one component at a time.** Consumers pin a reviewed revision and verify equivalence before retiring local logic. For managed resources, identify one owner and map any address changes. A pure refactor must plan no resource changes. For roles, check first use and an unchanged repeat. Consumers keep their plans, state, rollback records and deployment results private under the [publication boundary](../SECURITY.md#publication-boundary).

## Milestone sequence

1. M1 — Architecture and roadmap baseline
2. M2 — Reproducible development foundation
3. M3 — First reusable toolkit slice
4. M4 — Consumer-ready toolkit
5. M5 — First pre-release
6. M6 — Broader Proxmox infrastructure
7. M7 — Reusable guest and service configuration
8. M8 — Composition and ecosystem integration
9. M9 — Integration confidence and compatibility expansion
10. M10 — Release maturity and stable-readiness

## M1 — Architecture and roadmap baseline

**Goal:** Provide the durable decisions and approved plan required for implementation.

**Why:** Existing foundations and future public interfaces need authoritative architecture.

**Entry criteria:**

- Public project contract is approved.
- Current repository state is inventoried.

**Exit criteria:**

- Architecture overview and repository design are committed.
- Required foundational ADRs are accepted.
- Existing foundation work is reconciled with Architecture.
- The first Developer-executable work item can be selected without architectural guesswork.

**Architecture dependencies:** Repository structure and boundaries; high-level lifecycle ownership; tool and version policy; developer-environment model; validation and CI boundaries; ADR convention; public/private interface boundaries.

**Major deliverables:** Architecture overview, repository design, foundational ADRs and this approved roadmap.

**Risks / blockers:** Existing implementation may encode decisions that Architecture has not approved and may require adjustment.

**Deferred work:** Reusable toolkit components, consumer examples and releases.

## M2 — Reproducible development foundation

**Goal:** Make toolkit development and validation reproducible for contributors and maintainers.

**Why:** Component work needs an approved repository structure, repeatable tooling and consistent local and CI validation.

**Entry criteria:** M1 architecture is accepted and existing foundation artifacts have been assessed against it.

**Exit criteria:**

- Repository structure matches the approved design.
- A reproducible developer environment is available and documented.
- Local validation is documented and repeatable.
- Local validation and CI enforce equivalent expectations.
- Task entry points exist if approved as the workflow interface.
- Existing CI, Dependabot, templates and validation configuration are aligned with Architecture.
- Contributor, security and documentation-navigation foundations exist.

**Architecture dependencies:** Repository structure; developer-environment model; tool/version policy; local credential-handling boundaries; workflow interface; CI and testing strategy; contributor and security-documentation requirements.

**Major deliverables:** Aligned repository structure, reproducible developer environment, local validation workflow, local/CI parity and contributor documentation.

**Risks / blockers:** Existing validation may require revision. Developer tooling must not embed private credentials or personal configuration.

**Deferred work:** Live Proxmox testing, infrastructure apply and validation for components that do not yet exist.

## M3 — First reusable toolkit slice

**Goal:** Deliver the smallest architecture-approved reusable slice that provides real consumer value.

**Why:** The project becomes useful when a separate repository can consume a validated public capability.

**Entry criteria:** M2 is complete, Architecture has selected the first slice and its required platform and validation decisions exist.

**Exit criteria:**

- The approved slice is implemented and validated.
- A separate consumer can use it without private toolkit dependencies.
- Its public interface, limitations and maturity are documented.
- Public validation requires no private deployment access.
- Destructive or lifecycle-sensitive behavior is documented where applicable.

**Architecture dependencies:** Selection and boundaries of the first slice; relevant provider, module, role or coordinated-slice decisions; supported-platform policy; public-interface rules; testing and evidence requirements.

**Major deliverables:** First reusable toolkit slice, component documentation and relevant credential-free validation.

**Risks / blockers:** The slice may be OpenTofu-first, Ansible-first or coordinated; roadmap planning must not choose before Architecture. Public interfaces must not encode a private homelab.

**Deferred work:** Additional components, higher-level abstractions and capabilities without demonstrated consumer value.

## M4 — Consumer-ready toolkit

**Goal:** Make the initial toolkit slice understandable and practical to consume from a separate deployment repository.

**Why:** A reusable component needs a clear consumer workflow and public-safe guidance.

**Entry criteria:** The M3 slice is approved and validated, and the initial consumer contract is defined.

**Exit criteria:**

- A public-safe consumer example exists.
- Separate-repository consumption is documented.
- Required configuration interfaces are documented.
- A configuration/secrets interface is included where required by the approved consumer design.
- SOPS/age integration is documented if needed by that design.
- Getting Started and troubleshooting guidance exist.
- Optional live testing, if approved, remains isolated from normal public CI.

**Architecture dependencies:** Consumer composition model; examples strategy; configuration and secrets interfaces where required; compatibility expectations; optional integration-test design.

**Major deliverables:** Consumer example, Getting Started guide, configuration guidance, applicable secrets guidance and troubleshooting documentation.

**Risks / blockers:** Examples may accidentally create undocumented interfaces. Consumer material must not contain private deployment data.

**Deferred work:** Concrete private deployment configuration, mandatory live CI and integrations unrelated to the initial consumer workflow.

## M5 — First pre-release

**Goal:** Publish an immutable, documented pre-release for early consumers.

**Why:** Consumers need a reproducible version and clear maturity expectations.

**Entry criteria:** The M4 consumer workflow is validated and release and compatibility decisions are accepted.

**Exit criteria:**

- An immutable pre-release is published.
- Consumption instructions reference an immutable version.
- Changelog and compatibility information exist.
- Upgrade and migration expectations are documented.
- The release process is documented and validated.

**Architecture dependencies:** Versioning, compatibility, changelog, migration expectations and release process.

**Major deliverables:** First pre-release, changelog, compatibility statement, upgrade guidance and release documentation.

**Risks / blockers:** A release may create unsupported compatibility expectations and must match the approved architecture.

**Deferred work:** Stable 1.0 commitment, registry publication unless justified, automated deployment and broad toolkit expansion.

## M6 — Broader Proxmox infrastructure

**Goal:** Expand reusable OpenTofu capabilities beyond the initial Linux VM slice.

**Why:** Practical Proxmox deployments need more resource and networking patterns without importing one private environment into the toolkit.

**Entry criteria:** M5 is complete, demonstrated consumer needs are identified, and Architecture has accepted the boundaries and evidence requirements for the selected expansion.

**Exit criteria:**

- Architecture-approved additional VM patterns and LXC support are reusable, documented and validated.
- Storage and disk capabilities approved for demonstrated needs document lifecycle, replacement and destructive behavior.
- Approved network capabilities cover the required VLAN, multi-NIC, DHCP and IPv6 use cases without environment-specific defaults.
- Other Proxmox resources are added only where reusable consumer value is demonstrated.
- Public validation remains credential-free and compatibility claims match the evidence.

**Architecture dependencies:** Capability selection; provider and platform compatibility; resource, storage and network ownership; lifecycle and replacement behavior; public interfaces; validation and evidence requirements.

**Major deliverables:** Approved OpenTofu components, component documentation, focused public examples and credential-free validation.

**Risks / blockers:** Premature abstraction may produce monolithic interfaces. Storage and network changes can be destructive, and private-environment assumptions can become accidental defaults.

**Deferred work:** Guest and service configuration expansion, higher-level composition and live infrastructure evidence.

## M7 — Reusable guest and service configuration

**Goal:** Expand reusable Ansible capabilities beyond the initial guest-agent role.

**Why:** Consumers need repeatable guest and service configuration without turning the toolkit into an unbounded role catalog.

**Entry criteria:** M6 is complete, demonstrated consumer needs are identified, and Architecture has accepted the boundaries and evidence requirements for the selected guest and service capabilities.

**Exit criteria:**

- Approved common guest baseline and administration capabilities are independently reusable, documented and validated.
- Service roles exist only for demonstrated reusable needs.
- User or developer environment bootstrap is explicit, optional and limited to appropriate guest types; service-only and appliance guests are never included implicitly.
- Each capability documents prerequisites, lifecycle ownership, idempotency expectations and validation evidence.
- No capability assumes private inventory, secrets or topology.

**Architecture dependencies:** Capability selection; role boundaries; guest platform support; privilege and secrets boundaries; public interfaces; idempotency and evidence requirements.

**Major deliverables:** Approved Ansible roles, role documentation, focused public examples and credential-free validation.

**Risks / blockers:** Role-catalog sprawl, hidden distribution assumptions, excessive privilege and environment-specific behavior.

**Deferred work:** External-dotfiles integration, higher-level composition and live infrastructure evidence.

## M8 — Composition and ecosystem integration

**Goal:** Provide reusable composition patterns and optional ecosystem integrations without crossing lifecycle boundaries.

**Why:** Consumers need clear ways to combine toolkit capabilities while retaining control of deployment-specific state and choices.

**Entry criteria:** M6 and M7 capabilities are available, and Architecture has accepted the required handoff, composition and optional integration boundaries.

**Exit criteria:**

- Cross-component handoffs and lifecycle ownership remain explicit.
- Public examples demonstrate approved multi-component composition without hidden state or generated-inventory assumptions.
- Any external-dotfiles integration is generic, optional, disabled by default, configurable with a consumer-supplied repository and never used for secrets.
- Guest eligibility for dotfiles is explicit, and the consumer chooses the compatible repository without a toolkit recommendation or default.
- Ecosystem integrations remain optional and do not make the toolkit depend on a private deployment repository.
- Separate deployment repository patterns remain generic and public-safe.

**Architecture dependencies:** Composition and handoff contracts; dotfiles interface and enablement policy; guest eligibility; external revision and compatibility handling; security and validation requirements.

**Major deliverables:** Composition guidance, public examples, approved optional integrations and supporting documentation and validation.

**Risks / blockers:** Hidden coupling, duplicated lifecycle ownership, implicit inventory generation, ecosystem lock-in and accidental secret distribution.

**Deferred work:** Isolated live integration evidence and broader release maturity.

## M9 — Integration confidence and compatibility expansion

**Goal:** Add evidence-backed confidence for supported compositions and reference platforms.

**Why:** Credential-free validation proves contracts, but selected live evidence may be needed before broader compatibility claims are credible.

**Entry criteria:** M8 compositions are stable enough to test, and Architecture has accepted the scope and isolation model for any live validation.

**Exit criteria:**

- Compatibility claims are tied to documented evidence and explicit non-claims.
- Approved reference-platform evidence covers the selected reusable workflows.
- Any live testing is isolated, opt-in and separate from normal credential-free public CI.
- Credential custody, triggering, cleanup, failure handling and cost boundaries are documented for live validation.
- Troubleshooting guidance reflects observed integration behavior.

**Architecture dependencies:** Reference-platform scope; credential custody; test triggers and isolation; infrastructure ownership; cleanup and failure behavior; compatibility evidence thresholds.

**Major deliverables:** Integration evidence, compatibility documentation, isolated opt-in validation where approved, and evidence-based troubleshooting guidance.

**Risks / blockers:** Credential exposure, test flakiness, infrastructure cost, incomplete cleanup and compatibility overclaims.

**Deferred work:** Mandatory live public CI and stable-release commitments not supported by evidence.

## M10 — Release maturity and stable-readiness

**Goal:** Make ongoing releases predictable and determine whether the toolkit is ready for a stable compatibility commitment.

**Why:** Broader use requires repeatable releases, understandable changes and evidence-based compatibility expectations.

**Entry criteria:** M9 evidence is available and Architecture has accepted the required release, versioning and compatibility policies.

**Exit criteria:**

- Public interfaces and supported compatibility are versioned and documented.
- Releases, changelogs and migration guidance are repeatable.
- Upgrade expectations and compatibility non-claims are explicit.
- Project maintenance and open-source contribution paths support continued releases.
- A stable-readiness assessment records whether a 1.0 commitment is justified; no stable release is implied by this milestone.

**Architecture dependencies:** Versioning; release channels; compatibility guarantees and non-guarantees; changelog and migration policy; upgrade expectations; distribution and release mechanics.

**Major deliverables:** Repeatable releases, maintained compatibility information, migration guidance, contributor-facing release documentation, maturity and discoverability guidance, and a stable-readiness assessment.

**Risks / blockers:** Premature compatibility commitments, unsupported upgrade promises and release maintenance burden.

**Deferred work:** A 1.0 release until evidence and maintenance capacity justify its guarantees.

## Architecture prerequisites

### Foundational architecture baseline

Architecture must provide:

- approved repository structure and boundaries;
- high-level lifecycle ownership;
- developer-environment and tool-version policies;
- local workflow, validation and CI boundaries;
- public/private interface rules;
- ADR structure and decision-recording convention;
- assessment of existing CI and safety foundations against those decisions.

This is Architecture-owned and is not a Developer implementation ticket.

### Later prerequisites

- **First slice:** its scope, public boundary and relevant provider, platform, validation and evidence requirements.
- **Consumer:** consumption model, examples contract, required configuration/secrets interfaces and optional live-test needs.
- **Capability expansion:** selected Proxmox, guest and service boundaries, lifecycle behavior and evidence requirements.
- **Composition and ecosystem:** cross-component handoffs, optional integrations and public/private boundaries.
- **Integration confidence:** reference-platform scope, live-test isolation and evidence thresholds.
- **Release:** versioning, compatibility, changelog, migration and release decisions.

## Near-term Developer work

The `pinned_packages` role in [#160](https://github.com/mlznlv/proxmox-iac-toolkit/issues/160) is the only selected M7 work, under [ADR 0020](decisions/0020-exact-package-pins-role.md). Any other implementation requires the [M7 entry criteria](#m7--reusable-guest-and-service-configuration) and a focused specification for the selected capability. Issue-level specifications and execution state live in GitHub.

## Deferred from current execution

The following remains outside current executable work. Later milestones describe intended outcomes only; implementation still requires accepted Architecture and focused Issues.

- Additional VM data disks while Issue #80 remains blocked, other Proxmox expansion without demonstrated reusable need, and Ansible expansion beyond the first validated slice and capabilities accepted under M7.
- Generic dotfiles integration.
- Live Proxmox testing outside an approved isolated path.
- Stable 1.0 compatibility commitment.
- Automated infrastructure apply.
- Concrete private deployment configuration.
- Registry publication.
- Higher-level composition abstractions.
- Additional providers or virtualization platforms.
