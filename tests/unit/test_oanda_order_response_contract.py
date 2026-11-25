"""OANDA order POST: the response/retry contract of ``_post_order_with_retry``.

No network and no credentials: the broker's aiohttp-style session is replaced by a
scripted fake that records every POST. Every case asserts HOW MANY POSTs were
sent, because the invariant that protects against a double live order is that a
definitive answer (fill, refusal, duplicate id) never leads to a second POST.

Audit mutant M12 (removing the ``DUPLICATE_CLIENT_ORDER_ID`` branch) survived
because none of this code ran under test.
"""

from __future__ import annotations

from typing import Any

import pytest

import brokers.oanda as oanda_mod
from brokers.oanda import OandaBroker

pytestmark = pytest.mark.unit


class _Resp:
    def __init__(self, status: int, body: Any):
        self.status = status
        self._body = body

    async def json(self):
        if isinstance(self._body, BaseException):
            raise self._body
        return self._body


class _Ctx:
    def __init__(self, step):
        self._step = step

    async def __aenter__(self):
        if isinstance(self._step, BaseException):
            raise self._step
        return self._step

    async def __aexit__(self, *exc):
        return False


class _Session:
    """Replies are consumed in order; the last one repeats if POSTs outnumber them."""

    def __init__(self, *steps):
        self.steps = list(steps)
        self.posts: list[dict] = []

    def post(self, url, json=None, **_kw):
        self.posts.append({"url": url, "json": json})
        idx = min(len(self.posts) - 1, len(self.steps) - 1)
        return _Ctx(self.steps[idx])


def _broker(session) -> OandaBroker:
    b = OandaBroker({"api_key": "k", "account_id": "001-001-1", "environment": "practice"})
    b._session = session
    b._account_id = "001-001-1"
    b._token = "k"
    b._base_url = "https://api-fxpractice.oanda.com"
    b.connected = True
    return b


@pytest.fixture(autouse=True)
def _fast_retries(monkeypatch):
    monkeypatch.setattr(oanda_mod, "_MAX_RETRIES", 3)
    monkeypatch.setattr(oanda_mod, "_RETRY_BACKOFF", 0.0)


def _fill(units="1", price="2350.50"):
    return {
        "orderFillTransaction": {
            "orderID": "77",
            "price": price,
            "units": units,
            "tradeOpened": {"tradeID": "88", "price": price},
        }
    }


async def _place(session, order_id="cli-ref-1"):
    b = _broker(session)
    out = await b.place_order(
        {"symbol": "XAU_USD", "direction": "long", "quantity": 1, "order_type": "MARKET", "order_id": order_id}
    )
    return out


# --- success ---------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_201_fill_is_one_post_and_filled():
    s = _Session(_Resp(201, _fill()))
    out = await _place(s)
    assert len(s.posts) == 1
    assert out["status"] == "filled"
    assert out["fill_price"] == 2350.50
    assert out["client_ref"] == "cli-ref-1"


@pytest.mark.asyncio
async def test_the_client_order_id_rides_on_every_post():
    s = _Session(_Resp(500, {"errorCode": "X", "errorMessage": "boom"}), _Resp(201, _fill()))
    await _place(s, order_id="stable-ref")
    assert len(s.posts) == 2
    ids = {p["json"]["order"]["clientExtensions"]["id"] for p in s.posts}
    assert ids == {"stable-ref"}, "a retry must reuse the same client id so the venue can de-duplicate"


# --- non-retryable refusals: exactly one POST ----------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "code",
    ["INSUFFICIENT_MARGIN", "ACCOUNT_NOT_TRADEABLE", "INSTRUMENT_NOT_TRADEABLE", "UNITS_LIMIT_EXCEEDED"],
)
async def test_a_definitive_rejection_is_one_post_and_rejected_with_the_code(code):
    s = _Session(_Resp(400, {"errorCode": code, "errorMessage": "refused by venue"}))
    out = await _place(s)
    assert len(s.posts) == 1, "a refusal must never be followed by a second POST"
    assert out["status"] == "rejected"
    assert out["reason"] == f"{code}:refused by venue"


# --- duplicate client order id (audit mutant M12) --------------------------------------


