# ADR 0021: Derive release versions by rule and prepare releases locally

## Status

Accepted

## Context

[#164](https://github.com/mlznlv/proxmox-iac-toolkit/issues/164) asks how a maintainer can publish without working out the version, the tag and the notes by hand, and how a consumer sees from the version whether moving the pin can break something. The only release is `v0.1.0-alpha.1`. Later changes, one of them marked as breaking, can only be pinned by commit.

Neither available source gives the version alone. Of the 42 commits from the release commit `0e8beaa` to `f76ca41`:

- `782cefd` (#135) is breaking, but its subject is a plain `feat:`. No commit has a `BREAKING CHANGE:` footer. Only the changelog marks the break.
- `c8cd717` (#118) is a `chore:`, but its changelog entry asks consumers to act.
- Ten subjects have no type, because they are older than the commit rules of #156.
- Five `feat` commits did not touch the changelog: #90, #102, #107, #113 and #114.

[ADR 0008](0008-first-pre-release-contract.md) makes publication an explicit maintainer operation outside CI, without a release credential, and requires a new version for every substantive correction. This decision keeps ADR 0008 in force. It also operates within [ADR 0004](0004-local-validation-task-ci-security-boundary.md) and [ADR 0007](0007-single-revision-consumer-contract.md).

## Decision

**1. Who publishes.** The maintainer. A command that runs in the maintainer's checkout proposes the version and the dated changelog as an edit of the working tree. The maintainer reviews the edit, opens an ordinary pull request with it, and after the merge passes the candidate gate and publishes by the [release policy](../release-policy.md). Merging never creates a tag or a release. Until the command exists, the maintainer applies the same rules by hand.

**2. How the version is derived.** Look at all commits since the last published release and at all unreleased changelog entries. The highest row that matches decides:

| Change since the last published release | From `0.y.z-alpha.N` | From `0.y.z` |
| --- | --- | --- |
| Breaking, whatever its type | `0.(y+1).0-alpha.1` | `0.(y+1).0` |
| `feat`, `fix`, `perf`, `revert`, or any unreleased entry, whatever the commit type | `0.y.z-alpha.(N+1)` | `0.y.(z+1)` |
| Only `docs`, `refactor`, `test`, `build`, `ci`, `chore` or `style`, and no unreleased entry | no release | no release |

- Before 1.0, a higher minor version means that moving the pin can break something. Any other step means that it is not known to.
- A change is breaking when a valid use of the previous release must change to keep working. It is marked by `!` in the subject, a `BREAKING CHANGE:` footer, or a changelog entry that starts with `Breaking:`. One mark is enough.
- Rejecting a value that the documented input rules already excluded, or that the provider or the target system already refused, is a fix, not a break. It still needs an entry that says what to correct.
- A substantive correction to source, compatibility, migration or an artifact always gets a changelog entry, even as `docs`. It therefore gives a new version, as ADR 0008 requires.
- Unreleased entries are those under `Unreleased` and those in a dated section whose version was never published. A release that was prepared but not published does not count as a release. Its entries are read again and go into the section of the next one.
- A subject without a valid type is never guessed. The maintainer classifies it. The maintainer can also correct the class of any other commit, such as a wrong type or `!`, or a `fix` that only touches repository tooling. A change and its revert since the last published release cancel out once the maintainer confirms it.
- These answers count for one run, and the command keeps none of them. The release pull request records them with their reasons.
- Leaving `alpha`, for another pre-release stage or for none, is a separate maturity decision. It is never derived from commits.

**3. One version.** The repository has one version, for all modules and roles together.

**4. The changelog.** The author writes the entry and its migration under `Unreleased`, in the pull request that makes the change. Preparation moves and dates this text and does not write or replace any. It lists every `feat`, `fix`, `perf` and `revert` commit that did not touch the changelog, and the maintainer decides whether an entry is missing. Preparation stops, names the reason and changes nothing when:

- a breaking change has no `Breaking:` entry of its own;
- a `Breaking:` entry has neither migration steps nor a statement that none are needed;
- a commit has no valid type and the maintainer has not classified it;
- the last published release or the full history since then cannot be read. Missing history never counts as "no release".

**5. Permissions.** CI gets nothing new and keeps `contents: read`. The command runs only in the maintainer's checkout, holds no credential, reads at most public data, and does not push, tag or publish. The release pull request passes the same checks as any other, so validation of outside contributions does not change.

**6. The candidate gate.** A check can prove a part of the [five points](../release-policy.md#candidate-gate). The rest stays with the maintainer:

| Point | A check can prove | Stays with the maintainer |
| --- | --- | --- |
| 1 | The SHA is on `main`; version, date and migration text are present | The text is complete and correct, and the date is the publication date |
| 2 | Validation and safety checks pass on a clean checkout of the SHA | The evidence is recorded |
| 3 | The GitHub checks that reported have passed | Every expected source has reported |
| 4 | Nothing | No blocking finding is open |
| 5 | No tag and no published release has this version | No draft has it, and immutability is enabled |

A point that a check could not read is open, not passed. Reading drafts and the immutability setting needs a maintainer's rights, so no credential-free check can prove them.

**Unchanged.** Consumers pin the full commit SHA, and the version stands beside it. Published tags and releases are immutable, and a correction is a new version.

### Example: the release after `v0.1.0-alpha.1`

This applies the rules to the 42 commits from `0e8beaa` to `f76ca41` and the entries under `Unreleased`:

- **Breaking:** #135 makes `dns_search_domain` a required input. Its `Breaking:` entry has migration steps, so preparation does not stop on it.
- **Not breaking:** #123 is a fix, because every value that it rejects was already refused or already excluded by the documented rules. By its source, Proxmox already refused the addresses and gateways ([#112](https://github.com/mlznlv/proxmox-iac-toolkit/issues/112)). The provider already refused the DNS servers. The documented rule that every entry is an OpenSSH public key line already excluded the key entries. #134 is a fix whose entry has migration steps. It is not breaking, because no configuration has to change. #118 is a `chore` with an entry. Each of them alone would give `0.1.0-alpha.2`.
- **Without a type:** #81, #91, #92, #93, #94 and #147 only change documentation, #148 and #149 only repository tooling. #152 adds an optional input and counts as `feat`. #153 upgrades the provider. Its entry has migration steps but no `Breaking:`, while its commit message contains a `feat!:` line. The maintainer has to settle which is right.
- **Without an entry:** #90, #102, #107, #113 and #114 add consumer features and need entries before the release. #146 only touches a validation script and needs none.

The highest row is "breaking", whatever the answer for #153 is. `0.1.0-alpha.1` therefore becomes **`0.2.0-alpha.1`**, with the tag `v0.2.0-alpha.1`. This is an example and does not publish or schedule that release.

### Implementation

A separate issue builds the command: **"[Spec]: prepare a release with a local command"**. The maintainer opens it after this decision merges.

- **In scope:** a Task entry point that proposes the version, dates the changelog, reports the commits without an entry, takes the maintainer's classifications, applies the stops and runs the provable gate checks; tests with a fictional history; the release policy text for its use.
- **Excluded:** pushing, opening pull requests, tagging, publishing and any new CI permission.

## Consequences

- A higher minor version tells a consumer to read the migration before moving the pin.
- The version follows from written rules, so another person can repeat and check it.
- During `alpha`, breaking changes raise the minor version often. That says nothing about maturity.
- An interrupted or wrong preparation is discarded and run again, because it only edits the working tree. Tags, changelog and releases remain the only record.
- Publishing stays manual work: the maintainer still opens the pull request, passes the gate and publishes.
- No check enforces the type or the `!` in a pull request title, or finds a missing entry for a `docs` correction. The marks in the changelog, the list of commits without an entry and the maintainer's review have to catch this.
- Any automated publication still needs a new decision.

## Alternatives considered

- **Create the tag and the release when the release pull request merges:** rejected. Merging would become publishing, before the candidate gate can run on the merged commit. CI would need write permission, which ADR 0008 excludes.
- **Publish on every merge:** rejected for the same reasons. In addition, most merges change nothing for a consumer, and a published mistake cannot be taken back.
- **Let a CI workflow such as release-please open the release pull request:** rejected. It needs permission to write contents and pull requests. The checks on a pull request opened with the workflow's own token do not start by themselves like those of any other. Its generated list does not replace migration text.
- **Keep working everything out by hand, without rules:** rejected. The result depends on who does it, and nothing stops a release with a missing migration note.
- **Derive the version from commits only:** rejected. It misses the break in #135 and the consumer action in #118.
- **Derive the version from the changelog only:** rejected. It misses the five features without an entry.
- **Count `0.1.0-alpha.2` after a breaking change:** rejected. Semantic Versioning allows it, but it hides the break from the consumer.
- **Raise the minor version for `feat` too:** rejected. A higher minor version would no longer mean "check the migration".
- **One version for each module and role:** rejected. Consumers use one checkout at one commit under ADR 0007, so several versions would name the same commit and suggest combinations that this contract does not offer.
- **Generate the changelog from commit subjects:** rejected. A subject does not explain consumer impact or migration.

## Sources

- [Semantic Versioning 2.0.0](https://semver.org/)
- [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/)
- [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/)
- [release-please](https://github.com/googleapis/release-please)
