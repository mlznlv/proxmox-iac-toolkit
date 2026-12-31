#!/usr/bin/env python3
"""Stand in for the commands the role runs on a guest.

check-role-behavior.py puts one wrapper per command name first on PATH. Each
passes its name and arguments here. The guest is a JSON file named by
FICTIONAL_GUEST, so nothing here reads or changes the machine it runs on. An
argument the role is not expected to use ends with an error, not with a guess.
The guest has its own clock, which only sleep and changes to the guest move.
"""

import datetime
import json
import os
import pathlib
import re
import sys
import time

GUEST = pathlib.Path(os.environ.get("FICTIONAL_GUEST", os.devnull))
VERSION = re.compile(r"(?:(\d+):)?(\d[0-9.]*)(?:-(\d+))?")
INFO = "/var/lib/dpkg/info/"
NATIVE = "amd64"
# Without these, apt-get and apt-cache write their caches and a log.
NO_CACHE = ["-o", "Dir::Cache::pkgcache=", "-o", "Dir::Cache::srcpkgcache="]
SIMULATE = ["--simulate", "--yes", "--no-remove", "--no-install-recommends", *NO_CACHE,
            "-o", "Dir::Log=/dev/null", "-o", "DPkg::Lock::Timeout=60"]
BLOCKED = 65  # not an exit code of its own: the command waits for a job that does not end


def order(version):
    """Sort key for the numeric versions the tests use; None if unreadable."""
    match = VERSION.fullmatch(version)
    if not match:
        return None
    epoch, upstream, revision = match.groups()
    return int(epoch or 0), [int(part) for part in upstream.split(".") if part], int(revision or 0)


def rows(guest, name):
    """The package's row, and one more for each further architecture."""
    package = guest["packages"].get(name.partition(":")[0])
    found = [package, *package.get("others", [])] if package else []
    return [row for row in found if ":" not in name or row["binary"] == name]


def dpkg(guest, arguments):
    match arguments:
        case ["--print-architecture"]:
            print(NATIVE)
            return 0
        case ["--validate-version", version]:
            return 0 if order(version.strip()) else 1  # dpkg ignores spaces around a version
        case ["--compare-versions", left, "eq", right]:
            return 0 if order(left.strip()) == order(right.strip()) else 1
        case ["--compare-versions", left, "lt", right]:
            return 0 if order(left.strip()) < order(right.strip()) else 1
        case ["--get-selections", name]:
            found = rows(guest, name)
            if not found:
                print(f"dpkg: no packages found matching {name}", file=sys.stderr)
            for row in found:
                print(f"{row['binary']}\t{row['selection']}")
            return 0
        case ["--set-selections"]:
            name, selection = sys.stdin.read().split()
            if name in guest["unholdable"]:
                return 2
            rows(guest, name)[0]["selection"] = selection
            guest["log"].append(f"{selection} {name}")
            return 0
    return 64


def dpkg_query(guest, arguments):
    match arguments:
        case ["--show", form, name] if form.startswith("--showformat="):
            if guest.get("dpkg_broken") or name in guest["unreadable"]:
                print("dpkg-query: error: the database is unreadable", file=sys.stderr)
                return 2
            found = rows(guest, name)
            if not found:
                print(f"dpkg-query: no packages found matching {name}", file=sys.stderr)
                return 1
            for row in found:
                line = form.removeprefix("--showformat=")
                line = line.replace("${db:Status-Status}", row["state"])
                line = line.replace("${Version}", row["version"])
                line = line.replace("${Architecture}", row["arch"])
                line = line.replace("${binary:Package}", row["binary"])
                sys.stdout.write(line.replace("\\n", "\n"))
            return 0
    return 64


def apt_config(guest, arguments):
    """Print the options that are set, as `apt-config shell` does."""
    match arguments:
        case ["shell", *words]:
            for variable, option in zip(words[::2], words[1::2]):
                value = {"APT::Architecture": NATIVE, **guest["apt_config"]}.get(option)
                if value:
                    print(f"{variable}='{value}'")
            return 0
    return 64


