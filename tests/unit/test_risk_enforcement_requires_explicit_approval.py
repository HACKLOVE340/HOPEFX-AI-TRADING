"""Only explicit affirmative validator responses may produce a risk approval."""

from types import SimpleNamespace

import pytest

from finance import risk_decision
from finance.risk_enforcement import RiskEnforcementService

pytestmark = pytest.mark.unit
ORDER = dict(account_id="acc", symbol="XAUUSD", side="BUY", quantity=1.0)


@pytest.fixture
def recorded(monkeypatch):
    records = []

    def save(**kwargs):
        records.append(kwargs)
        return {"decision_id": "stored-decision"}

    monkeypatch.setattr(risk_decision, "risk_decision_service", SimpleNamespace(record_decision=save))
    return records


@pytest.mark.parametrize("verdict", [{"passed": False}, "false", 1, SimpleNamespace(passed="false")])
@pytest.mark.parametrize("async_mode", [False, True])
@pytest.mark.asyncio
async def test_ambiguous_gatekeeper_result_never_approves(recorded, verdict, async_mode):
    class Gate:
        def evaluate(self, _order):
            return verdict

    class AsyncGate:
        async def evaluate(self, _order):
            return verdict

    service = RiskEnforcementService(gatekeeper=AsyncGate() if async_mode else Gate())
    result = await service.enforce_async(**ORDER) if async_mode else service.enforce(**ORDER)
    assert result.approved is False
    assert recorded[0]["decision"] == "rejected"


@pytest.mark.parametrize("verdict", [{"approved": "false"}, {"approved": 1}, "approved", object()])
@pytest.mark.parametrize("async_mode", [False, True])
@pytest.mark.asyncio
async def test_ambiguous_risk_manager_result_never_approves(recorded, verdict, async_mode):
    class Risk:
        def check(self, **_kwargs):
            return verdict

    service = RiskEnforcementService(risk_manager=Risk())
    result = await service.enforce_async(**ORDER) if async_mode else service.enforce(**ORDER)
    assert result.approved is False
    assert recorded[0]["decision"] == "rejected"


def test_legacy_positional_rejection_dict_remains_rejected(recorded):
    class Risk:
        def check(self, account_id, symbol, side):
            return {"approved": False, "reason_codes": ["limit"]}

    result = RiskEnforcementService(risk_manager=Risk()).enforce(**ORDER)
    assert result.approved is False
    assert recorded[0]["decision"] == "rejected"


def test_internal_type_error_is_not_retried(recorded):
    class Risk:
        calls = 0

        def check(self, *args, **kwargs):
            self.calls += 1
            if kwargs:
                raise TypeError("internal error")
            return True

    risk = Risk()
    result = RiskEnforcementService(risk_manager=risk).enforce(**ORDER)
    assert risk.calls == 1
    assert result.approved is False
    assert recorded[0]["decision"] == "rejected"


@pytest.mark.parametrize("stored", [{}, {"decision_id": ""}, {"decision_id": "   "}, {"decision_id": 123}, None])
@pytest.mark.parametrize("approved", [True, False])
def test_missing_persisted_identifier_never_returns_a_decision(monkeypatch, stored, approved):
    from finance.risk_enforcement import RiskEnforcementError

    class Store:
        def record_decision(self, **_kwargs):
            return stored

    class Gate:
        def evaluate(self, _order):
            return True

    monkeypatch.setattr(risk_decision, "risk_decision_service", Store())
    service = RiskEnforcementService(gatekeeper=Gate()) if approved else RiskEnforcementService()
    with pytest.raises(RiskEnforcementError, match="persistence failed"):
        service.enforce(**ORDER)


@pytest.mark.asyncio
@pytest.mark.parametrize("approved", [True, False])
async def test_async_enforcement_refuses_a_missing_persisted_identifier(monkeypatch, approved):
    from finance.risk_enforcement import RiskEnforcementError

    class Store:
        def record_decision(self, **_kwargs):
            return {}

    class Gate:
        async def evaluate(self, _order):
            return True

    monkeypatch.setattr(risk_decision, "risk_decision_service", Store())
    service = RiskEnforcementService(gatekeeper=Gate()) if approved else RiskEnforcementService()
    with pytest.raises(RiskEnforcementError, match="persistence failed"):
        await service.enforce_async(**ORDER)
