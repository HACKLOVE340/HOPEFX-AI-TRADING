from __future__ import annotations

from decimal import Decimal

from payments.security import KYCInfo, KYCLevel, SecurityManager, TransactionLimit


def test_kyc_document_mappings_are_independent() -> None:
    first = KYCInfo(user_id="one", level=KYCLevel.BASIC)
    second = KYCInfo(user_id="two", level=KYCLevel.BASIC)

    first.documents["passport"] = "verified"

    assert first.documents == {"passport": "verified"}
    assert second.documents == {}


def test_missing_transaction_reset_time_does_not_clear_usage() -> None:
    manager = SecurityManager()
    limits = TransactionLimit(
        daily_limit=Decimal("100"),
        monthly_limit=Decimal("1000"),
        per_transaction_limit=Decimal("100"),
        daily_used=Decimal("45"),
        monthly_used=Decimal("270"),
        last_reset=None,
    )
    manager.transaction_limits["user-1"] = limits

    manager._reset_limits_if_needed("user-1")

    assert limits.daily_used == Decimal("45")
    assert limits.monthly_used == Decimal("270")
    assert limits.last_reset is not None
