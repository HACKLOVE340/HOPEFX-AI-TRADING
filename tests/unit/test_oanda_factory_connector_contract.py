# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
The broker the factory hands out can place an order — for every registered name.

F61/F107's close-out tested ``AsyncOANDAConnector`` while ``BrokerFactory``
hands ``BROKER_TYPE=oanda`` the *synchronous* ``OANDAConnector`` — so for two
days "the adapter exists" was true of a class nothing in production
constructs, and every ``BROKER_TYPE=oanda`` deployment kept refusing at
startup. The lesson is in the first test: pin the factory's *product*, not a
name that happens to be aliased onto a good class.

The wire-contract tests run against a stubbed ``requests.Session`` — this file
has not spoken to OANDA either. Venue evidence on a practice account (via
``scripts/record_venue_evidence.py oanda``) is still the finding's remaining
half; what changed is that the connector it will exercise is now the one the
factory actually serves.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.unit

REQUIRED = ("place_market_order", "get_account_info", "get_positions")

CREDS = {"api_key": "x" * 40, "account_id": "101-001-1234567-001"}


def _connector() -> object:
    from brokers.oanda import OANDAConnector

    return OANDAConnector({**CREDS, "environment": "practice"})


def _capture_session(fill_response: dict) -> tuple[MagicMock, MagicMock]:
    """A stubbed session whose POST records the JSON body it was handed."""
    session = MagicMock()
    response = MagicMock()
    response.status_code = 200
    response.json.return_value = fill_response
    response.raise_for_status.return_value = None
    session.post.return_value = response
    return session, response


def _fill(units: int, price: str = "3301.25") -> dict:
    return {
        "orderFillTransaction": {
            "id": "4471",
            "price": price,
            "units": str(units),
            "tradeOpened": {"tradeID": "991"},
        }
    }


# ── 1. The factory's product ──────────────────────────────────────────────────


def test_the_class_the_factory_hands_oanda_satisfies_the_executor():
    """The pin that was missing. The 2026-11-04 close-out tested the async
    alias; startup checks THIS — whatever BrokerFactory resolves."""
    from brokers.factory import BrokerFactory

    BrokerFactory._ensure_registered()
    cls = BrokerFactory._brokers["oanda"]
    missing = [m for m in REQUIRED if not hasattr(cls, m)]
    assert not missing, (
        f"BrokerFactory resolves oanda to {cls.__name__}, missing {missing} — "
        "BROKER_TYPE=oanda refuses at startup (F61/F107)."
    )


def test_every_registered_broker_name_satisfies_the_executor():
    """The startup check, restated at the registry so a newly registered
    connector that cannot place an order fails here, by name, before it can
    be configured into a deployment."""
    from brokers.factory import BrokerFactory

    BrokerFactory._ensure_registered()
    incomplete = {
        name: cls.__name__ for name, cls in BrokerFactory._brokers.items() for m in REQUIRED if not hasattr(cls, m)
    }
    assert not incomplete, f"registered brokers missing the executor interface: {incomplete}"


def test_the_sync_connector_is_in_the_concrete_connector_sweep():
    """The autospec sweep collects BrokerConnector subclasses. On `object` as
    its base, OANDAConnector was invisible to it — the exact blind spot that
    let the factory product go unmeasured for two days."""
    from brokers.base import BrokerConnector
    from brokers.oanda import OANDAConnector

    assert issubclass(OANDAConnector, BrokerConnector)


# ── 2. The wire contract: side, quantity, identity, brackets ─────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("side", "units"),
    [("buy", 3), ("long", 3), ("sell", -3), ("short", -3)],
)
async def test_each_side_reaches_the_wire_signed_the_right_way(side, units):
    c = _connector()
    session, _ = _capture_session(_fill(units))
    c.session = session
    c.connected = True

    result = await c.place_market_order(symbol="XAU_USD", side=side, quantity=3, client_order_id="c1")

    assert result.status == "filled"
    body = session.post.call_args.kwargs["json"]["order"]
    assert body["units"] == str(units), f"{side!r} must post units {units}, posted {body['units']}"


@pytest.mark.asyncio
@pytest.mark.parametrize("side", ["", "b", "s", "BUY!", "OrderSide sideways", None, 7])
async def test_an_ambiguous_side_is_refused_before_any_wire_call(side):
    c = _connector()
    session, _ = _capture_session(_fill(3))
    c.session = session
    c.connected = True

    with pytest.raises(ValueError, match="Unrecognised order side") as exc:
        await c.place_market_order(symbol="XAU_USD", side=side, quantity=3)
    assert "Unrecognised order side" in str(exc.value)
    session.post.assert_not_called()


@pytest.mark.asyncio
async def test_an_enum_whose_str_is_OrderSide_SELL_is_a_sell():
    """The exact trap: an enum without .value stringifies as 'OrderSide.SELL',
    which _units would treat as a sell-by-default. Unwrapped, it IS a sell —
    but only because it was recognised, not assumed."""
    from enum import Enum

    class StubSide(Enum):
        SELL = "sell"

    c = _connector()
    session, _ = _capture_session(_fill(-2))
    c.session = session
    c.connected = True

    await c.place_market_order(symbol="XAU_USD", side=StubSide.SELL, quantity=2)
    body = session.post.call_args.kwargs["json"]["order"]
    assert body["units"] == "-2"


