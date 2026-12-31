#!/usr/bin/env python3
"""Check the boundary the pinned_packages role declares.

The role owns the version, the hold and the running state of what a consumer names,
and nothing else. This reads every task the role can execute and asserts that.
The set of modules it may use is closed, so a repository, a signing key, a
configuration file, another role or an indirect `action` fails here without a
rule of its own. Commands are allowed only to read.

It runs nothing on a guest. check-role-behavior.py covers what the role decides.

Usage: python3 ansible/roles/pinned_packages/tests/check-role-contract.py
Requires: PyYAML, which comes with the declared ansible-core.
"""

import pathlib
import sys

import yaml

ROLE = pathlib.Path(__file__).resolve().parent.parent

# The public interface: every input with its default. A default that names a
# package, version or unit would be a choice the role must not make.
DEFAULTS = {
    "pinned_packages_versions": {},
    "pinned_packages_allow_upgrade": False,
    "pinned_packages_restart_units": [],
    "pinned_packages_update_cache": False,
    "pinned_packages_sources_pending": False,
}

# Callers may import these one by one, so their names are public too.
STEPS = ["check.yml", "install.yml", "restart.yml"]
# The steps share these. The first two only read.
COMPARE = "compare.yml"
UNITS = "units.yml"
STOP = "stop.yml"
RESTART_UNIT = "restart-unit.yml"

COMMAND = "ansible.builtin.command"
APT = "ansible.builtin.apt"
HOLD = "ansible.builtin.dpkg_selections"
SERVICE = "ansible.builtin.systemd_service"
IMPORT = "ansible.builtin.import_tasks"
INCLUDE = "ansible.builtin.include_tasks"
MODULES = {
    COMMAND, APT, HOLD, SERVICE, IMPORT, INCLUDE,
    "ansible.builtin.assert", "ansible.builtin.debug", "ansible.builtin.fail", "ansible.builtin.set_fact",
}
KEYWORDS = {
    "name", "vars", "when", "loop", "loop_control", "register", "timeout",
    "changed_when", "failed_when", "check_mode", "block", "rescue", "always",
}

# What would make a command change the guest.
CHANGING = (
    "apt-get", "apt-mark", "--set-selections", "--configure", "--install", "--remove", "--purge",
    "restart", "start ", "stop ", "enable", "unmask", "daemon-reload", "tee ", "rm ", "mv ",
)
# This option of apt is only read. Its name has the name of a command that changes the guest.
READ_OPTION = "Binary::apt-get::APT::Ignore-Hold/b"
FOREIGN = ("tofu", "terraform", "tfstate")

checks = 0
failures = 0


def check(description, ok):
    global checks, failures
    checks += 1
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {description}")


def walk(tasks):
    """Yield every task, including those nested in block, rescue and always."""
    for task in tasks or []:
        yield task
        for section in ("block", "rescue", "always"):
            yield from walk(task.get(section))


