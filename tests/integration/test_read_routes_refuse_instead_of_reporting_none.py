# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Every read route the sweep repaired must refuse, and must still work.

The route-truthfulness sweep (`scripts/audit_route_truthfulness.py`) found handlers whose answer was
not connected to what happened, and each one was repaired by making a failed read say so. This file
is the evidence for that claim, on two sides, because a repair that only refuses is a regression with
better error handling:

* **the refusal** — with the collaborator raising, the caller gets 503 (or the documented in-body
  refusal for superadmin controls), carrying the availability vocabulary from
  `api/error_details.py::unavailable_read`: `availability`, `measurement_status`,
  `unavailable_reason`, and a note that says the page is not claiming absence;
* **the positive control** — with the collaborator answering, the same route returns what it always
  did, including the genuine "no records" case, which must still be a real empty result and *not* a
  refusal. That half is what keeps this from becoming a blanket "503 everything" change.

Handlers are awaited directly rather than driven over HTTP where the route's dependencies would have
to be overridden — the established approach in `tests/integration/` for these modules, because
`Depends(require_role(...))` is resolved when the decorator runs, so an override installed later
would not be in effect. The declared paths are asserted separately, from the router objects.
"""

from __future__ import annotations

import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("STARTUP_GATE", "false")
os.environ.setdefault("SECURITY_JWT_SECRET", "read-route-refusals-secret-32ch!")

import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402

from api.auth import TokenPayload  # noqa: E402

pytestmark = pytest.mark.integration

USER = "read-route-user"
ADMIN = "read-route-admin"
SUPER = "read-route-superadmin"


def _user(role: str = "trader", who: str = USER) -> TokenPayload:
    return TokenPayload(sub=who, role=role)


def _call(handler, /, **kwargs):
    """Await a route handler, sync or async, and hand back its payload."""
    out = handler(**kwargs)
    return asyncio.run(out) if asyncio.iscoroutine(out) else out


def _assert_refusal(exc_info, *, control: str) -> dict:
    """The refusal contract, in one place, so every route is held to the same wording.

    The five assertions are the ones a frontend can only rely on if all of them hold everywhere:
    the status, the three availability keys, and the note that distinguishes "unmeasured" from
    "empty". A route that 503s with a bare string detail has not been repaired, only silenced.
    """
    assert exc_info.value.status_code == 503, exc_info.value.detail
    detail = exc_info.value.detail
    assert isinstance(detail, dict), f"the refusal detail must be structured, got {detail!r}"
    assert detail["availability"] == "unavailable", detail
    assert detail["measurement_status"] == "unmeasured", detail
    assert detail["unavailable_reason"], detail
    assert control in detail["control"], detail
    assert "not a claim that it is empty" in detail["note"], detail
    return detail


# ══════════════════════════════════════ the refusal side, route by route ═════════════════════
def test_billing_payment_methods_refuse_rather_than_showing_an_empty_wallet(monkeypatch):
    import api.billing as billing

    class _Boom:
        def get_or_create_customer(self, *a, **k):
            raise RuntimeError("stripe: network")

        def list_payment_methods(self, *a, **k):  # pragma: no cover - unreachable
            raise AssertionError("unreachable")

    import monetization.stripe_live as stripe_live

    monkeypatch.setattr(stripe_live, "get_stripe_client", lambda: _Boom())

    with pytest.raises(HTTPException) as exc:
        _call(billing.list_payment_methods, user=_user())
    _assert_refusal(exc, control="list_payment_methods")


def test_billing_payment_methods_still_return_their_methods(monkeypatch):
    """The positive control, and the reason it is not optional: an empty list must stay possible."""
    import api.billing as billing

    class _Quiet:
        def get_or_create_customer(self, *a, **k):
            return "cus_1"

        def list_payment_methods(self, customer_id):
            return [{"id": "pm_1", "brand": "visa"}]

    import monetization.stripe_live as stripe_live

    monkeypatch.setattr(stripe_live, "get_stripe_client", lambda: _Quiet())

    out = _call(billing.list_payment_methods, user=_user())
    assert out == {"methods": [{"id": "pm_1", "brand": "visa"}]}

    class _None:
        def get_or_create_customer(self, *a, **k):
            return "cus_1"

        def list_payment_methods(self, customer_id):
            return []

    monkeypatch.setattr(stripe_live, "get_stripe_client", lambda: _None())
    assert _call(billing.list_payment_methods, user=_user()) == {"methods": []}


def test_billing_invoices_refuse_rather_than_losing_an_invoice(monkeypatch):
    import api.billing as billing

    def _boom(_key):
        raise RuntimeError("no such table: kv_store")

    monkeypatch.setattr("api.db_store.db_get", _boom)

    with pytest.raises(HTTPException) as exc:
        _call(billing.list_invoices, limit=20, offset=0, user=_user())
    _assert_refusal(exc, control="list_invoices")


def test_billing_invoices_return_a_page_when_the_store_answers(monkeypatch):
    import api.billing as billing

    rows = [{"id": "inv-2", "created_at": "2026-11-02"}, {"id": "inv-1", "created_at": "2026-11-01"}]
    monkeypatch.setattr("api.db_store.db_get", lambda _key: rows)

    out = _call(billing.list_invoices, limit=1, offset=0, user=_user())

    assert out["total"] == 2, "the page must count the whole ledger, not the page"
    assert [i["id"] for i in out["invoices"]] == ["inv-2"], "newest first"


def test_the_crypto_rate_route_refuses_instead_of_quoting_a_price_it_made_up(monkeypatch):
    """The severe one: BTC at a hardcoded 65000 while the live feed was down.

    A checkout that quotes the wrong price is not a degraded page, it is a wrong payment amount, so
    this route's `source: "fallback"` label was not enough — the caller is a payment form.
    """
    import api.billing as billing

    class _RaisingSession:
        def __init__(self, *a, **k):
            raise RuntimeError("no egress from this sandbox")

    monkeypatch.setitem(__import__("sys").modules, "aiohttp", SimpleNamespace(ClientSession=_RaisingSession))

    with pytest.raises(HTTPException) as exc:
        _call(billing.crypto_rates, user=_user())

    assert exc.value.status_code == 503
    detail = exc.value.detail
    assert detail["error"] == "rate_feed_unavailable"
    assert "not a stale estimate" in detail["note"]
    assert "65000" not in str(detail), "the invented rate must not survive in the refusal"


def test_kyc_status_refuses_when_the_record_cannot_be_read(monkeypatch):
    import api.db_store as db_store
    import api.kyc as kyc

    def _boom(_key):
        raise RuntimeError("db down")

    monkeypatch.setattr(db_store, "db_get", _boom)

    with pytest.raises(HTTPException) as exc:
        _call(kyc.kyc_status_alias, user=_user())
    _assert_refusal(exc, control="kyc_status")


def test_kyc_status_still_says_not_started_for_a_real_absence(monkeypatch):
    """The distinction the whole repair is about, measured on both sides of it.

    An absent key is `not_started` and must stay that way — that is the answer a user needs. It is
    only the *failure to answer* that became a refusal, so this assertion is what stops the fix from
    turning every unverified account into an outage page.
    """
    import api.db_store as db_store
    import api.kyc as kyc

    monkeypatch.setattr(db_store, "db_get", lambda _key: None)

    out = _call(kyc.kyc_status_alias, user=_user())

    assert out["status"] == "not_started"
    assert "availability" not in out, "a measured absence must not be dressed up as an outage"


def test_kyc_documents_refuse_rather_than_losing_a_users_upload(monkeypatch):
    import api.db_store as db_store
    import api.kyc as kyc

    monkeypatch.setattr(db_store, "db_get", lambda _key: (_ for _ in ()).throw(RuntimeError("db down")))

    with pytest.raises(HTTPException) as exc:
        _call(kyc.kyc_documents_alias, user=_user())
    _assert_refusal(exc, control="kyc_documents")


def test_the_marketplace_subscriptions_route_now_reads_a_store_that_exists(monkeypatch):
    """The dead import, pinned shut.

    `database.simple_store` does not exist, and the route's `except Exception` turned the
    `ModuleNotFoundError` into `{"subscriptions": []}` for every user forever. So the test asserts
    both halves: that the real store is consulted, and that a store failure is now a refusal instead
    of a permanently empty page.
    """
    import api.db_store as db_store
    import api.monetization as mon

    asked: list[str] = []

    def _fake_get(key):
        asked.append(key)
        return [{"strategy_id": "s-9", "price": 25.0}]

    monkeypatch.setattr(db_store, "db_get", _fake_get)
    out = _call(mon.get_marketplace_subscriptions, user=_user())
    assert asked == [f"marketplace:purchases:{USER}"], asked
    assert out["subscriptions"][0]["strategy_id"] == "s-9"

    monkeypatch.setattr(db_store, "db_get", lambda _key: (_ for _ in ()).throw(ModuleNotFoundError("no module")))
    with pytest.raises(HTTPException) as exc:
        _call(mon.get_marketplace_subscriptions, user=_user())
    _assert_refusal(exc, control="get_marketplace_subscriptions")


def test_cancelling_a_marketplace_subscription_refuses_if_the_cancellation_is_not_stored(monkeypatch):
    """A cancelled subscription that was not written keeps renewing.

    This is the money-path rule already applied to nine other sites in this repository: durable
    write first, refuse when it does not land. The route also used to answer 500 "Failed to cancel
    subscription" out of its own dead import, blaming the user's record for a code fault.
    """
    import api.db_store as db_store
    import api.monetization as mon

    written: list[tuple] = []

    monkeypatch.setattr(db_store, "db_get", lambda _key: [{"strategy_id": "s-1"}, {"strategy_id": "s-2"}])
    monkeypatch.setattr(db_store, "db_set_or_refuse", lambda key, value, **kw: written.append((key, value, kw["what"])))

    out = _call(mon.cancel_marketplace_subscription, strategy_id="s-1", user=_user())
    assert out == {"cancelled": True, "strategy_id": "s-1"}
    assert written and written[0][0] == f"marketplace:purchases:{USER}"
    assert [p["strategy_id"] for p in written[0][1]] == ["s-2"], "the wrong strategy was removed"

    def _refuse(key, value, *, what, changed_by):
        raise HTTPException(status_code=503, detail=f"{what} could not be recorded")

    monkeypatch.setattr(db_store, "db_set_or_refuse", _refuse)
    with pytest.raises(HTTPException) as exc:
        _call(mon.cancel_marketplace_subscription, strategy_id="s-1", user=_user())
    assert "could not be recorded" in str(exc.value.detail)


def test_cancelling_a_subscription_that_was_never_recorded_says_that_in_those_words(monkeypatch):
    """The 404 is a platform confession, not a user error, and the message has to say so.

    Nothing in this codebase writes `marketplace:purchases:{user_id}`, so every cancellation lands
    here. The wording is the finding: a buyer who was charged and has no record is being told the
    platform failed, which is what they need to be able to quote at support.
    """
    import api.db_store as db_store
    import api.monetization as mon

    monkeypatch.setattr(db_store, "db_get", lambda _key: [])

    with pytest.raises(HTTPException) as exc:
        _call(mon.cancel_marketplace_subscription, strategy_id="s-404", user=_user())

    assert exc.value.status_code == 404
    detail = exc.value.detail
    assert detail["error"] == "subscription_not_recorded"
    assert "platform fault, not yours" in detail["note"]


def test_trading_signals_refuse_instead_of_an_empty_tape(monkeypatch):
    import api.trading as trading

    monkeypatch.setattr(trading, "app_state", SimpleNamespace(signal_engine=None, decision_engine=None))
    monkeypatch.setattr("api.db_store.db_get", lambda _key: (_ for _ in ()).throw(RuntimeError("redis gone")))

    with pytest.raises(HTTPException) as exc:
        _call(trading.get_trading_signals, user=_user())
    _assert_refusal(exc, control="get_trading_signals")


def _risk_metrics_handler():
    """Reach the `/risk-metrics` handler, which is not a module attribute.

    `_register_risk_performance_routes(r)` declares these routes inside a function that decorates
    with `@r.get(...)`, so `api.trading.get_risk_metrics` does not exist and a test that assumed it
    did would be testing nothing. The handler is therefore taken off a router built by that same
    function — the real object, not a copy of its source.
    """
    from fastapi import APIRouter

    import api.trading as trading

    r = APIRouter()
    trading._register_risk_performance_routes(r)
    for route in r.routes:
        if getattr(route, "path", "").endswith("/risk-metrics"):
            return route.endpoint
    raise AssertionError("no /risk-metrics route is registered by _register_risk_performance_routes")


def test_risk_metrics_refuse_instead_of_reporting_no_risk(monkeypatch):
    """`daily_pnl: 0.0, max_drawdown: 0.0, risk_score: 0.0` from a broker that did not answer.

    Five invented zeros on a risk dashboard, which is the page somebody uses to decide whether to
    intervene. `GET /risk` in the same module already refused; the primary route is now the same.
    """
    import api.trading as trading

    monkeypatch.setattr(trading, "app_state", SimpleNamespace(broker=None))

    with pytest.raises(HTTPException) as exc:
        _call(_risk_metrics_handler(), user=_user())

    assert exc.value.status_code == 503, exc.value.detail
    assert "0.0" not in str(exc.value.detail), "the refusal must not carry the invented metrics"


def test_risk_metrics_say_when_drawdown_was_never_measured(monkeypatch):
    """A broker without an equity history used to produce `max_drawdown: 0.0` and a `risk_score`
    computed without its own drawdown term, with nothing to tell the reader.
    """
    import api.trading as trading

    class _NoHistoryBroker:
        def _get_account_info_sync(self):
            return SimpleNamespace(margin_used=0.0)

        def _get_positions_sync(self):
            return []

    monkeypatch.setattr(trading, "app_state", SimpleNamespace(broker=_NoHistoryBroker()))

    out = _call(_risk_metrics_handler(), user=_user())

    assert out["max_drawdown"] == 0.0
    assert out["drawdown_measured"] is False, "the zero has to be identifiable as unmeasured"


def test_copy_trading_distinguishes_no_engine_from_no_records(monkeypatch):
    import api.copy_trading as copy

    monkeypatch.setattr(copy, "_get_copy_engine", lambda: None)

    with pytest.raises(HTTPException) as exc_masters:
        _call(copy.get_master_traders, sort_by="return", limit=10)
    _assert_refusal(exc_masters, control="get_master_traders")

    with pytest.raises(HTTPException) as exc_copies:
        _call(copy.get_my_copies, user=_user())
    _assert_refusal(exc_copies, control="get_my_copies")


def test_the_mobile_session_list_refuses_rather_than_hiding_another_device(monkeypatch):
    """The route a user opens when they think someone else has their account.

    `[]` there is not "no other sessions", it is "you are safe", and it was produced by a `logger.debug`
    around a failed query.
    """
    import api.mobile as mobile

    from database import connection as conn

    def _no_session(*a, **k):
        raise RuntimeError("db down")

    # Patched where the handler looks it up: `from database.connection import SessionLocal` inside
    # the body, so the module attribute is the only seam that exists.
    monkeypatch.setattr(conn, "SessionLocal", _no_session)

    with pytest.raises(HTTPException) as exc:
        _call(mobile.list_mobile_sessions, user=_user())
    _assert_refusal(exc, control="list_mobile_sessions")


def test_the_superadmin_audit_log_refuses_rather_than_reporting_no_events(monkeypatch):
    import api.superadmin.audit as audit

    from database import connection as conn

    def _no_session(*a, **k):
        raise RuntimeError("db down")

    monkeypatch.setattr(conn, "SessionLocal", _no_session)

    # Every argument passed explicitly. Left to their defaults, `page` and `limit` are `Query`
    # marker objects, and `(page - 1) * limit` raises a TypeError *inside* the `try` — which the
    # handler turns into the very 503 under test, so the test would pass on the wrong mechanism.
    with pytest.raises(HTTPException) as exc:
        _call(audit.get_audit_log, page=1, limit=50, user_id=None, event_type=None, user=_user("superadmin", SUPER))
    _assert_refusal(exc, control="get_audit_log")


def test_the_financial_payment_page_lets_the_delegates_refusal_through(monkeypatch):
    """A 403 from `api.billing.list_payments` used to be redrawn here as "no payments".

    That is the pattern worth pinning generally: a wrapper that swallows a delegate's HTTP refusal
    turns an authorisation problem into an invented financial state.
    """
    import api.billing as billing
    import api.superadmin.financial as financial

    async def _deny(**kwargs):
        raise HTTPException(status_code=403, detail="not for you")

    monkeypatch.setattr(billing, "list_payments", _deny)

    with pytest.raises(HTTPException) as exc:
        _call(financial.get_payment_history, period="30d", page=1, user=_user("superadmin", SUPER))

    assert exc.value.status_code == 403, exc.value.detail
    assert "not for you" in str(exc.value.detail)


def test_the_ml_metrics_page_refuses_instead_of_returning_an_empty_object(monkeypatch):
    import api.ml as ml_api
    import api.superadmin.ml_ai as ml_ai

    async def _boom(**kwargs):
        raise RuntimeError("registry unreachable")

    monkeypatch.setattr(ml_api, "get_accuracy", _boom)

    with pytest.raises(HTTPException) as exc:
        _call(ml_ai.get_ml_metrics, user=_user("superadmin", SUPER))
    _assert_refusal(exc, control="get_ml_metrics")


# ══════════════════════════════ the feature-flag and broker controls ════════════════════════
def test_an_unknown_feature_flag_is_refused_rather_than_reported_enabled(monkeypatch):
    """`hasattr(flags, name)` skipped the write and the route said ok.

    A flag nobody defined cannot be turned on; the console showing it enabled is a rollout that no
    code reads, which is the most expensive kind of false positive in a deployment.
    """
    import api.superadmin.feature_flags as ff
    import config.feature_flags as cfg

    class _Flags:
        new_engine = False

    monkeypatch.setattr(cfg, "flags", _Flags(), raising=False)
    monkeypatch.setattr(ff, "_log_superadmin_action", lambda *a, **k: None)
    monkeypatch.setattr(ff, "_get_config_store", lambda: None)

    with pytest.raises(HTTPException) as exc:
        _call(ff.set_feature_flag, flag_name="flag_that_does_not_exist", body=ff.SetFeatureFlagBody(enabled=True), user=_user("superadmin", SUPER))

    assert exc.value.status_code == 404
    assert exc.value.detail["error"] == "unknown_feature_flag"
    assert "known_flags" in exc.value.detail, "the refusal has to be actionable"


def test_a_flag_that_could_not_be_persisted_says_so(monkeypatch):
    """In-process is not a rollout, and the response now carries the difference.

    The flag *was* set for this pod, so this is deliberately not a refusal — it is the honest
    version of a partial success, which is the case a bare `ok: true` was hiding.
    """
    import api.superadmin.feature_flags as ff
    import config.feature_flags as cfg

    class _Flags:
        new_engine = False

    flags = _Flags()  # the instance the handler mutates — not the class attribute
    monkeypatch.setattr(cfg, "flags", flags, raising=False)
    monkeypatch.setattr(ff, "_get_config_store", lambda: None)
    monkeypatch.setattr(ff, "_log_superadmin_action", lambda *a, **k: None)

    out = _call(ff.set_feature_flag, flag_name="new_engine", body=ff.SetFeatureFlagBody(enabled=True), user=_user("superadmin", SUPER))

    assert out["ok"] is True
    assert out["persisted"] is False
    assert out["legs"]["persisted"] == "no_store"
    assert "do not read this as a rollout" in out["warning"]
    assert flags.new_engine is True, "the in-process effect the response claims must actually happen"


def test_the_feature_flag_read_refuses_rather_than_reporting_no_flags(monkeypatch):
    import api.superadmin.feature_flags as ff

    import config.feature_flags as cfg

    # Break the import the handler performs inside its body, which is where the read starts.
    monkeypatch.setitem(__import__("sys").modules, "config.feature_flags", None)

    with pytest.raises(HTTPException) as exc:
        _call(ff.get_feature_flags, user=_user("superadmin", SUPER))
    assert exc.value.status_code == 503
    assert "not a claim that no flags exist" in exc.value.detail["note"]
    monkeypatch.setattr(cfg, "flags", SimpleNamespace(), raising=True)  # keep the module importable later


def test_a_broker_control_with_no_broker_refuses(monkeypatch):
    import api.superadmin.broker_management as bm

    monkeypatch.setattr(bm, "_log_superadmin_action", lambda *a, **k: None)
    import api.admin as admin

    monkeypatch.setattr(admin, "app_state", SimpleNamespace(broker=None))

    with pytest.raises(HTTPException) as exc:
        _call(bm.reconnect_broker, broker_id="oanda-1", user=_user("superadmin", SUPER))

    assert exc.value.status_code == 503
    detail = exc.value.detail
    assert detail["reason"] == "no_broker"
    assert detail["control"] == "reconnect_broker"
    assert "Nothing was changed" in detail["detail"]


def test_a_broker_reconnect_names_the_session_it_actually_touched(monkeypatch):
    """The route acts on the process's one broker, whatever id the caller asked for.

    With a `connect`-only adapter the handler still falls back to `connect()` (unchanged behaviour),
    and the answer now carries `via: "connect"` plus the warning that the id asked for and the
    session touched are different names. Inventing an equivalence between the two is what the old
    `{"ok": true, "broker_id": "oanda-1"}` did.
    """
    import api.admin as admin
    import api.superadmin.broker_management as bm

    calls: list[str] = []

    class _ConnectOnly:
        broker_id = "mt5-live-2"

        async def connect(self):
            calls.append("connect")
            return True

    monkeypatch.setattr(admin, "app_state", SimpleNamespace(broker=_ConnectOnly()))
    monkeypatch.setattr(bm, "_log_superadmin_action", lambda *a, **k: None)

    out = _call(bm.reconnect_broker, broker_id="oanda-1", user=_user("superadmin", SUPER))

    assert calls == ["connect"]
    assert out["ok"] is True
    assert out["broker_id"] == "mt5-live-2", "the payload must name the session that was acted on"
    assert out["via"] == "connect"
    assert "not the one asked for by id" in out["warning"]


def test_a_broker_that_declines_the_disconnect_is_not_reported_as_disconnected(monkeypatch):
    """`connect()`/`disconnect()` returning False is a refusal by the adapter, not a success."""
    import api.admin as admin
    import api.superadmin.broker_management as bm

    class _Declining:
        broker_id = "mt5-live-2"

        async def disconnect(self):
            return False

    monkeypatch.setattr(admin, "app_state", SimpleNamespace(broker=_Declining()))
    monkeypatch.setattr(bm, "_log_superadmin_action", lambda *a, **k: None)

    with pytest.raises(HTTPException) as exc:
        _call(bm.disconnect_broker, broker_id="mt5-live-2", user=_user("superadmin", SUPER))

    assert exc.value.status_code == 502
    assert "declined" in exc.value.detail["detail"]


# ══════════════════════════════════════ labels on kept fallbacks ═══════════════════════════
def test_the_nocode_template_fallback_says_which_list_it_is(monkeypatch):
    """The page keeps working; the payload no longer pretends the builder answered.

    Kept as a fallback rather than a refusal on purpose — a template gallery with only the built-ins
    is useful, and taking it down would be the trade the standing rules reject. What was missing was
    the label, without which a user cannot tell "you have no saved templates" from "the store that
    holds them is down".
    """
    import api.nocode as nocode

    monkeypatch.setitem(__import__("sys").modules, "nocode.builder", None)

    out = _call(nocode.list_templates, category=None)

    assert out["source"] == "built_in_fallback"
    assert out["total"] == len(out["templates"]) > 0
    assert out["builder_error"], "the refusal to use the builder must be attributed"


def test_prop_firm_limits_say_whether_anything_measured_them():
    """A default $100k challenge and a measured one must not be the same payload.

    Asserted on the model's fields rather than by driving the route, because the route needs the
    compliance engine and its config file — and the finding here is exactly that the *shape* had no
    way to distinguish the two states.
    """
    from api.prop_firm import PropFirmStatus

    fields = PropFirmStatus.model_fields
    assert "measured" in fields and "limits_source" in fields, fields.keys()
    # `measured` defaults to True so an older construction site cannot silently claim to be unmeasured.
    assert fields["measured"].default is True


def test_the_feed_status_badges_an_unreadable_price_source_as_unverified(monkeypatch):
    """`simulated_feed_active` absent and `false` render as the same "live" price.

    This is the market-data honesty rule (the UI must badge model-generated prices), so the absent
    case became an explicit unknown rather than staying absent.
    """
    import api.data_layer as dl

    import sys as _sys

    # `core.app_state` resolves to the AppState *instance* (re-exported from `core/__init__.py`), so
    # the dotted-string form of setattr patched the wrong thing and reported an AttributeError about
    # an attribute named `app_state` on the object. Patching the module object found through
    # `sys.modules` is the only seam that matches the handler's own import.
    monkeypatch.setattr(_sys.modules["core.app_state"], "app_state", SimpleNamespace(price_engine=None))

    out = _call(dl.get_feed_status)

    assert out["simulated_feed_active"] is None
    assert out["price_source"] == "unverified"
    assert out["provenance_unavailable_reason"] == "price_engine_unavailable"