@pytest.mark.asyncio
async def test_duplicate_client_order_id_is_pending_and_never_resent():
    s = _Session(_Resp(400, {"errorCode": "DUPLICATE_CLIENT_ORDER_ID", "errorMessage": "dup"}))
    out = await _place(s, order_id="dup-ref")
    assert len(s.posts) == 1, "a duplicate id means the first POST was accepted; resending risks a second order"
    assert out["status"] == "pending"
    assert out["reason"] == "duplicate_client_ref"
    assert out["order_id"] == "dup-ref"
    assert out["status"] not in ("filled", "rejected")


@pytest.mark.asyncio
async def test_duplicate_after_a_server_error_stops_retrying_at_once():
    s = _Session(
        _Resp(503, {"errorCode": "SERVICE_UNAVAILABLE", "errorMessage": "try later"}),
        _Resp(400, {"errorCode": "DUPLICATE_CLIENT_ORDER_ID", "errorMessage": "dup"}),
        _Resp(201, _fill()),  # must never be reached
    )
    out = await _place(s)
    assert len(s.posts) == 2
    assert out["status"] == "pending"
    assert out["reason"] == "duplicate_client_ref"


@pytest.mark.asyncio
async def test_duplicate_after_a_timeout_stops_retrying_at_once():
    s = _Session(TimeoutError(), _Resp(400, {"errorCode": "DUPLICATE_CLIENT_ORDER_ID", "errorMessage": "dup"}))
    out = await _place(s)
    assert len(s.posts) == 2
    assert out["status"] == "pending"


# --- 5xx: retry, then success or exhaustion ----------------------------------------------


@pytest.mark.asyncio
async def test_5xx_then_success_retries_and_fills():
    s = _Session(
        _Resp(500, {"errorCode": "INTERNAL", "errorMessage": "oops"}),
        _Resp(502, {"errorCode": "BAD_GATEWAY", "errorMessage": "oops"}),
        _Resp(201, _fill()),
    )
    out = await _place(s)
    assert len(s.posts) == 3
    assert out["status"] == "filled"


@pytest.mark.asyncio
async def test_5xx_retry_exhaustion_is_bounded_and_reports_max_retries():
    s = _Session(_Resp(500, {"errorCode": "INTERNAL", "errorMessage": "down"}))
    out = await _place(s)
    assert len(s.posts) == 3, "exactly _MAX_RETRIES POSTs, never more"
    assert out["status"] != "filled"
    assert out["reason"] == "max_retries:INTERNAL:down"


@pytest.mark.asyncio
async def test_max_retries_one_means_a_single_post(monkeypatch):
    monkeypatch.setattr(oanda_mod, "_MAX_RETRIES", 1)
    s = _Session(_Resp(500, {"errorCode": "INTERNAL", "errorMessage": "down"}))
    out = await _place(s)
    assert len(s.posts) == 1
    assert out["reason"].startswith("max_retries:")


@pytest.mark.asyncio
async def test_a_5xx_with_a_non_json_body_is_retried_and_never_reported_filled():
    s = _Session(_Resp(502, ValueError("not json")), _Resp(201, _fill()))
    out = await _place(s)
    assert len(s.posts) == 2
    assert out["status"] == "filled"


@pytest.mark.asyncio
async def test_a_non_json_body_on_every_attempt_exhausts_without_a_fill():
    s = _Session(_Resp(502, ValueError("not json")))
    out = await _place(s)
    assert len(s.posts) == 3
    assert out["status"] != "filled"
    assert out["reason"] == "max_retries:order_error"


# --- fill-parsing guards (a 2xx that is not a usable fill) ---------------------------------


@pytest.mark.asyncio
async def test_a_201_fill_missing_price_is_rejected_not_filled():
    body = {"orderFillTransaction": {"units": "1"}}
    s = _Session(_Resp(201, body))
    out = await _place(s)
    assert len(s.posts) == 1
    assert out["status"] == "rejected"
    assert out["reason"] == "missing_fill_fields"


@pytest.mark.asyncio
async def test_a_201_fill_with_zero_units_is_rejected_as_degenerate():
    s = _Session(_Resp(201, _fill(units="0")))
    out = await _place(s)
    assert out["status"] == "rejected"
    assert out["reason"] in ("degenerate_fill", "missing_fill_fields")


