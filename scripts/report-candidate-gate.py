#!/usr/bin/env python3
"""Report which points of the candidate gate are proved for a commit.

It checks the part of each point that ADR 0021 gives to a check and reports it
as proved, failed or open. A point that it could not read is open, with the
reason. The part of the maintainer is always listed as open. It exits with 1
when a point failed; zero does not mean that the gate is passed.

It reads the public GitHub API without a credential and the objects of this
checkout. It changes no file and no reference: the validation of the commit
runs in a temporary checkout that is removed afterwards.

Usage: [VENV_BIN=path/to/bin] python3 scripts/report-candidate-gate.py SHA
Requires: git, the validation tools of CONTRIBUTING.md and public network access.
"""

import argparse
import datetime
import http.client
import importlib.util
import os
import pathlib
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
SCRIPT = pathlib.Path(__file__).resolve().with_name("prepare-release.py")
SPEC = importlib.util.spec_from_file_location("prepare_release", SCRIPT)
release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release)

UNREADABLE = (release.Stop, OSError, http.client.HTTPException, ValueError, KeyError, TypeError, AttributeError)
FAILURES = ("failure", "error", "timed_out", "cancelled", "action_required", "startup_failure")
# Settings that would point Git or Task elsewhere, and credentials for GitHub.
PRIVATE = re.compile(r"(GIT|GH|GITHUB|TASK)_|.*GITHUB_TOKEN")
MAINTAINER = (
    "1: The text is complete and correct, and the date is the publication date.",
    "2: The evidence is recorded.",
    "3: Every expected source has reported.",
    "4: No blocking finding is open.",
    "5: No draft has the version, and immutability is enabled.",
)


class Point:
    """One point of the gate, with the reasons for its result."""

    def __init__(self, title):
        self.title = title
        self.proved, self.failed, self.open = [], [], []

    @property
    def result(self):
        if self.failed:
            return "failed"
        return "proved" if self.proved and not self.open else "open"


def printable(text):
    """Return text of others on one line, so that it cannot imitate a line of the report."""
    return "".join(char if char.isprintable() else " " for char in release.squeeze(str(text)))


def environment():
    return {name: value for name, value in os.environ.items() if not PRIVATE.match(name)}


def git(root, *arguments):
    try:
        result = subprocess.run(["git", "--no-replace-objects", *arguments], cwd=root, env=environment(),
                                capture_output=True, check=True)
    except subprocess.CalledProcessError as error:
        raise ValueError(error.stderr.decode(errors="replace") or error) from error
    return result.stdout


def check_main(point, fetch, sha):
    try:
        answer = fetch(f"compare/{sha}...main?per_page=1")
        if answer["base_commit"]["sha"] != sha:
            raise ValueError("the answer is about another commit")
        status = answer["status"]
    except UNREADABLE as error:
        point.open.append(f"cannot read whether main contains the commit: {error}")
        return
    if status in ("ahead", "identical"):
        point.proved.append("main contains the commit")
    elif status in ("behind", "diverged"):
        point.failed.append("main does not contain the commit")
    else:
        point.open.append(f"cannot read whether main contains the commit: its status is '{status}'")


def check_changelog(point, root, sha, published, last):
    """Check the section of the candidate and what is outside it. Return the version, if there is one."""
    try:
        lines = git(root, "cat-file", "blob", f"{sha}:{release.CHANGELOG}").decode().split("\n")
        starts = [index for index, line in enumerate(lines) if line.startswith("## ")]
        if not starts or lines[starts[0]] != "## Unreleased":
            raise ValueError("the first section is not '## Unreleased'")
    except UNREADABLE as error:
        point.open.append(f"cannot read {release.CHANGELOG} at the commit: {error}")
        return None
    start, end = [*starts[1:], len(lines), len(lines)][:2]
    heading = lines[start] if start < len(lines) else ""
    dated = release.DATED.fullmatch(heading)
    version = dated and dated[1]
    if not dated:
        point.failed.append(f"no version and date in the section after '## Unreleased': '{heading}'")
    else:
        try:
            datetime.date.fromisoformat(heading[-10:])
            point.proved.append(f"the changelog has a section '{heading[3:]}'")
        except ValueError:
            point.failed.append(f"'{heading}' has an impossible date")
        if not release.VERSION.fullmatch(version):
            point.open.append(f"the rules for the next version do not cover {version}: judge it yourself")
        candidate = check_entries(point, ["## Unreleased", *lines[start + 1:end]], set())
        parts = [part for parts in candidate.categories.values() for part in parts] if candidate else []
        # Preparation dates an empty section when no commit needs an entry, so this is not a failure.
        if candidate and not (parts and all(map(release.split_entries, parts))):
            point.open.append(f"the section '{heading[3:]}' or a category in it has no entry: judge it yourself")
    if isinstance(published, release.Stop):
        point.open.append(f"cannot tell which sections were published: {published}")
        return version
    if not any(lines[index].startswith(f"## {last} - ") for index in starts):
        point.open.append(f"the changelog has no section of the last published release, {last}, so it can be cut")
    outside = check_entries(point, lines[:start] + lines[end:] if dated else lines, published)
    if outside and outside.entries:
        point.failed.append(f"{len(outside.entries)} unreleased entries are outside the section of the candidate, the"
                            f" first is: {release.first_line(outside.entries[0])}")
    return version


