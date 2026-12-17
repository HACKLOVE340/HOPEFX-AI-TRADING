"""Missing affiliate metrics remain unknown in the superadmin summary."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest


@pytest.mark.unit
@pytest.mark.asyncio
async def test_affiliate_stats_preserve_unavailable_metrics_as_null():
    from api.billing import get_affiliate_stats

    affiliate = SimpleNamespace(
        affiliate_id="aff-no-metrics",
        user_id="user-1",
        code="CODE1",
        level="standard",
        total_commissions=0,
        paid_commissions=0,
    )
    manager = SimpleNamespace(
        get_stats=lambda: {},
        get_all_affiliates=lambda: [affiliate],
        get_affiliate_metrics=lambda _affiliate_id: None,
    )
    with patch("monetization.affiliate.affiliate_manager", manager):
        result = await get_affiliate_stats()

    row = result["top_affiliates"][0]
    assert result["total_affiliates"] is None
    assert result["active_affiliates"] is None
    assert result["total_commissions_paid"] is None
    assert result["commissions_pending"] is None
    assert result["total_referrals"] is None
    assert result["conversions_mtd"] is None
    assert row["referrals"] is None
    assert row["conversions"] is None
    assert row["commission_earned"] is None
    assert row["commission_pending"] is None


@pytest.mark.unit
@pytest.mark.asyncio
async def test_affiliate_stats_preserve_measured_zero_metrics():
    from api.billing import get_affiliate_stats

    affiliate = SimpleNamespace(
        affiliate_id="aff-zero",
        user_id="user-zero",
        code="ZERO",
        level="standard",
        total_commissions=0,
        paid_commissions=0,
    )
    metrics = SimpleNamespace(total_referrals=0, converted_referrals=0, total_commissions=0, pending_commissions=0)
    manager = SimpleNamespace(
        get_stats=lambda: {},
        get_all_affiliates=lambda: [affiliate],
        get_affiliate_metrics=lambda _affiliate_id: metrics,
    )
    with patch("monetization.affiliate.affiliate_manager", manager):
        result = await get_affiliate_stats()
    row = result["top_affiliates"][0]
    assert row == {
        "affiliate_id": "aff-zero",
        "username": "user-zero",
        "code": "ZERO",
        "level": "standard",
        "referrals": 0,
        "conversions": 0,
        "commission_earned": 0.0,
        "commission_pending": 0.0,
    }
