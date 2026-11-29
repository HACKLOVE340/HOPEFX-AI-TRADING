# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
HOPEFX Marketplace Backend
Strategy listings, pricing engine, subscription management, license validation
"""

import logging

logger = logging.getLogger(__name__)
import json
import secrets
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
from enum import Enum
from pathlib import Path
from typing import Any

stripe: Any
try:
    import stripe
except ImportError:
    stripe = None


from decimal import ROUND_HALF_UP as _ROUND_HALF_UP
from decimal import Decimal as _Decimal

PLATFORM_FEE_PCT = 0.20
"""The platform's cut. Named once so the two marketplaces cannot drift apart."""


def split_revenue(price: float) -> tuple[float, float]:
    """Split *price* into (platform_fee, creator_payout) so the two sum to it.

    This was ``round(price * 0.20, 2)`` and ``round(price * 0.80, 2)`` — two
    independent roundings of the same total, which on a sub-cent price did not
    add back up to it. Measured at half a cent per purchase, and in the
    opposite direction from the identical split in ``social/marketplace.py``
    for the same price: 12.575 paid the creator 10.06 there and 10.06 here but
    totalled 12.570 there and 12.580 here.

    Quantise once, derive the other side by subtraction, so the split conserves
    by construction. Cent-priced listings are unaffected.

    ``social.marketplace.StrategyMarketplace.split_revenue`` applies the same
    rule against its own ``PLATFORM_FEE_PCT``; a test pins that the two agree,
    because a creator's payout must not depend on which code path sold the
    strategy.
    """
    cents = _Decimal("0.01")
    total = _Decimal(str(price)).quantize(cents, rounding=_ROUND_HALF_UP)
    fee = (total * _Decimal(str(PLATFORM_FEE_PCT))).quantize(cents, rounding=_ROUND_HALF_UP)
    return float(fee), float(total - fee)


class SubscriptionTier(Enum):
    FREE = "free"
    STARTER = "starter"
    PROFESSIONAL = "professional"
    ENTERPRISE = "enterprise"
    ELITE = "elite"


class StrategyStatus(Enum):
    DRAFT = "draft"
    PENDING = "pending"
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    ACTIVE = "active"
    SUSPENDED = "suspended"
    ARCHIVED = "archived"


@dataclass
class StrategyListing:
    """Strategy marketplace listing"""

    strategy_id: str
    creator_id: str
    name: str
    description: str
    price_monthly: float
    price_yearly: float
    tier: SubscriptionTier
    status: StrategyStatus
    category: str
    tags: list[str]
    performance_metrics: dict[str, float]
    created_at: datetime
    updated_at: datetime
    rating: float = 0.0
    review_count: int = 0
    subscriber_count: int = 0
    total_revenue: float = 0.0
    is_featured: bool = False

    def to_dict(self) -> dict:
        return {
            "strategy_id": self.strategy_id,
            "creator_id": self.creator_id,
            "name": self.name,
            "description": self.description,
            "price_monthly": self.price_monthly,
            "price_yearly": self.price_yearly,
            "tier": self.tier.value,
            "status": self.status.value,
            "category": self.category,
            "tags": self.tags,
            "performance_metrics": self.performance_metrics,
            "rating": self.rating,
            "review_count": self.review_count,
            "subscriber_count": self.subscriber_count,
            "total_revenue": self.total_revenue,
            "is_featured": self.is_featured,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }


@dataclass
class Subscription:
    """User subscription to a strategy"""

    subscription_id: str
    user_id: str
    strategy_id: str
    tier: SubscriptionTier
    start_date: datetime
    end_date: datetime
    is_active: bool
    auto_renew: bool
    payment_method: str
    last_payment_date: datetime | None = None
    next_payment_date: datetime | None = None
    cancel_at_period_end: bool = False


@dataclass
class LicenseKey:
    """License key for strategy access"""

    license_id: str
    key: str
    user_id: str
    strategy_id: str
    subscription_id: str
    created_at: datetime
    expires_at: datetime
    is_active: bool
    max_activations: int
    current_activations: int = 0
    last_used: datetime | None = None


