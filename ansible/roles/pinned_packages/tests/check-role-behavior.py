#!/usr/bin/env python3
"""Run the pinned_packages role against a fictional guest and check the result.

Every test runs the role's own task files with ansible-playbook on a local
connection. The guest is a JSON file. fake-guest.py answers for dpkg, apt-cache,
systemctl, date and stat, and library/fictional_apt.py answers for the apt
module, which is the one name replaced in a temporary copy of the role. The
command, dpkg_selections and systemd_service modules are the real ones.

It needs no credential, privilege, guest or network. It is evidence about the
role's decisions, never about real apt, dpkg or systemd.

Usage: python3 ansible/roles/pinned_packages/tests/check-role-behavior.py
Requires: the declared ansible-core.
"""

import concurrent.futures
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS = pathlib.Path(__file__).resolve().parent
ROLE = TESTS.parent
FAKE_GUEST = TESTS / "fake-guest.py"
COMMANDS = ("apt-cache", "date", "dpkg", "dpkg-query", "stat", "systemctl")
APT = "ansible.builtin.apt:"

PLAYBOOK = pathlib.Path(sys.executable).with_name("ansible-playbook")
if not PLAYBOOK.exists():
    PLAYBOOK = pathlib.Path(shutil.which("ansible-playbook") or PLAYBOOK)

START = 1_700_000_000_000_000  # microseconds
COLLECTOR = "fictional-collector"
AGENT = "fictional-agent"
UNIT = "fictional-collector.service"


def package(version, state="installed", selection="hold", **more):
    return {"version": version, "state": state, "selection": selection, "changed": START, **more}


def unit(since=START + 5, active="active", file_state="enabled"):
    loaded = "masked" if file_state == "masked" else "loaded"
    return {"ActiveState": active, "UnitFileState": file_state, "LoadState": loaded, "since": since}


