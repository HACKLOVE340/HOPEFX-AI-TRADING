# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Monetization API Endpoints

REST API endpoints for monetization features including:
- Pricing and subscription management
- Payment processing
- Affiliate program
- Strategy marketplace
- Analytics
"""

import logging

from api.error_details import unavailable_read
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, EmailStr, Field

from api.auth import TokenPayload, get_current_user, require_role

logger = logging.getLogger(__name__)

from monetization import (
    BillingCycle,
    PartnerType,
    StrategyCategory,
    StrategyLicenseType,
    SubscriptionStatus,
    # Pricing
    SubscriptionTier,
    TimePeriod,
    WhiteLabelConfig,
    # Access codes
    access_code_generator,
    # Affiliate
    affiliate_manager,
    enterprise_manager,
    # License
    license_validator,
    pricing_manager,
    # Analytics
    revenue_analytics,
    strategy_marketplace,
    # Payment
    stripe_integration,
    # Subscription
    subscription_manager,
)

# Two different validators share the name `LicenseValidator` in this package:
#
#   monetization/license.py     — access codes, feature gating   (exported as
#                                 `license_validator`, imported above)
#   monetization/subscription.py — subscription *license keys*, tier
#                                 entitlements (not exported)
#
# The second one had no HTTP surface anywhere in the mounted app: its only
# endpoint lived in `create_subscription_router()`, which nothing calls. It is
# imported here under an unambiguous name so `POST /license/validate` below can
# reach it without shadowing the access-code validator.
from monetization.subscription import license_validator as subscription_license_validator

# Create router
router = APIRouter(prefix="/api/monetization", tags=["Monetization"])


# ==========================
# Request/Response Models
# ==========================


class PricingTierResponse(BaseModel):
    """Pricing tier response"""

    tier: str
    name: str
    monthly_price: float
    annual_price: float
    commission_rate: float
    features: dict[str, Any]


class SubscribeRequest(BaseModel):
    """Subscribe request.

    `user_id` is deliberately absent: the subscriber is always the authenticated
    caller. Accepting it from the body let anyone create or overwrite another
    account's subscription — `create_subscription` replaces
    `_user_subscriptions[user_id]` unconditionally, so a paying customer could be
    silently downgraded by a stranger.
    """

    tier: str = Field(..., description="Subscription tier")
    billing_cycle: str = Field(default="monthly", description="Billing cycle")


class SubscribeResponse(BaseModel):
    """Subscribe response"""

    subscription_id: str
    checkout_url: str | None = None
    status: str
    tier: str
    billing_cycle: str


class LicenseValidateRequest(BaseModel):
    """Validate a subscription license key.

    The key travels in the request body rather than the query string. The
    unmounted `create_subscription_router()` version took `?license_key=`,
    which writes the secret into access logs, proxy logs, `Referer` headers
    and browser history.
    """

    user_id: str | None = Field(
        default=None,
        description="Whose license to validate. Defaults to the authenticated caller.",
    )
    license_key: str | None = Field(
        default=None,
        description="Omit on the free tier — no key is required there.",
    )


class LicenseValidateResponse(BaseModel):
    """Result of validating a subscription license key."""

    valid: bool
    tier: str
    allows_live: bool
    allows_rl: bool
    reason: str


class ActivateCodeRequest(BaseModel):
    """Activate access code request.

    `user_id` is deliberately absent — a code is always redeemed onto the
    authenticated caller's account.
    """

    code: str = Field(..., description="Access code")


class ActivateCodeResponse(BaseModel):
    """Activate code response"""

    success: bool
    tier: str | None = None
    expires_at: str | None = None
    message: str


class AffiliateSignupRequest(BaseModel):
    """Affiliate signup request.

    `user_id` is deliberately absent — an affiliate account is always created for
    the authenticated caller.
    """

    payment_email: EmailStr | None = None
    custom_code: str | None = None


class AffiliateResponse(BaseModel):
    """Affiliate response"""

    affiliate_id: str
    code: str
    level: str
    commission_rate: float
    status: str


class ReferralRequest(BaseModel):
    """Create referral tracking request.

    `referred_user_id` is deliberately absent. The handler has always used
    `user.sub`; leaving the field declared implied it was honoured, which is the
    kind of trap that gets "fixed" back into a vulnerability later.
    """

    affiliate_code: str = Field(..., description="Affiliate referral code")


class StrategyListRequest(BaseModel):
    """List strategy in marketplace request.

    `creator_id` is deliberately absent — the lister is the authenticated caller.
    Accepting it let anyone publish a strategy under another creator's name, and
    creator identity is what routes revenue-split payouts.
    """

    name: str
    description: str
    category: str
    price: float
    license_type: str = "purchase"
    min_tier: str = "starter"
    tags: list[str] | None = None


class StrategyPurchaseRequest(BaseModel):
    """Purchase strategy request.

    `buyer_id` is deliberately absent — the buyer is the authenticated caller.
    Same IDOR class as the crypto-address one already fixed in api/payments.py.
    """

    strategy_id: str
    # Stripe customer ID — created server-side when absent; callers may
    # supply an existing ID to reuse a Stripe customer record.
    stripe_customer_id: str | None = None
    # Presentment currency (ISO 4217, e.g. "USD", "EUR", "NGN")
    currency: str = "USD"


class ReviewRequest(BaseModel):
    """Add review request.

    `user_id` is deliberately absent — reviews are attributed to the
    authenticated caller. Accepting it allowed reviews to be posted in another
    user's name on listings that drive purchases.
    """

    strategy_id: str = ""
    rating: int = Field(..., ge=1, le=5)
    title: str = ""
    content: str = ""


class PartnerSignupRequest(BaseModel):
    """Partner signup request"""

    company_name: str
    contact_email: EmailStr
    partner_type: str
    contact_name: str | None = None
    contact_phone: str | None = None


class WhiteLabelRequest(BaseModel):
    """Create white-label instance request"""

    partner_id: str
    name: str
    company_name: str
    logo_url: str
    primary_color: str
    secondary_color: str
    custom_domain: str | None = None
    support_email: str | None = None


# ==========================
# Ownership guards
# ==========================
#
# Every route in this module authenticates. Several then went on to act on an
# identity taken from the request body or the path instead of the token, which
# authenticates the caller and authorises nobody. The helpers below are the
# authorisation half.
#
# They raise 404 rather than 403 on a mismatch so the routes cannot be used to
# enumerate which affiliate or creator ids exist.

_OPERATOR_ROLES = frozenset({"admin", "superadmin"})


def _is_operator(user: TokenPayload) -> bool:
    """True when the caller holds a staff role and may act across accounts."""
    return user.role in _OPERATOR_ROLES


def _assert_self_or_operator(target_user_id: str, user: TokenPayload) -> None:
    """Allow access only to the caller's own records, unless they are staff."""
    if _is_operator(user) or target_user_id == user.sub:
        return
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