class MarketplaceDatabase:
    """SQLite database for marketplace data"""

    def __init__(self, config=None, db_path: str = "monetization/marketplace.db"):
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.init_database()

    def init_database(self):
        """Initialize database tables"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        # Strategies table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS strategies (
                strategy_id TEXT PRIMARY KEY,
                creator_id TEXT,
                name TEXT,
                description TEXT,
                price_monthly REAL,
                price_yearly REAL,
                tier TEXT,
                status TEXT,
                category TEXT,
                tags TEXT,
                performance_metrics TEXT,
                rating REAL DEFAULT 0.0,
                review_count INTEGER DEFAULT 0,
                subscriber_count INTEGER DEFAULT 0,
                total_revenue REAL DEFAULT 0.0,
                is_featured INTEGER DEFAULT 0,
                created_at TEXT,
                updated_at TEXT
            )
        """)

        # Subscriptions table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS subscriptions (
                subscription_id TEXT PRIMARY KEY,
                user_id TEXT,
                strategy_id TEXT,
                tier TEXT,
                start_date TEXT,
                end_date TEXT,
                is_active INTEGER,
                auto_renew INTEGER,
                payment_method TEXT,
                last_payment_date TEXT,
                next_payment_date TEXT,
                cancel_at_period_end INTEGER
            )
        """)

        # License keys table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS licenses (
                license_id TEXT PRIMARY KEY,
                license_key TEXT UNIQUE,
                user_id TEXT,
                strategy_id TEXT,
                subscription_id TEXT,
                created_at TEXT,
                expires_at TEXT,
                is_active INTEGER,
                max_activations INTEGER,
                current_activations INTEGER DEFAULT 0,
                last_used TEXT
            )
        """)

        # Reviews table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS reviews (
                review_id TEXT PRIMARY KEY,
                user_id TEXT,
                strategy_id TEXT,
                rating INTEGER,
                comment TEXT,
                created_at TEXT
            )
        """)

        # Transactions table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                transaction_id TEXT PRIMARY KEY,
                user_id TEXT,
                strategy_id TEXT,
                subscription_id TEXT,
                amount REAL,
                currency TEXT,
                status TEXT,
                payment_provider TEXT,
                payment_id TEXT,
                created_at TEXT
            )
        """)

        conn.commit()
        conn.close()

    def save_strategy(self, strategy: StrategyListing):
        """Save strategy to database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT OR REPLACE INTO strategies
            (strategy_id, creator_id, name, description, price_monthly, price_yearly,
             tier, status, category, tags, performance_metrics, rating, review_count,
             subscriber_count, total_revenue, is_featured, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
            (
                strategy.strategy_id,
                strategy.creator_id,
                strategy.name,
                strategy.description,
                strategy.price_monthly,
                strategy.price_yearly,
                strategy.tier.value,
                strategy.status.value,
                strategy.category,
                json.dumps(strategy.tags),
                json.dumps(strategy.performance_metrics),
                strategy.rating,
                strategy.review_count,
                strategy.subscriber_count,
                strategy.total_revenue,
                int(strategy.is_featured),
                strategy.created_at.isoformat(),
                strategy.updated_at.isoformat(),
            ),
        )
        conn.commit()
        conn.close()

    def get_strategy(self, strategy_id: str) -> StrategyListing | None:
        """Get strategy by ID"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM strategies WHERE strategy_id = ?", (strategy_id,))
        row = cursor.fetchone()
        conn.close()

        if row:
            return self._row_to_strategy(row)
        return None

    def _row_to_strategy(self, row) -> StrategyListing:
        """Convert database row to StrategyListing"""
        return StrategyListing(
            strategy_id=row[0],
            creator_id=row[1],
            name=row[2],
            description=row[3],
            price_monthly=row[4],
            price_yearly=row[5],
            tier=SubscriptionTier(row[6]),
            status=StrategyStatus(row[7]),
            category=row[8],
            tags=json.loads(row[9]),
            performance_metrics=json.loads(row[10]),
            rating=row[11],
            review_count=row[12],
            subscriber_count=row[13],
            total_revenue=row[14],
            is_featured=bool(row[15]),
            created_at=datetime.fromisoformat(row[16]),
            updated_at=datetime.fromisoformat(row[17]),
        )

    def search_strategies(
        self,
        category: str | None = None,
        tier: SubscriptionTier | None = None,
        min_rating: float = 0.0,
        sort_by: str = "rating",
    ) -> list[StrategyListing]:
        """Search strategies with filters"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        query = "SELECT * FROM strategies WHERE status = 'active' AND rating >= ?"
        params: list[str | float] = [min_rating]

        if category:
            query += " AND category = ?"
            params.append(category)

        if tier:
            query += " AND tier = ?"
            params.append(tier.value)

        # Sorting
        sort_map = {
            "rating": "rating DESC",
            "price_asc": "price_monthly ASC",
            "price_desc": "price_monthly DESC",
            "popularity": "subscriber_count DESC",
            "newest": "created_at DESC",
        }
        query += f" ORDER BY {sort_map.get(sort_by, 'rating DESC')}"

        cursor.execute(query, params)
        rows = cursor.fetchall()
        conn.close()

        return [self._row_to_strategy(row) for row in rows]


class PricingEngine:
    """Dynamic pricing and discount engine"""

    def __init__(self):
        self.discounts: dict[str, Any] = {}

    def calculate_price(
        self,
        base_price: float,
        tier: SubscriptionTier,
        billing_cycle: str = "monthly",
        user_id: str | None = None,
        coupon_code: str | None = None,
    ) -> dict[str, float]:
        """
        Calculate final price with discounts

        Returns:
            Dict with base_price, discount_amount, final_price
        """
        discount = 0.0

        # Yearly discount (2 months free)
        if billing_cycle == "yearly":
            discount += base_price * 0.1667  # 16.67% discount

        # Tier-based discount
        tier_discounts = {
            SubscriptionTier.FREE: 0.0,
            SubscriptionTier.STARTER: 0.05,  # 5% off
            SubscriptionTier.PROFESSIONAL: 0.10,  # 10% off
            SubscriptionTier.ENTERPRISE: 0.20,  # 20% off
            SubscriptionTier.ELITE: 0.30,  # 30% off
        }
        discount += base_price * tier_discounts.get(tier, 0.0)

        # Coupon discount
        if coupon_code and coupon_code in self.discounts:
            discount += base_price * self.discounts[coupon_code]

        final_price = max(0, base_price - discount)

        return {
            "base_price": base_price,
            "discount_amount": discount,
            "final_price": final_price,
            "savings_percentage": (discount / base_price * 100) if base_price > 0 else 0,
        }

    def add_coupon(self, code: str, discount_percent: float, expires_at: datetime | None = None):
        """Add coupon code"""
        self.discounts[code] = discount_percent / 100

    def get_recommended_tier(self, trading_volume: float, account_balance: float) -> SubscriptionTier:
        """Recommend subscription tier based on user profile"""
        if account_balance < 1000:
            return SubscriptionTier.FREE
        if trading_volume < 100_000:
            return SubscriptionTier.STARTER
        if trading_volume < 1_000_000:
            return SubscriptionTier.PROFESSIONAL
        if trading_volume < 10_000_000:
            return SubscriptionTier.ENTERPRISE
        return SubscriptionTier.ELITE


class LicenseManager:
    """License key generation and validation"""

    def __init__(self, db: MarketplaceDatabase):
        self.db = db

    def generate_license_key(
        self,
        user_id: str,
        strategy_id: str,
        subscription_id: str,
        expires_at: datetime,
        max_activations: int = 1,
    ) -> LicenseKey:
        """Generate new license key"""
        license_id = secrets.token_hex(16)

        # Generate key in format: XXXX-XXXX-XXXX-XXXX
        key_parts = [secrets.token_hex(4).upper() for _ in range(4)]
        key = "-".join(key_parts)

        license_key = LicenseKey(
            license_id=license_id,
            key=key,
            user_id=user_id,
            strategy_id=strategy_id,
            subscription_id=subscription_id,
            created_at=datetime.now(UTC),
            expires_at=expires_at,
            is_active=True,
            max_activations=max_activations,
        )

        # Save to database
        conn = sqlite3.connect(self.db.db_path)
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO licenses
            (license_id, license_key, user_id, strategy_id, subscription_id,
             created_at, expires_at, is_active, max_activations)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
            (
                license_key.license_id,
                license_key.key,
                license_key.user_id,
                license_key.strategy_id,
                license_key.subscription_id,
                license_key.created_at.isoformat(),
                license_key.expires_at.isoformat(),
                int(license_key.is_active),
                license_key.max_activations,
            ),
        )
        conn.commit()
        conn.close()

        return license_key

    def validate_license(self, key: str, user_id: str | None = None) -> dict[str, Any]:
        """
        Validate license key

        Returns:
            Dict with valid (bool), message, and license data
        """
        conn = sqlite3.connect(self.db.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM licenses WHERE license_key = ?", (key,))
        row = cursor.fetchone()
        conn.close()

        if not row:
            return {"valid": False, "message": "Invalid license key"}

        license_data = {
            "license_id": row[0],
            "key": row[1],
            "user_id": row[2],
            "strategy_id": row[3],
            "is_active": bool(row[7]),
            "expires_at": datetime.fromisoformat(row[6]),
            "max_activations": row[8],
            "current_activations": row[9],
        }

        # Check if active
        if not license_data["is_active"]:
            return {
                "valid": False,
                "message": "License is deactivated",
                "license": license_data,
            }

        # Check expiration
        if datetime.now(UTC) > license_data["expires_at"]:
            return {
                "valid": False,
                "message": "License has expired",
                "license": license_data,
            }

        # Check user match if provided
        if user_id and user_id != license_data["user_id"]:
            return {
                "valid": False,
                "message": "License not valid for this user",
                "license": license_data,
            }

        # Check activation limit
        if license_data["current_activations"] >= license_data["max_activations"]:
            return {
                "valid": False,
                "message": "Maximum activations reached",
                "license": license_data,
            }

        return {"valid": True, "message": "License valid", "license": license_data}

    def activate_license(self, key: str, device_id: str) -> bool:
        """Activate license on a device"""
        validation = self.validate_license(key)

        if not validation["valid"]:
            return False

        license_id = validation["license"]["license_id"]

        conn = sqlite3.connect(self.db.db_path)
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE licenses
            SET current_activations = current_activations + 1,
                last_used = ?
            WHERE license_id = ?
        """,
            (datetime.now(UTC).isoformat(), license_id),
        )
        conn.commit()
        conn.close()

        return True

    def revoke_license(self, license_id: str) -> bool:
        """Revoke a license"""
        conn = sqlite3.connect(self.db.db_path)
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE licenses SET is_active = 0 WHERE license_id = ?
        """,
            (license_id,),
        )
        conn.commit()
        conn.close()
        return True


class SubscriptionManager:
    """Manage user subscriptions"""

    def __init__(self, db: MarketplaceDatabase, stripe_key: str | None = None):
        self.db = db
        self.pricing = PricingEngine()
        self.licenses = LicenseManager(db)

        if stripe_key:
            if stripe is None:
                logger.warning("Stripe key supplied but the Stripe SDK is unavailable")
            else:
                stripe.api_key = stripe_key

    def create_subscription(
        self,
        user_id: str,
        strategy_id: str,
        tier: SubscriptionTier,
        billing_cycle: str = "monthly",
        auto_renew: bool = True,
    ) -> Subscription | None:
        """Create new subscription"""
        strategy = self.db.get_strategy(strategy_id)
        if not strategy:
            logger.warning("Strategy %s not found", strategy_id)
            return None

        # Calculate price
        base_price = strategy.price_monthly if billing_cycle == "monthly" else strategy.price_yearly
        self.pricing.calculate_price(base_price, tier, billing_cycle)

        # Create subscription
        subscription_id = secrets.token_hex(16)
        start_date = datetime.now(UTC)

        end_date = start_date + timedelta(days=30) if billing_cycle == "monthly" else start_date + timedelta(days=365)

        subscription = Subscription(
            subscription_id=subscription_id,
            user_id=user_id,
            strategy_id=strategy_id,
            tier=tier,
            start_date=start_date,
            end_date=end_date,
            is_active=True,
            auto_renew=auto_renew,
            payment_method="stripe",
            next_payment_date=end_date if auto_renew else None,
        )

        # Save to database
        conn = sqlite3.connect(self.db.db_path)
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO subscriptions
            (subscription_id, user_id, strategy_id, tier, start_date, end_date,
             is_active, auto_renew, payment_method, next_payment_date, cancel_at_period_end)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
            (
                subscription.subscription_id,
                subscription.user_id,
                subscription.strategy_id,
                subscription.tier.value,
                subscription.start_date.isoformat(),
                subscription.end_date.isoformat(),
                int(subscription.is_active),
                int(subscription.auto_renew),
                subscription.payment_method,
                subscription.next_payment_date.isoformat() if subscription.next_payment_date else None,
                int(subscription.cancel_at_period_end),
            ),
        )
        conn.commit()
        conn.close()

        # Generate and store license key (return value not used — side effect is the store)
        self.licenses.generate_license_key(user_id, strategy_id, subscription_id, end_date)

        # Update strategy subscriber count
        strategy.subscriber_count += 1
        self.db.save_strategy(strategy)

        logger.info("Subscription created: %s", subscription_id)

        return subscription

    def cancel_subscription(self, subscription_id: str, immediate: bool = False) -> bool:
        """Cancel subscription"""
        conn = sqlite3.connect(self.db.db_path)
        cursor = conn.cursor()

        if immediate:
            cursor.execute(
                """
                UPDATE subscriptions
                SET is_active = 0, cancel_at_period_end = 0
                WHERE subscription_id = ?
            """,
                (subscription_id,),
            )
        else:
            cursor.execute(
                """
                UPDATE subscriptions
                SET cancel_at_period_end = 1
                WHERE subscription_id = ?
            """,
                (subscription_id,),
            )

        conn.commit()
        conn.close()

        logger.info("Subscription %s cancelled", subscription_id)
        return True

    def check_access(self, user_id: str, strategy_id: str) -> bool:
        """Check if user has active access to strategy"""
        conn = sqlite3.connect(self.db.db_path)
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT * FROM subscriptions
            WHERE user_id = ? AND strategy_id = ? AND is_active = 1
            AND end_date > ?
        """,
            (user_id, strategy_id, datetime.now(UTC).isoformat()),
        )
        row = cursor.fetchone()
        conn.close()

        return row is not None


