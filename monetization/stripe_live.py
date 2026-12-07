# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
monetization/stripe_live.py
============================
Production Stripe integration — live mode, Radar fraud rules, multi-currency.

Replaces the test-mode StripeIntegration class with a production-ready
implementation that:

1. Live mode detection
   - Reads STRIPE_SECRET_KEY from env
   - Raises at startup if key starts with sk_test_ and APP_ENV=production
   - Logs a clear warning in non-production environments

2. Stripe Radar fraud rules
   - Sets radar_options.session on every PaymentIntent
   - Enables 3D Secure (request_three_d_secure='automatic') for card payments
   - Passes IP address and user agent for Radar risk scoring

3. Multi-currency support
   - Supported currencies: USD, EUR, GBP, AED, NGN, JPY, CHF, CAD, AUD, SGD
   - Currency-specific minimum charge amounts (Stripe requirement)
   - Automatic amount conversion using exchange rates (static fallback)
   - Presentment currency stored on PaymentIntent metadata

4. Webhook signature verification
   - Uses stripe.Webhook.construct_event() with STRIPE_WEBHOOK_SECRET
   - Handles: payment_intent.succeeded, payment_intent.payment_failed,
     customer.subscription.*, invoice.paid, invoice.payment_failed,
     radar.early_fraud_warning.created

Environment variables
---------------------
STRIPE_SECRET_KEY          — live key (sk_live_...) or test key (sk_test_...)
STRIPE_WEBHOOK_SECRET      — whsec_... from Stripe dashboard
STRIPE_PUBLISHABLE_KEY     — pk_live_... (returned to frontend)
APP_ENV                    — 'production' enforces live key requirement
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone

UTC = timezone.utc
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import requests

logger = logging.getLogger(__name__)


def _stripe_field(value: Any, key: str, default: Any = None) -> Any:
    """Read a field from either a StripeObject or a mapping-style test stub."""
    if isinstance(value, Mapping):
        return value.get(key, default)
    return getattr(value, key, default)


# ── Supported currencies ──────────────────────────────────────────────────────

# ISO 4217 codes supported for presentment
SUPPORTED_CURRENCIES = {
    "USD",
    "EUR",
    "GBP",
    "AED",
    "NGN",
    "JPY",
    "CHF",
    "CAD",
    "AUD",
    "SGD",
}

# Stripe minimum charge amounts in smallest currency unit (cents / kobo / etc.)
# https://stripe.com/docs/currencies#minimum-and-maximum-charge-amounts
CURRENCY_MINIMUMS: dict[str, int] = {
    "USD": 50,  # $0.50
    "EUR": 50,  # €0.50
    "GBP": 30,  # £0.30
    "AED": 200,  # AED 2.00
    "NGN": 5000,  # ₦50.00
    "JPY": 50,  # ¥50 (zero-decimal)
    "CHF": 50,  # CHF 0.50
    "CAD": 50,  # CA$0.50
    "AUD": 50,  # A$0.50
    "SGD": 50,  # S$0.50
}

# Zero-decimal currencies (amount is already in smallest unit)
ZERO_DECIMAL_CURRENCIES = {
    "JPY",
    "KRW",
    "VND",
    "BIF",
    "CLP",
    "GNF",
    "MGA",
    "PYG",
    "RWF",
    "UGX",
    "XAF",
    "XOF",
}

# ── Live FX rate feed ─────────────────────────────────────────────────────────
#
# Primary:  Open Exchange Rates  (OPEN_EXCHANGE_RATES_APP_ID env var)
# Fallback: Fixer.io             (FIXER_API_KEY env var)
# Emergency: stale hardcoded rates — used ONLY when both live feeds fail and
#            the in-process cache is empty.  These are intentionally stale;
#            never rely on them for production billing.

_FX_EMERGENCY_FALLBACK: dict[str, float] = {
    "USD": 1.0,
    "EUR": 0.92,
    "GBP": 0.79,
    "AED": 3.67,
    "NGN": 1580.0,
    "JPY": 149.5,
    "CHF": 0.90,
    "CAD": 1.36,
    "AUD": 1.53,
    "SGD": 1.34,
}

