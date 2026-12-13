"""Regression tests: a filled order must never be abandoned or lost.

Round 3 audit findings S7-01, S7-03 and S7-04 (docs/HARDENING_BACKLOG.md).

S7-01 — the invalid-fill-price guard sat **inside** the ``filled``/``partial``
branch, so it only ran for orders the broker had **already executed**. Its
response was to log, skip ``add_position()``, and return ``success=False``.
Brokers that acknowledge a fill and deliver the execution price in a later
message — routine for async and FIX fill reports — hit this deterministically.
The result was a live, unprotected position with no stop armed, invisible to
risk and the dashboard and unrecoverable on restart, while the operator was
told the trade *failed*. Reporting failure for an order that filled is the
worst available outcome; it is strictly better to record the position at a
provisional price and alert.

S7-03 — ``restore_from_redis`` treated Redis as authoritative and never
consulted the broker, so positions closed while the process was down were
resurrected, positions opened while it was down stayed unmanaged, and partial
closes left stale quantities.

S7-04 — the restore loop mutated ``self._positions`` inside the ``try`` and
caught only ``(RuntimeError, OSError)``, so a malformed record aborted the
batch mid-way, leaving partial state with the success log line never reached.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest


@pytest.fixture(autouse=True)
def _isolated_unconfirmed_fill_trace(tmp_path, monkeypatch):
    """These executors post to a ledger that is not there, so every fill is traced.

    The trace is the durable record of a fill the books refused, written to
    ``var/state`` by default. Without this, each run appended lines to the
    repository's own trace file, which reconciliation reads as real fills.
    """
    monkeypatch.setenv("HOPEFX_UNCONFIRMED_FILLS_PATH", str(tmp_path / "unconfirmed_fills.jsonl"))


def _filled_order(fill_price, order_id="ord-1", qty=1.0, status="filled"):
    order = MagicMock()
    order.id = order_id
    order.status = MagicMock(value=status)
    order.average_fill_price = fill_price
    order.filled_quantity = qty
    order.commission = 0.0
    return order


def _executor(order):
    import kill_switch as ks_module
    from execution.trade_executor import TradeExecutor
    from risk.manager import RiskManager

    ks_module.kill_switch.reset_for_testing()
    risk = RiskManager()
    risk.update_equity(100_000.0)

    broker = MagicMock()
    broker.place_market_order = AsyncMock(return_value=order)

    tracker = MagicMock()
    # The executor refuses to trade unless the tracker answers its unreconciled-fill read
    # with a dict (a MagicMock answer is unreadable, so it fails closed). Declare none.
    tracker.unreconciled_fills.return_value = {}
    tracker.add_position = AsyncMock()

    return TradeExecutor(broker=broker, risk_manager=risk, position_tracker=tracker), tracker


def _signal():
    return {
        "symbol": "XAU_USD",
        "action": "buy",
        "size": 1.0,
        "price": 3300.0,
        "risk_approval_token": "rat-test-fixture",
    }


@pytest.mark.unit
class TestFilledOrderIsNeverAbandoned:
    @pytest.mark.asyncio
    async def test_fill_without_price_still_records_the_position(self):
        """A broker-confirmed fill must be tracked even without a price (S7-01)."""
        import kill_switch as ks_module

        ex, tracker = _executor(_filled_order(fill_price=0.0))
        try:
            result = await ex.execute_signal(_signal())
        finally:
            ks_module.kill_switch.reset_for_testing()

        (
            tracker.add_position.assert_awaited(),
            (
                "The broker reported this order FILLED. Skipping add_position leaves "
                "a live, unmonitored position with no stop armed (S7-01)."
            ),
        )
        assert result.success is True, (
            "Reporting failure for an order the broker filled is the worst "
            "available outcome — the caller sizes the next signal as if flat."
        )

    @pytest.mark.asyncio
    async def test_unconfirmed_price_is_flagged(self):
        """The position must be marked so the bad price is not trusted."""
        import kill_switch as ks_module

        ex, tracker = _executor(_filled_order(fill_price=None))
        try:
            await ex.execute_signal(_signal())
        finally:
            ks_module.kill_switch.reset_for_testing()

        assert tracker.add_position.await_count == 1
        position = tracker.add_position.await_args.args[0]
        assert getattr(position, "price_unconfirmed", False) is True, (
            "A position opened at a provisional price must carry a flag so "
            "downstream P&L and SL/TP do not treat it as a confirmed fill."
        )

    @pytest.mark.asyncio
    async def test_good_fill_is_unaffected(self):
        """Control case: a normal fill must behave exactly as before."""
        import kill_switch as ks_module

        ex, tracker = _executor(_filled_order(fill_price=3300.0))
        try:
            result = await ex.execute_signal(_signal())
        finally:
            ks_module.kill_switch.reset_for_testing()

        assert result.success is True
        position = tracker.add_position.await_args.args[0]
        assert position.entry_price == 3300.0
        assert getattr(position, "price_unconfirmed", False) is False

    @pytest.mark.asyncio
    @pytest.mark.parametrize("fill_price", [float("nan"), float("inf"), float("-inf")])
    async def test_nonfinite_fill_price_is_provisional_and_explicit(self, fill_price):
        """Non-finite venue prices must never become position prices at all.

        Owner policy 2026-11-20 replaced the S7-01 provisional price (the
        signal's 3300 reference) with an explicit UNKNOWN price: the position is
        tracked with entry_price None and price_unknown set, never a number
        nobody executed. Previously this asserted entry_price == 3300.0.
        """
        import kill_switch as ks_module

        ex, tracker = _executor(_filled_order(fill_price=fill_price))
        try:
            result = await ex.execute_signal(_signal())
        finally:
            ks_module.kill_switch.reset_for_testing()

        assert result.success is True
        assert result.average_price is None
        position = tracker.add_position.await_args.args[0]
        assert position.entry_price is None, "a reference price was used as a fill price"
        assert position.price_unknown is True
        assert position.price_unconfirmed is True

    @pytest.mark.asyncio
    async def test_partial_fill_with_missing_price_attribute_and_string_quantity_is_normalized(self):
        """Unusual connector shapes cannot throw after the broker has filled."""
        from types import SimpleNamespace

        import kill_switch as ks_module

        order = SimpleNamespace(
            order_id="ord-partial-normalized",
            status="partial",
            filled_quantity="0.5",
            commission=0.0,
        )
        ex, tracker = _executor(order)
        try:
            result = await ex.execute_signal(_signal())
        finally:
            ks_module.kill_switch.reset_for_testing()

        assert result.success is True
        assert result.filled_quantity == 0.5
        assert result.status.value == "partial"
        tracker.add_position.assert_awaited_once()
        position = tracker.add_position.await_args.args[0]
        assert position.quantity == 0.5
        assert position.price_unconfirmed is True

    @pytest.mark.asyncio
    async def test_fill_without_measurable_quantity_remains_explicitly_uncertain(self):
        """A fill lacking a trustworthy quantity is not reported as zero or success."""
        from types import SimpleNamespace

        import kill_switch as ks_module

        order = SimpleNamespace(order_id="ord-unknown-quantity", status="filled", commission=0.0)
        ex, tracker = _executor(order)
        try:
            result = await ex.execute_signal(_signal())
        finally:
            ks_module.kill_switch.reset_for_testing()

        assert result.success is False
        assert result.status.value == "uncertain"
        assert result.filled_quantity is None
        tracker.add_position.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_string_commission_is_normalized_for_result_and_position(self):
        """Connector numeric strings are accepted as measured commission."""
        import kill_switch as ks_module

        order = _filled_order(fill_price=3300.0)
        order.commission = "0.25"
        ex, tracker = _executor(order)
        try:
            result = await ex.execute_signal(_signal())
        finally:
            ks_module.kill_switch.reset_for_testing()

        assert result.commission == 0.25
        position = tracker.add_position.await_args.args[0]
        assert position.commission == 0.25
        assert position.commission_unconfirmed is False

    @pytest.mark.asyncio
    @pytest.mark.parametrize("commission", ["not-a-number", float("nan"), float("inf"), float("-inf")])
    async def test_unusable_commission_is_explicitly_unknown_without_losing_fill(self, commission):
        """Bad fee metadata must not throw after execution or masquerade as zero."""
        import kill_switch as ks_module

        order = _filled_order(fill_price=3300.0)
        order.commission = commission
        ex, tracker = _executor(order)
        try:
            result = await ex.execute_signal(_signal())
        finally:
            ks_module.kill_switch.reset_for_testing()

        assert result.success is True
        assert result.commission is None
        tracker.add_position.assert_awaited_once()
        position = tracker.add_position.await_args.args[0]
        assert position.commission is None
        assert position.commission_unconfirmed is True

    @pytest.mark.asyncio
    async def test_missing_commission_attribute_keeps_fill_tracked_and_marks_fee_unknown(self):
        """A missing connector field is not a reason to abandon confirmed exposure."""
        from types import SimpleNamespace

        import kill_switch as ks_module

        order = SimpleNamespace(
            order_id="ord-no-commission",
            status="filled",
            filled_quantity=1.0,
            average_fill_price=3300.0,
        )
        ex, tracker = _executor(order)
        try:
            result = await ex.execute_signal(_signal())
        finally:
            ks_module.kill_switch.reset_for_testing()

        assert result.success is True
        assert result.commission is None
        tracker.add_position.assert_awaited_once()
        position = tracker.add_position.await_args.args[0]
        assert position.commission is None
        assert position.commission_unconfirmed is True

    @pytest.mark.asyncio
    async def test_commission_accessor_error_keeps_fill_tracked_and_marks_fee_unknown(self):
        """An adapter property failure after a broker fill cannot escape bookkeeping."""
        import kill_switch as ks_module

        class _BrokenCommissionOrder:
            order_id = "ord-commission-accessor-error"
            status = "filled"
            filled_quantity = 1.0
            average_fill_price = 3300.0

            @property
            def commission(self):
                raise RuntimeError("fee report unavailable")

        ex, tracker = _executor(_BrokenCommissionOrder())
        try:
            result = await ex.execute_signal(_signal())
        finally:
            ks_module.kill_switch.reset_for_testing()

        assert result.success is True
        assert result.commission is None
        tracker.add_position.assert_awaited_once()
        assert tracker.add_position.await_args.args[0].commission_unconfirmed is True


@pytest.mark.unit
class TestAConfirmedFillSurvivesAFailingAccountingWrite:
    """Owner policy 2026-11-20: a broker-confirmed fill is NEVER abandoned.

    On baccd4c0 a fill with no price reached the single-transaction recorder,
    raised there, and its fallback trace then raised too, so the exception
    escaped `execute_signal` and the filled position was never tracked.
    """

    @pytest.mark.asyncio
    async def test_the_position_is_tracked_when_both_the_record_and_its_trace_fail(self, monkeypatch):
        import kill_switch as ks_module
        from execution.trade_executor import AccountingState
        from finance import fill_posting

        def _boom(**_kwargs):
            raise RuntimeError("database unavailable")

        def _trace_boom(**_kwargs):
            raise OSError("disk full")

        monkeypatch.setattr(fill_posting, "record_fill_in_one_transaction", _boom)
        monkeypatch.setattr(fill_posting, "_record_unconfirmed_fill", _trace_boom)

        ex, tracker = _executor(_filled_order(fill_price=3300.0))
        try:
            result = await ex.execute_signal(_signal())
        finally:
            ks_module.kill_switch.reset_for_testing()

        tracker.add_position.assert_awaited_once()
        assert result.success is True, "the broker filled it; reporting failure would size the next order as flat"
        assert result.accounting_state == AccountingState.UNCONFIRMED
        assert result.accounting_error

    def test_a_priceless_fill_is_reported_unconfirmed_not_raised(self, tmp_path, monkeypatch):
        """No price means no notional can be posted: the recorder must say so, not raise."""
        from finance import fill_posting

        monkeypatch.setattr(fill_posting, "unconfirmed_fill_path", lambda: tmp_path / "unconfirmed.jsonl")
        for price in (None, float("nan"), float("inf")):
            state, error = fill_posting.record_fill_in_one_transaction(
                order_ref="ord-no-price",
                account_id="acc-1",
                symbol="XAU_USD",
                side="buy",
                quantity=1.0,
                price=price,
                session_factory=lambda: (_ for _ in ()).throw(AssertionError("no DB write without a price")),
            )
            assert state == "unconfirmed"
            assert error and "price" in error
        assert (tmp_path / "unconfirmed.jsonl").read_text().count("ord-no-price") == 3

    def test_the_unconfirmed_trace_is_written_even_for_an_odd_field(self, tmp_path, monkeypatch):
        """A non-JSON value (a connector object as the order id) must not lose the trace."""
        from finance import fill_posting

        monkeypatch.setattr(fill_posting, "unconfirmed_fill_path", lambda: tmp_path / "u.jsonl")

        class _ConnectorId:
            def __str__(self):
                return "venue-id-77"

        assert (
            fill_posting._record_unconfirmed_fill(
                order_ref=_ConnectorId(),
                account_id="acc-1",
                symbol="XAU_USD",
                side="buy",
                quantity=1.0,
                price=None,
                reason="test",
            )
            is True
        )
        assert "venue-id-77" in (tmp_path / "u.jsonl").read_text()


@pytest.mark.unit
class TestBootReconcilesAgainstBroker:
    @pytest.mark.asyncio
    async def test_position_closed_while_down_is_not_resurrected(self):
        """Redis is not authoritative — the broker is (S7-03)."""
        from execution.position_manager import PositionManager

        pm = PositionManager()
        pm._redis_store = MagicMock()
        pm._redis_store.load_state_on_boot = AsyncMock(
            return_value={
                "positions": [
                    {"position_id": "p1", "symbol": "XAU_USD", "side": "long", "quantity": 1.0, "entry_price": 3300.0}
                ],
                "orders": [],
            }
        )

        broker = MagicMock()
        broker.get_positions = AsyncMock(return_value=[])  # broker is flat

        restored = await pm.restore_from_redis(broker=broker)

        assert restored == 0, (
            "A position closed while the process was down was restored from "
            "Redis; the system now believes it is exposed when it is flat (S7-03)."
        )
        assert "XAU_USD" not in pm._positions

    @pytest.mark.asyncio
    async def test_position_opened_while_down_is_adopted(self):
        """A broker position Redis never saw must not stay unmanaged (S7-03)."""
        from execution.position_manager import PositionManager

        pm = PositionManager()
        pm._redis_store = MagicMock()
        pm._redis_store.load_state_on_boot = AsyncMock(return_value={"positions": [], "orders": []})

        broker_pos = MagicMock()
        broker_pos.symbol = "XAU_USD"
        broker_pos.quantity = 2.0
        broker_pos.entry_price = 3305.0
        broker_pos.side = "long"

        broker = MagicMock()
        broker.get_positions = AsyncMock(return_value=[broker_pos])

        await pm.restore_from_redis(broker=broker)

        assert "XAU_USD" in pm._positions, (
            "A position the broker holds but Redis does not was left unmanaged — "
            "no SL/TP monitoring, absent from risk exposure (S7-03)."
        )

    @pytest.mark.asyncio
    async def test_reconciliation_is_optional(self):
        """Without a broker the old behaviour must still work."""
        from execution.position_manager import PositionManager

        pm = PositionManager()
        pm._redis_store = MagicMock()
        pm._redis_store.load_state_on_boot = AsyncMock(
            return_value={
                "positions": [
                    {"position_id": "p1", "symbol": "XAU_USD", "side": "long", "quantity": 1.0, "entry_price": 3300.0}
                ],
                "orders": [],
            }
        )

        restored = await pm.restore_from_redis()
        assert restored == 1

    @pytest.mark.asyncio
    async def test_malformed_record_does_not_abort_the_batch(self):
        """One bad record must not leave partial, unreported state (S7-04)."""
        from execution.position_manager import PositionManager

        pm = PositionManager()
        pm._redis_store = MagicMock()
        pm._redis_store.load_state_on_boot = AsyncMock(
            return_value={
                "positions": [
                    {"position_id": "p1", "symbol": "XAU_USD", "side": "long", "quantity": 1.0, "entry_price": 3300.0},
                    {"garbage": True},  # unparseable
                    {"position_id": "p2", "symbol": "EUR_USD", "side": "short", "quantity": 2.0, "entry_price": 1.08},
                ],
                "orders": [],
            }
        )

        restored = await pm.restore_from_redis()

        assert restored == 2, (
            "A malformed record aborted the restore mid-loop, leaving the "
            "already-inserted positions in place with no log line (S7-04)."
        )
        assert "XAU_USD" in pm._positions
        assert "EUR_USD" in pm._positions
