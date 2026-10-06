# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


def test_ws_account_message_uses_broker_call_boundary(monkeypatch):
    import api.ws_live as ws

    calls = []

    class Broker:
        initial_balance = 10000.0

        async def get_account_info(self):
            return SimpleNamespace(
                balance=10000.0,
                equity=10025.0,
                margin_used=0.0,
                unrealized_pnl=25.0,
            )

        def get_closed_trades(self):
            return []

        async def get_positions(self):
            return []

    async def fake_call(method, *args, **kwargs):
        calls.append(method.__name__)
        result = method(*args, **kwargs)
        if hasattr(result, "__await__"):
            result = await result
        return result

    monkeypatch.setattr("execution.broker_call.call_broker", fake_call)

    msg = asyncio.run(ws._build_account_message(Broker()))
    assert msg is not None
    assert calls == ["get_account_info", "get_closed_trades", "get_positions"]
