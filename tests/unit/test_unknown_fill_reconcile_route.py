# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""RECONCILE-UNKNOWN-FILL-HAS-NO-ROUTE: the superadmin route that clears an unknown-price fill.

A broker-confirmed fill with no price blocks new orders on its symbol until
`TradeExecutor.reconcile_unknown_fill` attaches the price the broker executed at
(owner policy 2026-11-20). Until this route, nothing outside a shell on the
engine host could call it. These tests pin the route's contract:

* who may call it: superadmin with a proved second factor, nobody else;
* what the body may say: an enumerated source, a bounded reason, a positive
  finite decimal price, and no actor (the actor is the principal);
* what it refuses without clearing the block: an unknown id, a fill already
  priced, no mark to compare with, a price outside the band, a misconfigured
  band, and an audit chain that will not take the request row;
* that two concurrent reconciles change the fill once;
* that the block lifts per symbol only when its last unknown fill is priced;
* that the read-only list is a measured empty or an error, never an empty list
  standing in for a failed read.
"""

from __future__ import annotations

import asyncio
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit

URL = "/api/superadmin/trading/unknown-fills"


def _user(role: str = "superadmin", two_factor: bool = True, sub: str = "owner-1"):
    from api.auth import TokenPayload

    return TokenPayload(sub=sub, role=role, two_factor_verified=two_factor)


class _PriceEngine:
    def __init__(self, marks: dict[str, float | None]):
        self.marks = marks

    def get_last_price(self, symbol):
        mid = self.marks.get(symbol)
        return None if mid is None else SimpleNamespace(mid=mid)


@pytest.fixture
def env(monkeypatch):
    """A real TradeExecutor and PositionTracker, a fake price engine, and a captured audit chain."""
    from api.superadmin import fill_reconciliation as fr
    from core.app_state import app_state
    from execution.position_tracker import Position, PositionTracker
    from execution.trade_executor import TradeExecutor
    from finance import fill_posting
    from risk.manager import RiskManager
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from database.models import Base
    import finance.unreconciled_fills as durable_store

    store_engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(store_engine)
    store_factory = sessionmaker(bind=store_engine)
    monkeypatch.setattr(durable_store, "_session_factory", lambda: store_factory)

    posted: list[dict] = []

    def _record(**kw):
        posted.append(kw)
        return "posted", None

    monkeypatch.setattr(fill_posting, "record_fill_in_one_transaction", _record)
    monkeypatch.setattr(fill_posting, "resolve_unconfirmed_fill", lambda **kw: None)

    tracker = PositionTracker()
    for pid, sym in (("ord-a", "XAU_USD"), ("ord-b", "XAU_USD"), ("ord-e", "EUR_USD")):
        asyncio.run(tracker.add_position(Position.with_unknown_price(id=pid, symbol=sym, side="long", quantity=0.1)))
        durable_store.record_unreconciled_fill(
            account_id="acc-1",
            order_ref=pid,
            symbol=sym,
            side="buy",
            quantity="0.1",
        )
    broker = MagicMock()
    broker.account_id = "acc-1"
    executor = TradeExecutor(broker=broker, risk_manager=RiskManager(), position_tracker=tracker)
    monkeypatch.setattr(app_state, "trade_executor", executor)
    engine = _PriceEngine({"XAU_USD": 2350.0, "EUR_USD": 1.10})
    monkeypatch.setattr(app_state, "price_engine", engine)
    monkeypatch.delenv(fr.BAND_ENV, raising=False)

    audit: list[tuple[str, str, object]] = []
    audit_ok = {"value": True}

    def _log(user, action, detail=""):
        audit.append((getattr(user, "sub", user), action, detail))
        return audit_ok["value"]

    def _require(user, action, detail=""):
        if not _log(user, action, detail):
            raise fr.AuditUnavailable(action)

    monkeypatch.setattr(fr, "_log_superadmin_action", _log)
    monkeypatch.setattr(fr, "require_superadmin_audit", _require)

    app = FastAPI()
    app.include_router(fr.router, prefix="/api/superadmin")
    return SimpleNamespace(
        app=app, executor=executor, tracker=tracker, engine=engine, posted=posted, audit=audit, audit_ok=audit_ok
    )


def _client(env, user=None) -> TestClient:
    from api.auth import get_current_user

    if user is not None:
        env.app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(env.app)


def _body(**kw):
    body = {
        "position_id": "ord-a",
        "confirmed_price": "2351.25",
        "source": "broker_statement",
        "reason": "OANDA statement 2026-11-26 line 14",
    }
    body.update(kw)
    return body


# ── who may call it ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("method,path", [("get", URL), ("post", f"{URL}/reconcile")])
def test_anonymous_is_refused(env, method, path):
    client = _client(env)
    r = client.get(path) if method == "get" else client.post(path, json=_body())
    assert r.status_code == 401
    assert env.tracker.unreconciled_fills()["XAU_USD"] == ["ord-a", "ord-b"]


@pytest.mark.parametrize(
    "user",
    [
        _user(role="trader"),
        _user(role="admin"),
        _user(role="superadmin", two_factor=False),
    ],
    ids=["ordinary-user", "admin-not-superadmin", "superadmin-without-2fa"],
)
@pytest.mark.parametrize("method,path", [("get", URL), ("post", f"{URL}/reconcile")])
def test_everyone_but_a_2fa_superadmin_is_refused(env, user, method, path):
    client = _client(env, user)
    r = client.get(path) if method == "get" else client.post(path, json=_body())
    assert r.status_code == 403, r.text
    assert env.tracker.get_position("ord-a").price_unknown is True
    assert env.posted == []


# ── the read-only list ──────────────────────────────────────────────────────


def test_the_list_names_each_unknown_fill_and_the_symbols_it_blocks(env):
    r = _client(env, _user()).get(URL)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["measured"] is True
    assert data["blocked_symbols"] == ["EUR_USD", "XAU_USD"]
    assert sorted(p["position_id"] for p in data["positions"]) == ["ord-a", "ord-b", "ord-e"]
    assert data["band_pct"] == "5"


def test_an_empty_book_is_a_measured_empty(env):
    for pid in ("ord-a", "ord-b", "ord-e"):
        env.tracker.get_position(pid).attach_confirmed_price(1.1)
    data = _client(env, _user()).get(URL).json()
    assert data == {"measured": True, "positions": [], "blocked_symbols": [], "band_pct": "5"}


def test_a_failed_read_is_an_error_not_an_empty_list(env, monkeypatch):
    def _boom():
        raise RuntimeError("tracker unavailable")

    monkeypatch.setattr(env.tracker, "unreconciled_fills", _boom)
    r = _client(env, _user()).get(URL)
    assert r.status_code == 503
    assert r.json()["detail"]["error"] == "read_failed"


def test_no_executor_is_an_error_not_an_empty_list(env, monkeypatch):
    from core.app_state import app_state

    monkeypatch.setattr(app_state, "trade_executor", None)
    r = _client(env, _user()).get(URL)
    assert r.status_code == 503
    assert r.json()["detail"]["error"] == "executor_unavailable"


# ── the reconcile ───────────────────────────────────────────────────────────


def test_a_2fa_superadmin_reconciles_audited_and_the_actor_is_the_principal(env):
    r = _client(env, _user(sub="owner-7")).post(f"{URL}/reconcile", json=_body())
    assert r.status_code == 200, r.text
    data = r.json()
    pos = env.tracker.get_position("ord-a")
    assert pos.price_unknown is False and pos.entry_price == pytest.approx(2351.25)
    assert data["actor"] == "owner-7" and data["accounting_state"] == "posted"
    assert env.posted and env.posted[0]["order_ref"] == "ord-a" and env.posted[0]["price"] == pytest.approx(2351.25)
    actions = [a for _, a, _ in env.audit]
    assert actions == ["unknown_fill.reconcile.requested", "unknown_fill.reconcile.completed"]
    requested = env.audit[0][2]
    assert env.audit[0][0] == "owner-7"
    assert requested["source"] == "broker_statement" and requested["reason"].startswith("OANDA")
    assert requested["old_state"]["price_unknown"] is True and requested["old_state"]["entry_price"] is None
    completed = env.audit[1][2]
    assert completed["new_price"] == pytest.approx(2351.25)
    assert data["audit_recorded"] is True


def test_an_actor_in_the_body_is_refused(env):
    r = _client(env, _user()).post(f"{URL}/reconcile", json=_body(actor="someone-else"))
    assert r.status_code == 422
    assert env.tracker.get_position("ord-a").price_unknown is True


@pytest.mark.parametrize(
    "field,value",
    [
        ("source", "my notes"),
        ("source", ""),
        ("reason", "short"),
        ("reason", "x" * 501),
        ("reason", "          "),
        ("confirmed_price", 0),
        ("confirmed_price", -1),
        ("confirmed_price", "NaN"),
        ("confirmed_price", "Infinity"),
        ("confirmed_price", True),
        ("confirmed_price", "abc"),
        ("position_id", ""),
    ],
)
def test_a_malformed_body_is_refused_and_changes_nothing(env, field, value):
    r = _client(env, _user()).post(f"{URL}/reconcile", json=_body(**{field: value}))
    assert r.status_code == 422, (field, value, r.text)
    assert env.tracker.get_position("ord-a").price_unknown is True
    assert env.posted == []


def test_a_json_float_price_is_taken_as_its_decimal_text(env):
    r = _client(env, _user()).post(f"{URL}/reconcile", json=_body(confirmed_price=2351.1))
    assert r.status_code == 200, r.text
    assert env.audit[0][2]["confirmed_price"] == "2351.1"


def test_an_unknown_id_is_404_and_audited_as_refused(env):
    r = _client(env, _user()).post(f"{URL}/reconcile", json=_body(position_id="nope"))
    assert r.status_code == 404
    assert [a for _, a, _ in env.audit] == ["unknown_fill.reconcile.refused"]


def test_a_second_reconcile_is_a_conflict_and_changes_nothing(env):
    client = _client(env, _user())
    assert client.post(f"{URL}/reconcile", json=_body()).status_code == 200
    r = client.post(f"{URL}/reconcile", json=_body(confirmed_price="2352.00"))
    assert r.status_code == 409
    assert r.json()["detail"]["error"] == "already_reconciled"
    assert env.tracker.get_position("ord-a").entry_price == pytest.approx(2351.25)
    assert len(env.posted) == 1


def test_two_concurrent_reconciles_change_the_fill_once(env):
    async def run():
        transport = httpx.ASGITransport(app=env.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            return await asyncio.gather(
                client.post(f"{URL}/reconcile", json=_body(confirmed_price="2351.00")),
                client.post(f"{URL}/reconcile", json=_body(confirmed_price="2352.00")),
            )

    from api.auth import get_current_user

    env.app.dependency_overrides[get_current_user] = lambda: _user()
    a, b = asyncio.run(run())
    assert sorted([a.status_code, b.status_code]) == [200, 409], (a.text, b.text)
    assert len(env.posted) == 1
    winner = a if a.status_code == 200 else b
    assert env.tracker.get_position("ord-a").entry_price == pytest.approx(winner.json()["confirmed_price"])


def test_the_service_itself_refuses_the_loser_of_a_race(env):
    """The conflict is decided in the service, not only by the route's pre-check."""
    from execution.trade_executor import UnknownFillAlreadyReconciled, UnknownFillNotFound

    asyncio.run(env.executor.reconcile_unknown_fill("ord-a", confirmed_price=2351.0, actor="a", source="s"))
    with pytest.raises(UnknownFillAlreadyReconciled):
        asyncio.run(env.executor.reconcile_unknown_fill("ord-a", confirmed_price=2352.0, actor="b", source="s"))
    with pytest.raises(UnknownFillNotFound):
        asyncio.run(env.executor.reconcile_unknown_fill("nope", confirmed_price=2352.0, actor="b", source="s"))


