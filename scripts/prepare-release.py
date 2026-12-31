#!/usr/bin/env python3
"""Propose the next version and date the changelog for a release.

It reads every commit since the last published release and every unreleased
changelog entry, derives the version by docs/release-policy.md, and moves the
entries into a dated section of CHANGELOG.md in the working tree. It changes no
entry text. When something is missing it names it, changes nothing and exits
with 1.

It reads the public GitHub API without a credential. It does not commit, push,
tag or publish. The answers count for one run and are printed for the release
pull request.

Usage: python3 scripts/prepare-release.py [--class ...] [--cancel ...] [--entry ...]
Requires: git and public network access.
"""

import argparse
import datetime
import http.client
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import urllib.request

API = "https://api.github.com/repos/mlznlv/proxmox-iac-toolkit/"
CHANGELOG = "CHANGELOG.md"
RELEASING = ("feat", "fix", "perf", "revert")
TYPES = (*RELEASING, "docs", "refactor", "test", "build", "ci", "chore", "style")

TYPE = "|".join(TYPES)
SUBJECT = re.compile(rf"({TYPE})(?:\([^()]+\))?(!?): \S")
FOOTER = re.compile(r"^BREAKING[ -]CHANGE:", re.MULTILINE)
VERSION = re.compile(r"0\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-alpha\.([1-9][0-9]*))?")
DATED = re.compile(r"## ([0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?) - [0-9]{4}-[0-9]{2}-[0-9]{2}")
ITEM = re.compile(r"[-*+] ")
BREAKING_ENTRY = re.compile(r"(?:[-*+] +)?[*_]*Breaking[*_]*:", re.IGNORECASE)
MIGRATION = re.compile(r"\bTo migrate\W+\w|\b[Nn]o migration is needed\b")
CLASS = re.compile(rf"([0-9a-f]{{4,40}})=({TYPE})(!?): *(\S.*)", re.DOTALL)
CANCEL = re.compile(r"([0-9a-f]{4,40})=([0-9a-f]{4,40}): *(\S.*)", re.DOTALL)
ENTRY = re.compile(r"([0-9a-f]{4,40})=\s*(\S.*)", re.DOTALL)


class Stop(Exception):
    """A reason to end without changing anything."""


class Commit:
    def __init__(self, sha, message, touched, added):
        self.sha = sha
        self.subject, _, body = message.partition("\n")
        self.touched = touched  # whether it changed the changelog
        self.added = added  # the changelog lines it added
        match = SUBJECT.match(self.subject)
        self.type = match[1] if match else None
        self.breaking = bool(match and match[2] or FOOTER.search(body))
        self.reverts = self.type == "revert" or self.subject.startswith('Revert "')

    def __str__(self):
        return f"{self.sha[:7]} {self.subject}"


def squeeze(text):
    return " ".join(text.split())


def fetch(path):
    with urllib.request.urlopen(API + path, timeout=30) as response:
        return json.load(response)


def read_releases(fetch):
    """Return the published versions, the last one and the commit of its tag."""
    try:
        releases, page = [], 1
        while batch := fetch(f"releases?per_page=100&page={page}"):
            releases += [release for release in batch if not release["draft"]]
            page += 1
        if not releases:
            raise ValueError("no release is published")
        last = max(releases, key=lambda release: datetime.datetime.fromisoformat(release["published_at"]))
        tag = last["tag_name"]
        if not (tag.startswith("v") and VERSION.fullmatch(tag[1:])):
            raise ValueError(f"{tag} is neither v0.y.z-alpha.N nor v0.y.z")
        sha = fetch(f"commits/tags/{tag}")["sha"]
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise ValueError(f"{tag} names no commit")
        return {release["tag_name"].removeprefix("v") for release in releases}, tag[1:], sha
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, AttributeError) as error:
        raise Stop(f"cannot read the last published release: {error}") from error


