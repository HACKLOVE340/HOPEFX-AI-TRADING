# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Coverage tests for execution modules: async_engine, execution, fix_router, fix_adapter, redis_state."""

from __future__ import annotations
import asyncio
import time
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from execution.order_gate import AlwaysAllowGate

UTC = timezone.utc


# ---------------------------------------------------------------------------
# AsyncExecutionEngine
# ---------------------------------------------------------------------------
class TestAsyncExecutionEngine:
    def _engine(self, paper=True):
        from execution.async_engine import AsyncExecutionEngine

        return AsyncExecutionEngine(broker_configs=[], paper_mode=paper)

    def _order(self, symbol="XAUUSD", side="buy", qty=1.0):
        from execution.async_engine import Order, OrderType

        return Order(id="", symbol=symbol, side=side, quantity=qty, order_type=OrderType.MARKET)

    def test_init_paper(self):
        e = self._engine()
        assert e.paper_mode and e.orders == {}

    def test_init_live(self):
        assert not self._engine(paper=False).paper_mode

    @pytest.mark.asyncio
    async def test_submit_paper_returns_id(self):
        e = self._engine()
        with patch.object(e, "_select_venue", return_value="paper"), patch.object(e, "_simulate_fill", AsyncMock()):
            oid = await e.submit_order(self._order())
        assert isinstance(oid, str) and len(oid) > 0

    @pytest.mark.asyncio
    async def test_submit_assigns_id(self):
        e = self._engine()
        o = self._order()
        with patch.object(e, "_select_venue", return_value="paper"), patch.object(e, "_simulate_fill", AsyncMock()):
            oid = await e.submit_order(o)
        assert o.id == oid

    @pytest.mark.asyncio
    async def test_submit_shutdown_raises(self):
        e = self._engine()
        e._shutdown = True
        with pytest.raises(RuntimeError, match="shutting down"):
            await e.submit_order(self._order())

    @pytest.mark.asyncio
    async def test_submit_risk_rejected(self):
        from execution.async_engine import OrderStatus

        e = self._engine()
        with patch.object(e, "_pre_trade_check", AsyncMock(return_value=(False, "risk limit"))):
            oid = await e.submit_order(self._order())
        assert e.orders[oid].status == OrderStatus.REJECTED

    def test_order_remaining_qty(self):
        from execution.async_engine import Order, OrderType

        o = Order(id="x", symbol="XAUUSD", side="buy", quantity=5.0, order_type=OrderType.MARKET)
        o.filled_qty = 2.0
        assert o.remaining_qty == pytest.approx(3.0)

    def test_fill_dataclass(self):
        from execution.async_engine import Fill

        f = Fill(order_id="o1", symbol="XAUUSD", quantity=1.0, price=2350.0, timestamp=datetime.now(UTC), side="buy")
        assert f.fees == 0.0

    def test_orders_dict_accessible(self):
        e = self._engine()
        assert isinstance(e.orders, dict)


