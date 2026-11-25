# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
HOPEFX Database Models
Complete SQLAlchemy models for all entities
"""

import enum
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, cast

UTC = timezone.utc


def _utcnow() -> datetime:
    """Return current UTC time as timezone-aware datetime."""
    return datetime.now(UTC)


logger = logging.getLogger(__name__)

try:
    from sqlalchemy import (
        BigInteger,
        Boolean,
        CheckConstraint,
        Column,
        DateTime,
        Enum,
        Float,
        ForeignKey,
        Index,
        Integer,
        Numeric,
        String,
        Text,
        TypeDecorator,
        UniqueConstraint,
    )
    from sqlalchemy.sql import func

    from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker, validates  # noqa: F401  # pylint: disable=unused-import

    SQLALCHEMY_AVAILABLE = True
except ImportError:
    SQLALCHEMY_AVAILABLE = False
    _MISSING_MSG = (
        "CRITICAL DEPENDENCY MISSING: SQLAlchemy is not installed. "
        "All database persistence (trades, orders, audit trail, user accounts) "
        "is DISABLED. Fix with: pip install 'sqlalchemy>=2.0' "
        "or: pip install -r requirements.txt"
    )
    raise RuntimeError(_MISSING_MSG) from None


class Base(DeclarativeBase):
    """Typed declarative base shared by all SQLAlchemy models."""


# An auto-incrementing surrogate primary key that works on both backends.
#
# ``Column(PKBigInt, primary_key=True)`` is fine on PostgreSQL — Alembic and
# ``create_all`` emit BIGSERIAL and the value is generated server-side. On
# SQLite it is not: only a column declared exactly ``INTEGER PRIMARY KEY`` is
# an alias for the implicit ``rowid`` and auto-populates. ``BIGINT PRIMARY KEY``
# is an ordinary column, so every insert that omits ``id`` fails with
# ``NOT NULL constraint failed: <table>.id``.
#
# Twelve tables were declared that way, including ``audit_log``,
# ``wallet_transactions`` and ``system_events``, so on any SQLite-backed
# deployment — which is the dev default and what CI boots — none of them could
# be written to. The three call sites found doing so all caught the
# IntegrityError and carried on: the superadmin audit writer logs "action still
# executed", and the ML training/A-B persistence logs at debug. So a compliance
# audit log silently stopped appending, and nobody was told.
#
# ``with_variant`` keeps BIGINT on PostgreSQL (an audit log should not be
# capped at 2^31) while emitting the rowid-aliasing INTEGER on SQLite.
# ``audit_log`` had previously been patched to plain ``Integer`` to work around
# this, which fixed SQLite by narrowing the column on PostgreSQL too; it uses
# this type now like everything else.
PKBigInt = BigInteger().with_variant(Integer, "sqlite")


class TradeStatus(enum.Enum):
    PENDING = "pending"
    OPEN = "open"
    CLOSED = "closed"
    CANCELLED = "cancelled"
    ERROR = "error"


class OrderSide(enum.Enum):
    BUY = "buy"
    SELL = "sell"


class OrderType(enum.Enum):
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"
    STOP_LIMIT = "stop_limit"


class TradeSide(TypeDecorator):
    """``trades.side`` — the ``orderside`` ENUM('BUY', 'SELL'), normalised on bind.

    The migrations (``1b0666c43575``) create this column as the PostgreSQL enum
    ``orderside``; the model declared ``String(20)`` with a
    ``server_default="unknown"`` that no migration ever created and the enum
    could never hold. Every writer then failed against a migrated database in
    its own way — a raw ``OrderSide`` member (``can't adapt type``), lowercase
    ``'buy'`` (``invalid input value for enum orderside``), even literal
    ``'BUY'`` in a batched insert (SQLAlchemy cast the parameter to VARCHAR,
    and PostgreSQL will not assign VARCHAR to an enum column).

    One vocabulary, enforced here for every ORM and Core write, and for every
    comparison in a query: :func:`core.side.normalise_side` maps each accepted
    spelling to ``'BUY'`` / ``'SELL'`` and raises on anything else — a trade is
    never recorded with a guessed direction. Reads return the stored string.
    ``create_all()`` on PostgreSQL emits the same ``orderside`` type the
    migrations do (shared with ``orders.side``).
    """

    impl = Enum
    cache_ok = True

    def __init__(self) -> None:
        super().__init__("BUY", "SELL", name="orderside")

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        from core.side import normalise_side

        return normalise_side(value)


class SignalSource(enum.Enum):
    TREND_FOLLOWING = "trend_following"
    MEAN_REVERSION = "mean_reversion"
    BREAKOUT = "breakout"
    MANUAL = "manual"
    STOP_LOSS = "stop_loss"
    TAKE_PROFIT = "take_profit"


class Trade(Base):
    """Trade record"""

    __tablename__ = "trades"

    id = Column(Integer, primary_key=True)
    trade_id = Column(String(50), unique=True, nullable=True, index=True)
    # Idempotency key — LATENT, not live. Migration b2c3d4e5f6a7 added the
    # UNIQUE constraint, and this comment used to say it "prevents duplicate
    # fills on network retry". It cannot, today: no production writer sets the
    # column. Both paths that insert here — brokers/__init__.py
    # ::_persist_trade_record and brokers/paper_trading.py — persist a CLOSED
    # trade after the fact and leave this NULL, and nothing calls
    # TradeRepository.get_by_client_order_id. A UNIQUE column that is always
    # NULL admits unlimited rows (measured: 500 inserts, 500 NULLs, 0 refusals).
    # The engine→broker hop is actually guarded by the write-ahead intent
    # journal in execution/trade_executor.py::_journal_intent (S7-02), pinned by
    # tests/unit/test_trade_executor_comprehensive.py::TestOrderIntentJournal.
    # Keep the constraint — it is a correct statement of intent and costs
    # nothing — but do not count it as a control until a writer populates it.
    client_order_id = Column(String(100), unique=True, nullable=True, index=True)
    account_id = Column(Integer, ForeignKey("accounts.id", ondelete="CASCADE"), nullable=True, index=True)
    # user_id links trades directly to the auth user without requiring an Account row.
    # Populated on trade creation; used by _query_trades() for per-user history.
    user_id = Column(String(100), nullable=True, index=True)
    symbol = Column(String(20), nullable=False, index=True)
    side: Mapped[str] = mapped_column(TradeSide(), nullable=False)  # 'BUY' | 'SELL' — see TradeSide
    trade_type = Column(String(20), nullable=True)

    # Entry
    entry_time = Column(DateTime, default=_utcnow)
    entry_price = Column(Float, nullable=False, server_default="0.0")
    entry_quantity = Column(Float, nullable=False, server_default="0.0")
    size = Column(Float, nullable=True)  # alias for entry_quantity
    timestamp = Column(DateTime, nullable=True)

    # Exit
    exit_time = Column(DateTime, nullable=True)
    exit_price = Column(Float, nullable=True)
    exit_quantity = Column(Float, nullable=True)

    # P&L
    realized_pnl = Column(Float, default=0.0)
    unrealized_pnl = Column(Float, default=0.0)
    commission = Column(Float, default=0.0)
    swap = Column(Float, default=0.0)
    total_pnl = Column(Float, default=0.0)

    # Risk
    stop_loss = Column(Float, nullable=True)
    take_profit = Column(Float, nullable=True)
    risk_reward_ratio = Column(Float, nullable=True)

    # Strategy
    strategy = Column(String(50), nullable=True)
    signal_source: Mapped[SignalSource | None] = mapped_column(Enum(SignalSource), nullable=True)
    signal_strength = Column(Float, nullable=True)

    # Status
    status: Mapped[TradeStatus | None] = mapped_column(Enum(TradeStatus), default=TradeStatus.PENDING, nullable=True)
    is_open = Column(Boolean, default=True)

    # Metadata
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)
    notes = Column(Text, nullable=True)

    # Relationships
    orders = relationship("Order", back_populates="trade", lazy="dynamic")
    signals = relationship("Signal", back_populates="trade", lazy="dynamic")
    account = relationship(
        "Account",
        back_populates="trades",
        primaryjoin="Trade.account_id == Account.id",
        foreign_keys="[Trade.account_id]",
    )

    def __repr__(self):
        return f"<Trade({self.trade_id}, {self.symbol}, {self.side}, PnL={self.total_pnl})>"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "trade_id": self.trade_id,
            "symbol": self.symbol,
            "side": self.side,
            "entry_price": self.entry_price,
            "entry_quantity": self.entry_quantity,
            "exit_price": self.exit_price,
            "realized_pnl": self.realized_pnl,
            "status": self.status.value if self.status is not None else None,
            "is_open": self.is_open,
        }


class Order(Base):
    """Order record"""

    __tablename__ = "orders"

    id = Column(Integer, primary_key=True)
    order_id = Column(String(50), unique=True, nullable=False, index=True)
    # Idempotency key — LATENT, as on Trade above, and more so: nothing in
    # production imports this model at all, so no row is ever written here by
    # the trading engine. "Set by the trading engine before the first
    # submission attempt" described an intent, never a code path.
    client_order_id = Column(String(100), unique=True, nullable=True, index=True)
    # Owning user. The COLUMN has existed since migration o1p2q3r4s5t6, which
    # added it and indexed it — but this model never declared it, so the ORM had
    # no attribute to filter on and GET /api/trading/orders returned the shared
    # engine's whole book to every caller. The schema was right; the model was
    # blind to it.
    #
    # No ForeignKey: o1p2q3r4s5t6 added the column without one ("SQLite does not
    # support ADD COLUMN with constraints"), and declaring a constraint the
    # database does not have is how model and schema drift apart. Nullable
    # because rows written before that migration cannot be attributed
    # retroactively — core.tenancy treats an order with no user_id as belonging
    # to nobody and hides it rather than showing it to everybody.
    #
    # index=True is deliberately absent: the index is declared explicitly below
    # as idx_orders_user_id, matching the name Alembic already created. Both
    # would produce two indexes on the same column.
    user_id = Column(String(36), nullable=True)
    # FIX: add FK + ondelete so orphaned orders are cleaned up when Account is deleted.
    account_id = Column(Integer, ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True, index=True)
    # FIX: add ondelete so orphaned orders are cleaned up when Trade is deleted.
    trade_id = Column(String(50), ForeignKey("trades.trade_id", ondelete="SET NULL"), nullable=True, index=True)
    symbol = Column(String(20), nullable=False, index=True)

    # Order details
    side: Mapped[OrderSide] = mapped_column(Enum(OrderSide), nullable=False)
    order_type: Mapped[OrderType] = mapped_column(Enum(OrderType), nullable=False)
    quantity = Column(Float, nullable=False)
    price = Column(Float, nullable=True)  # For limit orders
    stop_price = Column(Float, nullable=True)  # For stop orders

    # Execution
    filled_quantity = Column(Float, default=0.0)
    average_fill_price = Column(Float, nullable=True)
    commission = Column(Float, default=0.0)
    slippage = Column(Float, default=0.0)

    # Timing
    created_at = Column(DateTime, default=_utcnow)
    submitted_at = Column(DateTime, nullable=True)
    filled_at = Column(DateTime, nullable=True)
    cancelled_at = Column(DateTime, nullable=True)

    # Status
    # The COLUMN has existed since migration o1p2q3r4s5t6, which added it with
    # server_default="pending" and indexed it as idx_orders_status — but this
    # model never declared it, so nothing could ever read or set it and every
    # row in every migrated database carries "pending" forever. Same shape as
    # the user_id drift documented above: the schema was right, the model was
    # blind to it. Declared here rather than dropped from the schema, because
    # dropping a column on a production database is irreversible.
    #
    # server_default matches what the database already has, so rows written by
    # code that does not set it keep the value they have always had.
    #
    # index=True is deliberately absent: idx_orders_status already exists, and
    # both would produce two indexes on one column.
    status = Column(String(20), nullable=False, server_default="pending")
    is_filled = Column(Boolean, default=False)
    is_cancelled = Column(Boolean, default=False)
    rejection_reason = Column(Text, nullable=True)

    # Broker info
    broker_order_id = Column(String(100), nullable=True)
    broker = Column(String(50), nullable=True)

    # Relationships
    trade = relationship(
        "Trade",
        back_populates="orders",
        foreign_keys="[Order.trade_id]",
    )
    account = relationship(
        "Account",
        back_populates="orders",
        primaryjoin="Order.account_id == Account.id",
        foreign_keys="[Order.account_id]",
    )

    def to_dict(self) -> dict:
        return {
            "order_id": self.order_id,
            "symbol": self.symbol,
            "side": self.side.value,
            "type": self.order_type.value,
            "quantity": self.quantity,
            "filled_quantity": self.filled_quantity,
            "average_fill_price": self.average_fill_price,
            "is_filled": self.is_filled,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Signal(Base):
    """Trading signal record"""

    __tablename__ = "signals"

    id = Column(Integer, primary_key=True)
    signal_id = Column(String(50), unique=True, nullable=False)

    # Signal details
    symbol = Column(String(20), nullable=False, index=True)
    action = Column(String(10), nullable=False)  # buy, sell, close
    strategy = Column(String(50), nullable=False)
    source: Mapped[SignalSource] = mapped_column(Enum(SignalSource), nullable=False)

    # Prices
    entry_price = Column(Float, nullable=True)
    stop_loss = Column(Float, nullable=True)
    take_profit = Column(Float, nullable=True)

    # Strength and metadata
    strength = Column(Float, nullable=True)
    confidence = Column(Float, nullable=True)
    metadata_json = Column(Text, nullable=True)  # JSON string

    # Execution
    executed = Column(Boolean, default=False)
    # FIX: add ondelete so orphaned signals are cleaned up when Trade is deleted.
    trade_id = Column(String(50), ForeignKey("trades.trade_id", ondelete="SET NULL"), nullable=True)
    execution_time = Column(DateTime, nullable=True)

    # Timing
    generated_at = Column(DateTime, default=_utcnow)
    expired_at = Column(DateTime, nullable=True)

    # Relationships
    trade = relationship("Trade", back_populates="signals")

    def to_dict(self) -> dict:
        return {
            "signal_id": self.signal_id,
            "symbol": self.symbol,
            "action": self.action,
            "strategy": self.strategy,
            "strength": self.strength,
            "executed": self.executed,
            "generated_at": self.generated_at.isoformat() if self.generated_at else None,
        }


class AccountSnapshot(Base):
    """Periodic account snapshot"""

    __tablename__ = "account_snapshots"

    id = Column(PKBigInt, primary_key=True)
    timestamp = Column(DateTime, default=_utcnow, index=True)

    # Balance
    balance = Column(Float, nullable=False)
    equity = Column(Float, nullable=False)
    margin_used = Column(Float, default=0.0)
    free_margin = Column(Float, default=0.0)

    # P&L
    realized_pnl = Column(Float, default=0.0)
    unrealized_pnl = Column(Float, default=0.0)
    daily_pnl = Column(Float, default=0.0)

    # Exposure
    open_positions = Column(Integer, default=0)
    total_exposure = Column(Float, default=0.0)

    # Risk metrics
    current_drawdown = Column(Float, default=0.0)
    margin_level = Column(Float, nullable=True)

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "balance": self.balance,
            "equity": self.equity,
            "open_positions": self.open_positions,
            "current_drawdown": self.current_drawdown,
        }


class MarketData(Base):
    """Historical market data storage"""

    __tablename__ = "market_data"

    id = Column(PKBigInt, primary_key=True)
    symbol = Column(String(20), nullable=False, index=True)
    timeframe = Column(String(10), nullable=False, index=True)
    timestamp = Column(DateTime, nullable=False, index=True)

    # OHLCV
    open = Column(Float, nullable=False)
    high = Column(Float, nullable=False)
    low = Column(Float, nullable=False)
    close = Column(Float, nullable=False)
    volume = Column(Float, default=0.0)

    # Additional metrics
    spread = Column(Float, nullable=True)
    tick_count = Column(Integer, nullable=True)

    # Create composite index
    __table_args__ = (Index("idx_symbol_timeframe_timestamp", "symbol", "timeframe", "timestamp"),)


class SystemEvent(Base):
    """System events and logs"""

    __tablename__ = "system_events"

    id = Column(PKBigInt, primary_key=True)
    timestamp = Column(DateTime, default=_utcnow, index=True)
    level = Column(String(20), nullable=False)  # DEBUG, INFO, WARNING, ERROR, CRITICAL
    component = Column(String(50), nullable=False, index=True)
    event_type = Column(String(50), nullable=False)

    # Content
    message = Column(Text, nullable=False)
    details_json = Column(Text, nullable=True)  # JSON string
    traceback = Column(Text, nullable=True)

    # Context
    trace_id = Column(String(50), nullable=True, index=True)
    session_id = Column(String(50), nullable=True)


class PerformanceMetric(Base):
    """Time-series metric samples (strategy, system, risk)."""

    __tablename__ = "performance_metric_samples"

    id = Column(PKBigInt, primary_key=True)
    timestamp = Column(DateTime, default=_utcnow, index=True)
    metric_type = Column(String(50), nullable=False, index=True)  # strategy, system, risk

    # Metric details
    name = Column(String(100), nullable=False)
    value = Column(Float, nullable=False)
    unit = Column(String(20), nullable=True)
    labels_json = Column(Text, nullable=True)  # JSON string for tags

    # Context
    symbol = Column(String(20), nullable=True, index=True)
    strategy = Column(String(50), nullable=True, index=True)


class Configuration(Base):
    """Configuration history"""

    __tablename__ = "configurations"

    id = Column(Integer, primary_key=True)
    timestamp = Column(DateTime, default=_utcnow)
    environment = Column(String(20), nullable=False)

    config_key = Column(String(100), nullable=False, index=True, unique=True)
    config_value = Column(Text, nullable=True)
    is_encrypted = Column(Boolean, default=False)

    changed_by = Column(String(100), nullable=True)
    change_reason = Column(Text, nullable=True)


class Account(Base):
    """Broker account snapshot."""

    __tablename__ = "accounts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    # FIX: cascade delete — when a User is deleted, their Accounts are deleted too.
    # Length is String(50), not String(36): the migrated schema (1b0666c43575)
    # declared accounts.user_id as VARCHAR(50) and no migration has ever
    # narrowed it. A narrower model type here is a silent truncation risk on
    # any value already wider than 36 chars — widen-only, per
    # tests/unit/test_migrated_schema_matches_models.py.
    user_id = Column(String(50), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    account_name = Column(String(100), nullable=True)
    broker = Column(String(50), nullable=True)
    account_id = Column(String(100), nullable=True)
    balance = Column(Float, nullable=True, default=0.0)
    equity = Column(Float, nullable=True)
    margin_used = Column(Float, nullable=True)
    margin_free = Column(Float, nullable=True)
    currency = Column(String(10), default="USD")
    leverage = Column(Float, nullable=True)
    snapshot_at = Column(DateTime, default=_utcnow, index=True)

    user = relationship("User", back_populates="accounts")
    trades = relationship(
        "Trade",
        back_populates="account",
        lazy="dynamic",
        primaryjoin="Account.id == foreign(Trade.account_id)",
    )
    orders = relationship(
        "Order",
        back_populates="account",
        lazy="dynamic",
        primaryjoin="Account.id == foreign(Order.account_id)",
    )
    positions = relationship(
        "Position",
        back_populates="account",
        lazy="dynamic",
        primaryjoin="Account.id == foreign(Position.account_id)",
    )


class Position(Base):
    """Open trading position."""

    __tablename__ = "positions"

    id = Column(String(50), primary_key=True, default=lambda: str(uuid.uuid4()))
    # FIX: add FK + ondelete so orphaned positions are cleaned up when Account is deleted.
    account_id = Column(Integer, ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True, index=True)
    symbol = Column(String(20), nullable=False, index=True)
    side = Column(String(10), nullable=True)
    quantity = Column(Float, nullable=True)
    size = Column(Float, nullable=True)  # alias for quantity
    entry_price = Column(Float, nullable=True)
    current_price = Column(Float, nullable=True)
    market_value = Column(Float, nullable=True)  # current market value
    unrealized_pnl = Column(Float, nullable=True)
    realized_pnl = Column(Float, default=0.0)
    stop_loss = Column(Float, nullable=True)
    take_profit = Column(Float, nullable=True)
    broker = Column(String(50), nullable=True)
    # FIX: user_id type aligned to users.id (String(36) UUID); FK added for referential integrity.
    user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    opened_at = Column(DateTime, default=_utcnow)
    closed_at = Column(DateTime, nullable=True)
    status = Column(String(20), default="open")

    account = relationship(
        "Account",
        back_populates="positions",
        primaryjoin="Position.account_id == Account.id",
        foreign_keys="[Position.account_id]",
    )


class OrderBook(Base):
    """Snapshot of order book depth at a point in time."""

    __tablename__ = "order_book_snapshots"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    symbol = Column(String(20), nullable=False, index=True)
    bids_json = Column(Text, nullable=True)  # JSON [[price, size], ...]
    asks_json = Column(Text, nullable=True)
    spread = Column(Float, nullable=True)
    mid_price = Column(Float, nullable=True)
    timestamp = Column(DateTime, default=_utcnow, nullable=False, index=True)


class AISignal(Base):
    """AI-generated trading signal stored for audit and replay."""

    __tablename__ = "ai_signals"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    symbol = Column(String(20), nullable=False, index=True)
    signal_type = Column(String(10), nullable=False)  # buy, sell, hold
    confidence = Column(Float, nullable=False)
    entry_price = Column(Float, nullable=True)
    stop_loss = Column(Float, nullable=True)
    take_profit = Column(Float, nullable=True)
    source = Column(String(100), nullable=True)  # strategy name / brain
    executed = Column(Boolean, default=False)
    order_id = Column(String(50), nullable=True)
    generated_at = Column(DateTime, default=_utcnow, index=True)
    expires_at = Column(DateTime, nullable=True)


class Prediction(Base):
    """ML model price prediction."""

    __tablename__ = "predictions"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    symbol = Column(String(20), nullable=False, index=True)
    model_name = Column(String(100), nullable=False)
    predicted_price = Column(Float, nullable=False)
    predicted_direction = Column(String(10), nullable=True)  # up, down, flat
    confidence = Column(Float, nullable=True)
    horizon_minutes = Column(Integer, nullable=True)
    actual_price = Column(Float, nullable=True)
    error_pct = Column(Float, nullable=True)
    created_at = Column(DateTime, default=_utcnow, index=True)


class CalibrationObservation(Base):
    """Durable stated-confidence observation and its eventual outcome.

    Calibration applies to any AI agent, not only price forecasts, and
    ``prediction_key`` is the idempotency identity that prevents duplicate
    resolution across workers.
    """

    __tablename__ = "calibration_observations"
    __table_args__ = (UniqueConstraint("agent", "prediction_key", name="uq_calibration_agent_key"),)

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    agent = Column(String(100), nullable=False, index=True)
    prediction_key = Column(String(200), nullable=False)
    stated = Column(Float, nullable=False)
    predicted_at = Column(DateTime, default=_utcnow, nullable=False, index=True)
    correct = Column(Boolean, nullable=True)
    #: Which model this prediction was about, when the caller knew. Nullable and
    #: NULL rather than "" on purpose: a row written before these columns existed
    #: is *unattributed*, and an empty string is a value that would compare equal
    #: to another empty string and quietly pool two models' records.
    model_version = Column(String(120), nullable=True)
    #: Digest of the feature set the model saw, when the caller knew it.
    feature_hash = Column(String(64), nullable=True)
    resolved_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_utcnow, nullable=False)


class NewsData(Base):
    """News article with sentiment score."""

    __tablename__ = "news_data"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    headline = Column(String(500), nullable=False)
    source = Column(String(100), nullable=True)
    url = Column(String(500), nullable=True)
    symbols = Column(String(200), nullable=True)  # comma-separated
    sentiment_score = Column(Float, nullable=True)  # -1.0 to 1.0
    sentiment_label = Column(String(20), nullable=True)  # positive, negative, neutral
    published_at = Column(DateTime, nullable=True, index=True)
    fetched_at = Column(DateTime, default=_utcnow)


class PerformanceMetrics(Base):
    """Strategy / backtest performance metrics snapshot."""

    __tablename__ = "performance_metrics"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    strategy_name = Column(String(100), nullable=False, index=True)
    symbol = Column(String(20), nullable=True)
    timeframe = Column(String(20), nullable=True)
    total_trades = Column(Integer, default=0)
    winning_trades = Column(Integer, default=0)
    losing_trades = Column(Integer, default=0)
    win_rate = Column(Float, nullable=True)
    total_pnl = Column(Float, default=0.0)
    max_drawdown = Column(Float, nullable=True)
    sharpe_ratio = Column(Float, nullable=True)
    profit_factor = Column(Float, nullable=True)
    avg_trade_duration_minutes = Column(Float, nullable=True)
    recorded_at = Column(DateTime, default=_utcnow, index=True)


class TimestampMixin:
    """
    Mixin that adds created_at / updated_at columns to any model.

    Works with both sync and async SQLAlchemy sessions because it uses
    server_default (database-side) rather than Python-side default callables,
    which avoids the "greenlet_spawn" error in async contexts.
    """

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class SoftDeleteMixin:
    """
    Mixin that adds soft-delete support (deleted_at timestamp).

    Rows are never physically removed; set deleted_at to mark as deleted.
    Filter with ``Model.deleted_at.is_(None)`` in queries.
    """

    deleted_at = Column(DateTime(timezone=True), nullable=True, index=True)

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None


class TickData(Base):
    """
    Sub-millisecond tick data storage.

    Schema is designed for TimescaleDB hypertable partitioning on ts_ns.
    When TimescaleDB is not available the table works as a plain PostgreSQL
    or SQLite table with the composite index providing equivalent query
    performance for moderate data volumes.

    TimescaleDB setup (run once after CREATE TABLE):
        SELECT create_hypertable('tick_data', 'ts_ns',
            chunk_time_interval => 86400000000000,  -- 1 day in ns
            if_not_exists => TRUE);
        SELECT add_compression_policy('tick_data', INTERVAL '7 days');

    The ts_ns column stores nanosecond-epoch integers so that:
      - Ordering is exact (no floating-point rounding)
      - TimescaleDB can partition on it directly
      - Python time.time_ns() maps directly without conversion
    """

    __tablename__ = "tick_data"
    __table_args__ = (
        # Primary query pattern: latest N ticks for a symbol
        Index("idx_tick_data_symbol_ts_ns", "symbol", "ts_ns", postgresql_using="brin"),
        # Range queries: ticks between two timestamps
        Index("idx_tick_data_ts_ns", "ts_ns"),
        # Source-specific queries (feed health, per-source analytics)
        Index("idx_tick_data_source_ts_ns", "source", "ts_ns"),
    )

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    # Nanosecond epoch — use time.time_ns() when inserting
    ts_ns = Column(BigInteger, nullable=False, index=True)
    symbol = Column(String(20), nullable=False, index=True)
    bid = Column(Float, nullable=False)
    ask = Column(Float, nullable=False)
    # mid and spread are computed columns in TimescaleDB; stored here for
    # compatibility with plain PostgreSQL / SQLite.
    mid = Column(Float, nullable=True)
    spread = Column(Float, nullable=True)
    last_price = Column(Float, nullable=True)
    volume = Column(Float, nullable=True, default=0.0)
    # Legacy datetime column — kept for backward compatibility with existing
    # queries that filter on timestamp.  New code should use ts_ns.
    timestamp = Column(DateTime(timezone=True), default=_utcnow, nullable=False, index=True)
    source = Column(String(50), nullable=True, index=True)
    # Quality flag: good | stale | suspect | rejected
    # "unknown", not "good": a row inserted without an assessment must not
    # claim one. DataQualityEngine is what turns this into a grade.
    quality = Column(String(20), nullable=True, default="unknown")
    # Confidence score from multi-source consensus (0.0–1.0).
    # None, not 1.0, for the same reason `quality` is "unknown": a row inserted
    # without a consensus computation must not claim perfect confidence in a
    # second field after the first one stopped claiming it. The repository
    # signature moved with u1v2w3x4y5z6; this column did not, and the two
    # disagreeing is worse than either default alone.
    confidence = Column(Float, nullable=True, default=None)
    # Lineage ID links back to DataLineageStore record
    lineage_id = Column(String(36), nullable=True, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "ts_ns": self.ts_ns,
            "symbol": self.symbol,
            "bid": self.bid,
            "ask": self.ask,
            "mid": self.mid if self.mid is not None else (self.bid + self.ask) / 2.0,
            "spread": self.spread if self.spread is not None else self.ask - self.bid,
            "volume": self.volume,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "source": self.source,
            "quality": self.quality,
            "confidence": self.confidence,
            "lineage_id": self.lineage_id,
        }

    @classmethod
    def from_gold_tick(cls, tick: "Any") -> "TickData":
        """Construct a TickData row from a data_layer.types.GoldTick."""

        return cls(
            ts_ns=int(tick.timestamp.timestamp() * 1_000_000_000),
            symbol=tick.symbol,
            bid=tick.bid,
            ask=tick.ask,
            mid=tick.mid,
            spread=tick.spread,
            volume=0.0,
            timestamp=tick.timestamp,
            source=str(tick.source),
            quality=str(tick.quality),
            confidence=tick.confidence,
            lineage_id=tick.lineage_id,
        )


class WalletTransaction(Base):
    """Persistent wallet transaction ledger — replaces in-memory dict."""

    __tablename__ = "wallet_transactions"

    id = Column(PKBigInt, primary_key=True)
    transaction_id = Column(String(50), unique=True, nullable=False, index=True)
    user_id = Column(String(50), nullable=False, index=True)
    transaction_type = Column(String(30), nullable=False)  # deposit, withdrawal, fee, commission
    amount = Column(Numeric(18, 2), nullable=False)
    balance_after = Column(Numeric(18, 2), nullable=False)
    currency = Column(String(10), default="USD")
    reference = Column(String(100), nullable=True)  # external payment ref
    status = Column(String(20), default="completed")  # pending, completed, failed
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_utcnow, index=True)

    __table_args__ = (
        # One external payment moves money once.
        #
        # Stripe delivers webhooks AT LEAST once — retries and replays are
        # normal — so a repeated `payment_intent.succeeded` must not credit
        # twice. `transaction_id` is unique but generated per call, so it
        # deduplicates nothing; the key that identifies the PAYMENT is the
        # provider's id, carried here as `reference` (e.g. "stripe:pi_123").
        #
        # This is a database constraint rather than a read-then-write check in
        # Python because that check races: two concurrent deliveries of the same
        # event both read "not present" and both credit. See ADR 0021.
        #
        # NULL references stay unconstrained — every internal movement has one,
        # and both PostgreSQL and SQLite treat NULLs as distinct — so this
        # applies only to rows that name an external payment.
        UniqueConstraint("user_id", "reference", name="uq_wallet_txn_user_reference"),
    )


class AuditLogEntry(Base):
    """Persistent, append-only audit log — replaces in-memory list."""

    __tablename__ = "audit_log"

    # Was plain ``Integer``: that did fix the SQLite insert failure, but the
    # comment justifying it ("maps to BIGINT in PostgreSQL via dialect") is not
    # true — sa.Integer emits INTEGER on PostgreSQL, capping an append-only
    # audit log at 2^31 rows. ``PKBigInt`` gets both: BIGINT on PostgreSQL,
    # rowid-aliasing INTEGER on SQLite.
    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    sequence_number = Column(BigInteger, nullable=False, index=True)
    timestamp = Column(DateTime, default=_utcnow, nullable=False, index=True)
    # created_at mirrors timestamp for query compatibility with the superadmin audit API.
    created_at = Column(DateTime, default=_utcnow, nullable=False, index=True)
    level = Column(String(20), nullable=False)  # INFO, COMPLIANCE, CRITICAL
    category = Column(String(30), nullable=False)  # ORDER, RISK, KYC, SYSTEM
    actor = Column(String(100), nullable=False)  # user_id or system component
    action = Column(String(200), nullable=False)
    data_json = Column(Text, nullable=True)  # JSON payload
    hash_chain = Column(String(64), nullable=False)  # tamper-evident chain
    # Fields required by the superadmin audit/security APIs.
    event_type = Column(String(100), nullable=True, index=True)
    user_id = Column(String(100), nullable=True, index=True)
    detail = Column(Text, nullable=True)
    ip_address = Column(String(45), nullable=True)


class ApprovalRecord(Base):
    """Durable authorized-scan approval state.

    The JSON store's record is represented as scalar columns here.  The check
    list remains ordered in ``checks_json`` without depending on a backend-
    specific JSON type, while state and actor/timestamp fields stay queryable.
    """

    __tablename__ = "approval_records"
    __table_args__ = (
        CheckConstraint(
            "state IN ('pending', 'approved', 'consumed', 'expired', 'rejected', 'revoked')",
            name="ck_approval_records_state",
        ),
    )

    approval_id = Column(String(36), primary_key=True)
    host = Column(String(255), nullable=False, index=True)
    checks_json = Column(Text, nullable=False)
    state = Column(String(20), nullable=False, index=True)
    requested_by = Column(String(128), nullable=False, index=True)
    requested_at = Column(DateTime(timezone=True), nullable=False)
    note = Column(Text, nullable=False, server_default="")
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    approved_by = Column(String(128), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    approval_note = Column(Text, nullable=True)
    rejected_by = Column(String(128), nullable=True)
    rejected_at = Column(DateTime(timezone=True), nullable=True)
    rejection_note = Column(Text, nullable=True)
    used_at = Column(DateTime(timezone=True), nullable=True)
    used_by = Column(String(128), nullable=True)
    run_id = Column(String(128), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


class ApprovalRevocation(Base):
    """Durable, append-only revocation state for an approval record."""

    __tablename__ = "approval_revocations"
    __table_args__ = (UniqueConstraint("approval_id", name="uq_approval_revocations_approval_id"),)

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    approval_id = Column(
        String(36),
        ForeignKey("approval_records.approval_id", ondelete="CASCADE"),
        nullable=False,
    )
    revoked_by = Column(String(128), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=False)
    reason = Column(Text, nullable=False)


class LedgerTransaction(Base):
    """Immutable double-entry financial transaction.

    This is the authoritative financial source of truth for HOPEFX.
    Every monetary movement — deposits, withdrawals, trade settlements,
    fees, commissions, adjustments — is recorded here as a transaction
    with one or more double-entry lines.

    Invariants enforced:
    - A: Ledger integrity — sum of debit entries == sum of credit entries
      for every transaction, by currency.
    - C: Immutability — posted transactions are never updated or deleted;
      corrections use reversing/adjusting entries with a reference to
      the original transaction.
    - F: Idempotency — `idempotency_key` is unique per account.
    """

    __tablename__ = "ledger_transactions"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'posted', 'reversed')", name="ck_ledger_txn_status"),
        UniqueConstraint("account_id", "idempotency_key", name="uq_ledger_txn_idempotency"),
    )

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    transaction_id = Column(String(36), unique=True, nullable=False, index=True)
    account_id = Column(String(50), nullable=False, index=True)
    reference = Column(String(120), nullable=True, index=True)  # e.g. "order:123", "stripe:pi_123"
    idempotency_key = Column(String(120), nullable=True)  # deduplication key
    status = Column(String(20), nullable=False, default="pending", index=True)
    currency = Column(String(10), nullable=False, default="USD")
    description = Column(String(200), nullable=True)
    created_by = Column(String(100), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False, index=True)
    posted_at = Column(DateTime(timezone=True), nullable=True)
    reversed_by = Column(String(36), nullable=True, index=True)  # transaction_id of reversing entry


#: The ledger's chart of accounts.
#:
#: `account_id` on a ledger row identifies WHOSE book the row belongs to (a
#: trading account, a customer). It never identified WHICH PART of the book, so
#: a debit and its matching credit sat side by side under one key and any
#: balance summed to zero by construction. These are the parts.
#:
#: A double-entry transaction moves value BETWEEN two of these, which is what
#: makes a per-account balance computable at all.
LEDGER_ACCOUNTS: tuple[str, ...] = (
    "trading_capital",  # the money committed to trading
    "position_margin",  # margin reserved while a position is open
    "realized_pnl",  # closed profit and loss
    "commission",  # fees paid to the venue
    "fees",  # platform and other fees
    "deposits",  # external money in
    "withdrawals",  # external money out
    "suspense",  # an entry we cannot classify — never silently guessed
)

#: Rows written before the ledger had an account dimension.
#:
#: The backfill cannot know which side of the old pair was capital and which was
#: margin: both were stamped with the same `account_id` and the distinction lived
#: only in the memo text. Guessing from a memo would manufacture an audit trail
#: that looks reconciled and is not. These rows are therefore marked
#: `unclassified`, they are excluded from per-account balances, and reconciliation
#: reports them as an explicit gap.
UNCLASSIFIED_LEDGER_ACCOUNT = "unclassified"


class LedgerEntry(Base):
    """Double-entry line within a LedgerTransaction.

    Each transaction has at least two entries: one debit, one credit,
    in the same currency. The sum of debit amounts must equal the sum
    of credit amounts for every transaction.

    An entry names two things, and conflating them was a defect
    ----------------------------------------------------------
    ``account_id``  — whose book this belongs to.
    ``ledger_account`` — which part of that book moved.

    Before ``ledger_account`` existed, every entry in a balanced pair carried the
    same ``account_id`` and there was no second dimension, so
    ``get_account_balance`` summed credits-minus-debits over both sides and got
    exactly zero for every real transaction. The balance was not merely wrong; it
    was structurally incapable of being right.
    """

    __tablename__ = "ledger_entries"
    __table_args__ = (
        CheckConstraint("entry_type IN ('debit', 'credit')", name="ck_ledger_entry_type"),
        CheckConstraint("amount >= 0", name="ck_ledger_entry_amount_nonneg"),
        # Enforced in the database, not only in Python: a balance is only
        # meaningful if every row names its part of the book.
        CheckConstraint(
            "ledger_account IN ("
            + ", ".join(f"'{a}'" for a in LEDGER_ACCOUNTS)
            + f", '{UNCLASSIFIED_LEDGER_ACCOUNT}')",
            name="ck_ledger_entry_ledger_account",
        ),
    )

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    entry_id = Column(String(36), unique=True, nullable=False, index=True)
    transaction_id = Column(
        String(36),
        ForeignKey("ledger_transactions.transaction_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    account_id = Column(String(50), nullable=False, index=True)
    #: Which part of ``account_id``'s book this line moves. See LEDGER_ACCOUNTS.
    ledger_account = Column(
        String(32),
        nullable=False,
        default="suspense",
        server_default="suspense",
        index=True,
    )
    entry_type = Column(String(10), nullable=False)  # 'debit' or 'credit'
    amount = Column(Numeric(20, 8), nullable=False)  # exact decimal, never float
    currency = Column(String(10), nullable=False, default="USD")
    memo = Column(String(200), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)


class UnconfirmedFillTrace(Base):
    """A fill the venue executed and the books could not record.

    The database copy of `finance.fill_posting`'s JSONL trace, so reconciliation
    on any host sees it. The JSONL is written first and remains the trace that
    survives a database that cannot be written; this row is best effort.
    `resolved_at` is set when the fill is later posted; nothing is deleted.
    """

    __tablename__ = "unconfirmed_fill_traces"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    trace_id = Column(String(32), unique=True, nullable=False, index=True)
    account_id = Column(String(50), nullable=False, index=True)
    order_ref = Column(String(120), nullable=False, default="")
    symbol = Column(String(32), nullable=True)
    side = Column(String(8), nullable=True)
    quantity = Column(String(40), nullable=True)  # exact text as traced, never a float
    price = Column(String(40), nullable=True)
    reason = Column(Text, nullable=True)
    recorded_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    resolved_by = Column(String(120), nullable=True)
    resolution_source = Column(String(200), nullable=True)


class BrokerSnapshot(Base):
    """Broker-reported account state, for reconciliation.

    The broker is authoritative for what it reports about its own account.
    HOPEFX is authoritative for its internal records. This table stores
    the broker's reported balances so they can be compared with internal
    ledger state using consistent timestamps, currencies, and account scope.
    """

    __tablename__ = "broker_snapshots"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    snapshot_id = Column(String(36), unique=True, nullable=False, index=True)
    account_id = Column(String(50), nullable=False, index=True)
    broker_name = Column(String(50), nullable=False)  # e.g. "oanda", "ibkr"
    reported_equity = Column(Numeric(20, 8), nullable=False)
    reported_balance = Column(Numeric(20, 8), nullable=False)
    reported_margin_used = Column(Numeric(20, 8), nullable=False, default=0)
    reported_free_margin = Column(Numeric(20, 8), nullable=False, default=0)
    currency = Column(String(10), nullable=False, default="USD")
    observed_at = Column(DateTime(timezone=True), nullable=False, index=True)
    ingested_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
    provider = Column(String(100), nullable=True)


class Reconciliation(Base):
    """Reconciliation record comparing broker-reported state with internal ledger.

    A reconciliation identifies differences rather than silently overwriting
    either side. The internal ledger is authoritative for HOPEFX's records;
    the broker is authoritative for what it reports. Discrepancies are
    recorded with the difference amount, resolution status, and evidence.
    """

    __tablename__ = "reconciliations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'matched', 'discrepancy', 'resolved', 'escalated')",
            name="ck_reconciliation_status",
        ),
    )

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    reconciliation_id = Column(String(36), unique=True, nullable=False, index=True)
    account_id = Column(String(50), nullable=False, index=True)
    broker_name = Column(String(50), nullable=False)
    snapshot_id = Column(
        String(36),
        ForeignKey("broker_snapshots.snapshot_id", ondelete="CASCADE"),
        nullable=False,
    )
    status = Column(String(20), nullable=False, default="pending", index=True)
    internal_equity = Column(Numeric(20, 8), nullable=True)
    broker_equity = Column(Numeric(20, 8), nullable=True)
    equity_difference = Column(Numeric(20, 8), nullable=True)
    internal_balance = Column(Numeric(20, 8), nullable=True)
    broker_balance = Column(Numeric(20, 8), nullable=True)
    balance_difference = Column(Numeric(20, 8), nullable=True)
    discrepancy_reason = Column(Text, nullable=True)
    resolution_note = Column(Text, nullable=True)
    resolved_by = Column(String(100), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False, index=True)


class PositionEvent(Base):
    """Position change event log.

    Every position change — open, close, adjust, corporate action — is
    recorded as an event. This makes position quantities explainable by
    recorded executions and explicit adjustments (Invariant D).
    """

    __tablename__ = "position_events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('open', 'close', 'adjust', 'corporate_action')",
            name="ck_position_event_type",
        ),
    )

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    event_id = Column(String(36), unique=True, nullable=False, index=True)
    account_id = Column(String(50), nullable=False, index=True)
    instrument = Column(String(50), nullable=False, index=True)
    event_type = Column(String(20), nullable=False)
    quantity_change = Column(Numeric(20, 8), nullable=False)  # signed: +open, -close
    entry_price = Column(Numeric(20, 8), nullable=True)
    reference = Column(String(120), nullable=True, index=True)  # order_id, execution_id
    occurred_at = Column(DateTime(timezone=True), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)


class RiskDecision(Base):
    """Persisted risk decision with policy version and reason codes.

    Every risk authorization decision is recorded so the decision, its
    inputs, the policy version that applied, and the reason codes are
    auditable. A previously approved decision carries an expiry — it does
    not remain valid indefinitely.
    """

    __tablename__ = "risk_decisions"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('approved', 'rejected', 'suspended')",
            name="ck_risk_decision_decision",
        ),
    )

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    decision_id = Column(String(36), unique=True, nullable=False, index=True)
    account_id = Column(String(50), nullable=False, index=True)
    order_id = Column(String(50), nullable=True, index=True)
    decision = Column(String(20), nullable=False, index=True)
    policy_version = Column(String(50), nullable=False)
    reason_codes = Column(Text, nullable=True)  # JSON list of reason codes
    inputs_json = Column(Text, nullable=True)  # JSON of inputs used
    limits_evaluated = Column(Text, nullable=True)  # JSON of limits checked
    decision_expires_at = Column(DateTime(timezone=True), nullable=True, index=True)
    decided_by = Column(String(100), nullable=True)
    decided_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False, index=True)
    # ── What the decision approved ───────────────────────────────────────────
    # Without these, a decision proves an account was approved for *something*.
    # An approval issued for a 0.1-lot BUY of XAU_USD would then authorise a
    # 10-lot SELL of EUR_USD for the rest of its TTL: the token would attest
    # that a decision happened, not what it approved. Nullable because decisions
    # recorded before these columns existed cannot be retro-fitted, and an
    # unknown binding must not read as a match (see `is_decision_valid`).
    symbol = Column(String(32), nullable=True, index=True)
    side = Column(String(10), nullable=True)
    quantity = Column(Float, nullable=True)


class EventOutbox(Base):
    """Transactional outbox event record.

    Events are written to this table in the same database transaction
    as the business state change that produced them. A publisher then
    delivers pending records to the event bus, marking them published
    on acknowledgment. After the maximum retry count, records move to
    dead-letter for manual review.
    """

    __tablename__ = "event_outbox"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'published', 'retry', 'dead_letter')",
            name="ck_event_outbox_status",
        ),
    )

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    event_id = Column(String(36), unique=True, nullable=False, index=True)
    event_type = Column(String(100), nullable=False, index=True)
    aggregate_id = Column(String(100), nullable=False, index=True)
    payload_json = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, default="pending", index=True)
    attempt_count = Column(Integer, nullable=False, default=0)
    error_json = Column(Text, nullable=True)
    claimed_by = Column(String(100), nullable=True)
    claimed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False, index=True)
    published_at = Column(DateTime(timezone=True), nullable=True)


class LifecycleState(Base):
    """Authoritative persistent lifecycle state for a component.

    The LifecycleManager persists the current status of every component
    (strategy, model, agent) here. On transition, the manager loads the
    persisted state, validates the transition against the table, and
    updates the stored status. Caller-supplied current state is checked
    against the persisted record — a mismatch is rejected.

    This ensures no component can claim a state it does not hold, and
    no transition can be based on stale or fabricated current state.
    """

    __tablename__ = "lifecycle_states"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    component_id = Column(String(100), nullable=False, index=True)
    component_type = Column(String(20), nullable=False, index=True)
    current_status = Column(String(40), nullable=False, index=True)
    transition_count = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False, index=True)

    __table_args__ = (UniqueConstraint("component_type", "component_id", name="uq_lifecycle_component"),)


class EventConsumerState(Base):
    """Idempotent event consumption registry.

    Records which event_ids have been consumed by which consumer scope.
    This makes event consumption durable and idempotent: a retried
    delivery of the same event_id is skipped, preventing duplicate
    processing of financial events.
    """

    __tablename__ = "event_consumer_state"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    scope = Column(String(50), nullable=False, index=True)
    event_id = Column(String(36), nullable=False, index=True)
    consumed_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)

    __table_args__ = (UniqueConstraint("scope", "event_id", name="uq_event_consumer_scope_event"),)


class MemoryCategoryEntry(Base):
    """Categorized AI memory entries (Working, Operational, Knowledge, Learning).

    Separates AI memory into four categories with distinct lifecycle,
    access, and verification policies. Ensures no contamination between
    an agent's current task context and verified knowledge or learnings.
    """

    __tablename__ = "memory_category_entries"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    entry_id = Column(String(36), unique=True, nullable=False, index=True)
    category = Column(String(20), nullable=False, index=True)
    agent_id = Column(String(100), nullable=False, index=True)
    division = Column(String(50), nullable=True, index=True)
    content = Column(Text, nullable=False)
    metadata_json = Column(Text, nullable=True)
    verified = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False, index=True)


class RedTeamFinding(Base):
    """Red Team finding with independent review trail.

    Findings are reported by Red Team and reviewed by a separate
    council. The reviewer must not be the reporter — enforced at
    runtime by RedTeamCouncil.review_finding().
    """

    __tablename__ = "red_team_findings"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    finding_id = Column(String(36), unique=True, nullable=False, index=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    severity = Column(String(20), nullable=False, default="medium")
    division = Column(String(50), nullable=True, index=True)
    reported_by = Column(String(100), nullable=False)
    reported_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
    reviewed_by = Column(String(100), nullable=True)
    review_decision = Column(String(20), nullable=True)  # 'confirmed', 'dismissed', 'pending'
    review_notes = Column(Text, nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(String(20), nullable=False, default="open", index=True)  # 'open', 'confirmed', 'dismissed'


class DepartmentMemoryEntry(Base):
    """Spec §2's `memory/` — what an AI department has observed.

    Departments declared a memory as `tuple[str, ...]`: labels with nothing
    behind them. This is the store. Working memory rather than an archive — the
    permanent record of what happened is `audit_log`, which has its own
    retention and its own hash chain.

    Scoped by department on purpose. Risk & Compliance must not read Platform
    Engineering's audit history just because both rows live in one table, so
    every read filters on `department` and the bus grants one recall action per
    department rather than one parameterised tool.
    """

    __tablename__ = "ai_department_memory"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    department = Column(String(64), nullable=False, index=True)
    kind = Column(String(64), nullable=False, index=True)
    # JSON text rather than a JSON column: this has to work identically on
    # SQLite (tests, dev) and PostgreSQL (production), and the reads here are
    # "most recent N of this kind", never "query inside the value".
    value_json = Column(Text, nullable=False)
    created_at = Column(DateTime, default=_utcnow, nullable=False, index=True)

    __table_args__ = (Index("ix_ai_dept_memory_scope", "department", "kind", "created_at"),)


class OperatorMemoryEntry(Base):
    """Durable operator-scoped AI memory for §16.

    Working memory is intentionally absent from durable storage. Session,
    episodic, project and approved long-term entries live here so a deployment
    restart does not silently erase the context the product says it retains.
    The full governed entry is stored as JSON, while owner/tier/session columns
    remain first-class so isolation and deletion are enforced in SQL.
    """

    __tablename__ = "ai_operator_memory"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    entry_id = Column(String(64), nullable=False, unique=True, index=True)
    proposal_id = Column(String(64), nullable=True, unique=True, index=True)
    operator = Column(String(128), nullable=False, index=True)
    tier = Column(String(16), nullable=False, index=True)
    kind = Column(String(64), nullable=False, index=True)
    session_id = Column(String(192), nullable=True, index=True)
    entry_json = Column(Text, nullable=False)
    created_at = Column(DateTime, default=_utcnow, nullable=False, index=True)

    __table_args__ = (
        Index("ix_ai_operator_memory_scope", "operator", "tier", "created_at"),
        Index("ix_ai_operator_memory_session", "operator", "session_id"),
    )


class OperatorMemoryProposal(Base):
    """Pending owner-approved long-term memory decision."""

    __tablename__ = "ai_operator_memory_proposals"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    proposal_id = Column(String(64), nullable=False, unique=True, index=True)
    operator = Column(String(128), nullable=False, index=True)
    proposal_json = Column(Text, nullable=False)
    created_at = Column(DateTime, default=_utcnow, nullable=False, index=True)

    __table_args__ = (Index("ix_ai_operator_memory_proposal_owner", "operator", "created_at"),)


class ChatConversation(Base):
    """One assistant conversation a signed-in person owns (`ai/assistant/transcripts.py`).

    `owner` is the authenticated `sub` and `label` the client's session label.
    They are separate columns, never one concatenated key, so no label can name
    another owner's conversation. `head_turn_id` is the leaf the next turn
    continues from; rewind and branch move or copy it, they never delete turns.
    """

    __tablename__ = "ai_chat_conversations"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    conversation_id = Column(String(64), nullable=False, unique=True, index=True)
    owner = Column(String(128), nullable=False, index=True)
    label = Column(String(128), nullable=False)
    head_turn_id = Column(String(64), nullable=True)
    forked_from_conversation_id = Column(String(64), nullable=True)
    forked_from_turn_id = Column(String(64), nullable=True)
    turn_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=_utcnow, nullable=False)
    updated_at = Column(DateTime, default=_utcnow, nullable=False, index=True)

    __table_args__ = (
        UniqueConstraint("owner", "label", name="uq_ai_chat_conversations_owner_label"),
        Index("ix_ai_chat_conversations_owner_updated", "owner", "updated_at"),
    )


class ChatTurn(Base):
    """One append-only turn of a conversation tree.

    `parent_turn_id` makes the transcript a tree: rewind and branch continue
    from an earlier turn without rewriting any. `role` is `user`, `assistant`
    or `summary`; the system prompt is never stored here (it is pinned by the
    agent on every rebuild).
    """

    __tablename__ = "ai_chat_turns"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    turn_id = Column(String(64), nullable=False, unique=True, index=True)
    owner = Column(String(128), nullable=False, index=True)
    conversation_id = Column(String(64), nullable=False, index=True)
    parent_turn_id = Column(String(64), nullable=True)
    role = Column(String(16), nullable=False)
    content = Column(Text, nullable=False)
    meta_json = Column(Text, nullable=False, default="{}")
    created_at = Column(DateTime, default=_utcnow, nullable=False)

    __table_args__ = (Index("ix_ai_chat_turns_owner_conversation", "owner", "conversation_id"),)


class SupportTicket(Base):
    """A customer conversation, and who is allowed to close it.

    `support.triage` decides who should answer a question and whether a human
    must; it decides and forgets. This is the record — and, more importantly,
    the thing that carries the escalation forward. `needs_human` is not a
    display flag: `support.tickets.TicketStore` refuses an AI resolution while
    it is set, so the floor in triage cannot be undone one call later by the
    same AI it escalated away from.

    `first_response_at` is nullable and stays NULL until something actually
    responds. A column defaulted to the creation time would report a desk
    answering every ticket instantly — an unmeasured value presented as a
    best case, which is the defect this programme keeps removing.

    `matched_on` holds the phrase triage matched. An operator taking over a
    ticket mid-thread needs to see why it landed with them, not just that it
    did.
    """

    __tablename__ = "support_tickets"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    ticket_id = Column(String(40), unique=True, nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    subject = Column(String(200), nullable=False)

    #: open | awaiting_operator | with_operator | resolved
    status = Column(String(24), nullable=False, default="open", index=True)

    # The triage decision, kept so the ticket explains itself.
    category = Column(String(48), nullable=True)
    department = Column(String(48), nullable=True, index=True)
    needs_human = Column(Boolean, nullable=False, default=False, index=True)
    escalation_reason = Column(Text, nullable=True)
    matched_on = Column(String(200), nullable=True)

    assigned_operator_id = Column(String(64), nullable=True, index=True)

    created_at = Column(DateTime, default=_utcnow, nullable=False, index=True)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow, nullable=False)
    #: NULL until an AI or an operator actually replies. Never defaulted.
    first_response_at = Column(DateTime, nullable=True)
    resolved_at = Column(DateTime, nullable=True)

    __table_args__ = (
        # The operator queue: waiting tickets, oldest first.
        Index("ix_support_queue", "needs_human", "status", "created_at"),
    )


class SupportMessage(Base):
    """One turn in a support conversation.

    `author_kind` is one of customer / ai / operator / system. It is what
    decides whether a message counts as a *response* — a customer chasing their
    own ticket must not stop the clock, which is why the store checks the kind
    rather than merely that a row was added.
    """

    __tablename__ = "support_messages"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    ticket_id = Column(String(40), nullable=False, index=True)
    #: customer | ai | operator | system
    author_kind = Column(String(16), nullable=False)
    #: The operator's id, or the AI department that answered. NULL for a customer.
    author_id = Column(String(64), nullable=True)
    body = Column(Text, nullable=False)
    created_at = Column(DateTime, default=_utcnow, nullable=False, index=True)

    __table_args__ = (Index("ix_support_thread", "ticket_id", "created_at"),)


class KYCRecord(Base):
    """Persistent KYC records — replaces in-memory dict."""

    __tablename__ = "kyc_records"

    id = Column(Integer, primary_key=True)
    user_id = Column(String(50), unique=True, nullable=False, index=True)
    status = Column(String(20), nullable=False, default="unverified")  # unverified, pending, approved, rejected
    document_type = Column(String(50), nullable=True)
    verification_method = Column(String(50), nullable=True)
    submitted_at = Column(DateTime, nullable=True)
    verified_at = Column(DateTime, nullable=True)
    rejected_at = Column(DateTime, nullable=True)
    rejection_reason = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)


# ---------------------------------------------------------------------------
# Composite indexes for common query patterns
# ---------------------------------------------------------------------------

# Trades
Index("idx_trades_symbol_status", Trade.symbol, Trade.status)
Index("idx_trades_entry_time", Trade.entry_time)
# Covering index for the most common trade list query: user + status + time
Index("idx_trades_user_status_entry", Trade.user_id, Trade.status, Trade.entry_time)
# Partial-style: open trades by symbol (status filter applied in WHERE)
Index("idx_trades_symbol_entry_time", Trade.symbol, Trade.entry_time)
# History-by-user without status filter (e.g. paginated trade history endpoint)
Index("idx_trades_user_entry_time", Trade.user_id, Trade.entry_time)

# Orders — user_id is the ownership key core.tenancy filters on. The index is
# named to match the one migration o1p2q3r4s5t6 already created, so create_all
# and Alembic produce the same schema instead of two differently-named indexes
# on the same column.
Index("idx_orders_user_id", Order.user_id)
Index("idx_orders_symbol_created", Order.symbol, Order.created_at)
Index("idx_orders_account_symbol_created", Order.account_id, Order.symbol, Order.created_at)
# Unfilled order lookups by symbol (polling for pending orders)
Index("idx_orders_symbol_filled", Order.symbol, Order.is_filled)

# Signals
Index("idx_signals_generated_executed", Signal.generated_at, Signal.executed)
Index("idx_signals_symbol_generated", Signal.symbol, Signal.generated_at)
Index("idx_signals_strategy", Signal.strategy)

# Account snapshots — no user_id column; timestamp is the only access key
Index("idx_account_snapshots_timestamp", AccountSnapshot.timestamp)

# Market data — symbol + timeframe + timestamp is the primary access pattern
Index("idx_market_data_symbol_tf_ts", MarketData.symbol, MarketData.timeframe, MarketData.timestamp)

# Wallet
Index("idx_wallet_user_created", WalletTransaction.user_id, WalletTransaction.created_at)
Index("idx_wallet_type_created", WalletTransaction.transaction_type, WalletTransaction.created_at)

# Audit log
Index("idx_audit_timestamp", AuditLogEntry.timestamp)
Index("idx_audit_category_ts", AuditLogEntry.category, AuditLogEntry.timestamp)
Index("idx_audit_actor_ts", AuditLogEntry.actor, AuditLogEntry.timestamp)
Index("idx_audit_user_ts", AuditLogEntry.user_id, AuditLogEntry.timestamp)

# KYC
Index("idx_kyc_user", KYCRecord.user_id)
Index("idx_kyc_status", KYCRecord.status)

# Positions — open positions by user is the hot path
Index("idx_positions_user_symbol", Position.user_id, Position.symbol)
Index("idx_positions_user_status", Position.user_id, Position.status)

# AI signals — generated_at is the existing indexed column
Index("idx_ai_signals_symbol_ts", AISignal.symbol, AISignal.generated_at)
Index("idx_ai_signals_executed_ts", AISignal.executed, AISignal.generated_at)

# News data — published_at is the existing indexed column; symbols is a text field
Index("idx_news_published_at", NewsData.published_at)
Index("idx_news_source_published", NewsData.source, NewsData.published_at)

# PerformanceMetric uses metric_type + name (not metric_name)
Index(
    "idx_perf_metric_type_name_ts", PerformanceMetric.metric_type, PerformanceMetric.name, PerformanceMetric.timestamp
)
Index("idx_perf_metric_symbol_ts", PerformanceMetric.symbol, PerformanceMetric.timestamp)

# ---------------------------------------------------------------------------
# Additional indexes for hot query paths identified during audit
# ---------------------------------------------------------------------------

# Trade exit_time — range queries for closed-trade history (e.g. P&L reports)
Index("idx_trades_exit_time", Trade.exit_time)
# Trade user+exit_time — paginated closed-trade history per user
Index("idx_trades_user_exit_time", Trade.user_id, Trade.exit_time)

# Order fill timing — used by post-trade latency analysis and fill-rate dashboards
Index("idx_orders_filled_at", Order.filled_at)
# Order broker — used by broker-level fill reports
Index("idx_orders_broker", Order.broker)

# Position open/closed filter — the most common position query is status='open'
Index("idx_positions_status", Position.status)
# Position symbol+status — used by risk engine to find open positions per symbol
Index("idx_positions_symbol_status", Position.symbol, Position.status)

# Signal confidence — used by signal quality dashboards (filter high-confidence)
Index("idx_signals_confidence", Signal.confidence)

# WalletTransaction reference — idempotency lookups by payment reference
Index("idx_wallet_reference", WalletTransaction.reference)


def create_tables(engine):
    """Create all tables"""
    if SQLALCHEMY_AVAILABLE:
        Base.metadata.create_all(engine)
        logger.info("Database tables created")


def drop_tables(engine):
    """Drop all tables"""
    if SQLALCHEMY_AVAILABLE:
        Base.metadata.drop_all(engine)
        logger.info("Database tables dropped")


# ── Proper enums expected by tests ───────────────────────────────────────────


class AccountStatus(enum.Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    SUSPENDED = "suspended"
    CLOSED = "closed"


class TradeType(enum.Enum):
    LONG = "long"
    SHORT = "short"
    HEDGE = "hedge"


class OrderStatus(enum.Enum):
    PENDING = "pending"
    OPEN = "open"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class PositionStatus(enum.Enum):
    OPEN = "open"
    CLOSING = "closing"
    CLOSED = "closed"


class PredictionType(enum.Enum):
    PRICE = "price"
    DIRECTION = "direction"
    VOLATILITY = "volatility"
    TREND = "trend"


class RiskLevel(enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class MarketDataType(enum.Enum):
    OHLCV = "ohlcv"
    TICK = "tick"
    DEPTH = "depth"
    NEWS = "news"


# ── Re-export User from its canonical location ────────────────────────────────
# User is defined in database/user_models.py. Import it here so that code doing
# `from database.models import User` keeps working, and so SQLAlchemy resolves
# the "User" string reference in Account.user without a second class definition.
try:
    from database.user_models import User  # noqa: F401  # pylint: disable=unused-import
except ImportError as _user_models_err:
    raise ImportError(
        "CRITICAL: database/user_models.py could not be imported. "
        "Ensure all dependencies are installed: pip install -r requirements.txt"
    ) from _user_models_err
# ── Session model (used by master_control and other internal modules) ─────────

if SQLALCHEMY_AVAILABLE:

    class Session(Base):
        __tablename__ = "sessions"
        id = Column(Integer, primary_key=True)
        user_id = Column(
            String(36),
            ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        )
        token = Column(String(512), unique=True, nullable=False)
        expires_at = Column(DateTime, nullable=False)
        created_at = Column(DateTime, default=_utcnow)

else:

    class Session:  # type: ignore[no-redef]
        __tablename__ = "sessions"
        __table__ = type("T", (), {"columns": []})()

# ── Email suppression table ───────────────────────────────────────────────────
# Populated by the SendGrid webhook handler (POST /api/email/webhook).
# EmailChannel.send() checks this table before dispatching any message.

if SQLALCHEMY_AVAILABLE:

    class EmailSuppression(Base):
        __tablename__ = "email_suppressions"
        id = Column(Integer, primary_key=True)
        email = Column(String(320), unique=True, nullable=False, index=True)
        reason = Column(String(64), nullable=False)  # bounce | spam_report | unsubscribe
        created_at = Column(DateTime, default=_utcnow)
else:

    class EmailSuppression:  # type: ignore[no-redef]
        __tablename__ = "email_suppressions"
        __table__ = type("T", (), {"columns": []})()


# ── Dedicated watchlists table ────────────────────────────────────────────────
# Each row is one symbol in one user's watchlist.
# Replaces the JSON-column approach (configurations table keyed by
# "watchlist:{user_id}") with a proper relational table.
# Alembic migration: alembic/versions/f1a2b3c4d5e6_add_watchlists_table.py

if SQLALCHEMY_AVAILABLE:

    class WatchlistEntry(Base):
        __tablename__ = "watchlists"
        id = Column(PKBigInt, primary_key=True, autoincrement=True)
        user_id = Column(String(128), nullable=False, index=True)
        symbol = Column(String(20), nullable=False)
        added_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
        sort_order = Column(Integer, nullable=False, server_default="0")

        __table_args__ = (UniqueConstraint("user_id", "symbol", name="uq_watchlist_user_symbol"),)

        def __repr__(self) -> str:
            return f"<WatchlistEntry user={self.user_id!r} symbol={self.symbol!r}>"
else:

    class WatchlistEntry:  # type: ignore[no-redef]
        __tablename__ = "watchlists"
        __table__ = type("T", (), {"columns": []})()


# ── Crypto payment table ──────────────────────────────────────────────────────
# Replaces the in-memory _pending dict in api/payments.py.
# Survives pod restarts; safe across replicas.

if SQLALCHEMY_AVAILABLE:

    class CryptoPayment(Base):
        """Persistent crypto payment record."""

        __tablename__ = "crypto_payments"

        # PKBigInt: BIGINT (BIGSERIAL) on PostgreSQL, as migration b2c3d4e5f6a7
        # creates it; INTEGER on SQLite so it aliases the rowid (b7c8d9e0f1g2).
        # This said "Integer for SQLite compatibility (BigInteger maps to
        # INTEGER in SQLite anyway)" — it does not, and plain Integer made the
        # create_all() startup fallback build a 32-bit SERIAL on PostgreSQL.
        id = Column(PKBigInt, primary_key=True, autoincrement=True)
        payment_id = Column(String(100), unique=True, nullable=False, index=True)
        user_id = Column(String(128), nullable=False, index=True)
        plan_id = Column(String(100), nullable=False)
        currency = Column(String(10), nullable=False)  # BTC | ETH | USDT
        network = Column(String(20), nullable=False)  # BTC | ERC20 | TRC20 | BEP20
        address = Column(String(200), nullable=False)
        # The HD derivation that produced `address`: what attributes an incoming
        # deposit to this payment and what the sweep needs to spend it. Nullable
        # only because rows written before it existed have none.
        derivation_index = Column(Integer, nullable=True)
        derivation_path = Column(String(64), nullable=True)
        amount_usd = Column(Numeric(18, 2), nullable=False)
        amount_crypto = Column(Numeric(28, 8), nullable=False)
        rate_usd = Column(Numeric(28, 8), nullable=False)  # USD price per coin at creation
        status = Column(
            String(20), nullable=False, default="pending", index=True
        )  # pending | confirming | complete | expired | failed
        confirmations = Column(Integer, default=0)
        confirmations_required = Column(Integer, nullable=False)
        # Webhook / on-chain data
        tx_hash = Column(String(200), nullable=True)
        webhook_payload = Column(Text, nullable=True)  # raw JSON from processor
        created_at = Column(DateTime(timezone=True), default=_utcnow, index=True)
        expires_at = Column(DateTime(timezone=True), nullable=False)
        confirmed_at = Column(DateTime(timezone=True), nullable=True)
        updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

        def to_dict(self) -> dict:
            return {
                "payment_id": self.payment_id,
                "user_id": self.user_id,
                "plan_id": self.plan_id,
                "currency": self.currency,
                "network": self.network,
                "address": self.address,
                "derivation_index": self.derivation_index,
                "derivation_path": self.derivation_path,
                "amount_usd": self.amount_usd,
                "amount_crypto": self.amount_crypto,
                "rate_usd": self.rate_usd,
                "status": self.status,
                "confirmations": self.confirmations,
                "confirmations_required": self.confirmations_required,
                "tx_hash": self.tx_hash,
                "created_at": self.created_at.isoformat() if self.created_at else None,
                "expires_at": self.expires_at.isoformat() if self.expires_at else None,
                "confirmed_at": self.confirmed_at.isoformat() if self.confirmed_at else None,
            }

else:

    class CryptoPayment:  # type: ignore[no-redef]
        __tablename__ = "crypto_payments"
        __table__ = type("T", (), {"columns": []})()


# ── Transactional outbox table ────────────────────────────────────────────────
# Critical events (kill switch, AML block, order fill) are written here in the
# same DB transaction as the state change, then relayed to Redis pub/sub by the
# OutboxRelay background task.  Guarantees at-least-once delivery even when
# Redis is temporarily unavailable.

if SQLALCHEMY_AVAILABLE:

    class OutboxEvent(Base):
        """Transactional outbox for at-least-once event delivery."""

        __tablename__ = "outbox_events"

        # PKBigInt, matching migration b2c3d4e5f6a7 (BIGINT on PostgreSQL) —
        # an append-only outbox must not stop at 2^31 rows. Was Integer, so
        # create_all() on PostgreSQL built SERIAL where the migrations build
        # BIGSERIAL.
        id = Column(PKBigInt, primary_key=True, autoincrement=True)
        event_type = Column(String(100), nullable=False, index=True)
        channel = Column(String(100), nullable=False)  # Redis pub/sub channel
        payload = Column(Text, nullable=False)  # JSON
        # status: "pending" | "published" | "dead_letter"
        status = Column(String(20), nullable=False, default="pending", index=True)
        created_at = Column(DateTime(timezone=True), default=_utcnow, index=True)
        published_at = Column(DateTime(timezone=True), nullable=True)
        attempts = Column(Integer, default=0)
        max_attempts = Column(Integer, default=5)
        last_error = Column(Text, nullable=True)
        idempotency_key = Column(String(128), nullable=True, unique=True)

        __table_args__ = (
            Index("idx_outbox_unpublished", "published_at", "created_at"),
            Index("idx_outbox_status_created", "status", "created_at"),
        )

else:

    class OutboxEvent:  # type: ignore[no-redef]
        __tablename__ = "outbox_events"
        __table__ = type("T", (), {"columns": []})()


# ── Key-value config store ────────────────────────────────────────────────────
# Replaces in-memory dicts for risk settings, auto-pause config, etc.
# Shared across all pods; reads are cheap (indexed by key).

if SQLALCHEMY_AVAILABLE:

    class ConfigStore(Base):
        """Generic key-value config store backed by the database."""

        __tablename__ = "config_store"

        id = Column(Integer, primary_key=True, autoincrement=True)
        key = Column(String(200), unique=True, nullable=False, index=True)
        value_json = Column(Text, nullable=False)
        changed_by = Column(String(128), nullable=True)
        updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

else:

    class ConfigStore:  # type: ignore[no-redef]
        __tablename__ = "config_store"
        __table__ = type("T", (), {"columns": []})()


# ── Creator marketplace ledger ────────────────────────────────────────────────
# Creator balances, sales and payouts. Before these tables existed, all three
# lived only in RevenueSplitEngine's dicts: a restart forgot every sale, every
# balance and every payout, and there was nothing to reconcile a Stripe transfer
# against (F208).
#
# Money is Numeric(18, 2), not Float. These are the first exact-decimal money
# columns in this file — the other 104 monetary columns are Float, which is why
# payments/wallet.py has to refuse sub-cent amounts to keep its balances
# round-trippable (F235). New tables have nothing to migrate, so this is the
# cheapest place to set the precedent rather than inherit the problem.
#
# The design is event-sourced with a reconcilable cache: creator_sales and
# creator_payouts are append-only facts, and creator_balances is a summary the
# facts can always re-derive. A stored balance that cannot be re-derived is the
# defect this audit found repeatedly (F203, F136, F207).

if SQLALCHEMY_AVAILABLE:

    class CreatorPayoutRow(Base):
        """A disbursement to a creator."""

        __tablename__ = "creator_payouts"

        id = Column(PKBigInt, primary_key=True)
        payout_id = Column(String(64), unique=True, nullable=False, index=True)
        creator_id = Column(String(64), nullable=False, index=True)
        amount_usd = Column(Numeric(18, 2), nullable=False)
        currency = Column(String(3), nullable=False, default="USD")
        # TEXT + CHECK rather than a PG enum: the status set evolves with the
        # payment provider, and a native enum needs a migration to extend.
        status = Column(String(20), nullable=False, index=True)
        # Guards a retried transfer. Stripe is called across a network that can
        # time out after the transfer succeeded; without a unique key on the
        # attempt, the retry pays the creator twice.
        idempotency_key = Column(String(128), unique=True, nullable=False)
        stripe_transfer_id = Column(String(128), unique=True, nullable=True)
        failure_reason = Column(Text, nullable=True)
        created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, index=True)
        completed_at = Column(DateTime(timezone=True), nullable=True)

        __table_args__ = (
            CheckConstraint("amount_usd >= 0", name="ck_creator_payouts_amount_non_negative"),
            CheckConstraint(
                "status IN ('pending','processing','paid','failed','simulated')",
                name="ck_creator_payouts_status",
            ),
            Index("idx_creator_payouts_creator_created", "creator_id", "created_at"),
        )

    class CreatorSale(Base):
        """A single marketplace sale or refund, split between platform and creator."""

        __tablename__ = "creator_sales"

        id = Column(PKBigInt, primary_key=True)
        transaction_id = Column(String(64), unique=True, nullable=False, index=True)
        strategy_id = Column(String(64), nullable=False, index=True)
        creator_id = Column(String(64), nullable=False, index=True)
        buyer_id = Column(String(64), nullable=False, index=True)
        # Signed: a refund is the negative mirror of its sale.
        gross_amount = Column(Numeric(18, 2), nullable=False)
        platform_fee = Column(Numeric(18, 2), nullable=False)
        creator_amount = Column(Numeric(18, 2), nullable=False)
        currency = Column(String(3), nullable=False, default="USD")
        transaction_type = Column(String(20), nullable=False, index=True)
        stripe_payment_intent_id = Column(String(128), nullable=True, unique=True)
        # Which payout settled this sale. A sale can be claimed by at most one
        # payout, and the database is what enforces it — in Python this was a
        # filter that was simply absent, so every payout claimed every historical
        # transaction and reconciliation double-counted (F207).
        settled_by_payout_id = Column(
            String(64),
            ForeignKey("creator_payouts.payout_id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        )
        # On a refund row: the policy in force when it was applied. Stored, not
        # re-derived, so changing the setting never rewrites history.
        refund_policy_applied = Column(String(32), nullable=True)
        created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, index=True)

        __table_args__ = (
            # The split identity, enforced by the database. This makes the
            # truncation bug in to_cents() unrepresentable rather than merely
            # fixed: no row can exist where the parts do not sum to the whole
            # (F206).
            # Compared in integer cents, not in the column type. SQLite has no
            # exact decimal: it stores NUMERIC as REAL, so "platform_fee +
            # creator_amount = gross_amount" is evaluated in binary floating
            # point there and refuses a correct 1c + 6c = 7c split
            # (0.01 + 0.06 == 0.06999999999999999). PostgreSQL, where NUMERIC is
            # exact, would have accepted it — so the constraint was right in
            # production and silently wrong on every SQLite deployment. Scaling
            # to integers first is exact on both and still refuses a wrong split.
            CheckConstraint(
                "CAST(ROUND(platform_fee * 100) AS INTEGER) "
                "+ CAST(ROUND(creator_amount * 100) AS INTEGER) "
                "= CAST(ROUND(gross_amount * 100) AS INTEGER)",
                name="ck_creator_sales_split_sums_to_gross",
            ),
            CheckConstraint(
                "transaction_type IN ('purchase','subscription','refund')",
                name="ck_creator_sales_type",
            ),
            Index("idx_creator_sales_creator_settled", "creator_id", "settled_by_payout_id"),
            Index("idx_creator_sales_creator_created", "creator_id", "created_at"),
        )

    class CreatorBalanceRow(Base):
        """A creator's payout position. Derivable from creator_sales and creator_payouts."""

        __tablename__ = "creator_balances"

        creator_id = Column(String(64), primary_key=True)
        pending_usd = Column(Numeric(18, 2), nullable=False, default=0)
        total_earned_usd = Column(Numeric(18, 2), nullable=False, default=0)
        total_paid_usd = Column(Numeric(18, 2), nullable=False, default=0)
        # Owed back to the platform under the deduct_next_payout refund policy.
        # Kept out of pending_usd so a debt never presents as a negative balance.
        recoverable_usd = Column(Numeric(18, 2), nullable=False, default=0)
        stripe_account_id = Column(String(128), nullable=True)
        last_payout_at = Column(DateTime(timezone=True), nullable=True)
        # Optimistic lock. RevenueSplitEngine's RLock only serialises threads in
        # one process; production runs several workers, where an in-process lock
        # protects nothing. A write that finds a changed version must retry.
        version = Column(BigInteger, nullable=False, default=0)
        updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)

        __table_args__ = (
            CheckConstraint("total_earned_usd >= 0", name="ck_creator_balances_earned_non_negative"),
            CheckConstraint("total_paid_usd >= 0", name="ck_creator_balances_paid_non_negative"),
            CheckConstraint("recoverable_usd >= 0", name="ck_creator_balances_recoverable_non_negative"),
        )


