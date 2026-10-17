# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The refused attempts have to be reachable from the blotter.

A refused order leaves a decision and no order row — nothing reached the broker.
The single-decision read exists, but it is only reachable if you already hold the
id that travelled on the refusal, and the id lives in a header on a response the
caller may have long since closed. In practice that made the record write-only:
the page that shows working orders could not show why anything was turned away.

``GET /api/trading/risk-decisions`` is the collection that closes that gap. What
it must and must not claim:

* **Empty is measured.** An account with no gate runs reads ``measured: true``
  with an empty list — the ledger was read and holds nothing. A ledger that
  cannot be read is a 503, because an unreadable ledger is not a clean one.
* **Scope holds.** Only the caller's own decisions are returned; another
  account's gate runs do not leak through a collection read.
* **The gate sequence survives the list.** The list serves the same decoded rows
  as the single read, so the gates are still there to drill into — a list that
  flattened them into a count would save bytes and lose the answer.
* **Newest first, bounded.** ``limit`` is clamped to the ledger's own ceiling, so
  the collection cannot become an unbounded scan of every gate run ever made.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import trading
from api.auth import TokenPayload, get_current_user
from persistence.risk_decision_store import RiskDecisionStorageUnavailable

pytestmark = pytest.mark.unit

USER = TokenPayload(sub="trader-1", role="trader", exp=9_999_999_999)


@pytest.fixture()
def ledger(tmp_path, monkeypatch):
    monkeypatch.setenv("HOPEFX_RISK_DECISIONS", str(tmp_path / "risk_decisions.sqlite3"))
    trading.reset_risk_decision_ledger()
    yield trading.risk_decision_ledger()
    trading.reset_risk_decision_ledger()


def a_client(monkeypatch):
    app = FastAPI()
    app.include_router(trading.router)
    app.dependency_overrides[get_current_user] = lambda: USER
    return TestClient(app)


def a_refusal(ledger, *, user: str = "trader-1", reason: str = "Trading halted — kill switch active"):
    record = ledger.record(
        user_ref=user,
        order={"symbol": "EURUSD", "side": "buy", "quantity": 1.0, "order_type": "market"},
        outcome="refused",
        refused_by="kill_switch",
        gates=[
            {"gate": "subscription_gate", "decision": "permit", "reason": ""},
            {"gate": "kill_switch", "decision": "refuse", "reason": reason},
        ],
    )
    return record["decision_id"]


def test_a_refusal_is_listed_with_its_gates_intact(ledger, monkeypatch):
    decision_id = a_refusal(ledger)
    client = a_client(monkeypatch)

    body = client.get("/api/trading/risk-decisions").json()

    assert body["measured"] is True
    assert body["count"] == 1
    assert body["refused"] == 1
    listed = body["decisions"][0]
    assert listed["decision_id"] == decision_id
    assert [g["gate"] for g in listed["gates"]] == ["subscription_gate", "kill_switch"]
    assert listed["gates"][1]["decision"] == "refuse"


def test_an_empty_ledger_reads_as_measured_and_empty(ledger, monkeypatch):
    body = a_client(monkeypatch).get("/api/trading/risk-decisions").json()

    assert body == {
        "decisions": [],
        "count": 0,
        "refused": 0,
        "permitted": 0,
        "limit": 50,
        "measured": True,
    }


def test_another_accounts_decisions_do_not_leak(ledger, monkeypatch):
    a_refusal(ledger, user="trader-1")
    a_refusal(ledger, user="trader-2", reason="not yours")

    body = a_client(monkeypatch).get("/api/trading/risk-decisions").json()

    assert body["count"] == 1
    assert {d["user_ref"] for d in body["decisions"]} == {"trader-1"}
    assert "not yours" not in str(body)


def test_an_unreadable_ledger_is_503_not_an_empty_book(monkeypatch):
    class _Broken:
        def decisions_for_user(self, *_args, **_kwargs):
            raise RiskDecisionStorageUnavailable("disk gone")

    monkeypatch.setattr(trading, "risk_decision_ledger", lambda: _Broken())

    response = a_client(monkeypatch).get("/api/trading/risk-decisions")

    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail["error"] == "risk_decision_ledger_unavailable"
    assert "not a claim" in detail["message"]


# ── a permitted run that never reached the broker ────────────────────────────


def test_a_permit_that_dies_in_routing_still_carries_its_decision(ledger, monkeypatch):
    """All gates permit, the broker refuses, and the permit must not vanish.

    The permit is written before routing by design, so the decision exists. Without
    the header the only handle on it was the ledger's own path — write-only from the
    caller's side, and precisely the case ("I sent it, it did not go, why?") that the
    decision was made to answer.
    """
    from fastapi import HTTPException

    async def _ok(*_args, **_kwargs):
        return None

    async def _no_route(*_args, **_kwargs):
        raise HTTPException(status_code=409, detail={"error": "stale_price", "message": "no live feed tick"})

    for name in ("_admit_order_safety", "_validate_order", "_apply_risk_checks", "_log_compliance"):
        monkeypatch.setattr(trading, name, _ok)
    monkeypatch.setattr(trading, "_route_to_broker", _no_route)
    for name in (
        "_check_subscription_gate",
        "_check_kill_switch",
        "_check_trading_paused",
        "_check_live_deployment_gates",
    ):
        monkeypatch.setattr(trading, name, lambda *_a, **_k: None)

    client = a_client(monkeypatch)
    response = client.post(
        "/api/trading/orders",
        json={"symbol": "EURUSD", "side": "buy", "quantity": 1.0, "order_type": "market"},
    )

    assert response.status_code == 409
    decision_id = response.headers.get("x-risk-decision")
    assert decision_id, "the permit was recorded but the response pointed at nothing"

    decision = ledger.decision(decision_id)
    assert decision is not None
    assert decision["outcome"] == "permitted"
    assert [g["gate"] for g in decision["gates"]] == [
        "subscription_gate",
        "kill_switch",
        "trading_paused",
        "live_deployment_gates",
        "safety_kernel",
        "order_validation",
    ]


def test_the_permit_header_never_replaces_the_routing_failure():
    from fastapi import HTTPException

    failure = HTTPException(status_code=409, detail={"error": "stale_price", "message": "no tick"})
    trading._carry_decision_header(failure, "rd_permitted")

    assert failure.status_code == 409
    assert failure.detail == {"error": "stale_price", "message": "no tick"}
    assert failure.headers == {"X-Risk-Decision": "rd_permitted"}


def test_a_non_http_failure_is_left_untouched():
    from fastapi import HTTPException

    class Boom(RuntimeError):
        pass

    plain = Boom("routing exploded")
    trading._carry_decision_header(plain, "rd_permitted")
    assert not hasattr(plain, "headers")

    # No id: nothing to point at, so no header is invented.
    anonymous = HTTPException(status_code=500, detail="x")
    trading._carry_decision_header(anonymous, "")
    assert anonymous.headers is None
