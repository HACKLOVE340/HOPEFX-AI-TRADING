# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from api.auth import TokenPayload
from strategies.base import StrategyConfig
from strategies.ma_crossover import MovingAverageCrossover
from strategies.strategy_brain import StrategyBrain


def test_ai_notifications_use_a_real_authenticated_role_floor():
    import api.ai_notifications as notifications
    from api.auth import require_role

    assert notifications._AUTHENTICATED_ROLE == "starter"
    dep = require_role(notifications._AUTHENTICATED_ROLE)
    starter = TokenPayload(sub="starter-1", role="starter")
    assert dep(starter).sub == "starter-1"


def test_startup_starts_the_same_dynamic_registry_the_api_uses(monkeypatch):
    import strategies.dynamic_registry as dynamic
    from core.startup_factories import init_dynamic_strategy_registry

    registry = dynamic.DynamicStrategyRegistry()
    monkeypatch.setattr(dynamic, "_registry", registry)
    registry.start = AsyncMock()

    state = SimpleNamespace()
    returned = asyncio.run(init_dynamic_strategy_registry(state))

    assert returned is registry
    assert state.dynamic_strategy_registry is registry
    assert dynamic.get_dynamic_registry() is registry
    registry.start.assert_awaited_once()


def _bars(n: int = 50):
    return [
        SimpleNamespace(
            timestamp=float(i),
            open=2000.0 + i,
            high=2002.0 + i,
            low=1998.0 + i,
            close=2001.0 + i,
            volume=100.0 + i,
        )
        for i in range(n)
    ]


def test_live_bridge_preserves_complete_ohlcv_history():
    brain = StrategyBrain(config={"min_strategies_required": 1}, skill_ledger=MagicMock())
    captured = {}

    def inspect_data(data):
        captured.update(data)
        return {"consensus_reached": False, "signal": None}

    brain.analyze_joint = inspect_data
    price_engine = SimpleNamespace(
        get_ohlcv=lambda *a, **k: _bars(),
        get_last_price=lambda *a, **k: None,
    )

    asyncio.run(brain.generate_signals({"XAUUSD": "ranging"}, price_engine))

    assert len(captured["bars"]) == 50
    assert captured["bars"][-1]["open"] == 2049.0
    assert captured["bars"][-1]["high"] == 2051.0
    assert captured["bars"][-1]["low"] == 2047.0
    assert captured["bars"][-1]["close"] == 2050.0
    assert captured["prices"][-1] == 2050.0


def test_moving_average_live_contract_is_one_bar_at_a_time():
    strategy = MovingAverageCrossover(
        StrategyConfig(
            name="MA",
            symbol="XAUUSD",
            timeframe="1h",
            parameters={"fast_period": 2, "slow_period": 3, "min_confidence": 0.0},
        )
    )
    strategy.start()
    brain = StrategyBrain(config={"min_strategies_required": 1}, skill_ledger=MagicMock())

    bars = [
        {"timestamp": i, "open": p, "high": p + 1, "low": p - 1, "close": p, "volume": 1.0}
        for i, p in enumerate((100.0, 101.0, 102.0))
    ]

    for i in range(1, 4):
        brain._signal_from_strategy(
            strategy,
            {"symbol": "XAUUSD", "bars": bars[:i], "price": bars[i - 1]["close"]},
        )

    assert strategy.input_contract == "bar_dict"
    assert strategy.price_history == [100.0, 101.0, 102.0]