# ── Affiliate ledger ──────────────────────────────────────────────────────────
# Affiliates, their referrals and their payouts. Before these tables existed all
# three lived only in AffiliateManager's module dictionaries: a restart erased
# what every affiliate was owed, and each worker in a multi-worker deployment
# held its own disjoint copy, so two workers could each approve a withdrawal the
# other could not see (F31/F32, second half).
#
# Money is Numeric(18, 2) for the same reason as the creator ledger above: a
# commission that cannot round-trip is a commission that drifts against what was
# actually paid. `commission_paid` is an amount and not a flag because a
# withdrawal may settle part of one referral — it was a flag, and the referral
# that crossed the requested total was marked fully paid, destroying the
# difference.
#
# Same event-sourced shape: affiliate_referrals and affiliate_payouts are the
# facts, and the totals on `affiliates` are a summary those facts can re-derive.

if SQLALCHEMY_AVAILABLE:

    class AffiliateRow(Base):
        """An affiliate account."""

        __tablename__ = "affiliates"

        id = Column(PKBigInt, primary_key=True)
        affiliate_id = Column(String(64), unique=True, nullable=False, index=True)
        user_id = Column(String(64), unique=True, nullable=False, index=True)
        code = Column(String(32), unique=True, nullable=False, index=True)
        # TEXT + CHECK rather than a native enum, as above: the level and status
        # sets evolve with the programme, and a PG enum needs a migration to
        # extend.
        level = Column(String(20), nullable=False)
        status = Column(String(20), nullable=False, index=True)
        payment_details_json = Column(Text, nullable=True)  # JSON object
        total_referrals = Column(Integer, nullable=False, default=0)
        total_revenue = Column(Numeric(18, 2), nullable=False, default=0)
        total_commissions = Column(Numeric(18, 2), nullable=False, default=0)
        created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, index=True)
        approved_at = Column(DateTime(timezone=True), nullable=True)

        __table_args__ = (
            CheckConstraint("total_revenue >= 0", name="ck_affiliates_revenue_non_negative"),
            CheckConstraint("total_commissions >= 0", name="ck_affiliates_commissions_non_negative"),
            CheckConstraint("total_referrals >= 0", name="ck_affiliates_referrals_non_negative"),
        )

    class AffiliateReferralRow(Base):
        """One referred user, and the commission it earned."""

        __tablename__ = "affiliate_referrals"

        id = Column(PKBigInt, primary_key=True)
        referral_id = Column(String(64), unique=True, nullable=False, index=True)
        affiliate_id = Column(String(64), nullable=False, index=True)
        # One referral per referred user: `create_referral` enforces this in
        # Python by scanning the working set, which protects nothing across
        # workers. The database is what actually enforces it.
        referred_user_id = Column(String(64), unique=True, nullable=False, index=True)
        status = Column(String(20), nullable=False, index=True)
        tier = Column(String(20), nullable=True)
        subscription_amount = Column(Numeric(18, 2), nullable=True)
        commission_amount = Column(Numeric(18, 2), nullable=True)
        # How much of commission_amount has been paid out. An amount, never a
        # flag — see the module comment above.
        commission_paid = Column(Numeric(18, 2), nullable=False, default=0)
        created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, index=True)
        converted_at = Column(DateTime(timezone=True), nullable=True)
        expires_at = Column(DateTime(timezone=True), nullable=True)

        __table_args__ = (
            CheckConstraint("commission_paid >= 0", name="ck_affiliate_referrals_paid_non_negative"),
            Index("idx_affiliate_referrals_affiliate_status", "affiliate_id", "status"),
        )

    class AffiliatePayoutRow(Base):
        """A disbursement to an affiliate, and the commissions it consumed."""

        __tablename__ = "affiliate_payouts"

        id = Column(PKBigInt, primary_key=True)
        payout_id = Column(String(64), unique=True, nullable=False, index=True)
        affiliate_id = Column(String(64), nullable=False, index=True)
        amount = Column(Numeric(18, 2), nullable=False)
        payment_method = Column(String(40), nullable=False)
        status = Column(String(20), nullable=False, index=True)
        transaction_id = Column(String(128), nullable=True)
        notes = Column(Text, nullable=True)
        # [[referral_id, amount], ...] — exactly what this payout took, so a
        # failure returns that and not whatever happens to be outstanding when
        # the failure is noticed.
        settlements_json = Column(Text, nullable=True)
        # Set once the settlements have been returned, so a duplicated failure
        # notice is not a second credit.
        reversed = Column(Boolean, nullable=False, default=False)
        created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, index=True)
        processed_at = Column(DateTime(timezone=True), nullable=True)

        __table_args__ = (
            CheckConstraint("amount >= 0", name="ck_affiliate_payouts_amount_non_negative"),
            Index("idx_affiliate_payouts_affiliate_created", "affiliate_id", "created_at"),
        )


