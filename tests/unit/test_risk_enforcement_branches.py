# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Every branch of ``finance.risk_enforcement.RiskEnforcementService``, with what it refuses.

``RiskEnforcementService`` is the point at which an order is approved or not. Its contract is
FAIL-CLOSED: an order is approved only when at least one validator is configured and every
configured validator affirmatively approved. The existing tests drive it with ``MagicMock``
collaborators and cover four of its paths; these use small purpose-built fakes so a validator
answering in each of the shapes the code accepts (object with ``passed``, bool, dict, bare
truthy object, ``None``, coroutine, exception) is a separate, named case.

Important limitations and checks:

* the legacy ``approval_token`` is empty because no persisted/verifiable token
  has yet been implemented; a decision ID alone is not a single-use capability;
* ``enforce`` (sync) never awaits an async gatekeeper: the order is rejected as
  ``validator_not_evaluated`` — callers must use ``enforce_async``;
* a validator's ambiguous response is not affirmative approval, and an internal
  ``TypeError`` must not cause a second call.
"""

from __future__ import annotations

import asyncio
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from finance import risk_decision as risk_decision_module
from finance.risk_decision import RiskDecisionService
from finance.risk_enforcement import (
    RiskEnforcementError,
    RiskEnforcementResult,
    RiskEnforcementService,
)

ORDER = dict(account_id="acc-1", symbol="XAUUSD", side="buy", quantity=1.5, notional=3000.0, order_id="ord-1")


class _Recorder:
    """Stands in for the persistence service and records exactly what it was asked to store."""

    def __init__(self, decision_id: str = "persisted-1", fail: Exception | None = None):
        self.calls: list[dict] = []
        self.decision_id = decision_id
        self.fail = fail
        self.valid: bool | Exception = True

    def record_decision(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail is not None:
            raise self.fail
        return {"decision_id": self.decision_id}

    def is_decision_valid(self, decision_id):
        if isinstance(self.valid, Exception):
            raise self.valid
        return self.valid


@pytest.fixture
def store(monkeypatch):
    recorder = _Recorder()
    monkeypatch.setattr(risk_decision_module, "risk_decision_service", recorder)
    return recorder


class _Gate:
    def __init__(self, result=None, exc: Exception | None = None):
        self.result, self.exc, self.seen = result, exc, []

    def evaluate(self, gate_input):
        self.seen.append(gate_input)
        if self.exc is not None:
            raise self.exc
        return self.result


class _AsyncGate:
    def __init__(self, result=None, exc: Exception | None = None):
        self.result, self.exc, self.calls = result, exc, 0

    async def evaluate(self, gate_input):
        self.calls += 1
        if self.exc is not None:
            raise self.exc
        return self.result


def _verdict(passed: bool, **extra):
    return SimpleNamespace(passed=passed, reasons=extra.pop("reasons", []), message=extra.pop("message", ""), **extra)


# ── fail-closed with nothing configured ─────────────────────────────────────


def test_no_validator_rejects_and_still_records_the_rejection(store):
    result = RiskEnforcementService().enforce(**ORDER, order_type="limit", reference_price=2000.0, correlation_id="c-1")

    assert result.approved is False
    assert result.reason_codes == ["no_risk_manager_configured"]
    assert "fail-closed" in result.message
    (call,) = store.calls
    assert call["decision"] == "rejected" and call["policy_version"] == "hopefx-risk-v1"
    assert call["symbol"] == "XAUUSD" and call["side"] == "buy" and call["quantity"] == 1.5
    assert call["inputs"]["order_type"] == "limit" and call["inputs"]["reference_price"] == 2000.0
    assert call["inputs"]["correlation_id"] == "c-1" and call["inputs"]["caller"] == "engine"
    assert call["decided_by"] == "risk_enforcement" and call["decision_ttl_minutes"] == 2


def test_async_with_no_validator_rejects_and_forwards_every_option(store):
    result = asyncio.run(
        RiskEnforcementService(policy_version="v9").enforce_async(
            "acc-9",
            symbol="XAUUSD",
            side="sell",
            quantity=2,
            decided_by="ops",
            caller="oms",
            decision_ttl_minutes=5,
            order_type="stop",
            reference_price=1.0,
            correlation_id="c-2",
        )
    )

    assert result.approved is False and result.reason_codes == ["no_risk_manager_configured"]
    assert result.policy_version == "v9"
    (call,) = store.calls
    assert (call["decided_by"], call["decision_ttl_minutes"], call["policy_version"]) == ("ops", 5, "v9")
    assert call["inputs"]["caller"] == "oms" and call["inputs"]["order_type"] == "stop"


# ── gatekeeper shapes (sync enforce) ────────────────────────────────────────


def test_a_gatekeeper_object_that_passes_approves_and_its_limits_are_kept(store):
    gate = _Gate(_verdict(True, limits={"max_dd": "20%"}, checks=["a", "b"], details=None))
    result = RiskEnforcementService(gatekeeper=gate).enforce(**ORDER)

    assert result.approved is True and result.reason_codes == []
    # dict limits stay dicts; non-dict values are stringified; absent attributes are omitted.
    assert result.limits_evaluated == {"gatekeeper": {"limits": {"max_dd": "20%"}, "checks": "['a', 'b']"}}
    assert gate.seen == [
        {
            "account_id": "acc-1",
            "symbol": "XAUUSD",
            "side": "buy",
            "quantity": 1.5,
            "notional": 3000.0,
            "order_id": "ord-1",
        }
    ]
    assert store.calls[0]["decision"] == "approved"


def test_a_gatekeeper_object_that_rejects_contributes_its_reasons_and_message(store):
    gate = _Gate(_verdict(False, reasons=["dd_breached", "dd_breached", "margin"], message="Drawdown limit exceeded"))
    result = RiskEnforcementService(gatekeeper=gate).enforce(**ORDER)

    assert result.approved is False
    assert result.reason_codes == ["dd_breached", "margin"]  # duplicates removed, order kept
    assert result.message == "Drawdown limit exceeded"
    assert store.calls[0]["decision"] == "rejected"


@pytest.mark.parametrize(
    ("answer", "approved"),
    [(True, True), (1, False), (False, False), (0, False), (None, False), ("", False)],
)
def test_a_gatekeeper_bare_value_requires_literal_true(store, answer, approved):
    result = RiskEnforcementService(gatekeeper=_Gate(answer)).enforce(**ORDER)

    assert result.approved is approved
    if not approved:
        assert result.reason_codes == ["gatekeeper_rejected"] and result.message == "gatekeeper rejected"


def test_a_gatekeeper_that_raises_rejects_with_the_error_type_recorded(store):
    result = RiskEnforcementService(gatekeeper=_Gate(exc=ValueError("bad feed"))).enforce(**ORDER)

    assert result.approved is False
    assert result.reason_codes == ["gatekeeper_error:ValueError"]
    assert result.message == "Gatekeeper evaluation failed: bad feed"


def test_sync_enforce_never_awaits_an_async_gatekeeper_and_rejects(store):
    gate = _AsyncGate(_verdict(True))
    result = RiskEnforcementService(gatekeeper=gate).enforce(**ORDER)

    assert gate.calls == 0  # not even started
    assert result.approved is False
    assert result.reason_codes == ["validator_not_evaluated"]


# ── gatekeeper shapes (enforce_async) ───────────────────────────────────────


def test_async_gatekeeper_approves_and_rejects(store):
    approve = asyncio.run(
        RiskEnforcementService(gatekeeper=_AsyncGate(_verdict(True, limits={"x": 1}))).enforce_async(**ORDER)
    )
    assert approve.approved is True and approve.limits_evaluated == {"gatekeeper": {"limits": {"x": 1}}}

    reject = asyncio.run(
        RiskEnforcementService(
            gatekeeper=_AsyncGate(_verdict(False, reasons=["halt"], message="halted"))
        ).enforce_async(**ORDER)
    )
    assert reject.approved is False and reject.reason_codes == ["halt"] and reject.message == "halted"


@pytest.mark.parametrize(("answer", "approved"), [(True, True), (False, False)])
def test_async_gatekeeper_bare_bool(store, answer, approved):
    result = asyncio.run(RiskEnforcementService(gatekeeper=_AsyncGate(answer)).enforce_async(**ORDER))

    assert result.approved is approved
    assert result.reason_codes == ([] if approved else ["gatekeeper_rejected"])


def test_async_gatekeeper_exception_rejects(store):
    result = asyncio.run(RiskEnforcementService(gatekeeper=_AsyncGate(exc=TimeoutError("slow"))).enforce_async(**ORDER))

    assert result.approved is False
    assert result.reason_codes == ["gatekeeper_error:TimeoutError"]
    assert result.message == "Gatekeeper evaluation failed: slow"


# ── risk manager shapes ─────────────────────────────────────────────────────


class _RM:
    """A risk manager exposing exactly the methods it is given."""

    def __init__(self, **methods):
        self.calls: list[tuple[str, tuple, dict]] = []
        for name, behaviour in methods.items():
            setattr(self, name, self._wrap(name, behaviour))

    def _wrap(self, name, behaviour):
        def method(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            if isinstance(behaviour, Exception):
                raise behaviour
            return behaviour

        return method


def test_a_risk_manager_dict_is_used_as_is(store):
    rm = _RM(check={"approved": True, "reason_codes": [], "limits": {"max_positions": 10}})
    result = RiskEnforcementService(risk_manager=rm).enforce(**ORDER)

    assert result.approved is True and result.limits_evaluated == {"max_positions": 10}
    (name, args, kwargs) = rm.calls[0]
    assert (name, args) == ("check", ())
    assert kwargs == {
        "account_id": "acc-1",
        "symbol": "XAUUSD",
        "side": "buy",
        "quantity": 1.5,
        "notional": 3000.0,
        "order_id": "ord-1",
    }


def test_a_rejecting_risk_manager_dict_supplies_reasons_and_message(store):
    rm = _RM(check={"approved": False, "reason_codes": ["too_big"], "message": "Position limit exceeded"})
    result = RiskEnforcementService(risk_manager=rm).enforce(**ORDER)

    assert (result.approved, result.reason_codes, result.message) == (False, ["too_big"], "Position limit exceeded")


def test_a_risk_manager_dict_without_an_approved_key_is_a_rejection(store):
    result = RiskEnforcementService(risk_manager=_RM(check={"reason_codes": []})).enforce(**ORDER)

    assert result.approved is False and result.message == "risk manager rejected"


@pytest.mark.parametrize(
    ("answer", "approved", "codes"),
    [(True, True, []), (False, False, ["risk_manager_rejected"])],
)
def test_a_risk_manager_bool(store, answer, approved, codes):
    result = RiskEnforcementService(risk_manager=_RM(check=answer)).enforce(**ORDER)

    assert result.approved is approved and result.reason_codes == codes


def test_a_risk_manager_unknown_object_is_rejected_regardless_of_truthiness(store):
    class _Truthy:
        def __bool__(self):
            return True

    class _Falsy:
        def __bool__(self):
            return False

    assert RiskEnforcementService(risk_manager=_RM(check=_Truthy())).enforce(**ORDER).approved is False
    rejected = RiskEnforcementService(risk_manager=_RM(check=_Falsy())).enforce(**ORDER)
    assert rejected.approved is False and rejected.reason_codes == ["risk_manager_rejected"]


def test_a_risk_manager_that_returns_none_is_not_evaluated_and_fails_closed(store):
    result = RiskEnforcementService(risk_manager=_RM(check=None)).enforce(**ORDER)

    assert result.approved is False and result.reason_codes == ["validator_not_evaluated"]


def test_a_risk_manager_with_no_known_method_fails_closed(store):
    result = RiskEnforcementService(risk_manager=object()).enforce(**ORDER)

    assert result.approved is False and result.reason_codes == ["validator_not_evaluated"]


def test_the_first_known_method_name_wins_in_a_fixed_order(store):
    rm = _RM(evaluate=True, check_order=False, can_trade=False, check=True)
    first = RiskEnforcementService(risk_manager=rm).enforce(**ORDER)
    assert first.approved is True
    assert [c[0] for c in rm.calls] == ["check"]

    rm2 = _RM(check_order=False, can_trade=True)
    result = RiskEnforcementService(risk_manager=rm2).enforce(**ORDER)
    assert result.approved is True
    assert [c[0] for c in rm2.calls] == ["can_trade"]


def test_an_async_risk_manager_method_is_not_awaited_and_fails_closed(store):
    class _AsyncRM:
        called = False

        async def check(self, **kwargs):
            _AsyncRM.called = True
            return True

    result = RiskEnforcementService(risk_manager=_AsyncRM()).enforce(**ORDER)

    assert _AsyncRM.called is False
    assert result.approved is False and result.reason_codes == ["validator_not_evaluated"]


def test_a_risk_manager_that_raises_leaves_the_order_unevaluated_and_rejected(store):
    result = RiskEnforcementService(risk_manager=_RM(check=RuntimeError("db gone"))).enforce(**ORDER)

    # _evaluate_risk_manager swallows the exception and returns None, so the outer
    # `risk_manager_error:` handler is not reached: the order is simply "not evaluated".
    assert result.approved is False
    assert result.reason_codes == ["validator_not_evaluated"]


def test_a_positional_only_risk_manager_is_called_again_with_three_positional_arguments(store):
    calls = []

    class _Legacy:
        def check(self, account_id, symbol, side):
            calls.append((account_id, symbol, side))
            return True

    result = RiskEnforcementService(risk_manager=_Legacy()).enforce(**ORDER)

    assert calls == [("acc-1", "XAUUSD", "buy")] and result.approved is True


def test_the_positional_fallback_rejects_false_and_ambiguous_answers(store):
    class _LegacyFalse:
        def check(self, account_id, symbol, side):
            return False

    class _LegacyObject:
        def check(self, account_id, symbol, side):
            return "yes"

    rejected = RiskEnforcementService(risk_manager=_LegacyFalse()).enforce(**ORDER)
    assert rejected.approved is False and rejected.reason_codes == ["risk_manager_rejected"]
    assert RiskEnforcementService(risk_manager=_LegacyObject()).enforce(**ORDER).approved is False


def test_the_positional_fallback_failing_too_leaves_the_order_unevaluated(store):
    class _Broken:
        def check(self, account_id, symbol, side):
            raise ValueError("nope")

    # kwargs call -> TypeError (unexpected keyword), positional retry -> ValueError -> None.
    class _BrokenKw:
        def check(self, *, only):
            raise RuntimeError

    assert RiskEnforcementService(risk_manager=_Broken()).enforce(**ORDER).reason_codes == ["validator_not_evaluated"]
    assert RiskEnforcementService(risk_manager=_BrokenKw()).enforce(**ORDER).reason_codes == ["validator_not_evaluated"]


def test_a_type_error_inside_a_risk_manager_method_is_not_retried(store):
    # An internal failure is not evidence that a second signature should be tried.
    class _Counting:
        calls = 0

        def check(self, *args, **kwargs):
            _Counting.calls += 1
            raise TypeError("bug in the check itself")

    result = RiskEnforcementService(risk_manager=_Counting()).enforce(**ORDER)

    assert _Counting.calls == 1
    assert result.approved is False and result.reason_codes == ["validator_not_evaluated"]


# ── combining validators ────────────────────────────────────────────────────


def test_both_validators_must_approve(store):
    both = RiskEnforcementService(gatekeeper=_Gate(_verdict(True)), risk_manager=_RM(check=True)).enforce(**ORDER)
    assert both.approved is True

    gate_only_fails = RiskEnforcementService(
        gatekeeper=_Gate(_verdict(False, reasons=["g"])), risk_manager=_RM(check=True)
    ).enforce(**ORDER)
    assert gate_only_fails.approved is False and gate_only_fails.reason_codes == ["g"]

    rm_only_fails = RiskEnforcementService(
        gatekeeper=_Gate(_verdict(True)),
        risk_manager=_RM(check={"approved": False, "reason_codes": ["r"], "message": "rm no"}),
    ).enforce(**ORDER)
    assert rm_only_fails.approved is False and rm_only_fails.reason_codes == ["r"] and rm_only_fails.message == "rm no"


def test_the_gatekeeper_message_is_not_overwritten_by_the_risk_manager(store):
    result = RiskEnforcementService(
        gatekeeper=_Gate(_verdict(False, reasons=["g"], message="gate says no")),
        risk_manager=_RM(check={"approved": False, "reason_codes": ["g", "r"], "message": "rm says no"}),
    ).enforce(**ORDER)

    assert result.message == "gate says no"
    assert result.reason_codes == ["g", "r"]  # the shared code appears once


def test_an_approving_gatekeeper_cannot_outvote_an_unevaluated_risk_manager(store):
    result = RiskEnforcementService(gatekeeper=_Gate(_verdict(True)), risk_manager=_RM(check=None)).enforce(**ORDER)

    assert result.approved is False and result.reason_codes == ["validator_not_evaluated"]


def test_async_path_combines_an_async_gatekeeper_with_a_sync_risk_manager(store):
    ok = asyncio.run(
        RiskEnforcementService(gatekeeper=_AsyncGate(_verdict(True)), risk_manager=_RM(check=True)).enforce_async(
            **ORDER
        )
    )
    assert ok.approved is True

    unevaluated = asyncio.run(
        RiskEnforcementService(gatekeeper=_AsyncGate(_verdict(True)), risk_manager=_RM(check=None)).enforce_async(
            **ORDER
        )
    )
    assert unevaluated.approved is False and unevaluated.reason_codes == ["validator_not_evaluated"]

    rm_error = asyncio.run(
        RiskEnforcementService(risk_manager=_RM(check={"approved": False, "reason_codes": ["r"]})).enforce_async(
            **ORDER
        )
    )
    assert rm_error.approved is False and rm_error.message == "risk manager rejected"


def test_a_risk_manager_whose_result_cannot_be_read_is_recorded_as_an_error(store):
    class _BadDict(dict):
        def get(self, *a, **k):
            raise KeyError("corrupt")

    rm = _RM(check=_BadDict())
    result = RiskEnforcementService(risk_manager=rm).enforce(**ORDER)

    assert result.approved is False
    assert result.reason_codes == ["risk_manager_error:KeyError"]
    assert result.message == "Risk manager evaluation failed: 'corrupt'"

    async_result = asyncio.run(RiskEnforcementService(risk_manager=_RM(check=_BadDict())).enforce_async(**ORDER))
    assert async_result.reason_codes == ["risk_manager_error:KeyError"]


# ── persistence ─────────────────────────────────────────────────────────────


def test_the_persisted_decision_id_is_what_the_caller_receives(store):
    store.decision_id = "persisted-xyz"
    result = RiskEnforcementService(gatekeeper=_Gate(_verdict(True))).enforce(
        **ORDER, decision_ttl_minutes=10, decided_by="ops"
    )

    assert result.decision_id == "persisted-xyz"
    assert store.calls[0]["decision_ttl_minutes"] == 10 and store.calls[0]["decided_by"] == "ops"
    assert store.calls[0]["order_id"] == "ord-1"


def test_no_fabricated_token_is_returned_for_an_approved_decision(store):
    store.decision_id = "11111111-2222-3333-4444-555555555555"
    result = RiskEnforcementService(gatekeeper=_Gate(_verdict(True))).enforce(**ORDER)

    assert result.approved is True
    assert result.decision_id == store.decision_id
    assert result.approval_token == ""


def test_a_failure_to_persist_is_an_error_never_an_approval(store):
    store.fail = RuntimeError("db down")

    with pytest.raises(RiskEnforcementError, match="Risk decision persistence failed: db down"):
        RiskEnforcementService(gatekeeper=_Gate(_verdict(True))).enforce(**ORDER)
    with pytest.raises(RiskEnforcementError, match="persistence failed"):
        RiskEnforcementService().enforce(**ORDER)
    with pytest.raises(RiskEnforcementError, match="persistence failed"):
        asyncio.run(RiskEnforcementService(gatekeeper=_AsyncGate(True)).enforce_async(**ORDER))


# ── result object and verify_approval ───────────────────────────────────────


def test_result_to_dict_is_json_ready():
    result = RiskEnforcementResult(
        approved=False, decision_id="d", approval_token="rd-x", policy_version="v1", reason_codes=["a"], message="m"
    )
    payload = result.to_dict()

    assert payload["approved"] is False and payload["reason_codes"] == ["a"] and payload["limits_evaluated"] == {}
    assert payload["evaluated_at"] == result.evaluated_at.isoformat() and result.evaluated_at.tzinfo is not None


def test_verify_approval_reads_the_store_and_fails_closed_on_any_error(store):
    service = RiskEnforcementService()
    store.valid = True
    assert service.verify_approval("d") is True
    store.valid = False
    assert service.verify_approval("d") is False
    store.valid = RuntimeError("store unreadable")
    assert service.verify_approval("d") is False


# ── against a real decision store ───────────────────────────────────────────


def test_an_approval_is_stored_with_the_order_it_covers_and_then_verifies(monkeypatch):
    from database.models import RiskDecision

    engine = create_engine("sqlite://")
    RiskDecision.__table__.create(engine)
    maker = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(risk_decision_module, "risk_decision_service", RiskDecisionService(session_factory=maker))

    service = RiskEnforcementService(gatekeeper=_Gate(_verdict(True)))
    result = service.enforce(**ORDER, decision_ttl_minutes=30, decided_by="ops")

    assert result.approved is True
    row = maker().query(RiskDecision).filter(RiskDecision.decision_id == result.decision_id).one()
    assert (row.decision, row.symbol, row.side, row.quantity, row.order_id) == (
        "approved",
        "XAUUSD",
        "BUY",
        1.5,
        "ord-1",
    )
    assert row.policy_version == "hopefx-risk-v1" and row.decided_by == "ops" and row.decision_expires_at is not None
    assert service.verify_approval(result.decision_id) is True
    assert service.verify_approval("never-issued") is False

    rejected = RiskEnforcementService().enforce(**ORDER)
    assert service.verify_approval(rejected.decision_id) is False  # a stored rejection never verifies
    engine.dispose()


def test_a_decimal_quantity_cannot_be_recorded_so_enforcement_raises_instead_of_deciding(monkeypatch):
    # Pinned, reported: `quantity`, `notional` and `reference_price` are annotated `float`, and are
    # written into the decision's `inputs` with json.dumps. The money-precision convention is to pass
    # Decimal; the mocked tests in test_finance_foundation.py do, and never notice. Against the real
    # store a Decimal makes the decision unrecordable, so the order is refused with an error rather
    # than approved (fail-closed), but a caller that follows the convention cannot trade.
    from database.models import RiskDecision

    engine = create_engine("sqlite://")
    RiskDecision.__table__.create(engine)
    maker = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(risk_decision_module, "risk_decision_service", RiskDecisionService(session_factory=maker))

    with pytest.raises(RiskEnforcementError, match="Decimal is not JSON serializable"):
        RiskEnforcementService(gatekeeper=_Gate(_verdict(True))).enforce(**{**ORDER, "quantity": Decimal("1.5")})
    assert maker().query(RiskDecision).count() == 0  # nothing was stored, so nothing can be verified later
    engine.dispose()


def test_real_store_approvals_expire_by_default(tmp_path, monkeypatch):
    from database.models import RiskDecision

    engine = create_engine(f"sqlite:///{tmp_path / 'risk-ttl.db'}")
    RiskDecision.__table__.create(engine)
    try:
        actual = RiskDecisionService(session_factory=sessionmaker(bind=engine))
        monkeypatch.setattr(risk_decision_module, "risk_decision_service", actual)
        result = RiskEnforcementService(gatekeeper=_Gate(_verdict(True))).enforce(**ORDER)
        record = actual.get_decision(result.decision_id)
        assert result.approved is True
        assert record["decision_expires_at"] is not None
        assert actual.is_decision_valid(result.decision_id) is True
        historical = actual.record_decision(account_id="acc-1", decision="approved", policy_version="v1")
        assert actual.is_decision_valid(historical["decision_id"]) is False
    finally:
        engine.dispose()
