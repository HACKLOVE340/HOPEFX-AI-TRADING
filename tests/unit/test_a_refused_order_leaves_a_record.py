# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_a_refused_order_leaves_a_record.py
==================================================
F-77 — the pre-trade decision, and the record that outlives the response.

The gates that decide whether an order may reach a broker already ran. What did
not exist was any way to read that decision back: a permitted order wrote
``logger.debug``, a refused one raised its 403 in that single response, and
afterwards the two left the same shape of record. "Why was this order allowed?"
had no answer — which is why the drill-down built for WP-07 step 3 stops at a
hop marked *not recorded*.

Controls:

* **Both outcomes are recorded.** A permit is written before the broker is
  asked, so an order that exists always has a decision behind it; a refusal is
  written even though no order exists — that is the case somebody asks about.
* **A refusal names the gate that refused**, and the id travels on the refusal
  the caller already receives, because a refused order has no order id to look
  it up by.
* **A refusal is never re-attributed.** If the sequence refuses without naming a
  gate, the record says exactly that instead of blaming whichever gate ran last.
* **The ledger is durable or it is refused.** ``:memory:`` is rejected in the
  constructor, and a permit that cannot be recorded does not proceed: a trade
  nobody can evidence is not one this platform places. A *refusal* that cannot
  be recorded still refuses — the safe direction — and does not replace the
  caller's 403 with a ledger error.
* **The read distinguishes three different things**: a recorded decision; an
  order with no linked decision (200 with ``recorded: false`` and a reason that
  is explicitly *not* a claim that nothing was checked); and a ledger that could
  not be read (503 — never 404, because the absence of the store is not the
  absence of a decision).
* **Scope holds.** Another account's order and another account's decision are
  both 404 — the same answer as an unknown id, so the ids stay unenumerable.
* **The link is insert-once.** "Which decision permitted this order" has one
  answer; a second permit does not quietly replace the first.
* **The hash covers what it says it covers.** Request fields only, stated in the
  row, stable for the same request and different for a different one.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from api import trading
from api.auth import TokenPayload, get_current_user
from persistence.risk_decision_store import (
    HASHED_INPUT_FIELDS,
    PreTradeDecisionLedger,
    RiskDecisionStorageUnavailable,
    inputs_hash,
)

pytestmark = pytest.mark.unit

USER = TokenPayload(sub="trader-1", role="trader", exp=9_999_999_999)
OTHER = TokenPayload(sub="trader-2", role="trader", exp=9_999_999_999)


# ── fixtures ─────────────────────────────────────────────────────────────────


@pytest.fixture()
def ledger(tmp_path, monkeypatch):
    """A fresh durable ledger per test, wired into the module the routes use."""
    path = tmp_path / "risk_decisions.sqlite3"
    monkeypatch.setenv("HOPEFX_RISK_DECISIONS", str(path))
    trading.reset_risk_decision_ledger()
    yield trading.risk_decision_ledger()
    trading.reset_risk_decision_ledger()


def an_order(**overrides):
    payload = {
        "symbol": "EURUSD",
        "side": "buy",
        "quantity": 1.0,
        "order_type": "market",
        "stop_loss": 1.0700,
        "take_profit": 1.1000,
        "limit_price": None,
    }
    payload.update(overrides)
    return trading.OrderRequest(**payload)


def a_client(monkeypatch, orders):
    """The trading router on a small app, with the caller and the book stubbed.

    `_collect_orders` is the ownership boundary the list already resolves
    through, so stubbing it is stubbing the account, not the check. Patched
    through `monkeypatch` rather than assigned: a helper that leaves the module
    patched makes every later test in the session read these two orders, which
    is a defect that shows up as somebody else's suite failing.
    """
    app = FastAPI()
    app.include_router(trading.router)
    app.dependency_overrides[get_current_user] = lambda: USER

    async def _stub(user, status_filter=None):
        return list(orders)

    monkeypatch.setattr(trading, "_collect_orders", _stub)
    return TestClient(app)


class _FakeAccount:
    balance = 10_000.0
    equity = 10_000.0
    margin = 100.0
    free_margin = 9_900.0
    margin_level = 9_900.0


class _Assessment:
    def __init__(self, can_trade: bool, reason: list[str] | None = None) -> None:
        self.can_trade = can_trade
        self.reason = reason or []
        self.messages = reason or []