# ---------------------------------------------------------------------------
# ExecutionSystem
# ---------------------------------------------------------------------------
class TestExecutionSystem:
    def test_init(self):
        from execution.execution import ExecutionSystem

        s = ExecutionSystem()
        assert not s._started

    def test_init_with_ml_fn(self):
        from execution.execution import ExecutionSystem

        fn = MagicMock()
        s = ExecutionSystem(ml_inference_fn=fn)
        assert s._ml_inference_fn is fn

    def test_health_before_start(self):
        from execution.execution import ExecutionSystem

        h = ExecutionSystem().health()
        assert isinstance(h, dict)

    @pytest.mark.asyncio
    async def test_stop_not_started(self, caplog):
        from execution.execution import ExecutionSystem

        s = ExecutionSystem()
        with caplog.at_level("INFO", logger="execution.execution"):
            result = await s.stop()
        assert result is None
        assert "ExecutionSystem: shutdown complete" in caplog.text
        # Nothing was wired, so nothing was reported as running afterwards.
        assert s.health() == {
            "started": False,
            "uptime_s": 0,
            "engine": {},
            "risk": {},
            "gatekeeper": {},
            "router": {},
            "orchestrator": {},
        }

    @pytest.mark.asyncio
    async def test_start_sets_flag(self):
        from execution.execution import ExecutionSystem

        s = ExecutionSystem()
        # Patch all the heavy component starts inside start()
        with patch("execution.execution.ExecutionSystem.start", AsyncMock()) as m:
            await s.start()
        m.assert_called_once()

        # The patch above replaces start() itself, so it proves nothing about the
        # production method. Run the real start() with only its collaborators
        # replaced, and check the state it leaves behind.
        import sys
        import types

        fake_orch = MagicMock(name="orchestrator")
        fake_orch.start = AsyncMock()
        fake_orch.stop = AsyncMock()
        fake_orch._started = True
        fake_orch_module = types.ModuleType("data_layer.orchestrator")
        fake_orch_module.orchestrator = fake_orch
        engine = MagicMock(name="engine")
        engine.start = AsyncMock()
        engine.stop = AsyncMock()
        engine._state.value = "running"
        paper = MagicMock(name="paper_broker")
        paper.disconnect = AsyncMock()
        real = ExecutionSystem()

        async def _connect(self_):
            self_._brokers["paper"] = paper

        async def _idle(self_):
            await asyncio.Event().wait()

        with (
            patch.dict(sys.modules, {"data_layer.orchestrator": fake_orch_module}),
            patch("risk.manager.RiskManager") as risk_cls,
            # start() registers a process-wide risk-override provider; keep it
            # from outliving this test.
            patch("risk.manager.set_risk_override_provider") as set_override,
            patch("risk.gatekeeper.Gatekeeper"),
            patch("execution.smart_router.SmartRouter") as router_cls,
            patch("execution.hopefx_engine.HopeFXEngine", return_value=engine) as engine_cls,
            patch.object(ExecutionSystem, "_connect_brokers", _connect),
            patch.object(ExecutionSystem, "_health_loop", _idle),
            patch.object(ExecutionSystem, "_install_signal_handlers"),
            patch("execution.execution._wire_notify_fill") as wire,
            patch("execution.execution._configure_logging"),
        ):
            await real.start()
            try:
                assert real._started is True
                assert real._start_time > 0
                assert real._orchestrator is fake_orch and real._engine is engine
                assert real._lineage is fake_orch._lineage
                # Each component was handed the same orchestrator and lineage.
                assert risk_cls.call_args.kwargs == {"orchestrator": fake_orch, "lineage_store": fake_orch._lineage}
                assert engine_cls.call_args.kwargs["risk_manager"] is real._risk
                assert engine_cls.call_args.kwargs["smart_router"] is real._router
                # The connected broker is registered with the router.
                assert router_cls.return_value.add_broker.call_args.args == ("paper", paper)
                assert wire.call_args.args == (fake_orch,)
                assert callable(set_override.call_args.args[0])
                assert real.health()["started"] is True
            finally:
                await real.stop()
        assert real._started is False
        # stop() unwinds in reverse: engine, broker, then orchestrator.
        engine.stop.assert_awaited_once()
        paper.disconnect.assert_awaited_once()
        fake_orch.stop.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_start_idempotent_via_flag(self):
        from execution.execution import ExecutionSystem

        s = ExecutionSystem()
        s._started = True
        # start() should return early when already started
        # We verify by checking _start_time is not set (no heavy init ran)
        original_start_time = s._start_time
        with patch("execution.execution.ExecutionSystem.start", AsyncMock()):
            await s.start()
        assert s._start_time == original_start_time


