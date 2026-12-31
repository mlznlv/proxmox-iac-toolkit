#!/usr/bin/env python3
"""Check that prepare-release.py derives, moves and stops as ADR 0021 decides.

Every test builds a fictional history in a temporary repository and answers for
the GitHub API itself. It contacts nothing, needs no credential and never reads
or changes this repository's history or changelog.

Usage: python3 scripts/check-prepare-release.py
Requires: git.
"""

import contextlib
import datetime
import http.client
import importlib.util
import io
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
import urllib.error

sys.dont_write_bytecode = True
SCRIPT = pathlib.Path(__file__).resolve().with_name("prepare-release.py")
SPEC = importlib.util.spec_from_file_location("prepare_release", SCRIPT)
command = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(command)

TODAY = datetime.date(2030, 1, 2)
ALPHA = "0.1.0-alpha.1"
HEAD = "# Changelog\n\nA fictional changelog.\n\n"
RELEASED = "\n### Added\n\n- **A first component.**\n"
ENTRY = "- **A fictional option.** Omit it and no migration is needed.\n"
BREAKING = "- **Breaking: an input is required.** To migrate:\n  - Set it.\n"
OTHER_BREAKING = "- **Breaking: an output is gone.** So far unused, so no migration is needed.\n"


def changelog(unreleased="", *sections, release=ALPHA):
    """Return a changelog. Each section is a pair of a version and its text."""
    text = f"{HEAD}## Unreleased\n\n{unreleased}"
    for version, body in [*sections, (release, RELEASED)]:
        text = f"{text.rstrip()}\n\n## {version} - 2029-01-01\n{body}"
    return text


def changed(*entries):
    return "### Changed\n\n" + "".join(entries)


