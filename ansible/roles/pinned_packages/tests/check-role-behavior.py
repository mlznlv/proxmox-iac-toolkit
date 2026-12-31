#!/usr/bin/env python3
"""Run the pinned_packages role against a fictional guest and check the result.

Every test runs the role's own task files with ansible-playbook on a local
connection. The guest is a JSON file. fake-guest.py answers for dpkg, apt-cache,
apt-config, apt-get, systemctl, date, sleep and stat, and library/fictional_apt.py answers for the apt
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
COMMANDS = ("apt-cache", "apt-config", "apt-get", "date", "dpkg", "dpkg-query", "sleep", "stat", "systemctl")
APT = "ansible.builtin.apt:"

PLAYBOOK = pathlib.Path(sys.executable).with_name("ansible-playbook")
if not PLAYBOOK.exists():
    PLAYBOOK = pathlib.Path(shutil.which("ansible-playbook") or PLAYBOOK)

START = 1_700_000_000_000_000  # microseconds
COLLECTOR = "fictional-collector"
AGENT = "fictional-agent"
HELPER = "fictional-helper.service"
LIBRARY = "fictional-library"
UNIT = "fictional-collector.service"
COLLECTOR_UNIT = [{"name": UNIT, "packages": [COLLECTOR]}]
# The helper is read first, so a start of it that still waits is seen only as a job.
BOTH_UNITS = [{"name": HELPER, "packages": [LIBRARY]}, *COLLECTOR_UNIT]
# A command, a part of its arguments, and an answer with exit code 0 that is empty or cut.
INCOMPLETE = [
    ("dpkg", "--print-architecture", ""),
    ("dpkg", "--print-architecture", "amd"),
    ("dpkg", "--print-architecture", "\n"),
    ("dpkg-query", "--show", ""),
    ("dpkg-query", "--show", f"amd64|installed|{COLLECTOR}|1.9"),
    ("dpkg-query", "--show", f"amd64|installed|{COLLECTOR}||\n"),
    ("dpkg-query", "--show", f"|installed|{COLLECTOR}|1.9-1|\n"),
    ("dpkg-query", "--show", f"i386|installed|{COLLECTOR}:i386|1.9-1|\namd64|inst"),
]


def package(version, state="installed", selection="hold", arch="amd64", **more):
    return {"version": version, "state": state, "selection": selection, "arch": arch, "changed": START, **more}


def unit(since=START + 5, active="active", file_state="enabled", **more):
    loaded = "masked" if file_state == "masked" else "loaded"
    return {"ActiveState": active, "UnitFileState": file_state, "LoadState": loaded, "since": since, **more}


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
        self.assertEqual(text.count(APT), 2, "one task refreshes the lists, one installs")
        install.write_text(text.replace(APT, "fictional_apt:"))

        (self.root / "ansible.cfg").touch()  # keeps a personal configuration out
        commands = self.root / "bin"
        commands.mkdir()
        for name in COMMANDS:
            self.wrap(name)

    def wrap(self, name, before=""):
        """Put the stand-in or, for another command, the real one on PATH, after the shell text `before`."""
        words = [sys.executable, "-I", "-S", str(FAKE_GUEST), name] if name in COMMANDS else [shutil.which(name)]
        wrapper = self.root / "bin" / name
        wrapper.write_text(f'#!/bin/sh\n{before}exec {shlex.join(words)} "$@"\n')
        wrapper.chmod(0o755)

    def break_command(self, name, words, answer=None):
        """Make a command fail when its arguments contain the words, or succeed with only this answer."""
        end = "exit 1" if answer is None else f"printf %s {shlex.quote(answer)}; exit 0"
        self.wrap(name, f'case "$*" in *{shlex.quote(words)}*) {end} ;; esac\n')

    def set_guest(self, packages=None, archive=None, units=None, **more):
        for name, native in (packages or {}).items():
            for row in [native, *native.get("others", [])]:
                row.setdefault("binary", f"{name}:{row['arch']}" if row["arch"] == "i386" else name)
        guest = {
            "packages": packages or {},
            "archive": archive or {},
            "units": units or {},
            "needs": {},
            "scripts": {},
            "broken_scripts": [],
            "unholdable": [],
            "unreadable": [],
            "unreadable_after_install": [],
            "delivers": {},
            "provides": {},
            "also_listed": {},
            "apt_config": {},
            "lists": "present",
            "systemd": 251,
            "clock": START + 3600 * 10**6,
            "log": [],
            **more,
        }
        self.guest_file.write_text(json.dumps(guest))

    @property
    def guest(self):
        return json.loads(self.guest_file.read_text())

    def run_role(self, versions, check=False, steps=("main",), extra=None, surroundings=None, **variables):
        """Run the role once. Returns whether it succeeded, its change count and its output.

        A step is a file of the role, or a task of the caller. `extra` are variables of the command line, and
        `surroundings` is the `environment` of the play."""
        play = [{
            "hosts": "localhost",
            "gather_facts": False,
            "environment": surroundings or {},
            "vars": {
                "pinned_packages_versions": versions,
                **{f"pinned_packages_{name}": value for name, value in variables.items()},
            },
            "tasks": [
                step if isinstance(step, dict)
                else {"ansible.builtin.import_role": {"name": "pinned_packages", "tasks_from": step}}
                for step in steps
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
            "--extra-vars", json.dumps({"ansible_python_interpreter": sys.executable, **(extra or {})}), str(playbook),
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
            {COLLECTOR: "0:2.0-1"}, restart_units=COLLECTOR_UNIT, update_cache=True)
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

    def test_foreign_package_beside_the_native_one_is_ignored(self):
        # The foreign one is unfinished, at another version, not held, and its
        # files are newer than the start of the unit.
        foreign = package("1.0-1", "half-configured", "install", "i386")
        foreign["changed"] = START + 10
        self.set_guest({COLLECTOR: package("2.0-1", others=[foreign])}, units={UNIT: unit()})
        before = self.guest
        succeeded, changed, output = self.run_role({COLLECTOR: "2.0-1"}, restart_units=COLLECTOR_UNIT)
        self.assertTrue(succeeded, output)
        self.assertEqual(changed, 0, output)
        self.assertEqual(self.guest, before)

    def test_foreign_package_alone_does_not_satisfy_a_pin(self):
        foreign = package("2.0-1", selection="install", arch="i386")
        self.set_guest({COLLECTOR: foreign}, {COLLECTOR: ["2.0-1"]})
        succeeded, _, output = self.run_role({COLLECTOR: "2.0-1"})
        self.assertTrue(succeeded, output)
        self.assertEqual(self.guest["log"], [f"apt {COLLECTOR}=2.0-1", f"hold {COLLECTOR}"])

        # A failed install must not hold the foreign package instead.
        self.set_guest({COLLECTOR: foreign, LIBRARY: package("1.0-1")}, {COLLECTOR: ["2.0-1"], LIBRARY: ["1.1-1"]},
                       needs={COLLECTOR: {LIBRARY: "1.1-1"}})
        succeeded, _, output = self.run_role({COLLECTOR: "2.0-1"})
        self.assertFalse(succeeded, output)
        self.assertIn("held broken packages", output)
        self.assertEqual(self.guest["packages"][COLLECTOR]["selection"], "install")

    def test_package_for_all_architectures_satisfies_a_pin(self):
        self.set_guest({COLLECTOR: package("2.0-1", arch="all")})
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
        self.assert_refused({COLLECTOR: "2.*"}, "not usable")
        self.assert_refused({COLLECTOR: "latest"}, "does not accept as a version")
        self.assert_refused({COLLECTOR: 2.0}, "quoted string")

    def test_pins_that_are_not_a_mapping_are_refused(self):
        self.set_guest(archive={COLLECTOR: ["2.0-1"]})
        self.assert_refused([f"{COLLECTOR}=2.0-1"], "must map package names to versions")

    def test_package_names_with_other_characters_are_refused(self):
        self.set_guest(archive={COLLECTOR: ["2.0-1"]})
        for name in (f"{COLLECTOR}*", f"{COLLECTOR}:i386", f"{COLLECTOR}\n", "--purge"):
            with self.subTest(name):
                self.assert_refused({name: "2.0-1"}, "not usable")

    def test_versions_with_spaces_are_refused(self):
        # dpkg accepts spaces around a version, so it alone would call this equal.
        self.set_guest({COLLECTOR: package("2.0-1")})
        for version in (" 2.0-1", "2.0-1 ", "2.0 1", "2.0-1\n"):
            with self.subTest(version):
                self.assert_refused({COLLECTOR: version}, "not usable")

    def test_unreadable_dpkg_database_is_an_error_and_not_an_absent_package(self):
        self.set_guest(archive={COLLECTOR: ["2.0-1"]}, dpkg_broken=True)
        succeeded, changed, output = self.run_role({COLLECTOR: "2.0-1"})
        self.assertFalse(succeeded, output)
        self.assertEqual(self.guest["log"], [], output)

    def test_incomplete_answer_is_not_an_absent_package(self):
        # Taken for absent, the package would be upgraded without the permission.
        self.set_guest({COLLECTOR: package("1.9-1", selection="install")}, {COLLECTOR: ["2.0-1"]})
        for command, words, answer in INCOMPLETE:
            with self.subTest(command=command, answer=answer):
                self.break_command(command, words, answer)
                self.assert_refused({COLLECTOR: "2.0-1"}, f"{COLLECTOR} cannot be compared with its pin")
                self.wrap(command)

    def test_package_that_dpkg_knows_and_that_is_not_installed_is_installed(self):
        self.set_guest({COLLECTOR: package("", "not-installed", "unknown", "")}, {COLLECTOR: ["2.0-1"]})
        succeeded, _, output = self.run_role({COLLECTOR: "2.0-1"})
        self.assertTrue(succeeded, output)
        self.assertEqual(self.guest["log"], [f"apt {COLLECTOR}=2.0-1", f"hold {COLLECTOR}"])

    def test_guest_whose_apt_ignores_holds_is_refused(self):
        # The upgrade needs a newer library, which is held.
        packages = {COLLECTOR: package("1.9-1"), LIBRARY: package("1.0-1")}
        archive = {COLLECTOR: ["2.0-1"], LIBRARY: ["1.1-1"]}
        for option in ("APT::Ignore-Hold/b", "Binary::apt-get::APT::Ignore-Hold/b"):
            with self.subTest(option):
                self.set_guest(packages, archive, needs={COLLECTOR: {LIBRARY: "1.1-1"}}, apt_config={option: "true"})
                self.assert_refused({COLLECTOR: "2.0-1"}, "has to respect holds", allow_upgrade=True)
        for answer in ("", "everywhere='fal", "everywhere='false'\n", "architecture='amd"):
            with self.subTest(answer):
                self.break_command("apt-config", "shell", answer)
                self.assert_refused({COLLECTOR: "2.0-1"}, "has to respect holds", allow_upgrade=True)
        # An option that is switched off changes nothing.
        self.wrap("apt-config")
        self.set_guest({COLLECTOR: package("2.0-1")}, apt_config={"APT::Ignore-Hold/b": "false"})
        succeeded, _, output = self.run_role({COLLECTOR: "2.0-1"})
        self.assertTrue(succeeded, output)

    def test_refusal_after_a_refresh_leaves_every_package_hold_and_unit(self):
        # The unit is stale and the library has no hold, so a run that went on would change both.
        self.set_guest({COLLECTOR: package("1.9-1"), LIBRARY: package("1.0-1", selection="install")},
                       {COLLECTOR: ["2.0-1"]}, {UNIT: unit(START - 1)}, archive_after_update={COLLECTOR: ["2.1-1"]})
        before = self.guest
        succeeded, _, output = self.run_role({COLLECTOR: "2.0-1", LIBRARY: "1.0-1"}, allow_upgrade=True,
                                             update_cache=True, restart_units=COLLECTOR_UNIT)
        self.assertFalse(succeeded, output)
        self.assertIn("No package, hold or unit was changed.", output)
        self.assertEqual(self.guest["log"], ["apt-get update"])
        for part in ("packages", "units"):
            self.assertEqual(self.guest[part], before[part])

    def assert_not_offered(self, name, packages=None, archive=None, **more):
        """The pin is refused before a hold or an install, in a real run and in check mode, and is never `offered`."""
        self.set_guest(packages, archive, **more)
        before = self.guest
        # The agent alone could be installed or upgraded, and the library has no hold yet.
        versions = {AGENT: "1.4-2", LIBRARY: "1.0-1", name: "2.0-1"}
        for check in (False, True):
            succeeded, changed, output = self.run_role(versions, check=check, allow_upgrade=True)
            self.assertFalse(succeeded, output)
            self.assertEqual(changed, 0, output)
            self.assertIn(f"The package lists do not offer {name}=2.0-1", output)
            self.assertEqual(self.guest, before)
        output = self.run_role(versions, check=True, allow_upgrade=True, sources_pending=True)[2]
        self.assertIn(f"Check mode cannot resolve {name}=2.0-1", output)

    def test_pin_that_another_package_provides_is_refused(self):
        # With the permission to change held packages, apt would upgrade the provider although it is held.
        self.assert_not_offered(
            "fictional-virtual",
            {AGENT: package("1.3-1"), COLLECTOR: package("1.9-1"), LIBRARY: package("1.0-1", selection="install")},
            {AGENT: ["1.4-2"], COLLECTOR: ["2.0-1"]}, provides={"fictional-virtual": COLLECTOR})

    def test_pin_that_only_resembles_an_offered_package_is_refused(self):
        source = "http://archive.invalid stable/main"
        library = {LIBRARY: package("1.0-1", selection="install")}
        archive = {AGENT: ["1.4-2"], COLLECTOR: ["2.0-1"]}
        self.assert_not_offered("fictional.collector", library, archive)  # apt reads it as a pattern
        for row in (f"{COLLECTOR} | 2.0-1 | {source} amd64 Packages",
                    f"fictional-exporter | 2.0-1 | {source} Sources",
                    f"fictional-exporter:i386 | 2.0-1 | {source} i386 Packages",
                    f"fictional-exporter | 2.0-10 | {source} amd64 Packages"):
            with self.subTest(row):
                self.assert_not_offered("fictional-exporter", library, archive,
                                        also_listed={"fictional-exporter": [row]})

    def test_package_with_a_short_name_is_found(self):
        # madison puts spaces before a short name.
        self.set_guest(archive={"fict": ["2.0-1"]})
        succeeded, _, output = self.run_role({"fict": "2.0-1"})
        self.assertTrue(succeeded, output)

    def test_malformed_unit_lists_are_refused(self):
        self.set_guest(archive={COLLECTOR: ["2.0-1"]}, units={UNIT: unit()})
        self.assert_refused({COLLECTOR: "2.0-1"}, "must be a list", restart_units={"name": UNIT})
        for entry in (
            UNIT,
            {"packages": [COLLECTOR]},
            {"name": "fictional-*.service", "packages": [COLLECTOR]},
            {"name": "--all", "packages": [COLLECTOR]},
            {"name": UNIT},
            {"name": UNIT, "packages": COLLECTOR},
            {"name": UNIT, "packages": []},
            {"name": UNIT, "packages": [COLLECTOR, "fictional collector"]},
            {"name": UNIT, "packages": [COLLECTOR, 2]},
        ):
            with self.subTest(entry):
                self.assert_refused({COLLECTOR: "2.0-1"}, "restart unit is not usable", restart_units=[entry])

    def test_older_systemd_is_refused_only_when_units_are_named(self):
        self.set_guest(archive={COLLECTOR: ["2.0-1"]}, units={UNIT: unit()}, systemd=250)
        self.assert_refused({COLLECTOR: "2.0-1"}, "needs systemd 251", restart_units=COLLECTOR_UNIT)
        succeeded, _, output = self.run_role({COLLECTOR: "2.0-1"})
        self.assertTrue(succeeded, output)

    def test_unit_without_a_steady_state_is_refused(self):
        for state in (unit(active="activating"), unit(loops=True), unit(active=""), unit(since=None)):
            with self.subTest(state):
                self.set_guest(archive={COLLECTOR: ["2.0-1"]}, units={UNIT: state})
                before = self.guest
                succeeded, changed, output = self.run_role({COLLECTOR: "2.0-1"}, restart_units=COLLECTOR_UNIT)
                self.assertFalse(succeeded, output)
                self.assertEqual(changed, 0, output)
                self.assertIn(f"{UNIT} did not reach a steady state", output)
                self.assertIn("Nothing was changed.", output)
                self.assertEqual(self.guest["packages"], before["packages"])
                self.assertEqual(self.guest["log"], [])

    def test_unreachable_systemd_is_an_error_and_not_a_stopped_unit(self):
        self.set_guest(archive={COLLECTOR: ["2.0-1"]}, systemd=None)
        succeeded, _, output = self.run_role({COLLECTOR: "2.0-1"}, restart_units=COLLECTOR_UNIT)
        self.assertFalse(succeeded, output)
        self.assertEqual(self.guest["log"], [], output)

    def test_unit_named_twice_is_refused(self):
        alias = "fictional-alias.service"
        self.set_guest(archive={COLLECTOR: ["2.0-1"]}, units={UNIT: unit(), alias: {"alias_of": UNIT}})
        for other in (UNIT, UNIT.removesuffix(".service"), alias):
            with self.subTest(other):
                self.assert_refused({COLLECTOR: "2.0-1"}, f"Name {UNIT} once",
                                    restart_units=[*COLLECTOR_UNIT, {"name": other, "packages": [AGENT]}])

    def test_variables_of_the_consumer_do_not_change_a_decision(self):
        # Extra variables win over every variable a task sets for itself.
        extra = {"state": "absent", "version": "999", "reasons": {}, "unfinished": "", "before": "inactive",
                 "masked": False, "outdated": True, "stopped": True, "unit": COLLECTOR_UNIT[0]}
        self.set_guest({COLLECTOR: package("1.9-1")}, {COLLECTOR: ["2.0-1"]}, {UNIT: unit(file_state="masked")})
        self.assert_refused({COLLECTOR: "2.0-1"}, "older version than its pin", extra=extra)
        self.assertTrue(self.run_role({COLLECTOR: "2.0-1"}, extra=extra, allow_upgrade=True,
                                      restart_units=COLLECTOR_UNIT)[0])
        self.assertNotIn(UNIT, " ".join(self.guest["log"]))

    def test_environment_of_the_consumer_does_not_change_a_script(self):
        # Ansible would replace `$version` in the script with the variable of that name.
        names = ("version native rows row state name changed info nl shown found moment waited steady last since job "
                 "began now load file id masked").split()
        for value in ("2.0-1", "0"):
            surroundings = dict.fromkeys(names, value)
            with self.subTest(value):
                self.set_guest({COLLECTOR: package("1.9-1")}, {COLLECTOR: ["2.0-1"]}, {UNIT: unit()})
                self.assert_refused({COLLECTOR: "2.0-1"}, "older version than its pin", surroundings=surroundings)
                succeeded, _, output = self.run_role({COLLECTOR: "2.0-1"}, surroundings=surroundings,
                                                     allow_upgrade=True, restart_units=COLLECTOR_UNIT)
                self.assertTrue(succeeded, output)
                self.assertEqual(self.guest["log"],
                                 [f"apt {COLLECTOR}=2.0-1", f"hold {COLLECTOR}", f"restart {UNIT}"])

    # Upgrading, and failing on the way

    def test_allowed_upgrade_moves_to_the_pin_holds_it_and_restarts_its_unit(self):
        self.set_guest({COLLECTOR: package("1.9-1")}, {COLLECTOR: ["2.0-1", "3.0-1"]}, {UNIT: unit()})
        arguments = {"allow_upgrade": True, "restart_units": COLLECTOR_UNIT}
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
        archive = {COLLECTOR: ["2.0-1"], LIBRARY: ["1.1-1"]}
        needs = {COLLECTOR: {LIBRARY: "1.1-1"}}
        self.set_guest({COLLECTOR: package("1.9-1"), LIBRARY: package("1.0-1")}, archive, needs=needs)
        packages = self.guest["packages"]
        succeeded, _, output = self.run_role({COLLECTOR: "2.0-1"}, allow_upgrade=True)
        self.assertFalse(succeeded, output)
        self.assertIn("held broken packages", output)
        self.assertEqual(self.guest["packages"], packages)
        succeeded, _, output = self.run_role({COLLECTOR: "2.0-1"}, check=True, allow_upgrade=True)
        self.assertFalse(succeeded, output)
        self.assertIn("held broken packages", output)

        # Only the hold decides: without it, the same library is upgraded.
        self.set_guest({COLLECTOR: package("1.9-1"), LIBRARY: package("1.0-1", selection="install")}, archive,
                       needs=needs)
        succeeded, _, output = self.run_role({COLLECTOR: "2.0-1"}, allow_upgrade=True)
        self.assertTrue(succeeded, output)
        self.assertEqual(self.guest["packages"][LIBRARY]["version"], "1.1-1")

    def test_pin_without_a_hold_is_not_changed_to_satisfy_another_pin(self):
        self.set_guest({LIBRARY: package("1.0-1", selection="install")},
                       {COLLECTOR: ["2.0-1"], LIBRARY: ["1.0-1", "1.1-1"]}, needs={COLLECTOR: {LIBRARY: "1.1-1"}})
        succeeded, _, output = self.run_role({COLLECTOR: "2.0-1", LIBRARY: "1.0-1"})
        self.assertFalse(succeeded, output)
        self.assertIn("held broken packages", output)
        self.assertEqual(self.guest["packages"][LIBRARY]["version"], "1.0-1")
        self.assertEqual(self.guest["packages"][LIBRARY]["selection"], "hold")

    def test_check_mode_fails_for_pins_that_cannot_be_met_together(self):
        # The library is at its pin and has no hold yet, which check mode cannot set.
        self.set_guest({LIBRARY: package("1.0-1", selection="install")},
                       {COLLECTOR: ["2.0-1"], LIBRARY: ["1.0-1", "1.1-1"]}, needs={COLLECTOR: {LIBRARY: "1.1-1"}})
        before = self.guest
        succeeded, _, output = self.run_role({COLLECTOR: "2.0-1", LIBRARY: "1.0-1"}, check=True)
        self.assertFalse(succeeded, output)
        self.assertIn("held broken packages", output)
        self.assertEqual(self.guest, before)

    def test_check_mode_accepts_another_form_of_an_installed_version(self):
        # apt would not find 0:1.0-1, so it gets the version as the guest writes it.
        self.set_guest({LIBRARY: package("1.0-1")}, {COLLECTOR: ["2.0-1"]})
        succeeded, changed, output = self.run_role({COLLECTOR: "2.0-1", LIBRARY: "0:1.0-1"}, check=True)
        self.assertTrue(succeeded, output)
        self.assertEqual(changed, 1, output)

    def test_failed_install_holds_what_is_on_the_guest_and_restarts_nothing(self):
        self.set_guest({COLLECTOR: package("1.9-1")}, {COLLECTOR: ["2.0-1"], AGENT: ["1.4-2"]}, {UNIT: unit()},
                       broken_scripts=[COLLECTOR])
        versions = {COLLECTOR: "2.0-1", AGENT: "1.4-2"}
        succeeded, _, output = self.run_role(
            versions, allow_upgrade=True, restart_units=COLLECTOR_UNIT)
        self.assertFalse(succeeded, output)
        self.assertIn("post-installation script", output)
        # The agent was never reached. Holding it would fail and hide the cause.
        self.assertIn("failed=1", output)
        self.assertNotIn("Failed to find package", output)
        self.assertEqual(self.guest["packages"][COLLECTOR]["selection"], "hold")
        self.assertNotIn(AGENT, self.guest["packages"])
        self.assertNotIn(UNIT, " ".join(self.guest["log"]))
        self.assert_refused(versions, "is half-configured", allow_upgrade=True)

    def test_success_of_apt_without_the_pinned_version_fails_the_run(self):
        # Another package provides the name, or apt took another version.
        for delivered, state in ((None, "absent"), ("1.9-2", "older")):
            with self.subTest(state):
                self.set_guest(archive={COLLECTOR: ["2.0-1"], AGENT: ["1.4-2"]}, delivers={COLLECTOR: delivered})
                succeeded, _, output = self.run_role({COLLECTOR: "2.0-1", AGENT: "1.4-2"})
                self.assertFalse(succeeded, output)
                self.assertIn(f"{COLLECTOR} is not installed at 2.0-1", output)
                self.assertIn(f"says {state}", output)
                for name, native in self.guest["packages"].items():
                    self.assertEqual(native["selection"], "hold", name)

    def test_package_that_cannot_be_read_does_not_cost_another_its_hold(self):
        self.set_guest({AGENT: package("1.3-1"), COLLECTOR: package("1.9-1")},
                       {AGENT: ["1.4-2"], COLLECTOR: ["2.0-1"]}, unreadable_after_install=[AGENT])
        succeeded, _, output = self.run_role({AGENT: "1.4-2", COLLECTOR: "2.0-1"}, allow_upgrade=True)
        self.assertFalse(succeeded, output)
        self.assertIn("the database is unreadable", output)
        self.assertEqual(self.guest["packages"][COLLECTOR]["selection"], "hold")

    # Units around an install

    def install(self, state, scripts=(), succeeds=True, **more):
        """Upgrade the collector while its package script calls systemctl. Returns the output."""
        self.set_guest({COLLECTOR: package("1.9-1")}, {COLLECTOR: ["2.0-1"]}, {UNIT: state},
                       scripts={COLLECTOR: [[*action.split(), UNIT] for action in scripts]}, **more)
        succeeded, _, output = self.run_role({COLLECTOR: "2.0-1"}, allow_upgrade=True, restart_units=COLLECTOR_UNIT)
        self.assertEqual(succeeded, succeeds, output)
        self.assertEqual(self.guest["packages"][COLLECTOR]["selection"],
                         "install" if COLLECTOR in self.guest["unholdable"] else "hold")
        return output

    def assert_repeat_fails(self, reason):
        """Run again. Nothing is left to change, and the run fails all the same."""
        log = self.guest["log"]
        succeeded, changed, output = self.run_role({COLLECTOR: "2.0-1"}, restart_units=COLLECTOR_UNIT)
        self.assertFalse(succeeded, output)
        self.assertEqual(changed, 0, output)
        self.assertIn(reason, output)
        self.assertEqual(self.guest["log"], log)

    def active(self):
        return self.guest["units"][UNIT]["ActiveState"]

    def test_unit_stopped_by_a_package_script_is_active_afterwards(self):
        self.install(unit(), ["stop"])
        self.assertEqual(self.active(), "active")
        self.assertEqual(self.guest["log"][-1], f"start {UNIT}")

    def test_failed_restart_fails_the_run_and_the_next_one(self):
        output = self.install(unit(on_start="fails"), succeeds=False)
        self.assertIn(f"Unable to restart service {UNIT}", output)
        self.assert_repeat_fails(f"{UNIT} is failed")

    def test_crash_after_the_restart_fails_the_run_and_the_next_one(self):
        output = self.install(unit(on_start="crashes"), succeeds=False)
        self.assertIn(f"restart {UNIT}", self.guest["log"])
        self.assertIn(f"{UNIT} is failed", output)
        self.assert_repeat_fails(f"{UNIT} is failed")

    def test_crash_loop_after_the_restart_fails_the_run(self):
        # The state reads `active` each time, so only the start time shows it.
        output = self.install(unit(on_start="loops"), succeeds=False)
        self.assertIn(f"{UNIT} did not reach a steady state", output)

    def test_unit_that_was_not_active_stays_stopped(self):
        self.install(unit(active="inactive"))
        self.assertEqual(self.active(), "inactive")
        self.assertNotIn(UNIT, " ".join(self.guest["log"]))

    def test_unit_started_by_a_package_script_is_stopped_again(self):
        self.install(unit(active="inactive"), ["start"])
        self.assertEqual(self.active(), "inactive")
        # The same after a failed install.
        self.install(unit(active="inactive"), ["start"], succeeds=False, broken_scripts=[COLLECTOR])
        self.assertEqual(self.active(), "inactive")

    def test_unit_that_comes_back_after_the_install_stopped_it_fails_the_run(self):
        # restart.yml alone would take it for one that the caller started between the steps.
        for seconds in (0, 3):
            for more in ({}, {"broken_scripts": [COLLECTOR]}):
                with self.subTest(seconds=seconds, **more):
                    output = self.install(unit(active="inactive", comes_back_after=seconds), ["start"],
                                          succeeds=False, **more)
                    self.assertIn(f"{UNIT} was inactive before the install and is active now", output)
                    self.assertIn("Fail the run after the units were put back", output)

    def test_unit_that_comes_back_after_the_install_step_is_stopped_again_or_fails_the_run(self):
        # The install step reads the unit once after its stop. It comes back at the next reading.
        self.install(unit(active="inactive", comes_back_at_reading=[2]), ["start"])
        self.assertEqual(self.active(), "inactive")
        self.assertEqual(self.guest["log"].count(f"stop {UNIT}"), 2)
        self.assertNotIn(f"restart {UNIT}", self.guest["log"])
        output = self.install(unit(active="inactive", comes_back_at_reading=[2, 1]), ["start"], succeeds=False)
        self.assertIn(f"{UNIT} was inactive before the install and is active now", output)

    def test_stopping_a_unit_again_does_not_hide_that_it_never_settled(self):
        output = self.install(unit(active="inactive", on_start="hangs"), ["--no-block start"], succeeds=False)
        self.assertEqual(self.active(), "inactive")
        self.assertIn(f"{UNIT} did not reach a steady state", output)

    def test_stopping_a_unit_again_does_not_hide_that_it_was_failed(self):
        output = self.install(unit(active="failed"), ["start"], succeeds=False)
        self.assertEqual(self.active(), "inactive")
        self.assertIn(f"{UNIT} was failed before the install", output)

    def test_unit_that_a_package_script_starts_and_that_fails_fails_the_run(self):
        output = self.install(unit(active="inactive", on_start="fails"), ["start"], succeeds=False)
        self.assertIn(f"{UNIT} is failed", output)
        self.assert_repeat_fails(f"{UNIT} is failed")

    def test_unit_that_never_settles_after_the_install_fails_the_run(self):
        output = self.install(unit(on_start="hangs"), ["stop", "--no-block start"], succeeds=False)
        self.assertIn(f"{UNIT} did not reach a steady state", output)
        self.assertEqual(self.guest["log"].count(f"start {UNIT}"), 1, "only the script started it")
        self.assertNotIn(f"restart {UNIT}", self.guest["log"])

    def test_failed_install_starts_a_unit_that_was_active(self):
        output = self.install(unit(), ["stop"], succeeds=False, broken_scripts=[COLLECTOR])
        # The last failure of the run still names the first cause.
        self.assertRegex(output, "Install the exact versions without starting services: .*post-installation script")
        self.assertEqual(self.active(), "active")

    def test_failed_hold_starts_a_unit_that_was_active(self):
        self.install(unit(), ["stop"], succeeds=False, unholdable=[COLLECTOR])
        self.assertEqual(self.active(), "active")

    def test_unit_is_started_although_another_cannot_be_stopped(self):
        other = "fictional-agent.service"
        self.set_guest(
            {COLLECTOR: package("1.9-1")}, {COLLECTOR: ["2.0-1"]},
            {other: unit(active="inactive", unstoppable=True), UNIT: unit()},
            scripts={COLLECTOR: [["start", other], ["stop", UNIT]]})
        succeeded, _, output = self.run_role(
            {COLLECTOR: "2.0-1"}, allow_upgrade=True,
            restart_units=[{"name": other, "packages": [COLLECTOR]}, *COLLECTOR_UNIT])
        self.assertFalse(succeeded, output)
        self.assertIn(f"Unable to stop service {other}", output)
        self.assertEqual(self.active(), "active")

    def test_masked_unit_is_reported_and_never_started_or_restarted(self):
        # It runs older files after the upgrade.
        output = self.install(unit(file_state="masked"))
        self.assertIn(f"{UNIT} is masked", output)
        self.assertIn("runs older files", output)
        self.assertNotIn(UNIT, " ".join(self.guest["log"]))
        # Stopped by a script, it cannot come back, so the run fails.
        for more in ({}, {"broken_scripts": [COLLECTOR]}):
            output = self.install(unit(file_state="masked"), ["stop"], succeeds=False, **more)
            self.assertEqual([entry for entry in self.guest["log"] if UNIT in entry], [f"stop {UNIT}"])
            self.assertIn(f"{UNIT} is masked", output)
            self.assertIn("was active before the install and is inactive now", output)
        # Already failed, it fails a run without a change too.
        self.install(unit(active="failed", file_state="masked"), succeeds=False)
        self.assert_repeat_fails(f"{UNIT} is failed")

    def test_unit_is_started_although_the_age_of_another_cannot_be_read(self):
        other = "fictional-agent.service"
        self.set_guest(
            {COLLECTOR: package("1.9-1"), AGENT: package("1.4-2", list="missing")}, {COLLECTOR: ["2.0-1"]},
            {other: unit(), UNIT: unit()}, scripts={COLLECTOR: [["stop", UNIT]]})
        succeeded, _, output = self.run_role(
            {COLLECTOR: "2.0-1"}, allow_upgrade=True, restart_units=[{"name": other, "packages": [AGENT]}, *COLLECTOR_UNIT])
        self.assertFalse(succeeded, output)
        self.assertEqual(self.active(), "active")

    def test_unit_is_started_although_the_state_of_another_cannot_be_read(self):
        # After a failed install the rescue starts it, and after a successful one the restart step.
        for broken in ([COLLECTOR], []):
            with self.subTest(broken=broken):
                self.set_guest({COLLECTOR: package("1.9-1")}, {COLLECTOR: ["2.0-1"]}, {HELPER: unit(), UNIT: unit()},
                               scripts={COLLECTOR: [["stop", UNIT]]}, broken_scripts=broken,
                               unreadable_after_install=[HELPER])
                succeeded, _, output = self.run_role(
                    {COLLECTOR: "2.0-1"}, allow_upgrade=True, restart_units=BOTH_UNITS)
                self.assertFalse(succeeded, output)
                self.assertIn(f"The state of {HELPER} cannot be read: Failed to get properties", output)
                self.assertEqual(self.active(), "active")

    def test_unit_whose_state_cannot_be_read_is_refused(self):
        self.set_guest(archive={COLLECTOR: ["2.0-1"]}, units={UNIT: unit()}, unreadable=[UNIT])
        self.assert_refused({COLLECTOR: "2.0-1"}, "has a state that cannot be read", restart_units=COLLECTOR_UNIT)

    def test_incomplete_answer_is_not_taken_for_a_masked_or_steady_unit(self):
        # Without its load state, a masked unit would look like any other.
        full = ["ActiveState=active", "ActiveEnterTimestamp=Tue 2023-11-14 22:13:19.999999 UTC", "LoadState=masked",
                "UnitFileState=masked", f"Id={UNIT}", "Job="]
        lines = [f"{line}\n" for line in full]
        for answer in ("", *("".join(lines[:n] + lines[n + 1:]) for n in range(len(lines))), "".join(lines)[:-1]):
            with self.subTest(answer):
                self.break_command("systemctl", "--property", answer)
                self.set_guest({COLLECTOR: package("2.0-1")}, units={UNIT: unit(START - 1, file_state="masked")})
                self.assert_refused({COLLECTOR: "2.0-1"}, "systemctl gave an incomplete answer",
                                    restart_units=COLLECTOR_UNIT)
        self.wrap("systemctl")
        for answer in (None, "", "1700000000.1\n", "1700000000000000\n"):
            with self.subTest(date=answer):
                self.break_command("date", "+%s", answer)
                self.assert_refused({COLLECTOR: "2.0-1"}, "has a state that cannot be read",
                                    restart_units=COLLECTOR_UNIT)

    def test_unit_is_started_although_the_reading_of_another_ends_without_its_lines(self):
        # The shell that reads the helper ends early, as when it is killed. The other one is not touched.
        for broken in ([COLLECTOR], []):
            for end in ("exit 0", "kill -9 $$", "printf 'active\\n1\\n'; exit 0"):
                with self.subTest(broken=broken, end=end):
                    self.wrap("sh", f'case "$*" in *"ActiveEnterTimestamp"*"read {HELPER}")\n'
                                    f'  if grep -qF "stop {UNIT}" "$FICTIONAL_GUEST"; then {end}; fi ;;\nesac\n')
                    self.set_guest({COLLECTOR: package("1.9-1")}, {COLLECTOR: ["2.0-1"]},
                                   {HELPER: unit(), UNIT: unit()}, scripts={COLLECTOR: [["stop", UNIT]]},
                                   broken_scripts=broken)
                    succeeded, _, output = self.run_role(
                        {COLLECTOR: "2.0-1"}, allow_upgrade=True, restart_units=BOTH_UNITS)
                    self.assertFalse(succeeded, output)
                    self.assertIn(f"The state of {HELPER} cannot be read: the reading ended without its result", output)
                    self.assertEqual(self.active(), "active")

    def test_age_that_cannot_be_calculated_is_not_a_fresh_unit(self):
        stale = {UNIT: unit(START - 1)}
        self.set_guest({COLLECTOR: package("2.0-1", changed=None)}, units=stale)
        self.assert_repeat_fails(f"the age of {COLLECTOR} cannot be read")
        # As digits alone, this time would be older than the start of the unit.
        self.set_guest({COLLECTOR: package("2.0-1")}, units=stale)
        for answer in ("", "1700000000.1\n", "1700000000.\n", "1700000000\n", ".000000\n"):
            with self.subTest(answer):
                self.break_command("stat", COLLECTOR, answer)
                self.assert_repeat_fails(f"the age of {COLLECTOR} cannot be read")

    def test_package_of_a_unit_that_cannot_be_read_is_not_an_absent_one(self):
        # Without pins, only the age of the unit needs the package.
        self.set_guest({COLLECTOR: package("2.0-1")}, units={UNIT: unit(START - 1)})
        before = self.guest
        for command, words, answer in (*INCOMPLETE, ("awk", "END", None), ("awk", "END", ""),
                                       ("dpkg", "--validate-version 0", None)):
            with self.subTest(command=command, answer=answer):
                self.break_command(command, words, answer)
                succeeded, changed, output = self.run_role({}, restart_units=COLLECTOR_UNIT)
                self.assertFalse(succeeded, output)
                self.assertEqual(changed, 0, output)
                self.assertRegex(output, f"{UNIT}: (Compare each pinned package|Require that the packages)")
                self.assertEqual(self.guest, before)
                self.wrap(command)

    def test_unit_that_another_restart_started_is_not_restarted_again(self):
        # The helper is stopped by the script or runs old files. The restart of the collector gives it a new start.
        units = [*COLLECTOR_UNIT, {"name": HELPER, "packages": [COLLECTOR]}]
        for relation, script in (("wants", [["stop", HELPER]]), ("parts", [])):
            with self.subTest(relation):
                self.set_guest({COLLECTOR: package("1.9-1")}, {COLLECTOR: ["2.0-1"]},
                               {UNIT: unit(**{relation: [HELPER]}), HELPER: unit()}, scripts={COLLECTOR: script})
                succeeded, _, output = self.run_role({COLLECTOR: "2.0-1"}, allow_upgrade=True, restart_units=units)
                self.assertTrue(succeeded, output)
                self.assertEqual(self.guest["log"][-1], f"restart {UNIT}")
                self.assertEqual(self.guest["units"][HELPER]["ActiveState"], "active")

    def test_unit_that_another_one_starts_is_stopped_again(self):
        for on_start in ("runs", "waits"):
            for more in ({}, {"scripts": {COLLECTOR: [["stop", UNIT]]}, "broken_scripts": [COLLECTOR]}):
                with self.subTest(on_start=on_start, **more):
                    self.set_guest({COLLECTOR: package("1.9-1")}, {COLLECTOR: ["2.0-1"]},
                                   {UNIT: unit(wants=[HELPER]), HELPER: unit(active="inactive", on_start=on_start)},
                                   **more)
                    succeeded, _, output = self.run_role(
                        {COLLECTOR: "2.0-1"}, allow_upgrade=True, restart_units=BOTH_UNITS)
                    self.assertEqual(succeeded, not more, output)
                    self.assertEqual(self.guest["log"][-1], f"stop {HELPER}")
                    self.assertEqual(self.guest["units"][HELPER]["ActiveState"], "inactive")
                    self.assertEqual(self.active(), "active")

    def test_unit_that_another_one_starts_and_that_cannot_stay_stopped_fails_the_run(self):
        self.set_guest({COLLECTOR: package("2.0-1")}, units={
            UNIT: unit(START - 1, wants=[HELPER]), HELPER: unit(active="inactive", comes_back_after=0)})
        succeeded, _, output = self.run_role({COLLECTOR: "2.0-1"}, restart_units=BOTH_UNITS)
        self.assertFalse(succeeded, output)
        self.assertIn(f"{HELPER} was inactive before the install and is active now", output)

    def test_start_that_does_not_end_is_given_up(self):
        for file in (self.root / "roles" / "pinned_packages" / "tasks").iterdir():
            file.write_text(file.read_text().replace("timeout: 180", "timeout: 10"))
        # In a restart. The next unit still gets its own.
        self.set_guest({COLLECTOR: package("2.0-1")},
                       units={UNIT: unit(START - 1, on_start="hangs"), HELPER: unit(START - 1)})
        units = [*COLLECTOR_UNIT, {"name": HELPER, "packages": [COLLECTOR]}]
        succeeded, _, output = self.run_role({COLLECTOR: "2.0-1"}, restart_units=units)
        self.assertFalse(succeeded, output)
        self.assertIn("Timed out after 10 second", output)
        self.assertIn(f"{UNIT} did not reach a steady state", output)
        self.assertEqual(self.guest["log"], [f"restart {UNIT}", f"restart {HELPER}"])
        self.assert_repeat_fails(f"{UNIT} did not reach a steady state")
        # After a failed install.
        output = self.install(unit(on_start="hangs"), ["stop"], succeeds=False, broken_scripts=[COLLECTOR])
        self.assertIn("Timed out after 10 second", output)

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

    def test_stopped_and_missing_units_are_left_alone(self):
        self.restart({COLLECTOR: package("2.0-1")}, {UNIT: unit(START - 1, active="inactive")})
        self.assertEqual(self.guest["log"], [])
        self.restart({COLLECTOR: package("2.0-1")}, {})
        self.assertEqual(self.guest["log"], [])

    # Check mode

    def test_check_mode_predicts_an_upgrade_and_changes_nothing(self):
        self.set_guest({COLLECTOR: package("1.9-1")}, {COLLECTOR: ["2.0-1"], AGENT: ["1.4-2"]}, {UNIT: unit()})
        before = self.guest
        succeeded, changed, output = self.run_role(
            {COLLECTOR: "2.0-1", AGENT: "1.4-2"}, check=True, allow_upgrade=True, update_cache=True,
            restart_units=COLLECTOR_UNIT)
        self.assertTrue(succeeded, output)
        self.assertEqual(changed, 2, output)
        self.assertEqual(self.guest, before)

    def test_check_mode_never_repairs_the_package_lists(self):
        for lists in ("missing", "damaged"):
            with self.subTest(lists):
                self.set_guest(archive={COLLECTOR: ["2.0-1"]}, lists=lists)
                before = self.guest
                succeeded, changed, output = self.run_role({COLLECTOR: "2.0-1"}, check=True, update_cache=True)
                self.assertFalse(succeeded, output)
                self.assertEqual(changed, 0, output)
                self.assertEqual(self.guest, before)

    def test_check_mode_fails_when_the_lookup_itself_fails(self):
        self.set_guest(archive={COLLECTOR: ["2.0-1"]}, lists="damaged")
        succeeded, _, output = self.run_role({COLLECTOR: "2.0-1"}, check=True, sources_pending=True)
        self.assertFalse(succeeded, output)
        self.assertNotIn("Check mode cannot resolve", output)

    def test_check_mode_reports_a_pin_whose_source_is_not_configured_yet(self):
        # One package is unknown, one known at another version only, which is the
        # same number, and one is offered.
        self.set_guest(archive={AGENT: ["1.10"], LIBRARY: ["1.0-1"]})
        before = self.guest
        versions = {COLLECTOR: "2.0-1", AGENT: "1.1"}
        succeeded, changed, output = self.run_role({**versions, LIBRARY: "1.0-1"}, check=True, sources_pending=True)
        self.assertTrue(succeeded, output)
        self.assertEqual(changed, 1, output)
        for name, version in versions.items():
            self.assertIn(f"Check mode cannot resolve {name}={version}", output)
        self.assertNotIn(f"Check mode cannot resolve {LIBRARY}", output)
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
            restart_units=COLLECTOR_UNIT)
        self.assertTrue(succeeded, output)
        self.assertEqual(self.guest["log"][-1], f"restart {UNIT}")
        self.assertEqual(self.active(), "active")

    def test_unit_that_the_caller_starts_between_the_steps_stays_active(self):
        self.set_guest(archive={COLLECTOR: ["2.0-1"]}, units={UNIT: unit(active="inactive")})
        start = {"ansible.builtin.systemd_service": {"name": UNIT, "state": "started"}}
        succeeded, _, output = self.run_role(
            {COLLECTOR: "2.0-1"}, steps=("check.yml", "install.yml", start, "restart.yml"),
            restart_units=COLLECTOR_UNIT)
        self.assertTrue(succeeded, output)
        self.assertEqual(self.active(), "active")

    def test_caller_reads_whether_a_package_was_installed(self):
        show = {"ansible.builtin.debug": {"msg": "installed: {{ pinned_packages_installed is changed }}"}}
        self.set_guest(archive={COLLECTOR: ["2.0-1"]})
        for check, installed in ((True, True), (False, True), (False, False), (True, False)):
            with self.subTest(check=check, installed=installed):
                output = self.run_role({COLLECTOR: "2.0-1"}, check=check, steps=("main", show))[2]
                self.assertIn(f"installed: {installed}", output)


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
