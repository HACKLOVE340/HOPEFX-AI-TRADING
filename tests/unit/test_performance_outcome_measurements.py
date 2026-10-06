"""Unmeasured outcomes cannot contaminate model recovery evidence."""

import pytest

from ml.performance_monitor import ModelPerformanceMonitor


@pytest.mark.parametrize(
    "pnl",
    [
        None,
        True,
        False,
        float("nan"),
        float("inf"),
        -float("inf"),
        "not measured",
        "12.5",
        object(),
    ],
)
def test_invalid_outcome_cannot_change_window_or_create_model(pnl):
    monitor = ModelPerformanceMonitor()
    monitor.record_trade(10.0, "measured")
    monitor.record_trade(pnl, "measured")
    monitor.record_trade(pnl, "new-model")
    assert monitor._windows["measured"].trade_count == 1
    assert "new-model" not in monitor._windows
    stats = monitor.get_stats()
    assert list(stats) == ["measured"]
    assert stats["measured"]["mean_pnl"] == 10.0
    assert stats["measured"]["total_trades"] == 1


@pytest.mark.parametrize("version", ["", "  ", True, 123, [], {}])
def test_invalid_explicit_model_identity_cannot_fall_back_to_current(version):
    monitor = ModelPerformanceMonitor()
    monitor.on_model_promoted("current", "previous")
    monitor.record_trade(20.0, version)
    stats = monitor.get_stats()
    assert list(stats) == ["current"]
    assert stats["current"]["total_trades"] == 0


def test_finite_extreme_outcomes_have_finite_mean():
    monitor = ModelPerformanceMonitor()
    monitor.record_trade(1e308, "model")
    monitor.record_trade(1e308, "model")
    assert monitor.get_stats()["model"]["mean_pnl"] == 1e308


@pytest.mark.parametrize(
    "pnl,count",
    [
        (float.fromhex("0x1.fffffffffffffp+1023"), 3),
        (-float.fromhex("0x1.fffffffffffffp+1023"), 3),
        (-float.fromhex("0x1.fffffffffffffp+1023"), 21),
        (-5e-324, 2),
    ],
)
def test_mean_preserves_finite_boundary_measurements(pnl, count):
    monitor = ModelPerformanceMonitor()
    for _ in range(count):
        monitor.record_trade(pnl, "model")
    assert monitor.get_stats()["model"]["mean_pnl"] == pnl


def test_zero_and_loss_remain_real_outcomes():
    monitor = ModelPerformanceMonitor()
    monitor.record_trade(0.0, "model")
    monitor.record_trade(-10.0, "model")
    stats = monitor.get_stats()["model"]
    assert stats["mean_pnl"] == -5.0
    assert stats["trade_count"] == 2


@pytest.mark.asyncio
async def test_invalid_observations_cannot_satisfy_evaluation_minimum(monkeypatch):
    import ml.performance_monitor as module

    monkeypatch.setattr(module, "MIN_TRADES", 2)
    monitor = ModelPerformanceMonitor()
    monitor.on_model_promoted("new", "old")
    monitor.record_trade(10.0, "old")
    monitor.record_trade(-5.0, "new")
    monitor.record_trade(float("nan"), "new")
    attempts = []

    async def recover(*args):
        attempts.append(args)

    monitor._rollback = recover  # external promotion boundary
    await monitor._evaluate()
    assert monitor.get_stats()["new"]["trade_count"] == 1
    assert attempts == []


@pytest.mark.asyncio
async def test_extreme_measured_losses_reach_recovery_evaluation(monkeypatch):
    import ml.performance_monitor as module

    monkeypatch.setattr(module, "MIN_TRADES", 21)
    monitor = ModelPerformanceMonitor()
    monitor.on_model_promoted("new", "old")
    monitor.record_trade(1.0, "old")
    loss = -float.fromhex("0x1.fffffffffffffp+1023")
    for _ in range(21):
        monitor.record_trade(loss, "new")
    attempts = []

    async def recover(current, previous, reason):
        attempts.append((current, previous))

    monitor._rollback = recover  # external promotion boundary
    await monitor._evaluate()
    assert monitor.get_stats()["new"]["mean_pnl"] == loss
    assert attempts == [("new", "old")]
