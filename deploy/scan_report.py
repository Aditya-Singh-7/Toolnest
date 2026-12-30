"""Checks and compares the vulnerability reports of docker-tests.yml. Needs only Python.

    python scan_report.py FOLDER backend=toolnest-backend:ci caddy=caddy:2@sha256:... ...

FOLDER holds one Grype report per image, such as caddy.json. Findings that are not in
known-vulnerabilities.txt are new: they are listed and marked, but only a missing or invalid report
is a failure. A finding stays new at every run until someone reviews it and adds its line.
"""

import json
import os
import sys
from collections import Counter
from pathlib import Path

SEVERITIES = ("Critical", "High", "Medium", "Low", "Negligible", "Unknown")
KNOWN = Path(__file__).with_name("known-vulnerabilities.txt")


def read_known() -> set[tuple[str, ...]]:
    lines = [line.split() for line in KNOWN.read_text(encoding="utf-8").splitlines() if line and line[0] != "#"]
    if not lines or any(len(line) != 3 for line in lines):
        raise ValueError(f"{KNOWN.name} must have lines of: image, vulnerability, package")
    return {tuple(line) for line in lines}


def read_report(path: Path, image: str) -> list[dict]:
    """The findings, if this is a complete report about this very image."""
    report = json.loads(path.read_text(encoding="utf-8"))
    if report["descriptor"]["name"] != "grype" or not report["descriptor"]["db"]["status"]["valid"]:
        raise ValueError("not made by Grype with a valid database")
    if not report["distro"]["name"]:
        raise ValueError("the system in the image was not recognised")
    target = report["source"]["target"]
    names = [*(target.get("repoDigests") or []), *(target.get("tags") or [])]
    wanted = image.partition("@")[2] or image
    if not wanted or not any(name.endswith(wanted) for name in names):
        raise ValueError(f"about another image: {names}")
    for match in report["matches"]:
        if match["vulnerability"]["severity"] not in SEVERITIES:
            raise ValueError(f"unknown severity {match['vulnerability']['severity']!r}")
    return report["matches"]


def main() -> int:
    folder, images = Path(sys.argv[1]), dict(argument.split("=", 1) for argument in sys.argv[2:])
    known = read_known()
    broken, new, gone = [], {}, []
    print("| Image |", " | ".join(SEVERITIES), "| Total | New |\n|" + " --- |" * (len(SEVERITIES) + 3))
    for name, image in images.items():
        try:
            matches = read_report(folder / f"{name}.json", image)
            expected = {line for line in known if line[0] == name}
            if expected and not matches:
                raise ValueError("no findings at all, although some are known")
        except (OSError, ValueError, KeyError, TypeError) as error:
            broken.append(f"{name}: {type(error).__name__}: {error}")
            print(f"| {name} | **no valid report** |")
            continue
        found, new_here = set(), {}
        for match in matches:
            vulnerability, package = match["vulnerability"], match["artifact"]
            # The scanner's database sometimes changes from one name of an issue to another.
            names = [vulnerability["id"], *(other["id"] for other in match.get("relatedVulnerabilities") or [])]
            lines = {(name, one, package["name"]) for one in names}
            found |= lines
            if not lines & known:
                fixed = ", ".join(vulnerability["fix"]["versions"]) or "none"
                new_here[(name, names[0], package["name"])] = (vulnerability["severity"], package["version"], fixed)
        new |= new_here
        gone += sorted(expected - found)
        counts = Counter(match["vulnerability"]["severity"] for match in matches)
        print(f"| {name} |", " | ".join(str(counts[one]) for one in SEVERITIES), f"| {len(matches)} | {len(new_here)} |")

    print(f"\nNew since the last review: {len(new)}")
    if new:
        print("\n| Severity | Line for known-vulnerabilities.txt | Version | Fixed in |\n| --- | --- | --- | --- |")
        for line, (severity, version, fixed) in sorted(new.items(), key=lambda item: (SEVERITIES.index(item[1][0]), item[0])):
            print(f"| {severity} | `{' '.join(line)}` | {version} | {fixed} |")
    print(f"\nKnown but no longer reported: {len(gone)}")
    for line in gone:
        print(f"- `{' '.join(line)}`")
    for problem in broken:
        print(f"\n**Invalid report**, {problem}")

    # Marks on the page of the run. On stderr, because stdout becomes the summary.
    if os.environ.get("GITHUB_ACTIONS"):
        if new:
            counts = Counter(severity for severity, _, _ in new.values())
            text = ", ".join(f"{counts[one]} {one.lower()}" for one in SEVERITIES if counts[one])
            print(f"::warning title=New vulnerabilities::{text}. See the summary.", file=sys.stderr)
        for problem in broken:
            print(f"::error title=Invalid vulnerability report::{problem}", file=sys.stderr)
    return 1 if broken or not images else 0


if __name__ == "__main__":
    sys.exit(main())
