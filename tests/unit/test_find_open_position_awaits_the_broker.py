# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""`_find_open_position` reads the broker's positions, it does not iterate a coroutine.

The defect: `api/trading.py::_find_open_position` called `broker.get_positions()`
without awaiting it. Every broker in this repository declares `get_positions` as
`async def` (the paper broker included), so the call returned a coroutine,
`for position in <coroutine>` raised "'coroutine' object is not iterable", the
broad `except` logged a warning, and the helper returned None for EVERY position.

Its three callers -- the single close, the partial close and the shared-venue
close-all -- read the pre-close record from it for the entry price, symbol and
side the ledger needs, so each of them posted every close as `unconfirmed`
("entry price is unavailable").

Making the helper work made two of its callers' fallbacks reachable for the
first time, and both GUESSED a figure the venue never reported:

* shared-venue close-all posted the pre-close `Position.realized_pnl` (a field
  that defaults to 0.0 on an open position) as the close's P&L, and the
  pre-close mark as its exit price;
* the single close used the pre-close mark as the exit price when the broker
  reported a P&L but no exit price.

Both now take those figures from the broker's close answer or leave them
unknown, which `_post_rest_close_to_ledger` refuses to post.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from api.auth import TokenPayload

pytestmark = pytest.mark.unit

USER = "u-find-open-position"


def _paper_broker():
    from brokers.base import OrderSide, OrderType
    from brokers.paper_trading import PaperTradingBroker

    broker = PaperTradingBroker(initial_balance=100_000.0, commission_per_lot=700_000.0, slippage_model="zero")
    broker.connected = True
    broker.update_market_price("XAUUSD", 2000.0)
    broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 2.0)
    return broker


class _AsyncVenue:
    """A non-paper adapter: async `get_positions`, async `close_position`."""

    def __init__(self, close_answer):
        from brokers.base import Position

        self.close_answer = close_answer
        self._positions = [
            Position(
                symbol="XAUUSD",
                side="BUY",
                quantity=1.0,
                entry_price=2000.0,
                current_price=2010.0,
                unrealized_pnl=10.0,
                id="venue-pos-1",
            )
        ]

    async def get_positions(self):
        return list(self._positions)

    async def close_position(self, position_id):
        self._positions = [p for p in self._positions if p.id != position_id]
        return self.close_answer


@pytest.fixture
def spy(monkeypatch):
    import finance.fill_posting as fp

    posted: list[dict] = []

    def _spy(**kw):
        posted.append(kw)
        return "posted", None

    monkeypatch.setattr(fp, "record_fill_in_one_transaction", _spy)
    return posted


def _resolve_to(monkeypatch, broker, *, isolated: bool):
    from api import trading

    async def _resolve(_user_id):
        return SimpleNamespace(broker=broker, isolated=isolated)

    monkeypatch.setattr(trading, "_resolve_account", _resolve)
    monkeypatch.setattr(trading, "app_state", SimpleNamespace(broker=broker, ws_manager=None))


def _user():
    return TokenPayload(sub=USER, role="trader")


@pytest.mark.asyncio
async def test_it_finds_a_position_held_by_an_async_broker(monkeypatch):
    """Pre-fix: None, because the coroutine was iterated rather than awaited."""
    from api import trading

    broker = _paper_broker()
    _resolve_to(monkeypatch, broker, isolated=True)
    position_id = broker.positions["XAUUSD"].id

    found = await trading._find_open_position(USER, position_id)

    assert found is not None, "an open position the broker holds must be found"
    assert found.entry_price == pytest.approx(2000.0)
    assert found.quantity == pytest.approx(2.0)


@pytest.mark.asyncio
async def test_it_returns_a_snapshot_the_broker_cannot_mutate(monkeypatch):
    """The paper broker mutates its Position objects in place on a partial close;
    a live reference would make the 'pre-close' record show post-close state."""
    from api import trading

    broker = _paper_broker()
    _resolve_to(monkeypatch, broker, isolated=True)
    position_id = broker.positions["XAUUSD"].id

    found = await trading._find_open_position(USER, position_id)
    broker.positions["XAUUSD"].quantity = 0.5

    assert found is not None
    assert found.quantity == pytest.approx(2.0), "the pre-close record must not follow the broker's later mutation"