def main():
    executed = sorted(
        str(path.relative_to(ROLE)) for path in ROLE.rglob("*")
        if path.is_file() and path.parent.name != "__pycache__" and path.relative_to(ROLE).parts[0] != "tests"
    )
    names = sorted([*STEPS, COMPARE, UNITS, STOP, RESTART_UNIT, "main.yml"])
    expected = ["README.md", "defaults/main.yml", *(f"tasks/{name}" for name in names)]
    check("the role holds its README, defaults and eight task files, and no other content", executed == expected)

    files = {name: yaml.safe_load((ROLE / "tasks" / name).read_text()) for name in names}
    tasks = [task for content in files.values() for task in walk(content)]
    print(f"Reading {len(tasks)} task(s) in {len(files)} files.")

    check("the inputs and their defaults are the documented ones",
          yaml.safe_load((ROLE / "defaults/main.yml").read_text()) == DEFAULTS)
    check("main.yml runs the three steps in order and nothing else",
          [task.get(IMPORT) for task in files["main.yml"]] == STEPS)
    imports = {name: {task[module] for task in walk(files[name]) for module in (IMPORT, INCLUDE) if module in task}
               for name in names}
    check("the steps import only the files they share", imports == {
        "main.yml": set(STEPS), "check.yml": {COMPARE, UNITS}, "install.yml": {COMPARE, UNITS, STOP},
        "restart.yml": {UNITS, STOP, RESTART_UNIT}, RESTART_UNIT: {COMPARE, UNITS}, STOP: {UNITS}, COMPARE: set(),
        UNITS: set()})
    # The refusals are in check.yml. One is at the start of install.yml, and a behavior test covers its place.
    check("nothing before the install can change the guest", not any(
        module in task for name in ("check.yml", COMPARE, UNITS) for task in walk(files[name])
        for module in (APT, HOLD, SERVICE)))

    # Extra variables and facts of the consumer win over the variables of a task.
    own = {name for task in tasks for name in [
        *task.get("vars", {}), *task.get("ansible.builtin.set_fact", {}), *filter(None, [task.get("register")])]}
    check("every variable the role sets has its prefix", all(name.startswith("pinned_packages_") for name in own))

    unknown = [key for task in tasks for key in task if key not in MODULES | KEYWORDS]
    check("tasks use only the known modules and keywords, so none sets become or a source", not unknown)
    for key in unknown:
        print(f"     {key}")

    # Its argv is one expression, because a held upgrade needs one more option.
    simulations = [task for task in tasks if isinstance(task.get(COMMAND, {}).get("argv"), str)]
    check("one command simulates the install, in check mode alone",
          len(simulations) == 1 and simulations[0][COMMAND]["argv"].startswith("{{ ['apt-get', '--simulate', ")
          and simulations[0]["when"].endswith(" and ansible_check_mode"))
    # Otherwise the consumer's `environment` replaces the variables in a script.
    check("no command lets Ansible expand variables in its arguments",
          all(task[COMMAND].get("expand_argument_vars") is False for task in tasks if COMMAND in task))
    commands = [task for task in tasks if COMMAND in task and task not in simulations]
    check("the role reads the guest through commands", bool(commands))
    for task in commands:
        text = " ".join(task[COMMAND]["argv"]).replace(READ_OPTION, "")
        check(f"read only, also in check mode: {task['name']}",
              task.get("changed_when") is False and task.get("check_mode") is False
              and not [word for word in CHANGING if word in text])

    refreshes = [task for task in tasks if APT in task and "name" not in task[APT]]
    check("one task refreshes the package lists, on request and never in check mode",
          [task[APT] for task in refreshes] == [{"update_cache": True}]
          and "pinned_packages_update_cache | bool and not ansible_check_mode" in refreshes[0]["when"])
    installs = [task for task in tasks if APT in task and task not in refreshes]
    check("one task installs packages, and callers can read its result",
          [task.get("register") for task in installs] == ["pinned_packages_installed"])
    options = {key: value for key, value in installs[0][APT].items() if key != "name"} if installs else {}
    check("it never runs in check mode, where the module can still refresh the package lists",
          all(task["when"].endswith(" and not ansible_check_mode") for task in installs))
    check("it installs exact versions, never downgrades or removes, and denies service starts", options == {
        "state": "present",
        "install_recommends": False,
        "allow_downgrade": False,
        "allow_change_held_packages": "{{ pinned_packages_upgrades | length > 0 }}",
        "fail_on_autoremove": True,
        "policy_rc_d": 101,
    })

    guarded = [task for task in tasks if any(APT in inner for inner in walk(task.get("block")))]
    holds = [task[HOLD].get("selection") for task in tasks if HOLD in task]
    # The outer block has no `always`, so this is the one directly around the install.
    after = [inner for task in guarded for inner in walk(task.get("always")) if HOLD in inner]
    check("the hold always follows the install", len(after) == 1)
    check("a hold is the only selection the role sets", holds == ["hold", "hold"])

    services = {name: [task for task in walk(files[name]) if SERVICE in task] for name in names}
    states = {name: [task[SERVICE]["state"] for task in found] for name, found in services.items() if found}
    check("only the restart step restarts units, and the install only puts them back",
          states == {STOP: ["stopped"], "install.yml": ["started"], RESTART_UNIT: ["restarted"]})
    changes = [task for found in services.values() for task in found]
    check("no task enables, masks or reloads a unit", all(set(task[SERVICE]) == {"name", "state"} for task in changes))
    check("no task waits for a unit without a limit", all(task.get("timeout") == 180 for task in changes))

    for name in executed[1:]:
        content = (ROLE / name).read_text().lower()
        check(f"{name} names no OpenTofu state, output or provider", not any(word in content for word in FOREIGN))

    print(f"{checks} checks, {failures} failure(s).")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