@pytest.mark.asyncio
async def test_a_201_order_create_is_pending_not_filled():
    s = _Session(_Resp(201, {"orderCreateTransaction": {"orderID": "9"}}))
    out = await _place(s)
    assert len(s.posts) == 1
    assert out["status"] == "pending"
    assert out["order_id"] == "9"


@pytest.mark.asyncio
async def test_a_201_carrying_only_a_cancel_transaction_is_rejected_with_the_venue_reason():
    s = _Session(_Resp(201, {"orderCancelTransaction": {"reason": "MARKET_HALTED"}}))
    out = await _place(s)
    assert len(s.posts) == 1
    assert out["status"] == "rejected"
    assert out["reason"] == "MARKET_HALTED"


@pytest.mark.asyncio
async def test_a_201_with_an_empty_body_is_never_a_fill():
    s = _Session(_Resp(201, {}))
    out = await _place(s)
    assert len(s.posts) == 1
    assert out["status"] == "rejected"
    assert out["status"] != "filled"


# --- not connected -------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_without_a_session_nothing_is_posted():
    b = _broker(None)
    out = await b._post_order_with_retry({"order": {}}, "r")
    assert out == {"status": "rejected", "reason": "not_connected", "broker": "oanda"}


# --- timeouts and connection resets: ambiguous, so never "filled" ----------------------------
# An exhausted ambiguous outcome is reported as status "unknown" (reason
# max_retries:<last error>); the stricter assertions are in the section at the
# end of this file.


@pytest.mark.asyncio
@pytest.mark.parametrize("exc", [TimeoutError(), ConnectionResetError("reset")])
async def test_a_transport_failure_is_bounded_and_never_reported_filled(exc):
    s = _Session(exc)
    out = await _place(s)
    assert len(s.posts) == 3, "bounded by _MAX_RETRIES"
    assert out["status"] != "filled"
    assert out["reason"].startswith("max_retries:")
    assert {p["json"]["order"]["clientExtensions"]["id"] for p in s.posts} == {"cli-ref-1"}


@pytest.mark.asyncio
async def test_timeout_then_fill_is_two_posts_with_the_same_client_id():
    s = _Session(TimeoutError(), _Resp(201, _fill()))
    out = await _place(s)
    assert len(s.posts) == 2
    assert out["status"] == "filled"
    assert len({p["json"]["order"]["clientExtensions"]["id"] for p in s.posts}) == 1


@pytest.mark.asyncio
async def test_connection_reset_then_rejection_is_not_resent_after_a_listed_refusal():
    s = _Session(
        ConnectionResetError("reset"),
        _Resp(400, {"errorCode": "INSUFFICIENT_MARGIN", "errorMessage": "no margin"}),
        _Resp(201, _fill()),  # must never be reached
    )
    out = await _place(s)
    assert len(s.posts) == 2
    assert out["status"] == "rejected"
    assert out["reason"].startswith("INSUFFICIENT_MARGIN:")


@pytest.mark.asyncio
async def test_an_unlisted_4xx_is_never_reported_filled_and_stays_bounded():
    s = _Session(_Resp(400, {"errorCode": "INVALID_ORDER", "errorMessage": "bad"}))
    out = await _place(s)
    assert out["status"] != "filled"
    assert 1 <= len(s.posts) <= 3
    assert "INVALID_ORDER" in out["reason"]


# --- an ambiguous outcome is UNKNOWN, never "rejected" -----------------------------------
# A timeout or reset after the POST left may mean the venue accepted the order.
# Reporting it as "rejected" lets every caller treat it as proof nothing was
# placed: SmartRouter fails over to the next venue and the order route frees the
# Idempotency-Key (HFX-EXEC-005). The vocabulary is the one
# ``brokers.cancel_outcome.interpret_broker_ack`` reads as UNKNOWN.