@pytest.mark.asyncio
async def test_an_unknown_position_id_is_still_none(monkeypatch):
    from api import trading

    _resolve_to(monkeypatch, _paper_broker(), isolated=True)
    assert await trading._find_open_position(USER, "no-such-position") is None


@pytest.mark.asyncio
async def test_a_rest_close_of_a_paper_position_is_posted_with_its_entry_price(monkeypatch, spy):
    """End to end through the real `close_position` route. Pre-fix the pre-close
    record was None, so the close was refused 'entry price is unavailable' and
    the writer was never called."""
    from api import trading

    broker = _paper_broker()
    _resolve_to(monkeypatch, broker, isolated=True)
    position_id = broker.positions["XAUUSD"].id
    broker.update_market_price("XAUUSD", 2010.0)

    response = await trading.close_position(position_id, user=_user())

    assert response["accounting_state"] == "posted", response.get("accounting_error")
    (close,) = [p for p in spy if p.get("entry_type") == "trade_close"]
    assert close["entry_price"] == pytest.approx(2000.0)
    assert close["symbol"] == "XAUUSD"
    assert close["side"] == "SELL", "closing a long"
    assert close["realized_pnl"] == pytest.approx(20.0), "gross: 2 lots x 10"


@pytest.mark.asyncio
async def test_a_venue_close_answer_without_an_exit_price_is_not_posted_at_the_pre_close_mark(monkeypatch, spy):
    """The broker reported a P&L but no exit price. The pre-close mark is a guess,
    not an exit price, and must not be posted as one."""
    from api import trading

    venue = _AsyncVenue({"status": "closed", "realized_pnl": 10.0})
    _resolve_to(monkeypatch, venue, isolated=True)

    response = await trading.close_position("venue-pos-1", user=_user())

    assert response["accounting_state"] == "unconfirmed"
    assert not spy, f"nothing may be posted with a guessed exit price: {spy}"


@pytest.mark.asyncio
async def test_a_venue_close_answer_with_its_own_figures_is_posted_with_them(monkeypatch, spy):
    from api import trading

    venue = _AsyncVenue({"status": "closed", "realized_pnl": 7.5, "exit_price": 2007.5})
    _resolve_to(monkeypatch, venue, isolated=True)

    response = await trading.close_position("venue-pos-1", user=_user())

    assert response["accounting_state"] == "posted", response.get("accounting_error")
    (close,) = spy
    assert close["price"] == pytest.approx(2007.5)
    assert close["realized_pnl"] == pytest.approx(7.5)
    assert close["entry_price"] == pytest.approx(2000.0)


@pytest.mark.asyncio
async def test_shared_venue_close_all_never_posts_the_open_positions_zero_realized_pnl(monkeypatch, spy):
    """A bare True close answer carries no P&L. The pre-close Position's
    `realized_pnl` defaults to 0.0 and is NOT this close's result: posting it
    would book a losing or winning trade as flat."""
    from api import trading

    venue = _AsyncVenue(True)
    _resolve_to(monkeypatch, venue, isolated=False)
    monkeypatch.setattr(trading, "_owned_position_ids", lambda _user: {"venue-pos-1"})

    response = await trading.close_all_positions(user=_user())

    assert response["closed_positions"] == 1
    assert response["accounting_state"] == "unconfirmed"
    assert response["accounting_unrecorded_positions"] == ["venue-pos-1"]
    assert not spy, f"a close with no reported P&L must not be posted: {spy}"


@pytest.mark.asyncio
async def test_shared_venue_close_all_posts_the_figures_the_venue_reported(monkeypatch, spy):
    """Pre-fix the pre-close record was None, so this was 'unconfirmed' too."""
    from api import trading

    venue = _AsyncVenue({"status": "closed", "realized_pnl": -12.5, "exit_price": 1987.5})
    _resolve_to(monkeypatch, venue, isolated=False)
    monkeypatch.setattr(trading, "_owned_position_ids", lambda _user: {"venue-pos-1"})

    response = await trading.close_all_positions(user=_user())

    assert response["accounting_state"] == "posted", response
    (close,) = spy
    assert close["realized_pnl"] == pytest.approx(-12.5)
    assert close["price"] == pytest.approx(1987.5)
    assert close["entry_price"] == pytest.approx(2000.0)
    assert close["side"] == "SELL"
    assert close["pnl_basis"] == "net", "the venue's single P&L figure cannot be split into gross and fees"
