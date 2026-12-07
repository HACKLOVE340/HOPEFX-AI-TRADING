# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_operator_interventions_are_authorized.py
========================================================
F-75 — the operator surface could read every book and change nothing.

That was the right default and the wrong ceiling. ``trading_oversight.py`` said
so in its own docstring: closing a position from an operator seat "is a separate
decision with different consequences, and it is not smuggled in here." This file
pins the separate decision, in the shape it has to have:

* **A request changes nothing.** It names the account, the position and why.
* **Confirmation must match the account.** A wrong id must be caught by the
  person who meant to type a different one.
* **A second operator must approve.** Self-approval is refused by name.
* **The approval is bound to that exact account and position and is spent once.**
  A stale reference, a reference for a different position, and a replayed
  execution all fail.
* **The book is read back.** ``executed`` is reported only when the position is
  gone from a fresh read; a broker that acknowledges while the position remains
  gets ``unknown``, and a read-back that fails gets ``unknown`` too — never
  "closed" (DEV-009).
* **A live account is refused unless a human turned it on.** The default is
  paper-only.
* **Every step is in the ledger.** An intervention that cannot be recorded is
  refused.

Each of those is also one injected defect in the verification script
(``/tmp/inject_f75.py`` at the time of the fix); the controls below are what
those defects were measured against.
"""

from __future__ import annotations

import pathlib

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user
from api.superadmin import trading_interventions as iv

pytestmark = pytest.mark.unit


# ── Fakes ────────────────────────────────────────────────────────────────────


class _Position:
    def __init__(self, position_id: str, symbol: str = "EURUSD") -> None:
        self.id = position_id
        self.symbol = symbol
        self.side = "long"
        self.quantity = 1.0
        self.entry_price = 1.1
        self.current_price = 1.1
        self.unrealized_pnl = 0.0
        self.opened_at = None


class _Broker:
    """A broker whose acknowledgement and whose book can disagree on purpose."""

    def __init__(self, positions: list[_Position], *, close_removes: bool = True, close_raises: bool = False) -> None:
        self._positions = list(positions)
        self.close_removes = close_removes
        self.close_raises = close_raises
        self.close_calls: list[str] = []
        self.read_count = 0

    async def get_positions(self):
        self.read_count += 1
        return list(self._positions)

    async def close_position(self, position_id: str):
        self.close_calls.append(position_id)
        if self.close_raises:
            raise ConnectionError("broker connection dropped mid-request")
        if self.close_removes:
            self._positions = [p for p in self._positions if p.id != position_id]
            # The close route reads the answer through interpret_broker_ack: only an
            # explicit confirmation is one (a bare P&L dict is an unknown answer).
            return {"success": True, "realized_pnl": 12.5}
        return {"realized_pnl": 0.0}  # acknowledged, book unchanged


class _Resolution:
    def __init__(self, broker, *, isolated: bool = True, reason: str = "") -> None:
        self.broker = broker
        self.isolated = isolated
        self.reason = reason


class _Registry:
    def __init__(self, resolution: _Resolution) -> None:
        self._resolution = resolution

    async def resolve(self, user_id: str):
        return self._resolution


def _user(sub: str) -> TokenPayload:
    return TokenPayload(sub=sub, role="superadmin", two_factor_verified=True)


def _client(monkeypatch, tmp_path, *, broker=None, isolated=True, mode="paper", sub="operator-a"):
    """An app with the real router, a durable ledger, and no audit DB."""
    monkeypatch.setenv("HOPEFX_INTERVENTION_LEDGER", str(tmp_path / "interventions.sqlite3"))
    monkeypatch.setenv("HOPEFX_APPROVAL_STORE_PATH", str(tmp_path / "approvals.sqlite3"))
    if mode is None:
        monkeypatch.delenv("HOPEFX_OPERATOR_INTERVENTIONS", raising=False)
    else:
        monkeypatch.setenv("HOPEFX_OPERATOR_INTERVENTIONS", mode)
    iv.reset_stores()

    if broker is not None:
        registry = _Registry(_Resolution(broker, isolated=isolated, reason="" if isolated else "shared venue account"))
        monkeypatch.setattr("core.account_registry.get_account_registry", lambda: registry)

    # The execute route runs `risk.enforcement.enforce_pre_trade_gates()` (since
    # 97108ffcf), which refuses 503 "risk manager not initialised" when
    # `app_state.risk_manager` is None, as it is in a bare test app. Install a real
    # RiskManager for this test and let monkeypatch put the attribute back; the
    # route is not made to tolerate a missing one.
    from core.app_state import app_state
    from risk.manager import RiskManager

    monkeypatch.setattr(app_state, "risk_manager", RiskManager())

    app = FastAPI()
    app.include_router(iv.router, prefix="/api/superadmin")
    # The acting operator is settable: dual control is the whole point, and a
    # harness that cannot be two people cannot test it.
    holder = {"sub": sub}
    app.dependency_overrides[get_current_user] = lambda: _user(holder["sub"])
    client = TestClient(app)
    client.acting_as = holder  # type: ignore[attr-defined]
    return client


def _as(client, sub: str) -> None:
    """Act as a different operator on the same app."""
    client.acting_as["sub"] = sub  # type: ignore[attr-defined]


def _request(
    client,
    *,
    account="user-1",
    position="pos-1",
    reason="book exposure must be closed before the audit",
    sub="operator-a",
):
    _as(client, sub)
    return client.post(
        "/api/superadmin/trading/interventions",
        json={
            "account_user_id": account,
            "position_id": position,
            "reason": reason,
            "confirmation": account,
        },
    )


def _approve(client, intervention_id, *, sub="operator-b", note=""):
    _as(client, sub)
    return client.post(f"/api/superadmin/trading/interventions/{intervention_id}/approve", json={"note": note})


# ── Control 1: a request changes nothing ─────────────────────────────────────


def test_a_request_closes_nothing_and_says_so(monkeypatch, tmp_path):
    broker = _Broker([_Position("pos-1")])
    client = _client(monkeypatch, tmp_path, broker=broker)

    response = _request(client)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["created"] is True
    assert body["intervention"]["state"] == "requested", body
    assert broker.close_calls == [], "a request must not touch the venue"
    assert body["next"], "the caller must be told what happens next"


def test_a_confirmation_that_does_not_match_the_account_is_refused(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path, broker=_Broker([_Position("pos-1")]))
    response = client.post(
        "/api/superadmin/trading/interventions",
        json={
            "account_user_id": "user-1",
            "position_id": "pos-1",
            "reason": "exposure must come down before the audit",
            "confirmation": "user-2",
        },
    )
    assert response.status_code == 400, response.text
    assert "confirmation_mismatch" in response.json()["detail"]


def test_a_retried_request_is_the_same_request(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path, broker=_Broker([_Position("pos-1")]))
    first = _request(client).json()
    second = _request(client).json()
    assert second["created"] is False, "a dropped connection must not double-request"
    assert second["intervention"]["intervention_id"] == first["intervention"]["intervention_id"]


# ── Control 2: dual control ──────────────────────────────────────────────────


def test_the_requester_cannot_approve_their_own_intervention(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path, broker=_Broker([_Position("pos-1")]), sub="operator-a")
    intervention_id = _request(client, sub="operator-a").json()["intervention"]["intervention_id"]

    response = _approve(client, intervention_id, sub="operator-a")
    assert response.status_code == 403, response.text
    assert "self_approval" in response.json()["detail"], "a workflow one person can complete alone is not dual control"


def test_a_different_operator_can_approve_and_the_ledger_records_both(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path, broker=_Broker([_Position("pos-1")]), sub="operator-a")
    intervention_id = _request(client).json()["intervention"]["intervention_id"]

    response = _approve(client, intervention_id, sub="operator-b", note="reviewed the exposure")
    assert response.status_code == 200, response.text
    assert response.json()["approval_ref"], "an approval must be issued"

    history = client.get(f"/api/superadmin/trading/interventions/{intervention_id}").json()
    states = [(e["state"], e["actor"]) for e in history["events"]]
    assert states == [("requested", "operator-a"), ("approved", "operator-b")], states


def test_an_unapproved_intervention_cannot_be_executed(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path, broker=_Broker([_Position("pos-1")]), sub="operator-a")
    intervention_id = _request(client).json()["intervention"]["intervention_id"]

    response = client.post(
        f"/api/superadmin/trading/interventions/{intervention_id}/execute",
        json={"approval_ref": "anything"},
    )
    assert response.status_code == 409, response.text
    assert "not_approved" in response.json()["detail"]


# ── Control 3: the approval is bound and spent once ──────────────────────────


def test_an_unknown_approval_reference_is_refused(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path, broker=_Broker([_Position("pos-1")]), sub="operator-a")
    intervention_id = _request(client).json()["intervention"]["intervention_id"]
    _approve(client, intervention_id, sub="operator-b")

    response = client.post(
        f"/api/superadmin/trading/interventions/{intervention_id}/execute",
        json={"approval_ref": "not-a-real-approval"},
    )
    assert response.status_code == 403, response.text
    assert "approval_not_valid" in response.json()["detail"]


def test_a_spent_approval_cannot_be_replayed(monkeypatch, tmp_path):
    broker = _Broker([_Position("pos-1")])
    client = _client(monkeypatch, tmp_path, broker=broker, sub="operator-a")
    intervention_id = _request(client).json()["intervention"]["intervention_id"]
    approval_ref = _approve(client, intervention_id, sub="operator-b").json()["approval_ref"]

    first = client.post(
        f"/api/superadmin/trading/interventions/{intervention_id}/execute",
        json={"approval_ref": approval_ref},
    )
    assert first.status_code == 200, first.text
    assert first.json()["state"] == "executed", first.text
    assert broker.close_calls == ["pos-1"]

    second = client.post(
        f"/api/superadmin/trading/interventions/{intervention_id}/execute",
        json={"approval_ref": approval_ref},
    )
    assert second.status_code in {403, 409}, second.text
    assert broker.close_calls == ["pos-1"], "a spent approval must not close a second time"


def test_an_approval_for_one_position_cannot_close_another(monkeypatch, tmp_path):
    """The binding is over the parameters, not over 'an intervention'."""
    broker = _Broker([_Position("pos-1"), _Position("pos-2")])
    client = _client(monkeypatch, tmp_path, broker=broker, sub="operator-a")

    first = _request(client, position="pos-1").json()["intervention"]["intervention_id"]
    approval_ref = _approve(client, first, sub="operator-b").json()["approval_ref"]

    other = _request(client, position="pos-2").json()["intervention"]["intervention_id"]
    _approve(client, other, sub="operator-b")

    # pos-2's route executed with pos-1's approval: different parameters, so the
    # stored binding does not match.
    response = client.post(
        f"/api/superadmin/trading/interventions/{other}/execute",
        json={"approval_ref": approval_ref},
    )
    assert response.status_code == 403, response.text
    assert "approval_not_valid" in response.json()["detail"]
    assert broker.close_calls == []


# ── Control 4: read-back decides, not the acknowledgement ────────────────────


def test_an_acknowledgement_that_did_not_close_anything_is_unknown(monkeypatch, tmp_path):
    broker = _Broker([_Position("pos-1")], close_removes=False)
    client = _client(monkeypatch, tmp_path, broker=broker, sub="operator-a")
    intervention_id = _request(client).json()["intervention"]["intervention_id"]
    approval_ref = _approve(client, intervention_id, sub="operator-b").json()["approval_ref"]

    response = client.post(
        f"/api/superadmin/trading/interventions/{intervention_id}/execute",
        json={"approval_ref": approval_ref},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["state"] == "unknown", f"an acknowledgement is not an outcome: {body}"
    assert body["observed_closed"] is False
    assert "still in the book" in body["detail"]

    events = client.get(f"/api/superadmin/trading/interventions/{intervention_id}").json()["events"]
    assert events[-1]["state"] == "unknown", events


def test_a_broker_that_raises_leaves_the_outcome_unknown_not_failed(monkeypatch, tmp_path):
    broker = _Broker([_Position("pos-1")], close_raises=True)
    client = _client(monkeypatch, tmp_path, broker=broker, sub="operator-a")
    intervention_id = _request(client).json()["intervention"]["intervention_id"]
    approval_ref = _approve(client, intervention_id, sub="operator-b").json()["approval_ref"]

    response = client.post(
        f"/api/superadmin/trading/interventions/{intervention_id}/execute",
        json={"approval_ref": approval_ref},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["state"] == "unknown", body
    assert body["observed_closed"] is None, "unmeasured is not False"


def test_a_verified_close_is_reported_as_executed(monkeypatch, tmp_path):
    broker = _Broker([_Position("pos-1")])
    client = _client(monkeypatch, tmp_path, broker=broker, sub="operator-a")
    intervention_id = _request(client).json()["intervention"]["intervention_id"]
    approval_ref = _approve(client, intervention_id, sub="operator-b").json()["approval_ref"]

    body = client.post(
        f"/api/superadmin/trading/interventions/{intervention_id}/execute",
        json={"approval_ref": approval_ref},
    ).json()
    assert body["state"] == "executed", body
    assert body["observed_closed"] is True
    assert body["realized_pnl"] == 12.5
    assert broker.read_count >= 2, "the book must be read before and after the close"


# ── Control 5: the mode gates what may be touched ────────────────────────────


def test_a_shared_live_account_is_refused_by_default(monkeypatch, tmp_path):
    broker = _Broker([_Position("pos-1")])
    client = _client(monkeypatch, tmp_path, broker=broker, isolated=False, mode=None, sub="operator-a")
    intervention_id = _request(client).json()["intervention"]["intervention_id"]
    approval_ref = _approve(client, intervention_id, sub="operator-b").json()["approval_ref"]

    response = client.post(
        f"/api/superadmin/trading/interventions/{intervention_id}/execute",
        json={"approval_ref": approval_ref},
    )
    assert response.status_code == 403, response.text
    assert "live_account_not_enabled" in response.json()["detail"]
    assert broker.close_calls == [], "the refusal must come before the venue is touched"


def test_mode_off_refuses_at_the_door(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path, broker=_Broker([_Position("pos-1")]), mode="off")
    response = _request(client)
    assert response.status_code == 503, response.text
    assert "interventions_disabled" in response.json()["detail"]


def test_the_queue_reports_the_mode_it_is_operating_in(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path, broker=None, mode="live")
    body = client.get("/api/superadmin/trading/interventions").json()
    assert body["mode"] == "live", "the mode is reported, not implied"
    assert body["dual_control"] is True
    assert body["pending"] == []


# ── Control 6: the ledger is the record, and it is durable ───────────────────


def test_the_ledger_refuses_an_in_memory_database():
    from persistence.intervention_store import DurableInterventionStore

    with pytest.raises(ValueError, match="durable, not process-local memory"):
        DurableInterventionStore(":memory:")


def test_the_ledger_survives_a_new_store_object(monkeypatch, tmp_path):
    """The record outlives the process that made it."""
    from persistence.intervention_store import DurableInterventionStore

    path = tmp_path / "ledger.sqlite3"
    first = DurableInterventionStore(path)
    first.append(intervention_id="iv-1", state="requested", actor="operator-a", detail={"reason": "x"})
    first.append(intervention_id="iv-1", state="approved", actor="operator-b")

    second = DurableInterventionStore(path)  # a new process
    events = second.history("iv-1")
    assert [e["state"] for e in events] == ["requested", "approved"], events
    assert second.latest("iv-1")["requested_by"] == "operator-a"


def test_a_position_that_is_not_held_is_not_reported_as_a_success(monkeypatch, tmp_path):
    broker = _Broker([_Position("pos-9")])
    client = _client(monkeypatch, tmp_path, broker=broker, sub="operator-a")
    intervention_id = _request(client, position="pos-1").json()["intervention"]["intervention_id"]
    approval_ref = _approve(client, intervention_id, sub="operator-b").json()["approval_ref"]

    response = client.post(
        f"/api/superadmin/trading/interventions/{intervention_id}/execute",
        json={"approval_ref": approval_ref},
    )
    assert response.status_code == 404, response.text
    assert "position_not_found" in response.json()["detail"]
    assert broker.close_calls == []


def test_an_intervention_left_executing_by_a_restart_is_reconciled_to_unknown(monkeypatch, tmp_path):
    """A crash mid-attempt must not leave the queue claiming an attempt is running."""
    from persistence.intervention_store import DurableInterventionStore

    store = DurableInterventionStore(tmp_path / "ledger.sqlite3")
    store.append(intervention_id="iv-crash", state="requested", actor="operator-a", detail={})
    store.append(intervention_id="iv-crash", state="approved", actor="operator-b", detail={})
    store.append(intervention_id="iv-crash", state="executing", actor="operator-b", detail={})

    reconciled = store.reconcile_after_restart()
    assert [i["intervention_id"] for i in reconciled] == ["iv-crash"]

    latest = store.latest("iv-crash")
    assert latest["state"] == "unknown", (
        f"an interrupted attempt is an unmeasured outcome, not an in-progress one: {latest}"
    )
    assert "restart" in latest["detail"]["reason"]
    assert latest["detail"]["requires_operator_review"] is True
    assert store.reconcile_after_restart() == [], "reconciliation must be idempotent"


def test_the_queue_reports_and_corrects_a_stuck_intervention(monkeypatch, tmp_path):
    """The read surface an operator uses is where a stuck attempt gets corrected."""
    from persistence.intervention_store import DurableInterventionStore

    # The same file the app will read: `_client` points the ledger at
    # tmp_path/"interventions.sqlite3".
    path = tmp_path / "interventions.sqlite3"
    seed = DurableInterventionStore(path)
    seed.append(intervention_id="iv-stuck", state="requested", actor="operator-a", detail={})
    seed.append(intervention_id="iv-stuck", state="approved", actor="operator-b", detail={})
    seed.append(intervention_id="iv-stuck", state="executing", actor="operator-b", detail={})

    client = _client(monkeypatch, tmp_path, broker=None)
    body = client.get("/api/superadmin/trading/interventions").json()
    assert body["reconciled_after_restart"] == ["iv-stuck"], body
    assert [i["state"] for i in body["pending"]] == ["unknown"] or body["pending"] == [], body


def test_the_read_only_oversight_module_still_cannot_act():
    """The promise in ``trading_oversight.py`` is checked, not just written."""
    source = (pathlib.Path(__file__).resolve().parents[2] / "api" / "superadmin" / "trading_oversight.py").read_text()
    for verb in ("@router.post", "@router.put", "@router.patch", "@router.delete"):
        assert verb not in source, (
            f"{verb} appeared in the read-only oversight module; the action path belongs in "
            "trading_interventions.py (F-75)"
        )