class _Resolution:
    isolated = False
    broker = None


@pytest.fixture()
def risk_manager(monkeypatch):
    """The gate path with the broker and the risk manager stubbed, and `gates` captured."""

    class _Manager:
        def __init__(self) -> None:
            self.assessment = _Assessment(True)
            self.size_ok = (True, "")
            self.cvar = (True, "CVaR 0.9% below 3%")
            self.price = 1.0800

        def assess_risk(self, account, positions):
            return self.assessment

        def can_open_position(self, notional):
            return self.size_ok

        def check_cvar_pre_trade(self):
            return self.cvar

    manager = _Manager()

    class _State:
        risk_manager = manager

    async def _user_broker_call(user_id, method, *args, **kwargs):
        if method == "get_account_info":
            return _FakeAccount()
        if method == "get_positions":
            return []
        return None

    async def _resolve(user_id):
        return _Resolution()

    async def _call(broker, name, *args, **kwargs):
        return manager.price

    monkeypatch.setattr(trading, "app_state", _State(), raising=False)
    monkeypatch.setattr(trading, "_user_broker_call", _user_broker_call)
    monkeypatch.setattr(trading, "_resolve_account", _resolve)
    monkeypatch.setattr(trading, "_call_on", _call, raising=False)
    monkeypatch.setattr(trading, "_order_reference_price", lambda symbol: manager.price)
    return manager


def run_gates(order, manager=None):
    gates: list[dict] = []
    asyncio.get_event_loop_policy().new_event_loop().run_until_complete(
        trading._apply_risk_checks(order, USER.sub, gates=gates)
    )
    return gates


def gate_names(gates) -> list[str]:
    return [g["gate"] for g in gates]


# ── the store ────────────────────────────────────────────────────────────────


def test_the_ledger_refuses_to_be_process_local(tmp_path):
    with pytest.raises(ValueError, match="durable"):
        PreTradeDecisionLedger(":memory:")


def test_a_permitted_decision_is_written_and_read_back(ledger):
    record = ledger.record(
        user_ref=USER.sub,
        order=an_order().model_dump(),
        gates=[
            {"gate": "kill_switch", "decision": "permit", "reason": "not engaged"},
            {"gate": "cvar_pre_trade", "decision": "permit", "reason": "CVaR 0.9% below 3%"},
        ],
        outcome="permitted",
    )
    assert record["outcome"] == "permitted"
    assert record["refused_by"] is None
    assert [g["gate"] for g in record["gates"]] == ["kill_switch", "cvar_pre_trade"]
    assert record["inputs_hash"] == inputs_hash(an_order().model_dump())

    # read back through the same store, not from the value the writer kept
    fetched = ledger.decision(record["decision_id"])
    assert fetched is not None and fetched["decision_id"] == record["decision_id"]


def test_a_refusal_must_name_its_gate(ledger):
    with pytest.raises(ValueError, match="name the gate"):
        ledger.record(
            user_ref=USER.sub,
            order=an_order().model_dump(),
            gates=[{"gate": "cvar_pre_trade", "decision": "refuse", "reason": "breached"}],
            outcome="refused",  # no refused_by
        )


def test_a_permit_cannot_name_a_refusing_gate(ledger):
    with pytest.raises(ValueError, match="cannot name a refusing gate"):
        ledger.record(
            user_ref=USER.sub,
            order=an_order().model_dump(),
            gates=[{"gate": "cvar_pre_trade", "decision": "permit", "reason": ""}],
            outcome="permitted",
            refused_by="cvar_pre_trade",
        )


def test_an_unknown_gate_decision_is_refused_at_write_time(ledger):
    with pytest.raises(ValueError, match="unknown gate decision"):
        ledger.record(
            user_ref=USER.sub,
            order=an_order().model_dump(),
            gates=[{"gate": "cvar_pre_trade", "decision": "maybe", "reason": ""}],
            outcome="permitted",
        )


def test_a_decision_must_record_at_least_one_gate(ledger):
    with pytest.raises(ValueError, match="at least one gate"):
        ledger.record(user_ref=USER.sub, order=an_order().model_dump(), gates=[], outcome="permitted")