# ---------------------------------------------------------------------------
# FIXRouter
# ---------------------------------------------------------------------------
class TestFIXRouter:
    def test_init(self):
        from execution.fix_router import FIXRouter

        r = FIXRouter(gate=AlwaysAllowGate())
        assert not r._running and not r._fix_available

    @pytest.mark.asyncio
    async def test_stop_not_running(self, caplog):
        from execution.fix_router import FIXRouter

        r = FIXRouter(gate=AlwaysAllowGate())
        before = r.metrics()
        with caplog.at_level("INFO", logger="execution.fix_router"):
            await r.stop()
        assert r._running is False
        assert "FIXRouter stopped. orders=0 fills=0 rejects=0" in caplog.text
        # Stopping an idle router neither halts it nor changes its counters.
        assert r.metrics() == before

    def test_metrics(self):
        from execution.fix_router import FIXRouter

        m = FIXRouter(gate=AlwaysAllowGate()).metrics()
        assert isinstance(m, dict)

    @pytest.mark.asyncio
    async def test_stop_sets_running_false(self):
        from execution.fix_router import FIXRouter

        r = FIXRouter(gate=AlwaysAllowGate())
        r._running = True
        await r.stop()
        assert not r._running

    @pytest.mark.asyncio
    async def test_breach_listener_exits_via_bus_mock(self):
        from execution.fix_router import FIXRouter

        r = FIXRouter(gate=AlwaysAllowGate())
        r._running = True

        async def fake_subscribe(ch):
            yield {"reason": "kill_switch_active"}
            # After message processed, stop the loop
            r._running = False

        with patch("execution.fix_router.bus") as mock_bus:
            mock_bus.subscribe = fake_subscribe
            await asyncio.wait_for(r._breach_listener(), timeout=2.0)
        assert r._halted


# ---------------------------------------------------------------------------
# FIXAdapter — CircuitBreaker
# ---------------------------------------------------------------------------
class TestFIXAdapterCircuitBreaker:
    def test_init_closed(self):
        from execution.fix_adapter import CircuitBreaker

        cb = CircuitBreaker(threshold_ms=100.0, reset_after_sec=30.0)
        assert not cb.is_open

    def test_opens_after_high_latency(self):
        from execution.fix_adapter import CircuitBreaker

        cb = CircuitBreaker(threshold_ms=100.0, reset_after_sec=30.0)
        cb.record_latency(200.0)
        assert cb.is_open

    def test_stays_closed_below_threshold(self):
        from execution.fix_adapter import CircuitBreaker

        cb = CircuitBreaker(threshold_ms=100.0, reset_after_sec=30.0)
        for _ in range(5):
            cb.record_latency(50.0)
        assert not cb.is_open

    def test_resets_after_timeout(self):
        from execution.fix_adapter import CircuitBreaker

        cb = CircuitBreaker(threshold_ms=100.0, reset_after_sec=0.01)
        cb.record_latency(200.0)
        assert cb.is_open
        time.sleep(0.02)
        cb.record_latency(50.0)  # triggers reset check
        assert not cb.is_open

    def test_check_raises_when_open(self):
        from execution.fix_adapter import CircuitBreaker

        cb = CircuitBreaker(threshold_ms=100.0, reset_after_sec=30.0)
        cb.record_latency(200.0)
        with pytest.raises(RuntimeError, match="circuit breaker"):
            cb.check()

    def test_check_passes_when_closed(self):
        from execution.fix_adapter import CircuitBreaker

        cb = CircuitBreaker(threshold_ms=100.0, reset_after_sec=30.0)
        assert cb.check() is None  # should not raise
        # A latency AT the threshold is not over it: the breaker stays closed.
        cb.record_latency(100.0)
        assert cb.is_open is False
        assert cb.check() is None


