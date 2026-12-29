"""Print a Markdown summary of JUnit reports: python test_summary.py unit.xml integration.xml"""

import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def main(paths: list[str]) -> None:
    lines = [
        "## Test results",
        "",
        "| Suite | Passed | Failed | Skipped | Time |",
        "| --- | --- | --- | --- | --- |",
    ]
    problems = []
    for path in map(Path, paths):
        if not path.exists():
            lines.append(f"| {path.stem} | did not run | | | |")
            continue
        cases = list(ET.parse(path).iter("testcase"))
        # A test can fail and then also fail during teardown, giving two entries.
        failed = {c.get("classname", "") + "::" + c.get("name", "") for c in cases
                  if c.find("failure") is not None or c.find("error") is not None}
        skipped = sum(c.find("skipped") is not None for c in cases)
        total = len({(c.get("classname"), c.get("name")) for c in cases})
        seconds = sum(float(c.get("time", 0)) for c in cases)
        lines.append(
            f"| {path.stem} | {total - len(failed) - skipped} | {len(failed)} | {skipped} "
            f"| {seconds:.0f} s |"
        )
        problems += sorted(failed)
        for case in cases:
            for reason in (*case.findall("failure"), *case.findall("error")):
                # An annotation, which GitHub shows on the run page. "%", "\r" and "\n" must be escaped.
                text = f"{case.get('name')}: {reason.get('message') or reason.text or ''}"[:500]
                text = text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
                print(f"::error::{text}", file=sys.stderr)
    if problems:
        lines += ["", "### Failed", ""] + [f"- `{name}`" for name in problems]
    lines += ["", "Cloudflare R2 is tested with stubbed responses only; no live bucket is used."]
    print("\n".join(lines))


if __name__ == "__main__":
    main(sys.argv[1:])