class Role(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = pathlib.Path(temporary.name)
        self.guest_file = self.root / "guest.json"

        role = self.root / "roles" / "pinned_packages"
        for part in ("defaults", "tasks"):
            shutil.copytree(ROLE / part, role / part)
        install = role / "tasks" / "install.yml"
        text = install.read_text()
        self.assertEqual(text.count(APT), 1, "one task uses the apt module")
        install.write_text(text.replace(APT, "fictional_apt:"))

        (self.root / "ansible.cfg").touch()  # keeps a personal configuration out
        commands = self.root / "bin"
        commands.mkdir()
        for name in COMMANDS:
            wrapper = commands / name
            words = shlex.join([sys.executable, "-I", "-S", str(FAKE_GUEST), name])
            wrapper.write_text(f'#!/bin/sh\nexec {words} "$@"\n')
            wrapper.chmod(0o755)

    def set_guest(self, packages=None, archive=None, units=None, **more):
        guest = {
            "packages": packages or {},
            "archive": archive or {},
            "units": units or {},
            "needs": {},
            "broken_scripts": [],
            "clock": START + 1000,
            "log": [],
            **more,
        }
        self.guest_file.write_text(json.dumps(guest))

    @property
    def guest(self):
        return json.loads(self.guest_file.read_text())

    def run_role(self, versions, check=False, steps=("main",), **variables):
        """Run the role once. Returns whether it succeeded, its change count and its output."""
        play = [{
            "hosts": "localhost",
            "gather_facts": False,
            "vars": {
                "pinned_packages_versions": versions,
                **{f"pinned_packages_{name}": value for name, value in variables.items()},
            },
            "tasks": [
                {"ansible.builtin.import_role": {"name": "pinned_packages", "tasks_from": step}} for step in steps
            ],
        }]
        playbook = self.root / "play.yml"
        playbook.write_text(json.dumps(play))
        environment = {
            **os.environ,
            "ANSIBLE_CONFIG": str(self.root / "ansible.cfg"),
            "ANSIBLE_HOME": str(self.root / "ansible"),
            "ANSIBLE_LIBRARY": str(TESTS / "library"),
            "ANSIBLE_LOCALHOST_WARNING": "false",
            "ANSIBLE_NOCOLOR": "true",
            "ANSIBLE_ROLES_PATH": str(self.root / "roles"),
            "FICTIONAL_GUEST": str(self.guest_file),
            "PATH": f"{self.root / 'bin'}{os.pathsep}{os.environ['PATH']}",
        }
        command = [
            str(PLAYBOOK), "--connection", "local", "--inventory", "localhost,",
            "--extra-vars", json.dumps({"ansible_python_interpreter": sys.executable}), str(playbook),
        ]
        if check:
            command.append("--check")
        done = subprocess.run(command, env=environment, capture_output=True, text=True, timeout=120)
        output = done.stdout + done.stderr
        self.assertNotIn("the stand-in does not know", output)
        recap = re.search(r"changed=(\d+)", output)
        self.assertIsNotNone(recap, output)
        return done.returncode == 0, int(recap.group(1)), output

    def assert_refused(self, versions, reason, **variables):
        before = self.guest
        succeeded, changed, output = self.run_role(versions, **variables)
        self.assertFalse(succeeded, output)
        self.assertEqual(changed, 0, output)
        self.assertIn(reason, output)
        self.assertIn("Nothing was changed.", output)
        self.assertEqual(self.guest, before)

    # Installing

    def test_first_run_installs_and_holds_then_repeats_without_change(self):
        self.set_guest(archive={COLLECTOR: ["2.0-1"], AGENT: ["1.4-2"]})
        versions = {COLLECTOR: "2.0-1", AGENT: "1.4-2"}
        succeeded, changed, output = self.run_role(versions)
        self.assertTrue(succeeded, output)
        self.assertEqual(changed, 2, output)
        for name, version in versions.items():
            self.assertEqual(self.guest["packages"][name]["version"], version)
            self.assertEqual(self.guest["packages"][name]["selection"], "hold")
        # One install, in the order given, and no service started.
        self.assertEqual(self.guest["log"], [
            f"apt {COLLECTOR}=2.0-1 {AGENT}=1.4-2", f"hold {COLLECTOR}", f"hold {AGENT}"])

        before = self.guest
        succeeded, changed, output = self.run_role(versions)
        self.assertTrue(succeeded, output)
        self.assertEqual(changed, 0, output)
        self.assertEqual(self.guest, before)

    def test_adopting_a_guest_at_its_pins_changes_nothing(self):
        # 0:2.0-1 and 2.0-1 are the same version to dpkg. The archive is empty,
        # so an attempt to install would fail.
        self.set_guest({COLLECTOR: package("2.0-1")}, units={UNIT: unit()})
        before = self.guest
        succeeded, changed, output = self.run_role(
            {COLLECTOR: "0:2.0-1"}, restart_units=[{"name": UNIT, "packages": [COLLECTOR]}], update_cache=True)
        self.assertTrue(succeeded, output)
        self.assertEqual(changed, 0, output)
        self.assertEqual(self.guest, before)

    def test_installed_package_without_a_hold_is_only_held(self):
        self.set_guest({COLLECTOR: package("2.0-1", selection="install")})
        succeeded, changed, output = self.run_role({COLLECTOR: "2.0-1"})
        self.assertTrue(succeeded, output)
        self.assertEqual(changed, 1, output)
        self.assertEqual(self.guest["log"], [f"hold {COLLECTOR}"])

    def test_removed_package_with_configuration_left_is_installed(self):
        self.set_guest({COLLECTOR: package("1.0-1", "config-files", "deinstall")}, {COLLECTOR: ["2.0-1"]})
        succeeded, _, output = self.run_role({COLLECTOR: "2.0-1"})
        self.assertTrue(succeeded, output)
        self.assertEqual(self.guest["packages"][COLLECTOR]["version"], "2.0-1")

    def test_second_architecture_at_the_pin_changes_nothing(self):
        self.set_guest({COLLECTOR: package("2.0-1", others=[package("2.0-1")])})
        succeeded, changed, output = self.run_role({COLLECTOR: "2.0-1"})
        self.assertTrue(succeeded, output)
        self.assertEqual(changed, 0, output)

    def test_package_lists_are_refreshed_only_on_request(self):
        fresh = {"archive_after_update": {COLLECTOR: ["2.0-1"]}}
        self.set_guest(**fresh)
        self.assertFalse(self.run_role({COLLECTOR: "2.0-1"})[0])
        self.set_guest(**fresh)
        succeeded, _, output = self.run_role({COLLECTOR: "2.0-1"}, update_cache=True)
        self.assertTrue(succeeded, output)

    # Refusing

    def test_older_version_is_refused_by_default(self):
        self.set_guest({COLLECTOR: package("1.9-1")}, {COLLECTOR: ["2.0-1"], AGENT: ["1.4-2"]})
        # The agent alone could be installed. One refusal stops both.
        self.assert_refused({AGENT: "1.4-2", COLLECTOR: "2.0-1"}, "older version than its pin")

    def test_newer_version_is_refused_with_and_without_the_upgrade_input(self):
        self.set_guest({COLLECTOR: package("2.10-1")}, {COLLECTOR: ["2.9-1"]})
        self.assert_refused({COLLECTOR: "2.9-1"}, "never downgrades")
        self.assert_refused({COLLECTOR: "2.9-1"}, "never downgrades", allow_upgrade=True)

    def test_unreadable_installed_version_is_refused(self):
        self.set_guest({COLLECTOR: package("unknown")}, {COLLECTOR: ["2.0-1"]})
        self.assert_refused({COLLECTOR: "2.0-1"}, "cannot be compared", allow_upgrade=True)

    def test_unfinished_installation_is_refused_at_the_same_version(self):
        for state in ("half-configured", "half-installed", "unpacked"):
            with self.subTest(state):
                self.set_guest({COLLECTOR: package("2.0-1", state)}, {COLLECTOR: ["2.0-1"]})
                self.assert_refused({COLLECTOR: "2.0-1"}, f"is {state}, so dpkg did not finish", allow_upgrade=True)

    def test_inexact_pins_are_refused(self):
        self.set_guest(archive={COLLECTOR: ["2.0-1"]})
        self.assert_refused({COLLECTOR: "2.*"}, "does not accept as a version")
        self.assert_refused({COLLECTOR: 2.0}, "quoted string")
        self.assert_refused({f"{COLLECTOR}*": "2.0-1"}, "not usable")

    def test_unreadable_dpkg_database_is_an_error_and_not_an_absent_package(self):
        self.set_guest(archive={COLLECTOR: ["2.0-1"]}, dpkg_broken=True)
        succeeded, changed, output = self.run_role({COLLECTOR: "2.0-1"})
        self.assertFalse(succeeded, output)
        self.assertEqual(self.guest["log"], [], output)

    # Upgrading, and failing on the way

    def test_allowed_upgrade_moves_to_the_pin_holds_it_and_restarts_its_unit(self):
        self.set_guest({COLLECTOR: package("1.9-1")}, {COLLECTOR: ["2.0-1", "3.0-1"]}, {UNIT: unit()})
        arguments = {"allow_upgrade": True, "restart_units": [{"name": UNIT, "packages": [COLLECTOR]}]}
        succeeded, changed, output = self.run_role({COLLECTOR: "2.0-1"}, **arguments)
        self.assertTrue(succeeded, output)
        self.assertEqual(self.guest["packages"][COLLECTOR]["version"], "2.0-1")
        self.assertEqual(self.guest["log"], [f"apt {COLLECTOR}=2.0-1", f"hold {COLLECTOR}", f"restart {UNIT}"])

        succeeded, changed, output = self.run_role({COLLECTOR: "2.0-1"}, **arguments)
        self.assertTrue(succeeded, output)
        self.assertEqual(changed, 0, output)

    def test_apt_never_gets_permission_beyond_the_pins(self):
        self.set_guest({COLLECTOR: package("1.9-1")}, {COLLECTOR: ["2.0-1"], AGENT: ["1.4-2"]})
        self.assertTrue(self.run_role({COLLECTOR: "2.0-1"}, allow_upgrade=True)[0])
        upgrade = self.guest["apt_options"]
        self.assertTrue(upgrade["allow_change_held_packages"])
        # Nothing pinned is upgraded here, so no hold may be overridden at all.
        self.assertTrue(self.run_role({COLLECTOR: "2.0-1", AGENT: "1.4-2"}, allow_upgrade=True)[0])
        fresh = self.guest["apt_options"]
        self.assertFalse(fresh["allow_change_held_packages"])
        for options in (upgrade, fresh):
            self.assertIs(options["allow_downgrade"], False)
            self.assertIs(options["fail_on_autoremove"], True)

    def test_other_held_package_is_not_changed_to_satisfy_a_pin(self):
        other = "fictional-library"
        self.set_guest({COLLECTOR: package("1.9-1"), other: package("1.0-1")}, {COLLECTOR: ["2.0-1"]},
                       needs={COLLECTOR: other})
        packages = self.guest["packages"]
        succeeded, _, output = self.run_role({COLLECTOR: "2.0-1"}, allow_upgrade=True)
        self.assertFalse(succeeded, output)
        self.assertIn("held broken packages", output)
        self.assertEqual(self.guest["packages"], packages)

    def test_failed_install_holds_what_is_on_the_guest_and_restarts_nothing(self):
        self.set_guest({COLLECTOR: package("1.9-1")}, {COLLECTOR: ["2.0-1"], AGENT: ["1.4-2"]}, {UNIT: unit()},
                       broken_scripts=[COLLECTOR])
        versions = {COLLECTOR: "2.0-1", AGENT: "1.4-2"}
        succeeded, _, output = self.run_role(
            versions, allow_upgrade=True, restart_units=[{"name": UNIT, "packages": [COLLECTOR]}])
        self.assertFalse(succeeded, output)
        self.assertIn("post-installation script", output)
        # The agent was never reached. Holding it would fail and hide the cause.
        self.assertIn("failed=1", output)
        self.assertNotIn("Failed to find package", output)
        self.assertEqual(self.guest["packages"][COLLECTOR]["selection"], "hold")
        self.assertNotIn(AGENT, self.guest["packages"])
        self.assertNotIn(f"restart {UNIT}", self.guest["log"])
        self.assert_refused(versions, "is half-configured", allow_upgrade=True)

    # Restarting

    def restart(self, packages, units, names=(UNIT,), **variables):
        self.set_guest(packages, units=units)
        entries = [{"name": name, "packages": [COLLECTOR]} for name in names]
        succeeded, changed, output = self.run_role({COLLECTOR: "2.0-1"}, restart_units=entries, **variables)
        self.assertTrue(succeeded, output)
        return changed, output

    def test_unit_left_stale_by_an_earlier_run_is_restarted(self):
        # One microsecond decides, although both happened in the same second.
        self.restart({COLLECTOR: package("2.0-1")}, {UNIT: unit(START - 1)})
        self.assertEqual(self.guest["log"], [f"restart {UNIT}"])
        self.restart({COLLECTOR: package("2.0-1")}, {UNIT: unit(START + 1)})
        self.assertEqual(self.guest["log"], [])

    def test_package_list_named_with_or_without_its_architecture_is_found(self):
        for listed in (f"{COLLECTOR}:amd64", COLLECTOR):
            with self.subTest(listed):
                self.restart({COLLECTOR: package("2.0-1", binary=f"{COLLECTOR}:amd64", list=listed)},
                             {UNIT: unit(START - 1)})
                self.assertEqual(self.guest["log"], [f"restart {UNIT}"])

    def test_units_restart_in_the_given_order(self):
        second = "fictional-exporter.service"
        self.restart({COLLECTOR: package("2.0-1")}, {UNIT: unit(START - 1), second: unit(START - 1)}, (second, UNIT))
        self.assertEqual(self.guest["log"], [f"restart {second}", f"restart {UNIT}"])

    def test_stopped_missing_and_masked_units_are_left_alone(self):
        self.restart({COLLECTOR: package("2.0-1")}, {UNIT: unit(START - 1, active="inactive")})
        self.assertEqual(self.guest["log"], [])
        self.restart({COLLECTOR: package("2.0-1")}, {})
        self.assertEqual(self.guest["log"], [])
        _, output = self.restart({COLLECTOR: package("2.0-1")}, {UNIT: unit(START - 1, file_state="masked")})
        self.assertEqual(self.guest["log"], [])
        self.assertIn("it is masked", output)

    # Check mode

    def test_check_mode_predicts_an_upgrade_and_changes_nothing(self):
        self.set_guest({COLLECTOR: package("1.9-1")}, {COLLECTOR: ["2.0-1"], AGENT: ["1.4-2"]}, {UNIT: unit()})
        before = self.guest
        succeeded, changed, output = self.run_role(
            {COLLECTOR: "2.0-1", AGENT: "1.4-2"}, check=True, allow_upgrade=True, update_cache=True,
            restart_units=[{"name": UNIT, "packages": [COLLECTOR]}])
        self.assertTrue(succeeded, output)
        self.assertEqual(changed, 2, output)
        self.assertEqual(self.guest, before)

    def test_check_mode_reports_a_pin_whose_source_is_not_configured_yet(self):
        # One package is unknown, the other known at another version only.
        self.set_guest(archive={AGENT: ["1.3-1"]})
        before = self.guest
        versions = {COLLECTOR: "2.0-1", AGENT: "1.4-2"}
        succeeded, changed, output = self.run_role(versions, check=True, sources_pending=True)
        self.assertTrue(succeeded, output)
        self.assertEqual(changed, 0, output)
        for name, version in versions.items():
            self.assertIn(f"Check mode cannot resolve {name}={version}", output)
        self.assertEqual(self.guest, before)

    def test_unresolvable_pin_fails_when_no_source_is_pending_or_in_a_real_run(self):
        self.set_guest()
        self.assertFalse(self.run_role({COLLECTOR: "2.0-1"}, check=True)[0])
        self.assertFalse(self.run_role({COLLECTOR: "2.0-1"}, sources_pending=True)[0])

    # Using the steps one by one

    def test_steps_work_when_a_caller_imports_them_separately(self):
        self.set_guest({COLLECTOR: package("1.9-1")}, {COLLECTOR: ["2.0-1"]}, {UNIT: unit()})
        succeeded, _, output = self.run_role(
            {COLLECTOR: "2.0-1"}, steps=("check.yml", "install.yml", "restart.yml"), allow_upgrade=True,
            restart_units=[{"name": UNIT, "packages": [COLLECTOR]}])
        self.assertTrue(succeeded, output)
        self.assertEqual(self.guest["log"][-1], f"restart {UNIT}")


def run_one(test):
    result = unittest.TestResult()
    test.run(result)
    return test, [trace for _, trace in result.failures + result.errors]


def main():
    tests = list(unittest.defaultTestLoader.loadTestsFromTestCase(Role))
    failures = 0
    # Each test waits for ansible-playbook, so threads are enough.
    with concurrent.futures.ThreadPoolExecutor(max_workers=os.cpu_count()) as pool:
        for test, traces in pool.map(run_one, tests):
            failures += bool(traces)
            name = test.id().rpartition(".test_")[2].replace("_", " ")
            print(f"{'FAIL' if traces else 'ok  '} {name}")
            for trace in traces:
                print(trace, file=sys.stderr)
    print(f"{len(tests)} tests, {failures} failure(s).")
    return 1 if failures or not tests else 0


if __name__ == "__main__":
    sys.exit(main())
