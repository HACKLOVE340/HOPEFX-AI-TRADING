from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

from api.superadmin import broker_management


def test_broker_health_does_not_infer_connectivity_or_metrics_from_config(monkeypatch):
    monkeypatch.setattr(broker_management, "_get_broker_health_from_app", lambda: [])
    monkeypatch.setenv("BROKER_TYPE", "paper")
    monkeypatch.setattr("cache.redis_client.get_sync_redis_client", lambda: None)

    session = MagicMock()
    session.query.return_value.filter.return_value.count.return_value = 0
    monkeypatch.setattr("database.connection.SessionLocal", lambda: session)

    result = asyncio.run(broker_management.get_broker_health(user=None))

    broker = result["brokers"][0]
    assert broker["status"] == "unknown"
    assert broker["latency_ms"] is None
    assert broker["fill_rate_pct"] is None
    assert broker["slippage_avg_pips"] is None
    assert broker["uptime_pct"] is None
    assert broker["last_heartbeat"] is None
    assert broker["orders_today"] == 0


def test_tca_keeps_unresolved_orders_and_unmeasured_metrics_unknown(monkeypatch):
    pending_order = SimpleNamespace(
        broker=None,
        is_filled=False,
        is_cancelled=False,
        rejection_reason=None,
        status="pending",
        submitted_at=None,
        filled_at=None,
    )
    session = MagicMock()
    query = session.query.return_value
    query.filter.return_value = query
    query.all.return_value = [pending_order]
    monkeypatch.setattr("database.connection.SessionLocal", lambda: session)

    result = asyncio.run(broker_management.get_tca_metrics(user=None))

    metric = result["metrics"][0]
    assert metric["broker_id"] == "unknown"
    assert metric["total_orders"] == 1
    assert metric["avg_slippage_pips"] is None
    assert metric["fill_rate_pct"] is None
    assert metric["rejection_rate_pct"] is None
    assert metric["avg_execution_ms"] is None
