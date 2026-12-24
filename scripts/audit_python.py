#!/usr/bin/env python3
"""Audit the Python packages in uv.lock for known vulnerabilities.

``make security`` and both CI pipelines run this one script. It audits the lock
file with every extra and the development tools, not the environment pip-audit
happens to run in: under ``uvx`` that is pip-audit's own, and the check passed
for months without looking at one of Astrocyte's packages (#119).

It fails when a package has an advisory that is not accepted below, when an
accepted advisory has a fix, when a package could not be audited, and when
nothing was audited at all.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

# Advisories with no fixed release, each with the reason it does not apply here.
# Any of the advisory's IDs will do. An entry stops counting once a fix exists.
ACCEPTED: dict[str, str] = {
    "CVE-2026-137940": (
        "pillow: a crash in ImageMath's integer division. Pillow comes in through "
        "llama-index-core; neither it nor Astrocyte uses ImageMath."
    ),
}


def judge(
    dependencies: list[dict[str, Any]], accepted: dict[str, str]
) -> tuple[list[str], list[str]]:
    """Return what fails the audit, and what is only worth saying."""
    if not dependencies:
        return ["no packages were audited: the export or the audit is broken"], []

    problems: list[str] = []
    notes: list[str] = []
    seen: set[str] = set()
    for dependency in dependencies:
        name = dependency["name"]
        if "skip_reason" in dependency:
            problems.append(f"{name}: not audited ({dependency['skip_reason']})")
            continue
        package = f"{name} {dependency['version']}"
        for vuln in dependency["vulns"]:
            ids = [vuln["id"], *vuln.get("aliases", [])]
            fixes = ", ".join(vuln["fix_versions"])
            entry = next((i for i in ids if i in accepted), None)
            if entry is not None:
                seen.add(entry)
            if entry is None or fixes:
                label = "accepted, but now fixed" if entry else "vulnerable"
                problems.append(
                    f"{package}: {label}: {' '.join(ids)} (fixed in: {fixes or 'none'})"
                )
            else:
                notes.append(f"{package}: accepted: {entry}: {accepted[entry]}")
    for entry in sorted(accepted.keys() - seen):
        notes.append(f"{entry} is accepted but no longer reported: remove it")
    # One advisory can be listed once per source, with the same IDs.
    return list(dict.fromkeys(problems)), list(dict.fromkeys(notes))


def audit() -> list[dict[str, Any]]:
    """Export uv.lock and return pip-audit's entry for each package."""
    with tempfile.TemporaryDirectory() as tmp:
        requirements = Path(tmp) / "requirements.txt"
        subprocess.run(
            ["uv", "export", "--quiet", "--frozen", "--all-extras"]
            + ["--no-emit-project", "--format", "requirements-txt"]
            + ["--output-file", str(requirements)],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        # pip-audit exits 1 for a finding and for a failure of its own: only a
        # report on stdout tells them apart.
        result = subprocess.run(
            ["uv", "run", "--frozen", "--all-extras", "pip-audit"]
            + ["--requirement", str(requirements), "--require-hashes"]
            + ["--disable-pip", "--format", "json", "--progress-spinner", "off"],
            check=False,
            stdout=subprocess.PIPE,
            text=True,
        )
    try:
        dependencies: list[dict[str, Any]] = json.loads(result.stdout)["dependencies"]
    except (json.JSONDecodeError, KeyError):
        sys.exit(f"pip-audit gave no report (exit code {result.returncode})")
    return dependencies


def main() -> int:
    dependencies = audit()
    problems, notes = judge(dependencies, ACCEPTED)
    for note in notes:
        print(f"note: {note}")
    for problem in problems:
        print(f"FAIL: {problem}")
    print(f"{len(dependencies)} packages from uv.lock, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
