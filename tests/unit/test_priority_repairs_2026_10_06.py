# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)

from __future__ import annotations

import asyncio
import time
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
    # Recent, hourly-spaced bars. Epoch-zero timestamps read as stale market data
    # and the brain defers, which is correct behaviour and not what this test checks.
    end = time.time()
    return [
        SimpleNamespace(
            timestamp=end - (n - 1 - i) * 3600.0,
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
    # generate_signals only hands the market data to analyze_joint when at least
    # one strategy is registered, so register a placeholder that never signals.
    placeholder = MagicMock()
    placeholder.config.name = "bridge_probe"
    # The brain re-keys a real ComponentWeight from the ledger, so the ledger must
    # return one rather than a mock.
    from ml.component_skill import ComponentWeight

    brain.skill_ledger.weight_for.side_effect = lambda strategy: ComponentWeight(
        name="bridge_probe", weight=1.0, passed=True, reason="test placeholder"
    )
    brain.register_strategy(placeholder)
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


from strategies.strategy_execution_boundary import ExecutionScope


class _GeneratedPaperStrategy:
    input_contract = "candles_history"

    def __init__(self):
        from strategies.base import StrategyStatus

        self.config = StrategyConfig(name="GeneratedPaper", symbol="XAUUSD", timeframe="1h")
        self.status = StrategyStatus.IDLE
        self.seen = None

    def start(self):
        from strategies.base import StrategyStatus

        self.status = StrategyStatus.RUNNING

    def pause(self):
        from strategies.base import StrategyStatus

        self.status = StrategyStatus.PAUSED

    def analyze(self, data):
        self.seen = data
        return {"price": float(data["candles"][-1]["close"])}

    def generate_signal(self, analysis):
        from datetime import datetime, timezone
        from strategies.base import Signal, SignalType

        return Signal(
            signal_type=SignalType.BUY,
            symbol="XAUUSD",
            price=analysis["price"],
            timestamp=datetime.now(timezone.utc),
            confidence=0.8,
        )


def _dynamic_version(instance=None):
    from strategies.dynamic_registry import StrategyState, StrategyVersion

    return StrategyVersion(
        version_id="v-paper",
        name="GeneratedPaper",
        source_code="# test",
        source_hash="deadbeef",
        symbol="XAUUSD",
        timeframe="1h",
        author_id="tester",
        state=StrategyState.VALIDATED,
        instance=instance or _GeneratedPaperStrategy(),
    )


def test_dry_run_only_strategy_is_refused_at_live_scope():
    import pytest
    from strategies.dynamic_registry import DynamicStrategyRegistry

    registry = DynamicStrategyRegistry()
    version = _dynamic_version()
    registry._versions[version.version_id] = version
    with pytest.raises(ValueError, match="LIVE_APPROVAL_REQUIRED"):
        asyncio.run(registry.activate_strategy(version.version_id, scope=ExecutionScope.LIVE))
    assert registry.get_active_strategies() == {}


def test_active_generated_strategy_reaches_paper_signal_execution_path(monkeypatch):
    import strategies.dynamic_registry as dynamic
    from strategies.dynamic_registry import DynamicStrategyRegistry

    monkeypatch.setenv("BROKER_TYPE", "paper")
    registry = DynamicStrategyRegistry()
    monkeypatch.setattr(dynamic, "_registry", registry)
    strategy = _GeneratedPaperStrategy()
    version = _dynamic_version(strategy)
    registry._versions[version.version_id] = version
    asyncio.run(registry.activate_strategy(version.version_id, scope=ExecutionScope.PAPER))
    price_engine = SimpleNamespace(get_ohlcv=lambda *a, **k: _bars(40), get_last_price=lambda *a, **k: None)
    out = asyncio.run(StrategyBrain().generate_signals({"XAUUSD": "ranging"}, price_engine))
    assert len(out) == 1
    assert out[0]["strategy"] == "dynamic::GeneratedPaper"
    assert out[0]["paper_experiment"] is True
    assert strategy.seen and len(strategy.seen["candles"]) == 40


def test_paper_generated_signal_never_leaks_to_live_broker(monkeypatch):
    import strategies.dynamic_registry as dynamic
    from strategies.dynamic_registry import DynamicStrategyRegistry, StrategyState

    monkeypatch.setenv("BROKER_TYPE", "oanda")
    registry = DynamicStrategyRegistry()
    monkeypatch.setattr(dynamic, "_registry", registry)
    strategy = _GeneratedPaperStrategy()
    strategy.start()
    version = _dynamic_version(strategy)
    version.state = StrategyState.ACTIVE
    version.activation_scope = ExecutionScope.PAPER
    registry._active[version.name] = version
    price_engine = SimpleNamespace(get_ohlcv=lambda *a, **k: _bars(40), get_last_price=lambda *a, **k: None)
    assert asyncio.run(StrategyBrain().generate_signals({"XAUUSD": "ranging"}, price_engine)) == []
