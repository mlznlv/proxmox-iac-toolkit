# `pinned_packages`

Install exact package versions on a Debian family guest, keep them held, and restart the units
you name when they still run older files. The role takes ordinary inventory and has no OpenTofu
or Proxmox API dependency.

You own the package sources, signing keys, service configuration and the choice of packages. The
role configures none of them ([ADR 0020](../../../docs/decisions/0020-exact-package-pins-role.md)).

## Requirements

The guest needs APT with `python3-apt`, `dpkg`, systemd and GNU coreutils, Python supported by the
declared Ansible toolchain, and SSH access able to perform privileged operations
non-interactively. [Compatibility](../../../docs/compatibility.md) owns target distributions and
evidence. The role does not set `become`; run it as root through your play.

## Quick start

Put the pinned checkout's `ansible/roles` on `roles_path` in your `ansible.cfg`:

```ini
[defaults]
roles_path = ./vendor/proxmox-iac-toolkit/ansible/roles
```

Configure the package source first, then use the role in a play against your inventory. The
package, version and unit here are fictional:

```yaml
- name: Pin the collector
  hosts: fictional_guests
  become: true
  roles:
    - role: pinned_packages
      vars:
        pinned_packages_versions:
          fictional-collector: "2.0-1"
        pinned_packages_restart_units:
          - name: fictional-collector.service
            packages: [fictional-collector]
        pinned_packages_update_cache: true
```

To move to a newer version, change the pin and allow the upgrade for that run:

```sh
ansible-playbook collector.yml --extra-vars '{"pinned_packages_allow_upgrade": true}'
```

## Interface

| Variable | Meaning | Default |
| --- | --- | --- |
| `pinned_packages_versions` | Package name to exact version. Quote the version, and give the name without an architecture | `{}` |
| `pinned_packages_allow_upgrade` | Allow an older installed version to move to the pin, for one run | `false` |
| `pinned_packages_restart_units` | Units to restart, in order, if they run older files than their packages. Each entry has a `name` and a list of `packages` | `[]` |
| `pinned_packages_update_cache` | Refresh the package lists when something has to be installed | `false` |
| `pinned_packages_sources_pending` | Say that this run adds or changes a package source, so that check mode reports a pin it cannot resolve yet | `false` |

There are no handlers or templates.

A role of yours that must act between the steps can import them one by one with `tasks_from`, in
this order and with the same variables:

| Step | Does |
| --- | --- |
| `check.yml` | Refuses what must not change. Sets `pinned_packages_upgrades` and `pinned_packages_to_install`, two lists of package names |
| `install.yml` | Installs and holds. Registers `pinned_packages_installed`, which is changed when a package was installed. It uses both lists, so finish it before you run `check.yml` for other pins |
| `restart.yml` | Restarts stale units. Import it after your own configuration changes and handlers |

## Lifecycle

Before the first change, the role compares every pin with the guest by `dpkg` rules:

| Guest | Result |
| --- | --- |
| Not installed | Installed at the pin |
| Equal version | No package change |
| Older version | Refused, or upgraded with `pinned_packages_allow_upgrade` |
| Newer or unreadable version | Refused |
| Installation that `dpkg` did not finish, such as `half-configured` | Refused. Repair it by hand, then run again |

- **Other packages.** `apt` can install or upgrade dependencies that are not held. It is never
  allowed to remove a package or to downgrade one, and an install that would need to change
  another held package fails.
- **Holds.** Every pinned package on the guest is held after the install, whether the install
  succeeded or not. To stop pinning a package, remove it from your variables and release the hold
  yourself with `apt-mark unhold`.
- **Services.** Nothing starts during the install. The role restarts only running units, so start
  a newly installed service yourself. Its package can still enable it for the next boot. A stale unit left by an interrupted run is
  restarted by the next one. A masked unit is reported and not restarted.
- **Check mode.** Nothing changes. Upgrades and the restarts they would cause are predicted. A pin
  that the package lists do not offer fails, as it would in a real run, unless
  `pinned_packages_sources_pending` is true; then it is reported.
- **Repeat.** A second run with the same pins reports no change.

### Moving from your own logic

Pin the versions that are installed now, run the role in check mode, and expect no change. A
package that is not held yet shows one change, its hold. The role leaves no state of its own on
the guest, so you can return to your own logic at any time.

## Limitations and validation

Pins apply to the guest's own architecture. A unit is judged by the packages you list for it: a
change in another library it uses does not restart it. A clock that moved backwards can hide a
stale unit.

[`tests/`](tests) supplies a syntax fixture and two checks, alongside Ansible lint.
[`check-role-contract.py`](tests/check-role-contract.py) asserts the boundary: the modules the
role may use, its defaults and the options it gives `apt`.
[`check-role-behavior.py`](tests/check-role-behavior.py) runs the role's tasks against a fictional
guest, with stand-ins for `apt`, `dpkg` and systemd commands. Both need no guest, privilege or
credential; [Contributing](../../../CONTRIBUTING.md#validate-your-change) gives the commands. They
prove the role's decisions and not how real `apt`, `dpkg` and systemd respond;
[Compatibility](../../../docs/compatibility.md#current-evidence-level) records that limit.
