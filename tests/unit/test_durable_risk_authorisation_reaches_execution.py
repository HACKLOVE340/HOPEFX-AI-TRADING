"""Durable risk authorisation must reach the core execution path.

**The gap.** This repository has two risk-enforcement implementations:

* `risk/enforcement.py` — the *gate*: kill switch, trading pause, risk-manager
  availability. It answers "may this process trade at all?"
* `finance/risk_enforcement.py` — the *durable decision service*: it evaluates
  policy, persists a decision record with a `decision_id`, applies a TTL,
  and exposes `verify_approval()` to check its status. The legacy token is not
  a verifiable capability; it is now empty rather than falsely implying one.

`ExecutionEngine` calls the first (`risk.pre_trade_gate.PreTradeGate`) and never
the second. So the durable contract — a decision that can be named, re-verified
and shown to match *this* order — is not what authorises an order. A
route-level test asserting "gateway imports enforcement" does not close that:
it proves a different module enforces something, not that the core engine's
orders passed a verifiable decision.

**What these tests pin.** An `ExecutionRequest` must be able to carry the
decision that authorised it, and the engine must refuse an order whose decision
is absent, expired, or issued for a different account/symbol/side/quantity. The
absence case is the important one: it is what an unwired engine looks like.

Kept deliberately narrow — this asserts the *contract* and the *refusal*, not
that a real broker round-trip happened. Proving the round trip needs the paper
broker and belongs to the end-to-end stage.
"""

from __future__ import annotations

import inspect

import pytest


@pytest.fixture
def decision_service(tmp_path):
    """A RiskDecisionService on its own database holding the real table.

    The bare ``RiskDecisionService()`` reads through ``database.connection.SessionLocal``,
    a process-wide lazy engine that, with ``DATABASE_URL`` unset, opens
    ``<checkout>/hopefx.db``. Whether ``risk_decisions`` exists there depends on
    whether some earlier test (in this process or an earlier run) built the
    schema on that file, so these tests passed or failed by ordering. Each test
    now gets a fresh file with the real ``RiskDecision`` table, through the
    service's own ``session_factory`` seam.
    """
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from database.models import RiskDecision
    from finance.risk_decision import RiskDecisionService

    engine = create_engine(f"sqlite:///{tmp_path / 'risk_decisions.db'}")
    RiskDecision.__table__.create(engine)
    try:
        yield RiskDecisionService(session_factory=sessionmaker(bind=engine))
    finally:
        engine.dispose()


# ─────────────────────────────────────────────────────────────────────────────
# The contract: a request must be able to carry its authorisation
# ─────────────────────────────────────────────────────────────────────────────


def test_execution_request_can_carry_the_decision_that_authorised_it():
    """Without a field for it, the durable decision cannot reach the broker."""
    from execution.engine import ExecutionRequest

    fields = set(inspect.signature(ExecutionRequest).parameters) | set(
        getattr(ExecutionRequest, "__dataclass_fields__", {})
    )

    assert "decision_id" in fields, (
        "ExecutionRequest has no decision_id, so an order cannot name the risk "
        "decision that approved it and nothing downstream can re-verify it"
    )


def test_request_exposes_the_approval_token_for_verification():
    from execution.engine import ExecutionRequest

    fields = set(getattr(ExecutionRequest, "__dataclass_fields__", {}))
    assert "approval_token" in fields


# ─────────────────────────────────────────────────────────────────────────────
# The refusal: an unapproved order must not proceed
# ─────────────────────────────────────────────────────────────────────────────


def _request(**over):
    from execution.engine import ExecutionRequest

    base = dict(symbol="XAU_USD", side="BUY", quantity=1.0)
    base.update(over)
    try:
        return ExecutionRequest(**base)
    except TypeError as exc:  # pragma: no cover - reported as the failure
        pytest.fail(f"ExecutionRequest does not accept {sorted(over)}: {exc}")


def test_an_order_with_no_decision_id_has_no_authorisation():
    """The absence case — this is what an unwired engine produces."""
    req = _request()

    assert not getattr(req, "decision_id", None), (
        "a request built with no decision must carry no decision; "
        "if this fails the field was given a default that invents one"
    )


