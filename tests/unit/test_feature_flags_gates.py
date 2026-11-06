# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The promotion gates in config/feature_flags.py, each on both sides.

These gate the move from paper to anomaly weighting, online learning and the
deep ensemble. A gate that passes when it should refuse is the failure to
catch, so every gate is tested for its refusals as well as its pass.

Covered here because the per-module coverage gate for config/feature_flags.py
measured 63% (MASTER_OUTSTANDING, 2026-10-24) and the functions below had no
test that reached them.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from config.feature_flags import (
    check_phase2_gate,
    check_phase3_gate,
    check_phase4_gate,
    check_sharpe_gate,
)

pytestmark = pytest.mark.unit


def _days_ago(days: float) -> str:
    return (datetime.now(UTC) - timedelta(days=days)).isoformat()


@pytest.fixture(autouse=True)
def _clean_paper_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "PAPER_RUN_START_UTC",
        "OANDA_PAPER_RUN_START_UTC",
        "PAPER_FILL_COUNT",
        "OANDA_PAPER_FILL_COUNT",
    ):
        monkeypatch.delenv(name, raising=False)


# ── Phase 2: 30 days of paper history ──────────────────────────────────────


def test_phase2_refuses_when_no_start_is_recorded() -> None:
    passed, reason = check_phase2_gate()
    assert passed is False
    assert "PAPER_RUN_START_UTC not set" in reason


def test_phase2_refuses_inside_thirty_days(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAPER_RUN_START_UTC", _days_ago(10))
    passed, reason = check_phase2_gate()
    assert passed is False
    assert "need 30" in reason


def test_phase2_passes_after_thirty_days(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAPER_RUN_START_UTC", _days_ago(45))
    passed, reason = check_phase2_gate()
    assert passed is True
    assert "passed" in reason


def test_phase2_reads_the_legacy_oanda_name_as_a_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OANDA_PAPER_RUN_START_UTC", _days_ago(45))
    assert check_phase2_gate()[0] is True


def test_phase2_treats_a_naive_timestamp_as_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    naive = (datetime.now(UTC) - timedelta(days=45)).replace(tzinfo=None).isoformat()
    monkeypatch.setenv("PAPER_RUN_START_UTC", naive)
    assert check_phase2_gate()[0] is True


def test_phase2_reports_an_unparseable_start_rather_than_passing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAPER_RUN_START_UTC", "last tuesday")
    passed, reason = check_phase2_gate()
    assert passed is False
    assert "parse error" in reason


# ── Phase 3: 90 days AND 500 fills ─────────────────────────────────────────


def test_phase3_refuses_a_non_integer_fill_count(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAPER_FILL_COUNT", "many")
    passed, reason = check_phase3_gate()
    assert passed is False
    assert "not an integer" in reason


def test_phase3_refuses_below_five_hundred_fills(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAPER_FILL_COUNT", "499")
    monkeypatch.setenv("PAPER_RUN_START_UTC", _days_ago(200))
    passed, reason = check_phase3_gate()
    assert passed is False
    assert "need >= 500" in reason


def test_phase3_refuses_without_a_start_even_with_enough_fills(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAPER_FILL_COUNT", "500")
    passed, reason = check_phase3_gate()
    assert passed is False
    assert "PAPER_RUN_START_UTC not set" in reason


def test_phase3_refuses_inside_ninety_days(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAPER_FILL_COUNT", "900")
    monkeypatch.setenv("PAPER_RUN_START_UTC", _days_ago(60))
    passed, reason = check_phase3_gate()
    assert passed is False
    assert "need 90" in reason


def test_phase3_passes_with_ninety_days_and_five_hundred_fills(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAPER_FILL_COUNT", "500")
    monkeypatch.setenv("PAPER_RUN_START_UTC", _days_ago(120))
    passed, reason = check_phase3_gate()
    assert passed is True
    assert "500 fills" in reason


def test_phase3_reports_an_unparseable_start(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAPER_FILL_COUNT", "900")
    monkeypatch.setenv("PAPER_RUN_START_UTC", "not a date")
    passed, reason = check_phase3_gate()
    assert passed is False
    assert "parse error" in reason


# ── Phase 4: OOS accuracy AND p-value, both atomically ─────────────────────


def test_phase4_passes_when_both_conditions_hold() -> None:
    passed, reason = check_phase4_gate(oos_accuracy=0.75, p_value=0.0005)
    assert passed is True
    assert "passed" in reason


def test_phase4_refuses_low_accuracy_and_says_so() -> None:
    passed, reason = check_phase4_gate(oos_accuracy=0.60, p_value=0.0005)
    assert passed is False
    assert "OOS accuracy" in reason
    assert "p-value" not in reason


def test_phase4_refuses_a_weak_p_value_and_says_so() -> None:
    passed, reason = check_phase4_gate(oos_accuracy=0.80, p_value=0.05)
    assert passed is False
    assert "p-value" in reason
    assert "OOS accuracy" not in reason


def test_phase4_reports_both_failures_together() -> None:
    passed, reason = check_phase4_gate(oos_accuracy=0.50, p_value=0.5)
    assert passed is False
    assert "OOS accuracy" in reason and "p-value" in reason and ";" in reason


# ── Phase 2 Sharpe: no more than 0.2 drop by default ───────────────────────


def test_sharpe_passes_within_the_allowed_drop() -> None:
    passed, reason = check_sharpe_gate(sharpe_before=1.5, sharpe_after=1.4)
    assert passed is True
    assert "passed" in reason


def test_sharpe_refuses_a_drop_beyond_the_allowance() -> None:
    passed, reason = check_sharpe_gate(sharpe_before=1.5, sharpe_after=1.0)
    assert passed is False
    assert "dropped" in reason and "max allowed drop" in reason


def test_sharpe_improvement_is_never_a_drop() -> None:
    assert check_sharpe_gate(sharpe_before=1.0, sharpe_after=2.0)[0] is True
