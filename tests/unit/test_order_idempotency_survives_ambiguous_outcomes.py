"""The idempotency key survives an ambiguous broker outcome (HFX-EXEC-005).

Audit 2026-11-10/11: ``POST /api/trading/orders`` claimed the ``Idempotency-Key``
before the broker call, and then released it on ANY exception — including a
timeout or connection reset after the venue had already accepted the order. The
client's retry with the same key then reached the broker again and opened a
second position.

Only a failure that PROVES the order was not submitted may free the key
(a gate refusal, a designed 409 stale-price refusal, any HTTP refusal raised
before the broker was asked). When the broker was asked and the outcome is
unknown — an unexpected exception from the broker call, or a failure while
recording a fill the broker may already have made — the key stays reserved, a
retry is refused with an explicit "outcome unknown" message, and nothing is sent
to the broker a second time until someone has checked the order's real state.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException, Response

from api.auth import TokenPayload

pytestmark = pytest.mark.unit

KEY = "idem-key-ambiguous-1"


@pytest.fixture(autouse=True)
def _clean_idempotency_store():
    from core import idempotency

    idempotency.reset_for_testing()
    yield
    idempotency.reset_for_testing()


@pytest.fixture
def harness(monkeypatch):
    """The real ``place_order`` with the gates stubbed and the broker call scripted."""
    from api import trading

    calls = SimpleNamespace(broker=0, record_fill=0)
    script = SimpleNamespace(broker_error=None, fill_error=None)

    async def _no_gate(gates, gate, awaitable_call):
        return None

    async def _broker(*_args, **_kwargs):
        calls.broker += 1
        if script.broker_error is not None:
            raise script.broker_error
        return SimpleNamespace(order_id="ord-1", status="filled", filled_quantity=1.0, filled_price=2000.0)

    async def _record_fill(order, result, user_id, *, pre_order_position=None):
        calls.record_fill += 1
        if script.fill_error is not None:
            raise script.fill_error
        return {"order_id": "ord-1", "status": "filled", "filled_quantity": 1.0, "filled_price": 2000.0}

    async def _no_risk_check(*_args, **_kwargs):
        return None

    monkeypatch.setattr(trading, "_run_gate", lambda gates, gate, fn: None)
    monkeypatch.setattr(trading, "_run_gate_async", _no_gate)
    monkeypatch.setattr(trading, "_apply_risk_checks", _no_risk_check)
    monkeypatch.setattr(trading, "_record_decision", lambda *a, **k: "dec-1")
    monkeypatch.setattr(trading, "_log_compliance", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_user_broker_call", _broker)
    monkeypatch.setattr(trading, "_record_fill", _record_fill)
    monkeypatch.setattr(
        trading,
        "risk_decision_ledger",
        lambda: SimpleNamespace(link_order=lambda *a, **k: True),
    )

    async def place(quantity: float = 1.0, key: str | None = KEY):
        order = trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=quantity)
        return await trading.place_order(
            order=order,
            response=Response(),
            user=TokenPayload(sub="idem-trader", role="trader"),
            _role=TokenPayload(sub="idem-trader", role="trader"),
            _rl=None,
            idempotency_key=key,
        )

    return SimpleNamespace(place=place, calls=calls, script=script)


# ---------------------------------------------------------------------------
# The defect: a retry after an ambiguous outcome reached the broker again
# ---------------------------------------------------------------------------


async def test_a_broker_exception_after_send_does_not_free_the_key(harness):
    harness.script.broker_error = ConnectionResetError("connection reset after the venue accepted the order")

    with pytest.raises(HTTPException) as first:
        await harness.place()
    assert harness.calls.broker == 1
    assert first.value.status_code == 502
    assert "unknown" in str(first.value.detail).lower()

    # The client retries with the same key. It must NOT reach the broker again.
    harness.script.broker_error = None
    with pytest.raises(HTTPException) as retry:
        await harness.place()

    assert harness.calls.broker == 1, "the retry reached the broker: a second order may now exist"
    assert retry.value.status_code == 409
    detail = str(retry.value.detail).lower()
    assert "unknown" in detail and "do not" in detail


async def test_the_retry_after_an_ambiguous_broker_exception_is_never_sent_to_the_broker_again(harness):
    """The money property on its own: however the API answers, the broker is asked ONCE."""
    harness.script.broker_error = TimeoutError("response lost after the venue accepted the order")

    with pytest.raises(HTTPException):
        await harness.place()
    harness.script.broker_error = None
    with pytest.raises(HTTPException):
        await harness.place()

    assert harness.calls.broker == 1, "a second order may now exist at the venue"


async def test_a_failure_recording_a_fill_the_broker_made_does_not_free_the_key(harness):
    """The broker already answered; the order may exist even though we failed to record it."""
    harness.script.fill_error = RuntimeError("could not write the fill")

    with pytest.raises(HTTPException) as first:
        await harness.place()
    assert harness.calls.broker == 1
    assert first.value.status_code == 502

    harness.script.fill_error = None
    with pytest.raises(HTTPException) as retry:
        await harness.place()

    assert harness.calls.broker == 1
    assert retry.value.status_code == 409


# ---------------------------------------------------------------------------
# Even a known refusal leaves the durable order ID reserved for reconciliation
# ---------------------------------------------------------------------------


async def test_a_refusal_after_journaling_cannot_reuse_the_order_id(harness):
    harness.script.broker_error = HTTPException(status_code=503, detail="Broker not initialised.")

    with pytest.raises(HTTPException):
        await harness.place()
    assert harness.calls.broker == 1

    harness.script.broker_error = None
    with pytest.raises(HTTPException) as retry:
        await harness.place()
    assert retry.value.status_code == 409
    assert "reconcil" in str(retry.value.detail).lower()
    assert harness.calls.broker == 1


async def test_a_stale_price_refusal_keeps_the_durable_order_id(harness):
    from brokers.paper_trading import StalePriceError

    harness.script.broker_error = StalePriceError("no live feed tick received")

    with pytest.raises(HTTPException) as first:
        await harness.place()
    assert first.value.status_code == 409

    harness.script.broker_error = None
    with pytest.raises(HTTPException) as retry:
        await harness.place()
    assert retry.value.status_code == 409
    assert harness.calls.broker == 1


# ---------------------------------------------------------------------------
# Unchanged behaviour, pinned
# ---------------------------------------------------------------------------


async def test_a_success_is_replayed_not_re_executed(harness):
    first = await harness.place()
    second = await harness.place()

    assert harness.calls.broker == 1
    assert second == first


# ---------------------------------------------------------------------------
# The store: an unknown outcome blocks, and an operator can resolve it
# ---------------------------------------------------------------------------


class TestMarkUnknown:
    BODY = {"symbol": "XAUUSD", "side": "buy", "quantity": 1.0}

    def test_begin_refuses_a_key_whose_outcome_is_unknown(self):
        from core import idempotency as idem

        assert idem.begin("u1", "k1", self.BODY) is None
        idem.mark_unknown("u1", "k1", self.BODY)

        with pytest.raises(idem.IdempotencyConflict) as excinfo:
            idem.begin("u1", "k1", self.BODY)

        message = str(excinfo.value).lower()
        assert "unknown" in message and "do not" in message

    def test_an_unknown_outcome_is_not_an_in_flight_message(self):
        """'Retry shortly' is exactly the wrong advice for an unknown outcome."""
        from core import idempotency as idem

        idem.begin("u1", "k2", self.BODY)
        idem.mark_unknown("u1", "k2", self.BODY)

        with pytest.raises(idem.IdempotencyConflict) as excinfo:
            idem.begin("u1", "k2", self.BODY)

        assert "retry shortly" not in str(excinfo.value).lower()

    def test_release_after_verification_makes_the_key_usable_again(self):
        from core import idempotency as idem

        idem.begin("u1", "k3", self.BODY)
        idem.mark_unknown("u1", "k3", self.BODY)
        idem.release("u1", "k3")

        assert idem.begin("u1", "k3", self.BODY) is None

    def test_a_different_body_under_an_unknown_key_is_still_a_reuse_error(self):
        from core import idempotency as idem

        idem.begin("u1", "k4", self.BODY)
        idem.mark_unknown("u1", "k4", self.BODY)

        with pytest.raises(idem.IdempotencyKeyReused):
            idem.begin("u1", "k4", {**self.BODY, "quantity": 5.0})


async def test_definitive_broker_rejection_keeps_400_but_journal_id_is_reserved(harness):
    """`_record_fill` raises 400 when the broker answered "rejected": the order is not live."""
    harness.script.fill_error = HTTPException(status_code=400, detail="Order rejected: insufficient margin")

    with pytest.raises(HTTPException) as first:
        await harness.place()
    assert first.value.status_code == 400

    harness.script.fill_error = None
    with pytest.raises(HTTPException) as retry:
        await harness.place()
    assert retry.value.status_code == 409
    assert harness.calls.broker == 1


async def test_store_failure_before_reservation_refuses_without_broker_call(harness, monkeypatch):
    from core import idempotency as idem

    monkeypatch.setattr(idem, "redis_available", lambda: True)
    monkeypatch.setattr(idem, "begin", lambda *_: (_ for _ in ()).throw(idem.IdempotencyUnavailable("down")))
    with pytest.raises(HTTPException) as caught:
        await harness.place()
    assert caught.value.status_code == 503
    assert harness.calls.broker == 0


async def test_failure_to_mark_unknown_keeps_reconciliation_warning(harness, monkeypatch):
    from core import idempotency as idem

    harness.script.broker_error = ConnectionResetError("response lost")
    monkeypatch.setattr(idem, "mark_unknown", lambda *_: (_ for _ in ()).throw(idem.IdempotencyUnavailable("down")))
    with pytest.raises(HTTPException) as caught:
        await harness.place()
    assert caught.value.status_code == 502
    assert "reconcile" in str(caught.value.detail).lower()
    assert "do not" in str(caught.value.detail).lower()
    assert harness.calls.broker == 1


async def test_failure_to_record_completed_result_requires_reconciliation(harness, monkeypatch):
    from core import idempotency as idem

    monkeypatch.setattr(idem, "complete", lambda *_: (_ for _ in ()).throw(idem.IdempotencyUnavailable("down")))
    with pytest.raises(HTTPException) as caught:
        await harness.place()
    assert caught.value.status_code == 502
    assert "reconcil" in str(caught.value.detail).lower()
    assert "do not resubmit" in str(caught.value.detail).lower()
    assert harness.calls.broker == 1


async def test_lost_idempotency_cache_cannot_resubmit_an_existing_journal_id(harness):
    from core import idempotency as idem

    first = await harness.place()
    assert first["order_id"] == "ord-1"
    idem.reset_for_testing()  # simulate loss of replay cache, not of the SQL journal
    with pytest.raises(HTTPException) as retry:
        await harness.place()
    assert retry.value.status_code == 409
    assert "reconcil" in str(retry.value.detail).lower()
    assert harness.calls.broker == 1


async def test_old_rest_worker_cannot_complete_a_replacement_claim(harness, monkeypatch):
    import fakeredis

    from api import trading
    from core import idempotency as idem

    redis = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(idem, "_redis", lambda: redis)
    monkeypatch.setattr(idem, "redis_available", lambda: True)
    body = trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=1.0).model_dump()
    full = idem._full_key("idem-trader", KEY)

    async def replace_before_completion(order, result, user_id, *, pre_order_position=None):
        redis.delete(full)  # simulate external deletion/eviction after the send
        assert idem.begin(user_id, KEY, body, "replacement-owner") is None
        return {"order_id": "old-order", "status": "filled"}

    monkeypatch.setattr(trading, "_record_fill", replace_before_completion)
    with pytest.raises(HTTPException) as caught:
        await harness.place()
    assert caught.value.status_code == 502
    assert "reconcil" in str(caught.value.detail).lower()
    assert harness.calls.broker == 1
    with pytest.raises(idem.IdempotencyConflict):
        idem.begin("idem-trader", KEY, body)
    idem.complete("idem-trader", KEY, body, {"order_id": "new-order"}, "replacement-owner")
    assert idem.begin("idem-trader", KEY, body) == {"order_id": "new-order"}