@pytest.mark.asyncio
@pytest.mark.parametrize(("qty", "units"), [(3.0, "3"), (2.6, "2"), (1.9, "1")])
async def test_fractional_quantities_round_down_to_units(qty, units):
    c = _connector()
    session, _ = _capture_session(_fill(int(units)))
    c.session = session
    c.connected = True

    await c.place_market_order(symbol="XAU_USD", side="buy", quantity=qty)
    body = session.post.call_args.kwargs["json"]["order"]
    assert body["units"] == units


@pytest.mark.asyncio
async def test_a_quantity_that_rounds_to_zero_is_rejected_not_posted():
    c = _connector()
    session, _ = _capture_session(_fill(1))
    c.session = session
    c.connected = True

    result = await c.place_market_order(symbol="XAU_USD", side="buy", quantity=0.3)
    assert result.status == "rejected"
    assert result.raw["reason"] == "no_fill_transaction"
    session.post.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", [0, -1, None, "lots"])
async def test_a_non_positive_or_unreadable_quantity_raises(bad):
    c = _connector()
    with pytest.raises(ValueError, match="quantity"):
        await c.place_market_order(symbol="XAU_USD", side="buy", quantity=bad)


@pytest.mark.asyncio
async def test_the_client_reference_reaches_clientExtensions_truncated_to_32():
    c = _connector()
    session, _ = _capture_session(_fill(1))
    c.session = session
    c.connected = True
    ref = "hopefx-" + "a" * 60

    await c.place_market_order(symbol="XAU_USD", side="buy", quantity=1, client_order_id=ref)
    body = session.post.call_args.kwargs["json"]["order"]
    assert body["clientExtensions"]["id"] == ref[:32]


@pytest.mark.asyncio
async def test_brackets_reach_the_wire_and_are_reported():
    c = _connector()
    session, _ = _capture_session(_fill(1))
    c.session = session
    c.connected = True

    result = await c.place_market_order(symbol="XAU_USD", side="buy", quantity=1, stop_loss=3290.0, take_profit=3320.0)
    body = session.post.call_args.kwargs["json"]["order"]
    assert body["stopLossOnFill"]["price"] == "3290.00000"
    assert body["takeProfitOnFill"]["price"] == "3320.00000"
    # A bracket that was asked for was placed — the claim F151 forbids faking.
    assert result.brackets_applied is True


# ── 3. The result contract ────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_a_fill_maps_to_a_market_order_result():
    from brokers.base import MarketOrderResult

    c = _connector()
    session, _ = _capture_session(_fill(12, price="3301.25"))
    c.session = session
    c.connected = True

    result = await c.place_market_order(symbol="XAU_USD", side="buy", quantity=12, client_order_id="c1")
    assert isinstance(result, MarketOrderResult)
    assert result.status == "filled"
    assert result.average_fill_price == 3301.25
    assert result.filled_quantity == 12
    assert result.order_id == "4471"


@pytest.mark.asyncio
async def test_not_connected_is_a_rejected_result_not_an_exception():
    c = _connector()  # never connected; session None
    result = await c.place_market_order(symbol="XAU_USD", side="buy", quantity=1)
    assert result.status == "rejected"
    assert result.raw["reason"] == "not_connected"
    assert result.average_fill_price == 0.0


@pytest.mark.asyncio
async def test_a_pending_creation_maps_to_pending():
    c = _connector()
    session, _ = _capture_session({"orderCreateTransaction": {"id": "4472"}})
    c.session = session
    c.connected = True

    result = await c.place_market_order(symbol="XAU_USD", side="buy", quantity=1)
    assert result.status == "pending"
    assert result.average_fill_price == 0.0


# ── 4. An ambiguous outcome is not a rejection ────────────────────────────────
# A timeout or reset after the POST left may mean OANDA accepted the order. The
# connector used to swallow it into ``None``, which ``place_market_order``
# reported as status "rejected" — the word that lets the order route free the
# Idempotency-Key and the executor read the attempt as proof nothing was placed.


def _raising_session(exc: BaseException) -> MagicMock:
    session = MagicMock()
    session.post.side_effect = exc
    return session


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exc_name",
    ["Timeout", "ReadTimeout", "ConnectionError"],
)
async def test_a_transport_failure_after_the_post_is_uncertain_not_rejected(exc_name):
    import requests

    c = _connector()
    c.session = _raising_session(getattr(requests.exceptions, exc_name)("boom"))
    c.connected = True

    result = await c.place_market_order(symbol="XAU_USD", side="buy", quantity=1, client_order_id="c-amb")
    assert result.status == "uncertain", result
    assert result.raw["status"] == "unknown"
    assert result.raw["client_ref"] == "c-amb"
    assert result.filled_quantity == 0.0
    assert c.session.post.call_count == 1


@pytest.mark.asyncio
async def test_an_unreadable_2xx_body_is_uncertain_not_rejected():
    c = _connector()
    session, response = _capture_session({})
    response.json.side_effect = ValueError("not json")
    c.session = session
    c.connected = True

    result = await c.place_market_order(symbol="XAU_USD", side="buy", quantity=1)
    assert result.status == "uncertain"


@pytest.mark.asyncio
async def test_an_http_error_answer_is_still_a_rejection():
    import requests

    c = _connector()
    session, response = _capture_session({})
    response.status_code = 400
    response.raise_for_status.side_effect = requests.exceptions.HTTPError("400", response=response)
    c.session = session
    c.connected = True

    result = await c.place_market_order(symbol="XAU_USD", side="buy", quantity=1)
    assert result.status == "rejected"
    assert result.raw["reason"] == "http_400"
