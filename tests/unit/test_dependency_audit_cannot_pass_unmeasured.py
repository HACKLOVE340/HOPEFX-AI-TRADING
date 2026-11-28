# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A dependency audit that could not measure must not read as "no vulnerabilities".

`ci.yml`'s `dependency-scan` job ran `pip-audit ... || true` and then an inline
parser whose `except Exception: sys.exit(0)  # no report = no vulns` turned a
crashed, unreachable-index or garbled run into a green job. An unmeasured result
was reported as a clean one. `scripts/ci/gate_dependency_audit_report.py` already
refuses that shape (exit 2, "UNMEASURED"); `security-scan.yml` used it and
`ci.yml` did not.

This test does not read a copy of the step. It extracts the `run:` text of the
real step from `ci.yml` by parsing the YAML, executes it under `bash -eo
pipefail` (the shell GitHub Actions uses) in a scratch directory, and replaces
only the producer: a stub `pip-audit` that writes whatever the case injects and
exits with whatever code the case injects. Everything downstream of the
producer, which is the gate under test, is the real thing.

Policy for real findings is unchanged and pinned by cases (e), (g) and (h): a
vulnerability with a published fix blocks; one with no fix does not.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO / ".github" / "workflows"
GATE = REPO / "scripts" / "ci" / "gate_dependency_audit_report.py"

#: The stub is the only fake: it plays pip-audit.
_STUB = """#!/bin/sh
out=""
while [ $# -gt 0 ]; do
  if [ "$1" = "--output" ]; then out="$2"; fi
  shift
done
case "$STUB_MODE" in
  none)    ;;
  empty)   : > "$out" ;;
  garbled) printf '{"dependencies": [ {"name": "x", ' > "$out" ;;
  *)       cp "$STUB_REPORT" "$out" ;;
esac
exit "${STUB_EXIT:-0}"
"""


def _step_run(workflow: str, job: str, name: str) -> str:
    data = yaml.safe_load((WORKFLOWS / workflow).read_text(encoding="utf-8"))
    for step in data["jobs"][job]["steps"]:
        if step.get("name") == name:
            return step["run"]
    raise AssertionError(f"{workflow}: job {job!r} has no step named {name!r}")


def _report(*deps: dict) -> str:
    return json.dumps({"dependencies": list(deps), "fixes": []})


CLEAN_DEP = {"name": "requests", "version": "2.32.0", "vulns": []}
FIXABLE = {
    "name": "cryptography",
    "version": "1.0",
    "vulns": [{"id": "GHSA-aaaa-bbbb-cccc", "fix_versions": ["2.0"], "description": "d"}],
}
UNFIXED = {
    "name": "oldlib",
    "version": "1.0",
    "vulns": [{"id": "CVE-2026-0001", "fix_versions": [], "description": "d"}],
}
SKIPPED = {"name": "ghostpkg", "skip_reason": "Dependency not found on PyPI"}


def _run_step(tmp_path: Path, mode: str, exit_code: int = 0, report: str | None = None):
    work = tmp_path / "work"
    (work / "scripts" / "ci").mkdir(parents=True)
    shutil.copy(GATE, work / "scripts" / "ci" / GATE.name)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    stub = bindir / "pip-audit"
    stub.write_text(_STUB)
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    (bindir / "python").symlink_to(sys.executable)
    if report is not None:
        (tmp_path / "report.json").write_text(report)
    env = {
        "PATH": f"{bindir}{os.pathsep}/usr/bin{os.pathsep}/bin",
        "STUB_MODE": mode,
        "STUB_EXIT": str(exit_code),
        "STUB_REPORT": str(tmp_path / "report.json"),
        "HOME": str(tmp_path),
    }
    run = _step_run("ci.yml", "dependency-scan", "Dependency vulnerability scan")
    return subprocess.run(  # nosec B603 B607 - fixed argv, stubbed producer
        ["bash", "-eo", "pipefail", "-c", run],
        cwd=work,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def _out(proc: subprocess.CompletedProcess) -> str:
    return proc.stdout + proc.stderr


# ── (d) positive control: the harness can pass ───────────────────────────────


def test_d_a_clean_report_passes(tmp_path):
    proc = _run_step(tmp_path, "report", 0, _report(CLEAN_DEP))
    assert proc.returncode == 0, _out(proc)
    assert "UNMEASURED" not in _out(proc)


def test_h_an_unfixed_advisory_does_not_block_policy_unchanged(tmp_path):
    """No published fix: the existing policy never blocked on it."""
    proc = _run_step(tmp_path, "report", 1, _report(CLEAN_DEP, UNFIXED))
    assert proc.returncode == 0, _out(proc)


# ── (e), (g) real findings still block, and say so ───────────────────────────


def test_e_a_fixable_advisory_blocks_as_vulnerabilities_not_unmeasured(tmp_path):
    proc = _run_step(tmp_path, "report", 1, _report(CLEAN_DEP, FIXABLE))
    out = _out(proc)
    assert proc.returncode != 0, out
    assert "BLOCKED" in out
    assert "GHSA-aaaa-bbbb-cccc" in out
    assert "UNMEASURED" not in out


# ── (a), (b), (c), (f), (g) could not measure: fail, as UNMEASURED ───────────


@pytest.mark.parametrize(
    ("label", "mode", "exit_code", "report"),
    [
        ("a_no_report_file", "none", 0, None),
        ("a_no_report_file_tool_crashed", "none", 1, None),
        ("b_empty_file", "empty", 0, None),
        ("c_invalid_json", "garbled", 0, None),
        ("f_crash_exit_with_a_clean_looking_report", "report", 2, _report(CLEAN_DEP)),
        ("f_command_not_found_exit", "report", 127, _report(CLEAN_DEP)),
        ("g_a_dependency_was_skipped", "report", 0, _report(CLEAN_DEP, SKIPPED)),
        ("i_no_dependencies_measured", "report", 0, _report()),
    ],
)
def test_unmeasured_audit_fails_and_says_unmeasured(tmp_path, label, mode, exit_code, report):
    proc = _run_step(tmp_path, mode, exit_code, report)
    out = _out(proc)
    assert proc.returncode != 0, f"{label}: an unmeasured audit passed.\n{out}"
    assert "UNMEASURED" in out, f"{label}: failure is not labelled UNMEASURED.\n{out}"
    assert "BLOCKED" not in out, f"{label}: unmeasured was reported as findings.\n{out}"


# ── the workflow text itself: no swallowing wrapper can come back ────────────


def test_the_step_calls_the_validator_and_swallows_nothing():
    run = _step_run("ci.yml", "dependency-scan", "Dependency vulnerability scan")
    assert "scripts/ci/gate_dependency_audit_report.py" in run
    assert "--kind pypi" in run
    assert re.search(r"--audit-exit-code\s+\"?\$\{?audit_exit", run), run
    assert "|| true" not in run
    assert "sys.exit(0)" not in run


def test_no_workflow_run_block_turns_an_exception_into_success():
    """`except ...: sys.exit(0)` / `exit 0` in a run block is the F-shape itself."""
    offenders = []
    pattern = re.compile(r"except[^\n]*:\s*\n?\s*(?:#[^\n]*\n\s*)?sys\.exit\(0\)")
    for path in sorted(WORKFLOWS.glob("*.yml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for job_name, job in (data.get("jobs") or {}).items():
            for step in job.get("steps") or []:
                run = step.get("run")
                if isinstance(run, str) and pattern.search(run):
                    offenders.append(f"{path.name}:{job_name}:{step.get('name')}")
    assert not offenders, offenders
