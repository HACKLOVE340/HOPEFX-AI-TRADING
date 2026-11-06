import sys
from types import SimpleNamespace

from monetization.stripe_live import StripeProductionClient


def test_cached_stripe_customer_id_is_returned_without_provider_access(monkeypatch) -> None:
    import monetization.subscription as subscription_module

    client = StripeProductionClient.__new__(StripeProductionClient)
    client._stripe_available = True
    monkeypatch.setattr(
        subscription_module.subscription_manager,
        "get_user_subscription",
        lambda _user_id: SimpleNamespace(stripe_customer_id="cus_cached"),
    )
    monkeypatch.setitem(sys.modules, "stripe", None)

    assert client.get_or_create_customer("user-1") == "cus_cached"