def _assert_affiliate_owner(affiliate_id: str, user: TokenPayload) -> None:
    """Reject actions on an affiliate account the caller does not own.

    Commission balances, payout destinations and withdrawals all key off
    `affiliate_id`, which is guessable and was previously accepted from the path
    with no ownership check at all.
    """
    if _is_operator(user):
        return
    affiliate = affiliate_manager.get_affiliate(affiliate_id)
    if affiliate is None or getattr(affiliate, "user_id", None) != user.sub:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Affiliate account not found")


# ==========================
# Pricing Endpoints
# ==========================


@router.get("/pricing", response_model=list[PricingTierResponse])
async def get_pricing(user: TokenPayload = Depends(get_current_user)) -> Any:
    """
    Get all pricing tiers.

    Returns pricing information for all subscription tiers including
    monthly/annual prices, commission rates, and features.
    """
    tiers = pricing_manager.get_all_tiers()
    return [
        PricingTierResponse(
            tier=t.tier.value,
            name=t.name,
            monthly_price=float(t.monthly_price),
            annual_price=float(t.get_annual_price()),
            commission_rate=float(t.commission_rate),
            features=t.to_dict()["features"],
        )
        for t in tiers
    ]


@router.get("/pricing/{tier}")
async def get_tier_pricing(tier: str, user: TokenPayload = Depends(get_current_user)) -> Any:
    """
    Get pricing for a specific tier.
    """
    try:
        tier_enum = SubscriptionTier(tier.lower())
        pricing_tier = pricing_manager.get_tier(tier_enum)
        if not pricing_tier:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Tier '{tier}' not found",
            )
        return pricing_tier.to_dict()
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid tier: {tier}",
        ) from None


# ==========================
# Subscription Endpoints
# ==========================


@router.post("/subscribe", response_model=SubscribeResponse)
async def subscribe(request: SubscribeRequest, user: TokenPayload = Depends(get_current_user)) -> Any:
    """
    Subscribe to a plan.

    Creates a subscription and returns checkout URL for payment.
    """
    try:
        tier = SubscriptionTier(request.tier.lower())
        billing_cycle = BillingCycle(request.billing_cycle.lower())
    except ValueError as e:
        logger.warning("subscribe validation error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid tier or billing cycle",
        ) from None

    # Free tier - no payment needed
    if tier == SubscriptionTier.FREE:
        subscription = subscription_manager.create_subscription(
            user_id=user.sub,
            tier=tier,
            duration_days=365,  # 1 year free trial
            auto_renew=False,
        )
        subscription.status = SubscriptionStatus.ACTIVE

        return SubscribeResponse(
            subscription_id=subscription.subscription_id,
            checkout_url=None,
            status="active",
            tier=tier.value,
            billing_cycle=billing_cycle.value,
        )

    # Create Stripe customer. Prefer the email claim on the token — the synthetic
    # "{user_id}@hopefx.ai" address is a placeholder that reaches nobody.
    customer = stripe_integration.create_customer(
        user_id=user.sub,
        email=user.email or f"{user.sub}@hopefx.ai",
    )

    # Create checkout session
    checkout = stripe_integration.create_checkout_session(
        customer_id=customer.customer_id,
        tier=tier,
        billing_cycle=billing_cycle,
    )

    # Create pending subscription
    duration_days = 365 if billing_cycle == BillingCycle.ANNUAL else 30
    subscription = subscription_manager.create_subscription(
        user_id=user.sub,
        tier=tier,
        duration_days=duration_days,
        auto_renew=True,
    )

    return SubscribeResponse(
        subscription_id=subscription.subscription_id,
        checkout_url=checkout.get("url"),
        status="pending",
        tier=tier.value,
        billing_cycle=billing_cycle.value,
    )


@router.get("/subscription/{user_id}/limits")
async def get_user_limits(user_id: str, user: TokenPayload = Depends(get_current_user)) -> Any:
    """
    Get usage limits for a user based on their subscription.
    """
    _assert_self_or_operator(user_id, user)
    limits = subscription_manager.get_user_limits(user_id)
    return limits


@router.get("/subscription/{user_id}")
async def get_subscription(user_id: str, user: TokenPayload = Depends(get_current_user)) -> Any:
    """
    Get user's current subscription.
    """
    _assert_self_or_operator(user_id, user)
    subscription = subscription_manager.get_user_subscription(user_id)
    if not subscription:
        return {
            "has_subscription": False,
            "tier": "free",
            "message": "No active subscription",
        }

    return {"has_subscription": True, **subscription.to_dict()}


@router.post("/subscription/{subscription_id}/cancel")
async def cancel_subscription(subscription_id: str, user: TokenPayload = Depends(get_current_user)) -> Any:
    """
    Cancel a subscription.

    Only the subscriber (or staff) may cancel. Without this check any
    authenticated caller could cancel another customer's paid subscription.
    """
    existing = subscription_manager.get_subscription(subscription_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Subscription not found",
        )
    _assert_self_or_operator(existing.user_id, user)

    success = subscription_manager.cancel_subscription(subscription_id)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Subscription not found",
        )

    return {"success": True, "message": "Subscription cancelled"}


# ==========================
# License Endpoints
# ==========================


