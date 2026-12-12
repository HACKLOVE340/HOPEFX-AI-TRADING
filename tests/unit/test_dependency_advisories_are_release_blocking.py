from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from scripts.ci.gate_chroma_embedded_only import scan

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
BLOCKED_TRIVY_IDS = {
    "CVE-2026-45829",
    "CVE-2026-45833",
    "CVE-2026-45830",
    "CVE-2026-45831",
    "CVE-2024-23342",
}
BLOCKED_PYSEC_IDS = {
    "PYSEC-2026-311",
    "PYSEC-2026-3813",
    "PYSEC-2026-3814",
    "PYSEC-2026-3815",
    "PYSEC-2026-1325",
}


def test_owner_block_release_disposition_is_not_suppressed_in_trivy() -> None:
    ignore = yaml.safe_load((ROOT / ".trivyignore.yaml").read_text(encoding="utf-8"))
    ignored_ids = {item["id"] for item in ignore.get("vulnerabilities", [])}
    assert BLOCKED_TRIVY_IDS.isdisjoint(ignored_ids)


def test_each_blocked_advisory_has_explicit_no_acceptance_disposition() -> None:
    review = (ROOT / "docs/assurance/DEPENDENCY_ADVISORY_REVIEW.md").read_text(encoding="utf-8")
    for advisory in BLOCKED_PYSEC_IDS:
        row = next(line for line in review.splitlines() if advisory in line and line.lstrip().startswith("|"))
        assert "BLOCK RELEASE — NO RISK ACCEPTANCE" in row


def test_ci_trivy_scan_fails_on_unignored_findings() -> None:
    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "--exit-code 1" in workflow
    assert "--ignorefile .trivyignore.yaml" in workflow


def test_embedded_chroma_gate_still_enforces_its_local_only_constraint() -> None:
    violations, scanned_files = scan(ROOT)
    assert not violations
    assert scanned_files > 0