def check_entries(point, lines, published):
    """Check the migration text of every breaking entry that was not published. Return what was read, if possible."""
    try:
        changelog = release.Changelog("\n".join(lines), published)
    except release.Stop as error:
        point.open.append(f"cannot read the entries: {error}")
        return None
    point.failed += release.missing([], [], changelog.breaking)
    return changelog


def check_validation(point, fetch, root, sha, on_main):
    if on_main != "proved":
        point.open.append("not run, because it is not proved that main contains the commit")
        return
    with tempfile.TemporaryDirectory(prefix="candidate-gate-", ignore_cleanup_errors=True) as directory:
        try:
            code = validate(pathlib.Path(directory), root, sha)
        except UNREADABLE as error:
            point.open.append(f"cannot validate a clean checkout: {error}")
            code = None
    if os.path.exists(directory):
        print(f"Cannot remove the temporary checkout {directory}. Remove it yourself.", file=sys.stderr)
    if code is None:
        return
    if code == 0:
        point.proved.append("'task validate' passed on a clean checkout of the commit")
    elif code < 0 or code >= 126:
        # A signal, a tool that is missing or cannot run, or a precondition of a task.
        point.open.append(f"'task validate' did not finish: exit code {code}")
    else:
        try:
            if fetch(f"commits/{sha}")["sha"] != sha:
                raise ValueError("the answer is about another commit")
            point.failed.append(f"'task validate' ended with exit code {code}. Its output shows whether a check failed"
                                " or a tool is missing")
        except UNREADABLE as error:
            point.open.append(f"'task validate' ended with exit code {code}, but the network does not answer: {error}")