# ── Chargeback table ──────────────────────────────────────────────────────────
# Tracks payment disputes raised by cardholders via their bank.
# Populated by the Stripe webhook handler on charge.dispute.created events.

if SQLALCHEMY_AVAILABLE:

    class Chargeback(Base):
        """Payment chargeback / dispute record."""

        __tablename__ = "chargebacks"

        id = Column(Integer, primary_key=True, autoincrement=True)
        chargeback_id = Column(String(100), unique=True, nullable=False, index=True)
        payment_id = Column(String(100), nullable=False, index=True)
        user_id = Column(String(128), nullable=False, index=True)
        username = Column(String(255), nullable=True)
        amount = Column(Numeric(18, 2), nullable=False)
        currency = Column(String(10), nullable=False, default="USD")
        reason = Column(String(255), nullable=False)
        # open | won | lost | pending_evidence
        status = Column(String(30), nullable=False, default="open", index=True)
        provider = Column(String(50), nullable=False, default="stripe")
        evidence_due_by = Column(DateTime(timezone=True), nullable=True)
        opened_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
        resolved_at = Column(DateTime(timezone=True), nullable=True)
        raw_payload = Column(Text, nullable=True)  # raw JSON from payment provider

        def to_dict(self) -> dict:
            return {
                "chargeback_id": self.chargeback_id,
                "payment_id": self.payment_id,
                "user_id": self.user_id,
                "username": self.username or "",
                "amount": self.amount,
                "currency": self.currency,
                "reason": self.reason,
                "status": self.status,
                "provider": self.provider,
                "evidence_due_by": self.evidence_due_by.isoformat() if self.evidence_due_by else None,
                "opened_at": self.opened_at.isoformat() if self.opened_at else None,
                "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
            }

