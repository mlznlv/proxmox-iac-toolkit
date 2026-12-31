#!/usr/bin/python
"""Stand in for ansible.builtin.apt in the behavior tests.

The real module needs python-apt and writes /usr/sbin/policy-rc.d, so it cannot
run without a guest. This one accepts only the options the role passes and
applies them to the JSON guest. The apt-get stand-in decides what is installed or
refused. This one models what the role relies on besides: the module repairs
missing package lists, also in check mode, and accepts a package that another one
provides. An upgrade drops the hold, and a package starts its service unless
policy-rc.d denies it. A script that calls systemctl directly asks no policy.
"""

import json
import os
import pathlib
import re

from ansible.module_utils.basic import AnsibleModule

SIMULATE = [
    "--simulate", "--yes", "--no-remove", "--no-install-recommends",
    "-o", "Dir::Cache::pkgcache=", "-o", "Dir::Cache::srcpkgcache=",
    "-o", "Dir::Log=/dev/null", "-o", "DPkg::Lock::Timeout=60",
]


def main():
    module = AnsibleModule(
        argument_spec={
            "name": {"type": "list", "elements": "str"},
            "state": {"choices": ["present"]},
            "install_recommends": {"type": "bool"},
            "update_cache": {"type": "bool"},
            "allow_downgrade": {"type": "bool"},
            "allow_change_held_packages": {"type": "bool"},
            "fail_on_autoremove": {"type": "bool"},
            "policy_rc_d": {"type": "int"},
        },
        supports_check_mode=True,
    )
    options = module.params
    path = pathlib.Path(os.environ["FICTIONAL_GUEST"])
    guest = json.loads(path.read_text())
    packages = guest["packages"]

    def finish(failure=None):
        guest["unreadable"] = guest["unreadable_after_install"]
        path.write_text(json.dumps(guest))
        if failure:
            module.fail_json(msg=failure)
        module.exit_json(changed=True)

    if guest["lists"] != "present":
        guest["lists"] = "present"
        guest["log"].append("apt-get update")
        path.write_text(json.dumps(guest))
    if module.check_mode:
        module.fail_json(msg="check mode has to use the simulation of apt-get")

    if options["update_cache"]:
        guest["archive"].update(guest.pop("archive_after_update", {}))
        guest["log"].append("apt-get update")
        path.write_text(json.dumps(guest))
        module.exit_json(changed=True)
    guest["log"].append(f"apt {' '.join(options['name'])}")
    guest["apt_options"] = options

    path.write_text(json.dumps(guest))
    names = [pin for pin in options["name"] if guest["delivers"].get(pin.split("=")[0], pin) is not None]
    held = ["--allow-change-held-packages"] if options["allow_change_held_packages"] else []
    status, plan, reason = module.run_command(["apt-get", *SIMULATE, *held, "install", *names])
    if status:
        finish(reason)

    for name, version in re.findall(r"^Inst (\S+) \((\S+)", plan, re.MULTILINE):
        version = guest["delivers"].get(name, version)
        guest["clock"] += 1
        old = packages.get(name)
        packages[name] = {
            "state": "installed",
            "version": version,
            "selection": "install",
            "changed": guest["clock"],
            "arch": "amd64",
            "binary": name,
        }
        if old and old["arch"] == "i386":
            packages[name]["others"] = [old]
        for arguments in guest["scripts"].get(name, []):
            path.write_text(json.dumps(guest))
            module.run_command(["systemctl", *arguments])
            guest = json.loads(path.read_text())
            packages = guest["packages"]
        if name in guest["broken_scripts"]:
            packages[name]["state"] = "half-configured"
            finish(f"installed {name} package post-installation script subprocess returned error exit status 1")
        if options["policy_rc_d"] != 101:
            guest["log"].append(f"package {name} started its service")
    finish()


if __name__ == "__main__":
    main()