def git(root, *arguments):
    # A signature check configured by the maintainer would mix its report into the output.
    command = ["git", "-c", "log.showSignature=false", *arguments]
    try:
        result = subprocess.run(command, cwd=root, capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError) as error:
        detail = squeeze((getattr(error, "stderr", None) or b"").decode(errors="replace")) or error
        raise Stop(f"cannot read the full history since the last published release: {detail}") from error
    return result.stdout.decode(errors="replace")


def read_commits(root, release):
    """Return every commit after the release, oldest first."""
    if git(root, "rev-parse", "--is-shallow-repository").strip() != "false":
        raise Stop("cannot read the full history since the last published release: the checkout is shallow")
    git(root, "cat-file", "-e", f"{release}^{{commit}}")
    if git(root, "merge-base", release, "HEAD").strip() != release:
        raise Stop(f"cannot read the full history since the last published release: {release[:7]} is not in HEAD")
    log = git(root, "log", "-z", "--reverse", "--topo-order", "--format=%H%n%B", f"{release}..HEAD")
    commits = []
    for record in log.split("\0")[:-1]:
        sha, _, message = record.partition("\n")
        diff = git(root, "show", "--format=", "--diff-merges=first-parent", "--patch", "--unified=0", "--no-color",
                   "--no-ext-diff", "--no-textconv", sha, "--", CHANGELOG)
        lines = diff.split("\n")
        # A line that only moved is in both sets.
        added = {line[1:] for line in lines if line[:1] == "+"} - {line[1:] for line in lines if line[:1] == "-"}
        commits.append(Commit(sha, message, bool(diff), added))
    return commits


def split_entries(lines):
    """Split the text below a category heading into its list items and paragraphs."""
    entries, blank = [], True
    for line in lines:
        if line.strip() and not line[0].isspace() and (blank or ITEM.match(line)):
            entries.append([])
        if entries:
            entries[-1].append(line)
        elif line.strip():
            raise Stop(f"{CHANGELOG}: unexpected indented text: {line.strip()}")
        blank = not line.strip()
    return ["\n".join(entry).rstrip() for entry in entries]


class Changelog:
    """The changelog, with the entries of every section that was never published."""

    def __init__(self, text, published):
        lines = text.split("\n")
        starts = [index for index, line in enumerate(lines) if line.startswith("## ")]
        if not starts or lines[starts[0]] != "## Unreleased":
            raise Stop(f"{CHANGELOG}: the first section is not '## Unreleased'")
        self.head, self.published, self.categories = lines[:starts[0]], [], {}
        for start, end in zip(starts, [*starts[1:], len(lines)]):
            dated = DATED.fullmatch(lines[start])
            if start != starts[0] and not dated:
                raise Stop(f"{CHANGELOG}: unexpected section '{lines[start]}'")
            if dated and dated[1] in published:
                self.published += lines[start:end]
            else:
                self.collect(lines[start + 1:end])
        self.entries = [entry for parts in self.categories.values() for part in parts for entry in split_entries(part)]
        self.breaking = [entry for entry in self.entries if BREAKING_ENTRY.match(entry)]

    def collect(self, lines):
        """Add the text of an unreleased section to its categories."""
        part = None
        for line in lines:
            if line.startswith("### "):
                part = []
                self.categories.setdefault(line, []).append(part)
            elif part is not None:
                part.append(line)
            elif line.strip():
                raise Stop(f"{CHANGELOG}: unreleased text outside a category: {line.strip()}")

    def dated(self, version, today):
        """Return the changelog with all unreleased entries in one dated section."""
        lines = [*self.head, "## Unreleased", "", f"## {version} - {today}", ""]
        for heading, parts in self.categories.items():
            body = ""
            for part in ("\n".join(part).strip("\n") for part in parts):
                if body and part:
                    items = ITEM.match(split_entries(body.split("\n"))[-1]) and ITEM.match(part)
                    body += "\n" if items else "\n\n"
                body += part
            if body:
                lines += [heading, "", body, ""]
        return "\n".join([*lines, *self.published]).rstrip("\n") + "\n"