def apt_cache(guest, arguments):
    match arguments:
        case [*options, "madison", name] if options == NO_CACHE:
            if guest["lists"] == "damaged":
                print("E: The package cache file is corrupted", file=sys.stderr)
                return 100
            if guest["lists"] == "present":
                for version in guest["archive"].get(name, []):
                    print(f"{name:>10} | {version:>10} | http://archive.invalid stable/main amd64 Packages")
                for row in guest["also_listed"].get(name, []):
                    print(row)
            return 0
    return 64


def substitute(guest, name, version):
    """The package apt takes for a name it does not know: a provider, or a match of the name as a pattern."""
    if name in guest["archive"]:
        return name
    matches = (other for other in guest["archive"] if re.search(name, other) and version in guest["archive"][other])
    return guest["provides"].get(name) or next(matches, name)


def apt_get(guest, arguments):
    """Simulate an install: print what it would install, or refuse as apt does."""
    if arguments[:len(SIMULATE)] != SIMULATE:
        return 64
    match arguments[len(SIMULATE):]:
        case ["--allow-change-held-packages", "install", *pins]:
            may_change_holds = True
        case ["install", *pins]:
            may_change_holds = False
        case _:
            return 64

    def refuse(reason):
        print(f"E: {reason}", file=sys.stderr)
        return 100

    if guest["lists"] == "damaged":
        return refuse("The package cache file is corrupted")
    packages = guest["packages"]
    installed = {name: row["version"] for name, row in packages.items()
                 if row["state"] == "installed" and row["arch"] in (NATIVE, "all")}
    requests = [pin.split("=") for pin in pins]
    changes = {substitute(guest, name, version): version for name, version in requests}
    for name, version in list(changes.items()):
        if installed.get(name) == version:
            continue  # apt compares the text, and a hold does not matter without a change
        if guest["lists"] == "missing" or version not in guest["archive"].get(name, []):
            return refuse(f"Version '{version}' for '{name}' was not found")
        if packages.get(name, {}).get("selection") == "hold" and not may_change_holds:
            return refuse("Held packages were changed and -y was used without --allow-change-held-packages.")
        for other, needed in guest["needs"].get(name, {}).items():
            if changes.get(other, packages.get(other, {}).get("version")) == needed:
                continue
            if packages.get(other, {}).get("selection") == "hold" or other in changes:
                return refuse("Unable to correct problems, you have held broken packages.")
            changes[other] = needed
    for name, version in changes.items():
        if installed.get(name) != version:
            print(f"Inst {name} ({version} stable [amd64])")
    return 0


def begin(guest, name):
    """Start a unit and those it `wants`, and restart its `parts`. Its `on_start` says what happens then; without one it runs."""
    unit = guest["units"][name]
    outcome = unit.get("on_start", "runs")
    if unit["LoadState"] == "masked":
        return 1
    guest["clock"] += 1
    for other in unit.get("wants", []):
        if guest["units"][other]["ActiveState"] != "active":
            begin(guest, other)
    for other in unit.get("parts", []):
        begin(guest, other)
    if outcome == "waits":
        unit["starts_at"] = guest["clock"] + 3 * 10**6
        return 0
    unit.update(ActiveState="activating" if outcome == "hangs" else "active", since=guest["clock"])
    if outcome == "fails":
        unit["ActiveState"] = "failed"
        return 1
    if outcome == "crashes":
        unit["fails_at"] = guest["clock"] + 3 * 10**6
    unit["loops"] = outcome == "loops"
    return BLOCKED if outcome == "hangs" else 0