class MarketplaceAPI:
    """Main marketplace API"""

    def __init__(self, stripe_key: str | None = None):
        self.db = MarketplaceDatabase()
        self.subscriptions = SubscriptionManager(self.db, stripe_key)
        self.pricing = PricingEngine()

    def list_strategy(
        self,
        creator_id: str,
        name: str,
        description: str,
        price_monthly: float,
        price_yearly: float,
        category: str,
        tags: list[str],
        performance_metrics: dict[str, float],
    ) -> StrategyListing:
        """List new strategy on marketplace"""
        strategy_id = str(_uuid.uuid4())

        strategy = StrategyListing(
            strategy_id=strategy_id,
            creator_id=creator_id,
            name=name,
            description=description,
            price_monthly=price_monthly,
            price_yearly=price_yearly,
            tier=SubscriptionTier.STARTER if price_monthly > 0 else SubscriptionTier.FREE,
            status=StrategyStatus.PENDING,
            category=category,
            tags=tags,
            performance_metrics=performance_metrics,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )

        self.db.save_strategy(strategy)
        logger.info("Strategy listed: %s (ID: %s)", name, strategy_id)

        return strategy

    def approve_strategy(self, strategy_id: str) -> bool:
        """Approve strategy for marketplace"""
        strategy = self.db.get_strategy(strategy_id)
        if strategy:
            strategy.status = StrategyStatus.ACTIVE
            strategy.updated_at = datetime.now(UTC)
            self.db.save_strategy(strategy)
            logger.info("Strategy %s approved", strategy_id)
            return True
        return False

    def get_featured_strategies(self, limit: int = 10) -> list[StrategyListing]:
        """Get featured strategies"""
        conn = sqlite3.connect(self.db.db_path)
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT * FROM strategies
            WHERE is_featured = 1 AND status = 'active'
            ORDER BY rating DESC
            LIMIT ?
        """,
            (limit,),
        )
        rows = cursor.fetchall()
        conn.close()

        return [self.db._row_to_strategy(row) for row in rows]

    def get_creator_stats(self, creator_id: str) -> dict:
        """Get creator statistics"""
        conn = sqlite3.connect(self.db.db_path)
        cursor = conn.cursor()

        # Get strategies
        cursor.execute(
            """
            SELECT COUNT(*), SUM(subscriber_count), SUM(total_revenue)
            FROM strategies WHERE creator_id = ?
        """,
            (creator_id,),
        )
        row = cursor.fetchone()

        conn.close()

        return {
            "total_strategies": row[0] or 0,
            "total_subscribers": row[1] or 0,
            "total_revenue": row[2] or 0.0,
        }


if __name__ == "__main__":
    logger.info("HOPEFX Marketplace Backend")
    logger.info("Features:")
    logger.info("  ✅ Strategy listings with approval workflow")
    logger.info("  ✅ Dynamic pricing engine with discounts")
    logger.info("  ✅ Subscription management (monthly/yearly)")
    logger.info("  ✅ License key generation and validation")
    logger.info("  ✅ SQLite database for persistence")
    logger.info("  ✅ Creator revenue tracking")
    logger.info("  ✅ Strategy search and filtering")


# ── Compatibility aliases expected by monetization/__init__.py ────────────────
import enum as _enum


class StrategyCategory(_enum.Enum):
    TREND_FOLLOWING = "trend_following"
    MEAN_REVERSION = "mean_reversion"
    BREAKOUT = "breakout"
    SCALPING = "scalping"
    ARBITRAGE = "arbitrage"
    ML_BASED = "ml_based"
    ALGORITHMIC = "algorithmic"
    DAY_TRADING = "day_trading"
    SWING_TRADING = "swing_trading"
    CUSTOM = "custom"


class StrategyLicenseType(_enum.Enum):
    FREE = "free"
    ONE_TIME = "one_time"
    SUBSCRIPTION = "subscription"
    REVENUE_SHARE = "revenue_share"


class PurchaseStatus(_enum.Enum):
    PENDING = "pending"
    ACTIVE = "active"
    EXPIRED = "expired"
    CANCELLED = "cancelled"
    REFUNDED = "refunded"


@dataclass
class MarketplaceStrategy:
    id: str = ""
    name: str = ""
    description: str = ""
    category: StrategyCategory = StrategyCategory.CUSTOM
    license_type: StrategyLicenseType = StrategyLicenseType.FREE
    price: float = 0.0
    author_id: str = ""
    status: StrategyStatus = StrategyStatus.ACTIVE
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class StrategyPurchase:
    id: str = ""
    user_id: str = ""
    strategy_id: str = ""
    status: PurchaseStatus = PurchaseStatus.ACTIVE
    purchased_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class StrategyReview:
    id: str = ""
    user_id: str = ""
    strategy_id: str = ""
    rating: int = 5
    comment: str = ""
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


# ── Full StrategyMarketplace implementation expected by tests ─────────────────
import uuid as _uuid

# `_Decimal` is imported at module top for split_revenue(); the re-import that
# used to sit here was a duplicate once that arrived.


@dataclass
class _StrategyListing:
    strategy_id: str
    creator_id: str
    name: str
    description: str
    category: "StrategyCategory"
    price: _Decimal
    tags: list = field(default_factory=list)
    status: "StrategyStatus" = field(default_factory=lambda: StrategyStatus.DRAFT)
    avg_rating: float = 0.0
    _reviews: list = field(default_factory=list)
    license_type: "StrategyLicenseType" = StrategyLicenseType.SUBSCRIPTION
    subscriber_count: int = 0
    performance: dict | None = None

    def submit_for_review(self):
        self.status = StrategyStatus.PENDING_REVIEW

    def is_available(self) -> bool:
        return self.status == StrategyStatus.APPROVED

    def to_dict(self) -> dict:
        def _val(x):
            return x.value if hasattr(x, "value") else (str(x) if x is not None else None)

        return {
            "strategy_id": self.strategy_id,
            "creator_id": self.creator_id,
            "name": self.name,
            "description": self.description,
            "category": _val(self.category),
            "price": float(self.price),
            "license_type": _val(self.license_type),
            "rating": round(self.avg_rating, 2),
            "review_count": len(self._reviews),
            "subscriber_count": self.subscriber_count,
            "status": _val(self.status),
            "tags": list(self.tags),
            "performance": self.performance,
        }


@dataclass
class _Purchase:
    purchase_id: str
    buyer_id: str
    strategy_id: str
    amount: _Decimal
    status: str = "pending"
    license_key: str = ""
    platform_fee: float = 0.0
    creator_payout: float = 0.0

    def __getitem__(self, key: str):
        return getattr(self, key)

    def get(self, key: str, default=None):
        return getattr(self, key, default)


@dataclass
class _Review:
    review_id: str
    user_id: str
    strategy_id: str
    rating: int
    title: str
    content: str

    def to_dict(self) -> dict:
        return {
            "review_id": self.review_id,
            "user_id": self.user_id,
            "strategy_id": self.strategy_id,
            "rating": self.rating,
            "title": self.title,
            "content": self.content,
        }


class StrategyMarketplace:
    """In-memory strategy marketplace — full API used by tests."""

    def __init__(self, config=None):
        self._strategies: dict[str, _StrategyListing] = {}
        self._purchases: dict[str, _Purchase] = {}
        self._licenses: dict[str, set] = {}  # buyer_id → {strategy_id}
        self._reviews: dict[str, _Review] = {}
        self.config = config or {}

    def _list_strategy_internal(
        self,
        creator_id: str,
        name: str = "",
        description: str = "",
        category=None,
        price=0,
        tags=None,
    ) -> _StrategyListing:
        """Internal strategy listing creation (used by list_strategy shim)."""
        sid = str(_uuid.uuid4())
        s = _StrategyListing(
            strategy_id=sid,
            creator_id=creator_id,
            name=name,
            description=description,
            category=category,
            price=_Decimal(str(price)),
            tags=tags or [],
        )
        self._strategies[sid] = s
        return s

    def approve_strategy(self, strategy_id: str) -> bool:
        s = self._strategies.get(strategy_id)
        if s:
            s.status = StrategyStatus.APPROVED
            return True
        return False

    def purchase_strategy(
        self,
        buyer_id: str | None = None,
        strategy_id: str | None = None,
        payment_method: str = "wallet",
    ) -> _Purchase | None:
        # Handle reversed positional call: purchase_strategy(strategy_id, buyer_id)
        if (buyer_id and not strategy_id and buyer_id in self._strategies) or (
            buyer_id and strategy_id and buyer_id in self._strategies and strategy_id not in self._strategies
        ):
            buyer_id, strategy_id = strategy_id, buyer_id
        if not buyer_id or not strategy_id:
            return None
        s = self._strategies.get(strategy_id)
        if not s:
            return None
        price = float(s.price)
        pid = str(_uuid.uuid4())
        p = _Purchase(
            purchase_id=pid,
            buyer_id=buyer_id or "",
            strategy_id=strategy_id or "",
            amount=s.price,
            status="completed",
            license_key=str(_uuid.uuid4()),
            **dict(zip(("platform_fee", "creator_payout"), split_revenue(price), strict=True)),
        )
        self._purchases[pid] = p
        self._licenses.setdefault(buyer_id, set()).add(strategy_id)
        return p

    def get_purchase(self, purchase_id: str) -> _Purchase | None:
        """The purchase record for ``purchase_id``, or None.

        Public because the Stripe webhook needs it to complete a purchase: the durable
        subscription record is written from the purchase's own fields (amount, licence
        key, revenue split), and reaching into ``_purchases`` from ``api/`` would make an
        in-process dict a cross-layer contract.
        """
        return self._purchases.get(purchase_id)

    def complete_purchase(self, purchase_id: str) -> bool:
        p = self._purchases.get(purchase_id)
        if not p:
            return False
        p.status = "completed"
        self._licenses.setdefault(p.buyer_id, set()).add(p.strategy_id)
        return True

    def has_strategy_license(self, buyer_id: str, strategy_id: str) -> bool:
        return strategy_id in self._licenses.get(buyer_id, set())

    def add_review(self, user_id: str, strategy_id: str, rating: int, title: str, content: str) -> _Review | None:
        s = self._strategies.get(strategy_id)
        if not s:
            return None
        r = _Review(
            review_id=str(_uuid.uuid4()),
            user_id=user_id,
            strategy_id=strategy_id,
            rating=rating,
            title=title,
            content=content,
        )
        s._reviews.append(r)
        s.avg_rating = sum(rv.rating for rv in s._reviews) / len(s._reviews)
        self._reviews[r.review_id] = r
        return r

    def search_strategies(
        self,
        query=None,
        category=None,
        min_price=None,
        max_price=None,
        tags=None,
        min_rating=None,
        sort_by="popular",
        limit: int = 20,
        offset: int = 0,
    ) -> list:
        results = [s for s in self._strategies.values() if s.status == StrategyStatus.APPROVED]
        if query:
            q = query.lower()
            results = [s for s in results if q in s.name.lower() or q in s.description.lower()]
        if category is not None:
            results = [s for s in results if s.category == category]
        if min_price is not None:
            results = [s for s in results if s.price >= _Decimal(str(min_price))]
        if max_price is not None:
            results = [s for s in results if s.price <= _Decimal(str(max_price))]
        if tags:
            results = [s for s in results if any(t in s.tags for t in tags)]
        return results[offset : offset + limit]

    def get_featured_strategies(self, limit: int = 10) -> list:
        """Return top-rated approved strategies."""
        results = [s for s in self._strategies.values() if s.status == StrategyStatus.APPROVED]
        results.sort(key=lambda s: getattr(s, "rating", 0), reverse=True)
        return results[:limit]

    def get_marketplace_stats(self) -> dict:
        """Return aggregate marketplace statistics."""
        strategies = list(self._strategies.values())
        approved = [s for s in strategies if s.status == StrategyStatus.APPROVED]
        return {
            "total_strategies": len(strategies),
            "approved_strategies": len(approved),
            "total_purchases": len(self._purchases),
            "total_reviews": len(self._reviews),
        }

    # ── Test-compatible API ───────────────────────────────────────────────────

    def list_strategy(
        self,
        listing_or_creator_id=None,
        name: str = "",
        description: str = "",
        category=None,
        price=0,
        tags=None,
        creator_id: str | None = None,
    ) -> _StrategyListing | dict[str, str]:
        """Accept either a StrategyListing object or keyword args."""
        # Resolve creator_id from positional arg or keyword
        if creator_id is None and listing_or_creator_id is not None:
            if hasattr(listing_or_creator_id, "id"):
                # Called with a StrategyListing object
                obj = listing_or_creator_id
                sid = obj.id or str(_uuid.uuid4())
                s = _StrategyListing(
                    strategy_id=sid,
                    creator_id=getattr(obj, "creator_id", ""),
                    name=getattr(obj, "name", name),
                    description=getattr(obj, "description", description),
                    category=category or StrategyCategory.TREND_FOLLOWING,
                    price=_Decimal(str(getattr(obj, "price", price))),
                    tags=tags or [],
                )
                s.status = StrategyStatus.APPROVED
                self._strategies[sid] = s
                return {"status": "active", "id": sid}
            creator_id = listing_or_creator_id

        # Keyword / positional creator_id form
        cid = creator_id or ""
        sid = str(_uuid.uuid4())
        s = _StrategyListing(
            strategy_id=sid,
            creator_id=cid,
            name=name,
            description=description,
            category=category or StrategyCategory.TREND_FOLLOWING,
            price=_Decimal(str(price)),
            tags=tags or [],
        )
        self._strategies[sid] = s
        return s

    def get_strategy(self, strategy_id: str) -> "_StrategyListing | None":
        """Return a strategy listing by ID, or None if not found."""
        return self._strategies.get(strategy_id)

    def get_strategy_reviews(self, strategy_id: str, limit: int = 10) -> list:
        """Return reviews for a strategy, newest first, up to limit."""
        reviews = [r for r in self._reviews.values() if r.strategy_id == strategy_id]
        return reviews[:limit]

    def get_all_listings(self) -> dict:
        """Return all strategy IDs mapped to their listing objects."""
        return {sid: s for sid, s in self._strategies.items()}

    def validate_strategy(self, code: str) -> bool:
        """Validate strategy code. Raises ValueError on syntax errors."""
        import ast

        try:
            ast.parse(code)
        except SyntaxError as e:
            raise ValueError(f"Invalid strategy code: {e}") from e
        return True

    def seed_default_strategies(self) -> int:
        """
        Populate the catalogue with HOPEFX's official built-in strategies.

        Idempotent: strategies use stable IDs, so re-seeding (e.g. after a
        restart) never creates duplicates. Listings carry honest metadata only —
        no fabricated performance, ratings, or subscriber counts. Performance
        fields stay null until populated from real backtests, and ratings start
        at zero because these are freshly listed.
        """
        seeded = 0
        for spec in _OFFICIAL_STRATEGIES:
            sid = spec["strategy_id"]
            if sid in self._strategies:
                continue
            listing = _StrategyListing(
                strategy_id=sid,
                creator_id="hopefx-official",
                name=spec["name"],
                description=spec["description"],
                category=spec["category"],
                price=_Decimal(str(spec["price"])),
                tags=spec["tags"],
                license_type=spec["license_type"],
            )
            listing.status = StrategyStatus.APPROVED
            self._strategies[sid] = listing
            seeded += 1
        if seeded:
            logger.info("StrategyMarketplace: seeded %d official strategies", seeded)
        return seeded


# ── Official HOPEFX strategy catalogue ────────────────────────────────────────
# Real, shippable strategies the platform actually runs. Metadata is honest:
# no invented track records. Stable IDs keep deep links and licences valid.
_OFFICIAL_STRATEGIES: list[dict] = [
    {
        "strategy_id": "official-golden-cross",
        "name": "Golden Cross Trend",
        "description": (
            "Classic moving-average crossover for XAU/USD. Goes long when the "
            "fast MA crosses above the slow MA and flat/short on the reverse — a "
            "robust trend-following baseline. Free to use."
        ),
        "category": StrategyCategory.TREND_FOLLOWING,
        "price": 0,
        "license_type": StrategyLicenseType.FREE,
        "tags": ["trend", "moving-average", "gold", "beginner"],
    },
    {
        "strategy_id": "official-rsi-reversion",
        "name": "RSI Mean Reversion",
        "description": (
            "Fades overbought/oversold extremes using RSI(14) with adaptive "
            "thresholds. Best in ranging regimes; pairs well with the regime "
            "filter to stand aside during strong trends."
        ),
        "category": StrategyCategory.MEAN_REVERSION,
        "price": 29,
        "license_type": StrategyLicenseType.SUBSCRIPTION,
        "tags": ["rsi", "mean-reversion", "range"],
    },
    {
        "strategy_id": "official-macd-momentum",
        "name": "MACD Momentum",
        "description": (
            "Trades MACD signal-line crossovers and histogram momentum to ride "
            "intraday and swing moves in gold. Includes a momentum filter to cut "
            "whipsaws in low-volatility sessions."
        ),
        "category": StrategyCategory.ALGORITHMIC,
        "price": 39,
        "license_type": StrategyLicenseType.SUBSCRIPTION,
        "tags": ["macd", "momentum", "algorithmic"],
    },
    {
        "strategy_id": "official-bollinger-breakout",
        "name": "Bollinger Breakout",
        "description": (
            "Captures volatility expansions: enters on closes outside the "
            "Bollinger Bands(20,2) with a volatility confirmation, targeting "
            "fast directional bursts after squeezes."
        ),
        "category": StrategyCategory.BREAKOUT,
        "price": 39,
        "license_type": StrategyLicenseType.SUBSCRIPTION,
        "tags": ["bollinger", "breakout", "volatility"],
    },
    {
        "strategy_id": "official-ml-gold-predictor",
        "name": "ML Gold Predictor",
        "description": (
            "HOPEFX's machine-learning engine: a calibrated model over 50+ price, "
            "macro and sentiment features producing a directional signal with a "
            "confidence score, gated by drift and staleness checks."
        ),
        "category": StrategyCategory.ML_BASED,
        "price": 99,
        "license_type": StrategyLicenseType.SUBSCRIPTION,
        "tags": ["ml", "ai", "macro", "sentiment", "premium"],
    },
    {
        "strategy_id": "official-nuclear-scalper",
        "name": "Nuclear Scalper",
        "description": (
            "High-frequency scalping agent that reads microstructure and order "
            "flow to take small, frequent positions. Designed for tight spreads "
            "and active sessions; risk-capped per trade."
        ),
        "category": StrategyCategory.SCALPING,
        "price": 79,
        "license_type": StrategyLicenseType.SUBSCRIPTION,
        "tags": ["scalping", "microstructure", "high-frequency"],
    },
    {
        "strategy_id": "official-swing-gold",
        "name": "Swing Gold Pro",
        "description": (
            "Multi-day swing strategy combining higher-timeframe trend with "
            "pullback entries. Fewer, higher-conviction trades for traders who "
            "don't watch the screen all day."
        ),
        "category": StrategyCategory.SWING_TRADING,
        "price": 49,
        "license_type": StrategyLicenseType.SUBSCRIPTION,
        "tags": ["swing", "multi-timeframe", "position"],
    },
    {
        "strategy_id": "official-macro-fusion",
        "name": "Macro-Fusion Day Trader",
        "description": (
            "Fuses the macro calendar and news sentiment with intraday price "
            "action, standing aside through high-impact events and trading the "
            "resolution. Intraday horizon."
        ),
        "category": StrategyCategory.DAY_TRADING,
        "price": 59,
        "license_type": StrategyLicenseType.SUBSCRIPTION,
        "tags": ["macro", "news", "intraday", "fusion"],
    },
]


# Module-level singleton — seeded with the official catalogue so the marketplace
# is populated out of the box. Fresh StrategyMarketplace() instances (e.g. in
# tests) stay empty.
strategy_marketplace = StrategyMarketplace()
strategy_marketplace.seed_default_strategies()


@dataclass
class StrategyPerformance:
    """Performance metrics for a marketplace strategy."""

    strategy_id: str
    total_return: float = 0.0
    sharpe_ratio: float = 0.0
    max_drawdown: float = 0.0
    win_rate: float = 0.0
    total_trades: int = 0
    avg_trade_duration_hours: float = 0.0
    calmar_ratio: float = 0.0
    profit_factor: float = 0.0
    period_days: int = 90
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