def test_the_link_is_insert_once(ledger):
    first = ledger.record(
        user_ref=USER.sub,
        order=an_order().model_dump(),
        gates=[{"gate": "kill_switch", "decision": "permit", "reason": ""}],
        outcome="permitted",
    )
    second = ledger.record(
        user_ref=USER.sub,
        order=an_order().model_dump(),
        gates=[{"gate": "kill_switch", "decision": "permit", "reason": ""}],
        outcome="permitted",
    )
    assert ledger.link_order(first["decision_id"], "o-1") is True
    assert ledger.link_order(second["decision_id"], "o-1") is False
    linked = ledger.decision_for_order("o-1")
    assert linked is not None and linked["decision_id"] == first["decision_id"]
    assert ledger.link_count() == 1
    assert ledger.count() == 2  # both decisions exist; only one is linked


def test_an_unlinked_order_reads_as_no_decision_rather_than_a_guess(ledger):
    """Not "None because the ledger is empty" — there is a decision, and it is
    somebody else's order. An unlinked id must not collect the nearest one."""
    ledger.record(
        user_ref=USER.sub,
        order=an_order().model_dump(),
        gates=[{"gate": "kill_switch", "decision": "permit", "reason": ""}],
        outcome="permitted",
    )
    assert ledger.decision_for_order("o-never-seen") is None


def test_a_scope_keeps_one_account_out_of_anothers_decisions(ledger):
    ledger.record(
        user_ref=USER.sub,
        order=an_order().model_dump(),
        gates=[{"gate": "kill_switch", "decision": "permit", "reason": ""}],
        outcome="permitted",
    )
    ledger.record(
        user_ref=OTHER.sub,
        order=an_order().model_dump(),
        gates=[{"gate": "kill_switch", "decision": "permit", "reason": ""}],
        outcome="permitted",
    )
    assert [d["user_ref"] for d in ledger.decisions_for_user(USER.sub)] == [USER.sub]
    assert [d["user_ref"] for d in ledger.decisions_for_user(OTHER.sub)] == [OTHER.sub]


def test_an_unwritable_ledger_says_so_instead_of_degrading(tmp_path):
    # a path under a regular file: the parent "directory" can never be created
    blocked = tmp_path / "a-file"
    blocked.write_text("not a directory")
    with pytest.raises(RiskDecisionStorageUnavailable):
        PreTradeDecisionLedger(blocked / "nested" / "decisions.sqlite3")


def test_the_inputs_hash_covers_the_request_and_says_so(ledger, tmp_path):
    same = inputs_hash(an_order().model_dump()) == inputs_hash(an_order().model_dump())
    different = inputs_hash(an_order().model_dump()) != inputs_hash(an_order(quantity=2.0).model_dump())
    assert same and different

    record = ledger.record(
        user_ref=USER.sub,
        order=an_order().model_dump(),
        gates=[{"gate": "kill_switch", "decision": "permit", "reason": ""}],
        outcome="permitted",
    )
    # the claim is checked as a claim: it must open with exactly the fields it
    # covers, so a statement that quietly widens what the hash covered fails here
    opening = record["inputs_cover"].split(" — ")[0]
    assert opening == "sha256 over the submitted request fields " + ", ".join(HASHED_INPUT_FIELDS)
    assert "not account state" in record["inputs_cover"]


# ── the gate run ─────────────────────────────────────────────────────────────


def test_a_permitted_run_records_every_gate_in_order(ledger, risk_manager):
    gates = run_gates(an_order())
    assert gate_names(gates) == [
        "risk_manager_available",
        # A shared account consults the durable unreconciled-fill barrier (2c18518f): a
        # broker-confirmed fill with no known price blocks new orders on the symbol.
        "unreconciled_fill",
        "risk_manager_halt",
        "account_risk_assessment",
        "position_size_gate",
        "cvar_pre_trade",
    ]
    assert all(g["decision"] == "permit" for g in gates)
    assert "notional" in gates[4]["reason"]  # the size gate's own arithmetic, not a summary


def test_a_cvar_breach_records_the_refusal_and_the_reason_the_caller_sees(ledger, risk_manager):
    risk_manager.cvar = (False, "portfolio CVaR 3.4% above the 3% cap")
    gates: list[dict] = []
    with pytest.raises(HTTPException) as caught:
        asyncio.new_event_loop().run_until_complete(trading._apply_risk_checks(an_order(), USER.sub, gates=gates))
    assert caught.value.status_code == 403
    refused = [g for g in gates if g["decision"] == "refuse"]
    assert refused and refused[-1]["gate"] == "cvar_pre_trade"
    assert refused[-1]["reason"] == caught.value.detail  # the caller's words, not a rephrasing
    assert "cvar_pre_trade" not in [g["gate"] for g in gates if g["decision"] == "permit"]


