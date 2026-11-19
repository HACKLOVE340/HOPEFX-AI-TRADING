# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The marketplace purchase record exists, end to end, on both payment paths.

Finding `MARKETPLACE-PURCHASES-ARE-NEVER-RECORDED` (P0, Money). `GET
/marketplace/subscriptions` reads `marketplace:purchases:{user_id}`, and nothing wrote it:
purchases lived only in `StrategyMarketplace._purchases`, a per-process dict, while the SQL
table behind it is reachable only through `check_access(user_id, strategy_id)` — which answers
"may this user trade this strategy" and cannot enumerate a history. So the page's claim to
show what a user bought was a claim about a key nobody wrote, and `monetization/marketplace.py`
reporting `"total_purchases": len(self._purchases)` reported a number that a restart resets.

The register asked for the pair the refusal tests deliberately cannot satisfy by answering 503:

* a **purchase followed by a read that shows the item** — asserted against the store, because
  the response body proving anything is the mistake that made this finding invisible: the
  purchase route always answered `{"success": true, ...}` while the list stayed empty;
* a **cancel that removes it** — the two routes now agree on one key and one row shape, which
  is the whole content of the fix;
* and the **refusal**, so that a lost write cannot be reported as a subscription.

Both money paths are covered: the free path records before it returns (nothing was charged, so
a 503 is safe and correct), and the paid path records at webhook completion (a non-2xx there is
what makes Stripe retry the event). The webhook half is why `recorded_at` and the `purchase_id`
guard exist: `payment_intent.succeeded` is delivered more than once, and a history that
duplicates on retry is worse than no history — a user would see a charge that happened once.

The store double is the one established in
`tests/integration/test_money_records_refuse_unstored_writes.py`: patched on `api.db_store`
(the handlers import `db_get` inside their bodies, so a patch on this module would be shadowed),
copying on read *and* write because the real store JSON-decodes — a fake that handed out the
live object would let a handler that never wrote appear to have written.

