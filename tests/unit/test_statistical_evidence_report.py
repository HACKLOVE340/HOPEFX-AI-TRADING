#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Tests for the committed statistical-evidence report artifact.

Stage 5 requires reproducible evidence rather than prose claiming completion.
The report is only evidence if its claims are pinned: if a future change makes
the gold family stop surviving correction, or lets a model appear promoted,
these tests fail and the artifact must be regenerated and re-read.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
REPORT = REPO / "artifacts" / "statistical_evidence_latest.json"


@pytest.fixture(scope="module")
def report() -> dict:
    assert REPORT.exists(), (
        "artifacts/statistical_evidence_latest.json is missing. Regenerate with "
        "`python scripts/statistical_evidence_report.py --write`."
    )
    return json.loads(REPORT.read_text(encoding="utf-8"))


def test_schema_and_required_sections(report):
    assert report["schema"] == "hopefx.statistical_evidence/1"
    for section in (
        "per_symbol_family",
        "gold_family",
        "multiple_testing_arithmetic",
        "served_model",
        "served_model_cost_analysis",
        "drift",
        "holdout",
        "headline",
    ):
        assert section in report, section


def test_the_per_symbol_family_has_no_survivors(report):
    family = report["per_symbol_family"]
    assert family["n_models"] == 18
    assert family["verdict"] == "no_edge_in_family"
    assert report["headline"]["per_symbol_survivors_after_correction"] == []


def test_the_gold_family_keeps_exactly_two_survivors(report):
    family = report["gold_family"]
    assert family["n_models"] == 4
    assert family["verdict"] == "family_significant"
    assert sorted(report["headline"]["gold_survivors_after_correction"]) == [
        "hybrid_ensemble",
        "xgb_macro",
    ]


def test_surviving_a_correction_is_not_promotion(report):
    """The single most important assertion in this file."""
    served = report["served_model"]
    assert served["promoted"] is None
    assert served.get("active_models_configured") is False


def test_the_served_cost_analysis_reports_its_test(report):
    block = report["served_model_cost_analysis"]
    if block.get("status") != "measured":
        pytest.skip(f"cost analysis unmeasured: {block.get('reason')}")
    evaluation = block["evaluation"]
    # A positive mean may never be quoted without the statistic behind it.
    assert "net_expectancy_bps" in evaluation
    assert "net_expectancy_t_stat" in evaluation
    assert "net_expectancy_p_value" in evaluation
    assert "net_expectancy_significant" in evaluation
    # Pin the machine-readable code, not the prose.
    assert evaluation["verdict_code"] in {"pass", "unproven", "loses_money", "below_breakeven"}
    assert isinstance(evaluation["verdict"], str) and evaluation["verdict"]


def test_the_report_states_that_no_untouched_holdout_result_exists(report):
    holdout = report["holdout"]
    assert holdout["status"] in {"empty", "accumulating"}
    assert "honest_position" in holdout
    if holdout["status"] == "empty":
        assert holdout["has_evidence"] is False
        assert holdout["sealed_bars"] == 0
    # The headline must never imply untouched-test-data evidence while none exists.
    if not holdout["has_evidence"]:
        assert "No untouched-test-data result exists" in report["headline"]["summary"]


def test_drift_block_is_reported_not_hidden(report):
    """`drift_block false` is a known gap; the report must keep surfacing it."""
    drift = report["drift"]
    assert "total_models" in drift
    assert drift["total_models"] > 0
