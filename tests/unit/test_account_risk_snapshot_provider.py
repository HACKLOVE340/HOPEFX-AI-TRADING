"""Canonical account-risk snapshot provider tests."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from api.auth import TokenPayload
from api import trading


@pytest.mark.unit
@pytest.mark.asyncio
async def test_live_account_snapshot_reads_the_resolved_broker(monkeypatch):
    class LiveBroker:
        async def get_account_info(self):
            return SimpleNamespace(
                account_id="live-001",
                balance=100_000.0,
                equity=98_000.0,
                margin_used=2_000.0,
                daily_pnl=-500.0,
            )

        async def get_positions(self):
            return [SimpleNamespace(symbol="XAUUSD"), SimpleNamespace(symbol="EURUSD")]

        def get_equity_history(self):
            return [(1, 100_000.0), (2, 99_000.0), (3, 98_000.0)]

    broker = LiveBroker()
    resolution = SimpleNamespace(broker=broker, isolated=False, reason="live single-account venue")
    monkeypatch.setattr(trading, "_resolve_account", lambda _user_id: _async_value(resolution))
    monkeypatch.setattr(trading, "_get_kill_switch", lambda: None)

    snapshot = await trading.get_account_risk_snapshot(TokenPayload(sub="operator-1", role="trader"))

    assert snapshot["available"] is True
    assert snapshot["account_id"] == "live-001"
    assert snapshot["isolated"] is False
    assert snapshot["provider"] == "LiveBroker"
    assert snapshot["balance"] == 100_000.0
    assert snapshot["equity"] == 98_000.0
    assert snapshot["daily_pnl_pct"] == pytest.approx(-0.5)
    assert snapshot["max_drawdown"] == pytest.approx(2.0)
    assert snapshot["open_positions"] == 2
    assert snapshot["open_risk_pct"] == pytest.approx(2.041)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_account_snapshot_refuses_missing_provider(monkeypatch):
    resolution = SimpleNamespace(broker=None, isolated=False, reason="live broker is not connected")
    monkeypatch.setattr(trading, "_resolve_account", lambda _user_id: _async_value(resolution))

    with pytest.raises(LookupError, match="live broker is not connected"):
        await trading.get_account_risk_snapshot(TokenPayload(sub="operator-1", role="trader"))


async def _async_value(value):
    return value
