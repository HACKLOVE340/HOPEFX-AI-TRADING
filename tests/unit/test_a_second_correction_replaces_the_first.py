# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A metrics caveat must not accumulate stale claims.

`record_verified_trade_evidence` APPENDED a "Sharpe corrected" paragraph on every
call and hardcoded the first correction's narrative ("the recorded 1.52 came from
the leakage-contaminated window"). Once there were two corrections — first a
Sharpe fix, then a horizon repair — the caveat carried both paragraphs: the older
one naming a figure no longer current, and neither an accurate account of the
second. It read as diligence.

Tests run against a COPY of the registry, so the shipped file is never mutated by
a test run.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "ml" / "saved_models" / "registry.json"
LEDGER = ROOT / "ml" / "saved_models" / "trade_evidence.json"


@pytest.fixture
def registry(tmp_path):
    """A copy of the real registry, so corrections happen on a throwaway."""
    saved = tmp_path / "saved_models"
    saved.mkdir()
    for name in ("registry.json", "trade_evidence.json"):
        shutil.copy2(ROOT / "ml" / "saved_models" / name, saved / name)

    from ml.model_registry import ModelRegistry

    return ModelRegistry(saved / "registry.json"), saved / "trade_evidence.json"


def test_a_second_correction_replaces_rather_than_appends(registry):
    reg, ledger = registry
    name = "xgb_horizon5_v3"

    reg.record_verified_trade_evidence(
        name, str(ledger), superseded_by="first correction", reason="reason one"
    )
    second = reg.record_verified_trade_evidence(
        name, str(ledger), superseded_by="second correction", reason="reason two"
    )

    caveat = second["metrics_caveat"]
    assert caveat.count("Sharpe correction:") == 1, caveat
    assert "second correction" in caveat
    assert "first correction" not in caveat


def test_the_correction_names_the_callers_reason_not_a_hardcoded_one(registry):
    reg, ledger = registry
    entry = reg.record_verified_trade_evidence(
        "xgb_horizon5_v3",
        str(ledger),
        superseded_by="a horizon repair",
        reason="measured at the wrong horizon",
    )
    assert "a horizon repair" in entry["metrics_caveat"]

    # The CORRECTION paragraph must describe this correction. The base caveat
    # legitimately still explains the original 1.52 -> clean-figure move — that
    # is the model's history, not a claim about this repair — so the assertion is
    # scoped to the paragraph after the marker rather than the whole string.
    correction = entry["metrics_caveat"].split("Sharpe correction:")[1]
    assert "a horizon repair" in correction
    assert "leakage-contaminated window" not in correction


def test_the_superseded_figure_is_preserved_not_deleted(registry):
    reg, ledger = registry
    before = json.loads(SOURCE.read_text())["versions"]["xgb_horizon5_v3"]["sharpe"]
    entry = reg.record_verified_trade_evidence(
        "xgb_horizon5_v3", str(ledger), superseded_by="test", reason="test"
    )
    assert entry["superseded_metrics"]["sharpe"] == before
    assert entry["sha256"] == json.loads(SOURCE.read_text())["versions"]["xgb_horizon5_v3"]["sha256"]


def test_the_shipped_registry_has_exactly_one_correction_paragraph():
    """The real file. It was written while the appending bug was live."""
    caveat = json.loads(SOURCE.read_text())["versions"]["xgb_horizon5_v3"]["metrics_caveat"]
    assert caveat.count("Sharpe correction:") == 1, (
        "the shipped caveat carries more than one correction paragraph; the "
        "appending defect has been reintroduced"
    )
