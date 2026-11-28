# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""An operator intervention that only CLOSES a position runs under a halt.

Owner decision: the operator-intervention route that closes a position must be
allowed while the kill switch is active or trading is paused, for closing or
reducing only; anything that opens or increases exposure stays refused.

Before this, ``api/superadmin/trading_interventions.execute_intervention`` ran
``risk.enforcement.enforce_pre_trade_gates()`` and refused 503 whenever the kill
switch was active or trading was paused — so the one tool an operator has to take
risk off a user's book was switched off at exactly the moment it is needed.
``DELETE /api/trading/positions/{id}`` and close-all already do not consult the
kill switch, because closing reduces risk.

The route has one action: close one named position in full (it takes no
quantity, no side, no instrument). The exemption is decided from the book the
route reads, not from the action's name: the held position must have a
recognisable side and a finite positive size, so a full close of it can only take
exposure to zero. Anything that cannot be shown to reduce exposure is still
refused under a halt. Authorization is not exempted: superadmin, 2FA, the
second operator's single-use bound approval and the audit trail apply exactly as
before. After the close, the account's net exposure on the symbol must be what a
full close leaves; a close that reversed or grew the position is never reported
as executed.
"""

from __future__ import annotations

import math

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user
from api.superadmin import trading_interventions as iv

pytestmark = pytest.mark.unit


class _Position:
    def __init__(self, position_id, symbol="EURUSD", side="long", quantity=1.0):
        self.id = position_id
        self.symbol = symbol
        self.side = side
        self.quantity = quantity
        self.entry_price = 1.1
        self.current_price = 1.1
        self.unrealized_pnl = 0.0


class _Broker:
    def __init__(self, positions, *, reply=None, after=None):
        self._positions = list(positions)
        self._reply = {"success": True, "realized_pnl": 3.0} if reply is None else reply
        self._after = after
        self.close_calls = []

    async def get_positions(self):
        return list(self._positions)

    async def close_position(self, position_id):
        self.close_calls.append(position_id)
        if self._after is not None:
            self._positions = list(self._after)
        else:
            self._positions = [p for p in self._positions if p.id != position_id]
        return self._reply


class _Resolution:
    def __init__(self, broker):
        self.broker = broker
        self.isolated = True
        self.reason = ""


class _Registry:
    def __init__(self, broker):
        self._r = _Resolution(broker)

    async def resolve(self, user_id):
        return self._r


def _client(monkeypatch, tmp_path, broker, *, role="superadmin", two_factor=True):
    monkeypatch.setenv("HOPEFX_INTERVENTION_LEDGER", str(tmp_path / "interventions.sqlite3"))
    monkeypatch.setenv("HOPEFX_APPROVAL_STORE_PATH", str(tmp_path / "approvals.sqlite3"))
    monkeypatch.setenv("HOPEFX_OPERATOR_INTERVENTIONS", "paper")
    iv.reset_stores()
    registry = _Registry(broker)
    monkeypatch.setattr("core.account_registry.get_account_registry", lambda: registry)

    from core.app_state import app_state
    from risk.manager import RiskManager

    monkeypatch.setattr(app_state, "risk_manager", RiskManager())

    app = FastAPI()
    app.include_router(iv.router, prefix="/api/superadmin")
    holder = {"sub": "operator-a", "role": role, "2fa": two_factor}
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(
        sub=holder["sub"], role=holder["role"], two_factor_verified=holder["2fa"]
    )
    client = TestClient(app)
    client.holder = holder  # type: ignore[attr-defined]
    return client


def _approved(client, position="pos-1"):
    client.holder["sub"] = "operator-a"
    intervention_id = client.post(
        "/api/superadmin/trading/interventions",
        json={
            "account_user_id": "user-1",
            "position_id": position,
            "reason": "take the exposure off while trading is halted",
            "confirmation": "user-1",
        },
    ).json()["intervention"]["intervention_id"]
    client.holder["sub"] = "operator-b"
    approval_ref = client.post(
        f"/api/superadmin/trading/interventions/{intervention_id}/approve", json={"note": ""}
    ).json()["approval_ref"]
    return intervention_id, approval_ref


def _execute(client, intervention_id, approval_ref):
    return client.post(
        f"/api/superadmin/trading/interventions/{intervention_id}/execute",
        json={"approval_ref": approval_ref},
    )


@pytest.fixture
def active_kill_switch(monkeypatch, tmp_path):
    """A real KillSwitch, activated, installed where `risk.enforcement` reads it."""
    import kill_switch as ks_module
    from kill_switch import KillSwitch

    switch = KillSwitch(flag_file=tmp_path / "kill_switch.flag", poll_interval_sec=999.0)
    switch.activate("operator test: halt everything")
    assert switch.is_active() is True
    monkeypatch.setattr(ks_module, "kill_switch", switch)
    return switch


@pytest.fixture
def trading_paused(_pause_store_answers):
    """The administrator pause, set in the readable stand-in store the unit conftest installs."""
    from fastapi import HTTPException

    from risk.enforcement import enforce_trading_paused

    _pause_store_answers["engine_paused"] = "1"
    with pytest.raises(HTTPException):
        enforce_trading_paused()  # the pause is really in force for this test


# ── A close proceeds under a halt ────────────────────────────────────────────


def test_a_close_under_an_active_kill_switch_reaches_the_broker(monkeypatch, tmp_path, active_kill_switch):
    broker = _Broker([_Position("pos-1")])
    client = _client(monkeypatch, tmp_path, broker)
    intervention_id, approval_ref = _approved(client)

    response = _execute(client, intervention_id, approval_ref)

    assert response.status_code == 200, response.text
    assert broker.close_calls == ["pos-1"]
    body = response.json()
    assert body["state"] == "executed", body
    assert body["observed_closed"] is True
    events = client.get(f"/api/superadmin/trading/interventions/{intervention_id}").json()["events"]
    executing = next(e for e in events if e["state"] == "executing")
    assert executing["detail"]["halts_in_force"], "the exemption must be recorded, not silent"
    assert active_kill_switch.is_active() is True, "closing must not touch the switch"


def test_a_close_while_trading_is_paused_reaches_the_broker(monkeypatch, tmp_path, trading_paused):
    broker = _Broker([_Position("pos-1", side="short", quantity=2.5)])
    client = _client(monkeypatch, tmp_path, broker)
    intervention_id, approval_ref = _approved(client)

    response = _execute(client, intervention_id, approval_ref)

    assert response.status_code == 200, response.text
    assert broker.close_calls == ["pos-1"]
    assert response.json()["state"] == "executed"


@pytest.mark.asyncio
async def test_a_real_paper_position_is_closed_under_the_kill_switch(monkeypatch, tmp_path, active_kill_switch):
    monkeypatch.setenv("PAPER_RAISE_ON_STALE", "false")
    from brokers.base import OrderSide, OrderType
    from brokers.paper_trading import PaperTradingBroker

    broker = PaperTradingBroker(initial_balance=100_000.0)
    await broker.connect()
    # The position is opened BEFORE the halt matters: the paper broker itself is
    # not gated by the kill switch, so this only builds the book.
    broker.place_order("XAU_USD", OrderSide.BUY, OrderType.MARKET, 1.0)
    positions = await broker.get_positions()
    assert len(positions) == 1
    position_id = str(positions[0].id)

    client = _client(monkeypatch, tmp_path, broker)
    intervention_id, approval_ref = _approved(client, position=position_id)
    response = _execute(client, intervention_id, approval_ref)

    assert response.status_code == 200, response.text
    assert response.json()["state"] == "executed", response.json()
    assert await broker.get_positions() == []
    await broker.disconnect()


# ── What cannot be shown to reduce exposure is still refused ─────────────────


@pytest.mark.parametrize(
    "position",
    [
        _Position("pos-1", side="sideways"),
        _Position("pos-1", side=None),
        _Position("pos-1", quantity=0.0),
        _Position("pos-1", quantity=-1.0),
        _Position("pos-1", quantity=math.nan),
        _Position("pos-1", quantity="1"),
    ],
    ids=["unknown_side", "no_side", "zero_size", "negative_size", "nan_size", "text_size"],
)
def test_a_close_whose_effect_cannot_be_shown_to_reduce_exposure_is_refused_under_a_halt(
    monkeypatch, tmp_path, active_kill_switch, position
):
    broker = _Broker([position])
    client = _client(monkeypatch, tmp_path, broker)
    intervention_id, approval_ref = _approved(client)

    response = _execute(client, intervention_id, approval_ref)

    assert response.status_code == 503, response.text
    assert "pre_trade_halt" in response.json()["detail"]
    assert broker.close_calls == [], "nothing may be sent when the effect is not proven to reduce exposure"
    events = client.get(f"/api/superadmin/trading/interventions/{intervention_id}").json()["events"]
    assert events[-1]["state"] == "refused"


def test_an_ambiguous_position_id_is_refused_under_a_halt(monkeypatch, tmp_path, active_kill_switch):
    broker = _Broker([_Position("pos-1"), _Position("pos-1", side="short")])
    client = _client(monkeypatch, tmp_path, broker)
    intervention_id, approval_ref = _approved(client)

    response = _execute(client, intervention_id, approval_ref)

    assert response.status_code == 503
    assert broker.close_calls == []


def test_the_route_has_no_way_to_ask_for_an_opening_or_larger_order():
    """The request binds account + position + reason; nothing sizes or opens."""
    assert set(iv.InterventionRequest.model_fields) == {"account_user_id", "position_id", "reason", "confirmation"}
    assert set(iv.ExecutionRequest.model_fields) == {"approval_ref", "step_up_proof"}


# ── A close that reversed or grew the position is never "executed" ───────────


def test_a_close_that_reversed_the_position_is_not_reported_as_executed(monkeypatch, tmp_path, active_kill_switch):
    reversed_book = [_Position("pos-2", side="short", quantity=1.0)]
    broker = _Broker([_Position("pos-1", side="long", quantity=1.0)], after=reversed_book)
    client = _client(monkeypatch, tmp_path, broker)
    intervention_id, approval_ref = _approved(client)

    body = _execute(client, intervention_id, approval_ref).json()

    assert body["state"] == "unknown", body
    assert body["observed_closed"] is not True
    events = client.get(f"/api/superadmin/trading/interventions/{intervention_id}").json()["events"]
    assert events[-1]["state"] == "unknown"
    assert events[-1]["detail"]["stage"] == "exposure_not_as_expected"


def test_a_close_that_left_more_exposure_is_not_reported_as_executed(monkeypatch, tmp_path):
    grown = [_Position("pos-9", side="long", quantity=3.0)]
    broker = _Broker([_Position("pos-1", side="long", quantity=1.0)], after=grown)
    client = _client(monkeypatch, tmp_path, broker)
    intervention_id, approval_ref = _approved(client)

    body = _execute(client, intervention_id, approval_ref).json()

    assert body["state"] == "unknown", body


# ── The broker's answer is read, not assumed ─────────────────────────────────


@pytest.mark.parametrize("reply", [False, {"success": False}, {"status": "rejected"}], ids=["false", "fail", "rej"])
def test_an_explicit_refusal_is_not_executed(monkeypatch, tmp_path, reply):
    broker = _Broker([_Position("pos-1")], reply=reply, after=[_Position("pos-1")])
    client = _client(monkeypatch, tmp_path, broker)
    intervention_id, approval_ref = _approved(client)

    response = _execute(client, intervention_id, approval_ref)

    assert response.status_code == 409, response.text
    assert "broker_refused" in response.json()["detail"]
    events = client.get(f"/api/superadmin/trading/interventions/{intervention_id}").json()["events"]
    assert events[-1]["state"] == "refused"


@pytest.mark.parametrize("reply", [{}, {"realized_pnl": 1.0}, "ok", 1], ids=["empty", "no_status", "text", "int"])
def test_an_unrecognised_answer_is_unknown_even_if_the_book_is_empty(monkeypatch, tmp_path, reply):
    broker = _Broker([_Position("pos-1")], reply=reply)
    client = _client(monkeypatch, tmp_path, broker)
    intervention_id, approval_ref = _approved(client)

    body = _execute(client, intervention_id, approval_ref).json()

    assert body["state"] == "unknown", body
    assert body["broker_acknowledged"] is False


# ── Authorization is not exempted by the halt ────────────────────────────────


@pytest.mark.parametrize(("role", "two_factor"), [("admin", True), ("superadmin", False)], ids=["not_super", "no_2fa"])
def test_an_unauthorized_caller_is_still_refused_under_a_halt(
    monkeypatch, tmp_path, active_kill_switch, role, two_factor
):
    broker = _Broker([_Position("pos-1")])
    client = _client(monkeypatch, tmp_path, broker)
    intervention_id, approval_ref = _approved(client)

    client.holder.update(sub="operator-c", role=role, **{"2fa": two_factor})
    response = _execute(client, intervention_id, approval_ref)

    assert response.status_code in (401, 403), response.text
    assert broker.close_calls == []


def test_a_bad_approval_is_still_refused_under_a_halt(monkeypatch, tmp_path, active_kill_switch):
    broker = _Broker([_Position("pos-1")])
    client = _client(monkeypatch, tmp_path, broker)
    intervention_id, _approval_ref = _approved(client)

    response = _execute(client, intervention_id, "not-the-approval")

    assert response.status_code == 403, response.text
    assert "approval_not_valid" in response.json()["detail"]
    assert broker.close_calls == []


def test_an_unapproved_request_is_still_refused_under_a_halt(monkeypatch, tmp_path, active_kill_switch):
    broker = _Broker([_Position("pos-1")])
    client = _client(monkeypatch, tmp_path, broker)
    client.holder["sub"] = "operator-a"
    intervention_id = client.post(
        "/api/superadmin/trading/interventions",
        json={
            "account_user_id": "user-1",
            "position_id": "pos-1",
            "reason": "take the exposure off while trading is halted",
            "confirmation": "user-1",
        },
    ).json()["intervention"]["intervention_id"]

    response = _execute(client, intervention_id, "anything")

    assert response.status_code == 409
    assert broker.close_calls == []


def test_a_missing_risk_manager_still_refuses_even_a_close(monkeypatch, tmp_path):
    broker = _Broker([_Position("pos-1")])
    client = _client(monkeypatch, tmp_path, broker)
    intervention_id, approval_ref = _approved(client)
    from core.app_state import app_state

    monkeypatch.setattr(app_state, "risk_manager", None)

    response = _execute(client, intervention_id, approval_ref)

    assert response.status_code == 503
    assert broker.close_calls == []
