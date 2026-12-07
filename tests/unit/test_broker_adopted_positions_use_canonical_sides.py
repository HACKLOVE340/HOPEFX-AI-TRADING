"""Broker-adopted positions use the canonical BUY/SELL side (HFX-POS-012/013, HFX-EXEC-009, HFX-RECON-003).

Audit 2026-11-11: ``PositionManager._position_from_broker`` stored the literal
strings ``"long"`` / ``"short"`` in ``Position.side``, but ``close_position`` and
``get_unrealized_pnl`` treat only the exact string ``"BUY"`` as long — every other
value takes the SELL formula. A broker-only LONG adopted at restart was therefore
valued as a SHORT: realised and unrealised P&L had the wrong sign and risk read
the opposite exposure.

The same function defaulted a missing side to long and a missing quantity or
entry price to ``0.0``, so a malformed broker record became a valid-looking
zero-basis long. A missing field is not proof of a zero holding. And
``_reconcile_with_broker`` updated only the quantity of an existing position, so a
position that was reversed or re-priced while the process was down kept its stale
side and entry basis.
"""

from __future__ import annotations

import math
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


class _Broker:
    def __init__(self, live):
        self._live = live

    async def get_positions(self):
        return self._live


def _record(symbol="EUR_USD", side="long", quantity=2.0, entry_price=100.0):
    return {"symbol": symbol, "side": side, "quantity": quantity, "entry_price": entry_price}


async def _adopt(records):
    from execution.position_manager import PositionManager

    pm = PositionManager()
    reconciled = await pm._reconcile_with_broker({}, _Broker(records))
    pm._positions.update(reconciled)
    return pm, reconciled


# ---------------------------------------------------------------------------
# The side vocabulary
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("raw", ["long", "LONG", "Long", "buy", "BUY", " buy "])
async def test_every_long_spelling_is_adopted_as_buy(raw):
    _, out = await _adopt([_record(side=raw)])

    assert out["EUR_USD"].side == "BUY"


@pytest.mark.parametrize("raw", ["short", "SHORT", "sell", "SELL", "Sell"])
async def test_every_short_spelling_is_adopted_as_sell(raw):
    _, out = await _adopt([_record(side=raw)])

    assert out["EUR_USD"].side == "SELL"


async def test_an_order_side_enum_object_is_adopted_with_the_right_side():
    from brokers.base import OrderSide

    for side, expected in ((OrderSide.BUY, "BUY"), (OrderSide.SELL, "SELL")):
        record = SimpleNamespace(symbol="XAU_USD", side=side, quantity=1.0, entry_price=2000.0, id="t1")
        _, out = await _adopt([record])
        assert out["XAU_USD"].side == expected


# ---------------------------------------------------------------------------
# Money: the sign of P&L for a position the process did not open itself
# ---------------------------------------------------------------------------


async def test_an_adopted_long_makes_money_when_price_rises():
    pm, _ = await _adopt([_record(side="long", quantity=2.0, entry_price=100.0)])

    pm._positions["EUR_USD"].last_price = 110.0
    assert pm.get_unrealized_pnl()["EUR_USD"] == pytest.approx(20.0)

    result = await pm.close_position("EUR_USD", fill_price=110.0)
    assert result.realized_pnl == pytest.approx(20.0)


async def test_an_adopted_short_makes_money_when_price_falls():
    pm, _ = await _adopt([_record(side="short", quantity=2.0, entry_price=100.0)])

    pm._positions["EUR_USD"].last_price = 90.0
    assert pm.get_unrealized_pnl()["EUR_USD"] == pytest.approx(20.0)

    result = await pm.close_position("EUR_USD", fill_price=90.0)
    assert result.realized_pnl == pytest.approx(20.0)


async def test_an_adopted_long_loses_money_when_price_falls():
    pm, _ = await _adopt([_record(side="long", quantity=1.0, entry_price=100.0)])

    result = await pm.close_position("EUR_USD", fill_price=95.0)

    assert result.realized_pnl == pytest.approx(-5.0)


