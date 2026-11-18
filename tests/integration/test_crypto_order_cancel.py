"""Cancelling a crypto order: the answer has to describe the write, not the intention.

`POST /api/billing/crypto/order/{order_id}/cancel` is one line of real logic around a
deposit address, and it was covered by nothing. A crypto order is "send exactly this
amount to this address"; the reason to cancel one is to stop funds arriving, so the only
question a caller has is whether the address is now dead.

`api/db_store.db_set` never raises — it catches everything and returns False. The route
discarded that False and answered `{"ok": true, "status": "cancelled"}`, so a failed
write and a successful one were the same response, with the order still pending in the
store and the operator no longer watching the address. These tests pin the refusal
(503, naming what is still true) and — because a route that always 503s would pass the
same assertion — the success path next to it, read back from the store rather than from
the response.

Also pinned: cancellation keeps the per-user index in step with the record (creation
writes both, and an index that drifts is a future page showing a cancelled order as
awaiting payment), and a corrupt index does **not** turn a completed cancellation into a
failure, because the authoritative record really did change and the response describes
that record.
"""

from __future__ import annotations

import copy
import os
import time

import jwt
import pytest
from fastapi.testclient import TestClient

from app import app

JWT_SECRET = os.getenv("SECURITY_JWT_SECRET", "test-only-jwt-secret-key-minimum-32-chars!!")
JWT_ALG = os.getenv("JWT_ALGORITHM", "HS256")

CANCEL = "/api/billing/crypto/order/{order_id}/cancel"
GET_ORDER = "/api/billing/crypto/order/{order_id}"
ORDER_ID = "cry-1"


def _token(sub: str) -> dict:
    now = int(time.time())
    tok = jwt.encode(
        {"sub": sub, "user_id": sub, "role": "user", "type": "access", "iat": now, "exp": now + 3600},
        JWT_SECRET,
        algorithm=JWT_ALG,
    )
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


class _Store:
    """The configuration-store pair the route imports at call time.

    Patched on `api.db_store` rather than on `api.billing` because the handler does
    `from api.db_store import db_get, db_set` inside its body, which re-reads the
    module attributes on every request — a patch at the importing module would have
    silently done nothing and the test would have hit the real store.
    """

    def __init__(self) -> None:
        self.data: dict = {}
        self.writes: list[str] = []
        self._write_ok = True

    def fail_writes(self) -> None:
        self._write_ok = False

    def seed(self, order: dict, *, indexed: bool = True) -> dict:
        self.data[f"crypto_order:{order['order_id']}"] = order
        if indexed:
            self.data[f"crypto_orders:{order['user_id']}"] = [order]
        return order

    def get(self, key):
        # A copy, not the stored object. `db_get` JSON-decodes, so a caller that
        # mutates what it read cannot reach the store — which is the whole reason a
        # refused write leaves the record untouched. Handing out the live dict made
        # `test_a_refused_write_is_refused_loudly…` fail for a reason that cannot
        # happen in production, and a fake that changes the behaviour under test is
        # worse than no fake.
        value = self.data.get(key)
        return None if value is None else copy.deepcopy(value)

    def set(self, key, value, **_kw):
        self.writes.append(key)
        if not self._write_ok:
            return False
        self.data[key] = copy.deepcopy(value)
        return True


@pytest.fixture
def store(monkeypatch):
    box = _Store()
    monkeypatch.setattr("api.db_store.db_get", box.get)
    monkeypatch.setattr("api.db_store.db_set", box.set)
    return box


def _order(**over) -> dict:
    base = {
        "order_id": ORDER_ID,
        "user_id": "payer-1",
        "status": "pending",
        # Field names as `create_crypto_order` writes them — `amount_usd` and
        # `address`, not an invented `amount`/`deposit_address` — because a test that
        # asserts on a shape the store never holds proves nothing about the real one.
        "amount_usd": 250.0,
        "currency": "USDT",
        "network": "trc20",
        "address": "TSeed1111111111111111111111111",
        "derivation_index": 7,
        "derivation_path": "m/44h/1h/0h/0/7",
        "created_at": "2026-11-18T00:00:00+00:00",
        "expires_at": None,
    }
    base.update(over)
    return base


