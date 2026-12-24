"""The Python audit's verdicts (#119): above all, that auditing nothing fails."""

import importlib.util
from pathlib import Path
from typing import Any

import yaml

SCRIPT = Path("scripts/audit_python.py")

_spec = importlib.util.spec_from_file_location("audit_python", SCRIPT)
assert _spec is not None and _spec.loader is not None
audit_python = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(audit_python)
judge = audit_python.judge


class _GitLabLoader(yaml.SafeLoader):
    """Reads .gitlab-ci.yml; what a ``!reference`` points at does not matter here."""


_GitLabLoader.add_constructor("!reference", lambda *_: None)


def _package(*vulns: dict[str, Any]) -> dict[str, Any]:
    return {"name": "example", "version": "1.0", "vulns": list(vulns)}


def _vuln(*fixes: str) -> dict[str, Any]:
    return {"id": "PYSEC-1", "aliases": ["CVE-1"], "fix_versions": list(fixes)}


def test_auditing_nothing_fails() -> None:
    problems, _ = judge([], {})
    assert len(problems) == 1
    assert "no packages were audited" in problems[0]


def test_clean_packages_pass() -> None:
    assert judge([_package()], {}) == ([], [])


def test_an_advisory_fails_with_or_without_a_fix() -> None:
    for vuln in (_vuln("1.1"), _vuln()):
        problems, _ = judge([_package(vuln)], {})
        assert len(problems) == 1
        assert "example 1.0" in problems[0]


def test_the_same_advisory_twice_is_one_problem() -> None:
    problems, _ = judge([_package(_vuln("1.1"), _vuln("1.1"))], {})
    assert len(problems) == 1


def test_an_accepted_advisory_passes_by_any_of_its_ids() -> None:
    for entry in ("PYSEC-1", "CVE-1"):
        problems, notes = judge([_package(_vuln())], {entry: "not used"})
        assert problems == []
        assert "not used" in notes[0]


def test_an_accepted_advisory_fails_once_it_is_fixed() -> None:
    problems, _ = judge([_package(_vuln("1.1"))], {"CVE-1": "not used"})
    assert len(problems) == 1
    assert "now fixed" in problems[0]


def test_an_accepted_advisory_that_is_gone_is_only_noted() -> None:
    problems, notes = judge([_package()], {"CVE-1": "not used"})
    assert problems == []
    assert "CVE-1" in notes[0]


def test_a_package_that_could_not_be_audited_fails() -> None:
    skipped = {"name": "example", "skip_reason": "not found"}
    problems, _ = judge([_package(), skipped], {})
    assert problems == ["example: not audited (not found)"]


def test_what_is_scanned_and_released_is_upgraded_now() -> None:
    """The images' package upgrade is a layer: from the cache it is an old one."""
    for dockerfile in ("docker/Dockerfile", "docker/caddy/Dockerfile"):
        final = Path(dockerfile).read_text().split("\nFROM ")[-1]
        assert final.splitlines()[0].endswith(" AS runtime")
        assert " upgrade " in final
    job = yaml.load(Path(".gitlab-ci.yml").read_text(), Loader=_GitLabLoader)[
        "security"
    ]
    builds = [line for line in job["script"] if "buildx build" in line]
    assert len(builds) == 2
    assert all("--no-cache-filter runtime" in line for line in builds)
    for workflow, count in (("ci.yml", 2), ("release.yml", 2)):
        jobs = yaml.safe_load(Path(".github/workflows", workflow).read_text())["jobs"]
        steps = [
            step["with"]
            for job in jobs.values()
            for step in job["steps"]
            if "build-push-action" in step.get("uses", "")
            and (step["with"]["push"] or ":scan" in str(step["with"].get("tags")))
        ]
        assert len(steps) == count
        assert all(step["no-cache-filters"] == "runtime" for step in steps)


def test_every_pipeline_and_make_run_the_script() -> None:
    command = "scripts/audit_python.py"
    job = yaml.load(Path(".gitlab-ci.yml").read_text(), Loader=_GitLabLoader)[
        "security"
    ]
    assert any(command in line for line in job["script"])
    github = yaml.safe_load(Path(".github/workflows/ci.yml").read_text())
    steps = github["jobs"]["security"]["steps"]
    assert any(command in step.get("run", "") for step in steps)
    makefile = Path("Makefile").read_text()
    assert command in makefile.split("\nsecurity:")[1].split("\n\n")[0]