def test_the_account_check_records_its_own_refusal(ledger, risk_manager):
    risk_manager.assessment = _Assessment(False, ["daily loss limit reached"])
    gates: list[dict] = []
    with pytest.raises(HTTPException) as caught:
        asyncio.new_event_loop().run_until_complete(trading._apply_risk_checks(an_order(), USER.sub, gates=gates))
    assert caught.value.status_code == 403
    refused = [g for g in gates if g["decision"] == "refuse"]
    assert refused[-1]["gate"] == "account_risk_assessment"
    assert "daily loss limit reached" in refused[-1]["reason"]
    assert "cvar_pre_trade" not in [g["gate"] for g in gates]  # the sequence stopped at the refusal


def test_the_size_gate_records_its_own_refusal(ledger, risk_manager):
    risk_manager.size_ok = (False, "notional 12000.00 exceeds the per-position limit")
    gates: list[dict] = []
    with pytest.raises(HTTPException) as caught:
        asyncio.new_event_loop().run_until_complete(trading._apply_risk_checks(an_order(), USER.sub, gates=gates))
    assert caught.value.status_code == 403
    refused = [g for g in gates if g["decision"] == "refuse"]
    assert refused[-1]["gate"] == "position_size_gate"
    assert refused[-1]["reason"] == caught.value.detail


def test_an_absent_risk_manager_is_a_recorded_refusal_not_a_silent_pass(ledger, monkeypatch):
    class _Empty:
        risk_manager = None

    monkeypatch.setattr(trading, "app_state", _Empty(), raising=False)
    gates: list[dict] = []
    with pytest.raises(HTTPException) as caught:
        asyncio.new_event_loop().run_until_complete(trading._apply_risk_checks(an_order(), USER.sub, gates=gates))
    assert caught.value.status_code == 503
    assert gates == [
        {
            "gate": "risk_manager_available",
            "decision": "refuse",
            "reason": "Risk manager unavailable — order rejected for safety",
        }
    ]


# ── the recorders the order route drives ─────────────────────────────────────


def test_the_sync_recorder_keeps_the_gates_own_words():
    """`_run_gate` wraps the four checks that run before any of this."""
    gates: list[dict] = []
    assert trading._run_gate(gates, "kill_switch", lambda: (True, "not engaged")) == (True, "not engaged")
    assert gates == [{"gate": "kill_switch", "decision": "permit", "reason": "not engaged"}]

    def _refuse():
        raise HTTPException(status_code=403, detail="kill switch engaged by the operator")

    with pytest.raises(HTTPException):
        trading._run_gate(gates, "trading_paused", _refuse)
    assert gates[-1] == {
        "gate": "trading_paused",
        "decision": "refuse",
        "reason": "kill switch engaged by the operator",  # verbatim: the caller's own words
    }


def test_the_async_recorder_records_then_propagates():
    gates: list[dict] = []

    async def _permit():
        return "the broker is reachable"

    async def _refuse():
        raise HTTPException(status_code=503, detail="safety kernel unavailable")

    assert (
        asyncio.new_event_loop().run_until_complete(trading._run_gate_async(gates, "safety_kernel", _permit))
        == "the broker is reachable"
    )
    assert gates[0]["decision"] == "permit" and gates[0]["reason"] == "the broker is reachable"

    with pytest.raises(HTTPException):
        asyncio.new_event_loop().run_until_complete(trading._run_gate_async(gates, "order_validation", _refuse))
    assert gates[-1]["gate"] == "order_validation"
    assert gates[-1]["decision"] == "refuse"
    assert gates[-1]["reason"] == "safety kernel unavailable"


def test_the_refusing_gate_is_named_by_its_own_record_not_by_position():
    """Attribution must hold even if a further entry is appended after the refusal."""
    gates = [
        {"gate": "kill_switch", "decision": "permit", "reason": "not engaged"},
        {"gate": "cvar_pre_trade", "decision": "refuse", "reason": "breached"},
        {"gate": "postscript", "decision": "permit", "reason": "appended after the refusal"},
    ]
    assert trading._refusing_gate(gates) == "cvar_pre_trade"


# ── recording the refusal the caller receives ────────────────────────────────