def test_a_decision_records_what_it_approved():
    """Binding matters, and the record is where it has to live.

    A decision table with `decision_id` and `account_id` proves *someone* said
    yes to *an account*. It does not prove the yes was for **this** symbol, this
    side and this size. Without those, an approval issued for a 0.1 lot BUY of
    XAU_USD authorises a 10 lot SELL of EUR_USD for the rest of its TTL — the
    token proves a decision happened, not what it approved.

    Verified against the real model rather than an assumed one: `RiskDecision`
    in `database/models.py` records `account_id` and `order_id` but carries no
    symbol, side or quantity.
    """
    from database.models import RiskDecision

    columns = set(RiskDecision.__table__.columns.keys())

    assert "decision_id" in columns and "account_id" in columns
    missing = [c for c in ("symbol", "side", "quantity") if c not in columns]
    assert not missing, (
        f"a risk decision cannot name the {missing} it approved, so the approval "
        "token cannot be bound to the order it authorised"
    )


def test_verification_returns_false_for_an_unknown_decision(decision_service):
    """Fail-closed on the query too: an unknown id is not a valid one."""
    service = decision_service
    # An id that was never issued must never verify.
    assert service.is_decision_valid("00000000-0000-0000-0000-000000000000") is False


# ─────────────────────────────────────────────────────────────────────────────
# The enforcement: a bad decision must not survive the gate
# ─────────────────────────────────────────────────────────────────────────────


def _engine():
    from execution.engine import ExecutionEngine

    engine = ExecutionEngine.__new__(ExecutionEngine)  # no broker, no threads
    return engine


def _blocked_result(engine, request):
    """Run only the authorisation check and report what it returned."""
    return engine._require_durable_authorisation(request, 0.0)


def test_enforcement_is_off_unless_explicitly_enabled(monkeypatch):
    """Existing deployments must not start blocking on an unset variable."""
    monkeypatch.delenv("EXECUTION_REQUIRE_RISK_DECISION", raising=False)
    assert _blocked_result(_engine(), _request()) is None


def test_a_missing_decision_blocks_when_enforcement_is_on(monkeypatch):
    """The absence case — the one an unwired engine produces."""
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")
    report = _blocked_result(_engine(), _request())

    assert report is not None, "an order with no decision reached the broker path"
    assert "RISK_DECISION" in (report.message or "")


def test_an_unknown_decision_blocks(monkeypatch, decision_service):
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")
    import finance.risk_decision as rd

    monkeypatch.setattr(rd, "risk_decision_service", decision_service)
    report = _blocked_result(_engine(), _request(decision_id="never-issued"))

    assert report is not None and "unknown decision" in (report.message or "")


@pytest.mark.parametrize(
    "record,label",
    [
        ({"decision": "rejected", "symbol": "XAU_USD", "side": "BUY", "quantity": 1.0}, "rejected"),
        ({"decision": "approved", "symbol": "EUR_USD", "side": "BUY", "quantity": 1.0}, "other symbol"),
        ({"decision": "approved", "symbol": "XAU_USD", "side": "SELL", "quantity": 1.0}, "other side"),
        ({"decision": "approved", "symbol": "XAU_USD", "side": "BUY", "quantity": 9.0}, "other size"),
        ({"decision": "approved", "symbol": None, "side": "BUY", "quantity": 1.0}, "null binding"),
    ],
    ids=lambda v: v if isinstance(v, str) else "",
)
def test_a_decision_that_does_not_match_this_order_blocks(monkeypatch, record, label):
    """Each of these is an approval that must NOT authorise this order."""
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")

    class _Store:
        def get_decision(self, decision_id):
            return {**record, "decision_id": decision_id, "account_id": "acct-1"}

        def is_decision_valid(self, decision_id):
            return True

    import finance.risk_decision as rd

    monkeypatch.setattr(rd, "risk_decision_service", _Store(), raising=False)

    report = _blocked_result(_engine(), _request(decision_id="d-1", account_id="acct-1"))

    assert report is not None, f"a decision issued for {label} authorised this order"