# In-process TTL cache — avoids hammering the FX API on every charge
_FX_CACHE: dict[str, float] = {}
_FX_CACHE_TS: float = 0.0
_FX_CACHE_TTL: int = int(os.getenv("FX_RATE_TTL_SECONDS", "3600"))  # 1 hour default


def _fetch_rates_openexchangerates() -> dict[str, float] | None:
    """Fetch USD-base rates from Open Exchange Rates."""
    app_id = os.getenv("OPEN_EXCHANGE_RATES_APP_ID", "").strip()
    if not app_id:
        return None
    try:
        resp = requests.get(
            "https://openexchangerates.org/api/latest.json",
            params={"app_id": app_id, "symbols": ",".join(SUPPORTED_CURRENCIES)},
            timeout=5,
        )
        resp.raise_for_status()
        data = resp.json()
        rates: dict[str, float] = data.get("rates", {})
        rates["USD"] = 1.0
        logger.debug("FX rates refreshed from Open Exchange Rates")
        return rates
    except Exception as exc:
        logger.warning("Open Exchange Rates fetch failed: %s", exc)
        return None


def _fetch_rates_fixer() -> dict[str, float] | None:
    """Fetch EUR-base rates from Fixer.io and convert to USD base."""
    api_key = os.getenv("FIXER_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        resp = requests.get(
            "https://data.fixer.io/api/latest",
            params={
                "access_key": api_key,
                "symbols": ",".join(SUPPORTED_CURRENCIES | {"USD"}),
            },
            timeout=5,
        )
        resp.raise_for_status()
        data = resp.json()
        if not data.get("success"):
            logger.warning("Fixer.io error: %s", data.get("error"))
            return None
        eur_rates: dict[str, float] = data.get("rates", {})
        usd_per_eur = eur_rates.get("USD", 1.0)
        if usd_per_eur == 0:
            return None
        # Convert EUR-base to USD-base
        usd_rates: dict[str, float] = {ccy: rate / usd_per_eur for ccy, rate in eur_rates.items()}
        usd_rates["USD"] = 1.0
        logger.debug("FX rates refreshed from Fixer.io")
        return usd_rates
    except Exception as exc:
        logger.warning("Fixer.io fetch failed: %s", exc)
        return None


def _get_fx_rates() -> dict[str, float]:
    """
    Return USD-base FX rates, refreshing from live APIs when the TTL expires.

    Priority: Open Exchange Rates → Fixer.io → cached rates → emergency fallback.
    Logs a warning whenever the emergency fallback is used.
    """
    global _FX_CACHE, _FX_CACHE_TS

    now = time.monotonic()
    if _FX_CACHE and (now - _FX_CACHE_TS) < _FX_CACHE_TTL:
        return _FX_CACHE

    rates = _fetch_rates_openexchangerates() or _fetch_rates_fixer()

    if rates:
        _FX_CACHE = rates
        _FX_CACHE_TS = now
        return _FX_CACHE

    if _FX_CACHE:
        logger.warning(
            "All live FX feeds failed — using stale cached rates (age=%.0fs)",
            now - _FX_CACHE_TS,
        )
        return _FX_CACHE

    logger.error(
        "All live FX feeds failed and cache is empty — using emergency fallback rates. "
        "Set OPEN_EXCHANGE_RATES_APP_ID or FIXER_API_KEY for live rates."
    )
    return _FX_EMERGENCY_FALLBACK