`StrategyMarketplace` itself is real, not a double: `purchase_strategy`'s revenue split,
licence key and status are part of what gets stored, and stubbing the registry would have
tested the stub.
"""

from __future__ import annotations

import asyncio
import copy
import json
import os
from datetime import UTC, datetime

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("STARTUP_GATE", "false")
os.environ.setdefault("SECURITY_JWT_SECRET", "marketplace-purchase-record-32ch!")

import pytest
from fastapi import HTTPException

from api import db_store
from api.auth import TokenPayload

pytestmark = pytest.mark.integration

USER = "marketplace-buyer"
CREATOR = "marketplace-creator"
KEY = f"marketplace:purchases:{USER}"


class Store:
    """A stand-in for the configurations table that can be told to fail."""

    def __init__(self, data: dict | None = None) -> None:
        self.data = data or {}
        self.writes: list[str] = []
        self.ok = True

    def get(self, key):
        value = self.data.get(key)
        return None if value is None else copy.deepcopy(value)

    def set(self, key, value, **_kw):
        self.writes.append(key)
        if not self.ok:
            return False
        self.data[key] = copy.deepcopy(value)
        return True


@pytest.fixture
def store(monkeypatch):
    box = Store()
    monkeypatch.setattr(db_store, "db_get", box.get)
    monkeypatch.setattr(db_store, "db_set", box.set)
    return box


def _call(handler, /, **kwargs):
    out = handler(**kwargs)
    return asyncio.run(out) if asyncio.iscoroutine(out) else out


def _registry(*, price: float | str = 0):
    """A real marketplace with one listed strategy, at the given price."""
    from monetization.marketplace import StrategyMarketplace

    reg = StrategyMarketplace()
    listing = reg.list_strategy(
        creator_id=CREATOR,
        name="Golden Cross Trend",
        description="A trend-following strategy listed for the purchase-record round trip. " * 3,
        price=price,
    )
    return reg, listing


def _user() -> TokenPayload:
    return TokenPayload(sub=USER, role="trader")


def _purchase(mod, reg, strategy_id: str):
    return _call(
        mod.purchase_strategy,
        request=mod.StrategyPurchaseRequest(strategy_id=strategy_id),
        user=_user(),
    )


def _subscriptions(mod) -> list[dict]:
    return _call(mod.get_marketplace_subscriptions, user=_user())["subscriptions"]


# ═════════════════════════════════════════ the round trip ═══════════════════════════════════
def test_a_free_purchase_lands_in_the_list_the_subscriptions_route_reads(store, monkeypatch):
    import api.monetization as mod

    reg, listing = _registry(price=0)
    monkeypatch.setattr(mod, "strategy_marketplace", reg)

    out = _purchase(mod, reg, listing.strategy_id)
    assert out["success"] is True and out["free"] is True, out
    assert out["amount"] == 0.0, out

    # The write is asserted on the store, not on the response body — the body always said
    # `success: true`, which is exactly how this finding stayed invisible for so long.
    assert store.writes == [KEY], store.writes
    rows = _subscriptions(mod)
    assert [r["strategy_id"] for r in rows] == [listing.strategy_id], rows
    row = rows[0]
    assert row["purchase_id"] == out["purchase_id"], row
    assert row["status"] == "completed", row
    # Money as a string: the registry holds a `Decimal`, and `str(Decimal("0"))` is "0" —
    # pinned from the measured value, not from what a float would have printed.
    assert row["amount"] == "0", row
    assert row["platform_fee"] == "0.0" and row["creator_payout"] == "0.0", row
    assert row["license_key"], row
    assert json.loads(json.dumps(rows)) == rows, "the row must survive the store's JSON codec"


def test_the_record_carries_a_parseable_instant_so_the_page_can_order_it(store, monkeypatch):
    import api.monetization as mod

    reg, listing = _registry(price=0)
    monkeypatch.setattr(mod, "strategy_marketplace", reg)
    before = datetime.now(UTC)

    _purchase(mod, reg, listing.strategy_id)
    stamp = _subscriptions(mod)[0]["recorded_at"]
    assert isinstance(stamp, str) and stamp, stamp
    parsed = datetime.fromisoformat(stamp)
    assert parsed.tzinfo is not None, "a history timestamp without an offset cannot be sorted"
    assert parsed >= before, (stamp, before.isoformat())


def test_cancelling_removes_the_record_a_purchase_created(store, monkeypatch):
    """Both halves of the register's pair, through the same store.

    The cancel route filters on `strategy_id`; the purchase writes it. If either side
    renamed the key or the field, the first assertion here still passes and the second
    fails — which is the failure mode the finding is about.
    """
    import api.monetization as mod

    reg, listing = _registry(price=0)
    monkeypatch.setattr(mod, "strategy_marketplace", reg)

    _purchase(mod, reg, listing.strategy_id)
    assert len(_subscriptions(mod)) == 1

    out = _call(mod.cancel_marketplace_subscription, strategy_id=listing.strategy_id, user=_user())
    assert out == {"cancelled": True, "strategy_id": listing.strategy_id}, out
    assert _subscriptions(mod) == [], "a cancelled subscription that still renders is not cancelled"

    # And the second cancel is a refusal, not a silent success over an empty list.
    with pytest.raises(HTTPException) as exc:
        _call(mod.cancel_marketplace_subscription, strategy_id=listing.strategy_id, user=_user())
    assert exc.value.status_code == 404, exc.value.detail
    assert exc.value.detail["error"] == "subscription_not_recorded", exc.value.detail


def test_a_purchase_is_not_reported_when_the_store_refuses_the_write(store, monkeypatch):
    """`db_set_or_refuse` on the money path: the entitlement is the record, so no record = no sale.

    The registry has already mutated by this point — `_purchases` holds the purchase and
    `_licenses` grants access — which is the honest limit of an in-process registry and the
    reason the refusal says "not in effect" rather than "nothing happened".
    """
    import api.monetization as mod

    reg, listing = _registry(price=0)
    monkeypatch.setattr(mod, "strategy_marketplace", reg)
    store.ok = False

    with pytest.raises(HTTPException) as exc:
        _purchase(mod, reg, listing.strategy_id)
    assert exc.value.status_code == 503, exc.value.detail
    assert "could not be recorded" in str(exc.value.detail), exc.value.detail
    assert store.data == {}, "a refused write must not leave a half-written list behind"
    assert _subscriptions(mod) == []


def test_an_unreadable_list_refuses_instead_of_overwriting_the_record(store, monkeypatch):
    """A corrupt or non-list value must not be replaced by a one-row list.

    `db_set_or_refuse` would happily write `[*[], record]` here, silently deleting whatever
    was under the key. Refusing keeps the operator's chance of reading it.
    """
    import api.monetization as mod

    reg, listing = _registry(price=0)
    monkeypatch.setattr(mod, "strategy_marketplace", reg)
    store.data[KEY] = {"unexpected": "shape"}

    with pytest.raises(HTTPException) as exc:
        _purchase(mod, reg, listing.strategy_id)
    assert exc.value.status_code == 503, exc.value.detail
    assert exc.value.detail["error"] == "subscription_store_unreadable", exc.value.detail
    assert store.data[KEY] == {"unexpected": "shape"}, "the unreadable record must be left alone"


# ══════════════════════════════════════ the paid path ═══════════════════════════════════════
class _WebhookRequest:
    """Just enough of a Starlette `Request` for the handler's two reads."""

    def __init__(self, body: bytes, headers: dict[str, str]) -> None:
        self._body = body
        self.headers = headers

    async def body(self) -> bytes:
        return self._body


def _event(purchase_id: str) -> bytes:
    return json.dumps(
        {"type": "payment_intent.succeeded", "data": {"object": {"metadata": {"purchase_id": purchase_id}}}}
    ).encode()


