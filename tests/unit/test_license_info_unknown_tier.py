from monetization.license import LicenseValidator, ValidationResult
from monetization.pricing import SubscriptionTier
from monetization.subscription import Subscription, SubscriptionStatus


def test_license_info_preserves_unknown_pricing_tier_as_unknown(monkeypatch) -> None:
    import monetization.license as license_module

    subscription = Subscription(
        subscription_id="sub-1",
        user_id="user-1",
        tier=SubscriptionTier.ELITE,
        status=SubscriptionStatus.ACTIVE,
    )
    monkeypatch.setattr(license_module.subscription_manager, "get_user_subscription", lambda _user_id: subscription)
    monkeypatch.setattr(license_module.pricing_manager, "get_tier", lambda _tier: None)
    monkeypatch.setattr(license_module.pricing_manager, "get_commission_rate", lambda _tier: 0.02)

    validator = LicenseValidator()
    monkeypatch.setattr(validator, "validate_subscription", lambda _user_id: (ValidationResult.VALID, "valid"))
    monkeypatch.setattr(validator, "get_user_limits", lambda _user_id: {})
    monkeypatch.setattr(validator, "get_feature_list", lambda _user_id: [])

    result = validator.generate_license_info("user-1")

    assert result["tier"] == SubscriptionTier.ELITE.value
    assert result["tier_name"] is None