class TestTheCancelRefusal:
    def test_anonymous_is_refused(self, client, store):
        store.seed(_order())
        assert client.post(CANCEL.format(order_id=ORDER_ID)).status_code in (401, 403)

    def test_an_unknown_order_is_404(self, client, store):
        store.seed(_order())
        r = client.post(CANCEL.format(order_id="no-such-order"), headers=_token("payer-1"))
        assert r.status_code == 404, (r.status_code, r.text[:200])

    def test_another_users_order_is_404_and_untouched(self, client, store):
        order = store.seed(_order())
        r = client.post(CANCEL.format(order_id=ORDER_ID), headers=_token("thief-1"))
        assert r.status_code == 404, f"a stranger got {r.status_code} on this order; 403 would also confirm it exists"
        assert store.data[f"crypto_order:{ORDER_ID}"]["status"] == order["status"] == "pending", (
            "the refusal still cancelled someone else's order"
        )

    @pytest.mark.parametrize("status", ["paid", "completed", "cancelled", "expired"], ids=lambda s: s)
    def test_only_a_pending_order_can_be_cancelled(self, client, store, status):
        """Including `cancelled`, which is the double-cancel case.

        A second cancel reporting success would be harmless here, but the same shape
        in the payment path (cancel-then-refund-again) is not, and the route has one
        rule: pending or nothing.
        """
        store.seed(_order(status=status))
        r = client.post(CANCEL.format(order_id=ORDER_ID), headers=_token("payer-1"))
        assert r.status_code == 400, (status, r.status_code, r.text[:160])
        assert store.data[f"crypto_order:{ORDER_ID}"]["status"] == status, f"a refusal changed status to {status}"

    def test_a_refused_write_is_refused_loudly_rather_than_reported_as_cancelled(self, client, store):
        """The hole, pinned.

        `db_set` returns False instead of raising, so without the check the route
        answers `{"ok": true, "status": "cancelled"}` for an order that is still
        pending — and the operator stops watching a live deposit address. The
        refusal has to name what is still true, because the caller's next action is
        a decision about funds.
        """
        store.seed(_order())
        store.fail_writes()
        r = client.post(CANCEL.format(order_id=ORDER_ID), headers=_token("payer-1"))
        assert r.status_code == 503, (
            f"a failed write answered {r.status_code}: {r.text[:160]} — the caller cannot tell "
            "a cancellation from an attempt"
        )
        detail = r.json()["detail"].lower()
        assert "pending" in detail, f"the refusal does not say the order is still live: {detail}"
        assert store.data[f"crypto_order:{ORDER_ID}"]["status"] == "pending"

    def test_the_store_was_still_asked_for_the_write(self, client, store):
        """Anti-vacuity for the test above: the 503 must come from the write failing.

        If the route bailed before writing, the previous test would pass for the
        wrong reason and a permanently broken store would look handled.
        """
        store.seed(_order())
        store.fail_writes()
        client.post(CANCEL.format(order_id=ORDER_ID), headers=_token("payer-1"))
        assert f"crypto_order:{ORDER_ID}" in store.writes, store.writes