def answer(pattern, value, form):
    match = pattern.fullmatch(value)
    if not match:
        raise Stop(f"cannot read the answer '{value}': write it as {form}")
    return match.groups()


def find(commits, prefix):
    found = [commit for commit in commits if commit.sha.startswith(prefix)]
    if len(found) != 1:
        problem = "names more than one commit" if found else "names no commit that counts"
        raise Stop(f"{prefix} {problem} since the last published release")
    return found[0]


def apply_answers(commits, options):
    """Apply the classes and cancelled pairs. Return the commits that count and the answers as text."""
    notes, classified, cancelled = [], set(), set()
    for value in options.classes:
        prefix, kind, mark, reason = answer(CLASS, value, "'SHA=type[!]: reason'")
        commit = find(commits, prefix)
        if commit in classified:
            raise Stop(f"{prefix} is classified twice")
        classified.add(commit)
        commit.type, commit.breaking = kind, bool(mark)
        notes.append(f"- {commit}: classified as `{kind}{mark}`. {squeeze(reason)}")
    for value in options.cancel:
        *prefixes, reason = answer(CANCEL, value, "'REVERT=ORIGINAL: reason'")
        revert, original = (find(commits, prefix) for prefix in prefixes)
        if commits.index(revert) <= commits.index(original):
            raise Stop(f"{prefixes[0]} is not newer than {prefixes[1]}, so it cannot revert it")
        if not revert.reverts:
            raise Stop(f"{revert}: its subject does not mark a revert, so it cannot cancel out {prefixes[1]}")
        for commit in (revert, original):
            if commit in cancelled or commit in classified:
                raise Stop(f"{commit.sha[:7]} has more than one answer")
            cancelled.add(commit)
        notes.append(f"- {revert}: cancels out {original}. {squeeze(reason)}")
    return [commit for commit in commits if commit not in cancelled], notes


def assign_entries(commits, breaking_entries, options):
    """Give each breaking commit an entry of its own. Return the commits without one and the answers as text."""
    notes, owners = [], {}
    for value in options.entry:
        prefix, text = answer(ENTRY, value, "'SHA=text of the entry'")
        commit = find(commits, prefix)
        if not commit.breaking:
            raise Stop(f"{prefix} is not marked as breaking, so it needs no 'Breaking:' entry")
        found = [index for index, entry in enumerate(breaking_entries) if squeeze(text) in squeeze(entry)]
        if len(found) != 1:
            raise Stop(f"'{squeeze(text)}' is in {len(found)} 'Breaking:' entries, not in exactly one")
        if found[0] in owners or commit in owners.values():
            raise Stop(f"the answer '{value}' uses an entry or a commit twice")
        owners[found[0]] = commit
        notes.append(f"- {commit}: its entry is \"{first_line(breaking_entries[found[0]])}\"")
    # Without an answer, an entry belongs to the last breaking commit that added its first line.
    for commit in reversed([commit for commit in commits if commit.breaking]):
        if commit in owners.values():
            continue
        for index, entry in enumerate(breaking_entries):
            if index not in owners and entry.split("\n")[0] in commit.added:
                owners[index] = commit
    return [commit for commit in commits if commit.breaking and commit not in owners.values()], notes


def first_line(entry):
    line = entry.split("\n")[0]
    line = line[2:] if ITEM.match(line) else line
    return line if len(line) <= 100 else line[:97] + "..."


def missing(commits, orphans, breaking_entries):
    """Return every reason to stop that ADR 0021 names for commits and entries."""
    reasons = [f"no valid type: {commit}\n  answer with --class '{commit.sha[:7]}=type[!]: reason'"
               for commit in commits if commit.type is None]
    reasons += [f"breaking without a 'Breaking:' entry of its own: {commit}\n"
                f"  write the entry, or name it with --entry '{commit.sha[:7]}=text of the entry'" for commit in orphans]
    reasons += [f"neither 'To migrate' with steps nor 'no migration is needed': {first_line(entry)}"
                for entry in breaking_entries if not MIGRATION.search(squeeze(entry))]
    return reasons