def test_a_refusal_is_recorded_and_its_id_travels_on_the_response(ledger):
    gates = [
        {"gate": "kill_switch", "decision": "permit", "reason": "not engaged"},
        {"gate": "cvar_pre_trade", "decision": "refuse", "reason": "CVaR limit breached: too much tail risk"},
    ]
    decision_id = trading._record_refusal(USER.sub, an_order(), gates, "idem-1")
    assert decision_id.startswith("rd_")
    stored = ledger.decision(decision_id)
    assert stored is not None
    assert stored["outcome"] == "refused" and stored["refused_by"] == "cvar_pre_trade"
    assert stored["request_ref"] == "idem-1"
    assert ledger.link_count() == 0  # nothing reached a broker, so there is no order to link

    exc = trading._with_decision_header(HTTPException(status_code=403, detail="CVaR limit breached"), decision_id)
    assert exc.headers["X-Risk-Decision"] == decision_id
    assert exc.detail == "CVaR limit breached"  # the caller's message is untouched


def test_a_refusal_that_names_no_gate_says_exactly_that(ledger):
    decision_id = trading._record_refusal(USER.sub, an_order(), [], None)
    stored = ledger.decision(decision_id)
    assert stored is not None
    assert stored["refused_by"] == "pre_trade_sequence"
    assert stored["gates"][-1]["reason"].endswith("without naming a gate")


def test_a_refusal_that_cannot_be_written_still_refuses_without_a_bogus_header(ledger, monkeypatch):
    def _boom(**kwargs):
        raise RiskDecisionStorageUnavailable("disk gone")

    monkeypatch.setattr(ledger, "record", _boom)
    decision_id = trading._record_refusal(USER.sub, an_order(), [], None)
    assert decision_id == ""
    exc = trading._with_decision_header(HTTPException(status_code=403, detail="Risk check failed"), decision_id)
    assert exc.headers is None or "X-Risk-Decision" not in (exc.headers or {})


def test_an_unrecordable_permit_raises_rather_than_being_swallowed(ledger, monkeypatch):
    """The 503 path in `place_order` depends on this not being caught here."""

    def _boom(**kwargs):
        raise RiskDecisionStorageUnavailable("disk gone")

    monkeypatch.setattr(ledger, "record", _boom)
    with pytest.raises(RiskDecisionStorageUnavailable):
        trading._record_decision(
            USER.sub, an_order(), [{"gate": "kill_switch", "decision": "permit", "reason": ""}], outcome="permitted"
        )


# ── the reads ────────────────────────────────────────────────────────────────


def test_the_read_returns_the_decision_linked_to_the_order(ledger, monkeypatch):
    record = ledger.record(
        user_ref=USER.sub,
        order=an_order().model_dump(),
        gates=[{"gate": "cvar_pre_trade", "decision": "permit", "reason": "CVaR 0.9% below 3%"}],
        outcome="permitted",
    )
    ledger.link_order(record["decision_id"], "o-8843")
    client = a_client(monkeypatch, [{"order_id": "o-8843", "symbol": "EURUSD", "side": "buy"}])

    body = client.get("/api/trading/orders/o-8843/risk-decision").json()
    assert body["recorded"] is True
    assert body["decision"]["decision_id"] == record["decision_id"]
    assert body["decision"]["gates"][0]["gate"] == "cvar_pre_trade"
    assert body["reason"] is None


def test_an_order_with_no_linked_decision_is_not_a_404_and_not_a_claim(ledger, monkeypatch):
    client = a_client(monkeypatch, [{"order_id": "o-old", "symbol": "EURUSD", "side": "buy"}])
    response = client.get("/api/trading/orders/o-old/risk-decision")
    assert response.status_code == 200
    body = response.json()
    assert body["recorded"] is False
    assert body["decision"] is None
    assert "before the decision ledger existed" in body["reason"]
    assert body["not_a_claim"] == "this is not a claim that no risk check ran"


def test_another_accounts_order_is_404_on_the_decision_read(ledger, monkeypatch):
    ledger.record(
        user_ref=OTHER.sub,
        order=an_order().model_dump(),
        gates=[{"gate": "kill_switch", "decision": "permit", "reason": ""}],
        outcome="permitted",
    )
    client = a_client(monkeypatch, [{"order_id": "o-mine", "symbol": "EURUSD", "side": "buy"}])
    response = client.get("/api/trading/orders/o-theirs/risk-decision")
    assert response.status_code == 404
    assert "not found" in json.dumps(response.json())


