"""On a non-paper venue, an opposite fill the route cannot prove was a close is not booked as an open.

The defect: `_find_open_position_by_symbol` returned None for any broker
without `get_closed_trades` (OANDA, MT5, IBKR, ...), so the order route did not
even know a position stood there. A netting venue holding BUY 2.0 that received
SELL 2.0 closed the position; the route posted `trade_open SELL 2.0` to the
ledger and opened a SELL 2.0 in the position manager. The books then showed a
short the venue did not hold, and the close's P&L was never booked.

Now: the pre-order position is read on every venue. On a non-paper venue, an
opposite-side fill (or a fill whose pre-order position could not be read) with
no closed-trade proof is written to the existing durable unconfirmed-fill
trace (`finance.fill_posting`, read by
`ReconciliationService.find_unresolved_fills`), never posted as `trade_open`,
never opened in the position manager, and the response says so.

Same-side adds, fills with no pre-order position, and every paper-broker path
are unchanged (positive controls below; the paper close/reversal suites cover
the paper path in full).
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

pytestmark = pytest.mark.unit

USER = "u-unproven-opposite"


class NettingBroker:
    """A non-paper netting venue with no closed-trade history (OANDA-like)."""

    def __init__(self, positions=None, *, positions_raise=False):
        self._positions = positions or []
        self._positions_raise = positions_raise

    def get_positions(self):
        if self._positions_raise:
            raise ConnectionError("venue unreachable")
        return list(self._positions)


def _long_2():
    return SimpleNamespace(id="p-1", symbol="XAUUSD", side="BUY", quantity=2.0, entry_price=2000.0)


@pytest.fixture
def env(monkeypatch, tmp_path):
    from api import trading

    trace_path = tmp_path / "unconfirmed_fills.jsonl"
    monkeypatch.setenv("HOPEFX_UNCONFIRMED_FILLS_PATH", str(trace_path))

    import finance.fill_posting as fp

    posted: list[dict] = []

    def _spy(**kw):
        posted.append(kw)
        return "posted", None

    monkeypatch.setattr(fp, "record_fill_in_one_transaction", _spy)

    from execution.position_manager import position_manager as pm

    open_spy = AsyncMock(return_value=None)
    monkeypatch.setattr(pm, "open_position", open_spy)

    async def _async_noop(*_a, **_k):
        return None

    monkeypatch.setattr(trading, "_broadcast_fill_ws", _async_noop)
    monkeypatch.setattr(trading, "_send_fill_push", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_send_fill_email", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_increment_fill_metrics", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_notify_paper_gate_and_online_learner", lambda *a, **k: None)

    state = SimpleNamespace(broker=None)

    async def _resolve(_user_id):
        return SimpleNamespace(broker=state.broker, isolated=False)

    monkeypatch.setattr(trading, "_resolve_account", _resolve)

    async def run(broker, side: str, quantity: float, fill_price: float = 2010.0):
        """Exactly what `_run_order_lifecycle` does: snapshot BEFORE, then `_record_fill`."""
        state.broker = broker
        order = trading.OrderRequest(symbol="XAUUSD", side=side, quantity=quantity)
        pre = await trading._find_open_position_by_symbol(USER, "XAUUSD")
        result = {
            "order_id": "venue-o-1",
            "status": "filled",
            "filled_quantity": quantity,
            "average_fill_price": fill_price,
        }
        placed = await trading._record_fill(order, result, USER, pre_order_position=pre)
        return pre, placed

    return SimpleNamespace(run=run, posted=posted, open_spy=open_spy, trace_path=trace_path, fp=fp)


def _opens(posted):
    return [p for p in posted if p.get("entry_type") == "trade_open"]


def _opened_sides(open_spy):
    return [call.kwargs.get("side") for call in open_spy.await_args_list]


def _assert_unresolved(placed):
    from api.trading import OrderResponse

    response = OrderResponse.model_validate(placed)
    assert response.accounting_state != "posted"
    assert response.position_state == "unresolved"
    assert response.accounting_error, "the caller must be told why"
    assert response.position_error, "the caller must be told why"


# ── the defect ───────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_the_pre_order_position_is_read_on_a_venue_without_closed_trades(env):
    pre, _ = await env.run(NettingBroker([_long_2()]), "sell", 2.0)
    assert pre is not None, "the position that stood there must be seen"
    assert str(pre.side).upper() == "BUY"


@pytest.mark.asyncio
async def test_an_opposite_full_close_is_not_posted_as_trade_open(env):
    await env.run(NettingBroker([_long_2()]), "sell", 2.0)
    assert not _opens(env.posted), "an unproven close must not be booked as a new open"


@pytest.mark.asyncio
async def test_an_opposite_full_close_does_not_open_a_sell_position(env):
    await env.run(NettingBroker([_long_2()]), "sell", 2.0)
    assert "SELL" not in _opened_sides(env.open_spy)


@pytest.mark.asyncio
async def test_an_opposite_full_close_is_reported_unresolved(env):
    _, placed = await env.run(NettingBroker([_long_2()]), "sell", 2.0)
    _assert_unresolved(placed)


@pytest.mark.asyncio
async def test_an_opposite_full_close_is_recorded_durably_as_unresolved(env):
    await env.run(NettingBroker([_long_2()]), "sell", 2.0)
    traces = env.fp.read_unconfirmed_fills(account_id=USER)
    assert len(traces) == 1
    (trace,) = traces
    assert trace["order_ref"] == "venue-o-1"
    assert trace["symbol"] == "XAUUSD"
    assert trace["side"] == "SELL"
    assert float(trace["quantity"]) == pytest.approx(2.0)
    assert float(trace["price"]) == pytest.approx(2010.0)
    assert "trade_open" in trace["reason"], "the reason must warn against recovering it as an open"


@pytest.mark.asyncio
async def test_an_opposite_reduce_is_not_posted_as_an_open(env):
    _, placed = await env.run(NettingBroker([_long_2()]), "sell", 0.5)
    assert not _opens(env.posted)
    assert "SELL" not in _opened_sides(env.open_spy)
    _assert_unresolved(placed)


@pytest.mark.asyncio
async def test_an_opposite_reversal_is_not_posted_as_an_open(env):
    _, placed = await env.run(NettingBroker([_long_2()]), "sell", 3.0)
    assert not _opens(env.posted)
    assert not env.open_spy.await_args_list
    _assert_unresolved(placed)


@pytest.mark.asyncio
async def test_an_unreadable_pre_order_position_on_a_non_paper_venue_is_unresolved(env):
    """The venue could not say what stood there, so this fill cannot be classified."""
    _, placed = await env.run(NettingBroker(positions_raise=True), "sell", 2.0)
    assert not _opens(env.posted)
    assert not env.open_spy.await_args_list
    _assert_unresolved(placed)
    assert len(env.fp.read_unconfirmed_fills(account_id=USER)) == 1


@pytest.mark.parametrize(
    "venue_position",
    [
        # brokers/oanda.py: Position objects, OANDA's instrument spelling.
        pytest.param(
            SimpleNamespace(id="XAU_USD", symbol="XAU_USD", side="BUY", quantity=2.0, entry_price=2000.0),
            id="oanda-position-object",
        ),
        # brokers/oanda_broker.py: dicts with a signed net size.
        pytest.param(
            {"instrument": "XAU_USD", "long_units": 2.0, "short_units": 0.0, "net_units": 2.0}, id="oanda-dict"
        ),
        # brokers/ibkr_broker.py: dicts with a signed `position`.
        pytest.param({"symbol": "XAUUSD", "position": 2.0, "avg_cost": 2000.0}, id="ibkr-dict"),
    ],
)
@pytest.mark.asyncio
async def test_real_adapter_position_shapes_are_seen(env, venue_position):
    pre, placed = await env.run(NettingBroker([venue_position]), "sell", 2.0)
    assert pre is not None and str(pre.side).upper().endswith("BUY")
    assert not _opens(env.posted)
    assert not env.open_spy.await_args_list
    _assert_unresolved(placed)


@pytest.mark.asyncio
async def test_a_position_whose_instrument_cannot_be_read_makes_the_snapshot_unknown(env):
    _, placed = await env.run(NettingBroker([{"units": 2.0}]), "sell", 2.0)
    assert not _opens(env.posted)
    _assert_unresolved(placed)


# ── positive controls: unchanged behaviour ───────────────────────────────────


@pytest.mark.asyncio
async def test_a_same_side_add_on_a_netting_venue_still_posts_an_open(env):
    _, placed = await env.run(NettingBroker([_long_2()]), "buy", 0.5)
    (opened,) = _opens(env.posted)
    assert opened["side"] == "BUY"
    assert _opened_sides(env.open_spy) == ["BUY"]
    assert placed["accounting_state"] == "posted"
    assert env.fp.read_unconfirmed_fills(account_id=USER) == []


@pytest.mark.asyncio
async def test_a_fill_with_no_pre_order_position_still_posts_an_open(env):
    _, placed = await env.run(NettingBroker([]), "sell", 1.0)
    (opened,) = _opens(env.posted)
    assert opened["side"] == "SELL"
    assert _opened_sides(env.open_spy) == ["SELL"]
    assert placed["accounting_state"] == "posted"
    assert placed["position_state"] == "recorded"


@pytest.mark.asyncio
async def test_a_paper_opposite_close_still_posts_a_close(env, monkeypatch):
    """The paper broker proves its closes; that path must be untouched."""
    from execution.position_manager import position_manager as pm

    from brokers.base import OrderSide, OrderType
    from brokers.paper_trading import PaperTradingBroker

    pm._positions.pop("XAUUSD", None)
    broker = PaperTradingBroker(initial_balance=100_000.0, commission_per_lot=700_000.0, slippage_model="zero")
    broker.connected = True
    broker.update_market_price("XAUUSD", 2000.0)
    broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 2.0)
    try:
        from api import trading

        async def _resolve(_user_id):
            return SimpleNamespace(broker=broker, isolated=True)

        monkeypatch.setattr(trading, "_resolve_account", _resolve)
        pre = await trading._find_open_position_by_symbol(USER, "XAUUSD")
        assert pre is not None
        broker.update_market_price("XAUUSD", 2010.0)
        result = broker.place_order("XAUUSD", OrderSide.SELL, OrderType.MARKET, 2.0)
        order = trading.OrderRequest(symbol="XAUUSD", side="sell", quantity=2.0)
        placed = await trading._record_fill(order, result, USER, pre_order_position=pre)
    finally:
        pm._positions.pop("XAUUSD", None)

    assert not _opens(env.posted)
    closes = [p for p in env.posted if p.get("entry_type") == "trade_close"]
    assert len(closes) == 1
    assert placed["accounting_state"] == "posted"
    assert env.fp.read_unconfirmed_fills(account_id=USER) == []