def _ack_sets():
    from brokers import cancel_outcome as co

    return [
        (co._CONFIRMED_STATUSES, co._REFUSED_STATUSES),
        (co.MODIFY_CONFIRMED, co.MODIFY_REFUSED),
        (co.CLOSE_CONFIRMED, co.CLOSE_REFUSED),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("exc", [TimeoutError(), ConnectionResetError("reset"), OSError("net down")])
async def test_an_exhausted_transport_failure_is_unknown_not_rejected(exc):
    from brokers.cancel_outcome import CancelOutcome, interpret_broker_ack

    s = _Session(exc)
    out = await _place(s)
    assert len(s.posts) == 3
    assert out["status"] == "unknown", out
    assert "success" not in out, "interpret_broker_ack reads `success` before `status`"
    assert out["client_ref"] == "cli-ref-1", "the reconciliation handle must travel with the answer"
    for confirmed, refused in _ack_sets():
        assert interpret_broker_ack(out, confirmed, refused) is CancelOutcome.UNKNOWN


@pytest.mark.asyncio
async def test_a_timeout_followed_by_server_errors_is_still_unknown():
    s = _Session(TimeoutError(), _Resp(500, {"errorCode": "INTERNAL", "errorMessage": "down"}))
    out = await _place(s)
    assert len(s.posts) == 3
    assert out["status"] == "unknown", "the first POST may have landed; later 5xx prove nothing about it"


@pytest.mark.asyncio
async def test_place_market_order_carries_the_unknown_outcome():
    s = _Session(TimeoutError())
    b = _broker(s)
    res = await b.place_market_order("XAU_USD", "buy", 1, client_order_id="cli-ref-9")
    # "uncertain" is the MarketOrderResult word (brokers.base.MarketOrderResult.from_order)
    # and a member of TradeExecutor's OrderStatus; "unknown" is not.
    assert res.status == "uncertain"
    assert res.filled_quantity == 0.0
    assert res.raw["status"] == "unknown"
    assert res.raw["client_ref"] == "cli-ref-9"
    from execution.trade_executor import OrderStatus

    assert OrderStatus(res.status) is OrderStatus.UNCERTAIN


# --- a 4xx is the client's error: sent once, never resent ---------------------------------
# Only 5xx, 429 and transport failures may be retried. A 4xx outside the four
# listed codes used to be POSTed _MAX_RETRIES times with the same client id.


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status,code",
    [(400, "INVALID_ORDER"), (401, "UNAUTHORIZED"), (403, "FORBIDDEN"), (404, "NOT_FOUND"), (422, "UNPROCESSABLE")],
)
async def test_an_unlisted_4xx_refusal_is_sent_once_and_rejected_with_the_code(status, code):
    s = _Session(_Resp(status, {"errorCode": code, "errorMessage": "no"}), _Resp(201, _fill()))
    out = await _place(s)
    assert len(s.posts) == 1, "a 4xx is the client's error; resending it cannot change the answer"
    assert out["status"] == "rejected"
    assert out["reason"] == f"{code}:no"


@pytest.mark.asyncio
async def test_a_4xx_with_an_unreadable_body_is_sent_once_and_rejected():
    s = _Session(_Resp(400, ValueError("not json")), _Resp(201, _fill()))
    out = await _place(s)
    assert len(s.posts) == 1
    assert out["status"] == "rejected"
    assert out["reason"].startswith("HTTP_400")


@pytest.mark.asyncio
async def test_429_is_still_retried():
    s = _Session(_Resp(429, {"errorCode": "RATE_LIMITED", "errorMessage": "slow"}), _Resp(201, _fill()))
    out = await _place(s)
    assert len(s.posts) == 2
    assert out["status"] == "filled"


@pytest.mark.asyncio
async def test_a_duplicate_id_4xx_is_still_pending_not_rejected():
    s = _Session(_Resp(400, {"errorCode": "DUPLICATE_CLIENT_ORDER_ID", "errorMessage": "dup"}))
    out = await _place(s)
    assert len(s.posts) == 1
    assert out["status"] == "pending"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "refusal",
    [_Resp(400, {"errorCode": "INVALID_ORDER", "errorMessage": "bad"}), _Resp(400, ValueError("not json"))],
)
async def test_a_4xx_after_a_timeout_is_unknown_not_rejected(refusal):
    # The 4xx answers attempt 2 only; attempt 1 may already have been accepted.
    s = _Session(TimeoutError(), refusal, _Resp(201, _fill()))
    out = await _place(s)
    assert len(s.posts) == 2, "a 4xx still stops the resending"
    assert out["status"] == "unknown", out
    assert out["client_ref"] == "cli-ref-1"