else:

    class Chargeback:  # type: ignore[no-redef]
        __tablename__ = "chargebacks"
        __table__ = type("T", (), {"columns": []})()


# ── Tax report table ──────────────────────────────────────────────────────────
# One row per jurisdiction per period.  Populated by the tax-reporting job
# that runs on the 1st of each month.

if SQLALCHEMY_AVAILABLE:

    class TaxReport(Base):
        """Periodic tax report per jurisdiction."""

        __tablename__ = "tax_reports"

        id = Column(Integer, primary_key=True, autoincrement=True)
        report_id = Column(String(100), unique=True, nullable=False, index=True)
        period = Column(String(20), nullable=False)  # e.g. "2025-Q1" or "2025-01"
        jurisdiction = Column(String(100), nullable=False)  # e.g. "US-CA", "GB", "NG"
        total_revenue = Column(Numeric(18, 2), nullable=False, default=0)
        taxable_amount = Column(Numeric(18, 2), nullable=False, default=0)
        # A rate, not an amount -- but it multiplies one, so it is exact too.
        tax_rate_pct = Column(Numeric(9, 6), nullable=False, default=0)
        tax_owed = Column(Numeric(18, 2), nullable=False, default=0)
        currency = Column(String(10), nullable=False, default="USD")
        # draft | filed | paid | overdue
        status = Column(String(20), nullable=False, default="draft", index=True)
        due_date = Column(DateTime(timezone=True), nullable=True)
        filed_at = Column(DateTime(timezone=True), nullable=True)
        created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
        updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

        __table_args__ = (UniqueConstraint("period", "jurisdiction", name="uq_tax_report_period_jurisdiction"),)

        def to_dict(self) -> dict:
            return {
                "report_id": self.report_id,
                "period": self.period,
                "jurisdiction": self.jurisdiction,
                "total_revenue": self.total_revenue,
                "taxable_amount": self.taxable_amount,
                "tax_rate_pct": self.tax_rate_pct,
                "tax_owed": self.tax_owed,
                "currency": self.currency,
                "status": self.status,
                "due_date": self.due_date.isoformat() if self.due_date else None,
                "filed_at": self.filed_at.isoformat() if self.filed_at else None,
                "created_at": self.created_at.isoformat() if self.created_at else None,
            }