class PrepareRelease(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = pathlib.Path(work.name)
        self.changelog = self.root / "CHANGELOG.md"
        self.start()

    def start(self, version=ALPHA):
        """Begin a new history whose first commit is the release."""
        self.root = pathlib.Path(tempfile.mkdtemp(dir=self.root))
        self.changelog = self.root / "CHANGELOG.md"
        self.git("init", "-q")
        self.git("config", "user.email", "fictional@example.invalid")
        self.git("config", "user.name", "Fictional")
        self.version = version
        self.release = self.commit("chore: release", changelog(release=version))
        self.releases = [{"tag_name": f"v{version}", "draft": False, "published_at": "2029-01-01T00:00:00Z"}]

    def git(self, *arguments):
        return subprocess.run(["git", *arguments], cwd=self.root, check=True, capture_output=True, text=True).stdout

    def commit(self, message, text=None):
        if text is not None:
            self.changelog.write_text(text)
        self.git("add", "--all")
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.git("rev-parse", "HEAD").strip()

    def fetch(self, path):
        if path.startswith("releases?"):
            return self.releases if path.endswith("&page=1") else []
        self.assertEqual(path, f"commits/tags/v{self.version}")
        return {"sha": self.release}

    def run_command(self, *arguments, fetch=None):
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            status = command.main(arguments, self.root, fetch or self.fetch, TODAY)
        return status, output.getvalue(), errors.getvalue()

    def assert_version(self, version, *arguments):
        status, output, errors = self.run_command(*arguments)
        self.assertEqual(status, 0, errors)
        self.assertIn(f"- Version: `{version}`, after `{self.version}`", output)
        self.assertIn(f"\n## Unreleased\n\n## {version} - 2030-01-02\n", self.changelog.read_text())
        self.assertEqual(self.git("status", "--porcelain"), " M CHANGELOG.md\n")
        return output

    def assert_no_release(self, *arguments):
        before = self.changelog.read_bytes()
        status, output, errors = self.run_command(*arguments)
        self.assertEqual(status, 0, errors)
        self.assertIn("- Version: no release", output)
        self.assertEqual(self.changelog.read_bytes(), before)

    def assert_stop(self, reason, *arguments, fetch=None):
        """The stop names its reason and changes nothing, in a clean tree and in an edited one."""
        clean = self.changelog.read_bytes()
        for content in (clean, clean + b"\nAn edit that is not committed.\n"):
            self.changelog.write_bytes(content)
            before = self.git("status", "--porcelain")
            status, output, errors = self.run_command(*arguments, fetch=fetch)
            self.assertEqual(status, 1, output)
            self.assertIn(reason, errors)
            self.assertEqual(self.changelog.read_bytes(), content)
            self.assertEqual(self.git("status", "--porcelain"), before)
        self.changelog.write_bytes(clean)
        return output, errors

    def test_each_row_from_both_version_forms(self):
        entry, breaking = changed(ENTRY), changed(BREAKING)
        for version, higher, lower in (("0.1.0-alpha.9", "0.2.0-alpha.1", "0.1.0-alpha.10"),
                                       ("0.9.9", "0.10.0", "0.9.10")):
            cases = [(f"{kind}: change", None, lower) for kind in ("feat", "fix", "perf", "revert")]
            cases += [(f"{kind}: change", None, None)
                      for kind in ("docs", "refactor", "test", "build", "ci", "chore", "style")]
            cases += [("docs(scope): change", entry, lower), ("chore!: change", breaking, higher),
                      ("docs: change", breaking, higher)]
            for subject, unreleased, expected in cases:
                with self.subTest(version=version, subject=subject, unreleased=unreleased):
                    self.start(version)
                    self.commit(subject, unreleased and changelog(unreleased, release=version))
                    self.assert_version(expected) if expected else self.assert_no_release()

    def test_no_commit_is_no_release(self):
        self.assert_no_release()

    def test_each_breaking_mark_alone(self):
        for message in ("fix!: change", "fix(scope)!: change", "fix: change\n\nBREAKING CHANGE: an input is required"):
            with self.subTest(message=message):
                self.start()
                sha = self.commit(message)
                self.assert_stop(f"breaking without a 'Breaking:' entry of its own: {sha[:7]}")
                self.changelog.write_text(changelog(changed(BREAKING)))
                self.assert_version("0.2.0-alpha.1", "--entry", f"{sha}=an input is required")
        for entry in (BREAKING, BREAKING.replace("**", ""), BREAKING.replace("Breaking:", "Breaking**:**"),
                      BREAKING.replace("Breaking:", "BREAKING:")):
            with self.subTest(entry=entry):
                self.start()
                self.commit("fix: change", changelog(changed(entry)))
                self.assert_version("0.2.0-alpha.1")

    def test_mark_inside_a_squash_body_is_not_a_mark(self):
        self.commit("fix: change\n\n* feat!: first attempt\n\nNo BREAKING CHANGE: here")
        self.assert_version("0.1.0-alpha.2")

    def test_each_breaking_change_needs_its_own_entry(self):
        first = self.commit("feat!: first", changelog(changed(BREAKING)))
        second = self.commit("feat!: second")
        errors = self.assert_stop(f"entry of its own: {second[:7]}")[1]
        self.assertNotIn(first[:7], errors)
        self.assert_stop("an entry or a commit twice", "--entry", f"{first}=required", "--entry", f"{second}=required")
        self.assert_stop(f"entry of its own: {first[:7]}", "--entry", f"{second}=an input is required")

    def test_moving_an_entry_does_not_take_it(self):
        self.commit("feat!: first", changelog(changed(BREAKING, *[ENTRY] * 5)))
        self.commit("feat!: second", changelog(changed(*[ENTRY] * 5, OTHER_BREAKING, BREAKING)))
        self.assert_version("0.2.0-alpha.1")

    def test_later_commit_writes_the_entry(self):
        sha = self.commit("feat!: change")
        self.commit("docs: complete the changelog", changelog(changed(OTHER_BREAKING, BREAKING)))
        self.assert_stop(f"entry of its own: {sha[:7]}")
        for text, count in (("no such text", 0), ("Breaking:", 2)):
            self.assert_stop(f"is in {count} 'Breaking:' entries", "--entry", f"{sha}={text}")
        output = self.assert_version("0.2.0-alpha.1", "--entry", f"{sha[:7]}=an input\n is required")
        self.assertIn(f'- {sha[:7]} feat!: change: its entry is "**Breaking: an input is required.** To migrate:"',
                      output)

    def test_breaking_entry_needs_a_migration(self):
        for text in ("It is required.", "To migrate:", "There is no way To migrate.", "A migration is needed."):
            with self.subTest(text=text):
                self.start()
                self.commit("feat!: change", changelog(changed(f"- **Breaking: an input.** {text}\n", ENTRY)))
                self.assert_stop("neither 'To migrate' with steps nor 'no migration is needed': **Breaking: an input.**")

    def test_change_and_its_revert(self):
        original = self.commit("feat!: change", changelog(changed(BREAKING)))
        revert = self.commit(f'Revert "feat!: change"\n\nThis reverts commit {original}.', changelog())
        self.assertIn(f"- {revert[:7]} Revert", self.assert_stop("no valid type")[0])
        self.assert_stop("is not newer than", "--cancel", f"{original}={revert}: reason")
        self.assert_stop("has more than one answer", "--cancel", f"{revert}={original}: reason",
                         "--class", f"{revert}=revert: reason")
        self.assert_no_release("--cancel", f"{revert}={original}: Withdrawn.")

    def test_unconfirmed_revert_counts(self):
        original = self.commit("feat: change")
        revert = self.commit("revert: change")
        output = self.assert_version("0.1.0-alpha.2")
        self.assertIn(f"Reverts that still count. Confirm one with --cancel 'REVERT=ORIGINAL: reason':\n\n"
                      f"- {revert[:7]} revert: change\n", output)
        self.git("checkout", "-q", "--", ".")
        self.assert_no_release("--cancel", f"{revert}={original}: Withdrawn.")

    def test_only_a_revert_cancels_a_change(self):
        for subject in ("feat: other change", "feat!: other change", "Withdraw the change"):
            with self.subTest(subject=subject):
                self.start()
                original = self.commit("feat: change")
                other = self.commit(subject)
                self.assert_stop(f"{other[:7]} {subject}: its subject does not mark a revert",
                                 "--cancel", f"{other}={original}: Withdrawn.")

    def test_unpublished_section_is_read_again(self):
        fixed = "\n### Fixed\n\n- **A fix.**\n\n### Changed\n\n" + BREAKING
        self.commit("feat!: change", changelog(changed(ENTRY), ("0.2.0-alpha.1", fixed)))
        self.assert_version("0.2.0-alpha.1")
        text = (f"{HEAD}## Unreleased\n\n## 0.2.0-alpha.1 - 2030-01-02\n\n### Changed\n\n{ENTRY}{BREAKING}\n"
                f"### Fixed\n\n- **A fix.**\n\n## {ALPHA} - 2029-01-01\n{RELEASED}")
        self.assertEqual(self.changelog.read_text(), text)
        self.assert_version("0.2.0-alpha.1")
        self.assertEqual(self.changelog.read_text(), text)

    def test_entry_text_is_moved_unchanged(self):
        paragraph = "A free paragraph,  with\ttabs and é.\nIts second line.\n"
        first = f"{ENTRY}  - Nested.\n\n  A second paragraph.\n\n{paragraph}"
        self.commit("feat: change", changelog(f"### Added\n\n{first}\n### Empty\n",
                                              ("0.1.0-alpha.2", f"\n### Added\n\n{ENTRY}")))
        self.assert_version("0.1.0-alpha.2")
        self.assertEqual(self.changelog.read_text(),
                         f"{HEAD}## Unreleased\n\n## 0.1.0-alpha.2 - 2030-01-02\n\n### Added\n\n{first}\n{ENTRY}\n"
                         f"## {ALPHA} - 2029-01-01\n{RELEASED}")

    def test_breaking_paragraph_is_an_entry(self):
        self.commit("docs: change", changelog(changed("Breaking: an input. To migrate, set it.\n")))
        self.assert_version("0.2.0-alpha.1")

    def test_commits_without_an_entry_are_listed(self):
        title = "Decide whether an entry is missing:\n\n"
        self.commit("feat: with an entry", changelog(changed(ENTRY)))
        listed = [f"- {self.commit(f'{kind}: change')[:7]} {kind}: change"
                  for kind in ("feat", "fix", "perf", "revert")]
        self.commit("docs: change")
        tooling = self.commit("fix: tooling only")
        untyped = self.commit("Change without a type")
        output = self.assert_stop("no valid type")[0]
        self.assertIn(title + "\n".join([*listed, f"- {tooling[:7]} fix: tooling only"]) + "\n\n", output)
        output = self.assert_version("0.1.0-alpha.2", "--class", f"{tooling}=build: Only tooling.",
                                     "--class", f"{untyped}=feat: Adds an input.")
        self.assertIn(title + "\n".join([*listed, f"- {untyped[:7]} Change without a type"]) + "\n\n", output)

    def test_commit_without_a_type_needs_a_class(self):
        for subject in ("Change", "Feat: change", "feature: change", "feat:change", "feat : change"):
            with self.subTest(subject=subject):
                self.start()
                sha = self.commit(subject)
                self.assert_stop(f"no valid type: {sha[:7]} {subject}")
                self.assert_no_release("--class", f"{sha}=docs: Only text.")

    def test_answers_are_printed_and_not_stored(self):
        wrong = self.commit("feat!: change")
        self.assert_no_release("--class", f"{wrong}=ci: Only a\n workflow.")
        output = self.run_command("--class", f"{wrong[:7]}=ci: Only a\n workflow.")[1]
        self.assertIn(f"Answers of the maintainer:\n\n- {wrong[:7]} feat!: change: classified as `ci`. "
                      "Only a workflow.\n", output)
        self.assert_stop("entry of its own")

    def test_all_reasons_are_named_together(self):
        untyped = self.commit("Change", changelog(changed("- **Breaking: an input.**\n")))
        breaking = self.commit("fix!: change")
        errors = self.assert_stop("no valid type")[1]
        self.assertIn(f"--class '{untyped[:7]}=type[!]: reason'", errors)
        self.assertIn(f"--entry '{breaking[:7]}=text of the entry'", errors)
        self.assertIn("neither 'To migrate'", errors)

    def test_wrong_answers(self):
        sha = self.commit("fix: change", changelog(changed(BREAKING)))
        for reason, *arguments in (
                ("cannot read the answer", "--class", f"{sha}=feature: reason"),
                ("cannot read the answer", "--class", f"{sha}=feat"),
                ("cannot read the answer", "--class", f"{sha}=feat: "),
                ("cannot read the answer", "--cancel", f"{sha}={self.release}"),
                ("cannot read the answer", "--entry", f"{sha}="),
                ("names no commit", "--class", f"{self.release}=feat: reason"),
                ("is classified twice", "--class", f"{sha}=feat: reason", "--class", f"{sha}=fix: reason"),
                ("is not marked as breaking", "--entry", f"{sha}=an input is required")):
            with self.subTest(arguments=arguments):
                self.assert_stop(reason, *arguments)

    def test_unreadable_release(self):
        self.commit("feat: change")
        release = self.releases[0]

        def failing(error):
            def fetch(path):
                raise error
            return fetch

        for error in (urllib.error.URLError("no network"), TimeoutError("timed out"), ValueError("not JSON"),
                      http.client.IncompleteRead(b"[")):
            with self.subTest(error=error):
                self.assert_stop("cannot read the last published release", fetch=failing(error))
        for releases in ([], [{**release, "draft": True}], {"message": "refused"}, [{"draft": False}],
                         [{**release, "tag_name": "v1.0.0"}], [{**release, "tag_name": "nightly"}],
                         [{**release, "published_at": None}]):
            with self.subTest(releases=releases):
                self.releases = releases
                self.assert_stop("cannot read the last published release")
        self.releases = [release]
        self.assert_stop("cannot read the last published release",
                         fetch=lambda path: self.fetch(path) if "?" in path else {"message": "Not Found"})

    def test_network_failure_of_the_real_reader(self):
        refused = urllib.error.HTTPError("https://api.example.invalid", 403, "rate limit exceeded", None, None)
        for failure in ({"side_effect": refused}, {"return_value": io.BytesIO(b'[{"tag_name": "v0')}):
            with self.subTest(failure=failure), unittest.mock.patch("urllib.request.urlopen", **failure):
                self.assertEqual(self.run_command(fetch=command.fetch)[0], 1)

    def test_last_release_is_read_from_all_pages(self):
        old = {"tag_name": "v0.1.0-alpha.0", "draft": False, "published_at": "2028-01-01T00:00:00Z"}
        pages = {"releases?per_page=100&page=1": [old], "releases?per_page=100&page=2": self.releases}
        published, last, sha = command.read_releases(
            lambda path: pages.get(path, []) if "?" in path else self.fetch(path))
        self.assertEqual((published, last, sha), ({"0.1.0-alpha.0", ALPHA}, ALPHA, self.release))

    def test_published_version_is_not_used_again(self):
        self.releases.append({"tag_name": "v0.1.0-alpha.2", "draft": False, "published_at": "2028-01-01T00:00:00Z"})
        self.commit("feat: change")
        self.assert_stop("0.1.0-alpha.2 follows 0.1.0-alpha.1 but is already published")

    def test_unreadable_history(self):
        reason = "cannot read the full history since the last published release"
        self.commit("feat: change")
        release = self.release
        self.release = "0" * 40
        self.assert_stop(reason)
        self.git("checkout", "-q", "--orphan", "other")
        self.commit("feat: unrelated")
        self.release = release
        self.assert_stop(reason)
        self.commit("docs: change")
        self.release = self.git("rev-parse", "HEAD").strip()
        self.git("clone", "-q", "--depth=1", self.root.as_uri(), "shallow")
        self.root /= "shallow"
        self.changelog = self.root / "CHANGELOG.md"
        self.assert_stop(f"{reason}: the checkout is shallow")

    def test_release_that_is_newer_than_head(self):
        self.release = self.commit("feat: change")
        self.git("checkout", "-q", "HEAD~1")
        self.assert_stop("is not in HEAD")

    def test_unexpected_changelog(self):
        self.commit("feat: change")
        good = changelog(changed(ENTRY))
        for reason, text in (
                ("the first section is not '## Unreleased'", good.replace("## Unreleased", "## Next")),
                ("the first section is not '## Unreleased'", ""),
                ("unexpected section '## 0.1.0-alpha.2'", good.replace("## 0.1.0-alpha.1 - 2029-01-01",
                                                                       "## 0.1.0-alpha.2")),
                ("text outside a category", good.replace("### Changed\n", "")),
                ("text outside a category", changelog(changed(ENTRY), ("0.1.0-alpha.2", f"\n{ENTRY}")))):
            with self.subTest(text=text):
                self.changelog.write_text(text)
                self.assert_stop(reason)

    def test_failed_write_leaves_the_changelog(self):
        self.commit("feat: change", changelog(changed(ENTRY)))
        with unittest.mock.patch("os.replace", side_effect=OSError("disk full")):
            self.assert_stop("cannot write CHANGELOG.md: disk full")

    def test_git_configuration_does_not_change_the_result(self):
        self.git("config", "color.ui", "always")
        self.git("config", "log.showSignature", "true")
        self.git("config", "diff.external", "false")
        self.commit("feat!: change", changelog(changed(BREAKING)))
        self.assert_version("0.2.0-alpha.1")

    def test_history_shaped_like_the_example_of_the_decision(self):
        self.commit("feat: break without a mark", changelog(changed(BREAKING)))
        self.commit("chore: rename", changelog(changed(BREAKING, ENTRY)))
        text = self.commit("Describe the audience")
        upgrade = self.commit("Upgrade the provider\n\n* feat!: upgrade the provider")
        answers = ["--class", f"{text}=docs: Only text."]
        self.assert_stop(f"entry of its own: {upgrade[:7]}", *answers, "--class", f"{upgrade}=build!: It breaks.")
        self.assert_version("0.2.0-alpha.1", *answers, "--class", f"{upgrade}=build: Nothing has to change.")


def main():
    # The maintainer's own Git configuration and environment must not reach the fixtures.
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        del os.environ[name]
    os.environ.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    tests = list(unittest.defaultTestLoader.loadTestsFromTestCase(PrepareRelease))
    failures = 0
    for test in tests:
        result = unittest.TestResult()
        test.run(result)
        traces = [trace for _, trace in result.failures + result.errors]
        failures += bool(traces)
        print(f"{'FAIL' if traces else 'ok  '} {test.id().rpartition('.test_')[2].replace('_', ' ')}")
        for trace in traces:
            print(trace, file=sys.stderr)
    print(f"{len(tests)} tests, {failures} failure(s).")
    return 1 if failures or not tests else 0


if __name__ == "__main__":
    sys.exit(main())
