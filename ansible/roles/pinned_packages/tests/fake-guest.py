#!/usr/bin/env python3
"""Stand in for the commands the role runs on a guest.

check-role-behavior.py puts one wrapper per command name first on PATH. Each
passes its name and arguments here. The guest is a JSON file named by
FICTIONAL_GUEST, so nothing here reads or changes the machine it runs on. An
argument the role is not expected to use ends with an error, not with a guess.
"""

import datetime
import json
import os
import pathlib
import re
import sys

GUEST = pathlib.Path(os.environ.get("FICTIONAL_GUEST", os.devnull))
VERSION = re.compile(r"(?:(\d+):)?(\d[0-9.]*)(?:-(\d+))?")
INFO = "/var/lib/dpkg/info/"


def order(version):
    """Sort key for the numeric versions the tests use; None if unreadable."""
    match = VERSION.fullmatch(version)
    if not match:
        return None
    epoch, upstream, revision = match.groups()
    return int(epoch or 0), [int(part) for part in upstream.split(".") if part], int(revision or 0)


def dpkg(guest, arguments):
    packages = guest["packages"]
    match arguments:
        case ["--validate-version", version]:
            return 0 if order(version) else 1
        case ["--compare-versions", left, "eq", right]:
            return 0 if order(left) == order(right) else 1
        case ["--compare-versions", left, "lt", right]:
            return 0 if order(left) < order(right) else 1
        case ["--get-selections", name]:
            if name not in packages:
                print(f"dpkg: no packages found matching {name}", file=sys.stderr)
            else:
                print(f"{name}\t{packages[name]['selection']}")
            return 0
        case ["--set-selections"]:
            name, selection = sys.stdin.read().split()
            packages[name]["selection"] = selection
            guest["log"].append(f"{selection} {name}")
            return 0
    return 64


def dpkg_query(guest, arguments):
    match arguments:
        case ["--show", form, name] if form.startswith("--showformat="):
            if guest.get("dpkg_broken"):
                print("dpkg-query: error: the database is unreadable", file=sys.stderr)
                return 2
            package = guest["packages"].get(name)
            if package is None:
                print(f"dpkg-query: no packages found matching {name}", file=sys.stderr)
                return 1
            # A foreign architecture beside the native one is a second row.
            for row in [package, *package.get("others", [])]:
                line = form.removeprefix("--showformat=")
                line = line.replace("${db:Status-Status}", row["state"])
                line = line.replace("${Version}", row["version"])
                line = line.replace("${binary:Package}", row.get("binary", name))
                sys.stdout.write(line.replace("\\n", "\n"))
            return 0
    return 64


def apt_cache(guest, arguments):
    match arguments:
        case ["show", "--no-all-versions", pin]:
            name, version = pin.split("=")
            if name not in guest["archive"]:
                return 100
            if version in guest["archive"][name]:
                print(f"Package: {name}\nVersion: {version}")
            return 0
    return 64


def systemctl(guest, arguments):
    units = guest["units"]
    match arguments:
        case ["show", *options, name]:
            unit = units.get(name, {"ActiveState": "inactive", "LoadState": "not-found"})
            shown = {key: value for key, value in unit.items() if key != "since"}
            if "since" in unit:
                since = datetime.datetime.fromtimestamp(unit["since"] // 10**6, datetime.UTC)
                shown["ActiveEnterTimestamp"] = f"{since:%a %Y-%m-%d %H:%M:%S}.{unit['since'] % 10**6:06d} UTC"
                if options and "--timestamp=us+utc" not in options:
                    return 64
            wanted = [option.removeprefix("--property=") for option in options if option.startswith("--property=")]
            for key, value in shown.items():
                if not wanted or key in wanted:
                    print(f"{key}={value}")
            return 0
        case ["restart", name]:
            guest["clock"] += 1
            units[name]["since"] = guest["clock"]
            guest["log"].append(f"restart {name}")
            return 0
    return 64


def date(guest, arguments):
    match arguments:
        case ["-u", "-d", text, "+%s%6N"]:
            moment = datetime.datetime.strptime(text, "%a %Y-%m-%d %H:%M:%S.%f UTC").replace(tzinfo=datetime.UTC)
            print(f"{int(moment.replace(microsecond=0).timestamp())}{moment.microsecond:06d}")
            return 0
    return 64


def stat(guest, arguments):
    match arguments:
        case ["-c", "%.6Y", path] if path.startswith(INFO):
            for name, package in guest["packages"].items():
                if path == f"{INFO}{package.get('list', name)}.list":
                    print(f"{package['changed'] // 10**6}.{package['changed'] % 10**6:06d}")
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
    if status == 64:
        print(f"{name}: the stand-in does not know {arguments}", file=sys.stderr)
    return status


if __name__ == "__main__":
    sys.exit(main())