else:

    class TaxReport:  # type: ignore[no-redef]
        __tablename__ = "tax_reports"
        __table__ = type("T", (), {"columns": []})()


# ── Reconciliation record table ───────────────────────────────────────────────
# Tracks expected vs actual amounts per payment provider per period.
# Discrepancies trigger an alert and require manual resolution.

if SQLALCHEMY_AVAILABLE:

    class ReconciliationRecord(Base):
        """Payment reconciliation record — expected vs actual per provider."""

        __tablename__ = "reconciliation_records"

        id = Column(Integer, primary_key=True, autoincrement=True)
        recon_id = Column(String(100), unique=True, nullable=False, index=True)
        period = Column(String(20), nullable=False)  # e.g. "2025-01"
        provider = Column(String(50), nullable=False)  # stripe | flutterwave | crypto
        expected_amount = Column(Numeric(18, 2), nullable=False, default=0)
        actual_amount = Column(Numeric(18, 2), nullable=False, default=0)
        discrepancy = Column(Numeric(18, 2), nullable=False, default=0)
        currency = Column(String(10), nullable=False, default="USD")
        transaction_count = Column(Integer, nullable=False, default=0)
        # matched | discrepancy | pending | resolved
        status = Column(String(20), nullable=False, default="pending", index=True)
        notes = Column(Text, nullable=True)
        created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
        resolved_at = Column(DateTime(timezone=True), nullable=True)
        resolved_by = Column(String(128), nullable=True)

        __table_args__ = (UniqueConstraint("period", "provider", name="uq_recon_period_provider"),)

        def to_dict(self) -> dict:
            return {
                "recon_id": self.recon_id,
                "period": self.period,
                "provider": self.provider,
                "expected_amount": self.expected_amount,
                "actual_amount": self.actual_amount,
                "discrepancy": self.discrepancy,
                "currency": self.currency,
                "transaction_count": self.transaction_count,
                "status": self.status,
                "notes": self.notes,
                "created_at": self.created_at.isoformat() if self.created_at else None,
                "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
            }

