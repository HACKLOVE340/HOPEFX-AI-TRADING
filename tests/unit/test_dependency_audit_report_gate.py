"""An unavailable/error audit must not become a green empty vulnerability list."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import pytest

from scripts.ci.gate_dependency_audit_report import InvalidReport, assess

ROOT = Path(__file__).resolve().parents[2]


def npm_report():
    return {
        "vulnerabilities": {},
        "metadata": {
            "dependencies": {"total": 20},
            "vulnerabilities": {
                "info": 0,
                "low": 0,
                "moderate": 0,
                "high": 0,
                "critical": 0,
                "total": 0,
            },
        },
    }


def test_an_explicit_clean_registry_audit_is_accepted():
    assert assess(npm_report(), "npm", 0) == ([], [])
    bad = npm_report()
    bad["error"] = {}
    with pytest.raises(InvalidReport):
        assess(bad, "npm", 0)


@pytest.mark.parametrize("bad", [None, {}, {"error": {"code": "ECONNRESET"}}, {"vulnerabilities": {}}])
def test_missing_or_service_error_npm_evidence_is_not_zero(bad):
    with pytest.raises(InvalidReport):
        assess(bad, "npm", 0)


def test_a_failed_audit_process_is_not_a_clean_report():
    with pytest.raises(InvalidReport):
        assess(npm_report(), "npm", 127)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: r["metadata"]["dependencies"].update(total=0),
        lambda r: r["metadata"]["vulnerabilities"].update(high=True),
        lambda r: r["metadata"]["vulnerabilities"].update(total=2),
        lambda r: r["vulnerabilities"].update(x={"severity": "high", "fixAvailable": True}),
    ],
)
def test_unmeasured_or_inconsistent_npm_counts_are_refused(mutate):
    report = deepcopy(npm_report())
    mutate(report)
    with pytest.raises(InvalidReport):
        assess(report, "npm", 0)


@pytest.mark.parametrize("fix,blocked", [(True, True), ({"name": "example", "version": "2.0.0"}, True), (False, False)])
def test_the_existing_published_fix_policy_remains_explicit(fix, blocked):
    report = npm_report()
    report["vulnerabilities"]["example"] = {"severity": "high", "fixAvailable": fix}
    report["metadata"]["vulnerabilities"].update(total=1, high=1)
    stopped, remaining = assess(report, "npm", 1)
    assert bool(stopped) is blocked
    assert bool(remaining) is not blocked, "unfixed findings must remain visible, not disappear"


@pytest.mark.parametrize(
    "bad", [{}, {"dependencies": []}, {"dependencies": [{"name": "native", "skip_reason": "not found"}]}]
)
def test_unreadable_python_reports_are_not_zero(bad):
    with pytest.raises(InvalidReport):
        assess(bad, "pypi", 0)


def test_python_findings_with_and_without_fixes_are_both_retained():
    report = {
        "dependencies": [
            {
                "name": "pkg",
                "version": "1.0",
                "vulns": [
                    {"id": "CVE-fixable", "fix_versions": ["2.0"]},
                    {"id": "CVE-unfixed", "fix_versions": []},
                ],
            }
        ]
    }
    blocked, remaining = assess(report, "pypi", 1)
    assert blocked == ["pkg@1.0: CVE-fixable"]
    assert remaining == ["pkg@1.0: CVE-unfixed"]


def test_the_cli_returns_nonzero_for_an_injected_service_error(tmp_path):
    report = tmp_path / "error.json"
    report.write_text(json.dumps({"error": {"code": "EAUDIT"}}))
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/ci/gate_dependency_audit_report.py"),
            str(report),
            "--kind",
            "npm",
            "--audit-exit-code",
            "1",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "UNMEASURED" in result.stdout


def test_ci_calls_the_report_gate_and_actual_private_patch_tests():
    import yaml

    workflow = yaml.safe_load((ROOT / ".github/workflows/security-scan.yml").read_text())
    npm_steps = workflow["jobs"]["npm-audit"]["steps"]
    assert any("gate_dependency_audit_report.py" in s.get("run", "") for s in npm_steps)
    assert any("npm run security:patches" in s.get("run", "") and "frontend" in str(s.get("if", "")) for s in npm_steps)
    assert any(
        any(line.strip() == "npm run security:patches" for line in step.get("run", "").splitlines())
        and "matrix.workspace == 'frontend'" in str(step.get("if", ""))
        for step in npm_steps
    )
    assert "security:patches" in json.loads((ROOT / "frontend/package.json").read_text())["scripts"]


def test_duplicate_python_advisory_ids_keep_the_fix_and_do_not_inflate_counts():
    report = {
        "dependencies": [
            {
                "name": "pkg",
                "version": "1.0",
                "vulns": [
                    {"id": "same-advisory", "fix_versions": []},
                    {"id": "same-advisory", "fix_versions": ["2.0"]},
                ],
            }
        ]
    }
    blocked, remaining = assess(report, "pypi", 1)
    assert blocked == ["pkg@1.0: same-advisory"]
    assert remaining == []
