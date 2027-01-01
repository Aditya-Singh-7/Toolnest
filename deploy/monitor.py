"""Checks the running services once. Needs only Python and Docker; run it from deploy/, as a timer does.

    python3 monitor.py --backups /var/backups/toolnest --off-site --signal-file /etc/toolnest/monitor-url

Prints one line for each problem and exits with 1 if there is any. It asks the API from inside its own
container, so the diagnostics stay closed to the outside and their token never leaves the container.

If everything is fine, it opens the address in the signal file, if one is given. An outside service
that expects this signal then notices a failed check, and also a server that is down.
"""

import argparse
import json
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

SERVICES = ("caddy", "api", "worker", "cleanup", "postgres", "redis")
# Runs in the API's container. Prints a line for each diagnostic: its name, and "ok" or the error's code.
DIAGNOSTICS = """
import json, urllib.error, urllib.request
from app.core.config import get_settings
token = get_settings().health_token.get_secret_value()
for name in ("database", "redis", "storage", "cleanup", "queue", "usage", "failures"):
    request = urllib.request.Request(f"http://127.0.0.1:8000/api/v1/health/{name}", headers={"X-Health-Token": token})
    try:
        with urllib.request.urlopen(request, timeout=20):
            print(name, "ok")
    except urllib.error.HTTPError as exc:
        try:
            print(name, json.load(exc)["error"]["code"])
        except (ValueError, KeyError):
            print(name, exc.code)
    except OSError as exc:
        print(name, type(exc).__name__)
"""


def compose(*command: str, timeout: float) -> str:
    done = subprocess.run(["docker", "compose", *command], capture_output=True, text=True, timeout=timeout)
    if done.returncode:
        raise RuntimeError(f"docker compose {command[0]} failed")
    return done.stdout


def services() -> list[str]:
    lines = compose("ps", "--all", "--format", "json", timeout=30).splitlines()
    found = {item["Service"]: item for item in map(json.loads, lines)}
    problems = []
    for name in SERVICES:
        item = found.get(name, {"State": "missing"})
        if item["State"] != "running" or item.get("Health") == "unhealthy":
            problems.append(f"{name}: {item.get('Health') or item['State']}")
    return problems


def diagnostics() -> list[str]:
    lines = compose("exec", "-T", "api", "python", "-c", DIAGNOSTICS, timeout=120).splitlines()
    found = dict(line.split(maxsplit=1) for line in lines)
    if len(found) != 7:
        return ["diagnostics: incomplete answer"]
    return [f"{name}: {result}" for name, result in found.items() if result != "ok"]


def disk(path: str, min_free: int) -> list[str]:
    usage = shutil.disk_usage(path)
    free = usage.free * 100 // usage.total
    return [f"disk: only {free}% free"] if free < min_free else []


def backups(folder: str, max_hours: float) -> list[str]:
    newest = max((file.stat().st_mtime for file in Path(folder).glob("toolnest-*.dump")), default=0)
    if not newest:
        return ["backup: none found"]
    hours = (time.time() - newest) / 3600
    return [f"backup: the newest is {hours:.0f} hours old"] if hours > max_hours else []


def off_site(folder: str, max_hours: float) -> list[str]:
    """backup.sh writes this file once a copy has been read back from the other place."""
    try:
        hours = (time.time() - (Path(folder) / "last-sent").stat().st_mtime) / 3600
    except FileNotFoundError:
        return ["backup: none was sent to another place"]
    return [f"backup: the last one was sent to another place {hours:.0f} hours ago"] if hours > max_hours else []


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--disk", default="/", help="a path on the disk that Docker uses")
    parser.add_argument("--min-free", type=int, default=15, help="percent of the disk that must be free")
    parser.add_argument("--backups", help="folder with the backups; without it they are not checked")
    parser.add_argument("--max-backup-hours", type=float, default=26)
    parser.add_argument("--off-site", action="store_true", help="also check that copies are sent elsewhere")
    parser.add_argument("--signal-file", help="file with the https address to open if all is well")
    options = parser.parse_args()
    if options.off_site and not options.backups:
        parser.error("--off-site needs --backups")

    checks = {
        "services": services,
        "diagnostics": diagnostics,
        "disk": lambda: disk(options.disk, options.min_free),
    }
    if options.backups:
        checks["backup"] = lambda: backups(options.backups, options.max_backup_hours)
    if options.off_site:
        checks["off-site backup"] = lambda: off_site(options.backups, options.max_backup_hours)
    problems = []
    for name, check in checks.items():
        try:
            problems += check()
        except Exception as exc:
            # A check that does not work is a problem too, and must not hide the others.
            problems.append(f"{name}: could not be checked ({type(exc).__name__})")
    for problem in problems:
        print(f"PROBLEM {problem}")
    if problems:
        sys.exit(1)
    print("All checks passed")
    if options.signal_file:
        try:
            address = Path(options.signal_file).read_text().strip()
            if not address.startswith("https://"):
                raise ValueError
            urllib.request.urlopen(address, timeout=20).close()
        except (OSError, ValueError) as exc:
            # Without the address, which is a secret of its own.
            print(f"PROBLEM signal: could not be sent ({type(exc).__name__})")
            sys.exit(1)


if __name__ == "__main__":
    main()
