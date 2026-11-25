"""An ambiguous order outcome is reported as unknown and can be reconciled by client id.

Two gaps on ``POST /api/trading/orders`` (``place_order_for_user``), found
2026-11-25:

1. **No client order id reached the broker.** ``_route_to_broker`` called
   ``place_market_order(symbol, side, quantity)`` with no ``client_order_id``, so
   the async OANDA adapter minted a random one the route never saw and the
   factory's ``OANDAConnector`` sent no ``clientExtensions`` at all. The route's
   intent journal recorded the Idempotency-Key, which is not what the venue
   holds, so an ambiguous order could not be looked up by the id it was sent
   with. The route now derives one id (at most 32 characters, scoped to the
   user, random without a key), journals it and passes it to the broker, and
   the OANDA connector always puts a client id on the wire.

2. **An uncertain fill was stored as a completed request and returned 200/201.**
   ``_record_fill`` answers ``status: "uncertain"`` when the broker's reply does
   not prove a fill (``MarketOrderResult.status == "uncertain"``, an adapter's
   ``"unknown"``, a fill with no id or price). The lifecycle then called
   ``core.idempotency.complete`` and returned it as a success-shaped body. The
   route now marks the key UNKNOWN (``core.idempotency.mark_unknown``) and
   answers 502, naming the client order id to reconcile; a retry with that key
   is refused until an operator has checked the order.

Nothing here has spoken to OANDA: the wire tests use a stubbed session.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException, Response

from api.auth import TokenPayload

pytestmark = pytest.mark.unit

KEY = "idem-key-uncertain-1"


@pytest.fixture(autouse=True)
def _clean_idempotency_store():
    from core import idempotency

    idempotency.reset_for_testing()
    yield
    idempotency.reset_for_testing()


@pytest.fixture
def harness(monkeypatch):
    """The real lifecycle, ``_route_to_broker`` and ``_record_fill``; gates stubbed, broker scripted."""
    from api import trading
    from brokers.base import MarketOrderResult

    calls = SimpleNamespace(broker=[], journal=[], linked=[])
    script = SimpleNamespace(
        result=MarketOrderResult(order_id="venue-1", average_fill_price=2000.0, filled_quantity=1.0, status="filled")
    )

    async def _broker(user_id, method_name, *args, **kwargs):
        calls.broker.append({"user": user_id, "method": method_name, **kwargs})
        return script.result

    async def _no_gate(gates, gate, awaitable_call):
        return None

    async def _no_risk_check(*_args, **_kwargs):
        return None

    async def _no_position(*_args, **_kwargs):
        return None

    async def _fill_effects(order, result, user_id, *, pre_order_position=None):
        return {"status": "success", "order_id": str(result.order_id), "filled_quantity": 1.0, "filled_price": 2000.0}

    real_record_fill = trading._record_fill

    async def _record_fill(order, result, user_id, *, pre_order_position=None):
        # The real classifier decides "uncertain"; only a verified fill skips the
        # notification side effects, which this file does not test.
        if str(getattr(result, "status", "")) == "filled" and getattr(result, "order_id", ""):
            return await _fill_effects(order, result, user_id)
        return await real_record_fill(order, result, user_id, pre_order_position=pre_order_position)

    monkeypatch.setattr(trading, "_run_gate", lambda gates, gate, fn: None)
    monkeypatch.setattr(trading, "_run_gate_async", _no_gate)
    monkeypatch.setattr(trading, "_apply_risk_checks", _no_risk_check)
    monkeypatch.setattr(trading, "_record_decision", lambda *a, **k: "dec-1")
    monkeypatch.setattr(trading, "_log_compliance", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_journal_write_order_intent", lambda user, intent: calls.journal.append(intent))
    monkeypatch.setattr(trading, "_find_open_position_by_symbol", _no_position)
    monkeypatch.setattr(trading, "_user_broker_call", _broker)
    monkeypatch.setattr(trading, "_record_fill", _record_fill)
    monkeypatch.setattr(
        trading,
        "risk_decision_ledger",
        lambda: SimpleNamespace(link_order=lambda *a, **k: calls.linked.append(a) or True),
    )

    async def place(key: str | None = KEY, sub: str = "uncertain-trader"):
        order = trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=1.0)
        return await trading.place_order(
            order=order,
            response=Response(),
            user=TokenPayload(sub=sub, role="trader"),
            _role=TokenPayload(sub=sub, role="trader"),
            _rl=None,
            idempotency_key=key,
        )

    return SimpleNamespace(place=place, calls=calls, script=script)


# ---------------------------------------------------------------------------
# 1. One client order id: journalled, sent, and bounded
# ---------------------------------------------------------------------------


async def test_the_broker_is_given_the_client_order_id_the_route_journals(harness):
    await harness.place()

    assert len(harness.calls.broker) == 1
    sent = harness.calls.broker[0].get("client_order_id")
    assert sent, "place_market_order was called without a client_order_id: the venue order cannot be looked up"
    assert len(sent) <= 32, f"{sent!r} is longer than the 32 characters the OANDA adapters keep"
    assert len(harness.calls.journal) == 1
    intent = harness.calls.journal[0]
    assert intent["client_order_id"] == sent and intent["id"] == sent, (intent, sent)
    assert intent["idempotency_key"] == KEY


async def test_the_client_order_id_is_stable_per_user_and_key_and_scoped_by_user(harness):
    await harness.place(key="k-1", sub="user-a")
    await harness.place(key="k-2", sub="user-a")
    await harness.place(key="k-1", sub="user-b")
    a1, a2, b1 = (c["client_order_id"] for c in harness.calls.broker)

    from api import trading

    assert trading._venue_client_order_id("user-a", "k-1") == a1
    assert a1 != a2, "two keys of one user produced the same venue id"
    assert a1 != b1, "two users with the same key share a venue id on a single-account venue"


async def test_without_a_key_every_order_gets_its_own_client_order_id(harness):
    await harness.place(key=None)
    await harness.place(key=None)
    ids = [c["client_order_id"] for c in harness.calls.broker]
    assert all(ids) and len(set(ids)) == 2, ids
    assert all(len(i) <= 32 for i in ids), ids


# ---------------------------------------------------------------------------
# 2. An uncertain outcome is a 502 and keeps the key reserved
# ---------------------------------------------------------------------------


def _uncertain_results():
    from brokers.base import MarketOrderResult

    return {
        "market_order_result_uncertain": MarketOrderResult(
            order_id="", average_fill_price=0.0, filled_quantity=0.0, status="uncertain"
        ),
        "adapter_dict_unknown": {"status": "unknown", "reason": "max_retries:timeout", "broker": "oanda"},
        "filled_without_a_price": {"order_id": "venue-2", "status": "filled", "filled_quantity": 1.0},
    }


@pytest.mark.parametrize("case", sorted(_uncertain_results()))
async def test_an_uncertain_broker_outcome_is_502_and_refuses_the_retry(harness, case):
    harness.script.result = _uncertain_results()[case]

    with pytest.raises(HTTPException) as first:
        await harness.place()
    assert first.value.status_code == 502, first.value.detail
    detail = str(first.value.detail)
    assert "unknown" in detail.lower()
    sent = harness.calls.broker[0]["client_order_id"]
    assert sent in detail, f"the 502 does not name the client order id {sent!r} to reconcile: {detail}"
    assert harness.calls.linked == [], "an unverified order was linked to its decision as if placed"

    with pytest.raises(HTTPException) as retry:
        await harness.place()
    assert len(harness.calls.broker) == 1, "the retry reached the broker: a second order may now exist"
    assert retry.value.status_code == 409
    assert "unknown" in str(retry.value.detail).lower()


async def test_the_key_is_marked_unknown_not_completed(harness):
    from api import trading
    from core import idempotency

    harness.script.result = _uncertain_results()["market_order_result_uncertain"]
    with pytest.raises(HTTPException):
        await harness.place()

    same_body = trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=1.0).model_dump()
    with pytest.raises(idempotency.IdempotencyConflict) as again:
        idempotency.begin("uncertain-trader", KEY, same_body)
    assert "unknown" in str(again.value).lower()


async def test_an_uncertain_outcome_without_a_key_is_still_502(harness):
    harness.script.result = _uncertain_results()["adapter_dict_unknown"]
    with pytest.raises(HTTPException) as exc:
        await harness.place(key=None)
    assert exc.value.status_code == 502


async def test_a_verified_fill_still_completes_the_key(harness):
    first = await harness.place()
    second = await harness.place()
    assert first["status"] == "success"
    assert second == first
    assert len(harness.calls.broker) == 1, "a completed key must replay, not resend"


# ---------------------------------------------------------------------------
# 3. The OANDA connector the factory hands out always sends a client id
# ---------------------------------------------------------------------------


def _connector():
    from brokers.oanda import OANDAConnector

    c = OANDAConnector({"api_key": "x" * 40, "account_id": "101-001-1234567-001", "environment": "practice"})
    session = MagicMock()
    response = MagicMock()
    response.json.return_value = {"orderFillTransaction": {"id": "9", "price": "3300.0", "units": "1"}}
    response.raise_for_status.return_value = None
    session.post.return_value = response
    c.session = session
    c.connected = True
    return c, session


async def test_the_connector_sends_a_client_id_even_when_the_caller_gave_none():
    c, session = _connector()
    await c.place_market_order(symbol="XAU_USD", side="buy", quantity=1)
    order = session.post.call_args.kwargs["json"]["order"]
    cid = order.get("clientExtensions", {}).get("id")
    assert cid and len(cid) <= 32, order


async def test_the_connector_sync_place_order_sends_a_client_id_too():
    from brokers.base import OrderSide

    c, session = _connector()
    c.place_order("XAU_USD", OrderSide.BUY, 1)
    order = session.post.call_args.kwargs["json"]["order"]
    assert order.get("clientExtensions", {}).get("id"), order


async def test_an_ambiguous_connector_outcome_names_the_client_id_it_sent():
    import requests

    c, session = _connector()
    session.post.side_effect = requests.exceptions.ReadTimeout("lost")
    result = await c.place_market_order(symbol="XAU_USD", side="buy", quantity=1)
    sent = session.post.call_args.kwargs["json"]["order"]["clientExtensions"]["id"]
    assert result.status == "uncertain"
    assert result.raw["client_ref"] == sent, "the uncertain result does not say which client id to reconcile"


async def test_the_connector_can_look_an_order_up_by_its_client_id():
    c, session = _connector()
    got = MagicMock()
    got.json.return_value = {"order": {"id": "9", "instrument": "XAU_USD", "units": "1", "state": "FILLED"}}
    got.raise_for_status.return_value = None
    session.get.return_value = got

    order = await c.get_order_by_client_id("hopefx-abc")
    url = session.get.call_args.args[0]
    assert url.endswith("/orders/@hopefx-abc"), url
    assert order is not None and str(order.id) == "9"
