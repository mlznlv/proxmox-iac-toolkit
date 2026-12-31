# `pinned_packages`

Install exact package versions on a Debian family guest, keep them held, and have the units you
name run the new version, or fail the run. The role takes ordinary inventory and has no OpenTofu
or Proxmox API dependency.

You own the package sources, signing keys, service configuration and the choice of packages. The
role configures none of them ([ADR 0020](../../../docs/decisions/0020-exact-package-pins-role.md)).

## Requirements

The guest needs APT with `python3-apt`, `dpkg`, systemd and GNU coreutils, Python supported by the
declared Ansible toolchain, and SSH access able to perform privileged operations
non-interactively. Naming units needs systemd 251 or newer, because an older `systemctl show`
does not print start times in the form the role compares. The role checks that before the first
change. [Compatibility](../../../docs/compatibility.md) owns target distributions and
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
| `pinned_packages_restart_units` | Units to keep active, and to restart in order if they run older files than their packages. Each entry has a `name` and a list of `packages`. Name each unit once | `[]` |
| `pinned_packages_update_cache` | Refresh the package lists when something has to be installed | `false` |
| `pinned_packages_sources_pending` | Say that this run adds or changes a package source, so that check mode reports a pin it cannot resolve yet | `false` |

There are no handlers or templates.

A role of yours that must act between the steps can import them one by one with `tasks_from`, in
this order and with the same variables:

| Step | Does |
| --- | --- |
| `check.yml` | Refuses what must not change, and records the state of each unit. Sets `pinned_packages_upgrades` and `pinned_packages_to_install`, two lists of package names |
| `install.yml` | Installs and holds. Sets `pinned_packages_installed`, which is changed when a package was installed, or would be in check mode |
| `restart.yml` | Restarts stale units, starts those that the install stopped, and fails if a unit is not in order. Import it after your own configuration changes and handlers |

Only a role that uses the steps this way may start a unit between them: one that was not active
before and that runs when `restart.yml` begins stays active.

The later steps use what `check.yml` found, so finish all three before you run `check.yml` for
other pins. Until `restart.yml` runs, a unit that a package script stopped stays stopped. If one of
your own steps between can fail, put `restart.yml` in the `always` section of a block around them.

## Lifecycle

Before the first change, the role compares every pin with the guest by `dpkg` rules. A change here
means one to a package, a hold or a unit. A refresh of the package lists that you ask for is none,
and it comes before the last refusal, because the role cannot know without it what the archive
offers.

