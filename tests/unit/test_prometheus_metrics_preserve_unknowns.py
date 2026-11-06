from __future__ import annotations

import importlib
from types import SimpleNamespace
from unittest.mock import Mock


def test_missing_broker_and_risk_state_are_not_exported_as_healthy_or_zero(monkeypatch):
    import prometheus_monitoring
    from invariants import enforcement

    gauges: dict[str, Mock] = {}
    monkeypatch.setattr(prometheus_monitoring, "_PROM_AVAILABLE", True)
    monkeypatch.setattr(
        prometheus_monitoring,
        "_get_or_create_gauge",
        lambda name, _description: gauges.setdefault(name, Mock()),
    )
    monkeypatch.setattr(enforcement, "status", lambda: {})

    app_module = importlib.import_module("app")
    monkeypatch.setattr(app_module.kill_switch, "is_active", lambda: False)
    app_state_module = importlib.import_module("core.app_state")
    monkeypatch.setattr(
        app_state_module,
        "app_state",
        SimpleNamespace(
            broker=SimpleNamespace(),
            risk_manager=SimpleNamespace(config=SimpleNamespace()),
        ),
    )

    prometheus_monitoring._sync_trading_gauges()

    for name in (
        "hopefx_broker_connected",
        "hopefx_current_drawdown_pct",
        "hopefx_max_drawdown_pct",
        "hopefx_daily_loss_pct",
        "hopefx_daily_loss_limit_pct",
    ):
        gauges[name].set.assert_not_called()
    assert "hopefx_invariant_mode" not in gauges
    assert "hopefx_invariant_engine_healthy" not in gauges
