"""Unit tests for ml/sharpe_uncertainty.py (Lo 2002 Sharpe standard error)."""

from __future__ import annotations

import math

import pytest

from ml import sharpe_uncertainty as su

pytestmark = pytest.mark.unit


def test_standard_error_matches_lo_formula() -> None:
    assert su.sharpe_standard_error(2.0, 100) == pytest.approx(math.sqrt((1 + 0.5 * 4.0) / 100))


@pytest.mark.parametrize("n", [0, -1, -100])
def test_non_positive_trade_count_is_maximal_uncertainty(n: int) -> None:
    assert su.sharpe_standard_error(1.0, n) == math.inf


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_non_finite_sharpe_is_maximal_uncertainty(bad: float) -> None:
    assert su.sharpe_standard_error(bad, 50) == math.inf


def test_more_trades_never_increases_uncertainty() -> None:
    assert su.sharpe_standard_error(1.5, 400) < su.sharpe_standard_error(1.5, 100)


def test_required_n_reproduces_the_register_figure() -> None:
    # The correction register quotes n >= 515 for SE <= 0.10 at Sharpe 2.88.
    assert su.required_n_for(2.88) == 515


def test_required_n_actually_meets_the_requirement() -> None:
    n = su.required_n_for(1.2)
    assert su.sharpe_standard_error(1.2, n) <= su.REQUIRED_SHARPE_SE
    assert su.sharpe_standard_error(1.2, n - 1) > su.REQUIRED_SHARPE_SE


def test_required_n_rejects_non_positive_threshold() -> None:
    with pytest.raises(ValueError, match="required_se"):
        su.required_n_for(1.0, required_se=0.0)
    with pytest.raises(ValueError, match="required_se"):
        su.required_n_for(1.0, required_se=-0.1)


@pytest.mark.parametrize("bad", [math.nan, math.inf])
def test_required_n_rejects_non_finite_sharpe(bad: float) -> None:
    with pytest.raises(ValueError, match="finite"):
        su.required_n_for(bad)


def test_meets_gate_passes_with_enough_trades() -> None:
    ok, why = su.meets_gate(1.0, 10_000)
    assert ok is True
    assert "meets" in why


def test_meets_gate_refuses_and_states_trades_needed() -> None:
    ok, why = su.meets_gate(2.88, 82)
    assert ok is False
    assert "515 trades are needed" in why
    assert "n=82" in why


def test_meets_gate_refuses_zero_trades() -> None:
    ok, why = su.meets_gate(1.0, 0)
    assert ok is False
    assert "exceeds" in why
