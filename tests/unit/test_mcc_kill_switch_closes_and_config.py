# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The master control loop's kill switch closes what it can and reports what it cannot.

``MasterControlCore.trigger_kill_switch`` closes every open position through the
broker manager. A broker can be sync or async, a position can lack a symbol, and
a single close can fail; one failure must not stop the others from closing, and
no failure may escape the kill switch. ``initialize`` reads optional MCC settings
and must ignore malformed ones rather than crash or apply garbage.
"""

from __future__ import annotations

import asyncio
import os
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

os.environ.setdefault("APP_ENV", "test")


def _mcc():
    from core.mcc.master_control import MasterControlCore, MCCConfig

    return MasterControlCore(MCCConfig(max_strategies_active=5))


def _trigger(mcc, mgr):
    with patch("core.startup_factories.get_broker_manager", return_value=mgr):
        mcc.trigger_kill_switch("test")


@pytest.mark.unit
class TestSyncBrokerCloses:
    def test_every_position_is_attempted_even_after_one_fails(self):
        mgr = MagicMock()
        mgr.get_positions.return_value = [
            SimpleNamespace(symbol="XAU_USD"),
            SimpleNamespace(symbol=None),  # nothing to close by
            SimpleNamespace(symbol="EUR_USD"),
        ]
        mgr.close_position.side_effect = [RuntimeError("venue refused"), True]

        _trigger(_mcc(), mgr)

        assert [c.args[0] for c in mgr.close_position.call_args_list] == ["XAU_USD", "EUR_USD"]

    def test_an_async_close_from_a_sync_caller_is_driven_to_completion(self):
        closed: list[str] = []

        async def _close(symbol):
            closed.append(symbol)
            return True

        mgr = MagicMock()
        mgr.get_positions.return_value = [SimpleNamespace(symbol="XAU_USD")]
        mgr.close_position.side_effect = _close

        _trigger(_mcc(), mgr)

        assert closed == ["XAU_USD"]

    def test_async_positions_without_a_running_loop_are_resolved(self):
        async def _positions():
            return [SimpleNamespace(symbol="XAU_USD")]

        mgr = MagicMock()
        mgr.get_positions.side_effect = lambda: _positions()
        mgr.close_position.return_value = True

        _trigger(_mcc(), mgr)

        mgr.close_position.assert_called_once_with("XAU_USD")

    def test_a_broker_that_cannot_list_positions_does_not_escape_the_kill_switch(self):
        mgr = MagicMock()
        mgr.get_positions.side_effect = ConnectionError("broker down")
        mcc = _mcc()

        _trigger(mcc, mgr)

        assert mcc.kill_switch_triggered is True


@pytest.mark.unit
class TestAsyncCloseHelper:
    def test_failures_are_contained_per_position_and_overall(self):
        async def _positions():
            return [SimpleNamespace(symbol="XAU_USD"), SimpleNamespace(symbol=""), SimpleNamespace(symbol="EUR_USD")]

        async def _close(symbol):
            if symbol == "XAU_USD":
                raise RuntimeError("refused")
            return True

        mgr = MagicMock()
        mgr.close_position.side_effect = _close
        asyncio.run(_mcc()._async_close_all_via_mgr(mgr, _positions()))
        assert [c.args[0] for c in mgr.close_position.call_args_list] == ["XAU_USD", "EUR_USD"]

        async def _broken():
            raise ConnectionError("positions unavailable")

        asyncio.run(_mcc()._async_close_all_via_mgr(MagicMock(), _broken()))  # must not raise


@pytest.mark.unit
class TestInitializeReadsOnlyWellFormedSettings:
    def test_valid_settings_are_applied(self):
        mcc = _mcc()
        cfg = SimpleNamespace(settings=SimpleNamespace(mcc={"max_strategies": 3, "max_drawdown": 0.07}))
        mcc.initialize(cfg, cache=None)
        assert mcc.config.max_strategies_active == 3
        assert mcc.config.emergency_drawdown_pct == pytest.approx(0.07)

    def test_malformed_settings_are_ignored(self):
        mcc = _mcc()
        before = (mcc.config.max_strategies_active, mcc.config.emergency_drawdown_pct)
        cfg = SimpleNamespace(settings=SimpleNamespace(mcc={"max_strategies": -1, "max_drawdown": "lots"}))
        mcc.initialize(cfg, cache=None, db_session=object())
        assert (mcc.config.max_strategies_active, mcc.config.emergency_drawdown_pct) == before

    def test_absent_settings_change_nothing(self):
        mcc = _mcc()
        before = mcc.config.max_strategies_active
        mcc.initialize(None, cache=None)
        mcc.initialize(SimpleNamespace(settings=SimpleNamespace(mcc="not a mapping")), cache=None)
        assert mcc.config.max_strategies_active == before