def _drive_webhook(mod, body: bytes, monkeypatch):
    """POST the handler's own path, with only the provider seam replaced.

    `verify_webhook_signature` is the one thing this test must not exercise — real Stripe
    signatures need a signing secret and an HMAC over the exact bytes, and a fixture that
    fakes a signature is honest as long as the *event handling* is the real code.
    """

    class _Verifier:
        def verify_webhook_signature(self, raw, sig):
            return len(raw) > 0 and sig.startswith("t=1,")

        def handle_webhook(self, event_type, event_data):
            return {"handled": event_type}

    monkeypatch.setattr(mod, "stripe_integration", _Verifier())
    return _call(mod.stripe_webhook, request=_WebhookRequest(body, {"stripe-signature": "t=1,v1=x"}))


def test_a_paid_purchase_is_recorded_when_the_webhook_completes_it(store, monkeypatch):
    import api.monetization as mod

    reg, listing = _registry(price=149.99)
    monkeypatch.setattr(mod, "strategy_marketplace", reg)
    pending = reg.purchase_strategy(buyer_id=USER, strategy_id=listing.strategy_id)
    assert _subscriptions(mod) == [], "nothing may appear in the list before the payment is confirmed"

    out = _drive_webhook(mod, _event(pending.purchase_id), monkeypatch)
    assert out["received"] is True and out["event_type"] == "payment_intent.succeeded", out

    rows = _subscriptions(mod)
    assert [r["purchase_id"] for r in rows] == [pending.purchase_id], rows
    # The amount comes from the registry's purchase, not from webhook metadata: a provider
    # that echoed a different figure could otherwise write the cheaper number into the record.
    assert rows[0]["amount"] == str(pending.amount), rows[0]
    assert rows[0]["strategy_name"] == "Golden Cross Trend", rows[0]


def test_a_retried_webhook_does_not_record_the_purchase_twice(store, monkeypatch):
    """Stripe delivers `payment_intent.succeeded` more than once; a history may not.

    The guard keys on `purchase_id`, which is why the record carries it: two deliveries of
    one payment would otherwise read as two purchases, and the user reconciles against this
    list when they dispute a charge.
    """
    import api.monetization as mod

    reg, listing = _registry(price=149.99)
    monkeypatch.setattr(mod, "strategy_marketplace", reg)
    pending = reg.purchase_strategy(buyer_id=USER, strategy_id=listing.strategy_id)

    _drive_webhook(mod, _event(pending.purchase_id), monkeypatch)
    first = _subscriptions(mod)
    _drive_webhook(mod, _event(pending.purchase_id), monkeypatch)
    second = _subscriptions(mod)

    assert [r["purchase_id"] for r in second] == [r["purchase_id"] for r in first], second
    assert len(second) == 1, second
    assert first == second, "a retry must not even re-stamp the row"


def test_an_unknown_purchase_id_leaves_the_list_alone(store, monkeypatch):
    """`complete_purchase` answering False must not be recorded as a subscription."""
    import api.monetization as mod

    reg, _listing = _registry(price=10)
    monkeypatch.setattr(mod, "strategy_marketplace", reg)

    out = _drive_webhook(mod, _event("purchase-that-does-not-exist"), monkeypatch)
    assert out["received"] is True, out  # the event is still acked; the purchase simply is not ours
    assert _subscriptions(mod) == [], "an activation that did not happen cannot be a subscription"


# ═══════════════════════════════════ the registry accessor ══════════════════════════════════
def test_the_registry_can_answer_for_a_purchase_id():
    """`get_purchase` exists so the webhook stops reaching into `_purchases`.

    Identity, not equality: the webhook mutates the same object `complete_purchase`
    mutated, and a copy would let a completed flag be written into the durable record as
    pending while the registry believed otherwise.
    """
    from monetization.marketplace import StrategyMarketplace

    reg = StrategyMarketplace()
    listing = reg.list_strategy(creator_id=CREATOR, name="Accessor", description="d" * 120, price=5)
    purchase = reg.purchase_strategy(buyer_id=USER, strategy_id=listing.strategy_id)

    assert reg.get_purchase(purchase.purchase_id) is purchase
    assert reg.get_purchase("no-such-purchase") is None


def test_the_paid_path_does_not_record_before_the_payment_intent_exists(store, monkeypatch):
    """Stripe unconfigured must leave no subscription row behind.

    The route creates the purchase in the registry and then fails to reach the provider; a
    record written there would tell the user they own something nobody has been paid for.
    """
    import api.monetization as mod

    reg, listing = _registry(price=25)
    monkeypatch.setattr(mod, "strategy_marketplace", reg)

    class _NoStripe:
        def create_payment_intent(self, **_kw):
            raise RuntimeError("STRIPE_SECRET_KEY is not configured")

    monkeypatch.setattr(mod, "stripe_integration", _NoStripe())
    with pytest.raises(HTTPException) as exc:
        _call(
            mod.purchase_strategy,
            request=mod.StrategyPurchaseRequest(strategy_id=listing.strategy_id),
            user=_user(),
        )
    assert exc.value.status_code == 503, exc.value.detail
    assert "not configured" in str(exc.value.detail), exc.value.detail
    assert _subscriptions(mod) == [], "an unpaid purchase must not appear as a subscription"
    assert store.writes == [], store.writes
