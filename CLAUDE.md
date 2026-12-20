# Agent guidance

This file is optional orientation, not project authority. Start at [README](README.md); use
[documentation ownership](CONTRIBUTING.md#documentation-ownership) to find the document that
decides. The [roadmap](docs/roadmap.md) holds the milestone plan and current phase; issue-level
work and dependencies live in GitHub Issues/Projects; [ADRs](docs/decisions/README.md) record
durable decisions.

- Read the issue/maintainer authority and dependencies before implementation.
  Raise an unresolved architectural question rather than deciding it in code.
- Keep changes inside the authorized scope; report unrelated findings separately.
- Follow [Contributing](CONTRIBUTING.md) and [Security](SECURITY.md). Inspect actual
  values, not just filenames, and keep optional `.claude/` removable.
- Write commit subjects, branch names and pull request titles by the
  [commit and branch rules](CONTRIBUTING.md#commits-and-branches): `<type>: <description>`,
  `<type>/<description>`, and no trace of the AI tools used.
- Do not document a command, path or setup procedure without running it first. For behavior
  changes, use a focused failing regression where useful; for documentation,
  verify links, semantic coverage and relevant repository checks.
- Report fresh evidence and limitations using
  [validation-evidence](.claude/skills/validation-evidence/SKILL.md) and the
  [verification checkpoint](CONTRIBUTING.md#verification-checkpoint).

## Reuse and publication review

- Before proposing a module or role, compare the closest shipped contract and example.
  Record whether to reuse, compose, extend or leave ownership with the consumer.
  For extensions, explain the gap and follow [staged adoption](docs/roadmap.md#reuse-and-staged-adoption).
- Work from public sources and independently written fictional fixtures. Never import
  private history or require access to a deployment to reproduce a public check.
- Before the first push and each publication, inspect every outgoing commit and its
  metadata, branch names, links, issue and PR text, comments, check output and artifacts.
  Review actual values against the [publication boundary](SECURITY.md#publication-boundary).
  Keep private references and operational records out. Stop if publication safety is unclear.

## Optional configuration

[Settings](.claude/settings.json) allow inspection/validation commands and register
[unsafe-write](.claude/hooks/block-unsafe-writes.sh) and
[stop-check](.claude/hooks/check-before-stopping.sh) hooks. Stop checking skips absent tools/no
tracked changes, stands down after blocking, and does not replace full validation. Personal
`.claude/settings.local.json` stays ignored.

Review allow-list edits as permission changes: prefix rules cannot exclude mutating flags
(`markdownlint-cli2`, `zizmor` fixes, `git branch` deletion). CI cannot undo a pre-authorized
local mutation. Use [open-change](.claude/skills/open-change/SKILL.md) for issue/PR handling and
the [public-safety reviewer](.claude/agents/public-safety-reviewer.md) for scoped review.
