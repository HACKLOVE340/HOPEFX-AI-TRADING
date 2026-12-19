"""Authorization cannot be widened, reconstructed from lineage, or live forever."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from finance.risk_decision import RiskDecisionService
from risk import approval_tokens
from risk.manager import RiskManager

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def clean_tokens(monkeypatch):
    approval_tokens.reset_for_testing()
    monkeypatch.delenv("RISK_APPROVAL_TTL_S", raising=False)
    yield
    approval_tokens.reset_for_testing()


@pytest.mark.parametrize("symbol", ["XAU/USD", "XAUUSD", "XAU-USD", "XAU USD"])
def test_unproven_symbol_alias_does_not_inherit_approval(symbol):
    assert approval_tokens.issue("token", "XAU_USD", "BUY", 1)
    assert approval_tokens.check("token", symbol, "BUY", 1) is not None


@pytest.mark.parametrize("quantity", [1 + 5e-10, Decimal("1.0000000000000000001")])
def test_approval_quantity_is_a_strict_upper_bound(quantity):
    assert approval_tokens.issue("token", "XAU_USD", "BUY", 1)
    assert approval_tokens.check("token", "XAU_USD", "BUY", quantity) is not None
    assert approval_tokens.check("token", "XAU_USD", "BUY", 0.5) is None


def test_sizing_token_cannot_be_reconstructed_from_public_lineage():
    manager = RiskManager()
    manager.update_equity(100_000.0)
    sized = manager.calculate_position_size(
        symbol="XAU_USD", entry_price=3300, account_equity=100_000, data_quality=1.0
    )
    assert sized.quantity > 0
    assert sized.risk_approval_token != f"rat-{sized.lineage_id}"
    assert approval_tokens.check(f"rat-{sized.lineage_id}", "XAU_USD", "BUY", sized.quantity) is not None
    assert sized.risk_approval_token not in repr(sized)
    assert approval_tokens.check(sized.risk_approval_token, "XAU_USD", "BUY", sized.quantity) is None


@pytest.mark.parametrize(
    "expiry,valid",
    [
        (None, False),
        (datetime.now(UTC) - timedelta(minutes=1), False),
        (datetime.now(UTC) + timedelta(minutes=5), True),
    ],
)
def test_only_expiring_approved_decisions_are_valid(monkeypatch, expiry, valid):
    service = RiskDecisionService()
    monkeypatch.setattr(
        service,
        "_read",
        lambda _id: SimpleNamespace(decision="approved", decision_expires_at=expiry, capability_revoked_at=None),
    )
    assert service.is_decision_valid("decision") is valid


@pytest.mark.parametrize("async_mode", [False, True])
@pytest.mark.parametrize("ttl", [0, -1, float("nan"), float("inf"), True, "bad"])
@pytest.mark.asyncio
async def test_invalid_ttl_cannot_yield_an_approved_decision(monkeypatch, async_mode, ttl):
    from finance import risk_decision
    from finance.risk_enforcement import RiskEnforcementService

    records = []

    def record_decision(**kwargs):
        records.append(kwargs)
        return {"decision_id": "d"}

    monkeypatch.setattr(risk_decision, "risk_decision_service", SimpleNamespace(record_decision=record_decision))
    service = RiskEnforcementService(risk_manager=SimpleNamespace(check=lambda **kw: {"approved": True}))
    values = dict(account_id="acct", symbol="XAU_USD", side="BUY", quantity=1, decision_ttl_minutes=ttl)
    result = await service.enforce_async(**values) if async_mode else service.enforce(**values)
    assert result.approved is False
    assert "invalid_decision_ttl" in result.reason_codes
    assert records[0]["decision"] == "rejected"


@pytest.mark.parametrize("answer", [1, "true", None, False, object()])
def test_decision_verification_never_accepts_a_truthy_nonboolean(monkeypatch, answer):
    from finance import risk_decision
    from finance.risk_enforcement import RiskEnforcementService

    store = SimpleNamespace(is_decision_valid=lambda _: answer)
    monkeypatch.setattr(risk_decision, "risk_decision_service", store)
    assert RiskEnforcementService().verify_approval("d") is False
