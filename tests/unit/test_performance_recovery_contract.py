"""Automatic recovery cannot report success before gated promotion and serving reload."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["promotion", "reload", None])
async def test_recovery_keeps_gates_and_reports_only_verified_success(monkeypatch, failure):
    import ml.inference_engine as inference
    import ml.model_registry as models
    from ml.performance_monitor import ModelPerformanceMonitor

    promote = Mock(side_effect=RuntimeError("gate refused") if failure == "promotion" else None)
    registry = SimpleNamespace(
        promote=promote,
        _load=Mock(return_value={"versions": {"previous": {"state": "retired"}}}),
        _save=Mock(),
    )
    reload_model = Mock(return_value=failure != "reload")
    monkeypatch.setattr(models, "get_registry", lambda: registry)
    monkeypatch.setattr(inference, "get_inference_engine", lambda: SimpleNamespace(reload_model=reload_model))
    monitor = ModelPerformanceMonitor()
    monitor.on_model_promoted("current", "previous")
    alert = Mock()
    monkeypatch.setattr(monitor, "_fire_rollback_alert", alert)

    await monitor._rollback("current", "previous", "measured degradation")

    promote.assert_called_once_with("previous")
    registry._save.assert_not_called()
    if failure == "promotion":
        reload_model.assert_not_called()
    else:
        reload_model.assert_called_once_with()
    if failure is None:
        assert monitor._current_version == "previous"
        assert monitor._previous_version is None
        assert monitor._rollback_count == 1
        alert.assert_called_once_with("current", "previous", "measured degradation")
    else:
        assert monitor._current_version == "current"
        assert monitor._previous_version == "previous"
        assert monitor._rollback_count == 0
        alert.assert_not_called()
