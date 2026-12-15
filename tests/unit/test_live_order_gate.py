# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Behavioral unit tests for core/live_order_gate.py fail-closed branches."""

from __future__ import annotations

import builtins
from decimal import Decimal
from unittest.mock import patch

import core.live_order_gate as gate


class _SyncBroker:
    def __init__(self, positions):
        self._positions = positions

    def get_positions(self):
        return self._positions


class _AsyncBroker:
    def __init__(self, positions):
        self._positions = positions

    async def get_positions(self):
        return self._positions


class _BrokenBroker:
    def get_positions(self):
        raise RuntimeError("venue unreachable")


class _BrokenRiskManager:
    @property
    def daily_pnl(self):
        raise RuntimeError("pnl unreadable")


class _NonCoroAwaitable:
    def __await__(self):
        return iter(())


def _block_import(blocked_prefix: str):
    real_import = builtins.__import__

    def _custom_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == blocked_prefix or name.startswith(f"{blocked_prefix}."):
            raise ImportError(f"blocked {name}")
        return real_import(name, globals, locals, fromlist, level)

    return _custom_import


class TestLiveOrderGateHelpers:
    def setup_method(self):
        gate.reset_for_testing()

    def test_queue_on_falls_back_to_env_when_queue_import_fails(self, monkeypatch):
        monkeypatch.delitem(__import__("sys").modules, "ai.authority.live_order_queue", raising=False)
        monkeypatch.setenv("HOPEFX_LIVE_ORDER_APPROVALS", "on")
        with patch("builtins.__import__", side_effect=_block_import("ai.authority.live_order_queue")):
            assert gate.queue_on() is True

        monkeypatch.setenv("HOPEFX_LIVE_ORDER_APPROVALS", "off")
        with patch("builtins.__import__", side_effect=_block_import("ai.authority.live_order_queue")):
            assert gate.queue_on() is False

    def test_is_paper_broker_handles_none_and_import_error_as_live(self, monkeypatch):
        assert gate.is_paper_broker(None) is False
        monkeypatch.delitem(__import__("sys").modules, "brokers.paper_trading", raising=False)
        with patch("builtins.__import__", side_effect=_block_import("brokers.paper_trading")):
            assert gate.is_paper_broker(object()) is False

    def test_candidates_and_open_quantity_edge_cases(self):
        b1, b2 = object(), object()
        assert gate.candidates((b1, b2)) == [b1, b2]
        assert gate.candidates({b1}) == [b1]
        assert gate.candidates({"a": b1, "b": b2}) == [b1, b2]

        # Non-iterable / string / missing fields / other symbols / dict of positions
        assert gate.open_quantity_of(None, "XAUUSD") is None
        assert gate.open_quantity_of("[]", "XAUUSD") is None
        assert gate.open_quantity_of(123, "XAUUSD") is None
        assert gate.open_quantity_of([{"symbol": "EURUSD", "qty": 2}], "XAUUSD") == Decimal(0)
        assert gate.open_quantity_of({"p1": {"symbol": "XAU/USD", "units": 1.5}}, "XAUUSD") == Decimal("1.5")
        assert gate.open_quantity_of([{"symbol": "XAUUSD", "qty": "not_a_number"}], "XAUUSD") is None
        assert gate.open_quantity_of([{"symbol": "XAUUSD", "qty": float("nan")}], "XAUUSD") is None
        assert gate.open_quantity_of([{"symbol": "XAUUSD"}], "XAUUSD") is None

    def test_daily_pnl_and_positions_sync_fail_closed_paths(self):
        assert gate._daily_pnl(None) is None
        assert gate._daily_pnl(_BrokenRiskManager()) is None
        assert gate._positions_sync(object()) is None
        # Coroutine returned to sync caller must be closed cleanly and treated as unmeasured
        assert gate._positions_sync(_AsyncBroker([])) is None
        # Non-coroutine awaitable
        assert gate._positions_sync(_SyncBroker(_NonCoroAwaitable())) is None
        # Synchronous iterable result passes through
        pos = [{"symbol": "XAUUSD", "qty": 1}]
        assert gate._positions_sync(_SyncBroker(pos)) == pos


class TestLiveOrderGateAsyncAndSyncRefusals:
    def setup_method(self):
        gate.reset_for_testing()

    async def test_engine_order_refusal_async_broker_and_error_branches(self, monkeypatch):
        monkeypatch.setenv("HOPEFX_LIVE_ORDER_APPROVALS", "on")

        # Async broker with no standing limits returns engine limit refusal
        reason = await gate.engine_order_refusal(
            source="smart_router",
            brokers=[_AsyncBroker([{"symbol": "XAUUSD", "qty": 0.1}])],
            symbol="XAUUSD",
            side="buy",
            quantity=0.1,
            risk_manager=_BrokenRiskManager(),
        )
        assert reason is not None and reason.startswith("engine_limit:")
        assert gate.refused_count() == 1

        # Broken broker get_positions raises -> caught and fails closed
        reason_err = await gate.engine_order_refusal(
            source="fix_router",
            brokers=_BrokenBroker(),
            symbol="XAUUSD",
            side="buy",
            quantity=0.1,
        )
        assert reason_err is not None and reason_err.startswith("engine_limit:")

    def test_engine_order_refusal_sync_off_error_and_ledger_failure(self, monkeypatch):
        monkeypatch.setenv("HOPEFX_LIVE_ORDER_APPROVALS", "off")
        assert (
            gate.engine_order_refusal_sync(
                source="root_engine",
                brokers=_SyncBroker([]),
                symbol="XAUUSD",
                side="buy",
                quantity=0.1,
            )
            is None
        )

        monkeypatch.setenv("HOPEFX_LIVE_ORDER_APPROVALS", "on")
        with (
            patch("ai.authority.engine_limits.check", side_effect=RuntimeError("limit backend broken")),
            patch("ai.ledger.decisions.refuse", side_effect=RuntimeError("ledger offline")),
        ):
            reason = gate.engine_order_refusal_sync(
                source="root_engine",
                brokers=_BrokenBroker(),
                symbol="XAUUSD",
                side="sell",
                quantity=0.2,
                risk_manager=_BrokenRiskManager(),
            )
        assert reason == "engine_limit:check_failed:RuntimeError"
        assert gate.refused_count() == 1
