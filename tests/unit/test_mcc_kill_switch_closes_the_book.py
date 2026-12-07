# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The MCC kill switch must close every open position, sync broker or async.

`MasterControlCore.trigger_kill_switch` deactivates the strategies and then
closes the book through the broker manager. Three shapes reach it: a sync
`get_positions`, an async one called from inside a running event loop (the
close is scheduled through `core.task_handles.spawn` so it is not collected
mid-flight), and an async one called with no loop running (resolved with
`asyncio.run`). A position whose close raises must not stop the others, and a
position with no symbol cannot be closed and is skipped. Each case below is
the whole path through the real method with only the broker manager faked.
"""

from __future__ import annotations

import asyncio
import types

import pytest

from core.mcc.master_control import MasterControlCore

pytestmark = pytest.mark.unit


def _pos(symbol):
    return types.SimpleNamespace(symbol=symbol)


class _SyncBroker:
    def __init__(self, positions, fail=()):
        self.positions = positions
        self.fail = set(fail)
        self.closed: list[str] = []

    def get_positions(self):
        return self.positions

    def close_position(self, symbol):
        if symbol in self.fail:
            raise RuntimeError(f"venue refused {symbol}")
        self.closed.append(symbol)
        return True


class _AsyncBroker(_SyncBroker):
    async def get_positions(self):  # type: ignore[override]
        return self.positions

    async def close_position(self, symbol):  # type: ignore[override]
        return _SyncBroker.close_position(self, symbol)


@pytest.fixture
def mcc():
    return MasterControlCore()


def _use(monkeypatch, broker):
    import core.startup_factories as factories

    monkeypatch.setattr(factories, "get_broker_manager", lambda: broker)


def test_a_sync_broker_has_every_position_closed(mcc, monkeypatch):
    broker = _SyncBroker([_pos("XAUUSD"), _pos(None), _pos("EURUSD")], fail={"EURUSD"})
    broker.positions.append(_pos("GBPUSD"))
    _use(monkeypatch, broker)

    mcc.trigger_kill_switch("test")

    assert mcc.kill_switch_triggered is True
    # EURUSD's refusal did not stop GBPUSD; the symbol-less row was skipped.
    assert broker.closed == ["XAUUSD", "GBPUSD"]


def test_an_async_broker_with_no_running_loop_is_resolved_and_closed(mcc, monkeypatch):
    broker = _SyncBroker([_pos("XAUUSD"), _pos("EURUSD")])

    async def _positions():
        return broker.positions

    broker.get_positions = _positions  # type: ignore[method-assign]
    _use(monkeypatch, broker)

    mcc.trigger_kill_switch("test")

    assert broker.closed == ["XAUUSD", "EURUSD"]


def test_an_async_close_from_a_sync_context_is_run_to_completion(mcc, monkeypatch):
    broker = _AsyncBroker([_pos("XAUUSD")])
    broker.get_positions = lambda: broker.positions  # type: ignore[method-assign]
    _use(monkeypatch, broker)

    mcc.trigger_kill_switch("test")

    assert broker.closed == ["XAUUSD"]


def test_inside_a_running_loop_the_close_is_scheduled_and_completes(mcc, monkeypatch):
    broker = _AsyncBroker([_pos("XAUUSD"), _pos(""), _pos("EURUSD"), _pos("USDJPY")], fail={"EURUSD"})
    _use(monkeypatch, broker)

    async def _drive():
        mcc.trigger_kill_switch("test")
        # The close is a scheduled task, not finished yet: let it run.
        for _ in range(20):
            await asyncio.sleep(0)
            if len(broker.closed) == 2:
                break

    asyncio.run(_drive())

    assert broker.closed == ["XAUUSD", "USDJPY"]


def test_a_failed_positions_read_inside_the_loop_is_logged_not_raised(mcc, monkeypatch, caplog):
    broker = _AsyncBroker([])

    async def _broken():
        raise ConnectionError("broker down")

    broker.get_positions = _broken  # type: ignore[method-assign]
    _use(monkeypatch, broker)

    async def _drive():
        mcc.trigger_kill_switch("test")
        for _ in range(10):
            await asyncio.sleep(0)

    with caplog.at_level("ERROR"):
        asyncio.run(_drive())

    assert broker.closed == []
    assert "_async_close_all_via_mgr failed" in caplog.text


def test_no_broker_manager_still_marks_the_switch(mcc, monkeypatch):
    _use(monkeypatch, None)
    mcc.trigger_kill_switch("test")
    assert mcc.kill_switch_triggered is True


def test_an_async_close_inside_the_sync_helper_refuses_rather_than_dropping(mcc, caplog):
    """From inside a running loop the sync helper cannot drive an async close; it must say so."""
    broker = _AsyncBroker([])

    async def _drive():
        with caplog.at_level("ERROR"):
            mcc._sync_close_positions(broker, [_pos("XAUUSD")])

    asyncio.run(_drive())
    assert broker.closed == []
    assert "failed to close position for XAUUSD" in caplog.text


class TestTheOptionalSettingsEntry:
    def test_valid_settings_are_applied(self):
        core = MasterControlCore()
        core.config_manager = types.SimpleNamespace(
            settings=types.SimpleNamespace(mcc={"max_strategies": 3, "max_drawdown": 0.07})
        )
        core._load_mcc_config()
        assert core.config.max_strategies_active == 3
        assert core.config.emergency_drawdown_pct == pytest.approx(0.07)

    def test_invalid_settings_leave_the_defaults(self):
        core = MasterControlCore()
        before_max = core.config.max_strategies_active
        before_dd = core.config.emergency_drawdown_pct
        core.config_manager = types.SimpleNamespace(
            settings=types.SimpleNamespace(mcc={"max_strategies": 0, "max_drawdown": "not-a-number"})
        )
        core._load_mcc_config()
        assert core.config.max_strategies_active == before_max
        assert core.config.emergency_drawdown_pct == before_dd

    def test_a_non_mapping_entry_is_ignored(self):
        core = MasterControlCore()
        before = core.config.max_strategies_active
        core.config_manager = types.SimpleNamespace(settings=types.SimpleNamespace(mcc="nonsense"))
        core._load_mcc_config()
        assert core.config.max_strategies_active == before