@router.post("/license/validate", response_model=LicenseValidateResponse)
async def validate_license(
    request: LicenseValidateRequest,
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """
    Validate a subscription license key and report what it entitles.

    Free tier needs no key and is always `valid` with live trading and the RL
    agent off. Paid tiers require a key matching the active subscription; a
    missing or wrong key comes back `valid: false` with the reason, not an
    error status, so a client can tell "no licence" from "call failed".

    This is an entitlement *report*, not a gate. Nothing here grants access:
    live trading is gated in-process by `require_plan` and the risk manager's
    pre-trade checks, and this endpoint deliberately does not touch either.
    """
    target_user_id = request.user_id or user.sub
    _assert_self_or_operator(target_user_id, user)

    result = subscription_license_validator.validate(
        user_id=target_user_id,
        license_key=request.license_key,
    )
    return LicenseValidateResponse(**result.to_dict())


# ==========================
# Access Code Endpoints
# ==========================


@router.post("/activate-code", response_model=ActivateCodeResponse)
async def activate_code(request: ActivateCodeRequest, user: TokenPayload = Depends(get_current_user)) -> Any:
    """
    Activate an access code for a user.
    """
    result, message = license_validator.validate_access_code(request.code)

    if result.value != "valid":
        return ActivateCodeResponse(success=False, message=message)

    access_code = access_code_generator.get_code(request.code)
    if not access_code:
        return ActivateCodeResponse(success=False, message="Code not found")

    # Create subscription from code — always for the authenticated caller.
    subscription = subscription_manager.create_subscription(
        user_id=user.sub,
        tier=access_code.tier,
        duration_days=access_code.duration_days,
        access_code=request.code,
    )
    subscription.status = SubscriptionStatus.ACTIVE

    # Mark code as used
    access_code_generator.activate_code(
        request.code,
        user.sub,
        subscription.subscription_id,
    )

    return ActivateCodeResponse(
        success=True,
        tier=access_code.tier.value,
        expires_at=subscription.end_date.isoformat(),
        message="Code activated successfully",
    )


@router.get("/validate-code/{code}")
async def validate_code(code: str, user: TokenPayload = Depends(get_current_user)) -> Any:
    """
    Validate an access code without activating it.
    """
    result, message = license_validator.validate_access_code(code)

    access_code = access_code_generator.get_code(code)
    tier = access_code.tier.value if access_code else None

    return {"valid": result.value == "valid", "tier": tier, "message": message}


# ==========================
# Affiliate Endpoints
# ==========================


@router.post("/affiliate/signup", response_model=AffiliateResponse)
async def affiliate_signup(request: AffiliateSignupRequest, user: TokenPayload = Depends(get_current_user)) -> Any:
    """
    Sign up for the affiliate program.
    """
    payment_details = {}
    if request.payment_email:
        payment_details["email"] = request.payment_email

    affiliate = affiliate_manager.create_affiliate(
        user_id=user.sub,
        payment_details=payment_details,
        custom_code=request.custom_code,
    )

    return AffiliateResponse(
        affiliate_id=affiliate.affiliate_id,
        code=affiliate.code,
        level=affiliate.level.value,
        commission_rate=float(affiliate.get_commission_rate()),
        status=affiliate.status.value,
    )


@router.get("/affiliate/leaderboard")
async def get_affiliate_leaderboard(
    limit: int = Query(10, ge=1, le=100),
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """
    Get affiliate leaderboard.
    """
    return affiliate_manager.get_leaderboard(limit)


@router.get("/affiliate/{affiliate_id}/referrals")
async def get_affiliate_referrals(
    affiliate_id: str,
    status: str | None = None,
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """
    Get all referrals for an affiliate.
    """
    _assert_affiliate_owner(affiliate_id, user)

    from monetization import ReferralStatus

    status_enum = None
    if status:
        try:
            status_enum = ReferralStatus(status)
        except ValueError:
            logger.warning(
                "get_affiliate_referrals: unrecognised status value %r — returning all referrals",
                status,
            )

    referrals = affiliate_manager.get_affiliate_referrals(
        affiliate_id,
        status=status_enum,
    )

    return {"total": len(referrals), "referrals": [r.to_dict() for r in referrals]}


@router.get("/affiliate/{user_id}")
async def get_affiliate(user_id: str, user: TokenPayload = Depends(get_current_user)) -> Any:
    """
    Get affiliate account for a user, including metrics and monthly breakdown.

    Self-or-staff only: the response carries the payout email and full commission
    figures, which no other customer should be able to read.
    """
    _assert_self_or_operator(user_id, user)
    affiliate = affiliate_manager.get_user_affiliate(user_id)
    if not affiliate:
        return {"has_affiliate_account": False}

    metrics = affiliate_manager.get_affiliate_metrics(affiliate.affiliate_id)

    # Monthly breakdown for the chart (last 12 months)
    #
    # The `except` used to be silent, so a failed breakdown query and a genuine "no commissions this
    # year" both render as an empty chart. The page keeps working (this is a breakdown of a total the
    # payload already carries, not the total itself), so the fix is the label rather than a refusal —
    # the standing rule that a best-effort slice of a page is not worth a 503, provided the page can
    # tell its reader which half it lost.
    monthly_breakdown_error: str | None = None
    try:
        monthly_breakdown = affiliate_manager.get_monthly_breakdown(affiliate.affiliate_id, months=12)
    except Exception as exc:
        logger.error("affiliate monthly breakdown unreadable for %s: %s", affiliate.affiliate_id, exc, exc_info=True)
        monthly_breakdown = []
        monthly_breakdown_error = type(exc).__name__

    # Build affiliate dict and inject payout_email from payment_details
    aff_dict = affiliate.to_dict()
    aff_dict.setdefault(
        "payout_email", affiliate.payment_details.get("payout_email") or affiliate.payment_details.get("email")
    )

    # `metrics` is None when the manager has no row for this affiliate — and the caller used to be
    # handed `0` for every field in it, including `pending_commissions`, which is money the affiliate
    # is owed. "You are owed nothing" is not the same statement as "the commissions ledger could not
    # be read", and it is not a statement this route is entitled to make. The numbers are therefore
    # returned as null with `metrics_available: false` beside them; `monthly_breakdown_error` does
    # the same for the chart.
    return {
        "has_affiliate_account": True,
        "affiliate": aff_dict,
        "metrics": (
            None
            if metrics is None
            else {
                "total_referrals": int(metrics.total_referrals or 0),
                "converted_referrals": int(metrics.converted_referrals or 0),
                "total_revenue": float(metrics.total_revenue or 0),
                "total_commissions": float(metrics.total_commissions or 0),
                "pending_commissions": float(metrics.pending_commissions or 0),
                "conversion_rate": float(metrics.conversion_rate or 0),
                "monthly_breakdown": monthly_breakdown,
            }
        ),
        # The two flags a caller has to read before treating any of the above as a number.
        # `metrics_available: false` means "the commissions ledger has no row for this affiliate",
        # which is *not* "you are owed 0.00"; the withdrawal button in
        # `frontend/src/pages/Affiliate.tsx` currently does `metrics?.pending_commissions ?? 0`, so a
        # null metrics object still renders zero there — that fallback is the frontend's own claim and
        # is filed as a finding rather than quietly relied on here.
        "metrics_available": metrics is not None,
        "monthly_breakdown_error": monthly_breakdown_error,
    }


@router.post("/affiliate/referral")
async def create_referral(request: ReferralRequest, user: TokenPayload = Depends(get_current_user)) -> Any:
    """
    Create referral tracking for a referred user.
    """
    # The referred user is ALWAYS the authenticated caller — never an arbitrary
    # user_id from the request body. Trusting the body let a caller pre-register
    # referrals for users they don't control and hijack organic signups.
    referral = affiliate_manager.create_referral(
        affiliate_code=request.affiliate_code,
        referred_user_id=user.sub,
    )

    if not referral:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid affiliate code or user already referred",
        )

    return {
        "success": True,
        "referral_id": referral.referral_id,
        "expires_at": referral.expires_at.isoformat(),
    }


# ==========================
# Marketplace Endpoints
# ==========================


@router.post("/marketplace/list")
async def list_strategy(request: StrategyListRequest, user: TokenPayload = Depends(get_current_user)) -> Any:
    """
    List a new strategy in the marketplace.
    """
    try:
        category = StrategyCategory(request.category.lower())
        license_type = StrategyLicenseType(request.license_type.lower())
        min_tier = SubscriptionTier(request.min_tier.lower())
    except ValueError as e:
        logger.warning("list_strategy validation error: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid category, license type, or tier",
        ) from None

    strategy = strategy_marketplace.list_strategy(
        creator_id=user.sub,
        name=request.name,
        description=request.description,
        category=category,
        price=Decimal(str(request.price)),
        tags=request.tags,
    )
    # Attach license_type and min_tier to the returned listing if it supports them
    if hasattr(strategy, "license_type"):
        strategy.license_type = license_type
    if hasattr(strategy, "min_tier"):
        strategy.min_tier = min_tier

    return {
        "success": True,
        "strategy_id": strategy.strategy_id,  # type: ignore[union-attr]
        "status": strategy.status.value,  # type: ignore[union-attr]
        "message": "Strategy listed. Submit for review to publish.",
    }


@router.get("/marketplace/strategies")
async def search_strategies(
    query: str | None = None,
    category: str | None = None,
    min_price: float | None = None,
    max_price: float | None = None,
    min_rating: float | None = None,
    sort_by: str = Query("popular", pattern="^(popular|rating|newest|price_low|price_high)$"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """
    Search strategies in the marketplace.
    """
    category_enum = None
    if category:
        try:
            category_enum = StrategyCategory(category.lower())
        except ValueError:
            logger.warning(
                "search_strategies: unrecognised category value %r — returning all categories",
                category,
            )

    strategies = strategy_marketplace.search_strategies(
        query=query,
        category=category_enum,
        min_price=Decimal(str(min_price)) if min_price else None,
        max_price=Decimal(str(max_price)) if max_price else None,
        min_rating=min_rating,
        sort_by=sort_by,
        limit=limit,
        offset=offset,
    )

    return {"total": len(strategies), "strategies": [s.to_dict() for s in strategies]}


@router.get("/marketplace/strategies/{strategy_id}")
async def get_strategy(strategy_id: str, user: TokenPayload = Depends(get_current_user)) -> Any:
    """
    Get strategy details.
    """
    strategy = strategy_marketplace.get_strategy(strategy_id)
    if not strategy:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Strategy not found",
        )

    reviews = strategy_marketplace.get_strategy_reviews(strategy_id, limit=5)

    return {"strategy": strategy.to_dict(), "reviews": [r.to_dict() for r in reviews]}


@router.post("/marketplace/purchase")
async def purchase_strategy(request: StrategyPurchaseRequest, user: TokenPayload = Depends(get_current_user)) -> Any:
    """
    Initiate a strategy purchase via Stripe PaymentIntent.

    Flow:
    1. Validate the strategy exists and is available.
    2. Create a pending purchase record.
    3. Create a Stripe PaymentIntent for the strategy price.
    4. Return the client_secret so the frontend can confirm payment.
    5. On payment success, Stripe fires a webhook → /monetization/webhook
       which calls complete_purchase() to activate the license.
    """
    # 1. Validate strategy
    strategy = strategy_marketplace.get_strategy(request.strategy_id)
    if not strategy:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Strategy not found.",
        )

    # Determine price — _StrategyListing uses .price; StrategyListing uses .price_monthly
    #
    # `or` is wrong here: a genuinely free listing has price 0.0, which is
    # falsy, so it fell through to price_monthly (None) and was rejected as
    # "Strategy has no valid price configured." Read the attributes explicitly.
    price = getattr(strategy, "price", None)
    if price is None:
        price = getattr(strategy, "price_monthly", None)
    if price is None or float(price) < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Strategy has no valid price configured.",
        )

    # ── Free listings never touch the payment provider ────────────────────────
    #
    # The marketplace ships free strategies (Golden Cross Trend is priced 0.0)
    # and the UI renders them correctly — a green "Free" badge and an "Add to my
    # strategies" button. That button then called this endpoint, which had only
    # a paid path: a zero price failed the check above and the user was told
    # "Strategy has no valid price configured", as if the listing were broken
    # rather than free. There was no way to acquire a free strategy at all.
    if float(price) == 0:
        free_purchase = strategy_marketplace.purchase_strategy(
            buyer_id=user.sub,
            strategy_id=request.strategy_id,
        )
        if not free_purchase:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unable to add strategy. It may be unavailable or already in your library.",
            )
        # Before the success body, not after: this is the only record the user's
        # subscription list will ever have, and the in-process registry alone loses it
        # on the next restart. A refusal here is safe precisely because nothing was paid.
        _record_marketplace_purchase(
            user.sub,
            _marketplace_purchase_record(free_purchase, strategy=strategy),
            what="the free strategy addition",
        )
        logger.info("Free strategy %s added for user %s", request.strategy_id, user.sub)
        return {
            "success": True,
            "purchase_id": free_purchase.purchase_id,
            "payment_intent_id": None,
            "client_secret": None,
            "amount": 0.0,
            "currency": request.currency.upper(),
            "status": "succeeded",
            "free": True,
        }

    # 2. Create pending purchase record
    purchase = strategy_marketplace.purchase_strategy(
        # Use the AUTHENTICATED user, never a body-supplied buyer_id — the same
        # IDOR already fixed in api/payments.py::generate_deposit_address.
        buyer_id=user.sub,
        strategy_id=request.strategy_id,
    )
    if not purchase:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unable to initiate purchase. Strategy may be unavailable or already owned.",
        )

    # 3. Create Stripe PaymentIntent — do NOT auto-complete; wait for webhook
    try:
        payment_intent = stripe_integration.create_payment_intent(
            customer_id=request.stripe_customer_id,
            amount=Decimal(str(price)),
            currency=request.currency.lower(),
            metadata={
                "purchase_id": purchase.purchase_id,
                "buyer_id": user.sub,
                "strategy_id": request.strategy_id,
            },
        )
    except RuntimeError as exc:
        # Stripe is not configured on this deployment — no SDK, or no
        # STRIPE_SECRET_KEY. Distinguished from a provider outage because the
        # advice differs completely: "Please try again" is false here, and
        # retrying a missing API key will never succeed. Every attempt to buy a
        # paid strategy hit this and told the user to try again.
        logger.error("Payments unavailable for purchase %s: %s", purchase.purchase_id, exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Payments are not configured on this deployment. Contact support — retrying will not help.",
        ) from exc
    except Exception as exc:
        logger.error("Stripe PaymentIntent creation failed for purchase %s: %s", purchase.purchase_id, exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Payment provider error. Please try again.",
        ) from exc

    return {
        "success": True,
        "purchase_id": purchase.purchase_id,
        "payment_intent_id": payment_intent.intent_id,
        "client_secret": payment_intent.client_secret,
        "amount": float(price),
        "currency": request.currency.upper(),
        "status": "requires_payment_method",
    }


