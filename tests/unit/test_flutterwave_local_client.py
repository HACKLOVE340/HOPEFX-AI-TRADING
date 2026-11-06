from decimal import Decimal

from payments.fintech.flutterwave import FlutterwaveClient


def test_local_payment_record_can_be_initialized_and_verified_without_provider_calls() -> None:
    client = FlutterwaveClient(secret_key="test-only-not-a-real-provider-key")

    payment = client.initialize_payment("user-1", Decimal("100.00"), currency="NGN")
    assert payment["status"] == "initiated"

    verified = client.verify_transaction(payment["tx_ref"])
    assert verified["status"] == "verified"
    assert verified["amount"] == 100.0
