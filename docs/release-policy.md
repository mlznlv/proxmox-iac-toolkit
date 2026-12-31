# Release policy

[ADR 0008](decisions/0008-first-pre-release-contract.md) explains the first-release decision and
[ADR 0021](decisions/0021-release-versions-and-preparation.md) the version and preparation rules.
This page owns publication gates and correction rules; commands and versions come from the
executable files at the candidate commit.

## Identity and artifacts

The first version is `v0.1.0-alpha.1`: `v` is the tag prefix, and `0.1.0-alpha.1` is the
[SemVer](https://semver.org/) identifier. Publication is an explicit maintainer operation: an
immutable tag on an already-merged `main` commit, a GitHub pre-release and GitHub-provided
source archives only. No custom artifacts, registries or automated publisher are introduced.

The release states the exact full SHA used by the [consumer
checkout](using.md#one-checkout-one-commit). Enable [GitHub release
immutability](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases)
before publication. GitHub-generated provenance/attestation binds the tag, commit and assets; no
custom signing system, attestation infrastructure or binary provenance work is introduced.

## Next version

The repository has one version. Look at all commits since the last published release and at all
unreleased changelog entries. The highest row that matches decides:

| Change since the last published release | From `0.y.z-alpha.N` | From `0.y.z` |
| --- | --- | --- |
| Breaking, whatever its type | `0.(y+1).0-alpha.1` | `0.(y+1).0` |
| `feat`, `fix`, `perf`, `revert`, or any unreleased entry | `0.y.z-alpha.(N+1)` | `0.y.(z+1)` |
| Only other types, and no unreleased entry | no release | no release |

A change is breaking when a valid use of the previous release must change to keep working: `!`, a
`BREAKING CHANGE:` footer or an entry that starts with `Breaking:` marks it. Rejecting a value that
the documented input rules already excluded, or that the provider or the target system already
refused, is a fix, not a break, and needs an entry that says what to correct. Unreleased entries
include those in a dated section whose version was never published; move them into the next one.

The maintainer classifies each commit without a valid type, may correct the class of any other,
and records both with reasons in the release pull request. A change and its revert since the last
published release cancel out once the maintainer confirms it. Leaving `alpha` is a separate
maturity decision. [ADR 0021](decisions/0021-release-versions-and-preparation.md#decision) has the
full rules and a worked example.

## Maturity

This is an evaluation/early-consumer pre-release. Source identity is immutable; interfaces may
break before 1.0. There is no support-duration, maintenance-line, LTS, response-time,
release-cadence or 1.0 commitment. Later releases require new SemVer identifiers. Release
publication does not strengthen the [compatibility evidence](compatibility.md) at that source
snapshot.

## Changelog and migration

Use [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) style: `Unreleased` first,
applicable categories only, notable consumer impact rather than commit history. Record
breaking/deprecated/removed behavior and actionable migration, or explicitly state that none is
needed. The initial release has no predecessor. Use a separate migration guide only when the
procedure needs it for clarity/safety.

The author writes the entry and its migration under `Unreleased` in the pull request that makes the
change.

Date entries with the actual publication date. If publication slips after preparation merges,
correct the date through a reviewed PR, select a new candidate SHA and rerun every gate. Tagged
changelog/compatibility snapshots remain historical authority; notes summarize and link to them.
Consumers review these before changing their SHA and following the [normal
workflow](using.md#workflow). Migration must not normalize blind apply, automatic state
mutation, unattended infrastructure changes or hidden configuration rewrites.

## Prepare a release

On a new branch from current `main`, with the full history, run:

```sh
task release:prepare
```

The command reads the last published release from the public GitHub API without a credential, all
commits since then and all unreleased entries. It derives the [next version](#next-version) and
moves the entries, with their text unchanged, into a section with that version and today's date.
It edits only `CHANGELOG.md` in the working tree and does not commit, push, tag or publish. It
cannot see that the checkout is older than `main`.

It lists the `feat`, `fix`, `perf` and `revert` commits that did not touch the changelog; decide
whether an entry is missing. It stops, names the reasons and changes nothing when:

- a breaking change has no `Breaking:` entry of its own;
- a `Breaking:` entry has neither steps after `To migrate` nor the words `no migration is needed`;
- a commit has no valid type and is not classified;
- the last published release or the full history since then cannot be read; or
- an answer or the structure of the changelog cannot be read, or the version is already published.

Give answers after `--`. Each can be repeated and names commits by at least four characters of
their SHA:

| Answer | Use |
| --- | --- |
| `--class 'SHA=type[!]: reason'` | Classify a commit without a valid type, or correct the type and marks of another. An entry that starts with `Breaking:` stays a mark. |
| `--cancel 'REVERT=ORIGINAL: reason'` | Confirm that a change and its revert cancel out. Without it, both count. The first commit must have the type `revert` or a subject that starts with `Revert "`. |
| `--entry 'SHA=text'` | Name the `Breaking:` entry of a commit by a part of its text. Needed when that commit did not add the first line of the entry itself. |

A revert with any other subject cannot be confirmed in this version, not even with `--class`: both
commits count by their type or class.

For example, with fictional commits:

```sh
task release:prepare -- --class '1a2b3c4=docs: Only text.' --entry '5d6e7f8=an input is required'
```

The answers count for one run, and nothing stores them. Copy the printed version, commits and
answers into the release pull request. Review the edit, not only the version: the command
recognizes the migration wording, not whether the steps are right. To discard a result, restore
`CHANGELOG.md` with Git. Running the command again reads a dated section that was never published
like `Unreleased`.

## Candidate gate

Before drafting, record in the durable completion record the PO selects:

1. One exact full SHA reachable from `main`, containing complete release docs,
   the correctly dated changelog, compatibility snapshot, maturity, upgrade and
   migration guidance, and full-SHA consumption instructions.
2. Complete repository validation from a clean checkout of that SHA, plus
   passing publication-safety and secret-history checks.
3. Passing required/applicable GitHub checks under the accepted trigger model.
   Account for every expected source of evidence; absence is not success and
   does not require inventing a new trigger solely for release status.
4. No unresolved blocking Architecture, implementation, security or release finding.
5. The target tag/release does not exist and repository immutability is enabled.

A check can prove that the SHA is on `main`, that version, date and migration text are present,
that validation passes, that the reported GitHub checks passed, and that no tag or published
release has the version. The maintainer confirms the rest: correct and complete text, the
publication date, the recorded evidence, that every expected source reported, point 4, that no
draft exists, and immutability. A point that could not be read is open, not passed.

To see what is proved for a commit, whether a command or a person prepared its release, run this
from an up-to-date checkout with the full history and the [validation
tools](../CONTRIBUTING.md#validate-your-change), with the full SHA in place of the fictional one:

```sh
task release:gate -- 1a2b3c4d5e6f1a2b3c4d5e6f1a2b3c4d5e6f1a2b
```

The command reports points 1, 2, 3 and 5, and then lists what the maintainer confirms, always as
open. It reads the public GitHub API without a credential and changes no file, reference or
anything on GitHub. For point 2 it runs `task validate` from a temporary checkout, which it
removes, and only for a commit that is on `main`. Set `VENV_BIN` as for any other validation.

| Result | Meaning |
| --- | --- |
| proved | Everything that a check can prove for this point was read and is right. |
| failed | Something is wrong, and the reason names it. This blocks publication. |
| open | Something could not be read or judged, and the reason names it. Run the command again or check it yourself. |

- An unreleased entry outside the section of the candidate fails point 1.
- A version that the [rules](#next-version) do not cover, such as another pre-release stage, leaves
  point 1 open. So does a section or category of the candidate without an entry, and a changelog
  without the section of the last published release, because text can be lost.
- Point 1 looks for migration text only in entries that start with `Breaking:`. It reads no commits,
  so it does not notice a breaking change without such an entry.
- Point 2 can also fail because a tool is missing. The output of the validation shows it.
- A skipped, neutral or unfinished GitHub check leaves point 3 open, and so does no report at all.
- Without network, every point that needs it is open. GitHub also limits requests without a
  credential, so wait and run the command again.

Exit code zero means that no point failed, not that the gate is passed: open points remain in every
run. Any other code means a failed point or a wrong call, and the output says which.

## Draft and publish

Draft against the selected SHA, mark as a pre-release and review notes before explicit
publication. Notes include version, full SHA, maturity, migration, pinned
changelog/compatibility links, validation evidence and its lack of live infrastructure/guest
proof. A commit cannot contain its own SHA; the release record provides it. Follow [GitHub's
release
workflow](https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository).

After publication verify pre-release and immutability flags, the tag and notes' exact SHA,
snapshot links, absence of custom assets and expected GitHub provenance/attestation. Record the
release URL and final evidence in that record.

## Corrections and security

A failed gate blocks publication. Fix through reviewed PRs, select a new source SHA and repeat
the complete gate; drafts may be edited or discarded. After publication, only
editorial/non-semantic title or note corrections may amend the record. Substantive source,
compatibility, migration or artifact corrections need a **new version** and an entry under
`Unreleased`, whatever their commit type. Never move the tag, replace/delete immutable assets,
rewrite the source snapshot or delete/recreate the release.
Substantive facts about a published release are never silently rewritten in its changelog entry;
editorial changelog corrections on `main` leave the tagged history intact.

Maintainer publication authorization stays outside normal public CI. No release credential,
elevated write permission, privileged PR trigger or credential broker is added. Validation
remains credential-free and independent of deployments. ADR 0021 allows only local
preparation that holds no credential and does not push, tag or publish; automated publication
needs a new decision. Changing security, ownership, validation, compatibility or distribution
boundaries requires Architecture review before a new release mechanism is implemented.
