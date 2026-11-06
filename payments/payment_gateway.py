# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Multi-Gateway Payment Processor
- Stripe integration
- Crypto payments
- Bank transfers
"""

import logging
import os
import uuid
from datetime import datetime, timezone

UTC = timezone.utc
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum

logger = logging.getLogger(__name__)


class PaymentMethod(Enum):
    """Payment methods"""

    CREDIT_CARD = "credit_card"
    CRYPTO = "crypto"
    BANK_TRANSFER = "bank_transfer"
    PAYPAL = "paypal"
    STRIPE = "stripe"


class PaymentStatus(Enum):
    """Payment status"""

    PENDING = "pending"
    PROCESSING = "processing"
    SUCCESS = "success"
    FAILED = "failed"
    REFUNDED = "refunded"


class Payment:
    """Payment transaction"""

    def __init__(
        self,
        amount: float,
        method: PaymentMethod,
        user_id: str,
        description: str = "",
        currency: str | None = None,
    ):
        self.id = str(uuid.uuid4())
        self.amount = amount
        self.method = method
        self.user_id = user_id
        self.description = description
        # Its own field, because it decides which chain a user's money goes to.
        # It used to be read out of `description`, where a blank value silently
        # became "BTC" -- so a user paying in ETH could be handed a Bitcoin
        # address, and coins sent to the wrong chain are generally gone.
        self.currency = currency
        self.status = PaymentStatus.PENDING
        self.created_at = datetime.now(UTC)
        self.completed_at: datetime | None = None
        self.transaction_id: str | None = None


class PaymentGateway:
    """Main payment gateway"""

    def __init__(self):
        self.payments: dict[str, Payment] = {}

    def create_payment(
        self,
        amount: float,
        method: PaymentMethod,
        user_id: str,
        description: str = "",
        currency: str | None = None,
    ) -> Payment:
        """Create new payment.

        `currency` is required for CRYPTO payments and is validated at
        processing time rather than here, so a caller can build a payment and
        decide the chain afterwards -- but never process one without it.
        """
        payment = Payment(amount, method, user_id, description, currency)
        self.payments[payment.id] = payment
        logger.info("Payment created: %s", payment.id)

        return payment

    def process_payment(self, payment_id: str) -> bool:
        """Process payment"""
        if payment_id not in self.payments:
            return False

        payment = self.payments[payment_id]
        payment.status = PaymentStatus.PROCESSING

        try:
            if payment.method == PaymentMethod.STRIPE:
                self._process_stripe(payment)
            elif payment.method == PaymentMethod.CRYPTO:
                self._process_crypto(payment)
            elif payment.method == PaymentMethod.BANK_TRANSFER:
                self._process_bank(payment)
            else:
                raise NotImplementedError(  # healer: ignore
                    f"Payment method {payment.method.value!r} is not implemented. "
                    "Payment cannot be collected. Do not mark as success."
                )

            payment.status = PaymentStatus.SUCCESS
            payment.completed_at = datetime.now(UTC)
            logger.info("Payment successful: %s", payment_id)

            return True

        except Exception as e:
            payment.status = PaymentStatus.FAILED
            logger.error("Payment failed: %s", e)

            return False

    def _process_stripe(self, payment: Payment) -> None:
        """Process Stripe payment via monetization.stripe_integration."""
        try:
            import stripe as _stripe
        except ImportError as exc:
            raise RuntimeError(
                "stripe package is required for Stripe payments. Install it with: pip install stripe"
            ) from exc

        secret_key = os.getenv("STRIPE_SECRET_KEY", "")
        if not secret_key:
            raise RuntimeError("STRIPE_SECRET_KEY is not set. Configure it in .env before accepting Stripe payments.")

        _stripe.api_key = secret_key
        intent = _stripe.PaymentIntent.create(
            # Rounds half-up to the cent. `int(payment.amount * 100)`
            # truncated, under-billing by a cent on any sub-cent amount
            # (F206). `payment.amount` is a float, so it crosses to Decimal
            # via str() — the pattern this file already uses below and the
            # one `payments/fintech/paystack.py` uses. Deliberately NOT
            # importing monetization.to_cents: `payments/` and
            # `monetization/` have no dependency in either direction today,
            # and inventing one to share six lines is not this fix's call.
            amount=int((Decimal(str(payment.amount)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)),
            currency="usd",
            metadata={
                "hopefx_payment_id": payment.id,
                "user_id": payment.user_id,
                "description": payment.description,
            },
        )
        payment.transaction_id = intent["id"]
        logger.info(
            "Stripe PaymentIntent created: %s for payment %s",
            intent["id"],
            payment.id,
        )

    def _process_crypto(self, payment: Payment) -> None:
        """Process crypto payment via payments.crypto.address_generator.

        Assigns a unique deposit address for the user, on the chain named by
        `payment.currency` (e.g. "BTC", "ETH", "USDT_ERC20").

        **An absent currency is refused, never defaulted.** This read the
        currency from `payment.description` and fell back to "BTC" when that was
        blank, so a user paying in ETH could be handed a Bitcoin address. The
        address generator's own check does not catch it: "BTC" is a *known*
        currency, so a defaulted guess passes validation and produces a
        perfectly valid address on the wrong chain.
        """
        from payments.crypto.address_generator import address_generator

        currency = (payment.currency or "").strip().upper()
        if not currency:
            raise ValueError(
                f"Crypto payment {payment.id} has no currency. Set `currency` on the payment "
                "(e.g. 'BTC', 'ETH', 'USDT_ERC20') -- it decides which chain the deposit "
                "address belongs to and must not be guessed."
            )
        deposit_address = address_generator.generate_address(
            user_id=payment.user_id,
            currency=currency,
        )
        payment.transaction_id = deposit_address
        logger.info(
            "Crypto deposit address assigned: %s (%s) for payment %s",
            deposit_address,
            currency,
            payment.id,
        )

    def _process_bank(self, payment: Payment) -> None:
        """Process bank transfer via payments.fintech.bank_transfer."""
        from payments.fintech.bank_transfer import bank_transfer_client

        # bank_code and account_number are passed via payment.description
        # as "bank_code:account_number" when this method is called.
        parts = (payment.description or "").split(":")
        if len(parts) < 2:
            raise ValueError(
                f"Bank transfer requires description in format 'bank_code:account_number'. Got: '{payment.description}'"
            )
        bank_code, account_number = parts[0].strip(), parts[1].strip()

        result = bank_transfer_client.initiate_transfer(
            user_id=payment.user_id,
            amount=Decimal(str(payment.amount)),
            bank_code=bank_code,
            account_number=account_number,
        )
        payment.transaction_id = result["transfer_id"]
        logger.info(
            "Bank transfer initiated: %s for payment %s",
            result["transfer_id"],
            payment.id,
        )

    def refund_payment(self, payment_id: str) -> bool:
        """Refund payment"""
        if payment_id not in self.payments:
            return False

        payment = self.payments[payment_id]
        if payment.status == PaymentStatus.SUCCESS:
            payment.status = PaymentStatus.REFUNDED
            logger.info("Payment refunded: %s", payment_id)

            return True

        return False

    def get_payment_status(self, payment_id: str) -> PaymentStatus | None:
        """Get payment status"""
        if payment_id in self.payments:
            return self.payments[payment_id].status
        return None


# Alias for backwards compatibility
PaymentInfo = Payment
payment_gateway = PaymentGateway()