def derive(last, commits, changelog):
    """Return the next version, or None, and what decided it."""
    minor, patch, alpha = VERSION.fullmatch(last).groups()
    breaking = [str(commit) for commit in commits if commit.breaking]
    breaking += [first_line(entry) for entry in changelog.breaking]
    if breaking:
        return f"0.{int(minor) + 1}.0" + ("-alpha.1" if alpha else ""), "breaking", breaking
    releasing = [str(commit) for commit in commits if commit.type in RELEASING]
    releasing += [first_line(entry) for entry in changelog.entries]
    if releasing:
        version = f"0.{minor}.{patch}-alpha.{int(alpha) + 1}" if alpha else f"0.{minor}.{int(patch) + 1}"
        return version, "a releasing type or an unreleased entry, and nothing breaking", releasing
    return None, "only other types, and no unreleased entry", []


def replace(path, content):
    """Write the file completely or not at all."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as file:
            temporary = file.name
            file.write(content)
        os.chmod(temporary, path.stat().st_mode & 0o777)
        os.replace(temporary, path)
    except OSError as error:
        raise Stop(f"cannot write {path.name}: {error}") from error
    finally:
        if temporary:
            pathlib.Path(temporary).unlink(missing_ok=True)


def prepare(options, root, fetch, today):
    path = root / CHANGELOG
    published, last, release = read_releases(fetch)
    everything = read_commits(root, release)
    head = everything[-1].sha if everything else release
    try:
        changelog = Changelog(path.read_bytes().decode(), published)
    except (OSError, UnicodeDecodeError) as error:
        raise Stop(f"cannot read {CHANGELOG}: {error}") from error
    commits, notes = apply_answers(everything, options)
    orphans, entry_notes = assign_entries(commits, changelog.breaking, options)
    notes += entry_notes

    def section(title, lines):
        print(f"\n{title}\n")
        print("\n".join(lines) or "None.")

    section("Commits of type feat, fix, perf or revert that did not touch the changelog. Decide whether an entry"
            " is missing:", [f"- {commit}" for commit in commits if commit.type in RELEASING and not commit.touched])
    section("Reverts that still count. Confirm one with --cancel 'REVERT=ORIGINAL: reason':",
            [f"- {commit}" for commit in commits if commit.reverts])
    reasons = missing(commits, orphans, changelog.breaking)
    if reasons:
        raise Stop("\n".join(reasons))

    version, row, deciding = derive(last, commits, changelog)
    if version in published:
        raise Stop(f"{version} follows {last} but is already published")
    if version:
        replace(path, changelog.dated(version, today).encode())
    section("For the release pull request:", [
        f"- Version: {f'`{version}`' if version else 'no release'}, after `{last}`",
        f"- Commits read: {len(everything)}, from `{release[:7]}` to `{head[:7]}`",
        f"- Decided by: {row}", *(f"  - {line}" for line in deciding)])
    section("Answers of the maintainer:", notes)
    print(f"\nMoved the entries into '{version} - {today}'. Review the edit of {CHANGELOG}." if version
          else f"\nNo release. {CHANGELOG} is unchanged.")


def main(arguments=None, root=pathlib.Path(__file__).resolve().parent.parent, fetch=fetch, today=None):
    parser = argparse.ArgumentParser(description="Propose the next version and date the changelog.")
    parser.add_argument("--class", dest="classes", action="append", default=[], metavar="'SHA=type[!]: reason'",
                        help="use this type for a commit, instead of its own type and marks")
    parser.add_argument("--cancel", action="append", default=[], metavar="'REVERT=ORIGINAL: reason'",
                        help="confirm that a commit and its revert cancel out")
    parser.add_argument("--entry", action="append", default=[], metavar="'SHA=text'",
                        help="name the 'Breaking:' entry of a commit by a part of its text")
    try:
        prepare(parser.parse_args(arguments), root, fetch, today or datetime.date.today())
    except Stop as stop:
        sys.stdout.flush()
        print(f"\nStopped, and {CHANGELOG} is unchanged:\n{stop}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