else:

    class ReconciliationRecord:  # type: ignore[no-redef]
        __tablename__ = "reconciliation_records"
        __table__ = type("T", (), {"columns": []})()


def _add_enum_value(enum_cls, name, value):
    """Add a new member to an existing Enum if it doesn't already exist."""
    if name in enum_cls._member_map_:
        return
    new_member = object.__new__(enum_cls)
    new_member._name_ = name
    new_member._value_ = value
    enum_cls._member_map_[name] = new_member
    enum_cls._value2member_map_[value] = new_member
    # Bypass enum's __setattr__ which rejects new members
    type.__setattr__(enum_cls, name, new_member)


_add_enum_value(SignalSource, "PRICE", "price")
_add_enum_value(SignalSource, "OHLCV", "ohlcv")
_add_enum_value(SignalSource, "LOW", "low")
_add_enum_value(TradeStatus, "ACTIVE", "active")
_add_enum_value(TradeStatus, "CLOSING", "closing")
_add_enum_value(TradeStatus, "PARTIALLY_FILLED", "partially_filled")
_add_enum_value(OrderSide, "LONG", "long")


# ── APIKey — per-user programmatic API keys ───────────────────────────────────
if SQLALCHEMY_AVAILABLE:

    class APIKey(Base):
        """Programmatic API key issued to a user for external integrations."""

        __tablename__ = "api_keys"

        id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
        user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
        name = Column(String(100), nullable=False)
        key_hash = Column(String(64), unique=True, nullable=False)  # SHA-256 of raw key
        key_prefix = Column(String(12), nullable=False)  # first 8 chars shown in UI
        scopes = Column(Text, nullable=True)  # JSON-encoded list of scopes
        is_active = Column(Boolean, default=True, nullable=False)
        created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
        last_used_at = Column(DateTime(timezone=True), nullable=True)
        expires_at = Column(DateTime(timezone=True), nullable=True)

        __table_args__ = (
            Index("idx_api_keys_user", "user_id"),
            Index("idx_api_keys_hash", "key_hash"),
        )

        def to_dict(self) -> dict:
            return {
                "key_id": self.id,
                "user_id": self.user_id,
                "name": self.name,
                "prefix": self.key_prefix,
                "scopes": json.loads(cast(str, self.scopes)) if self.scopes else [],
                "is_active": self.is_active,
                "created_at": self.created_at.isoformat() if self.created_at else None,
                "last_used_at": self.last_used_at.isoformat() if self.last_used_at else None,
            }

