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


# ---------------------------------------------------------------------------
# The published-fix policy must only fire on a fix that is actually a fix.
#
# `npm audit` sets `fixAvailable` for any resolve that clears the advisory,
# including one that clears it by moving a package BACKWARDS, and including
# packages that inherit an advisory from one with no patched release at all.
# Counting either as "a published fix exists, so this build is blocked" makes
# the gate unsatisfiable. These tests pin the three shapes measured on
# frontend/dashboard/mobile-app on 2026-11-14.
# ---------------------------------------------------------------------------


def _one(entry, metadata_high=1):
    """A one-entry npm report, so `assess` accepts it as complete."""
    report = npm_report()
    report["vulnerabilities"]["example"] = entry
    report["metadata"]["vulnerabilities"].update(total=metadata_high, high=metadata_high)
    return report


def test_a_downgrade_offered_as_a_fix_does_not_block():
    """`vite` 8.3.5 with range `>=6.3.0-beta.0`; npm's fix is `vite 6.2.7`.

    Two majors backwards is not a published fix, and a gate that calls it one
    cannot be satisfied by any legitimate action.
    """
    entry = {
        "name": "vite",
        "severity": "high",
        "range": ">=6.3.0-beta.0",
        "via": [{"severity": "high", "title": "picomatch ReDoS"}],
        "fixAvailable": {"name": "vite", "version": "6.2.7", "isSemVerMajor": True},
    }
    blocked, remaining = assess(_one(entry), "npm", 1)
    assert blocked == []
    assert remaining, "a downgraded finding must remain visible, not disappear"


def test_a_target_below_the_installed_version_does_not_block():
    """Rule 3, using the lock file: installed 4.1.12, npm offers 3.1.4."""
    entry = {
        "name": "vitest",
        "severity": "high",
        "range": ">=3.1.2",
        "via": [{"severity": "high", "title": "advisory"}],
        "fixAvailable": {"name": "vitest", "version": "3.1.4", "isSemVerMajor": True},
    }
    blocked, _ = assess(_one(entry), "npm", 1, {"vitest": "4.1.12"})
    assert blocked == [], "3.1.4 applied to 4.1.12 is a downgrade"


def test_a_genuine_upgrade_still_blocks():
    """The control: an installed version below the target must still block.

    Without this, every rule above could be satisfied by never blocking
    anything.
    """
    entry = {
        "name": "minimatch",
        "severity": "high",
        "range": ">=7.0.0, <11.0.1",
        "via": [{"severity": "high", "title": "advisory"}],
        "fixAvailable": {"name": "minimatch", "version": "11.0.1", "isSemVerMajor": True},
    }
    blocked, remaining = assess(_one(entry), "npm", 1, {"minimatch": "10.2.5"})
    assert len(blocked) == 1, "an upgrade to a patched release must still block"
    assert remaining == []


def test_an_unbounded_vulnerable_range_is_not_a_published_fix():
    """`picomatch` range `*` — GHSA-fc5q-39xc-vjpf has no patched release.

    `fixAvailable` describes a tree npm can build, not a release that clears the
    advisory. An advisory that covers every version has no fix by construction.
    """
    entry = {
        "name": "picomatch",
        "severity": "high",
        "range": "*",
        "via": [{"severity": "high", "title": "single-branch repeated extglobs"}],
        "fixAvailable": {"name": "vite", "version": "6.2.7", "isSemVerMajor": True},
    }
    blocked, remaining = assess(_one(entry), "npm", 1)
    assert blocked == []
    assert remaining


def test_an_inherited_unpatchable_advisory_does_not_block_the_child():
    """`fdir` is high only via `picomatch`, whose own range is `*`.

    `fixAvailable: true` there means "your ranges are not the constraint". No
    action on fdir clears an advisory with no patched release, so demanding one
    is a permanent, unactionable block.
    """
    report = npm_report()
    report["vulnerabilities"] = {
        "picomatch": {
            "name": "picomatch",
            "severity": "high",
            "range": "*",
            "via": [{"severity": "high", "title": "unpatchable"}],
            "fixAvailable": {"name": "vite", "version": "6.2.7"},
        },
        "fdir": {
            "name": "fdir",
            "severity": "high",
            "range": ">=5.2.1",
            "via": ["picomatch"],
            "fixAvailable": True,
        },
    }
    report["metadata"]["vulnerabilities"].update(total=2, high=2)
    blocked, remaining = assess(report, "npm", 1)
    assert blocked == [], "a child cannot fix an advisory its parent cannot"
    assert len(remaining) == 2


def test_a_child_is_still_blocked_when_its_parent_is_fixable():
    """The control for the rule above: inheritance is not a blanket excuse."""
    report = npm_report()
    report["vulnerabilities"] = {
        "minimatch": {
            "name": "minimatch",
            "severity": "high",
            "range": ">=7.0.0, <11.0.1",
            "via": [{"severity": "high", "title": "advisory"}],
            "fixAvailable": {"name": "minimatch", "version": "11.0.1"},
        },
        "child": {
            "name": "child",
            "severity": "high",
            "range": ">=1.0.0",
            "via": ["minimatch"],
            "fixAvailable": True,
        },
    }
    report["metadata"]["vulnerabilities"].update(total=2, high=2)
    blocked, _ = assess(report, "npm", 1, {"minimatch": "10.2.5"})
    assert len(blocked) == 2, "both the fixable parent and its child must block"


def test_a_package_with_its_own_advisory_is_judged_on_that_advisory():
    """Mixed `via` (own advisory + parent) must not inherit an excuse.

    If a package carries any advisory of its own, the parent's unpatchability
    says nothing about that one.
    """
    report = npm_report()
    report["vulnerabilities"] = {
        "picomatch": {
            "name": "picomatch",
            "severity": "high",
            "range": "*",
            "via": [{"severity": "high", "title": "unpatchable"}],
            "fixAvailable": True,
        },
        "mixed": {
            "name": "mixed",
            "severity": "high",
            "range": ">=1.0.0, <2.0.0",
            "via": [{"severity": "high", "title": "its own advisory"}, "picomatch"],
            "fixAvailable": {"name": "mixed", "version": "2.0.1"},
        },
    }
    report["metadata"]["vulnerabilities"].update(total=2, high=2)
    blocked, _ = assess(report, "npm", 1, {"mixed": "1.4.0"})
    assert any("mixed" in label for label in blocked), (
        "a package with its own advisory and a real upgrade available must block"
    )


def test_an_unreadable_lock_file_falls_back_to_report_only_rules():
    """A missing lock must not crash, and must not silently unblock things."""
    entry = {
        "name": "minimatch",
        "severity": "high",
        "range": ">=7.0.0, <11.0.1",
        "via": [{"severity": "high", "title": "advisory"}],
        "fixAvailable": {"name": "minimatch", "version": "11.0.1"},
    }
    blocked, _ = assess(_one(entry), "npm", 1, None)
    assert len(blocked) == 1, "without a lock the gate keeps its previous policy"


def test_the_python_path_ignores_npm_remediation_logic():
    """`pypi` findings have no `fixAvailable`; the new rules must not touch them."""
    report = {
        "dependencies": [
            {
                "name": "chromadb",
                "version": "1.5.9",
                "vulns": [{"id": "PYSEC-2026-311", "fix_versions": []}],
            }
        ]
    }
    blocked, remaining = assess(report, "pypi", 1, {"chromadb": "1.5.9"})
    assert blocked == []
    assert remaining == ["chromadb@1.5.9: PYSEC-2026-311"]