def validate(checkout, root, sha):
    """Run the full validation on a clean checkout of the commit and return its exit code."""
    if git(root, "rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ValueError("this checkout is shallow, so the history of the commit is not complete")
    git(checkout, "init", "--quiet")
    git(checkout, "fetch", "--quiet", "--no-tags", str(root), sha)
    git(checkout, "checkout", "--quiet", "--detach", sha)
    # Without this file, Task would search for one in the directories above.
    if not (checkout / "Taskfile.yml").is_file():
        raise ValueError("the commit has no Taskfile.yml")
    # A relative path belongs to the checkout of the maintainer.
    tools = root / os.environ.get("VENV_BIN", ".venv/bin")
    # Without --exit-code, Task ends with 201 for a failed check and for a missing tool alike.
    return subprocess.run(["task", "--exit-code", "validate", f"VENV_BIN={tools}"], cwd=checkout, env=environment(),
                          stdout=sys.stderr, stderr=sys.stderr).returncode


def read_reports(fetch, path, key, commits, sha):
    """Yield the items of a list that states its total and the commit it is about.

    An item counts even when the rest of the list cannot be read, so that a known failure is not lost.
    """
    seen, page, grown = set(), 1, True
    while grown:
        answer = fetch(f"commits/{sha}/{path}?per_page=100&page={page}")
        if any(commit != sha for commit in commits(answer)):
            raise ValueError("the answer is about another commit")
        before = len(seen)
        for item in answer[key]:
            if item["id"] not in seen:
                seen.add(item["id"])
                yield item
        total = answer["total_count"]
        page, grown = page + 1, before < len(seen) < total
    if len(seen) != total:
        raise ValueError(f"the answer has {len(seen)} of {total} reports")


def check_reports(point, fetch, sha):
    reports = []
    try:
        for run in read_reports(fetch, "check-runs", "check_runs",
                                lambda answer: [run["head_sha"] for run in answer["check_runs"]], sha):
            reports.append((run["name"], run["conclusion"] if run["status"] == "completed" else run["status"]))
    except UNREADABLE as error:
        point.open.append(f"cannot read the check runs: {error}")
    try:
        # The combined state is not used: it is 'pending' when there is no status.
        for status in read_reports(fetch, "status", "statuses", lambda answer: [answer["sha"]], sha):
            reports.append((status["context"], status["state"]))
    except UNREADABLE as error:
        point.open.append(f"cannot read the commit statuses: {error}")
    for name, state in reports:
        if state in FAILURES:
            point.failed.append(f"{name}: {state}")
        elif state != "success":
            point.open.append(f"{name}: {state}")
    passed = [name for name, state in reports if state == "success"]
    if passed:
        point.proved.append(f"{len(passed)} of {len(reports)} reports passed: {', '.join(map(str, passed))}")
    elif not reports and not point.open:
        point.open.append("no check reported")


def check_version(point, fetch, version, published, last):
    if not version:
        point.open.append("the changelog gives no version")
        return
    if isinstance(published, release.Stop):
        point.open.append(str(published))
    elif version in published:
        point.failed.append(f"a published release has the version {version}")
    tags, page = set(), 1
    try:
        while batch := fetch(f"tags?per_page=100&page={page}"):
            tags |= {tag["name"].removeprefix("v") for tag in batch}
            page += 1
    except UNREADABLE as error:
        point.open.append(f"cannot read the tags: {error}")
    if version in tags:
        point.failed.append(f"a tag has the version {version}")
    elif last and last not in tags:
        point.open.append(f"cannot read the tags: the last published release, {last}, is not among them")
    else:
        point.proved.append(f"no tag and no published release has the version {version}")


def check(sha, root, fetch):
    points = {1: Point("The commit is on main; version, date and migration text are present"),
              2: Point("Validation and safety checks pass on a clean checkout"),
              3: Point("The GitHub checks that reported have passed"),
              5: Point("No tag and no published release has the version")}
    try:
        published, last, _ = release.read_releases(fetch)
    except release.Stop as error:
        published, last = error, None
    check_main(points[1], fetch, sha)
    on_main = points[1].result
    version = check_changelog(points[1], root, sha, published, last)
    check_validation(points[2], fetch, root, sha, on_main)
    check_reports(points[3], fetch, sha)
    check_version(points[5], fetch, version, published, last)
    return points


def report(sha, points):
    print(f"Candidate gate for {sha}\n\nWhat a check can prove:\n")
    for number, point in points.items():
        print(f"- {number}: {point.result}. {point.title}.")
        # Only what decided the result, and what is open beside a failure.
        for reason in point.proved if point.result == "proved" else point.failed + point.open:
            print(f"  - {printable(reason)}")
    print("\nOpen, because only the maintainer can confirm it:\n")
    for part in MAINTAINER:
        print(f"- {part}")
    failed = [str(number) for number, point in points.items() if point.result == "failed"]
    unread = [str(number) for number, point in points.items() if point.result == "open"]
    print(f"\nFailed: {', '.join(failed)}." if failed else "\nNo point failed.")
    print("Open points remain, so the gate is not passed: "
          + (f"{', '.join(unread)} above, and " if unread else "") + "the parts of the maintainer.")
    return 1 if failed else 0


def full_sha(value):
    if not re.fullmatch(r"[0-9a-f]{40}", value):
        raise argparse.ArgumentTypeError(f"'{value}' is not a full commit SHA of 40 lowercase hexadecimal characters")
    return value


def main(arguments=None, root=pathlib.Path(__file__).resolve().parent.parent, fetch=release.fetch):
    parser = argparse.ArgumentParser(description="Report which points of the candidate gate are proved for a commit.")
    parser.add_argument("sha", type=full_sha, metavar="SHA", help="the full SHA of the candidate commit")
    sha = parser.parse_args(arguments).sha
    return report(sha, check(sha, root, fetch))


if __name__ == "__main__":
    sys.exit(main())