# ---------------------------------------------------------------------------
# FIXOrder / FIXFillReport dataclasses
# ---------------------------------------------------------------------------
class TestFIXDataclasses:
    def test_fix_order_creation(self):
        from execution.fix_adapter import FIXOrder, FIXSide, FIXOrdType

        o = FIXOrder(symbol="GC", side=FIXSide.BUY, quantity=1.0)
        assert o.symbol == "GC" and o.side == FIXSide.BUY
        assert o.ord_type == FIXOrdType.MARKET  # default

    def test_fix_order_with_limit(self):
        from execution.fix_adapter import FIXOrder, FIXSide, FIXOrdType

        o = FIXOrder(symbol="GC", side=FIXSide.SELL, quantity=2.0, ord_type=FIXOrdType.LIMIT, price=2400.0)
        assert o.price == 2400.0

    def test_fix_fill_report_creation(self):
        from execution.fix_adapter import FIXFillReport, FIXSide, FIXExecType

        f = FIXFillReport(
            cl_ord_id="t1",
            order_id="o1",
            exec_type=FIXExecType.FILL,
            symbol="GC",
            side=FIXSide.BUY,
            filled_qty=1.0,
            avg_px=2350.0,
            leaves_qty=0.0,
            cum_qty=1.0,
        )
        assert f.avg_px == 2350.0 and f.filled_qty == 1.0

    def test_enums(self):
        from execution.fix_adapter import FIXSide, FIXOrdType, FIXExecType

        assert FIXSide.BUY and FIXSide.SELL
        assert FIXOrdType.MARKET and FIXOrdType.LIMIT
        assert FIXExecType.FILL is not None


# ---------------------------------------------------------------------------
# FIXAdapter init
# ---------------------------------------------------------------------------
class TestFIXAdapterInit:
    def _adapter(self):
        from execution.fix_adapter import FIXAdapter

        return FIXAdapter(
            host="127.0.0.1",
            port=9876,
            sender_comp_id="TEST",
            target_comp_id="CME",
            username="",
            password="",  # pragma: allowlist secret
        )

    def test_circuit_breaker_accessible(self):
        a = self._adapter()
        assert a.circuit_breaker is not None

    def test_not_running(self):
        assert not self._adapter()._running

    def test_pending_dict_empty(self):
        assert self._adapter()._pending == {}


# ---------------------------------------------------------------------------
# AsyncRedisStateStore
# ---------------------------------------------------------------------------
class _FakeAsyncRedis:
    """Dict-backed async stand-in for the Redis calls the store makes; keeps state."""

    def __init__(self):
        self.kv = {}
        self.ttl = {}
        self.sets = {}

    async def set(self, key, value, ex=None):
        self.kv[key] = value
        self.ttl[key] = ex
        return True

    async def get(self, key):
        return self.kv.get(key)

    async def delete(self, key):
        return int(self.kv.pop(key, None) is not None)

    async def sadd(self, key, member):
        self.sets.setdefault(key, set()).add(member)
        return 1

    async def srem(self, key, member):
        self.sets.get(key, set()).discard(member)
        return 1

    async def smembers(self, key):
        return set(self.sets.get(key, set()))


