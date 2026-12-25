#!/usr/bin/python
"""Stand in for ansible.builtin.apt in the behavior tests.

The real module needs python-apt and writes /usr/sbin/policy-rc.d, so it cannot
run without a guest. This one accepts only the options the role passes and
applies them to the JSON guest. It models what the role relies on, as documented
for apt: a hold is refused without permission, an upgrade drops the hold, and a
package starts its service unless policy-rc.d denies it.
"""

import json
import os
import pathlib

from ansible.module_utils.basic import AnsibleModule


def main():
    module = AnsibleModule(
        argument_spec={
            "name": {"type": "list", "elements": "str", "required": True},
            "state": {"choices": ["present"], "required": True},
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
    pins = dict(pin.split("=") for pin in options["name"])

    def finish(failure=None):
        if not module.check_mode:
            path.write_text(json.dumps(guest))
        if failure:
            module.fail_json(msg=failure)
        module.exit_json(changed=True)

    if module.check_mode and options["policy_rc_d"] is not None:
        module.fail_json(msg="policy-rc.d would be written in check mode")

    guest["log"].append(f"apt {' '.join(options['name'])}")
    guest["apt_options"] = options
    if options["update_cache"]:
        guest["archive"].update(guest.pop("archive_after_update", {}))

    # Everything apt refuses, it refuses before it changes a package.
    for name, version in pins.items():
        if version not in guest["archive"].get(name, []):
            finish(f"no available installation candidate for {name}={version}")
        held = packages.get(name, {}).get("selection") == "hold"
        if held and not options["allow_change_held_packages"]:
            finish("Held packages were changed and -y was used without --allow-change-held-packages.")
        if guest["needs"].get(name) in packages:
            finish("Unable to correct problems, you have held broken packages.")

    for name, version in pins.items():
        guest["clock"] += 1
        packages[name] = {
            "state": "installed",
            "version": version,
            "selection": "install",
            "changed": guest["clock"],
        }
        if name in guest["broken_scripts"]:
            packages[name]["state"] = "half-configured"
            finish(f"installed {name} package post-installation script subprocess returned error exit status 1")
        if options["policy_rc_d"] != 101:
            guest["log"].append(f"package {name} started its service")
    finish()


if __name__ == "__main__":
    main()