@router.post("/marketplace/review")
async def add_review(request: ReviewRequest, user: TokenPayload = Depends(get_current_user)) -> Any:
    """
    Add a review for a purchased strategy.
    """
    review = strategy_marketplace.add_review(
        user_id=user.sub,
        strategy_id=request.strategy_id,
        rating=request.rating,
        title=request.title,
        content=request.content,
    )

    if not review:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unable to add review. Strategy may not exist.",
        )

    return {"success": True, "review": review.to_dict()}


@router.post("/marketplace/strategies/{strategy_id}/reviews")
async def add_review_by_strategy(
    strategy_id: str,
    request: ReviewRequest,
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """Add a review for a strategy — alias matching frontend URL pattern."""
    review = strategy_marketplace.add_review(
        user_id=user.sub,
        strategy_id=strategy_id,
        rating=request.rating,
        title=request.title,
        content=request.content,
    )
    if not review:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unable to add review. Strategy may not exist.",
        )
    return {"success": True, "review": review.to_dict()}


@router.get("/marketplace/strategies/{strategy_id}/reviews")
async def get_strategy_reviews(
    strategy_id: str,
    limit: int = Query(20, ge=1, le=100),
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """Get reviews for a specific strategy."""
    reviews = strategy_marketplace.get_strategy_reviews(strategy_id, limit=limit)
    return {"reviews": [r.to_dict() for r in reviews], "total": len(reviews)}


@router.get("/marketplace/featured")
async def get_featured_strategies(
    limit: int = Query(10, ge=1, le=50),
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """
    Get featured strategies.
    """
    strategies = strategy_marketplace.get_featured_strategies(limit)
    return {"strategies": [s.to_dict() for s in strategies]}


@router.get("/marketplace/stats")
async def get_marketplace_stats(user: TokenPayload = Depends(get_current_user)) -> Any:
    """
    Get marketplace statistics.
    """
    return strategy_marketplace.get_marketplace_stats()


def _marketplace_purchase_record(purchase: Any, *, strategy: Any) -> dict[str, Any]:
    """The shape stored under `marketplace:purchases:{user_id}`.

    `strategy_id` is the key both readers need — the page marks a listing "Subscribed"
    from it and the cancel route filters the list on it — so it is written here rather
    than left to each call site. `amount` is a *string*: it is a `Decimal` in the
    registry, and a float here would silently round a price the user reconciles against.
    `recorded_at` is what makes it a history the page can order instead of a bag.
    """
    return {
        "purchase_id": purchase.purchase_id,
        "strategy_id": purchase.strategy_id,
        "strategy_name": getattr(strategy, "name", "") or "",
        "amount": str(purchase.amount),
        "status": purchase.status,
        "license_key": purchase.license_key,
        "platform_fee": str(purchase.platform_fee),
        "creator_payout": str(purchase.creator_payout),
        "recorded_at": datetime.now(UTC).isoformat(),
    }


def _record_marketplace_purchase(user_sub: str, record: dict[str, Any], *, what: str) -> None:
    """Append one purchase to the list the subscriptions page reads — or refuse.

    The purchases list *is* the user's entitlement record: `StrategyMarketplace._purchases`
    is per-process, so a restart loses it and a second worker never had it, and
    `check_access(user_id, strategy_id)` answers only "may this user trade this strategy",
    which cannot enumerate a history. Writing here is what makes `GET
    /marketplace/subscriptions` a fact rather than a guess.

    `db_set_or_refuse` rather than `db_set`: a purchase that was not stored has not
    happened, and a success body over a lost write is the failure mode this repository
    calls a lie. The free path can afford to 503 because no money has moved; the webhook
    path can too, because a non-2xx is what makes Stripe retry the event.
    """
    from api.db_store import db_get, db_set_or_refuse

    key = f"marketplace:purchases:{user_sub}"
    existing = db_get(key) or []
    if not isinstance(existing, list):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error": "subscription_store_unreadable",
                "note": (
                    "The subscription list is not readable, so this purchase could not be "
                    "recorded against your account. Do not retry — the record needs an operator."
                ),
            },
        )
    if any(isinstance(p, dict) and p.get("purchase_id") == record["purchase_id"] for p in existing):
        return  # already recorded: a retried webhook must not duplicate the row
    db_set_or_refuse(key, [*existing, record], what=what, changed_by=user_sub)