def test_an_unreadable_ledger_is_503_and_never_a_404(ledger, monkeypatch):
    def _boom(*args, **kwargs):
        raise RiskDecisionStorageUnavailable("ledger unreadable")

    monkeypatch.setattr(ledger, "decision_for_order", _boom)
    client = a_client(monkeypatch, [{"order_id": "o-8843", "symbol": "EURUSD", "side": "buy"}])
    response = client.get("/api/trading/orders/o-8843/risk-decision")
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail["error"] == "risk_decision_ledger_unavailable"
    assert "not a claim that no decision was recorded" in detail["message"]


def test_a_decision_id_lookup_is_scoped_to_its_owner(ledger, monkeypatch):
    mine = ledger.record(
        user_ref=USER.sub,
        order=an_order().model_dump(),
        gates=[{"gate": "cvar_pre_trade", "decision": "refuse", "reason": "breached"}],
        outcome="refused",
        refused_by="cvar_pre_trade",
    )
    theirs = ledger.record(
        user_ref=OTHER.sub,
        order=an_order().model_dump(),
        gates=[{"gate": "cvar_pre_trade", "decision": "refuse", "reason": "breached"}],
        outcome="refused",
        refused_by="cvar_pre_trade",
    )
    client = a_client(monkeypatch, [])

    own = client.get(f"/api/trading/risk-decisions/{mine['decision_id']}")
    assert own.status_code == 200
    assert own.json()["outcome"] == "refused"

    other = client.get(f"/api/trading/risk-decisions/{theirs['decision_id']}")
    assert other.status_code == 404

    unknown = client.get("/api/trading/risk-decisions/rd_0000000000000000")
    assert unknown.status_code == 404


def test_a_decision_id_lookup_says_503_when_the_ledger_cannot_be_read(ledger, monkeypatch):
    def _boom(*args, **kwargs):
        raise RiskDecisionStorageUnavailable("ledger unreadable")

    monkeypatch.setattr(ledger, "decision", _boom)
    client = a_client(monkeypatch, [])
    response = client.get("/api/trading/risk-decisions/rd_whatever")
    assert response.status_code == 503
    assert response.json()["detail"]["error"] == "risk_decision_ledger_unavailable"


def test_the_two_reads_are_reachable_in_the_assembled_app(monkeypatch):
    """Reachability, not resolution (X19, added by the verification pass).

    The tests above mount ``trading.router`` on a bare ``FastAPI()``, which is the
    right shape for the contract but proves nothing about whether a request
    reaches it in the app that ships: the SPA catch-all is mounted **last** and
    answers its own ``404 {"error": "no_route"}`` for anything that got past it,
    and ``core/router_registry.iter_api_routes`` lists routes whether or not a
    request can get to them. Landing WP-12 was bitten by exactly this — the path
    resolved in the table and a live ``GET`` answered the catch-all's 404.

    So this asserts what an **unauthenticated** request receives from the
    assembled app: ``401`` from the auth dependency, which is only possible if
    the request reached the route. The last assertion is the control for the
    control — a path no route claims must still come back as the catch-all's
    answer, otherwise the 401s above would prove nothing about reachability.
    """
    monkeypatch.setenv("STARTUP_GATE", "false")  # the startup gate answers 503 before auth runs

    from app import app  # imported here: assembling the app is the point of this test

    paths = (
        "/api/trading/orders/o-8843/risk-decision",
        "/api/trading/risk-decisions/rd_0000000000000000",
        "/api/v1/trading/orders/o-8843/risk-decision",
        "/api/v1/trading/risk-decisions/rd_0000000000000000",
    )
    with TestClient(app) as client:
        for path in paths:
            response = client.get(path)
            body = response.text[:200]
            assert response.status_code == 401, (
                f"{path} answered {response.status_code}, not the auth dependency's 401 — "
                f"the route is shadowed by whatever is mounted after it: {body}"
            )
        # the control: an unclaimed path answers the catch-all, so a 401 above
        # cannot be the app answering 401 to everything
        unclaimed = client.get("/api/trading/no-such-route-4f2a")
        assert unclaimed.status_code in (404, 405), unclaimed.text[:200]
        assert unclaimed.status_code != 401