def test_an_expired_decision_blocks(monkeypatch):
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")

    class _Store:
        def get_decision(self, decision_id):
            return {
                "decision_id": decision_id,
                "decision": "approved",
                "account_id": "acct-1",
                "symbol": "XAU_USD",
                "side": "BUY",
                "quantity": 1.0,
            }

        def is_decision_valid(self, decision_id):
            return False  # expired

    import finance.risk_decision as rd

    monkeypatch.setattr(rd, "risk_decision_service", _Store(), raising=False)

    report = _blocked_result(_engine(), _request(decision_id="d-1", account_id="acct-1"))

    assert report is not None and "expired" in (report.message or "")


def test_an_unreadable_store_blocks_rather_than_passing(monkeypatch):
    """Fail-closed: an exception is not an approval."""
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")

    class _Broken:
        def get_decision(self, decision_id):
            raise RuntimeError("database is down")

    import finance.risk_decision as rd

    monkeypatch.setattr(rd, "risk_decision_service", _Broken(), raising=False)

    report = _blocked_result(_engine(), _request(decision_id="d-1"))

    assert report is not None and "unreadable" in (report.message or "")


def test_a_matching_decision_passes(monkeypatch):
    """The positive case: a correct, live, matching decision is allowed."""
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")

    class _Store:
        def get_decision(self, decision_id):
            return {
                "decision_id": decision_id,
                "decision": "approved",
                "account_id": "acct-1",
                "symbol": "XAU_USD",
                "side": "BUY",
                "quantity": 1.0,
            }

        def is_decision_valid(self, decision_id):
            return True

    import finance.risk_decision as rd

    monkeypatch.setattr(rd, "risk_decision_service", _Store(), raising=False)

    assert _blocked_result(_engine(), _request(decision_id="d-1", account_id="acct-1")) is None


# ─────────────────────────────────────────────────────────────────────────────
# The store itself: "could not read" is never "unknown", and never "approved"
# ─────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def tableless_service(tmp_path):
    """A service whose database exists but has no ``risk_decisions`` table.

    This is the state the bare ``RiskDecisionService()`` met in a test process
    whose default database had never been migrated, and the state a deployment
    meets if its schema is behind.
    """
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from finance.risk_decision import RiskDecisionService

    engine = create_engine(f"sqlite:///{tmp_path / 'empty.db'}")
    try:
        yield RiskDecisionService(session_factory=sessionmaker(bind=engine))
    finally:
        engine.dispose()


@pytest.mark.parametrize("method", ["is_decision_valid", "get_decision"])
def test_a_missing_table_is_reported_unreadable_not_unknown(tableless_service, method):
    """A raw ``OperationalError`` leaked out of the service; callers had to guess
    what it meant. It is now one typed refusal, and it is not a ``False``/``None``
    that would read as "this decision was never issued"."""
    from finance.risk_decision import RiskDecisionError, RiskDecisionStoreUnreadable

    with pytest.raises(RiskDecisionStoreUnreadable) as caught:
        getattr(tableless_service, method)("00000000-0000-0000-0000-000000000000")

    assert isinstance(caught.value, RiskDecisionError)
    assert "risk_decisions" in str(caught.value)


def test_a_store_that_cannot_be_opened_is_unreadable():
    from finance.risk_decision import RiskDecisionService, RiskDecisionStoreUnreadable

    def _no_database():
        raise RuntimeError("DATABASE_URL is SQLite but WEB_CONCURRENCY=4")

    service = RiskDecisionService(session_factory=_no_database)
    with pytest.raises(RiskDecisionStoreUnreadable):
        service.is_decision_valid("d-1")


def test_the_engine_says_unreadable_not_unknown_when_the_table_is_missing(monkeypatch, tableless_service):
    """Through the real service: the refusal names the outage, not an unknown id."""
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")
    import finance.risk_decision as rd

    monkeypatch.setattr(rd, "risk_decision_service", tableless_service)

    report = _blocked_result(_engine(), _request(decision_id="d-1", account_id="acct-1"))

    assert report is not None, "an unreadable decision store let the order through"
    assert "unreadable" in (report.message or "")
    assert "unknown decision" not in (report.message or "")