class TestTheCancelSuccess:
    def test_a_pending_order_is_cancelled_and_the_refusal_case_proves_the_path(self, client, store):
        store.seed(_order())
        r = client.post(CANCEL.format(order_id=ORDER_ID), headers=_token("payer-1"))
        assert r.status_code == 200, (r.status_code, r.text[:200])
        body = r.json()
        assert body["ok"] is True
        assert body["order_id"] == ORDER_ID
        assert body["status"] == "cancelled"

    def test_the_cancellation_survives_a_read_through_the_api(self, client, store):
        """Write-through, not echo.

        The response and the record have to agree when a different request reads
        them back; a route that mutates its own local dict and returns it would
        satisfy the assertion above.
        """
        store.seed(_order())
        assert client.post(CANCEL.format(order_id=ORDER_ID), headers=_token("payer-1")).status_code == 200
        after = client.get(GET_ORDER.format(order_id=ORDER_ID), headers=_token("payer-1"))
        assert after.status_code == 200, after.text[:200]
        assert after.json()["status"] == "cancelled", after.json()

    def test_the_route_is_mounted_on_the_api_path_and_not_the_spa_fallback(self, client, store):
        store.seed(_order())
        r = client.post(CANCEL.format(order_id=ORDER_ID))
        assert "text/html" not in r.headers.get("content-type", ""), (
            "the SPA catch-all answered a POST to the cancel route; the path is not mounted where this test aims"
        )
        assert r.status_code in (401, 403, 200, 400, 404, 500, 503), r.status_code

    def test_the_amount_and_address_are_left_intact(self, client, store):
        """Cancellation is a status change, not an erasure.

        The amount and address are what a reconciliation needs to match an
        unexpected payment to the order it was for; a cancel that cleared them
        would make a late deposit unclaimable.
        """
        order = store.seed(_order())
        client.post(CANCEL.format(order_id=ORDER_ID), headers=_token("payer-1"))
        after = store.data[f"crypto_order:{ORDER_ID}"]
        assert after["amount_usd"] == order["amount_usd"]
        assert after["address"] == order["address"]
        assert after["derivation_path"] == order["derivation_path"], (
            "a cancel that drops the derivation path makes a late deposit unreconcilable"
        )
        assert after["status"] == "cancelled"


class TestTheOrderIndexStaysConsistent:
    def test_the_per_user_index_agrees_with_the_record(self, client, store):
        """Creation writes the order twice; a cancel that updates once leaves a liar.

        Nothing in the API reads `crypto_orders:{user}` today — the collision report
        deliberately skips it to avoid double-counting — which is exactly why this is
        pinned now: the first page that lists the index instead of the records would
        show a cancelled order as awaiting payment.
        """
        store.seed(_order())
        assert client.post(CANCEL.format(order_id=ORDER_ID), headers=_token("payer-1")).status_code == 200
        [row] = store.data["crypto_orders:payer-1"]
        assert row["status"] == "cancelled", (
            "the record says cancelled and the index says pending; the index is the trap"
        )

    def test_an_unreadable_index_does_not_undo_a_completed_cancellation(self, client, store, caplog):
        """The authoritative record won, so the answer has to stay a success.

        Turning this into a 500 would tell the operator to retry a cancel that
        already happened, on a route whose refusal text is meant to mean "funds may
        still arrive". What it must not do is fail quietly, hence the ERROR.
        """
        store.seed(_order(), indexed=False)
        store.data["crypto_orders:payer-1"] = "not a list"
        with caplog.at_level("ERROR"):
            r = client.post(CANCEL.format(order_id=ORDER_ID), headers=_token("payer-1"))
        assert r.status_code == 200, (r.status_code, r.text[:200])
        assert store.data[f"crypto_order:{ORDER_ID}"]["status"] == "cancelled"
        assert "stale" in caplog.text.lower(), "the drift was swallowed"

    def test_an_order_absent_from_its_index_is_not_an_error(self, client, store):
        """A record older than the index, or an index write that failed at creation.

        There is nothing to correct, so the route must not invent a failure — or
        create a one-entry index that then reads as the user's whole order history.
        """
        store.seed(_order(), indexed=False)
        r = client.post(CANCEL.format(order_id=ORDER_ID), headers=_token("payer-1"))
        assert r.status_code == 200, (r.status_code, r.text[:200])
        assert "crypto_orders:payer-1" not in store.data, store.data["crypto_orders:payer-1"]