| Guest | Result |
| --- | --- |
| Not installed | Installed at the pin |
| Equal version | No package change |
| Older version | Refused, or upgraded with `pinned_packages_allow_upgrade` |
| Newer or unreadable version | Refused |
| Installation that `dpkg` did not finish, such as `half-configured` | Refused. [Repair it](#repairing-a-package-left-part-way), then run again |

A package of a foreign architecture never satisfies a pin and is never held. The role also refuses,
before the first change, a malformed input, a version with spaces, an older systemd, a unit without
a steady state or with one that cannot be read, and a unit that is named twice, also by an alias. It
refuses a guest whose APT configuration switches on `APT::Ignore-Hold`, for every command or for
`apt-get` alone, because no hold would count there.

If something has to be installed, the package lists must offer each such pin under its own name, at
its exact version and for the guest's architecture. Otherwise the run fails before it holds or
installs anything; only the package lists can have been refreshed. So a package that merely provides
the name, or resembles it, is never installed instead.

After an install, every pinned package must be on the guest at its pin, or the run fails, also when
`apt` reported success.

- **Other packages.** `apt` can install or upgrade dependencies that are not held. It is never
  allowed to remove a package or to downgrade one, and an install that would need to change
  another held package fails. A pin that is already at its version is held before the install, so
  the same applies to it.
- **Holds.** Every pinned package on the guest is held after the install, whether the install
  succeeded or not. To stop pinning a package, remove it from your variables and release the hold
  yourself with `apt-mark unhold`.
- **Services.** `policy-rc.d` denies service starts during the install. A package script that calls
  `systemctl` directly bypasses it, so the role reads the named units again after the install:

  | Unit before the install | Afterwards |
  | --- | --- |
  | Active | Active, or the run fails. Restarted only if it became active before its packages last changed |
  | Not active | Not started. If anything starts it during the run, it can run briefly before the role stops it. The run fails if it does not stay stopped until the last check |
  | Masked | Reported, and never started or restarted |

  So start a newly installed service yourself. Its package can still enable it for the next boot.
  After its last check the role no longer watches: a unit that starts or stops later is not noticed.
- **Failing units.** The run fails if a named unit is `failed`, also when nothing had to change. A
  unit counts as active only after 5 seconds without a new start. One that reaches no steady state
  within 30 seconds, for example because it is still `activating`, fails the run too. So does a unit
  whose state or age cannot be read, and a start, restart or stop that takes longer than 3 minutes;
  systemd can still finish it later. The other units still get what they need. After a failed
  install, the role starts a unit that was active and is stopped now. Each run compares with the
  state it found itself, so repair a unit that a failed run names: if it is stopped, the next run
  leaves it so.
- **Check mode.** Nothing changes, and the package lists are not refreshed or repaired. Upgrades and
  the restarts they would cause are predicted. A pin that the package lists do not offer fails, as it
  would in a real run, unless `pinned_packages_sources_pending` is true; then it is reported. Package
  lists that cannot be read fail either way. Pins that cannot be met together fail too.
- **Repeat.** A second run with the same pins reports no change.

### Moving from your own logic

Pin the versions that are installed now, run the role in check mode, and expect no change. A
package that is not held yet shows one change, its hold. A run that is not killed leaves no state
of its own on the guest, so you can return to your own logic at any time.

### Repairing a package left part way

Run `dpkg --configure --pending` for a package that is `unpacked`, `half-configured` or waits for
triggers. That cannot repair `half-installed`: reinstall the package with
`apt-get install --reinstall <package>=<version>`. Give the version, because without it APT takes the
newest one, and confirm the change of a held package. Then run the role again.

### After a killed run

A run that is killed, or that loses its connection, cannot clean up. A stale unit is still found by
the next run. Until a run has succeeded, check the rest by hand:

- **Holds.** A pin may have lost its hold. The next run sets it again, unless it refuses a package,
  for example one that was left part way. `apt-mark showhold` lists the holds.
- **`/usr/sbin/policy-rc.d`.** A leftover file can keep blocking service starts by package scripts.
  The role cannot tell it from a file of yours. Remove it, or put your own file back.
- **Named units.** The next run takes the state it finds as the state before. A unit that was left
  stopped counts as not active and is not started. One that a package script started stays running.

## Limitations and validation

The role handles these failures:

- a command of the guest that fails, that hangs beyond a bounded wait, or that answers with nothing
  or with an incomplete answer;
- a failed install;
- a failed start, stop or restart.

In each of them it never reports success with a wrong version, a missing hold, an old binary still
running, or a unit in another state than before. Bounded are the wait for a steady state, with
30 seconds, and each start, stop or restart, with 3 minutes. Any other command that hangs keeps the
run waiting.

It does not handle a command that answers completely but wrongly, or a run that is killed. For the
latter, see [After a killed run](#after-a-killed-run).

Pins apply to the guest's own architecture. A unit is judged by the packages you list for it: a
change in another library it uses does not restart it. A listed package or a unit that the guest
does not have is not an error. A clock that moved backwards can hide a stale unit. A service that
crashes later than 5 seconds after its start is found only by the next run.

[`tests/`](tests) supplies a syntax fixture and two checks, alongside Ansible lint.
[`check-role-contract.py`](tests/check-role-contract.py) asserts the boundary: the modules the
role may use, its defaults and the options it gives `apt`.
[`check-role-behavior.py`](tests/check-role-behavior.py) runs the role's tasks against a fictional
guest, with stand-ins for `apt`, `dpkg` and systemd commands. Both need no guest, privilege or
credential; [Contributing](../../../CONTRIBUTING.md#validate-your-change) gives the commands. They
prove the role's logic and not how real `apt`, `dpkg` and systemd respond;
[Compatibility](../../../docs/compatibility.md#current-evidence-level) records that limit.