else:

    class APIKey:  # type: ignore[no-redef]
        __tablename__ = "api_keys"
        __table__ = type("T", (), {"columns": []})()


# ── AMLAlert — Anti-Money-Laundering compliance flags ────────────────────────
if SQLALCHEMY_AVAILABLE:

    class AMLAlert(Base):
        """AML compliance alert raised by the risk engine."""

        __tablename__ = "aml_alerts"

        id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
        user_id = Column(String(36), nullable=False, index=True)
        username = Column(String(100), nullable=True)
        alert_type = Column(String(50), nullable=False)
        severity = Column(String(20), nullable=False, default="medium")  # low/medium/high/critical
        amount = Column(Numeric(18, 2), nullable=False, default=0)
        currency = Column(String(10), nullable=False, default="USD")
        description = Column(Text, nullable=True)
        status = Column(String(20), nullable=False, default="pending")  # pending/reviewed/escalated/dismissed
        notes = Column(Text, nullable=True)
        reviewed_by = Column(String(128), nullable=True)
        reviewed_at = Column(DateTime(timezone=True), nullable=True)
        created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)

        __table_args__ = (
            Index("idx_aml_alerts_user", "user_id"),
            Index("idx_aml_alerts_status", "status"),
            Index("idx_aml_alerts_severity", "severity"),
        )

        def to_dict(self) -> dict:
            return {
                "alert_id": self.id,
                "user_id": self.user_id,
                "username": self.username or "",
                "alert_type": self.alert_type,
                "severity": self.severity,
                "amount": float(self.amount),
                "currency": self.currency,
                "description": self.description or "",
                "status": self.status,
                "notes": self.notes or "",
                "reviewed_by": self.reviewed_by,
                "reviewed_at": self.reviewed_at.isoformat() if self.reviewed_at else None,
                "created_at": self.created_at.isoformat() if self.created_at else None,
            }

else:

    class AMLAlert:  # type: ignore[no-redef]
        __tablename__ = "aml_alerts"
        __table__ = type("T", (), {"columns": []})()


# ── BrokerConnection — live broker integration records ───────────────────────
if SQLALCHEMY_AVAILABLE:

    class BrokerConnection(Base):
        """Tracks active broker connections and their real-time health metrics."""

        __tablename__ = "broker_connections"

        id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
        broker_name = Column(String(100), nullable=False, index=True)
        broker_type = Column(String(50), nullable=False, default="unknown")  # oanda/ibkr/bybit/etc.
        status = Column(String(20), nullable=False, default="disconnected")  # connected/disconnected/error
        latency_ms = Column(Integer, nullable=True, default=0)
        fill_rate_pct = Column(Float, nullable=True, default=0.0)
        slippage_avg_pips = Column(Float, nullable=True, default=0.0)
        orders_today = Column(Integer, nullable=True, default=0)
        uptime_pct = Column(Float, nullable=True, default=0.0)
        last_heartbeat = Column(DateTime(timezone=True), nullable=True)
        created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
        updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

        __table_args__ = (Index("idx_broker_conn_name", "broker_name"),)

        def to_dict(self) -> dict:
            return {
                "broker_id": self.id,
                "name": self.broker_name,
                "type": self.broker_type,
                "status": self.status,
                "latency_ms": self.latency_ms or 0,
                "fill_rate_pct": float(self.fill_rate_pct or 0.0),
                "slippage_avg_pips": float(self.slippage_avg_pips or 0.0),
                "orders_today": self.orders_today or 0,
                "uptime_pct": float(self.uptime_pct or 0.0),
                "last_heartbeat": self.last_heartbeat.isoformat() if self.last_heartbeat else None,
            }

else:

    class BrokerConnection:  # type: ignore[no-redef]
        __tablename__ = "broker_connections"
        __table__ = type("T", (), {"columns": []})()


