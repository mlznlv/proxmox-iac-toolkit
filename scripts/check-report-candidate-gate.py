#!/usr/bin/env python3
"""Check that report-candidate-gate.py proves, fails and leaves open what ADR 0021 decides.

Every test builds a fictional history in a temporary repository, answers for
the GitHub API itself and puts a stand-in for Task first on PATH. It contacts
nothing, needs no credential and never reads or changes this repository.

Usage: python3 scripts/check-report-candidate-gate.py
Requires: git.
"""

import contextlib
import copy
import http.client
import importlib.util
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
import urllib.error

sys.dont_write_bytecode = True
SCRIPT = pathlib.Path(__file__).resolve().with_name("report-candidate-gate.py")
SPEC = importlib.util.spec_from_file_location("report_candidate_gate", SCRIPT)
command = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(command)

OLD, NEW = "0.1.0-alpha.1", "0.2.0-alpha.1"
OTHER = "0" * 40
ENTRY = "- **A fictional option.** Omit it and no migration is needed.\n"
BREAKING = "- **Breaking: an input is required.** To migrate:\n  - Set it.\n"
UNCLEAR = "- **Breaking: an input is required.**\n"
# Like Task, it hides the exit code of a failed command unless it is told not to.
TASK = """#!{python}
import json, os, pathlib, subprocess, sys
git = lambda *arguments: subprocess.run(["git", *arguments], capture_output=True, text=True, check=True).stdout
pathlib.Path({record!r}).write_text(json.dumps(dict(
    arguments=sys.argv[1:], directory=os.getcwd(), environment=dict(os.environ), head=git("rev-parse", "HEAD").strip(),
    commits=len(git("rev-list", "HEAD").split()), references=git("for-each-ref"), status=git("status", "--porcelain"))))
print("output of the validation")
code = {code}
if code < 0:
    os.kill(os.getpid(), -code)
sys.exit(code if code == 0 or "--exit-code" in sys.argv else 201)
"""


def changelog(*sections, unreleased=""):
    """Return a changelog. Each section is a pair of its heading and its entries."""
    text = f"# Changelog\n\n## Unreleased\n\n{unreleased and category(unreleased)}"
    for heading, entries in [*sections, (f"{OLD} - 2029-01-01", ENTRY)]:
        text += f"## {heading}\n\n{category(entries)}"
    return text


def category(entries):
    return f"### Changed\n\n{entries}\n"


