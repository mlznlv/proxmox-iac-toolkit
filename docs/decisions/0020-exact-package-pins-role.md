# ADR 0020: Offer exact, held package pins as a small Ansible role

## Status

Accepted

## Context

[#160](https://github.com/mlznlv/proxmox-iac-toolkit/issues/160) records a repeated need. A guest role that installs a third-party package has to install one exact version, keep it held, refuse a surprise upgrade or downgrade, and restart a service only when it still runs an old binary. One consumer already uses the same logic from several independent roles, for unrelated packages. That is the demonstrated, repeatable need [#104](https://github.com/mlznlv/proxmox-iac-toolkit/issues/104) asks for before M7 selects a capability.

Ansible's own modules cover the parts and not the whole. `ansible.builtin.apt` installs `name=version`, but its options for held packages and downgrades are flags the caller must derive from the state of the guest. It does not hold a package again after a failed install, does not refuse a package that `dpkg` left half configured, and does not know which running service is older than its package. The `qemu_guest_agent` role asks for a package to be present at any version, so it is not a contract to extend: adding pins there would change the default behavior of a role that needs none.

This decision operates within [ADR 0001](0001-public-toolkit-private-deployment-boundary.md), [ADR 0002](0002-lifecycle-orchestration-ownership.md), [ADR 0004](0004-local-validation-task-ci-security-boundary.md) and [ADR 0017](0017-guest-distribution-extension-and-qualification.md).

## Decision

Add one Ansible role, `pinned_packages`, for Debian family guests with APT and systemd.

**Boundary.** For the packages a consumer names, the role owns the installed version, the `dpkg` hold, and the restart of the units the consumer names. It owns no repository source, no signing key, no service configuration and no choice of packages. It ships no package names, versions or units. Consumers own these, the order of the play and privilege escalation.

**Safety rules.**

- Compare versions by `dpkg` rules. An equal version installs nothing. A newer or unreadable installed version is always refused. An older one is refused unless the consumer allows the upgrade for that run.
- Refuse a package that `dpkg` left part way. Every refusal comes before the first change.
- Never change another held package, and never remove a package, to satisfy a pin.
- Hold every pinned package that is on the guest after an install, whether the install succeeded or not. Set a missing hold also when nothing has to be installed.
- Keep services from starting during the install. Before it, record which named units are active, and make sure that they are active afterwards, whether the install succeeded or not. Restart a running one only if it became active before its packages last changed. A unit that was not active before stays as it was. A masked unit is reported and never started or restarted. If it was active before and is not afterwards, the run fails.
- Fail the run if a named unit is `failed`, or still `activating` after a bounded wait, also in a later run without a change. This includes a masked unit.
- Check mode changes nothing. A pin whose source is not configured yet cannot be resolved in check mode. Only the consumer knows that a source is about to be added, so one more input lets the consumer say so. Such a pin is then reported. Without it, a pin that cannot be resolved fails check mode as it fails a real run.

**Use.** The role works on its own as one step. A consumer role that must act between the steps can use the check, the install and the restart separately. The role depends on no other role and no other role depends on it.

**Evidence.** Normal validation stays credential-free and needs no guest. A static contract check covers the boundary. Behavior tests run the role's tasks with stand-ins for the guest's commands and fictional packages. They prove the role's logic, not the behavior of real APT, `dpkg` or systemd. The target and that limit belong in [Compatibility](../compatibility.md). The pull request that adds the role adds this entry.

The exact interface belongs in the role's README. #104 stays open for the guest baseline: this decision selects one capability and no baseline.

## Consequences

- Consumers stop repeating the logic, and a correction reaches each of them through one revision change.
- A consumer whose guest already has the pinned versions, held, can adopt the role with no package change, and can go back to its own logic because a run that is not killed leaves no state of its own behind.
- A failed install is safe to retry: the pin stays held, a half-configured package is reported, and a stale service is still found by a later run.
- A killed run is different. A pin may have lost its hold. The next run sets it again, unless it refuses a package, for example one that the killed run left part way. Until a run has succeeded, the operator has to check the hold. A leftover `policy-rc.d` can keep blocking service starts by package scripts. The role cannot tell it from a file of the consumer, so the operator has to check for it, and remove it or put the consumer's own file back. A unit that the killed run left stopped counts as not active in the next run, so the operator has to check the named units too.
- An upgrade needs an explicit decision for each run, and a downgrade stays manual work.
- A freshly installed service does not run until the consumer starts it.
- The toolkit now maintains a role that reads `dpkg` and systemd state through commands, because no Ansible module offers these comparisons.
- `qemu_guest_agent` and the OpenTofu modules do not change.

## Alternatives considered

- **Leave it to consumers:** rejected. The need is demonstrated and the logic is generic. Small differences between copies are the reported problem.
- **Document a pattern:** rejected. Text cannot be tested, and each consumer would still copy and maintain the part that goes wrong, which is failure handling.
- **Extend `qemu_guest_agent`:** rejected. It would add inputs to a role that has none and tie unrelated packages to the guest agent.
- **Include repositories and signing keys:** rejected. Trust in a source is a consumer decision, and formats differ by vendor.
- **Use APT preferences instead of holds:** rejected. A preference guides APT's choice of a candidate. It does not refuse a different installed version, and it adds a file with its own lifecycle.
- **Support other package managers:** deferred. No need is demonstrated.