def systemctl(guest, arguments):
    units = guest["units"]
    if guest["systemd"] is None:
        print("Failed to connect to bus: No such file or directory", file=sys.stderr)
        return 1
    match arguments:
        case ["--version"]:
            print(f"systemd {guest['systemd']} ({guest['systemd']}.1-1)\n+PAM +AUDIT")
            return 0
        case ["show", *options, name]:
            name = name if "." in name else f"{name}.service"
            if name in guest["unreadable"]:
                print("Failed to get properties: Connection timed out", file=sys.stderr)
                return 1
            unit = units.get(name, {"ActiveState": "inactive", "LoadState": "not-found"})
            if "alias_of" in unit:
                name = unit["alias_of"]
                unit = units[name]
            if guest["clock"] >= unit.get("starts_at", guest["clock"] + 1):
                unit.update(ActiveState="active", since=unit.pop("starts_at"))
            if guest["clock"] >= unit.get("returns_at", guest["clock"] + 1):
                unit.update(ActiveState="active", since=unit.pop("returns_at"))
            if options and "readings" in unit:  # the role reads it, and not the systemd module
                unit["readings"] -= 1
                if unit["readings"] == 0:
                    unit.update(ActiveState="active", since=guest["clock"])
            if guest["clock"] >= unit.get("fails_at", guest["clock"] + 1):
                unit["ActiveState"] = "failed"
            if unit.get("loops"):
                unit["since"] = guest["clock"]  # it crashed and was started again since the last look
            shown = {key: value for key, value in unit.items() if key[0].isupper()}
            shown.update(Id=name, Job="7" if "starts_at" in unit else "")
            if unit.get("since"):
                since = datetime.datetime.fromtimestamp(unit["since"] // 10**6, datetime.UTC)
                shown["ActiveEnterTimestamp"] = f"{since:%a %Y-%m-%d %H:%M:%S}.{unit['since'] % 10**6:06d} UTC"
                if options and "--timestamp=us+utc" not in options:
                    return 64
            wanted = [option.removeprefix("--property=") for option in options if option.startswith("--property=")]
            for key in wanted or shown:
                print(f"{key}={shown.get(key, '')}")  # systemd prints an empty property too
            return 0
        case ["--no-block", "start", name]:
            guest["log"].append(f"start {name}")
            begin(guest, name)
            return 0
        case ["restart" | "start" as action, name]:
            guest["log"].append(f"{action} {name}")
            return begin(guest, name)
        case ["stop", name]:
            guest["log"].append(f"stop {name}")
            if units[name].get("unstoppable"):
                return 1
            units[name]["ActiveState"] = "inactive"
            if "comes_back_after" in units[name]:
                units[name]["returns_at"] = guest["clock"] + units[name]["comes_back_after"] * 10**6
            units[name].pop("readings", None)
            if units[name].get("comes_back_at_reading"):
                units[name]["readings"] = units[name]["comes_back_at_reading"].pop(0)
            units[name].pop("fails_at", None)
            units[name].pop("starts_at", None)
            return 0
    return 64


def sleep(guest, arguments):
    guest["clock"] += int(arguments[0]) * 10**6
    return 0


def date(guest, arguments):
    match arguments:
        case ["+%s.%6N"]:
            print(f"{guest['clock'] // 10**6}.{guest['clock'] % 10**6:06d}")
            return 0
        case ["-u", "-d", "", "+%s.%6N"]:
            print(f"{guest['clock'] // (86400 * 10**6) * 86400}.000000")  # date reads nothing as midnight
            return 0
        case ["-u", "-d", text, "+%s.%6N"]:
            moment = datetime.datetime.strptime(text, "%a %Y-%m-%d %H:%M:%S.%f UTC").replace(tzinfo=datetime.UTC)
            print(f"{int(moment.replace(microsecond=0).timestamp())}.{moment.microsecond:06d}")
            return 0
    return 64


def stat(guest, arguments):
    match arguments:
        case ["-c", "%.6Y", path] if path.startswith(INFO):
            for name in guest["packages"]:
                for row in rows(guest, name):
                    if path == f"{INFO}{row.get('list', row['binary'])}.list":
                        if row["changed"] is None:
                            return 0  # it says nothing, and no error either
                        print(f"{row['changed'] // 10**6}.{row['changed'] % 10**6:06d}")
                        return 0
            return 1
    return 64


def main():
    name, *arguments = sys.argv[1:]
    guest = json.loads(GUEST.read_text())
    before = json.dumps(guest)
    status = globals()[name.replace("-", "_")](guest, arguments)
    if json.dumps(guest) != before:
        GUEST.write_text(json.dumps(guest))
    if status == BLOCKED:
        time.sleep(60)  # far longer than the tests let the role wait
        status = 1
    if status == 64:
        print(f"{name}: the stand-in does not know {arguments}", file=sys.stderr)
    return status


if __name__ == "__main__":
    sys.exit(main())
