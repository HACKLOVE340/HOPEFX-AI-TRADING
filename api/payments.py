# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
api/payments.py
===============
Crypto payment endpoints — DB-backed, live rate feed, webhook verification.

Routes
------
POST /api/payments/crypto/address          — generate a deposit address
GET  /api/payments/crypto/status/{id}      — poll confirmation status
GET  /api/payments/crypto/rates            — live USD exchange rates
POST /api/payments/webhook                 — on-chain confirmation callback
                                             (HMAC-SHA256 verified)
"""

import hashlib
import hmac
import json
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import NamedTuple, Any

UTC = timezone.utc

from fastapi import APIRouter, Depends, Header, HTTPException, Request

from api.auth import TokenPayload, get_current_user, require_kyc
from monetization.activation import UnknownPlanError, activate_paid_plan, resolve_plan_price_usd
from monetization.payment_processor import to_cents
from payments.withdrawal_mode import resolve_withdrawal_mode

# ── Withdrawal rate limit ─────────────────────────────────────────────────────
# Enforced via Depends() on the /withdraw route so it appears in OpenAPI docs
# and is applied before the handler body runs.
try:
    from rate_limiting.advanced import rate_limit_dependency as _rl_dep
    from rate_limiting_configuration import WITHDRAWAL_RATE as _WITHDRAWAL_RATE

    _withdraw_rate_limit = _rl_dep(_WITHDRAWAL_RATE)
    _RATELIMIT_AVAILABLE = True
except Exception:  # pragma: no cover — rate limiting optional in dev
    _RATELIMIT_AVAILABLE = False

    async def _withdraw_rate_limit(request: Request) -> None:
        # Fail-closed: if the rate-limiting dependency is unavailable, reject
        # the withdrawal. An unauthenticated, unlimited withdrawal path is a
        # security defect, not a graceful degradation.
        raise HTTPException(
            status_code=503,
            detail="Withdrawal rate limiting unavailable — request rejected (fail-closed)",
        )


from pydantic import BaseModel, Field, field_validator


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/payments", tags=["Payments"])

_CONFIRMATIONS_REQUIRED: dict[str, int] = {
    "BTC": 3,
    "ETH": 12,
    "USDT": 12,
}

ADDRESS_TTL_MINUTES = int(os.getenv("CRYPTO_ADDRESS_TTL_MINUTES", "30"))

# Defensive upper bound on a single fiat deposit/withdrawal request (USD).
# Rejects absurd / overflow inputs before they reach disbursement or ledger
# arithmetic. Tunable per-deployment; generous default leaves real flows intact.
MAX_FIAT_AMOUNT_USD = float(os.getenv("MAX_FIAT_AMOUNT_USD", "1_000_000"))

# Webhook HMAC secret — set CRYPTO_WEBHOOK_SECRET in env
_WEBHOOK_SECRET = os.getenv("CRYPTO_WEBHOOK_SECRET", "")


# ── Models ────────────────────────────────────────────────────────────────────


class AddressRequest(BaseModel):
    """Request body for generating a deposit address.

    `amount_usd` and `user_id` are deliberately absent. The price is derived from
    `plan_id` server-side and the payer comes from the auth token. Accepting the
    first let a caller set their own price; the second was already ignored in
    favour of `user.sub` but stayed declared, which reads as though it were
    honoured.
    """

    currency: str = Field(..., description="BTC | ETH | USDT")
    network: str | None = Field(None, description="For USDT: TRC20 | ERC20 | BEP20")
    plan_id: str = Field(..., description="Plan being purchased — determines the charge amount")


class AddressResponse(BaseModel):
    payment_id: str
    address: str
    qr_code: str
    network: str
    amount_crypto: float
    min_deposit: float
    confirmations_required: int
    expires_at: str
    rate_usd: float
    amount_usd: float  # echo the server-derived price so the client can display it


class PaymentStatusResponse(BaseModel):
    payment_id: str
    status: str  # pending | confirming | complete | expired | failed
    confirmations: int
    confirmations_required: int
    currency: str
    amount_crypto: float
    tx_hash: str | None = None


# ── DB helpers ────────────────────────────────────────────────────────────────


def _get_db_session() -> Any:
    """Return a SQLAlchemy session from app_state or SessionLocal fallback."""
    try:
        from core.app_state import app_state

        if app_state and app_state.db_session_factory:
            return app_state.db_session_factory()  # pylint: disable=not-callable
    except Exception as _exc:
        logger.warning("payments: app_state db_session_factory unavailable: %s", _exc)
    try:
        from database.connection import SessionLocal

        return SessionLocal()
    except Exception as _exc2:
        logger.warning("payments: SessionLocal fallback failed: %s", _exc2)
    return None


def _exact(value: float | str | Decimal | None) -> Decimal | None:
    """Convert to Decimal without inheriting a float's binary error.

    `crypto_payments.amount_usd/amount_crypto/rate_usd` are NUMERIC. Handing a
    float straight to a NUMERIC column re-introduces the drift the column type
    exists to remove, so the conversion happens here, once, through `str`.
    """
    if value is None:
        return None
    return value if isinstance(value, Decimal) else Decimal(str(value))


class PaymentNotPersistedError(RuntimeError):
    """The payment record could not be written, so the payment must not be issued.

    A deposit address handed to a user for a payment with no record is an
    address the webhook cannot match to anyone: funds sent to it arrive
    unattributed. So a failed write is not survivable by logging and carrying
    on — the caller refuses the request instead (owner decision, fail closed;
    MASTER_OUTSTANDING §A11).
    """

    def __init__(self, payment_id: str, reason: str) -> None:
        super().__init__(f"payment {payment_id} not persisted: {reason}")
        self.payment_id = payment_id
        self.reason = reason


def _save_payment(payment: dict) -> None:
    """Persist a new payment record, or raise ``PaymentNotPersistedError``.

    Returns only once the record is committed. This used to log the failure
    ("DB unavailable — payment %s not persisted" at WARNING, or the insert error
    at ERROR) and return normally, so `generate_deposit_address` issued a live
    address and amount for a payment the database did not have.
    """
    from sqlalchemy.exc import SQLAlchemyError

    payment_id = payment["payment_id"]
    session = _get_db_session()
    if session is None:
        reason = "no database session is available"
        logger.error("Payment %s NOT persisted — %s. Refusing to issue it.", payment_id, reason)
        raise PaymentNotPersistedError(payment_id, reason)
    try:
        from database.models import CryptoPayment

        record = CryptoPayment(
            payment_id=payment["payment_id"],
            user_id=payment["user_id"],
            plan_id=payment["plan_id"],
            currency=payment["currency"],
            network=payment["network"],
            address=payment["address"],
            derivation_index=payment.get("derivation_index"),
            derivation_path=payment.get("derivation_path"),
            # `Decimal(str(x))`, never `Decimal(x)`: the latter inherits the
            # float's binary error verbatim, which would put the drift straight
            # back into a column that was made exact to remove it. These three
            # arrive as floats from the quote, so this is the named edge where
            # the representation changes.
            amount_usd=_exact(payment["amount_usd"]),
            amount_crypto=_exact(payment["amount_crypto"]),
            rate_usd=_exact(payment["rate_usd"]),
            status=payment["status"],
            confirmations=payment["confirmations"],
            confirmations_required=payment["confirmations_required"],
            expires_at=datetime.fromisoformat(payment["expires_at"]),
        )
        session.add(record)
        session.commit()
    except SQLAlchemyError as exc:
        try:
            session.rollback()
        except SQLAlchemyError as rollback_exc:
            # The connection is likely gone; the refusal below is what matters.
            logger.error("Rollback after failed insert of payment %s also failed: %s", payment_id, rollback_exc)
        reason = f"insert failed ({type(exc).__name__}: {exc})"
        logger.error("Payment %s NOT persisted — %s. Refusing to issue it.", payment_id, reason)
        raise PaymentNotPersistedError(payment_id, reason) from exc
    finally:
        session.close()


def _load_payment(payment_id: str) -> dict | None:
    """Load a payment record from the database."""
    session = _get_db_session()
    if session is None:
        return None
    try:
        from database.models import CryptoPayment

        record = session.query(CryptoPayment).filter(CryptoPayment.payment_id == payment_id).first()
        if record is None:
            return None
        return record.to_dict()
    except Exception as exc:
        logger.error("Failed to load payment %s: %s", payment_id, exc)
        return None
    finally:
        session.close()


def _update_payment(payment_id: str, **kwargs: Any) -> None:
    """Update fields on an existing payment record."""
    session = _get_db_session()
    if session is None:
        return
    try:
        from database.models import CryptoPayment

        record = session.query(CryptoPayment).filter(CryptoPayment.payment_id == payment_id).first()
        if record is None:
            return
        for key, value in kwargs.items():
            setattr(record, key, value)
        session.commit()
    except Exception as exc:
        session.rollback()
        logger.error("Failed to update payment %s: %s", payment_id, exc)
    finally:
        session.close()


# ── Endpoints ─────────────────────────────────────────────────────────────────


@router.post("/crypto/address", response_model=AddressResponse)
async def generate_deposit_address(req: AddressRequest, user: TokenPayload = Depends(get_current_user)) -> Any:
    """
    Generate a unique deposit address for the requested currency.

    Uses live rates from CoinGecko (with Binance fallback and TTL cache).
    Payment record is persisted to the database — survives pod restarts.
    """
    from payments.crypto.rate_feed import get_rates

    currency = req.currency.upper()
    if currency not in _CONFIRMATIONS_REQUIRED:
        raise HTTPException(status_code=400, detail=f"Unsupported currency: {currency}")

    # Resolve the price from the catalogue BEFORE any other work, so an invalid
    # plan fails fast and never reaches address generation.
    try:
        amount_usd = resolve_plan_price_usd(req.plan_id)
    except UnknownPlanError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    # Fetch live rate
    try:
        rates = await get_rates()
        rate_usd = rates.get(currency)
        if not rate_usd:
            raise ValueError(f"No rate for {currency}")
    except Exception as exc:
        logger.error("Rate fetch failed: %s", exc)
        raise HTTPException(status_code=503, detail="Exchange rate service unavailable") from None

    amount_crypto = amount_usd / rate_usd
    network = (req.network or currency).upper()
    now = datetime.now(UTC)
    expires_at = (now + timedelta(minutes=ADDRESS_TTL_MINUTES)).isoformat()

    try:
        # Use the AUTHENTICATED user id, never the client-supplied req.user_id
        # (IDOR: a caller could mint deposit/credit records against any account).
        issued = _derive_deposit_address(currency, user.sub, network)
    except Exception as exc:
        logger.error("Address generation failed for %s/%s: %s", currency, user.sub, exc)
        raise HTTPException(
            status_code=503,
            detail="Address generation unavailable — check server logs",
        ) from None
    address = issued.address

    # An address with no known derivation cannot be reconciled to this payment
    # or swept, so it is not issued. Every client in payments/crypto reports it;
    # this refuses a future one that forgets.
    if issued.derivation_index is None or not issued.derivation_path:
        logger.error(
            "%s address for %s came back without its derivation index/path. Refusing to issue it.",
            currency,
            user.sub,
        )
        raise HTTPException(
            status_code=503,
            detail="Address generation unavailable — check server logs",
        )

    # UUID-based payment_id eliminates timestamp collision when two requests
    # arrive in the same second (e.g. client double-tap or network retry).
    payment_id = f"PAY_{uuid.uuid4().hex}"
    payment = {
        "payment_id": payment_id,
        "currency": currency,
        "network": network,
        "address": address,
        "derivation_index": issued.derivation_index,
        "derivation_path": issued.derivation_path,
        "amount_crypto": amount_crypto,
        "amount_usd": amount_usd,
        "rate_usd": rate_usd,
        "plan_id": req.plan_id,
        "user_id": user.sub,
        "status": "pending",
        "confirmations": 0,
        "confirmations_required": _CONFIRMATIONS_REQUIRED[currency],
        "created_at": now.isoformat(),
        "expires_at": expires_at,
    }

    # Fail closed. The address was derived above, but it has been shown to no
    # one: if the record cannot be written, the address and amount stay in this
    # frame and the request is refused. `_save_payment` has already logged the
    # payment id and the reason at ERROR.
    #
    # The derivation is NOT rolled back. For every currency it durably advanced
    # the shared HD counter; putting it back could re-issue an index another
    # request has since taken, whereas a skipped index costs one unused address.
    try:
        _save_payment(payment)
    except PaymentNotPersistedError:
        raise HTTPException(
            status_code=503,
            detail="Payment could not be recorded, so no deposit address was issued. "
            "Do not send funds; please try again shortly.",
        ) from None

    logger.info(
        "Deposit address issued: payment_id=%s user_id=%s plan_id=%s amount_usd=%.2f currency=%s",
        payment_id,
        user.sub,
        req.plan_id,
        amount_usd,
        currency,
    )

    return AddressResponse(
        payment_id=payment_id,
        address=address,
        # `qr_code` carries the address for the CLIENT to encode locally. Do not
        # send this value to a third-party QR image service: whoever controls
        # that response controls where the customer's funds go.
        qr_code=address,
        network=network,
        amount_crypto=round(amount_crypto, 8),
        min_deposit=round(amount_crypto, 8),
        confirmations_required=_CONFIRMATIONS_REQUIRED[currency],
        expires_at=expires_at,
        rate_usd=round(rate_usd, 2),
        amount_usd=round(amount_usd, 2),
    )


@router.get("/crypto/status/{payment_id}", response_model=PaymentStatusResponse)
async def get_payment_status(payment_id: str, user: TokenPayload = Depends(get_current_user)) -> Any:
    """Poll confirmation status for a pending crypto payment."""
    p = _load_payment(payment_id)
    if p is None:
        raise HTTPException(status_code=404, detail="Payment not found")

    # Only the payer may poll their own payment. 404 rather than 403 so the route
    # cannot be used to confirm that a payment id exists.
    if p.get("user_id") and p["user_id"] != user.sub:
        raise HTTPException(status_code=404, detail="Payment not found")

    # Auto-expire
    if p["status"] == "pending" and p.get("expires_at"):
        expires = datetime.fromisoformat(p["expires_at"])
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=UTC)
        if datetime.now(UTC) > expires:
            _update_payment(payment_id, status="expired")
            p["status"] = "expired"

    return PaymentStatusResponse(
        payment_id=payment_id,
        status=p["status"],
        confirmations=p["confirmations"],
        confirmations_required=p["confirmations_required"],
        currency=p["currency"],
        amount_crypto=p["amount_crypto"],
        tx_hash=p.get("tx_hash"),
    )


@router.get("/crypto/rates")
async def get_rates_endpoint(user: TokenPayload = Depends(get_current_user)) -> Any:
    """Return live USD rates for supported cryptocurrencies."""
    from payments.crypto.rate_feed import get_rates

    try:
        rates = await get_rates()
    except Exception as exc:
        logger.error("Rate fetch failed: %s", exc)
        raise HTTPException(status_code=503, detail="Exchange rate service unavailable") from None

    return {
        "rates": {
            coin: {
                "usd_per_coin": round(price, 2),
                "coin_per_usd": round(1 / price, 8) if price else None,
            }
            for coin, price in rates.items()
        },
        "updated_at": datetime.now(UTC).isoformat(),
        "source": "live",
    }


# ── Webhook endpoint ──────────────────────────────────────────────────────────


def _verify_webhook_hmac(body: bytes, signature: str) -> bool:
    """Verify HMAC-SHA256 webhook signature.

    The payment processor signs the raw request body with the shared secret
    (CRYPTO_WEBHOOK_SECRET) and sends the hex digest in X-Webhook-Signature.

    Verification is mandatory in production. A missing secret always rejects
    the webhook in any non-development environment. The CRYPTO_WEBHOOK_VERIFY
    environment variable may only disable verification when APP_ENV is
    explicitly set to "development" — it is never honored in production.
    """
    _app_env = os.getenv("APP_ENV", "production").lower()
    _is_prod = _app_env != "development"

    if not _WEBHOOK_SECRET:
        if _is_prod:
            # Production: secret is mandatory, no bypass possible
            logger.critical(
                "CRYPTO_WEBHOOK_SECRET not set in production — rejecting webhook. "
                "Set CRYPTO_WEBHOOK_SECRET to a 32+ char random hex string."
            )
            return False
        # Development only: allow bypass only when explicitly opted in
        if os.getenv("CRYPTO_WEBHOOK_VERIFY", "true").lower() != "false":
            logger.error(
                "CRYPTO_WEBHOOK_SECRET not set and CRYPTO_WEBHOOK_VERIFY!=false — "
                "rejecting webhook. Set CRYPTO_WEBHOOK_VERIFY=false to bypass in dev."
            )
            return False
        logger.warning("CRYPTO_WEBHOOK_SECRET not set — HMAC check bypassed (dev only, CRYPTO_WEBHOOK_VERIFY=false)")
        return True

    expected = hmac.new(_WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.lower())


@router.post("/webhook", include_in_schema=True, tags=["Payments"])
async def payment_webhook(
    request: Request,
    x_webhook_signature: str | None = Header(None, alias="X-Webhook-Signature"),
) -> Any:
    """
    Receive on-chain confirmation callbacks from a crypto payment processor
    (BitPay, Coinbase Commerce, or custom).

    Authentication
    --------------
    HMAC-SHA256 over the raw request body using CRYPTO_WEBHOOK_SECRET.
    Signature is passed in the X-Webhook-Signature header (hex digest).
    Set CRYPTO_WEBHOOK_VERIFY=false to disable verification in development.

    Expected payload
    ----------------
    {
        "payment_id": "PAY_...",
        "status": "confirming" | "complete" | "failed",
        "confirmations": 3,
        "tx_hash": "0xabc..."
    }
    """
    raw_body = await request.body()

    # Verification is mandatory in production. CRYPTO_WEBHOOK_VERIFY=false
    # is honored ONLY when APP_ENV is explicitly "development". This prevents
    # a configuration mistake from silently disabling payment authentication.
    _app_env = os.getenv("APP_ENV", "production").lower()
    verify = not (_app_env == "development" and os.getenv("CRYPTO_WEBHOOK_VERIFY", "true").lower() == "false")
    if verify:
        if not x_webhook_signature:
            raise HTTPException(status_code=403, detail="Missing X-Webhook-Signature header")
        if not _verify_webhook_hmac(raw_body, x_webhook_signature):
            logger.critical(
                "Crypto webhook SIGNATURE INVALID from %s",
                request.client.host if request.client else "unknown",
            )
            raise HTTPException(status_code=403, detail="Invalid webhook signature")

    try:
        payload = json.loads(raw_body)
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Invalid JSON payload") from None

    payment_id = payload.get("payment_id")
    if not payment_id:
        raise HTTPException(status_code=400, detail="Missing payment_id in payload")

    p = _load_payment(payment_id)
    if p is None:
        raise HTTPException(status_code=404, detail="Payment not found")

    new_status = payload.get("status", p["status"])
    confirmations = int(payload.get("confirmations", p["confirmations"]))
    tx_hash = payload.get("tx_hash")

    # Idempotency guard: if the payment is already in a terminal state
    # (complete / failed / expired), do not re-process.  Duplicate webhook
    # delivery is common — payment processors retry on non-2xx or timeouts.
    #
    # This guard is also why activate_paid_plan must never raise. If activation
    # threw and we returned 5xx, the processor would retry, the row would already
    # be terminal, and the retry would skip activation entirely — losing the
    # grant silently.
    _terminal_states = {"complete", "failed", "expired"}
    if p.get("status") in _terminal_states:
        logger.info(
            "Webhook duplicate: payment_id=%s already in terminal state=%s — skipping re-processing",
            payment_id,
            p["status"],
        )
        return {"received": True, "payment_id": payment_id, "status": p["status"], "idempotent": True}

    update_kwargs: dict = {
        "status": new_status,
        "confirmations": confirmations,
        "webhook_payload": json.dumps(payload),
    }
    if tx_hash:
        update_kwargs["tx_hash"] = tx_hash
    if new_status == "complete":
        update_kwargs["confirmed_at"] = datetime.now(UTC)

    _update_payment(payment_id, **update_kwargs)

    # Deliver what was paid for. Until this existed, completion updated the
    # payment row and nothing else: the customer sent real cryptocurrency, saw
    # "your subscription is now active", and stayed on the Free tier.
    activated: bool | None = None
    if new_status == "complete":
        activated = activate_paid_plan(
            p.get("user_id", ""),
            p.get("plan_id", ""),
            source="crypto",
            reference=payment_id,
        )

    logger.info(
        "Webhook processed: payment_id=%s status=%s confirmations=%d tx_hash=%s activated=%s",
        payment_id,
        new_status,
        confirmations,
        tx_hash,
        activated,
    )

    return {
        "received": True,
        "payment_id": payment_id,
        "status": new_status,
        **({"subscription_activated": activated} if activated is not None else {}),
    }


# ── Address generation helpers ────────────────────────────────────────────────


class IssuedAddress(NamedTuple):
    """A deposit address and the HD derivation that produced it.

    ``derivation_index`` / ``derivation_path`` are what attribute an incoming
    deposit to one payment and what the sweep needs to spend it. ``None`` means
    the client did not say -- and an address that cannot be reconciled is not
    issued (see ``generate_deposit_address``).
    """

    address: str
    derivation_index: int | None
    derivation_path: str | None


def _derive_deposit_address(currency: str, user_id: str, network: str | None) -> IssuedAddress:
    """Issue a deposit address through the ONE issuing function, keeping its derivation.

    Both checkout routes -- ``POST /api/payments/crypto/address`` here and
    ``POST /api/billing/crypto/order`` -- call this, and this calls
    ``payments.crypto.address_generator.issue_deposit_address``, which reserves
    the index from the chain's shared space, derives the address and returns
    address, index and path together. There used to be a second entry,
    ``_generate_address``, that returned the address alone; the billing route
    used it and so recorded no derivation for any order it issued.

    Raises ``ValueError`` for an unsupported currency and ``RuntimeError`` when
    no address can be issued; nothing is returned in either case.
    """
    from payments.crypto.address_generator import issue_deposit_address

    derived = issue_deposit_address(user_id, currency, network)
    return IssuedAddress(
        address=derived.address,
        derivation_index=derived.index,
        derivation_path=derived.path,
    )


# =============================================================================
# FIAT DEPOSIT / WITHDRAWAL  (Wallet.tsx)
# =============================================================================


class FiatDepositRequest(BaseModel):
    amount: float = Field(..., gt=0, le=MAX_FIAT_AMOUNT_USD, description="Amount in USD to deposit")
    method: str = Field("bank_transfer", description="Payment method: bank_transfer | card")


class FiatWithdrawRequest(BaseModel):
    amount: float = Field(..., gt=0, le=MAX_FIAT_AMOUNT_USD, description="Amount in USD to withdraw")
    destination: str = Field("bank_account", description="Destination: bank_account | card")
    bank_reference: str = Field("", description="Optional bank reference / account last-4")
    # Owner decision 2026-11-24: an admin-initiated withdrawal names the user it is
    # for. Only admins reach the route; AML, the balance check and the debit then
    # apply to THIS user, and an audit record names the admin who initiated it.
    for_user_id: str | None = Field(
        None,
        min_length=1,
        max_length=100,
        description="The user whose wallet is debited. Omitted: the initiating admin's own wallet.",
    )

    @field_validator("for_user_id")
    @classmethod
    def _for_user_id_is_an_identity(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.strip() or value != value.strip():
            raise ValueError("for_user_id must be a user id, without surrounding whitespace")
        return value


@router.post(
    "/deposit",
    response_model=None,
    status_code=202,
    summary="Initiate a fiat deposit",
)
async def fiat_deposit(
    req: FiatDepositRequest,
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """
    Initiate a fiat (USD) deposit.

    Returns wire / card instructions and a `DEP-…` reference.

    WARNING — NOT YET PERSISTED. Despite the reference it generates, this creates
    no deposit record: nothing is written to `wallet_transactions`, so
    `/billing/transactions` will not show it and no balance changes. The customer
    is told where to send money and the system will not recognise it arriving.
    Making this real is tracked separately; until then do not present it as a
    completed action in the UI.
    """

    # Re-import here to avoid circular at module load time
    return await _fiat_deposit_impl(req, user)


async def _fiat_deposit_impl(req: FiatDepositRequest, user: TokenPayload) -> dict:
    """Create the deposit intent, naming the user the money will belong to.

    `user` is REQUIRED, not defaulted. An optional identity is one a caller can
    omit in a hurry, and the resulting PaymentIntent is indistinguishable from a
    correct one until the money arrives and cannot be credited to anybody.

    It comes from the verified token, never from the request body — an identity
    in the body is an identity the caller chooses (CHAT-SHARED-HISTORY).
    """
    provider = os.getenv("FIAT_PROVIDER", "manual")
    # UUID-based reference prevents collision when two deposits are initiated
    # in the same second (e.g. double-tap, network retry).
    reference = f"DEP-{uuid.uuid4().hex[:16].upper()}"
    logger.info(
        "Fiat deposit initiated (NOT PERSISTED): amount=%.2f method=%s ref=%s",
        req.amount,
        req.method,
        reference,
    )

    if provider == "stripe":
        try:
            import stripe

            stripe.api_key = os.getenv("STRIPE_SECRET_KEY", "")
            intent = stripe.PaymentIntent.create(  # type: ignore[call-arg]
                # `to_cents`, not `int(x * 100)`: truncation undercharges — a
                # 10.999 deposit was collected as 10.99, and 1.005 lost its cent
                # twice over, once to the float's binary error and once to the
                # truncation. Third site of F206; the first two were in
                # monetization/ and payments/, which is all the probe scanned.
                amount=to_cents(Decimal(str(req.amount))),
                currency="usd",
                payment_method_types=["card"],
                # user_id is what makes the money attributable. Stripe returns
                # the CUSTOMER id and this reference on payment_intent.succeeded,
                # and neither resolves to a user_id here — so without this the
                # webhook knows a payment succeeded and cannot tell whose wallet
                # to credit. See WALLET-DEAD.
                metadata={"reference": reference, "user_id": user.sub},
            )
            return {
                "status": "pending",
                "reference": reference,
                "client_secret": intent.client_secret,
                "provider": "stripe",
            }
        except Exception as exc:
            logger.warning("Stripe deposit failed, falling back to manual: %s", exc)

    # Manual / bank-transfer fallback
    return {
        "status": "pending",
        "reference": reference,
        "method": req.method,
        "instructions": {
            "bank_name": os.getenv("FIAT_BANK_NAME", "HOPEFX Settlement Bank"),
            "account_number": os.getenv("FIAT_ACCOUNT_NUMBER", "****"),
            "routing_number": os.getenv("FIAT_ROUTING_NUMBER", "****"),
            "reference": reference,
            "amount_usd": req.amount,
        },
        "message": f"Please transfer ${req.amount:.2f} with reference {reference}. "
        "Funds credited within 1-3 business days.",
    }


def _screen_withdrawal_for_aml(user: TokenPayload, amount: float) -> None:
    """Consult the AML gate, and refuse the withdrawal if it says no.

    `compliance/aml.py::check_withdrawal` enforces a single-transaction cap, a
    daily withdrawal count, a daily volume limit and sanctions/PEP screening. It
    is built and wired correctly and, until this call existed, was never
    consulted from here: its only production call site was
    `payments/wallet.py::debit_wallet`, inside a class no production module uses
    (WALLET-DEAD). So every AML rule — the single-transaction cap included — was
    unreachable, while startup still registered the gate and made it look live
    (AML-UNREACHED).

    Note what was NOT wrong: money was not leaving unscreened, because this
    endpoint persists nothing and disburses nothing. The gate belongs here now
    precisely so that it is already in the path on the day `FIAT_PROVIDER` is
    configured and the endpoint is made real.

    Strictness mirrors `require_kyc`, which guards this same endpoint: reject
    when the gate cannot be reached unless development is explicitly selected,
    where nothing wires one. `HOPEFX_REQUIRE_AML_STRICT` overrides either way.
    `payments/wallet.py` fails closed unconditionally; that is stricter,
    and it is the right default for a ledger method with no dev callers. This
    endpoint has them, and a blanket fail-closed here would reject every local
    and test run — which is how a gate gets disabled by whoever is trying to
    work.
    """
    strict_default = "false" if os.getenv("APP_ENV", "production").lower() == "development" else "true"
    strict = os.getenv("HOPEFX_REQUIRE_AML_STRICT", strict_default).lower() in ("true", "1", "yes")

    try:
        from compliance.aml import get_aml_gate

        kyc_status = "unverified"
        try:
            from core.app_state import app_state

            cm = getattr(app_state, "compliance_manager", None)
            if cm is not None:
                kyc_status = "approved" if cm.is_kyc_approved(user.sub) else "unverified"
        except Exception:  # nosec B110 - fail closed: an unknown status is unverified
            kyc_status = "unverified"

        decision = get_aml_gate().check_withdrawal(
            user_id=user.sub,
            # Decimal(str(x)), never Decimal(x): the gate compares against
            # Decimal thresholds, and a float converted directly carries its
            # binary error into that comparison.
            amount=Decimal(str(amount)),
            kyc_status=kyc_status,
        )
    except Exception as exc:
        if strict:
            logger.critical(
                "AML screening unavailable (%s) — REFUSING withdrawal for user=%s. "
                "An AML gate must be wired in production.",
                exc,
                user.sub,
            )
            raise HTTPException(
                status_code=503,
                detail="Withdrawal screening is temporarily unavailable. Please try again shortly.",
            ) from exc
        logger.warning("AML screening skipped (%s) — permitted outside production only.", exc)
        return

    if not decision.allowed:
        logger.warning("AML refused withdrawal for user=%s: %s", user.sub, decision.reason)
        raise HTTPException(status_code=403, detail=f"Withdrawal refused: {decision.reason}")


# Every way the ledger can refuse a debit, mapped to a status that says which.
#
# Collapsing these into one code hides a ledger-corruption event behind
# "insufficient funds", and an operator reading 402 for a failed database write
# debugs the wrong thing. Ordered: the first matching prefix wins.
_LEDGER_REFUSALS: tuple[tuple[str, int], ...] = (
    # An operator FROZE this wallet. Deliberate — if it reads as a balance
    # problem the freeze looks like a bug and someone "fixes" it.
    ("Wallet is ", 409),
    ("Wallet not found", 404),
    ("Insufficient ", 402),
    ("Withdrawal blocked:", 403),
    ("Withdrawal temporarily unavailable", 503),
    # CORRUPTION, not drift. Decimal arithmetic on whole cents is exact, so a
    # mismatch is a balance that must never be recorded. Never 4xx: nothing the
    # caller did caused it and nothing they change will fix it.
    ("Balance did not reconcile", 500),
    ("Movement refused by invariant", 409),
    ("Ledger write failed", 503),
    ("Amount must be", 422),
    ("Amount is not", 422),
    ("Invalid wallet type", 500),
)


def _status_for_ledger_refusal(message: str) -> int:
    """Map a ledger refusal to its HTTP status, defaulting to 500.

    An unrecognised refusal defaults to a SERVER error rather than a client one.
    A new refusal string added to the ledger is this endpoint's bug, not the
    caller's, and telling them to change their request cannot help.
    """
    for prefix, status in _LEDGER_REFUSALS:
        if message.startswith(prefix):
            return status
    logger.error("Unmapped ledger refusal on the withdrawal path: %r", message)
    return 500


def _refuse_withdrawal_above_ledger_balance(user: TokenPayload, amount: float) -> None:
    """Refuse a withdrawal the ledger cannot cover, whatever the flag says.

    With `WITHDRAWAL_DEBITS_LEDGER` off the handler used to accept any amount
    above the minimum, so a 202 could promise a payout the account did not
    hold. This check reads the same ledger `debit_wallet` checks, and uses the
    same status mapping, so the refusal a user gets does not change when the
    flag is turned on. It only ever refuses more than the flag-on path does; it
    never writes. Fails closed when the ledger is not wired, because "cannot
    verify the balance" is not a reason to accept a withdrawal.
    """
    from core.app_state import app_state

    wallet_manager = getattr(app_state, "wallet_manager", None)
    if wallet_manager is None:
        logger.critical(
            "Withdrawal balance check has no wallet ledger wired — refusing withdrawal for user=%s.",
            user.sub,
        )
        raise HTTPException(status_code=503, detail="Withdrawal ledger is temporarily unavailable")

    if wallet_manager.get_wallet(user.sub) is None:
        raise HTTPException(status_code=404, detail="Withdrawal refused: Wallet not found")

    available = Decimal(str(wallet_manager.get_balance(user.sub)["subscription_balance"]))
    requested = Decimal(str(amount))
    if requested > available:
        logger.info(
            "Withdrawal refused before reaching the ledger: user=%s requested=%s available=%s",
            user.sub,
            requested,
            available,
        )
        raise HTTPException(
            status_code=402,
            detail=f"Withdrawal refused: Insufficient funds (available {available:.2f})",
        )


def _wallet_manager() -> Any:
    """The wired wallet ledger, or None. Never raises."""
    from core.app_state import app_state

    return getattr(app_state, "wallet_manager", None)


def _withdrawal_received_message(amount: float, reference: str, user: TokenPayload | None = None) -> str:
    """What the caller is told about a withdrawal request, stated as it actually is.

    No payout is sent by this endpoint (FIAT_PROVIDER is not configured), so the
    message must not say the money is on its way. It says what the ledger did:
    deducted when the ledger is on, not deducted when it is off.

    The decision is resolved per account rather than read from the raw flag,
    because the sentence has to match what the debit path actually did. Reading
    the flag here while `_debit_wallet_for_withdrawal` decided per account is how
    a receipt ends up saying "deducted" about a request that was not.
    """
    decided, _why = resolve_withdrawal_mode(_wallet_manager(), getattr(user, "sub", None))
    if decided:
        outcome = "The amount has been deducted from your wallet balance and is awaiting processing."
    else:
        outcome = "It is awaiting processing; no funds have been deducted from your wallet."
    return f"Withdrawal request for ${amount:.2f} received (reference {reference}). {outcome}"


def _debit_wallet_for_withdrawal(user: TokenPayload, amount: float, reference: str) -> None:
    """Record the withdrawal in the fiat ledger, or raise saying why not.

    Gated on `WITHDRAWAL_DEBITS_LEDGER`, default **false**, and that default is
    load-bearing rather than cautious. `api/billing.py::get_balance` promises
    "the authenticated user's wallet balance" and reads the BROKER account,
    falling back to the subscription manager — never this ledger. The ledger
    also carries no history: nothing wrote it before deposits started crediting
    it. With the flag on today, a user the UI says has funds is refused 402,
    which is an outage that looks like a money bug. Turn it on once balances are
    reconciled (BALANCE-SOURCE-SPLIT); ADR 0021 has the reasoning.

    Note the AML gate is consulted TWICE on this path, by
    `_screen_withdrawal_for_aml` above and again inside `debit_wallet`. That is
    defence in depth, not duplication: the first produces the precise 403 and
    honours HOPEFX_REQUIRE_AML_STRICT, the second cannot be bypassed by a future
    caller that forgets the first. Do not delete either.
    """
    wallet_manager = _wallet_manager()
    decided, why = resolve_withdrawal_mode(wallet_manager, user.sub)
    if not decided:
        logger.info("Withdrawal not debited against the ledger for user=%s: %s", user.sub, why)
        return
    if wallet_manager is None:
        logger.critical(
            "WITHDRAWAL_DEBITS_LEDGER is on but no wallet ledger is wired — refusing "
            "withdrawal for user=%s rather than letting it pass unrecorded.",
            user.sub,
        )
        raise HTTPException(status_code=503, detail="Withdrawal ledger is temporarily unavailable")

    ok, message, _txn = wallet_manager.debit_wallet(
        user_id=user.sub,
        # Decimal(str(x)), never Decimal(x): the ledger refuses anything that is
        # not a whole number of cents, and a float converted directly carries its
        # binary error into that check.
        amount=Decimal(str(amount)),
        transaction_type="withdrawal",
        reference=reference,
    )
    if not ok:
        status = _status_for_ledger_refusal(message)
        logger.warning("Withdrawal refused by the ledger for user=%s: %s (HTTP %d)", user.sub, message, status)
        raise HTTPException(status_code=status, detail=f"Withdrawal refused: {message}")


#: Roles that may initiate a withdrawal. Owner rule (D-04/D-06): withdrawals are
#: admin/superadmin initiated only. Matched exactly: no case folding, no prefix.
_WITHDRAWAL_OPERATOR_ROLES = frozenset({"admin", "superadmin"})


def _refuse_non_operator(user: Any) -> None:
    role = getattr(user, "role", None)
    if role not in _WITHDRAWAL_OPERATOR_ROLES:
        logger.warning(
            "Withdrawal refused: caller %s has role %r, not admin/superadmin", getattr(user, "sub", "?"), role
        )
        raise HTTPException(status_code=403, detail="Withdrawals are initiated by an administrator only")


def _audit_withdrawal_on_behalf(operator: Any, action: str, detail: Any = "") -> None:
    """Persist the audit record of an admin withdrawing for a user, or raise.

    The hash-chained superadmin audit table (`require_superadmin_audit`): a
    withdrawal whose justification is "the audit chain says who did it" must not
    run when the chain did not accept the row.
    """
    from api.superadmin._shared import require_superadmin_audit

    require_superadmin_audit(operator, action, detail)


def _require_withdrawal_operator(user: TokenPayload = Depends(require_kyc)) -> TokenPayload:
    """Route dependency: KYC as before, and the caller must be admin or superadmin."""
    _refuse_non_operator(user)
    return user


@router.post(
    "/withdraw",
    response_model=None,
    status_code=202,
    summary="Initiate a fiat withdrawal",
)
async def fiat_withdraw(
    req: FiatWithdrawRequest,
    user: TokenPayload = Depends(_require_withdrawal_operator),
    _rl: None = Depends(_withdraw_rate_limit),
) -> Any:
    """
    Initiate a fiat (USD) withdrawal to bank account or card.

    ADMIN/SUPERADMIN ONLY (owner rule D-04/D-06). An ordinary KYC-verified user
    is refused 403 before screening, the balance check or any debit; the check
    is repeated in the body so a direct call cannot skip the route dependency.

    Minimum withdrawal, KYC verification and AML screening are enforced
    server-side. Screening covers the single-transaction cap, the daily
    withdrawal count and volume, and sanctions/PEP status; a refusal is a 403
    carrying the gate's own reason. It reached this endpoint in 2026-09 — before
    that the gate was registered at startup and consulted by nothing
    (AML-UNREACHED).

    WARNING — NOT YET DISBURSED. With WITHDRAWAL_DEBITS_LEDGER off (the default),
    no withdrawal record is created and the returned reference is only in the
    response. With the flag on, a successful debit and its reference are written
    to the wallet ledger; AML's daily count and volume can then read those rows.
    Neither mode queues a payout. FIAT_PROVIDER is not configured, and the
    displayed balance still differs from the ledger (BALANCE-SOURCE-SPLIT).
    """
    _refuse_non_operator(user)
    min_withdrawal = float(os.getenv("FIAT_MIN_WITHDRAWAL_USD", "10.0"))
    if req.amount < min_withdrawal:
        raise HTTPException(
            status_code=422,
            detail=f"Minimum withdrawal is ${min_withdrawal:.2f}",
        )

    # WHOSE money: the named user when an admin withdraws on their behalf, else the
    # initiating admin. Every check below runs against that account.
    operator = user
    subject: Any = user
    if req.for_user_id is not None:
        subject = TokenPayload(sub=req.for_user_id, role="user")

    _screen_withdrawal_for_aml(subject, req.amount)
    _refuse_withdrawal_above_ledger_balance(subject, req.amount)

    reference = f"WDR-{uuid.uuid4().hex[:16].upper()}"
    if req.for_user_id is not None:
        # The audit record BEFORE the debit, and no debit without it.
        try:
            _audit_withdrawal_on_behalf(
                operator,
                "withdrawal_on_behalf",
                {
                    "for_user_id": req.for_user_id,
                    "amount_usd": req.amount,
                    "destination": req.destination,
                    "reference": reference,
                },
            )
        except Exception as exc:
            logger.error(
                "Withdrawal for user=%s by admin=%s REFUSED: its audit record was not persisted (%s)",
                req.for_user_id,
                getattr(operator, "sub", "?"),
                type(exc).__name__,
            )
            raise HTTPException(
                status_code=503,
                detail="Withdrawal refused: the audit record of who initiated it could not be written",
            ) from exc
    # Record it BEFORE reporting success. A reference returned to a caller for a
    # movement the ledger refused is a receipt for something that did not happen.
    _debit_wallet_for_withdrawal(subject, req.amount, reference)
    logger.info(
        "Fiat withdrawal request accepted (payout NOT QUEUED): amount=%.2f dest=%s ref=%s",
        req.amount,
        req.destination,
        reference,
    )
    # Resolved once, after the debit attempt, so the receipt describes this
    # request rather than the process's opinion of the flag.
    deducted, deducted_why = resolve_withdrawal_mode(_wallet_manager(), subject.sub)
    return {
        "status": "pending",
        "reference": reference,
        "for_user_id": req.for_user_id,
        "initiated_by": getattr(operator, "sub", None),
        "destination": req.destination,
        "amount_usd": req.amount,
        # No payout is sent by this endpoint, so no arrival time is promised. Whether the
        # balance was reduced is stated explicitly, so a client need not infer it.
        "balance_deducted": deducted,
        "balance_deducted_reason": deducted_why,
        "message": _withdrawal_received_message(req.amount, reference, subject),
    }
