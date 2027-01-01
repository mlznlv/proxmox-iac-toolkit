# ADR 0024: Leave the baseline of a new Proxmox VE host with the consumer

## Status

Proposed

## Context

[#161](https://github.com/mlznlv/proxmox-iac-toolkit/issues/161) describes steps that a consumer repeats by hand after a standard installation of Proxmox VE: choose the package sources that match the subscription, install a few exactly pinned packages, and confirm that the version, storages and bridges are the expected ones. It asks whether to leave these steps to consumers, document them as a pattern, or offer them as a role `proxmox_host_baseline`.

**The public repository shows no repeated use.** A search of its tracked files and commit history at `e147f99` found no module, role, example or procedure that configures a Proxmox VE host. #161 is one described need, and it names no logic that is already repeated.

The closest shipped contract is the [`pinned_packages`](../../ansible/roles/pinned_packages/README.md) role of [ADR 0020](0020-exact-package-pins-role.md). It covers exact pins, and it leaves package sources, signing keys and the choice of packages to the consumer.

This decision operates within [ADR 0001](0001-public-toolkit-private-deployment-boundary.md), [ADR 0002](0002-lifecycle-orchestration-ownership.md), [ADR 0004](0004-local-validation-task-ci-security-boundary.md), [ADR 0017](0017-guest-distribution-extension-and-qualification.md) and [ADR 0018](0018-isolated-live-validation-path.md).

Statements about Proxmox VE come from its documentation at commit `a253d3b`, read on 2027-01-01. No tool was run on a host. [Not checked](#not-checked) lists what this leaves open.

### What the documentation says

- The `pve-enterprise` source is [enabled by default and needs a valid subscription key][enterprise]. It can be disabled with `Enabled: no`. The `pve-no-subscription` source needs no key and is [not recommended for production servers][no-subscription].
- Storage configuration is [one file that all nodes of a cluster share][storage], and Proxmox VE can [report the status of each storage][storage-status].
- Network configuration is in [`/etc/network/interfaces`][network]. Changes made in the web interface are [staged in a second file until they are applied][network-pending], so what is written and what is active can differ.
- Updates have to be installed with a [full upgrade, which can remove packages to satisfy dependencies][updates].

### The three ways

| | Effort for the consumer | Maintenance for the Toolkit | Testable without a credential |
| --- | --- | --- | --- |
| **Leave it to consumers** | Highest: each writes the sources and the checks, and finds missed steps alone | None beyond the `pinned_packages` role | Nothing new. The pin role's tests keep covering its logic |
| **Document a pattern** | High: each still writes and tests the steps, with a list to follow | Low to medium: the text has to follow Proxmox VE releases | Links, wording and the syntax of fragments. Not that the steps work |
| **Role `proxmox_host_baseline`** | Lowest: state the subscription choice, the expected values and the pins | Highest: interface, tests, each Proxmox VE release, and code that changes where a host gets its packages | The role's logic against files and stand-ins. Not what a real host reports or how it updates |

## Decision

**Leave these steps to consumers.** The Toolkit adds neither a role nor a documented pattern for them. The reasons, in order:

1. The repository shows no repeated use, so there is not enough evidence for a shared implementation.
2. Little is left to share. Exact pins already have a role. The sources are a few short files, and the checks compare with values that only the consumer knows.
3. The parts that depend on the host cannot be shown today. The live path of ADR 0018 is not implemented, its first catalog has no host scenario, and it grants no write privilege on a node's system configuration.

No milestone covers a host role either: M7 is about guests and services, so it would first need a roadmap change.

This record authorizes no implementation and no live validation.

**What reopens the question.** A second public, sanitized use case in an Architecture issue that agrees with #161 on the package sources, the checks and the behavior on failure. The question then gets a new record, and an accepted one leads to its own issue for the smallest next step.

### Boundary

Whoever owns the steps, this subject is **package sources and checks only**. It includes no storage, network, firewall, cluster, user or VM changes. Storages and bridges are read and compared, never changed.

Installing Proxmox VE, clusters, Ceph, certificates, remote access, API tokens and hardware settings are outside it too.

### Relation to exact pins and the guest baseline

- A later host role would reuse `pinned_packages` ([#160](https://github.com/mlznlv/proxmox-iac-toolkit/issues/160)) and not copy its logic. ADR 0020 says that no other role depends on it, so the consumer's play would order the steps: checks, then sources, then pins.
- ADR 0020 leaves sources and keys to the consumer, and it rejects them as part of the pin role. In check mode, a pin that depends on a source not yet added needs `pinned_packages_sources_pending`.
- The pin role's declared target is a [Debian family guest](../compatibility.md), not a Proxmox VE host. Its use on a host is not qualified.
- [#104](https://github.com/mlznlv/proxmox-iac-toolkit/issues/104) covers the guest baseline. This record selects and reorders nothing there.

### Behavior a later implementation would have to specify and test

All tests use fictional values. None exists, and this record adds none.

| Behavior | What a container or mocks can show | What needs a real host |
| --- | --- | --- |
| An unexpected Proxmox VE version stops the run with a clear message before any change. Nothing is repaired | The comparison, the message, and that no later task runs | What a real installation reports as its version |
| An unexpected storage stops the run in the same way | The same, with fictional answers, including a missing and an inactive storage | What a real host reports for each storage type |
| An unexpected bridge stops the run in the same way | The same, with fictional answers, including a staged change that is not applied | That the answers match the bridges that are really active |
| Sources of a subscription are not touched unless the consumer asks for it | Without the request, the source files stay identical. With it, only the requested entries change | Which files a real installer leaves, and access with a real subscription |
| Check mode changes nothing | Files compared before and after, and no changing command called | That no read on a real host has a side effect |
| A second run reports no change | A repeated run on the container's files | The same after real changes of sources and packages |

Evidence from a real host could come only from a path like the one in ADR 0018. A host scenario would need a new ADR.

## Consequences

If the record is accepted:

- Consumers keep choosing their sources and expected values, and each of them repeats the work. A step that one of them finds does not reach the others.
- A consumer can already use Ansible's own modules, and may try `pinned_packages` on a host, where it is not qualified.
- The Toolkit takes on no code that changes where a host gets its packages.
- Existing roles, compatibility statements, usage guidance and the order of #104 do not change.

Until then nothing changes either.

## Alternatives considered

- **Document a pattern:** not recommended now. It would publish steps that the Toolkit has not tested, for a need that is described once. It is the sensible fallback if the maintainer rejects this record.
- **Role `proxmox_host_baseline`:** not recommended. It lacks evidence of repeated use, and its host-dependent behavior has no evidence path today.
- **Extend `pinned_packages` with sources and checks:** rejected. ADR 0020 excludes sources from it, and host checks would tie a guest role to Proxmox VE.

## Not checked

- No command was run on a Proxmox VE host, and nothing was installed.
- Which source files and entries a real installer leaves, including those for Ceph.
- How the version, the storages and the bridges are best read. A later issue chooses this.
- What a full upgrade does when a held package stands in the way of a Proxmox VE update.
- Whether `pinned_packages` works on a Proxmox VE host.
- Whether the OpenTofu provider that the modules use can manage package sources.
- The needs of consumers that are not recorded in the repository's files and history. Other issues and discussions were not searched.

## Sources

- Proxmox VE documentation, commit `a253d3b`: [enterprise source][enterprise], [no-subscription source][no-subscription], [storage configuration][storage], [storage status][storage-status], [network configuration][network], [applying network changes][network-pending], [system software updates][updates]

[enterprise]: https://github.com/proxmox/pve-docs/blob/a253d3b3f2488a87286ff0e4b444b75ef9c2a970/pve-package-repos.adoc?plain=1#L96-L124
[no-subscription]: https://github.com/proxmox/pve-docs/blob/a253d3b3f2488a87286ff0e4b444b75ef9c2a970/pve-package-repos.adoc?plain=1#L126-L145
[storage]: https://github.com/proxmox/pve-docs/blob/a253d3b3f2488a87286ff0e4b444b75ef9c2a970/pvesm.adoc?plain=1#L150-L153
[storage-status]: https://github.com/proxmox/pve-docs/blob/a253d3b3f2488a87286ff0e4b444b75ef9c2a970/pvesm.adoc?plain=1#L477-L479
[network]: https://github.com/proxmox/pve-docs/blob/a253d3b3f2488a87286ff0e4b444b75ef9c2a970/pve-network.adoc?plain=1#L8-L14
[network-pending]: https://github.com/proxmox/pve-docs/blob/a253d3b3f2488a87286ff0e4b444b75ef9c2a970/pve-network.adoc?plain=1#L33-L40
[updates]: https://github.com/proxmox/pve-docs/blob/a253d3b3f2488a87286ff0e4b444b75ef9c2a970/system-software-updates.adoc?plain=1#L8-L19