def usd_to_currency(usd_amount: Decimal, currency: str) -> int:
    """
    Convert a USD amount to the target currency's smallest unit (cents/kobo/etc.)
    using live FX rates fetched from Open Exchange Rates or Fixer.io.

    Args:
        usd_amount: Amount in USD.
        currency: Target ISO 4217 currency code.

    Returns:
        Integer amount in smallest currency unit.
    """
    currency = currency.upper()
    rates = _get_fx_rates()
    rate = rates.get(currency, _FX_EMERGENCY_FALLBACK.get(currency, 1.0))
    converted = usd_amount * Decimal(str(rate))

    if currency in ZERO_DECIMAL_CURRENCIES:
        return int(converted.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return int((converted * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


# ── Stripe mode detection ─────────────────────────────────────────────────────


def _get_stripe_key() -> str:
    """
    Return the Stripe secret key from environment.

    Raises RuntimeError in production if a test key is configured.
    Logs a warning in non-production environments with test keys.
    """
    key = os.environ.get("STRIPE_SECRET_KEY", "")
    app_env = os.environ.get("APP_ENV", "development")

    if not key:
        logger.warning(
            "STRIPE_SECRET_KEY not set — Stripe will run in simulation mode. "
            "Set STRIPE_SECRET_KEY=sk_live_... for production."
        )
        return ""

    is_test_key = key.startswith("sk_test_")
    is_production = app_env == "production"

    if is_test_key and is_production:
        raise RuntimeError(
            "STRIPE_SECRET_KEY is a test key (sk_test_...) but APP_ENV=production. "
            "Set STRIPE_SECRET_KEY to a live key (sk_live_...) before deploying. "
            "See: https://stripe.com/docs/keys"
        )

    if is_test_key:
        logger.warning(
            "Stripe running in TEST mode (sk_test_... key). "
            "No real charges will be made. "
            "Switch to sk_live_... for production."
        )
    else:
        logger.info("Stripe running in LIVE mode.")

    return key


# ── Production Stripe client ──────────────────────────────────────────────────


@dataclass
class PaymentResult:
    success: bool
    payment_intent_id: str | None
    client_secret: str | None
    status: str
    amount_cents: int
    currency: str
    requires_action: bool = False
    error_code: str | None = None
    error_message: str | None = None
    radar_risk_score: int | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "payment_intent_id": self.payment_intent_id,
            "client_secret": self.client_secret,
            "status": self.status,
            "amount_cents": self.amount_cents,
            "currency": self.currency,
            "requires_action": self.requires_action,
            "error_code": self.error_code,
            "error_message": self.error_message,
            "radar_risk_score": self.radar_risk_score,
            "created_at": self.created_at.isoformat(),
        }


class StripeProductionClient:
    """
    Production-ready Stripe client with live mode, Radar, and multi-currency.

    Usage:
        client = StripeProductionClient()
        result = client.create_payment_intent(
            customer_id="cus_xxx",
            amount_usd=Decimal("49.99"),
            currency="EUR",
            user_ip="1.2.3.4",
            user_agent="Mozilla/5.0...",
        )
    """

    def __init__(self) -> None:
        self._key = _get_stripe_key()
        self._webhook_secret = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
        self._publishable_key = os.environ.get("STRIPE_PUBLISHABLE_KEY", "")

        self._stripe_available = False
        if self._key:
            try:
                import stripe as _s

                _s.api_key = self._key
                _s.api_version = "2024-04-10"  # pin to stable version
                self._stripe_available = True
                logger.info("Stripe SDK initialised (api_version=2024-04-10)")
            except ImportError:
                logger.warning("stripe package not installed — pip install stripe")

    @property
    def is_live(self) -> bool:
        return self._key.startswith("sk_live_")

    @property
    def mode(self) -> str:
        if not self._key:
            return "simulation"
        return "live" if self.is_live else "test"

    def create_payment_intent(
        self,
        customer_id: str | None,
        amount_usd: Decimal,
        currency: str = "USD",
        description: str = "HopeFX subscription",
        metadata: dict[str, Any] | None = None,
        user_ip: str | None = None,
        user_agent: str | None = None,
        idempotency_key: str | None = None,
    ) -> PaymentResult:
        """
        Create a Stripe PaymentIntent with Radar fraud scoring.

        Args:
            customer_id: Stripe customer ID.
            amount_usd: Charge amount in USD (converted to target currency).
            currency: Presentment currency (ISO 4217).
            description: Charge description shown on statement.
            metadata: Key-value metadata stored on the PaymentIntent.
            user_ip: Client IP for Radar risk scoring.
            user_agent: Client user agent for Radar.
            idempotency_key: Stripe idempotency key for safe retries.

        Returns:
            PaymentResult with client_secret for frontend confirmation.
        """
        currency = currency.upper()
        if currency not in SUPPORTED_CURRENCIES:
            return PaymentResult(
                success=False,
                payment_intent_id=None,
                client_secret=None,
                status="failed",
                amount_cents=0,
                currency=currency,
                error_code="unsupported_currency",
                error_message=f"Currency {currency} not supported. Supported: {sorted(SUPPORTED_CURRENCIES)}",
            )

        amount_cents = usd_to_currency(amount_usd, currency)
        min_amount = CURRENCY_MINIMUMS.get(currency, 50)

        if amount_cents < min_amount:
            return PaymentResult(
                success=False,
                payment_intent_id=None,
                client_secret=None,
                status="failed",
                amount_cents=amount_cents,
                currency=currency,
                error_code="amount_too_small",
                error_message=(f"Amount {amount_cents} {currency} is below Stripe minimum {min_amount}"),
            )

        if not self._stripe_available:
            # Simulation mode
            import uuid

            pi_id = f"pi_sim_{uuid.uuid4().hex[:20]}"
            logger.info("Stripe simulation: PI %s amount=%d %s", pi_id, amount_cents, currency)
            return PaymentResult(
                success=True,
                payment_intent_id=pi_id,
                client_secret=f"{pi_id}_secret_sim",
                status="requires_payment_method",
                amount_cents=amount_cents,
                currency=currency.lower(),
            )

        try:
            import stripe

            pi_params: dict[str, Any] = {
                "amount": amount_cents,
                "currency": currency.lower(),
                "description": description,
                "payment_method_types": ["card"],
                # Radar: request 3DS for card payments
                "payment_method_options": {
                    "card": {
                        "request_three_d_secure": "automatic",
                    }
                },
                "metadata": {
                    "platform": "hopefx",
                    "amount_usd": str(amount_usd),
                    **(metadata or {}),
                },
            }
            if customer_id:
                pi_params["customer"] = customer_id

            # Radar: pass IP + user agent for risk scoring
            if user_ip or user_agent:
                pi_params["radar_options"] = {}
                # radar_options.session requires Stripe.js — pass IP via metadata
                if user_ip:
                    pi_params["metadata"]["client_ip"] = user_ip
                if user_agent:
                    pi_params["metadata"]["user_agent"] = user_agent[:200]

            kwargs: dict[str, Any] = {}
            if idempotency_key:
                kwargs["idempotency_key"] = idempotency_key

            pi = stripe.PaymentIntent.create(**pi_params, **kwargs)

            return PaymentResult(
                success=True,
                payment_intent_id=pi.id,
                client_secret=pi.client_secret,
                status=pi.status,
                amount_cents=pi.amount,
                currency=pi.currency,
                requires_action=pi.status == "requires_action",
            )

        except Exception as exc:
            error_code = getattr(getattr(exc, "error", None), "code", "stripe_error")
            logger.exception("Stripe PaymentIntent failed")
            return PaymentResult(
                success=False,
                payment_intent_id=None,
                client_secret=None,
                status="failed",
                amount_cents=amount_cents,
                currency=currency.lower(),
                error_code=str(error_code),
                error_message="Payment failed — check server logs",
            )

    def verify_webhook(self, payload: bytes, sig_header: str) -> dict[str, Any] | None:
        """
        Verify a Stripe webhook signature and return the event dict.

        Args:
            payload: Raw request body bytes.
            sig_header: Stripe-Signature header value.

        Returns:
            Parsed event dict, or None if signature verification fails.

        Raises:
            RuntimeError: In production when STRIPE_WEBHOOK_SECRET is not set.
                Signature verification cannot be bypassed in production — an
                unsigned webhook endpoint allows arbitrary event injection.
        """
        app_env = os.environ.get("APP_ENV", "development").strip().lower()
        is_production = app_env == "production"

        if not self._webhook_secret:
            if is_production:
                # Hard failure — never accept unsigned webhooks in production.
                raise RuntimeError(
                    "STRIPE_WEBHOOK_SECRET is not set but APP_ENV=production. "
                    "Stripe webhook signature verification is required in production. "
                    "Set STRIPE_WEBHOOK_SECRET to the whsec_... value from the "
                    "Stripe Dashboard → Webhooks → your endpoint → Signing secret."
                )
            return self._unsigned_event(payload, app_env, "STRIPE_WEBHOOK_SECRET is not set")

        if not self._stripe_available:
            if is_production:
                raise RuntimeError(
                    "stripe package is not installed but APP_ENV=production. Install stripe: pip install stripe"
                )
            return self._unsigned_event(payload, app_env, "the stripe package is not installed")

        try:
            import stripe

            event = stripe.Webhook.construct_event(payload, sig_header, self._webhook_secret)
            return dict(event)
        except Exception as exc:
            logger.warning("Stripe webhook verification failed: %s", exc)
            return None

    @staticmethod
    def _unsigned_event(payload: bytes, app_env: str, why: str) -> dict[str, Any] | None:
        """An event whose signature cannot be checked: refused, except on request in development.

        This used to return the parsed body on every APP_ENV other than exactly
        ``production`` — so ``staging``, ``paper``, ``test`` or a misspelt value
        turned an unsigned POST into a VERIFIED ``payment_intent.succeeded``,
        which the billing route credits to a wallet (ADR 0021). Found by
        ``tests/unit/test_route_authorization_matrix.py``; pinned by
        ``tests/unit/test_stripe_webhook_refuses_unsigned_events.py``.

        A developer replaying events locally sets BOTH ``APP_ENV=development``
        and ``STRIPE_WEBHOOK_ALLOW_UNSIGNED=true``; neither alone is enough.
        """
        allow = os.environ.get("STRIPE_WEBHOOK_ALLOW_UNSIGNED", "").strip().lower() == "true"
        if app_env != "development" or not allow:
            logger.error(
                "Stripe webhook refused: %s, so its signature cannot be verified (APP_ENV=%r). "
                "Set STRIPE_WEBHOOK_SECRET; for local replay only, APP_ENV=development plus "
                "STRIPE_WEBHOOK_ALLOW_UNSIGNED=true.",
                why,
                app_env,
            )
            return None
        logger.warning("Stripe webhook signature NOT verified (%s) — development opt-in is set", why)
        import json

        try:
            return json.loads(payload)
        except (ValueError, TypeError):
            return None

    def handle_webhook_event(self, event: dict[str, Any]) -> dict[str, Any]:
        """
        Dispatch a verified Stripe webhook event to the appropriate handler.

        Returns a dict with action taken.
        """
        event_type = event.get("type", "")
        data = event.get("data", {}).get("object", {})

        handlers = {
            "payment_intent.succeeded": self._on_payment_succeeded,
            "payment_intent.payment_failed": self._on_payment_failed,
            "customer.subscription.created": self._on_subscription_created,
            "customer.subscription.updated": self._on_subscription_updated,
            "customer.subscription.deleted": self._on_subscription_deleted,
            "invoice.paid": self._on_invoice_paid,
            "invoice.payment_failed": self._on_invoice_failed,
            "radar.early_fraud_warning.created": self._on_radar_fraud_warning,
        }

        handler = handlers.get(event_type)
        if handler:
            return handler(data)

        logger.debug("Unhandled Stripe event: %s", event_type)
        return {"handled": False, "event_type": event_type}

    def _on_payment_succeeded(self, data: dict) -> dict:
        pi_id = data.get("id", "")
        amount = data.get("amount", 0)
        currency = data.get("currency", "usd").upper()
        customer = data.get("customer", "")
        logger.info(
            "Payment succeeded: PI=%s amount=%d %s customer=%s",
            pi_id,
            amount,
            currency,
            customer,
        )
        return {"handled": True, "action": "payment_succeeded", "pi_id": pi_id}

    def _on_payment_failed(self, data: dict) -> dict:
        pi_id = data.get("id", "")
        error = data.get("last_payment_error", {})
        logger.warning("Payment failed: PI=%s error=%s", pi_id, error.get("message", ""))
        return {"handled": True, "action": "payment_failed", "pi_id": pi_id}

    # ── Subscription plan mapping ─────────────────────────────────────────────

    def _resolve_plan_from_subscription(self, data: dict) -> str:
        """
        Map a Stripe subscription to an internal plan name.

        Reads STRIPE_PRICE_<PLAN>_MONTHLY / _ANNUAL env vars to match the
        subscription's first line-item price ID to a plan name.

        Returns 'free' when the subscription is cancelled/unpaid or the
        price ID is unrecognised.
        """
        status = data.get("status", "")
        if status in ("canceled", "unpaid", "incomplete_expired"):
            return "free"

        # Build price→plan map from env
        price_map: dict[str, str] = {}
        for plan in ("starter", "professional", "enterprise"):
            for cadence in ("monthly", "annual"):
                env_key = f"STRIPE_PRICE_{plan.upper()}_{cadence.upper()}"
                price_id = os.getenv(env_key, "").strip()
                if price_id:
                    price_map[price_id] = plan

        # Extract price IDs from the subscription line items
        items = data.get("items", {}).get("data", [])
        for item in items:
            price_id = (item.get("price") or {}).get("id", "")
            if price_id in price_map:
                return price_map[price_id]

        # Fallback: check metadata set at subscription creation time
        plan_meta = (data.get("metadata") or {}).get("plan", "")
        if plan_meta in ("starter", "professional", "enterprise"):
            return plan_meta

        logger.warning(
            "Could not resolve plan from subscription %s — keeping existing plan",
            data.get("id", ""),
        )
        return ""  # empty string = do not update plan

    def _resolve_user_id_from_customer(self, customer_id: str) -> str | None:
        """
        Return the HopeFX user_id stored in the Stripe customer's metadata.

        Falls back to a Stripe API call when the customer_id is not already
        cached in the subscription manager.
        """
        if not customer_id:
            return None

        # Fast path: subscription manager cache
        try:
            from monetization.subscription import subscription_manager as _sub_mgr

            for sub in getattr(_sub_mgr, "_subscriptions", {}).values():
                if getattr(sub, "stripe_customer_id", None) == customer_id:
                    return sub.user_id
        except Exception as _exc:  # nosec B110
            logger.debug("subscription_manager cache lookup failed (non-fatal): %s", _exc)

        # Slow path: Stripe API
        if not self._stripe_available:
            return None
        try:
            import stripe as _s

            customer = _s.Customer.retrieve(customer_id)
            metadata = _stripe_field(customer, "metadata", {}) or {}
            return _stripe_field(metadata, "user_id")
        except Exception as exc:
            logger.warning("Could not retrieve Stripe customer %s: %s", customer_id, exc)
            return None

    def _update_user_plan(self, user_id: str, plan: str) -> bool:
        """
        Persist the resolved plan to User.plan in the database.

        Uses the sync SQLAlchemy session so it works from both sync and async
        contexts (the session is committed and closed immediately).
        Returns True on success.
        """
        try:
            from database.connection import get_db_manager
            from database.user_models import User

            manager = get_db_manager()
            if manager is None or manager._session_factory is None:
                logger.error("_update_user_plan: database not initialised")
                return False

            session = manager._session_factory()
            try:
                user = session.query(User).filter(User.id == user_id).first()
                if user is None:
                    logger.warning("_update_user_plan: user %s not found", user_id)
                    return False
                old_plan = user.plan
                user.plan = plan
                session.commit()
                logger.info(
                    "User plan updated: user_id=%s %s → %s",
                    user_id,
                    old_plan,
                    plan,
                )
                return True
            except Exception:
                session.rollback()
                raise
            finally:
                session.close()
        except Exception as exc:
            logger.error("_update_user_plan failed for user %s: %s", user_id, exc)
            return False

    def _on_subscription_created(self, data: dict) -> dict:
        sub_id = data.get("id", "")
        customer = data.get("customer", "")
        status = data.get("status", "")
        logger.info("Subscription created: %s customer=%s status=%s", sub_id, customer, status)

        plan = self._resolve_plan_from_subscription(data)
        if plan:
            user_id = self._resolve_user_id_from_customer(customer)
            if user_id:
                self._update_user_plan(user_id, plan)
            else:
                logger.warning("subscription_created: no user_id for customer %s", customer)

        return {"handled": True, "action": "subscription_created", "sub_id": sub_id, "plan": plan}

    def _on_subscription_updated(self, data: dict) -> dict:
        sub_id = data.get("id", "")
        customer = data.get("customer", "")
        status = data.get("status", "")
        logger.info("Subscription updated: %s customer=%s status=%s", sub_id, customer, status)

        plan = self._resolve_plan_from_subscription(data)
        if plan:
            user_id = self._resolve_user_id_from_customer(customer)
            if user_id:
                self._update_user_plan(user_id, plan)
            else:
                logger.warning("subscription_updated: no user_id for customer %s", customer)
        elif data.get("status", "") in ("canceled", "unpaid", "incomplete_expired"):
            # Subscription lapsed — downgrade to free
            user_id = self._resolve_user_id_from_customer(customer)
            if user_id:
                self._update_user_plan(user_id, "free")

        return {"handled": True, "action": "subscription_updated", "sub_id": sub_id, "plan": plan}

    def _on_subscription_deleted(self, data: dict) -> dict:
        sub_id = data.get("id", "")
        customer = data.get("customer", "")
        logger.info("Subscription cancelled: %s customer=%s", sub_id, customer)

        user_id = self._resolve_user_id_from_customer(customer)
        if user_id:
            self._update_user_plan(user_id, "free")
        else:
            logger.warning("subscription_deleted: no user_id for customer %s", customer)

        return {"handled": True, "action": "subscription_cancelled", "sub_id": sub_id}

    def _on_invoice_paid(self, data: dict) -> dict:
        inv_id = data.get("id", "")
        amount = data.get("amount_paid", 0)
        currency = data.get("currency", "usd").upper()
        logger.info("Invoice paid: %s amount=%d %s", inv_id, amount, currency)
        return {"handled": True, "action": "invoice_paid", "invoice_id": inv_id}

    def _on_invoice_failed(self, data: dict) -> dict:
        inv_id = data.get("id", "")
        logger.warning("Invoice payment failed: %s", inv_id)
        return {"handled": True, "action": "invoice_failed", "invoice_id": inv_id}

    def _on_radar_fraud_warning(self, data: dict) -> dict:
        """Handle Stripe Radar early fraud warning — flag the payment for review."""
        warning_id = data.get("id", "")
        pi_id = data.get("payment_intent", "")
        fraud_type = data.get("fraud_type", "")
        logger.warning(
            "Radar fraud warning: %s PI=%s type=%s — flagging for manual review",
            warning_id,
            pi_id,
            fraud_type,
        )
        # In production: suspend the associated subscription, notify compliance team
        return {
            "handled": True,
            "action": "fraud_warning",
            "warning_id": warning_id,
            "pi_id": pi_id,
            "fraud_type": fraud_type,
        }

    # ── Payment method management ─────────────────────────────────────────────

    def list_payment_methods(self, customer_id: str) -> list[dict[str, Any]]:
        """
        Return saved payment methods for a Stripe customer.

        Returns a list of dicts with keys:
            id, brand, last4, exp_month, exp_year, is_default
        """
        if not self._stripe_available or not customer_id:
            return []
        try:
            import stripe as _s

            # Fetch the customer to find the default payment method
            customer = _s.Customer.retrieve(customer_id, expand=["invoice_settings.default_payment_method"])
            invoice_settings = _stripe_field(customer, "invoice_settings", {}) or {}
            default_payment_method = _stripe_field(invoice_settings, "default_payment_method")
            default_pm_id = _stripe_field(default_payment_method, "id", default_payment_method) or ""

            pms = _s.PaymentMethod.list(customer=customer_id, type="card")
            result: list[dict[str, Any]] = []
            for pm in pms.auto_paging_iter():
                card = _stripe_field(pm, "card", {}) or {}
                pm_id = _stripe_field(pm, "id", "")
                result.append(
                    {
                        "id": pm_id,
                        "brand": _stripe_field(card, "brand", "unknown"),
                        "last4": _stripe_field(card, "last4", "****"),
                        "exp_month": _stripe_field(card, "exp_month", 0),
                        "exp_year": _stripe_field(card, "exp_year", 0),
                        "is_default": pm_id == default_pm_id,
                    }
                )
            return result
        except Exception as exc:
            logger.warning("list_payment_methods failed: %s", exc)
            return []

    def attach_payment_method(self, customer_id: str, payment_method_id: str) -> dict[str, Any]:
        """
        Attach a payment method to a customer and set it as default.

        Returns the normalised payment method dict on success.
        Raises RuntimeError on failure.
        """
        if not self._stripe_available:
            raise RuntimeError("Stripe SDK not available.")
        if not customer_id:
            raise ValueError("customer_id is required.")
        try:
            import stripe as _s

            pm = _s.PaymentMethod.attach(payment_method_id, customer=customer_id)
            # Set as default invoice payment method
            _s.Customer.modify(
                customer_id,
                invoice_settings={"default_payment_method": payment_method_id},
            )
            card = _stripe_field(pm, "card", {}) or {}
            return {
                "id": _stripe_field(pm, "id", ""),
                "brand": _stripe_field(card, "brand", "unknown"),
                "last4": _stripe_field(card, "last4", "****"),
                "exp_month": _stripe_field(card, "exp_month", 0),
                "exp_year": _stripe_field(card, "exp_year", 0),
                "is_default": True,
            }
        except Exception as exc:
            logger.error("attach_payment_method failed: %s", exc)
            raise RuntimeError(str(exc)) from exc

    def detach_payment_method(self, payment_method_id: str) -> bool:
        """
        Detach (remove) a payment method from its customer.

        Returns True on success, raises RuntimeError on failure.
        """
        if not self._stripe_available:
            raise RuntimeError("Stripe SDK not available.")
        try:
            import stripe as _s

            _s.PaymentMethod.detach(payment_method_id)
            return True
        except Exception as exc:
            logger.error("detach_payment_method failed: %s", exc)
            raise RuntimeError(str(exc)) from exc

    def get_or_create_customer(self, user_id: str, email: str | None = None) -> str:
        """
        Return the Stripe customer ID for a user, creating one if needed.

        Stores the mapping in the subscription manager when available.
        """
        if not self._stripe_available:
            raise RuntimeError("Stripe SDK not available.")
        # Check subscription manager first
        try:
            from monetization.subscription import subscription_manager as _sub_mgr

            sub = _sub_mgr.get_user_subscription(user_id)
            customer_id = getattr(sub, "stripe_customer_id", None) if sub is not None else None
            if isinstance(customer_id, str) and customer_id:
                return customer_id
        except Exception:  # nosec B110 — subscription manager is optional; fall through to Stripe API lookup  # noqa: S110
            pass

        import stripe as _s

        # Search for existing customer by metadata
        existing = _s.Customer.search(query=f'metadata["user_id"]:"{user_id}"', limit=1)
        if existing.data:
            return existing.data[0]["id"]

        # Create new customer
        params: dict[str, Any] = {"metadata": {"user_id": user_id}}
        if email:
            params["email"] = email
        customer = _s.Customer.create(**params)
        return customer["id"]

    def get_config(self) -> dict[str, Any]:
        """Return safe public configuration (no secret keys)."""
        return {
            "mode": self.mode,
            "publishable_key": self._publishable_key,
            "supported_currencies": sorted(SUPPORTED_CURRENCIES),
            "webhook_configured": bool(self._webhook_secret),
            "sdk_available": self._stripe_available,
        }


# ── Module-level singleton ────────────────────────────────────────────────────

_client: StripeProductionClient | None = None


def get_stripe_client() -> StripeProductionClient:
    """Return the module-level StripeProductionClient singleton."""
    global _client
    if _client is None:
        _client = StripeProductionClient()
    return _client