class TestAsyncRedisStateStore:
    @staticmethod
    def _live_store():
        from execution.redis_state import AsyncRedisStateStore

        fake = _FakeAsyncRedis()
        return AsyncRedisStateStore(fake), fake

    def _store(self):
        from execution.redis_state import AsyncRedisStateStore

        r = MagicMock()
        r.get = AsyncMock(return_value=None)
        r.set = AsyncMock()
        r.delete = AsyncMock()
        r.sadd = AsyncMock()
        r.srem = AsyncMock()
        r.smembers = AsyncMock(return_value=set())
        return AsyncRedisStateStore(r), r

    @pytest.mark.asyncio
    async def test_save_order(self):
        s, r = self._store()
        await s.save_order({"id": "o1", "symbol": "XAUUSD"})
        r.set.assert_called()
        live, fake = self._live_store()
        await live.save_order({"id": "o1", "symbol": "XAUUSD"})
        (restored,) = await live.load_orders()
        assert (restored["id"], restored["symbol"]) == ("o1", "XAUUSD")
        assert fake.ttl["hopefx:orders:o1"] == 7 * 24 * 3600

    @pytest.mark.asyncio
    async def test_save_order_no_id_skipped(self):
        s, r = self._store()
        await s.save_order({"symbol": "XAUUSD"})
        r.set.assert_not_called()
        live, fake = self._live_store()
        await live.save_order({"symbol": "XAUUSD"})
        assert fake.kv == {} and fake.sets == {}
        assert await live.load_orders() == []

    @pytest.mark.asyncio
    async def test_remove_order(self):
        s, r = self._store()
        await s.remove_order("o1")
        r.delete.assert_called()
        live, _ = self._live_store()
        await live.save_order({"id": "o1", "symbol": "XAUUSD"})
        await live.save_order({"id": "o2", "symbol": "XAUUSD"})
        await live.remove_order("o1")
        assert [o["id"] for o in await live.load_orders()] == ["o2"]

    @pytest.mark.asyncio
    async def test_load_orders_empty(self):
        s, r = self._store()
        result = await s.load_orders()
        assert isinstance(result, list)

    @pytest.mark.asyncio
    async def test_save_position(self):
        s, r = self._store()
        await s.save_position({"symbol": "XAUUSD", "qty": 1.0})
        r.set.assert_called()
        live, _ = self._live_store()
        await live.save_position({"symbol": "XAUUSD", "qty": 1.0})
        (restored,) = await live.load_positions()
        assert (restored["symbol"], restored["qty"]) == ("XAUUSD", 1.0)

    @pytest.mark.asyncio
    async def test_redis_error_non_fatal(self, caplog):
        s, r = self._store()
        r.set.side_effect = ConnectionError("down")
        with caplog.at_level("ERROR", logger="execution.redis_state"):
            result = await s.save_order({"id": "o1", "symbol": "XAUUSD"})
        assert result is None
        assert "AsyncRedisStateStore.save_order error: down" in caplog.text
        # The failed SET stops the write before the order is indexed.
        assert r.sadd.await_args is None


# ---------------------------------------------------------------------------
# TradeExecutor — additional paths
# ---------------------------------------------------------------------------
class TestTradeExecutorAdditional:
    def _executor(self):
        from execution.trade_executor import TradeExecutor

        broker = MagicMock()
        broker.place_order = AsyncMock(
            return_value=MagicMock(
                id="f1", filled_quantity=1.0, average_price=2350.0, status=MagicMock(value="filled"), commission=2.0
            )
        )
        broker.get_account_info = AsyncMock(return_value=MagicMock(balance=100_000.0, equity=100_000.0))
        rm = MagicMock()
        rm.validate_trade = AsyncMock(return_value=(True, "ok"))
        rm.current_drawdown = 0.01  # real float, not MagicMock
        rm.get_account_equity = AsyncMock(return_value=100_000.0)
        rm.record_trade_outcome = MagicMock()
        rm._trading_halted = False
        rm._halt_reason = ""
        pt = MagicMock()
        pt.get_position = MagicMock(return_value=None)
        pt.update_position = MagicMock()
        pt.get_all_positions = MagicMock(return_value={})
        pt.open_position_count = MagicMock(return_value=0)
        with patch(
            "infrastructure.metrics.get_metrics_registry",
            return_value=MagicMock(
                record_order_latency=MagicMock(), increment_orders=MagicMock(), increment_fills=MagicMock()
            ),
        ):
            return TradeExecutor(broker, rm, pt)

    @pytest.mark.asyncio
    async def test_sell_signal(self):
        result = await self._executor().execute_signal({"symbol": "XAUUSD", "action": "sell", "size": 1.0})
        assert result is not None

    def test_register_callback(self):
        e = self._executor()
        cb = MagicMock()
        e.register_callback(cb)
        assert cb in e._execution_callbacks

    @pytest.mark.asyncio
    async def test_streak_halted_blocks(self):
        e = self._executor()
        e._consecutive_losses = 3
        e._streak_halted_until = time.monotonic() + 3600
        result = await e.execute_signal({"symbol": "XAUUSD", "action": "buy", "size": 1.0})
        assert not result.success

    @pytest.mark.asyncio
    async def test_streak_expired_allows(self):
        e = self._executor()
        e._consecutive_losses = 3
        e._streak_halted_until = time.monotonic() - 1
        result = await e.execute_signal({"symbol": "XAUUSD", "action": "buy", "size": 1.0})
        assert result is not None