# ---------------------------------------------------------------------------
# A malformed broker record is not a valid-looking position
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("side", [None, "", "flat", "unknown", 3, object()])
async def test_an_unknown_side_is_not_defaulted_to_long(side):
    pm, out = await _adopt([_record(side=side)])

    assert "EUR_USD" not in out, f"side {side!r} was adopted as {out['EUR_USD'].side!r}"
    assert [r["symbol"] for r in pm.unadopted_broker_positions()] == ["EUR_USD"]


@pytest.mark.parametrize("quantity", [None, 0, 0.0, -1.0, math.nan, math.inf, "abc", True])
async def test_a_missing_or_invalid_quantity_is_not_adopted_as_zero(quantity):
    pm, out = await _adopt([_record(quantity=quantity)])

    assert "EUR_USD" not in out
    assert pm.unadopted_broker_positions()


@pytest.mark.parametrize("entry", [None, 0, 0.0, -2.0, math.nan, math.inf, "abc"])
async def test_a_missing_or_invalid_entry_price_is_not_adopted_at_zero_basis(entry):
    pm, out = await _adopt([_record(entry_price=entry)])

    assert "EUR_USD" not in out
    assert pm.unadopted_broker_positions()


async def test_one_bad_record_does_not_hide_a_good_one():
    pm, out = await _adopt([_record(symbol="BAD", side="flat"), _record(symbol="GOOD", side="short")])

    assert set(out) == {"GOOD"}
    assert out["GOOD"].side == "SELL"
    assert [r["symbol"] for r in pm.unadopted_broker_positions()] == ["BAD"]


async def test_a_clean_reconcile_reports_nothing_unadopted():
    pm, _ = await _adopt([_record()])

    assert pm.unadopted_broker_positions() == []


# ---------------------------------------------------------------------------
# An existing position is reconciled on side and basis, not only quantity
# ---------------------------------------------------------------------------


def _persisted(side="BUY", quantity=1.0, entry_price=100.0):
    from execution.position_manager import Position

    return Position(
        position_id="p1",
        symbol="EUR_USD",
        side=side,
        quantity=quantity,
        entry_price=entry_price,
        strategy_id="test",
    )


async def test_a_position_reversed_while_down_takes_the_brokers_side():
    from execution.position_manager import PositionManager

    pm = PositionManager()
    out = await pm._reconcile_with_broker(
        {"EUR_USD": _persisted(side="BUY")}, _Broker([_record(side="short", quantity=1.0, entry_price=100.0)])
    )

    assert out["EUR_USD"].side == "SELL"


async def test_a_repriced_position_takes_the_brokers_entry_basis():
    from execution.position_manager import PositionManager

    pm = PositionManager()
    out = await pm._reconcile_with_broker(
        {"EUR_USD": _persisted(entry_price=100.0)}, _Broker([_record(side="long", quantity=1.0, entry_price=103.5)])
    )

    assert out["EUR_USD"].entry_price == pytest.approx(103.5)


async def test_an_unchanged_position_is_left_alone():
    from execution.position_manager import PositionManager

    pm = PositionManager()
    out = await pm._reconcile_with_broker(
        {"EUR_USD": _persisted(side="BUY", quantity=1.0, entry_price=100.0)},
        _Broker([_record(side="buy", quantity=1.0, entry_price=100.0)]),
    )

    assert (out["EUR_USD"].side, out["EUR_USD"].quantity, out["EUR_USD"].entry_price) == ("BUY", 1.0, 100.0)


async def test_a_record_without_side_or_entry_does_not_overwrite_a_good_position():
    """The broker view may omit fields; absence must not erase what we know."""
    from execution.position_manager import PositionManager

    pm = PositionManager()
    out = await pm._reconcile_with_broker(
        {"EUR_USD": _persisted(side="SELL", entry_price=100.0)},
        _Broker([{"symbol": "EUR_USD", "quantity": 1.0}]),
    )

    assert out["EUR_USD"].side == "SELL"
    assert out["EUR_USD"].entry_price == 100.0