class ReportCandidateGate(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = pathlib.Path(work.name)
        self.root, self.record, self.temporary = (self.work / name for name in ("root", "record", "temporary"))
        (self.work / "bin").mkdir()
        self.root.mkdir()
        self.temporary.mkdir()
        patches = (unittest.mock.patch.dict(os.environ, PATH=f"{self.work / 'bin'}{os.pathsep}{os.environ['PATH']}"),
                   unittest.mock.patch.object(tempfile, "tempdir", str(self.temporary)))
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        os.environ.pop("VENV_BIN", None)
        self.git("init", "-q")
        self.git("config", "user.email", "fictional@example.invalid")
        self.git("config", "user.name", "Fictional")
        (self.root / "Taskfile.yml").write_text("version: '3'\n")
        self.commit(changelog())
        self.candidate(changelog((f"{NEW} - 2030-01-02", BREAKING)))
        self.task(0)

    def git(self, *arguments):
        return subprocess.run(["git", *arguments], cwd=self.root, check=True, capture_output=True, text=True).stdout

    def commit(self, text):
        (self.root / "CHANGELOG.md").write_text(text)
        self.git("add", "--all")
        self.git("commit", "-q", "--allow-empty", "-m", "docs: change")
        return self.git("rev-parse", "HEAD").strip()

    def candidate(self, text):
        """Commit a changelog, and answer for that commit as GitHub does when nothing is wrong."""
        self.sha = self.commit(text)
        run = {"id": 1, "head_sha": self.sha, "name": "Validate", "status": "completed", "conclusion": "success"}
        self.answers = {
            "releases": [{"tag_name": f"v{OLD}", "draft": False, "published_at": "2029-01-01T00:00:00Z"}],
            f"commits/tags/v{OLD}": {"sha": "1" * 40},
            f"compare/{self.sha}...main": {"base_commit": {"sha": self.sha}, "status": "ahead"},
            f"commits/{self.sha}": {"sha": self.sha},
            f"commits/{self.sha}/check-runs": {"total_count": 1, "check_runs": [run]},
            f"commits/{self.sha}/status": {"sha": self.sha, "state": "pending", "total_count": 0, "statuses": []},
            "tags": [{"name": f"v{OLD}"}],
        }

    def task(self, code):
        path = self.work / "bin/task"
        path.write_text(TASK.format(python=sys.executable, record=str(self.record), code=code))
        path.chmod(0o755)

    def path(self, name):
        """Return the full path of an answer about the candidate."""
        return {"compare": f"compare/{self.sha}...main", "commit": f"commits/{self.sha}"}.get(
            name, f"commits/{self.sha}/{name}")

    def respond(self, request, **_):
        """Answer a request in the place of urlopen. An answer is an error, raw bytes or a JSON value."""
        path, _, query = request.removeprefix(command.release.API).partition("?")
        answer = self.answers[path]
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, bytes):
            return io.BytesIO(answer)
        if isinstance(answer, list) and not query.endswith("page=1"):
            answer = []
        return io.BytesIO(json.dumps(answer).encode())

    def run_command(self, *arguments):
        output = io.StringIO()
        with tempfile.TemporaryFile("w+") as errors:
            with (contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors),
                  unittest.mock.patch("urllib.request.urlopen", self.respond)):
                status = command.main(arguments or [self.sha], self.root)
            errors.seek(0)
            self.errors = errors.read()
        self.assertEqual(list(self.temporary.iterdir()), [], "the temporary checkout is left")
        return status, output.getvalue()

    def assert_point(self, number, result, reason="", others="proved"):
        """The point has the result with the reason, and every other point has the other result."""
        status, output = self.run_command()
        reasons = output.split(f"\n- {number}: {result}. ")
        self.assertEqual(len(reasons), 2, output)
        self.assertIn(reason, reasons[1].split("\n- ")[0].split("\n\n")[0])
        for other in {1, 2, 3, 5} - {number}:
            if others:
                self.assertIn(f"\n- {other}: {others}. ", output)
        self.assertEqual(status, 1 if ": failed. " in output else 0, output)
        self.assertIn("\nOpen points remain, so the gate is not passed: ", output)
        return output

    def test_everything_proved_still_leaves_open_points(self):
        status, output = self.run_command()
        self.assertEqual(status, 0, output)
        self.assertEqual(output.count(": proved. "), 4)
        for part in ("1: The text is complete", "2: The evidence", "3: Every expected source", "4: No blocking finding",
                     "5: No draft"):
            self.assertIn(f"\n- {part}", output.split("only the maintainer can confirm it:")[1])
        self.assertTrue(output.endswith("\nNo point failed.\nOpen points remain, so the gate is not passed: the parts"
                                        " of the maintainer.\n"), output)

    def test_one_open_and_one_failed_point(self):
        self.answers["tags"] = []
        output = self.assert_point(5, "open")
        self.assertIn("\nNo point failed.\nOpen points remain, so the gate is not passed: 5 above, and the parts", output)
        self.task(1)
        output = self.assert_point(2, "failed", others=None)
        self.assertIn("\nFailed: 2.\nOpen points remain, so the gate is not passed: 5 above, and the parts", output)

    def test_only_a_full_sha_is_accepted(self):
        for value in (self.sha[:39], self.sha + "0", self.sha.upper().replace("0", "A"), "main", "", self.sha + "\n"):
            with self.subTest(value=value), self.assertRaises(SystemExit) as stop:
                self.run_command(value)
            self.assertEqual(stop.exception.code, 2)

    def test_commit_on_main(self):
        answer = self.answers[self.path("compare")]
        for status, result in (("ahead", "proved"), ("identical", "proved"), ("behind", "failed"),
                               ("diverged", "failed"), ("unknown", "open"), (None, "open")):
            with self.subTest(status=status):
                self.record.unlink(missing_ok=True)
                answer["status"] = status
                output = self.assert_point(1, result, others=None)
                self.assertIn(f"\n- 2: {'proved' if result == 'proved' else 'open'}. ", output)
                self.assertEqual(self.record.exists(), result == "proved", "only a commit on main may run")

    def test_changelog_of_the_candidate(self):
        good = (f"{NEW} - 2030-01-02", BREAKING)
        for result, reason, text in (
                ("failed", "no version and date", changelog((NEW, ENTRY))),
                ("failed", "no version and date", changelog(("2030-01-02", ENTRY))),
                ("failed", "no version and date", "# Changelog\n\n## Unreleased\n"),
                ("failed", "impossible date", changelog((f"{NEW} - 2030-02-30", ENTRY))),
                ("failed", "neither 'To migrate'", changelog((f"{NEW} - 2030-01-02", UNCLEAR))),
                ("failed", "1 unreleased entries are outside", changelog(good, unreleased=ENTRY)),
                ("failed", "neither 'To migrate'", changelog(good, unreleased=UNCLEAR)),
                ("failed", "1 unreleased entries are outside", changelog(good, ("0.1.0-alpha.2 - 2029-02-01", BREAKING))),
                ("failed", "neither 'To migrate'", changelog(good, ("0.1.0-alpha.2 - 2029-02-01", UNCLEAR))),
                ("failed", "1 unreleased entries are outside", changelog(good, good)),
                ("open", "do not cover 0.3.0-beta.1", changelog(("0.3.0-beta.1 - 2030-01-02", ENTRY))),
                ("open", "has no entry", changelog((f"{NEW} - 2030-01-02", ""))),
                ("open", "has no entry", changelog(good).replace(category(BREAKING), "")),
                ("open", "has no entry", changelog((f"{NEW} - 2030-01-02", f"{BREAKING}\n### Fixed\n"))),
                ("open", "has no entry", changelog(good).partition("### Changed")[0]),
                ("open", "no section of the last published release", changelog(good).partition(f"## {OLD}")[0]),
                ("open", "is not '## Unreleased'", ""),
                ("open", "is not '## Unreleased'", changelog(good).replace("## Unreleased", "## Next")),
                ("open", "unexpected section", changelog(good, ("Older", ENTRY))),
                ("open", "outside a category", changelog(good).replace("### Changed\n", "", 1))):
            with self.subTest(text=text):
                self.candidate(text)
                self.assert_point(1, result, reason, others=None)

    def test_breaking_entry_of_a_published_release_is_not_judged(self):
        published = changelog().replace(ENTRY, UNCLEAR)
        self.candidate(published.replace(f"## {OLD}", f"## {NEW} - 2030-01-02\n\n{category(ENTRY)}## {OLD}"))
        self.assert_point(1, "proved")

    def test_changelog_is_read_at_the_commit(self):
        self.commit("# Changelog\n")
        self.assert_point(1, "proved")

    def test_unreadable_changelog(self):
        self.git("rm", "-q", "--cached", "CHANGELOG.md")
        self.git("commit", "-q", "-m", "docs: remove the changelog")
        sha = self.git("rev-parse", "HEAD").strip()
        for missing in (sha, OTHER):
            with self.subTest(sha=missing):
                self.answers = json.loads(json.dumps(self.answers).replace(self.sha, missing))
                self.sha = missing
                output = self.assert_point(1, "open", "cannot read CHANGELOG.md at the commit", others=None)
                self.assertIn("\n- 5: open. ", output)

    def test_unreadable_releases(self):
        for answer in ([], {"message": "refused"}, b"", b"[{", urllib.error.URLError("no network")):
            with self.subTest(answer=answer):
                self.answers["releases"] = answer
                output = self.assert_point(1, "open", "cannot read the last published release", others=None)
                self.assertIn("\n- 5: open. ", output)

    def test_validation_runs_on_a_clean_checkout_of_the_commit(self):
        self.commit("# Changelog\n")
        self.git("tag", "fictional")
        (self.root / "untracked").touch()
        private = dict(GITHUB_TOKEN="x", GH_TOKEN="x", ZIZMOR_GITHUB_TOKEN="x", TASK_DRY="1", GIT_DIR="/nonexistent")
        with unittest.mock.patch.dict(os.environ, private):
            output = self.assert_point(2, "proved")
        record = json.loads(self.record.read_text())
        self.assertEqual(record["arguments"], ["--exit-code", "validate", f"VENV_BIN={self.root / '.venv/bin'}"])
        self.assertEqual((record["head"], record["commits"]), (self.sha, 2))
        self.assertEqual((record["references"], record["status"]), ("", ""))
        self.assertEqual(pathlib.Path(record["directory"]).parent, self.temporary.resolve())
        self.assertEqual(set(private) & set(record["environment"]), set())
        self.assertNotIn("output of the validation", output)
        self.assertIn("output of the validation", self.errors)

    def test_validation_uses_the_tools_of_the_maintainer(self):
        for value, expected in (("tools/bin", self.root / "tools/bin"), ("/opt/tools/bin", "/opt/tools/bin")):
            with self.subTest(value=value), unittest.mock.patch.dict(os.environ, VENV_BIN=value):
                self.assert_point(2, "proved")
                self.assertEqual(json.loads(self.record.read_text())["arguments"][-1], f"VENV_BIN={expected}")

    def test_exit_codes_of_the_validation(self):
        for code, result in ((0, "proved"), (1, "failed"), (2, "failed"), (123, "failed"), (126, "open"),
                             (127, "open"), (201, "open"), (-9, "open")):
            with self.subTest(code=code):
                self.task(code)
                self.assert_point(2, result)

    def test_failed_validation_without_network_is_open(self):
        self.task(2)
        for answer in (urllib.error.URLError("no network"), b"", b'{"sha"', {}, {"sha": OTHER}):
            with self.subTest(answer=answer):
                self.answers[self.path("commit")] = answer
                self.assert_point(2, "open", "the network does not answer")

    def test_validation_that_cannot_start(self):
        # Only Git is on PATH, so that a real Task on this machine cannot answer.
        only_git = self.work / "only-git"
        only_git.mkdir()
        (only_git / "git").symlink_to(shutil.which("git"))
        with unittest.mock.patch.dict(os.environ, PATH=str(only_git)):
            self.assert_point(2, "open", "cannot validate a clean checkout")
        (self.root / "Taskfile.yml").unlink()
        self.candidate((self.root / "CHANGELOG.md").read_text())
        self.assert_point(2, "open", "the commit has no Taskfile.yml")

    def test_shallow_checkout_is_not_validated(self):
        self.git("clone", "-q", "--depth=1", self.root.as_uri(), str(self.work / "shallow"))
        self.root = self.work / "shallow"
        self.assert_point(2, "open", "shallow")

    def test_results_of_the_github_checks(self):
        runs, statuses = (self.answers[self.path(name)] for name in ("check-runs", "status"))
        run = runs["check_runs"][0]
        for status, conclusion, result in (
                ("completed", "success", "proved"), ("completed", "failure", "failed"),
                ("completed", "timed_out", "failed"), ("completed", "cancelled", "failed"),
                ("completed", "action_required", "failed"), ("completed", "startup_failure", "failed"),
                ("completed", "neutral", "open"), ("completed", "skipped", "open"), ("completed", "stale", "open"),
                ("completed", None, "open"), ("in_progress", None, "open"), ("queued", "success", "open")):
            with self.subTest(status=status, conclusion=conclusion):
                runs.update(total_count=2, check_runs=[run, {**run, "id": 2, "status": status, "conclusion": conclusion}])
                self.assert_point(3, result)
        runs.update(total_count=1, check_runs=[run])
        for state, result in (("success", "proved"), ("failure", "failed"), ("error", "failed"), ("pending", "open")):
            with self.subTest(state=state):
                statuses.update(total_count=1, statuses=[{"id": 1, "context": "Other", "state": state}])
                self.assert_point(3, result)

    def test_no_report_is_open(self):
        self.answers[self.path("check-runs")] = {"total_count": 0, "check_runs": []}
        self.assert_point(3, "open", "no check reported")

    def test_reports_are_read_from_all_pages(self):
        run = self.answers[self.path("check-runs")]["check_runs"][0]
        pages = {1: [run], 2: [{**run, "id": 2, "conclusion": "failure"}]}
        point = command.Point("fictional")

        def fetch(path):
            if "check-runs" in path:
                return {"total_count": 2, "check_runs": pages.get(int(path.rpartition("=")[2]), [])}
            return self.answers[self.path("status")]

        command.check_reports(point, fetch, self.sha)
        self.assertEqual(point.result, "failed")

    def test_failure_is_known_before_the_reports_break_off(self):
        runs, statuses = (self.answers[self.path(name)] for name in ("check-runs", "status"))
        run = runs["check_runs"][0]
        for broken in ({"message": "refused"}, {"total_count": 2, "check_runs": []}):
            with self.subTest(broken=broken):
                point = command.Point("fictional")
                pages = [{"total_count": 2, "check_runs": [{**run, "conclusion": "failure"}]}, broken]
                command.check_reports(point, lambda path: pages.pop(0) if "check-runs" in path else statuses, self.sha)
                self.assertEqual(point.result, "failed")
                self.assertIn("cannot read the check runs", point.open[0])
        statuses.update(total_count=2, statuses=[{"id": 1, "context": "Other", "state": "error"}])
        self.assert_point(3, "failed", "Other: error")

    def test_name_of_a_check_cannot_imitate_a_result(self):
        self.answers[self.path("check-runs")]["check_runs"][0].update(name="x\n- 3: proved.\x1b[2J", conclusion="failure")
        self.assertIn("  - x - 3: proved. [2J: failure\n", self.assert_point(3, "failed"))

    def test_version_that_exists(self):
        for name in (f"v{NEW}", NEW):
            with self.subTest(tag=name):
                self.answers["tags"] = [{"name": name}, {"name": f"v{OLD}"}]
                self.assert_point(5, "failed", f"a tag has the version {NEW}")
        self.answers["tags"] = [{"name": f"v{OLD}"}]
        self.answers["releases"].append({**self.answers["releases"][0], "tag_name": f"v{NEW}",
                                         "published_at": "2028-01-01T00:00:00Z"})
        self.assert_point(5, "failed", f"a published release has the version {NEW}")

    def test_version_that_exists_before_the_tags_break_off(self):
        point = command.Point("fictional")
        pages = [[{"name": f"v{NEW}"}], {"message": "refused"}]
        command.check_version(point, lambda _: pages.pop(0), NEW, {OLD}, OLD)
        self.assertEqual(point.result, "failed")

    def test_draft_does_not_count_as_published(self):
        self.answers["releases"].append({"tag_name": f"v{NEW}", "draft": True, "published_at": None})
        self.assert_point(5, "proved")

    def test_empty_cut_and_foreign_answers_are_open(self):
        good = copy.deepcopy(self.answers)
        unusable = [b"", b"null", b"{}", b'{"sha": "', {"message": "refused"}, TimeoutError("timed out"),
                    http.client.IncompleteRead(b"{"), urllib.error.HTTPError("", 403, "rate limit exceeded", None, None)]
        runs, status = good[self.path("check-runs")], good[self.path("status")]
        run = runs["check_runs"][0]
        foreign = {
            (1, self.path("compare")): [{"base_commit": {"sha": OTHER}, "status": "ahead"}],
            (3, self.path("check-runs")): [{**runs, "check_runs": [{**run, "head_sha": OTHER}]},
                                           {**runs, "total_count": 2}, {**runs, "total_count": None},
                                           {"check_runs": [run]}, {"total_count": 1, "check_runs": []}],
            (3, self.path("status")): [{**status, "sha": OTHER}, {**status, "total_count": 1},
                                       {"total_count": 0, "statuses": []}],
            (5, "tags"): [[], [{"name": "v0.0.1"}], [{}]],
        }
        for (number, path), answers in foreign.items():
            for answer in unusable + answers:
                with self.subTest(path=path, answer=answer):
                    self.answers = {**good, path: answer}
                    self.assert_point(number, "open", "cannot read", others=None if number == 1 else "proved")

    def test_everything_is_open_without_network(self):
        self.answers = dict.fromkeys(self.answers, urllib.error.URLError("no network"))
        self.assertIn("5 above, and", self.assert_point(1, "open", "no network", others="open"))

    def test_nothing_changes(self):
        def state():
            files = {path: (path.read_bytes(), path.stat().st_mtime_ns)
                     for path in self.root.rglob("*") if path.is_file() and path.name != "index"}
            return self.git("status", "--porcelain"), self.git("rev-parse", "HEAD"), self.git("for-each-ref"), files

        self.git("tag", "fictional")
        for edit in (False, True):
            if edit:
                (self.root / "CHANGELOG.md").write_text("An edit that is not committed.\n")
                (self.root / "untracked").write_text("An untracked file.\n")
            for code in (0, 1):
                with self.subTest(edit=edit, code=code):
                    self.task(code)
                    before = state()
                    self.assert_point(2, "failed" if code else "proved")
                    self.assertEqual(state(), before)


def main():
    # The maintainer's own Git configuration and environment must not reach the fixtures.
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        del os.environ[name]
    os.environ.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    tests = list(unittest.defaultTestLoader.loadTestsFromTestCase(ReportCandidateGate))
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