# ── WhitelabelTenant — durable white-label tenant records ────────────────────
if SQLALCHEMY_AVAILABLE:

    class WhitelabelTenant(Base):
        """Persistent white-label tenant record (replaces in-memory WhiteLabelManager store)."""

        __tablename__ = "whitelabel_tenants"

        id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
        name = Column(String(200), nullable=False)
        owner_email = Column(String(255), nullable=False, index=True)
        # status: active | suspended | trial | cancelled
        status = Column(String(20), nullable=False, default="trial", index=True)
        # reseller tier: starter | growth | enterprise
        tier = Column(String(30), nullable=False, default="starter")
        # JSON-encoded list of enabled FeatureFlag values
        features_json = Column(Text, nullable=False, default="[]")
        # Branding
        primary_color = Column(String(20), nullable=True, default="#3b82f6")
        logo_url = Column(Text, nullable=True)
        company_name = Column(String(200), nullable=True)
        custom_domain = Column(String(255), nullable=True, unique=True)
        # Hashed API key (shown once at creation, stored as SHA-256 hex)
        api_key_hash = Column(String(64), nullable=True)
        # Revenue tracking
        revenue_usd = Column(Numeric(18, 2), nullable=False, default=0)
        user_count = Column(Integer, nullable=False, default=0)
        # Lifecycle
        trial_ends_at = Column(DateTime(timezone=True), nullable=True)
        expires_at = Column(DateTime(timezone=True), nullable=True)
        created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
        updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

        __table_args__ = (
            Index("idx_wl_tenant_status", "status"),
            Index("idx_wl_tenant_owner", "owner_email"),
        )

        def to_dict(self) -> dict:
            import json as _json

            features: list = []
            try:
                features = _json.loads(cast(str, self.features_json) or "[]")
            except Exception:
                logger.debug("Suppressed non-fatal exception", exc_info=True)  # nosec B110
            return {
                "tenant_id": self.id,
                "name": self.name,
                "owner_email": self.owner_email,
                "status": self.status,
                "tier": self.tier,
                "features": features,
                "theme": {
                    "primary_color": self.primary_color or "#3b82f6",
                    "logo_url": self.logo_url or "",
                    "company_name": self.company_name or self.name,
                },
                "custom_domain": self.custom_domain,
                "revenue_usd": float(self.revenue_usd or 0.0),
                "user_count": int(self.user_count or 0),
                "trial_ends_at": self.trial_ends_at.isoformat() if self.trial_ends_at else None,
                "expires_at": self.expires_at.isoformat() if self.expires_at else None,
                "created_at": self.created_at.isoformat() if self.created_at else None,
                "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            }

else:

    class WhitelabelTenant:  # type: ignore[no-redef]
        __tablename__ = "whitelabel_tenants"
        __table__ = type("T", (), {"columns": []})()


# ── GDPRRequest — durable GDPR data-subject request records ──────────────────
if SQLALCHEMY_AVAILABLE:

    class GDPRRequest(Base):
        """
        Persistent GDPR data-subject request (Art. 15–22).

        Replaces the Redis-only store so requests survive restarts and are
        included in database backups / audit exports.
        """

        __tablename__ = "gdpr_requests"

        id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
        user_id = Column(String(36), nullable=False, index=True)
        user_email = Column(String(255), nullable=True)
        # request_type: access | erasure | portability | rectification | restriction | objection
        request_type = Column(String(30), nullable=False, index=True)
        # status: pending | in_progress | completed | rejected
        status = Column(String(20), nullable=False, default="pending", index=True)
        # Free-text description from the data subject
        description = Column(Text, nullable=True)
        # Admin notes added during processing
        notes = Column(Text, nullable=True)
        # Who processed this request
        processed_by = Column(String(128), nullable=True)
        # Timestamps
        submitted_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
        completed_at = Column(DateTime(timezone=True), nullable=True)
        created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
        updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

        __table_args__ = (
            Index("idx_gdpr_user", "user_id"),
            Index("idx_gdpr_status", "status"),
            Index("idx_gdpr_type", "request_type"),
        )

        def to_dict(self) -> dict:
            return {
                "request_id": self.id,
                "user_id": self.user_id,
                "user_email": self.user_email or "",
                "request_type": self.request_type,
                "status": self.status,
                "description": self.description or "",
                "notes": self.notes or "",
                "processed_by": self.processed_by,
                "submitted_at": self.submitted_at.isoformat() if self.submitted_at else None,
                "completed_at": self.completed_at.isoformat() if self.completed_at else None,
                "created_at": self.created_at.isoformat() if self.created_at else None,
            }

else:

    class GDPRRequest:  # type: ignore[no-redef]
        __tablename__ = "gdpr_requests"
        __table__ = type("T", (), {"columns": []})()


# ── TradeJournal — per-trade notes, tags, and emotion tracking ────────────────
if SQLALCHEMY_AVAILABLE:

    class TradeJournal(Base):
        """Per-trade journal entry: notes, tags, emotion, and self-assessment."""

        __tablename__ = "trade_journal"

        id = Column(Integer, primary_key=True, autoincrement=True)
        user_id = Column(
            String(36),
            ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )
        trade_id = Column(
            String(50),
            ForeignKey("trades.trade_id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        )
        title = Column(String(200), nullable=True)
        notes = Column(Text, nullable=True)
        tags = Column(Text, nullable=True)  # JSON array of strings
        emotion = Column(String(50), nullable=True)  # "confident","fearful","neutral"
        rating = Column(Integer, nullable=True)  # 1-5 self-assessment
        setup_quality = Column(String(20), nullable=True)  # "A","B","C"
        lessons_learned = Column(Text, nullable=True)
        screenshot_url = Column(String(500), nullable=True)
        # ── The trade snapshot (F-49) ────────────────────────────────────────
        # `api/journal.py` answers with a model that requires these, and this
        # table did not have them: every read of a stored row raised
        # ValidationError, so the journal was empty for every account and the
        # single-entry route answered 500. The route names settle which shape is
        # canonical — `/api/journal/trades` — so the snapshot is added here and
        # the note columns above are untouched. All nullable: an entry that
        # records no trade is a note, and an unrecorded value stays absent
        # rather than becoming zero.
        symbol = Column(String(32), nullable=True)
        side = Column(String(16), nullable=True)
        entry_price = Column(Float, nullable=True)
        exit_price = Column(Float, nullable=True)
        size = Column(Float, nullable=True)
        pnl = Column(Float, nullable=True)
        opened_at = Column(DateTime(timezone=True), nullable=True)
        closed_at = Column(DateTime(timezone=True), nullable=True)
        followed_rules = Column(Boolean, nullable=True)
        created_at = Column(
            DateTime(timezone=True),
            server_default=func.now(),
            nullable=False,
        )
        updated_at = Column(
            DateTime(timezone=True),
            server_default=func.now(),
            onupdate=func.now(),
            nullable=False,
        )

        __table_args__ = (
            Index("idx_journal_user_created", "user_id", "created_at"),
            Index("idx_journal_trade", "trade_id"),
        )

        def to_dict(self) -> dict:
            import json as _json

            tags_val: list = []
            import contextlib

            with contextlib.suppress(Exception):  # nosec B110
                tags_val = _json.loads(cast(str, self.tags) or "[]")
            return {
                "id": self.id,
                "user_id": self.user_id,
                "trade_id": self.trade_id,
                "title": self.title,
                "notes": self.notes or "",
                "tags": tags_val,
                "emotion": self.emotion,
                "rating": self.rating,
                "setup_quality": self.setup_quality,
                "lessons_learned": self.lessons_learned,
                "screenshot_url": self.screenshot_url,
                "created_at": self.created_at.isoformat() if self.created_at else None,
                "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            }

else:

    class TradeJournal:  # type: ignore[no-redef]
        __tablename__ = "trade_journal"
        __table__ = type("T", (), {"columns": []})()


# ── SubAccount — team/prop-firm sub-account management ───────────────────────
if SQLALCHEMY_AVAILABLE:

    class SubAccount(Base):
        """Sub-account for team or prop-firm trading."""

        __tablename__ = "sub_accounts"

        id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
        owner_id = Column(
            String(36),
            ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )
        name = Column(String(100), nullable=False)
        description = Column(Text, nullable=True)
        # account_type: "personal" | "prop_firm" | "team" | "managed"
        account_type = Column(String(30), nullable=False, default="personal")
        currency = Column(String(10), nullable=False, default="USD")
        initial_balance = Column(Numeric(18, 2), nullable=True)
        current_balance = Column(Numeric(18, 2), nullable=True)
        max_drawdown_pct = Column(Float, nullable=True)
        daily_loss_limit = Column(Numeric(18, 2), nullable=True)
        is_active = Column(Boolean, nullable=False, default=True)
        broker = Column(String(50), nullable=True)
        broker_account_id = Column(String(100), nullable=True)
        created_at = Column(
            DateTime(timezone=True),
            server_default=func.now(),
            nullable=False,
        )
        updated_at = Column(
            DateTime(timezone=True),
            server_default=func.now(),
            onupdate=func.now(),
            nullable=False,
        )

        __table_args__ = (
            Index("idx_sub_accounts_owner", "owner_id"),
            Index("idx_sub_accounts_active", "is_active"),
        )

        def to_dict(self) -> dict:
            return {
                "id": self.id,
                "owner_id": self.owner_id,
                "name": self.name,
                "description": self.description,
                "account_type": self.account_type,
                "currency": self.currency,
                "initial_balance": self.initial_balance,
                "current_balance": self.current_balance,
                "max_drawdown_pct": self.max_drawdown_pct,
                "daily_loss_limit": self.daily_loss_limit,
                "is_active": self.is_active,
                "broker": self.broker,
                "broker_account_id": self.broker_account_id,
                "created_at": self.created_at.isoformat() if self.created_at else None,
                "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            }

    class SubAccountMember(Base):
        """Many-to-many: users can be members of sub-accounts with a role."""

        __tablename__ = "sub_account_members"

        sub_account_id = Column(
            String(36),
            ForeignKey("sub_accounts.id", ondelete="CASCADE"),
            primary_key=True,
        )
        user_id = Column(
            String(36),
            ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        )
        # role: "owner" | "trader" | "viewer" | "risk_manager"
        role = Column(String(30), nullable=False, default="viewer")
        joined_at = Column(
            DateTime(timezone=True),
            server_default=func.now(),
            nullable=False,
        )

        __table_args__ = (Index("idx_sub_account_members_user", "user_id"),)

else:

    class SubAccount:  # type: ignore[no-redef]
        __tablename__ = "sub_accounts"
        __table__ = type("T", (), {"columns": []})()

    class SubAccountMember:  # type: ignore[no-redef]
        __tablename__ = "sub_account_members"
        __table__ = type("T", (), {"columns": []})()


# ── BillingHistory — Stripe/Flutterwave payment records ──────────────────────
if SQLALCHEMY_AVAILABLE:

    class BillingHistory(Base):
        """Immutable payment event record from Stripe or Flutterwave webhooks."""

        __tablename__ = "billing_history"

        id = Column(Integer, primary_key=True, autoincrement=True)
        user_id = Column(
            String(36),
            ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )
        # provider: "stripe" | "flutterwave"
        provider = Column(String(30), nullable=False)
        provider_payment_id = Column(String(200), nullable=True, unique=True)
        provider_subscription_id = Column(String(200), nullable=True)
        # event_type: "payment_succeeded" | "payment_failed" | "subscription_created"
        #             | "subscription_cancelled" | "refund" | "chargeback"
        event_type = Column(String(50), nullable=False)
        amount = Column(Numeric(18, 2), nullable=True)
        currency = Column(String(10), nullable=True, default="USD")
        plan = Column(String(30), nullable=True)
        # status: "pending" | "succeeded" | "failed" | "refunded"
        status = Column(String(30), nullable=False, default="pending")
        description = Column(Text, nullable=True)
        metadata_json = Column(Text, nullable=True)  # raw provider payload
        idempotency_key = Column(String(128), nullable=True, unique=True)
        created_at = Column(
            DateTime(timezone=True),
            server_default=func.now(),
            nullable=False,
        )

        __table_args__ = (
            Index("idx_billing_user_created", "user_id", "created_at"),
            Index("idx_billing_provider_id", "provider_payment_id"),
            Index("idx_billing_status", "status"),
        )

        def to_dict(self) -> dict:
            return {
                "id": self.id,
                "user_id": self.user_id,
                "provider": self.provider,
                "provider_payment_id": self.provider_payment_id,
                "provider_subscription_id": self.provider_subscription_id,
                "event_type": self.event_type,
                "amount": self.amount,
                "currency": self.currency or "USD",
                "plan": self.plan,
                "status": self.status,
                "description": self.description,
                "created_at": self.created_at.isoformat() if self.created_at else None,
            }

else:

    class BillingHistory:  # type: ignore[no-redef]
        __tablename__ = "billing_history"
        __table__ = type("T", (), {"columns": []})()


# ── UserProfile — extended user profile (bio, avatar, preferences) ────────────
if SQLALCHEMY_AVAILABLE:

    class UserProfile(Base):
        """Extended user profile — one row per user (1:1 with users table)."""

        __tablename__ = "user_profiles"

        user_id = Column(
            String(36),
            ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        )
        display_name = Column(String(100), nullable=True)
        bio = Column(Text, nullable=True)
        avatar_url = Column(String(500), nullable=True)
        timezone = Column(String(50), nullable=True, default="UTC")
        locale = Column(String(10), nullable=True, default="en")

        @validates("locale")
        def _validate_locale(self, key, value):
            if value is None:
                return "en"
            if value not in ("en", "en-GB", "ar", "de", "fr", "pt", "zu"):
                raise ValueError(f"Invalid locale: {value}. Must be one of: en, en-GB, ar, de, fr, pt, zu")
            return value

        theme = Column(String(20), nullable=True, default="dark")
        notification_prefs = Column(Text, nullable=True)  # JSON
        # trading_experience: "beginner" | "intermediate" | "advanced" | "professional"
        trading_experience = Column(String(20), nullable=True)
        preferred_instruments = Column(Text, nullable=True)  # JSON array
        # risk_tolerance: "conservative" | "moderate" | "aggressive"
        risk_tolerance = Column(String(20), nullable=True)
        referral_code = Column(String(20), nullable=True, unique=True)
        referred_by = Column(String(36), nullable=True)
        created_at = Column(
            DateTime(timezone=True),
            server_default=func.now(),
            nullable=False,
        )
        updated_at = Column(
            DateTime(timezone=True),
            server_default=func.now(),
            onupdate=func.now(),
            nullable=False,
        )

        def to_dict(self) -> dict:
            import json as _json

            import contextlib

            prefs: dict = {}
            instruments: list = []
            with contextlib.suppress(Exception):  # nosec B110
                prefs = _json.loads(cast(str, self.notification_prefs) or "{}")
            with contextlib.suppress(Exception):  # nosec B110
                instruments = _json.loads(cast(str, self.preferred_instruments) or "[]")
            return {
                "user_id": self.user_id,
                "display_name": self.display_name,
                "bio": self.bio,
                "avatar_url": self.avatar_url,
                "timezone": self.timezone or "UTC",
                "locale": self.locale or "en",
                "theme": self.theme or "dark",
                "notification_prefs": prefs,
                "trading_experience": self.trading_experience,
                "preferred_instruments": instruments,
                "risk_tolerance": self.risk_tolerance,
                "referral_code": self.referral_code,
                "referred_by": self.referred_by,
                "created_at": self.created_at.isoformat() if self.created_at else None,
                "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            }

else:

    class UserProfile:  # type: ignore[no-redef]
        __tablename__ = "user_profiles"
        __table__ = type("T", (), {"columns": []})()


class TrainingDatasetManifest(Base):
    """Content-addressed provenance manifest for a dataset or model candidate."""

    __tablename__ = "training_dataset_manifests"

    manifest_id = Column(String(64), primary_key=True)
    tenant_id = Column(String(128), nullable=False, index=True)
    manifest_type = Column(String(40), nullable=False)
    source_manifest_id = Column(
        String(64),
        ForeignKey("training_dataset_manifests.manifest_id", ondelete="RESTRICT"),
        nullable=True,
    )
    manifest_sha256 = Column(String(64), nullable=False)
    manifest_json = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint("length(manifest_id) = 64", name="ck_training_manifest_id_sha256_len"),
        CheckConstraint("length(manifest_sha256) = 64", name="ck_training_manifest_sha256_len"),
        Index("ix_training_manifest_tenant_type_created", "tenant_id", "manifest_type", "created_at"),
    )


class LearningExperienceEvent(Base):
    """Append-only decision, observation, prediction, label or RL transition."""

    __tablename__ = "learning_experience_events"

    event_id = Column(String(36), primary_key=True)
    tenant_id = Column(String(128), nullable=False)
    idempotency_key = Column(String(255), nullable=False)
    event_type = Column(String(40), nullable=False)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    available_at = Column(DateTime(timezone=True), nullable=True)
    decision_id = Column(String(128), nullable=True)
    parent_event_id = Column(String(36), nullable=True)
    dataset_id = Column(
        String(64),
        ForeignKey("training_dataset_manifests.manifest_id", ondelete="RESTRICT"),
        nullable=True,
    )
    sample_id = Column(String(64), nullable=True)
    symbol = Column(String(40), nullable=True)
    timeframe = Column(String(20), nullable=True)
    model_sha256 = Column(String(64), nullable=True)
    fold_id = Column(Integer, nullable=True)
    payload_json = Column(Text, nullable=False)
    payload_sha256 = Column(String(64), nullable=False)
    event_sha256 = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_learning_event_tenant_idempotency"),
        CheckConstraint("length(event_id) = 36", name="ck_learning_event_id_uuid_len"),
        CheckConstraint("length(payload_sha256) = 64", name="ck_learning_event_payload_sha256_len"),
        CheckConstraint("length(event_sha256) = 64", name="ck_learning_event_sha256_len"),
        Index("ix_learning_event_tenant_occurred", "tenant_id", "occurred_at"),
        Index("ix_learning_event_tenant_dataset_time", "tenant_id", "dataset_id", "occurred_at"),
        Index("ix_learning_event_tenant_decision", "tenant_id", "decision_id"),
    )


class SharedRLServingPointer(Base):
    """Mutable serving projection; every transition is separately append-audited."""

    __tablename__ = "shared_rl_serving_pointers"

    tenant_id = Column(String(128), primary_key=True)
    symbol = Column(String(40), primary_key=True)
    timeframe = Column(String(20), primary_key=True)
    active_manifest_id = Column(
        String(64),
        ForeignKey("training_dataset_manifests.manifest_id", ondelete="RESTRICT"),
        nullable=True,
    )
    activation_event_id = Column(
        String(36),
        ForeignKey("learning_experience_events.event_id", ondelete="RESTRICT"),
        nullable=True,
    )
    revision = Column(Integer, nullable=False, default=0, server_default="0")
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint("length(symbol) <= 40", name="ck_shared_rl_pointer_symbol_len"),
        CheckConstraint("length(timeframe) <= 20", name="ck_shared_rl_pointer_timeframe_len"),
        CheckConstraint("revision >= 0", name="ck_shared_rl_pointer_revision_nonnegative"),
        Index("ix_shared_rl_pointer_updated", "tenant_id", "updated_at"),
    )


# ── Knowledge registry (AI domains 28/43) ─────────────────────────────────────
#
# Durable form of ai/knowledge/. Sources carry purpose flags that default to
# "permits nothing"; assets are deduplicated by content hash IN THE DATABASE
# (a Python check races); transitions and flag changes are append-only audit.


class KnowledgeSourceRow(Base):
    __tablename__ = "knowledge_sources"

    id = Column(String(128), primary_key=True)
    provider = Column(String(256), nullable=False)
    canonical_url = Column(Text, nullable=False)
    source_type = Column(String(32), nullable=False)
    owner = Column(String(128), nullable=False)
    terms_url = Column(Text, nullable=False, default="")
    licence = Column(String(256), nullable=False, default="")
    trust_status = Column(String(16), nullable=False, default="untrusted")
    retrieval_allowed = Column(Boolean, nullable=False, default=False)
    training_allowed = Column(Boolean, nullable=False, default=False)
    commercial_use_allowed = Column(Boolean, nullable=False, default=False)
    redistribution_allowed = Column(Boolean, nullable=False, default=False)
    personal_data_present = Column(Boolean, nullable=False, default=False)
    attribution_required = Column(Boolean, nullable=False, default=False)
    licence_review_status = Column(String(16), nullable=False, default="pending")
    retention_days = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)


class KnowledgeAssetRow(Base):
    __tablename__ = "knowledge_assets"

    id = Column(String(128), primary_key=True)
    source_id = Column(String(128), ForeignKey("knowledge_sources.id", ondelete="RESTRICT"), nullable=False, index=True)
    sha256 = Column(String(64), nullable=False)
    state = Column(String(16), nullable=False)
    event_time = Column(DateTime(timezone=True), nullable=True)
    published_time = Column(DateTime(timezone=True), nullable=True)
    ingested_time = Column(DateTime(timezone=True), nullable=False)
    available_time = Column(DateTime(timezone=True), nullable=False)
    revision_time = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (UniqueConstraint("sha256", name="uq_knowledge_assets_sha256"),)


class KnowledgeAssetTransitionRow(Base):
    """Append-only: rows are inserted, never updated or deleted."""

    __tablename__ = "knowledge_asset_transitions"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    asset_id = Column(String(128), ForeignKey("knowledge_assets.id", ondelete="RESTRICT"), nullable=False, index=True)
    from_state = Column(String(16), nullable=False)
    to_state = Column(String(16), nullable=False)
    reason = Column(Text, nullable=False)
    actor = Column(String(128), nullable=False)
    at = Column(DateTime(timezone=True), nullable=False)


class KnowledgeSourceFlagChangeRow(Base):
    """Append-only audit of source permission changes: who, when, field, old, new, why."""

    __tablename__ = "knowledge_source_flag_changes"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    source_id = Column(String(128), ForeignKey("knowledge_sources.id", ondelete="RESTRICT"), nullable=False, index=True)
    field = Column(String(64), nullable=False)
    old_value = Column(String(64), nullable=False)
    new_value = Column(String(64), nullable=False)
    actor = Column(String(128), nullable=False)
    reason = Column(Text, nullable=False)
    at = Column(DateTime(timezone=True), nullable=False)


# ── Follow — the trader→trader relation ───────────────────────────────────────
#
# `POST /api/profiles/{id}/follow` used to be a pair of integer increments on
# the in-memory TraderProfile, so three things were true at once (audit F-42):
# following a trader who does not exist returned 200 and still moved the
# caller's counter, following twice counted twice, and `GET .../followers`
# answered with a count beside an always-empty list. A follow is a relationship
# between two accounts, so it is a row.
#
# No foreign key to `users.id` on purpose: a followee is resolved against both
# the user table and the in-memory profile store (which is where an account
# created through the profile API lives), and a constraint naming only one of
# those two sources would make the relation table the arbiter of an identity
# question it cannot see. Existence is checked at the API boundary instead,
# where a wrong id produces 404 rather than an integrity error.
if SQLALCHEMY_AVAILABLE:

    class Follow(Base):
        """One row per (follower, followee) pair. The counters are counts of these."""

        __tablename__ = "follows"

        id = Column(Integer, primary_key=True, autoincrement=True)
        follower_id = Column(String(36), nullable=False, index=True)
        followee_id = Column(String(36), nullable=False, index=True)
        created_at = Column(
            DateTime(timezone=True),
            server_default=func.now(),
            nullable=False,
        )

        __table_args__ = (UniqueConstraint("follower_id", "followee_id", name="uq_follows_pair"),)

        def to_dict(self) -> dict:
            return {
                "follower_id": self.follower_id,
                "followee_id": self.followee_id,
                "created_at": self.created_at.isoformat() if self.created_at else None,
            }

else:

    class Follow:  # type: ignore[no-redef]
        __tablename__ = "follows"
        __table__ = type("T", (), {"columns": []})()
