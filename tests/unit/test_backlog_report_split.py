"""The backlog report must not count a missing third-party package as a capability defect.

A missing dependency in one environment is unmeasured there (AGENTS.md rule 2). A
missing repository module, or any other failure, stays a finding.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import scripts.backlog_report as backlog

pytestmark = pytest.mark.unit


def _d(detail):
    return SimpleNamespace(id="x", detail=detail)


def test_a_missing_third_party_package_is_unmeasured_not_a_finding():
    unmeasured, findings = backlog._split_discrepancies(
        [_d("cannot import api.auth: ModuleNotFoundError: No module named 'fastapi'")]
    )
    assert len(unmeasured) == 1 and findings == []


def test_a_missing_repository_package_is_a_finding():
    # `ai` is a directory of this repository, so its absence is a real defect.
    unmeasured, findings = backlog._split_discrepancies(
        [_d("cannot import ai.gone: ModuleNotFoundError: No module named 'ai.gone'")]
    )
    assert unmeasured == [] and len(findings) == 1


def test_any_other_failure_is_a_finding():
    unmeasured, findings = backlog._split_discrepancies([_d("cannot import risk.manager: SyntaxError: invalid syntax")])
    assert unmeasured == [] and len(findings) == 1


def test_a_missing_attribute_is_a_finding():
    unmeasured, findings = backlog._split_discrepancies([_d("ai.x has no attribute Y")])
    assert unmeasured == [] and len(findings) == 1
