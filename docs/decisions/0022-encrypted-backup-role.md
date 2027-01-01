# ADR 0022: Offer encrypted backups outside the host as an Ansible role

## Status

Proposed

## Context

[#162](https://github.com/mlznlv/proxmox-iac-toolkit/issues/162) describes the gap. Infrastructure code recreates machines, not their data. A consumer needs scheduled copies of a few directories outside the host, encrypted before they leave it, and proof that they can be restored. Without a shared contract, each service gets its own script.

[#104](https://github.com/mlznlv/proxmox-iac-toolkit/issues/104) asks for a demonstrated, repeatable need before M7 selects a capability. #162 describes one consumer's need and names no logic that is already repeated, unlike the need behind [ADR 0020](0020-exact-package-pins-role.md). This record does not claim more. Accepting it means that the maintainer judges the need sufficient. Otherwise backups stay with the consumer.

The closest shipped contracts do not cover this. `qemu_guest_agent` and `pinned_packages` own a package or a version, not a schedule or data. Adding backups to either would widen a role whose users need none.

This decision operates within [ADR 0001](0001-public-toolkit-private-deployment-boundary.md), [ADR 0002](0002-lifecycle-orchestration-ownership.md), [ADR 0004](0004-local-validation-task-ci-security-boundary.md) and [ADR 0017](0017-guest-distribution-extension-and-qualification.md).

Statements about restic come from its manual for version 0.20.0, those about systemd from its manual for version 263, and the one about the Prometheus node exporter from its README, all read on 2027-01-01. No tool was run. [Not checked](#not-checked) lists what this leaves open.

### The three ways

| | Effort for the consumer | Maintenance for the Toolkit | Testable without a credential |
| --- | --- | --- | --- |
| **Leave it to consumers** | Highest: each writes and tests the schedule, failure handling, retention and restore | None | Nothing in the Toolkit. Each consumer tests its own script |
| **Document a pattern** | High: each still writes and tests the script, with a list of what to get right | Low: keep the text correct as the tool changes | Links and wording. An example script could be tested, but then it is a role without an interface |
| **Role `encrypted_backup`** | Lowest: provide storage, key files, directories and retention, and try a restore | Highest: interface, tests, tool upgrades and corrections in code that deletes old copies | The role's logic, and a backup and restore with a made-up password, because a restic repository can be [a local directory](https://restic.readthedocs.io/en/stable/030_preparing_a_new_repo.html#local). Not the real storage |

## Decision

Add one Ansible role, `encrypted_backup`, that schedules and runs [restic](https://restic.readthedocs.io/en/stable/). The parts that go wrong unnoticed are the same for every service: an incomplete copy that counts as complete, a key in a log, and old copies removed after a failed run. A role can be tested for these; a text cannot.

This record authorizes no implementation. After acceptance, the role gets its own issue.

**Boundary.**

| The role owns | The consumer owns |
| --- | --- |
| The schedule on the guest, at the times the consumer sets | The storage account, its permissions and its cost |
| The run: optional command, backup, then retention | The keys, their files on the guest and a copy of them elsewhere |
| The result of the run | The choice of directories, and the command that writes a consistent copy |
| The documented restore and its test with fictional data | The retention, the monitoring system, and restores of real data |

The role ships no storage location, key, directory or retention as a default. The later issue decides who installs restic and who creates the repository. It also names the target distribution, which is qualified under ADR 0017.

**Behavior that the later issue has to specify and test.**

1. **Encryption on the machine.** The storage provider sees no content and no file names. The manual says that [stored content and metadata cannot be read without the password](https://restic.readthedocs.io/en/stable/100_references.html#threat-model). The role's documentation must not promise more: the provider can still infer the size of backups, and key files carry a [creation time, user name and host name](https://restic.readthedocs.io/en/stable/100_references.html#key-id).
2. **Keys from files.** The role takes the path of a file that the consumer provides, never the value. Keys never appear in output, process arguments or facts. Output includes the log and the result of a run.
   - restic reads the [password and the repository location from files](https://restic.readthedocs.io/en/stable/030_preparing_a_new_repo.html), and S3 keys from a [shared credentials file](https://restic.readthedocs.io/en/stable/030_preparing_a_new_repo.html#amazon-s3).
   - The location can itself hold a [user name and password](https://restic.readthedocs.io/en/stable/030_preparing_a_new_repo.html#rest-server), so it is handled as a key.
   - systemd calls environment variables [not suitable for secrets](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html#Environment=) and offers [credentials](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html#LoadCredential=ID:PATH) instead. A storage type whose keys restic takes only from the environment needs its own decision.
3. **A consistent copy first.** A service can offer a command that runs before the backup. If it fails, the run fails, and neither backup nor retention starts.
4. **A readable result.** A monitoring system can read the result of each run, including the time of the last success.
   - A run succeeds only if every step succeeded: the command, the backup and the retention. Anything else, including an interrupted run, is a failure and keeps the earlier time of the last success. A machine without any success yet says so.
   - A run that is killed cannot report its own end. The result therefore shows that a run started and did not finish, and the result of the run before is not shown as the current one.
   - The result names the step that failed. If only the retention failed, the run is a failure, but the operator can see that the new copy is complete.
   - restic's [exit code 3](https://restic.readthedocs.io/en/stable/075_scripting.html#exit-codes) is a failure in both of its meanings: `backup` could not read some source data, or `forget` could not remove a snapshot. The manual requires unknown codes to be treated as failures too.
   - A reader never sees a half-written result. A file for the node exporter's [textfile collector](https://github.com/prometheus/node_exporter#textfile-collector) is one possible form, not a requirement.
   - A systemd timer [does not start a unit that is still active](https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html#Description). If the role uses one, a run that hangs blocks all later ones, so its duration needs a limit.
5. **Retention.** Old copies are removed only by the retention the consumer stated, and never when the run failed.
   - Without a stated retention, nothing is removed. Retention starts only after the command and the backup succeeded.
   - It touches only copies that this role made on this machine. restic applies a policy to [each group of host and paths](https://restic.readthedocs.io/en/stable/060_forget.html#removing-snapshots-according-to-a-policy) it finds, unless the call narrows it.
   - A backup that ends with code 3 [still leaves an incomplete snapshot](https://restic.readthedocs.io/en/stable/040_backup.html#exit-status-codes). In a later successful run, such a snapshot must not take the place of a complete one that the retention would have kept.
6. **Restore.** A restore into an empty directory is documented and tested, and the test compares the restored files with the originals. The directory is empty because restic [overwrites existing files by default](https://restic.readthedocs.io/en/stable/050_restore.html#restoring-in-place).
7. **Check mode and repetition.** Check mode changes nothing: no file, no schedule, no backup and no removal. A second run of the play reports no change. The scheduled backup is not part of that, because it makes a new copy each time.

**An open conflict.** Retention needs [full delete access](https://restic.readthedocs.io/en/stable/060_forget.html#security-considerations-in-append-only-mode) to the storage. A guest that runs it can therefore also delete its copies, and so can whoever takes over the guest. Append-only storage prevents that, but then retention has to run elsewhere. A consumer can state no retention in the role and remove old copies from a separate, trusted machine. That is not enough with a policy by count or calendar: an attacker on the guest can still add snapshots with chosen times, and the policy can then [keep those and remove the good copies](https://restic.readthedocs.io/en/stable/060_forget.html#security-considerations-in-append-only-mode). For this case the manual recommends a policy by duration, `--keep-within`. It protects only within that duration: once the last good copy is older, it can be removed too. The later issue decides whether the role helps with the removal on that machine, and the role's README states these limits.

**Evidence.** Normal validation stays credential-free. It can show the role's logic and a round trip through a local directory. It cannot show that a real storage provider, its permissions or a consumer's restore works. The consumer's own restore test is the only proof for real data.

## Consequences

If the record is accepted:

- Consumers stop repeating the failure handling, and a correction reaches each of them through one revision change.
- The Toolkit maintains code whose defects can lose data. A wrong retention or a false success matters more here than in the existing roles.
- A round trip in validation needs restic as a pinned tool. That is a new dependency, which the later issue has to justify. Stand-ins alone would not prove a restore.
- Losing the password makes the copies [irrecoverable](https://restic.readthedocs.io/en/stable/030_preparing_a_new_repo.html). The consumer has to keep it somewhere other than the guest it protects.
- Encryption does not protect against a compromised guest. restic's design [assumes that the host is trusted](https://restic.readthedocs.io/en/stable/100_references.html#threat-model).
- A retention that keeps failing looks like an old backup in monitoring, until someone reads which step failed. That false alarm is preferred to a false success.
- #104 stays open for the guest baseline.

Until then nothing changes: no component, interface, dependency or compatibility claim.

## Alternatives considered

- **Leave it to consumers:** the real alternative, and the right one if the need stays with one consumer. It costs the Toolkit nothing, adds no code that deletes data, and lets each consumer choose its tool. The maintainer can choose it by rejecting this record. It is not recommended, because every consumer then has to find and test the same failures alone.
- **Document a pattern:** not recommended. It helps a consumer start, but each copy of the script ages on its own, and a correction to the text reaches none of them. It is a sensible fallback if the role is rejected.
- **A role that also owns the storage account or the keys:** rejected. Accounts and real secrets belong to the consumer under ADR 0001 and ADR 0002.
- **Copies of whole virtual machines:** out of scope in #162.

## Not checked

- No restic command was run. Exit codes, the handling of incomplete snapshots and the restore are taken from the manual.
- No remote storage was tested, including append-only storage and its permissions.
- Whether every storage type can read its keys from a file. This record cites it only for S3. The others were not examined one by one.
- Whether restic's own messages can contain the repository location or a key.
- Which restic version a distribution packages, and whether it behaves as the 0.20.0 manual says.
- Which systemd versions on the target guests have the credentials feature.
- Other backup tools. #162 names restic as an example, and this record does not compare it with others.

## Sources

- restic 0.20.0 manual: [preparing a repository](https://restic.readthedocs.io/en/stable/030_preparing_a_new_repo.html), [backup](https://restic.readthedocs.io/en/stable/040_backup.html), [restore](https://restic.readthedocs.io/en/stable/050_restore.html), [removing snapshots](https://restic.readthedocs.io/en/stable/060_forget.html), [scripting](https://restic.readthedocs.io/en/stable/075_scripting.html), [design and threat model](https://restic.readthedocs.io/en/stable/100_references.html)
- systemd manual: [systemd.exec](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html), [systemd.timer](https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html)
- [Prometheus node exporter](https://github.com/prometheus/node_exporter)