# ── plausibility band ───────────────────────────────────────────────────────


def test_a_price_outside_the_band_is_refused_with_its_reason_and_the_block_stays(env):
    r = _client(env, _user()).post(f"{URL}/reconcile", json=_body(confirmed_price="2500"))
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["error"] == "implausible_price" and detail["band_pct"] == "5" and detail["mark"] == "2350.0"
    assert "6.38%" in detail["message"]
    assert env.executor._unreconciled_fill_ids("XAU_USD") == ["ord-a", "ord-b"]
    assert env.posted == []
    assert [a for _, a, _ in env.audit] == ["unknown_fill.reconcile.refused"]


def test_the_band_is_configurable(env, monkeypatch):
    from api.superadmin import fill_reconciliation as fr

    monkeypatch.setenv(fr.BAND_ENV, "10")
    r = _client(env, _user()).post(f"{URL}/reconcile", json=_body(confirmed_price="2500"))
    assert r.status_code == 200, r.text
    assert r.json()["band_pct"] == "10"


@pytest.mark.parametrize("raw", ["abc", "0", "-1", "NaN", "Infinity", "51"])
def test_a_misconfigured_band_refuses_rather_than_defaulting(env, monkeypatch, raw):
    from api.superadmin import fill_reconciliation as fr

    monkeypatch.setenv(fr.BAND_ENV, raw)
    r = _client(env, _user()).post(f"{URL}/reconcile", json=_body())
    assert r.status_code == 503
    assert r.json()["detail"]["error"] == "band_misconfigured"
    assert env.tracker.get_position("ord-a").price_unknown is True


