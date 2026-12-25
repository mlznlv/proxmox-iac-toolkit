#!/usr/bin/env python3
"""Check the boundary the pinned_packages role declares.

The role owns the version, the hold and the restart of what a consumer names,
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

COMMAND = "ansible.builtin.command"
APT = "ansible.builtin.apt"
HOLD = "ansible.builtin.dpkg_selections"
SERVICE = "ansible.builtin.systemd_service"
IMPORT = "ansible.builtin.import_tasks"
MODULES = {
    COMMAND, APT, HOLD, SERVICE, IMPORT,
    "ansible.builtin.assert", "ansible.builtin.debug", "ansible.builtin.set_fact",
}
KEYWORDS = {
    "name", "vars", "when", "loop", "loop_control", "register",
    "changed_when", "failed_when", "check_mode", "block", "always",
}

# What would make a command change the guest.
CHANGING = (
    "apt-get", "apt-mark", "--set-selections", "--configure", "--install", "--remove", "--purge",
    "restart", "start ", "stop ", "enable", "unmask", "daemon-reload", "tee ", "rm ", "mv ",
)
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
    expected = ["README.md", "defaults/main.yml", *(f"tasks/{name}" for name in sorted([*STEPS, "main.yml"]))]
    check("the role holds its README, defaults and four task files, and no other content", executed == expected)

    files = {name: yaml.safe_load((ROLE / "tasks" / name).read_text()) for name in [*STEPS, "main.yml"]}
    tasks = [task for content in files.values() for task in walk(content)]
    print(f"Reading {len(tasks)} task(s) in {len(files)} files.")

    check("the inputs and their defaults are the documented ones",
          yaml.safe_load((ROLE / "defaults/main.yml").read_text()) == DEFAULTS)
    check("main.yml runs the three steps in order and nothing else",
          [task.get(IMPORT) for task in files["main.yml"]] == STEPS)
    check("no step imports another file", not any(IMPORT in task for name in STEPS for task in walk(files[name])))

    unknown = [key for task in tasks for key in task if key not in MODULES | KEYWORDS]
    check("tasks use only the known modules and keywords, so none sets become or a source", not unknown)
    for key in unknown:
        print(f"     {key}")

    commands = [task for task in tasks if COMMAND in task]
    check("the role reads the guest through commands", bool(commands))
    for task in commands:
        text = " ".join(task[COMMAND]["argv"])
        check(f"read only, also in check mode: {task['name']}",
              task.get("changed_when") is False and task.get("check_mode") is False
              and not [word for word in CHANGING if word in text])

    installs = [task for task in tasks if APT in task]
    check("one task installs packages, and callers can read its result",
          [task.get("register") for task in installs] == ["pinned_packages_installed"])
    options = {key: value for key, value in installs[0][APT].items() if key != "name"} if installs else {}
    check("it installs exact versions, never downgrades or removes, and denies service starts", options == {
        "state": "present",
        "install_recommends": False,
        "update_cache": "{{ pinned_packages_update_cache | bool }}",
        "allow_downgrade": False,
        "allow_change_held_packages": "{{ pinned_packages_upgrades | length > 0 }}",
        "fail_on_autoremove": True,
        "policy_rc_d": "{{ omit if ansible_check_mode else 101 }}",
    })

    guarded = [task for task in tasks if any(APT in inner for inner in walk(task.get("block")))]
    holds = [inner for task in guarded for inner in walk(task.get("always")) if HOLD in inner]
    check("the hold always follows the install, and is the only selection the role sets",
          len(holds) == 1 and holds == [task for task in tasks if HOLD in task]
          and holds[0][HOLD].get("selection") == "hold")

    services = [task[SERVICE] for task in tasks if SERVICE in task]
    check("one task restarts units, and none starts, stops, enables or masks one",
          services == [{"name": "{{ item.item.name }}", "state": "restarted"}])

    for name in executed[1:]:
        content = (ROLE / name).read_text().lower()
        check(f"{name} names no OpenTofu state, output or provider", not any(word in content for word in FOREIGN))

    print(f"{checks} checks, {failures} failure(s).")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