@router.get("/marketplace/subscriptions", summary="User's marketplace subscriptions")
async def get_marketplace_subscriptions(user: TokenPayload = Depends(get_current_user)) -> Any:
    """
    Return the calling user's active marketplace strategy subscriptions.
    """
    try:
        # `from database.simple_store import db_get  # type: ignore[import-not-found]` — there is
        # no such module. The ImportError was caught by the `except Exception` below and answered as
        # an empty subscription list, so this route has never once returned a subscription and the
        # ignore comment is why nobody noticed: the checker had already found the dead import.
        from api.db_store import db_get

        purchases = db_get(f"marketplace:purchases:{user.sub}") or []
        return {"subscriptions": purchases if isinstance(purchases, list) else []}
    except Exception as exc:
        logger.exception("Failed to load marketplace subscriptions for user %s", user.sub)
        raise unavailable_read("the marketplace subscriptions", exc, control="get_marketplace_subscriptions") from exc


@router.delete(
    "/marketplace/subscriptions/{strategy_id}",
    summary="Cancel a marketplace strategy subscription",
    status_code=200,
)
async def cancel_marketplace_subscription(
    strategy_id: str,
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """
    Cancel the calling user's subscription to a marketplace strategy.
    Removes the purchase record from the user's subscription list.
    """
    try:
        # Same dead import as the reader above, and a worse outcome: here it surfaced as
        # `500 "Failed to cancel subscription"`, which sends the user to support about a record that
        # is fine and a code path that is not. `db_set_or_refuse` is the money-path rule this
        # repository already applies to every other durable record: a cancellation that was not
        # stored has not happened, because the subscription keeps renewing.
        from api.db_store import db_get, db_set_or_refuse

        purchases: list = db_get(f"marketplace:purchases:{user.sub}") or []
        if not isinstance(purchases, list):
            raise HTTPException(
                status_code=503,
                detail={
                    "error": "subscription_store_unreadable",
                    "note": "The subscription list is not readable, so nothing was cancelled. Do not retry — the record needs an operator.",
                },
            )
        updated = [p for p in purchases if p.get("strategy_id") != strategy_id]
        if len(updated) == len(purchases):
            raise HTTPException(
                status_code=404,
                detail={
                    "error": "subscription_not_recorded",
                    "strategy_id": strategy_id,
                    "note": (
                        "There is no subscription record for this strategy under your account, so "
                        "there was nothing to cancel. If you were billed for it, the purchase was "
                        "never recorded against your account — that is a platform fault, not yours."
                    ),
                },
            )
        db_set_or_refuse(
            f"marketplace:purchases:{user.sub}",
            updated,
            what="the marketplace subscription cancellation",
            changed_by=user.sub,
        )
        return {"cancelled": True, "strategy_id": strategy_id}
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to cancel marketplace subscription for user %s: %s", user.sub, exc)
        raise HTTPException(status_code=500, detail="Failed to cancel subscription") from exc


# ==========================
# Analytics Endpoints
# ==========================


@router.get("/analytics/dashboard")
async def get_analytics_dashboard(user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """
    Get revenue analytics dashboard data. Admin only.
    """
    return revenue_analytics.get_dashboard_data()


@router.get("/analytics/report")
async def get_analytics_report(
    period: str = Query("monthly", pattern="^(daily|weekly|monthly|quarterly|yearly)$"),
    include_projections: bool = True,
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """
    Generate comprehensive revenue report. Admin only.
    """
    try:
        time_period = TimePeriod(period)
    except ValueError:
        time_period = TimePeriod.MONTHLY

    return revenue_analytics.generate_report(
        period=time_period,
        include_projections=include_projections,
    )


@router.get("/analytics/revenue")
async def get_revenue_breakdown(user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """
    Get revenue breakdown by source and tier. Admin only.
    """
    return {
        "by_source": {k: float(v) for k, v in revenue_analytics.get_revenue_by_source().items()},
        "by_tier": {k: float(v) for k, v in revenue_analytics.get_revenue_by_tier().items()},
    }


@router.get("/analytics/growth")
async def get_growth_metrics(user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """
    Get growth metrics (MRR, ARR, churn, LTV, etc). Admin only.
    """
    metrics = revenue_analytics.get_growth_metrics()
    return {
        "mrr": float(metrics.mrr),
        "arr": float(metrics.arr),
        "mrr_growth_rate": metrics.mrr_growth_rate,
        "churn_rate": metrics.churn_rate,
        "ltv": float(metrics.ltv),
        "cac": float(metrics.cac),
        "ltv_cac_ratio": metrics.ltv_cac_ratio,
        "net_revenue_retention": metrics.net_revenue_retention,
    }


# ==========================
# Enterprise/Partner Endpoints
# ==========================


@router.post("/partner/signup")
async def partner_signup(request: PartnerSignupRequest, user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """
    Register a new partner. Admin only.
    """
    try:
        partner_type = PartnerType(request.partner_type.lower())
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid partner type: {request.partner_type}",
        ) from None

    partner = enterprise_manager.register_partner(
        company_name=request.company_name,
        contact_email=request.contact_email,
        partner_type=partner_type,
        contact_name=request.contact_name,
        contact_phone=request.contact_phone,
    )

    return {
        "success": True,
        "partner_id": partner.partner_id,
        "status": partner.status.value,
        "message": "Application submitted. We'll contact you shortly.",
    }


@router.get("/partner/{partner_id}")
async def get_partner(partner_id: str, user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """
    Get partner details. Admin only.
    """
    partner = enterprise_manager.get_partner(partner_id)
    if not partner:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Partner not found",
        )

    return partner.to_dict()


@router.post("/white-label/create")
async def create_white_label(request: WhiteLabelRequest, user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """
    Create a white-label instance for a partner. Admin only.
    """
    config = WhiteLabelConfig(
        company_name=request.company_name,
        logo_url=request.logo_url,
        primary_color=request.primary_color,
        secondary_color=request.secondary_color,
        custom_domain=request.custom_domain,
        support_email=request.support_email,
    )

    instance = enterprise_manager.create_white_label_instance(
        partner_id=request.partner_id,
        name=request.name,
        config=config,
    )

    if not instance:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid partner or not authorized for white-label",
        )

    return {
        "success": True,
        "instance_id": instance.instance_id,
        "subdomain": instance.subdomain,
        "api_endpoint": instance.api_endpoint,
        "status": instance.status.value,
    }


@router.get("/enterprise/stats")
async def get_enterprise_stats(user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """
    Get enterprise program statistics. Admin only.
    """
    return enterprise_manager.get_enterprise_stats()


# ==========================
# Webhook Endpoints
# ==========================


@router.post("/webhook/stripe")
async def stripe_webhook(request: Request) -> Any:
    """
    Handle Stripe webhooks with signature verification.

    Reads the raw request body and verifies the Stripe-Signature header
    using stripe.Webhook.construct_event() before processing any event.
    Requests without a valid signature are rejected with HTTP 400.
    """
    raw_body = await request.body()
    sig_header = request.headers.get("stripe-signature", "")

    if not sig_header:
        logger.warning("stripe_webhook: missing Stripe-Signature header — rejecting")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing Stripe-Signature header",
        )

    if not stripe_integration.verify_webhook_signature(raw_body, sig_header):
        logger.warning("stripe_webhook: signature verification failed — rejecting")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Webhook signature verification failed",
        )

    import json as _json

    try:
        payload = _json.loads(raw_body)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON body",
        ) from exc

    event_type = payload.get("type", "")
    event_data = payload.get("data", {}).get("object", {})

    # Durable replay guard (T0-07, owner decision 2026-11-27). Without it a
    # replayed checkout.session.completed re-extended end_date on every delivery.
    # An event whose processing cannot be recorded is not processed: 503, and
    # Stripe redelivers it later.
    event_id = payload.get("id")
    if not event_id:
        return _apply_stripe_event(event_type, event_data)

    from monetization.durable_state import (
        ClaimOutcome,
        WebhookLedgerUnavailable,
        claim_stripe_event,
        complete_stripe_event,
        release_stripe_event,
    )

    try:
        outcome, token = claim_stripe_event(str(event_id), event_type, consumer="monetization_webhook")
    except WebhookLedgerUnavailable as exc:
        logger.error("stripe_webhook: processed-event record unavailable (%s); asking for redelivery", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Webhook record temporarily unavailable; please redeliver this event",
        ) from None
    if outcome is ClaimOutcome.DUPLICATE:
        logger.info("stripe_webhook: duplicate event_id=%s skipped", event_id)
        return {"received": True, "event_type": event_type, "result": {"status": "duplicate"}}
    if outcome is ClaimOutcome.IN_PROGRESS:
        # Not 2xx: if the worker holding the lease died, Stripe's redelivery must reach
        # us after the lease expires instead of being told the event is handled.
        logger.info("stripe_webhook: event_id=%s is being processed elsewhere; asking for redelivery", event_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Event is being processed; please redeliver it",
        )

    try:
        result = _apply_stripe_event(event_type, event_data)
    except Exception:
        # Release the claim so Stripe's retry is processed, not skipped as a duplicate.
        release_stripe_event(str(event_id), consumer="monetization_webhook", token=token)
        raise
    complete_stripe_event(str(event_id), consumer="monetization_webhook", token=token)
    return result


def _apply_stripe_event(event_type: str, event_data: dict) -> Any:
    """Apply one verified, newly claimed Stripe event (T0-07)."""
    # Activate marketplace purchase when payment is confirmed
    if event_type == "payment_intent.succeeded":
        metadata = event_data.get("metadata", {})
        purchase_id = metadata.get("purchase_id")
        if purchase_id:
            activated = strategy_marketplace.complete_purchase(purchase_id)
            if activated:
                # The paid half of the same record. Reaching the registry's own purchase
                # object (rather than trusting webhook metadata for the amount) is what
                # keeps the stored amount equal to the amount the platform charged.
                completed = strategy_marketplace.get_purchase(purchase_id)
                if completed is not None:
                    listing = strategy_marketplace.get_strategy(completed.strategy_id)
                    _record_marketplace_purchase(
                        completed.buyer_id,
                        _marketplace_purchase_record(completed, strategy=listing),
                        what="the marketplace purchase",
                    )
                logger.info(
                    "Strategy license activated for purchase %s via Stripe webhook",
                    purchase_id,
                )
            else:
                logger.warning(
                    "complete_purchase(%s) returned False — purchase may not exist",
                    purchase_id,
                )

    result = stripe_integration.handle_webhook(event_type, event_data)

    return {"received": True, "event_type": event_type, "result": result}


# ==========================
# Strategy Submission & Audit
# ==========================

from monetization.marketplace_submission import submission_manager
from monetization.revenue_split import TransactionType, revenue_engine


class SubmitStrategyRequest(BaseModel):
    """Submit a strategy for marketplace review.

    `creator_id` is deliberately absent — the submitter is the authenticated
    caller, and creator identity is what later routes payout revenue.
    """

    name: str = Field(..., min_length=3, max_length=100)
    description: str = Field(..., min_length=100)
    strategy_code: str = Field(..., min_length=10)
    backtest_results: dict[str, Any]
    price_monthly: float = Field(0.0, ge=0)
    price_yearly: float = Field(0.0, ge=0)
    category: str = "algorithmic"
    tags: list[str] = []


class ManualReviewRequest(BaseModel):
    """Approve/reject a submission.

    `reviewer_id` is deliberately absent — the reviewer recorded in the audit
    trail is the authenticated admin, not whoever the body names.
    """

    notes: str = ""


@router.post("/marketplace/submit", status_code=status.HTTP_201_CREATED)
async def submit_strategy(request: SubmitStrategyRequest, user: TokenPayload = Depends(get_current_user)) -> Any:
    """
    Submit a strategy for marketplace listing.

    Runs automated audit (syntax, security, backtest gates).
    Auto-approves if all checks pass; rejects otherwise.
    Rejected strategies can be manually approved by an admin.
    """
    sub = submission_manager.submit(
        creator_id=user.sub,
        name=request.name,
        description=request.description,
        strategy_code=request.strategy_code,
        backtest_results=request.backtest_results,
        price_monthly=request.price_monthly,
        price_yearly=request.price_yearly,
        category=request.category,
        tags=request.tags,
    )
    return sub.to_dict()


@router.get("/marketplace/submissions/pending")
async def list_pending_submissions(user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """List all submissions awaiting manual review (admin only)."""
    subs = submission_manager.list_pending()
    return {"submissions": [s.to_dict() for s in subs], "total": len(subs)}


@router.get("/marketplace/submissions/creator/{creator_id}")
async def list_creator_submissions(creator_id: str, user: TokenPayload = Depends(get_current_user)) -> Any:
    """List all submissions by a creator."""
    _assert_self_or_operator(creator_id, user)
    subs = submission_manager.list_by_creator(creator_id)
    return {"submissions": [s.to_dict() for s in subs], "total": len(subs)}


@router.get("/marketplace/submissions/{submission_id}")
async def get_submission(submission_id: str, user: TokenPayload = Depends(get_current_user)) -> Any:
    """Get a strategy submission and its audit report.

    A pending submission carries unpublished pricing and rejection reasons, so
    it is readable by its creator and staff only.
    """
    sub = submission_manager.get(submission_id)
    if not sub:
        raise HTTPException(status_code=404, detail="Submission not found")
    _assert_self_or_operator(sub.creator_id, user)
    return sub.to_dict()


@router.post("/marketplace/submissions/{submission_id}/approve")
async def approve_submission(
    submission_id: str,
    body: ManualReviewRequest,
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """Manually approve a strategy submission (admin only)."""
    ok = submission_manager.manual_approve(submission_id, user.sub, body.notes)
    if not ok:
        raise HTTPException(status_code=404, detail="Submission not found")
    return {"approved": True, "submission_id": submission_id}


@router.post("/marketplace/submissions/{submission_id}/reject")
async def reject_submission(
    submission_id: str,
    body: ManualReviewRequest,
    user: TokenPayload = Depends(require_role("admin")),
) -> Any:
    """Manually reject a strategy submission (admin only)."""
    ok = submission_manager.manual_reject(submission_id, user.sub, body.notes)
    if not ok:
        raise HTTPException(status_code=404, detail="Submission not found")
    return {"rejected": True, "submission_id": submission_id}


# ==========================
# Revenue Split & Payouts
# ==========================


class RecordSaleRequest(BaseModel):
    """Record a marketplace sale (operator-only — see the route).

    Every field here is an accounting input: `creator_id` decides who gets paid
    and `gross_amount` decides how much. This is not a self-service shape, which
    is why the route requires the admin role.
    """

    strategy_id: str
    creator_id: str
    buyer_id: str
    gross_amount: float = Field(..., gt=0)
    currency: str = "USD"
    transaction_type: str = "purchase"
    stripe_payment_intent_id: str | None = None


class RegisterStripeAccountRequest(BaseModel):
    """Link a Stripe Connect account for payouts.

    `creator_id` is deliberately absent — a creator may only link a payout
    account to themselves. Accepting it meant any authenticated user could point
    another creator's payouts at their own Stripe account.
    """

    stripe_account_id: str


@router.post("/marketplace/sales")
async def record_sale(request: RecordSaleRequest, user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """
    Record a marketplace sale and compute the revenue split (admin only).

    Platform takes 20%, creator receives 80%.
    Creator's pending balance is credited immediately.

    Operator-gated: this credits an arbitrary `creator_id` with an arbitrary
    `gross_amount` against a live payout system, so it is an accounting entry
    point, not a customer-facing one. It previously accepted any authenticated
    caller, which let anyone mint their own creator earnings.
    """
    try:
        txn_type = TransactionType(request.transaction_type)
    except ValueError:
        txn_type = TransactionType.PURCHASE

    txn = revenue_engine.record_sale(
        strategy_id=request.strategy_id,
        creator_id=request.creator_id,
        buyer_id=request.buyer_id,
        gross_amount=request.gross_amount,
        currency=request.currency,
        transaction_type=txn_type,
        stripe_payment_intent_id=request.stripe_payment_intent_id,
    )
    return txn.to_dict()


@router.get("/marketplace/creators/{creator_id}/balance")
async def get_creator_balance(creator_id: str, user: TokenPayload = Depends(get_current_user)) -> Any:
    """Get a creator's pending payout balance and earnings summary."""
    _assert_self_or_operator(creator_id, user)
    bal = revenue_engine.get_creator_balance(creator_id)
    return {
        "creator_id": bal.creator_id,
        "pending_usd": float(bal.pending_usd),
        "total_earned_usd": float(bal.total_earned_usd),
        "total_paid_usd": float(bal.total_paid_usd),
        "last_payout_at": bal.last_payout_at.isoformat() if bal.last_payout_at else None,
        "stripe_account_linked": bal.stripe_account_id is not None,
        "payout_eligible": bal.is_payout_eligible,
    }


@router.get("/marketplace/creators/{creator_id}/transactions")
async def get_creator_transactions(creator_id: str, user: TokenPayload = Depends(get_current_user)) -> Any:
    """List all sale transactions for a creator."""
    _assert_self_or_operator(creator_id, user)
    txns = revenue_engine.get_creator_transactions(creator_id)
    return {"transactions": [t.to_dict() for t in txns], "total": len(txns)}


@router.get("/marketplace/creators/{creator_id}/payouts")
async def get_creator_payouts(creator_id: str, user: TokenPayload = Depends(get_current_user)) -> Any:
    """List all payout records for a creator."""
    _assert_self_or_operator(creator_id, user)
    payouts = revenue_engine.get_creator_payouts(creator_id)
    return {"payouts": [p.to_dict() for p in payouts], "total": len(payouts)}


@router.post("/marketplace/creators/stripe-account")
async def register_stripe_account(
    request: RegisterStripeAccountRequest,
    user: TokenPayload = Depends(get_current_user),
) -> Any:
    """Link the caller's Stripe Connect account for payouts.

    The creator is the authenticated caller. Taking `creator_id` from the body
    let any authenticated user redirect another creator's payouts to their own
    Stripe account — the weekly payout job would then pay the attacker.
    """
    revenue_engine.register_stripe_account(user.sub, request.stripe_account_id)
    logger.info("payout.stripe_account_linked creator=%s", user.sub)
    return {"linked": True, "creator_id": user.sub}


@router.post("/marketplace/payouts/process")
async def process_payouts(user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """
    Trigger weekly payout processing for all eligible creators (admin only).

    Eligibility: pending balance >= $10 AND Stripe Connect account linked.
    """
    payouts = revenue_engine.process_weekly_payouts()
    return {
        "payouts_processed": len(payouts),
        "payouts": [p.to_dict() for p in payouts],
    }


@router.get("/marketplace/platform/revenue")
async def get_platform_revenue(user: TokenPayload = Depends(require_role("admin"))) -> Any:
    """Get aggregate platform revenue metrics (admin only)."""
    return revenue_engine.get_platform_revenue()


# ── Affiliate extended endpoints ──────────────────────────────────────────────


@router.get("/affiliate/{affiliate_id}/commissions")
async def get_affiliate_commissions(
    affiliate_id: str,
    limit: int = 50,
    offset: int = 0,
    user: TokenPayload = Depends(get_current_user),
) -> dict:
    """Return commission records for an affiliate."""
    _assert_affiliate_owner(affiliate_id, user)
    try:
        commissions = affiliate_manager.get_commissions(affiliate_id)
        items = [c.to_dict() if hasattr(c, "to_dict") else dict(c) for c in commissions]
    except Exception as exc:
        logger.debug("get_affiliate_commissions: %s", exc)
        items = []
    page = items[offset : offset + limit]
    return {"commissions": page, "total": len(items)}


@router.post("/affiliate/{affiliate_id}/withdraw")
async def withdraw_affiliate_commission(
    affiliate_id: str,
    request: dict,
    user: TokenPayload = Depends(get_current_user),
) -> dict:
    """Request a commission withdrawal for an affiliate.

    Owner-only: this moves commission money, and `affiliate_id` came straight
    from the path with no ownership check.
    """
    _assert_affiliate_owner(affiliate_id, user)

    amount = float(request.get("amount", 0.0))
    if amount <= 0:
        raise HTTPException(status_code=400, detail="amount must be > 0")
    try:
        result = affiliate_manager.request_withdrawal(affiliate_id, amount)
    except ValueError as exc:
        # The manager's own words, because they are the useful ones: "Requested withdrawal
        # $500 exceeds pending commissions $120" tells the affiliate what to do next, where
        # the flattened "Payment processing error." told them the payout was the problem.
        # Prefixed rather than passed through bare, because `test_money_and_access_boundaries`
        # asserts the client sees a *payment* error here and the manager's own sentence
        # ("manager refused", "not active", …) does not always say what was refused about.
        raise HTTPException(status_code=400, detail=f"Payment refused: {exc}") from exc
    except Exception as exc:
        # Not a 400. Everything else is the platform failing, not the request, and the
        # answer has to say the thing the caller actually needs: this did not complete, so
        # check before retrying rather than assuming a rejected amount.
        logger.error("withdraw_affiliate_commission: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=503,
            detail=(
                "The withdrawal request could not be processed. No payout reference was "
                "issued — check your payout list before retrying."
            ),
        ) from exc

    reference = getattr(result, "withdrawal_id", None)
    if reference is None:
        # The line used to be `getattr(result, "withdrawal_id", f"wd_{affiliate_id[:8]}")`,
        # which manufactured a reference out of the affiliate id whenever the payout object
        # did not carry one. A fabricated receipt is worse than a missing one: it is what a
        # support thread cites, and it is not in any ledger. The payout may well have been
        # created — `request_withdrawal` returned, after all — so the honest answer is a
        # null reference with the truth next to it, not a refusal that would leave the money
        # moved and the caller told nothing happened.
        logger.error("affiliate %s payout accepted without a reference: %r", affiliate_id, result)
    return {
        "ok": True,
        "withdrawal_id": reference,
        "reference_recorded": reference is not None,
        "amount": amount,
        "status": "pending",
    }


@router.patch("/affiliate/{affiliate_id}/payment-method")
async def update_affiliate_payment_method(
    affiliate_id: str,
    request: dict,
    user: TokenPayload = Depends(get_current_user),
) -> dict:
    """Update payment method for affiliate payouts.

    Owner-only: this sets where commission money is sent.
    """
    _assert_affiliate_owner(affiliate_id, user)
    # `update_payment_method` returns a bool, and this is the only place that answer
    # matters: it is the destination of every future payout. The handler used to log at
    # DEBUG and return `{"ok": true}` from inside `except Exception`, so an affiliate who
    # changed a wallet address while the store was unhappy saw confirmation, kept sending
    # invoices to the old one, and had no way to learn the difference.
    try:
        recorded = affiliate_manager.update_payment_method(affiliate_id, request)
    except ValueError as exc:
        # A domain refusal from the manager (an affiliate that vanished between the ownership
        # check and the write), which the caller can act on. Kept separate from the
        # infrastructure case below for the same reason the withdrawal route does it: a 503
        # invites a retry, and retrying "affiliate not found" never ends well.
        raise HTTPException(status_code=400, detail=f"Payment method refused: {exc}") from exc
    except Exception as exc:
        logger.error("update_affiliate_payment_method: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=503,
            detail="The payment method could not be recorded, so payouts still go where they did before.",
        ) from exc
    if not recorded:
        raise HTTPException(
            status_code=503,
            detail="The payment method could not be recorded, so payouts still go where they did before.",
        )
    return {"ok": True, "affiliate_id": affiliate_id}