def test_validity_that_cannot_be_read_blocks(monkeypatch):
    """The record was read but its validity could not be: still a refusal."""
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")
    from finance.risk_decision import RiskDecisionStoreUnreadable

    class _Store:
        def get_decision(self, decision_id):
            return {
                "decision_id": decision_id,
                "decision": "approved",
                "account_id": "acct-1",
                "symbol": "XAU_USD",
                "side": "BUY",
                "quantity": 1.0,
            }

        def is_decision_valid(self, decision_id):
            raise RiskDecisionStoreUnreadable("connection lost between reads")

    import finance.risk_decision as rd

    monkeypatch.setattr(rd, "risk_decision_service", _Store(), raising=False)

    report = _blocked_result(_engine(), _request(decision_id="d-1", account_id="acct-1"))

    assert report is not None, "an unreadable validity check authorised the order"
    assert "validity unreadable" in (report.message or "")


def _record(service, **over):
    fields = dict(
        account_id="acct-1",
        decision="approved",
        policy_version="test-policy",
        decision_ttl_minutes=5,
        symbol="XAU_USD",
        side="BUY",
        quantity=1.0,
    )
    fields.update(over)
    return service.record_decision(**fields)["decision_id"]


def test_a_decision_recorded_by_the_real_service_authorises_its_own_order(monkeypatch, decision_service):
    """Round trip through the real store, with a TTL.

    The positive test above passes a stub that hands back symbol, side and
    quantity. The real ``get_decision`` did not return them, so the engine's
    binding check refused every genuine decision ("records no symbol"), and on
    SQLite the expiry came back naive and its comparison with an aware ``now``
    raised. Enforcement could therefore never authorise a real order.
    """
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")
    import finance.risk_decision as rd

    monkeypatch.setattr(rd, "risk_decision_service", decision_service)
    decision_id = _record(decision_service)

    report = _blocked_result(_engine(), _request(decision_id=decision_id, account_id="acct-1"))

    assert report is None, report.message


def test_real_stored_tiny_approval_cannot_authorize_larger_order(monkeypatch, decision_service):
    import finance.risk_decision as rd

    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")
    monkeypatch.setattr(rd, "risk_decision_service", decision_service)
    decision_id = _record(decision_service, quantity=1e-12)
    same = _blocked_result(_engine(), _request(decision_id=decision_id, account_id="acct-1", quantity=1e-12))
    larger = _blocked_result(_engine(), _request(decision_id=decision_id, account_id="acct-1", quantity=5e-10))
    assert same is None
    assert larger is not None and "quantity" in larger.message


@pytest.mark.parametrize(
    "order,label",
    [
        (dict(symbol="EUR_USD", side="BUY", quantity=1.0), "other symbol"),
        (dict(symbol="XAU_USD", side="SELL", quantity=1.0), "other side"),
        (dict(symbol="XAU_USD", side="BUY", quantity=10.0), "other size"),
    ],
    ids=lambda v: v if isinstance(v, str) else "",
)
def test_a_real_decision_does_not_authorise_a_different_order(monkeypatch, decision_service, order, label):
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")
    import finance.risk_decision as rd

    monkeypatch.setattr(rd, "risk_decision_service", decision_service)
    decision_id = _record(decision_service)

    report = _blocked_result(_engine(), _request(decision_id=decision_id, account_id="acct-1", **order))

    assert report is not None, f"a real decision authorised an order for {label}"
    assert "approved" in (report.message or "")


def test_a_real_expired_decision_blocks(monkeypatch, decision_service):
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    import finance.risk_decision as rd
    from database.models import RiskDecision

    monkeypatch.setattr(rd, "risk_decision_service", decision_service)
    decision_id = _record(decision_service)
    session = decision_service._session()
    try:
        session.execute(
            update(RiskDecision)
            .where(RiskDecision.decision_id == decision_id)
            .values(decision_expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        session.commit()
    finally:
        session.close()

    report = _blocked_result(_engine(), _request(decision_id=decision_id, account_id="acct-1"))

    assert report is not None and "expired" in (report.message or "")
