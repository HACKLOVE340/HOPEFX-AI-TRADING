"""Missing outcomes or strategy labels must not manufacture model P&L samples."""

from types import SimpleNamespace

import pytest

from execution.engine import ExecutionEngine
from ml.sharpe_circuit_breaker import SharpeCircuitBreaker


class PrivateRedis:
    """Keep only persistence external; exercise the real circuit windows."""

    def setex(self, *args):
        return True


@pytest.fixture
def breaker(monkeypatch):
    monkeypatch.setenv("SHARPE_CB_RESTORE", "false")
    cb = SharpeCircuitBreaker(redis_client=PrivateRedis())
    monkeypatch.setattr("ml.sharpe_circuit_breaker.get_sharpe_cb", lambda: cb)
    return cb


@pytest.mark.parametrize(
    "outcome",
    [
        {},
        {"realised_pnl": None},
        {"realised_pnl": float("nan")},
        {"realised_pnl": float("inf")},
        {"realised_pnl": "bad"},
        {"realised_pnl": True},
    ],
)
def test_unmeasured_or_invalid_outcome_does_not_create_model_evidence(breaker, outcome):
    request = SimpleNamespace(metadata={"model_version": "model-v1"}, strategy_id="strategy")
    ExecutionEngine._update_sharpe_circuit_breaker(None, request, SimpleNamespace(metadata=outcome))
    assert breaker.get_status() == {}


def test_strategy_name_is_not_model_provenance(breaker):
    request = SimpleNamespace(metadata={}, strategy_id="strategy")
    ExecutionEngine._update_sharpe_circuit_breaker(
        None, request, SimpleNamespace(metadata={"realised_pnl": -25.0})
    )
    assert breaker.get_status() == {}


@pytest.mark.parametrize("pnl", [-25.0, 0.0, 42.5])
def test_explicit_measured_outcome_preserves_real_zero_and_losses(breaker, pnl):
    request = SimpleNamespace(metadata={"model_version": "model-v1"}, strategy_id="strategy")
    ExecutionEngine._update_sharpe_circuit_breaker(
        None, request, SimpleNamespace(metadata={"realised_pnl": pnl})
    )
    state = breaker._states["model-v1"]
    assert state.total_trades == 1
    assert list(state.pnl_window) == [pnl]