def test_no_mark_refuses_because_plausibility_is_unmeasured(env):
    env.engine.marks["XAU_USD"] = None
    r = _client(env, _user()).post(f"{URL}/reconcile", json=_body())
    assert r.status_code == 409
    assert r.json()["detail"]["error"] == "mark_unavailable"
    assert env.tracker.get_position("ord-a").price_unknown is True


def test_a_mark_recorded_on_the_position_is_used_when_the_feed_has_none(env):
    env.engine.marks["XAU_USD"] = None
    env.tracker.get_position("ord-a").update_price(2350.0)
    r = _client(env, _user()).post(f"{URL}/reconcile", json=_body())
    assert r.status_code == 200, r.text
    assert r.json()["mark_source"] == "position_mark"


# ── audit ───────────────────────────────────────────────────────────────────


def test_an_unrecordable_request_changes_nothing(env):
    env.audit_ok["value"] = False
    r = _client(env, _user()).post(f"{URL}/reconcile", json=_body())
    assert r.status_code == 503
    assert r.json()["detail"]["error"] == "audit_unavailable"
    assert env.tracker.get_position("ord-a").price_unknown is True
    assert env.posted == []


# ── the symbol block ────────────────────────────────────────────────────────


def test_the_block_lifts_per_symbol_only_when_its_last_unknown_fill_is_priced(env):
    client = _client(env, _user())
    first = client.post(f"{URL}/reconcile", json=_body(position_id="ord-a")).json()
    assert first["symbol_blocked"] is True and first["symbol_still_blocked_by"] == ["ord-b"]
    assert env.executor._unreconciled_fill_ids("XAU_USD") == ["ord-b"]
    assert env.executor._unreconciled_fill_ids("EUR_USD") == ["ord-e"]

    second = client.post(f"{URL}/reconcile", json=_body(position_id="ord-b", confirmed_price="2349.5")).json()
    assert second["symbol_blocked"] is False
    assert env.executor._unreconciled_fill_ids("XAU_USD") == []
    assert env.executor._unreconciled_fill_ids("EUR_USD") == ["ord-e"], "another symbol's block was lifted"


def test_the_confirmed_price_is_compared_as_a_decimal():
    """5% of 2000 is exactly 100: 2100 is inside the band, 2100.0000000001 is not."""
    from api.superadmin.fill_reconciliation import ReconcileUnknownFillBody

    body = ReconcileUnknownFillBody(**_body(confirmed_price="2100.0000000001"))
    assert isinstance(body.confirmed_price, Decimal)
    assert abs(body.confirmed_price - Decimal("2000")) / Decimal("2000") * 100 > Decimal("5")
    assert abs(Decimal("2100") - Decimal("2000")) / Decimal("2000") * 100 == Decimal("5")
