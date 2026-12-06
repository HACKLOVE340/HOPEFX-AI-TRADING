# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
User, session, and token database models for the main app.

Uses SQLAlchemy (same ORM as the rest of database/models.py) so all tables
live in the same database and share the same Base / session factory.
"""

from __future__ import annotations

import enum
import sys
import uuid
from datetime import datetime, timezone

UTC = timezone.utc

if sys.version_info >= (3, 11):
    from enum import StrEnum
else:

    class StrEnum(str, enum.Enum):
        """Backport of enum.StrEnum for Python < 3.11."""


def _utcnow() -> datetime:
    """Return current UTC time as timezone-aware datetime."""
    return datetime.now(UTC)


from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    PrimaryKeyConstraint,
    String,
    Text,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database.models import Base
from database.encryption import EncryptedString


class UserRole(StrEnum):
    USER = "user"
    TRADER = "trader"
    ADMIN = "admin"
    SUPERADMIN = "superadmin"


class UserStatus(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    PENDING_VERIFICATION = "pending_verification"
    DELETED = "deleted"


class User(Base):
    """Core user account."""

    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email = Column(String(255), unique=True, nullable=False, index=True)
    username = Column(String(100), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False, default=UserRole.TRADER.value)
    status = Column(String(30), nullable=False, default=UserStatus.PENDING_VERIFICATION.value)

    # Verification
    is_email_verified = Column(Boolean, default=False, nullable=False)
    email_verify_token = Column(String(255), nullable=True)
    email_verify_expires = Column(DateTime, nullable=True)

    # Password reset
    password_reset_token = Column(String(255), nullable=True)
    password_reset_expires = Column(DateTime, nullable=True)

    # 2FA
    totp_secret: Mapped[str | None] = mapped_column(
        EncryptedString(64), nullable=True
    )  # AES-256-GCM encrypted TOTP secret
    totp_enabled = Column(Boolean, default=False)

    # KYC
    kyc_status = Column(String(20), default="unverified")  # unverified/pending/approved/rejected
    kyc_submitted_at = Column(DateTime, nullable=True)
    kyc_reviewed_at = Column(DateTime, nullable=True)
    kyc_reviewer_id = Column(String(100), nullable=True)
    # Migration k1l2m3n4o5p6 created this column as Text; a bare unlengthed
    # String() here renders as VARCHAR (unbounded), which is functionally
    # close but a different declared type than the migrated schema. Text
    # matches the migration exactly and is strictly the wider of the two —
    # widen-only, per tests/unit/test_migrated_schema_matches_models.py.
    kyc_rejection_reason = Column(Text, nullable=True)
    kyc_document_type = Column(String(50), nullable=True)

    # Subscription plan — free/starter/professional/enterprise
    # Updated by the billing layer on plan change; read by the superadmin users API.
    plan = Column(String(30), nullable=False, default="free")

    # End of the new-user trial (T0-07, owner decision 2026-11-27). NULL means the
    # account never had a trial. ``plan`` stays the plan authority: while this is in
    # the future the gate grants at least the trial plan, and once it has passed it
    # grants nothing extra. A set value is never cleared, so a trial is granted once.
    trial_ends_at = Column(DateTime(timezone=True), nullable=True)

    # User's country (ISO 3166-1 alpha-2, e.g. "US", "GB").
    # Populated at registration or KYC; nullable until provided.
    country = Column(String(2), nullable=True)

    # Metadata
    created_at = Column(DateTime, default=_utcnow, nullable=False)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)
    last_login_at = Column(DateTime, nullable=True)
    last_login_ip = Column(String(45), nullable=True)

    # Relations
    sessions = relationship("UserSession", back_populates="user", cascade="all, delete-orphan")
    login_attempts = relationship("LoginAttempt", back_populates="user", cascade="all, delete-orphan")
    accounts = relationship("Account", back_populates="user", lazy="dynamic")

    __table_args__ = (
        # email uniqueness enforced by Column(unique=True) — no separate index needed
        Index("idx_users_username", "username"),
        Index("idx_users_status", "status"),
        Index("idx_users_plan", "plan"),
    )

    def __init__(self, **kwargs):
        # Apply Python-level defaults for columns whose SQLAlchemy `default=`
        # only fires at INSERT time (not on object construction).
        kwargs.setdefault("plan", "free")
        kwargs.setdefault("role", UserRole.TRADER.value)
        kwargs.setdefault("status", UserStatus.PENDING_VERIFICATION.value)
        kwargs.setdefault("is_email_verified", False)
        kwargs.setdefault("totp_enabled", False)
        kwargs.setdefault("kyc_status", "unverified")
        super().__init__(**kwargs)

    def __repr__(self):
        return f"<User id={self.id} email={self.email} role={self.role}>"


class UserSession(Base):
    """
    Refresh token store — one row per active session.
    Deleting a row revokes that session immediately.
    """

    __tablename__ = "user_sessions"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    refresh_token_hash = Column(String(64), unique=True, nullable=False)  # SHA-256 of raw token
    device_info = Column(String(255), nullable=True)
    ip_address = Column(String(45), nullable=True)
    created_at = Column(DateTime, default=_utcnow)
    # Column since migration k1l2m3n4o5p6 (audit/KYC/session columns batch):
    # updated on each authenticated request (api/auth.py) and at rotation
    # (auth/service.py); api/mobile.py and api/superadmin/security.py read it.
    # Omitting it from the model made every UserSession(...) write — i.e.
    # every login and every refresh rotation — raise TypeError.
    last_active_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime, nullable=True)
    is_revoked = Column(Boolean, default=False)
    # True when the session was created after a TOTP check. Refresh rotation
    # copies it onto the new session and the access token, so 2FA-gated
    # routes keep working after refresh and never gain the claim from one.
    # Whether *this session's* login completed a second factor (F-86).
    #
    # The claim has to live on the session, not only on the access token: a
    # rotation replaces the token, and a session that proved a TOTP code keeps
    # proving it for as long as the session lives. Non-nullable with a false
    # default so a row written before this column existed — or by an older
    # deployment during a rolling upgrade — reads as *not verified* rather than
    # as null-means-verified (fail closed, and unmeasured is not a yes).
    # (One declaration: a duplicate class attribute silently overwrote this
    # column definition; server_default false() matches migration
    # b0c9d8e7f6a5; it renders 0 on SQLite and `false` on PostgreSQL, which
    # refuses an integer default on a boolean column.)
    two_factor_verified = Column(Boolean, nullable=False, default=False, server_default=false())

    user = relationship("User", back_populates="sessions")

    __table_args__ = (
        Index("idx_sessions_user", "user_id"),
        Index("idx_sessions_token_hash", "refresh_token_hash"),
    )


class LoginAttempt(Base):
    """Tracks failed login attempts for brute-force protection."""

    __tablename__ = "login_attempts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    email = Column(String(255), nullable=True, index=True)
    ip_address = Column(String(45), nullable=False, index=True)
    success = Column(Boolean, default=False)
    failure_reason = Column(String(100), nullable=True)
    attempted_at = Column(DateTime, default=_utcnow, index=True)

    user = relationship("User", back_populates="login_attempts")

    __table_args__ = (
        Index("idx_login_ip_time", "ip_address", "attempted_at"),
        Index("idx_login_email_time", "email", "attempted_at"),
    )


class TotpUsedStep(Base):
    """A TOTP time step a user has already spent (TRB-10, shared across workers).

    ``auth.totp_replay`` used to keep this in process memory, so with N API workers
    one code could be accepted N times. The primary key is the guard: a second insert
    of the same (user_id, step) is refused by the database, whichever worker asks.
    Rows older than the acceptance window are pruned by the writer.
    """

    __tablename__ = "totp_used_steps"

    user_id = Column(String(64), nullable=False)
    step = Column(BigInteger, nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))

    __table_args__ = (PrimaryKeyConstraint("user_id", "step", name="pk_totp_used_steps"),)


class StripeWebhookEvent(Base):
    """A Stripe webhook event a consumer has already processed (T0-07).

    Stripe delivers at least once and retries. The replay guard used to be a
    process-memory dict, so after a restart or on a second worker a replayed
    ``checkout.session.completed`` extended a subscription for free. The primary
    key is the guard: a second insert of the same (consumer, event_id) is refused
    by the database, not only by the read that precedes it. ``consumer`` keeps
    two code paths that receive the same event from skipping each other's work.

    A row is a LEASE until its effect is applied (``state`` / ``lease_expires_at``):
    a worker killed after claiming cannot leave the event "processed" forever, because
    a claim whose lease has expired is taken over by the retry.
    """

    __tablename__ = "stripe_webhook_events"

    consumer = Column(String(64), nullable=False)
    event_id = Column(String(255), nullable=False)
    event_type = Column(String(100), nullable=False, default="")
    processed_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    # ``claimed`` while a worker holds the lease, ``done`` once its effect is applied.
    # Rows written before these columns existed read as ``done`` (the server default),
    # which is what they were: the old code recorded an event only as processed.
    state = Column(String(16), nullable=False, default="done", server_default="done")
    lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    # Fences complete/release: only the worker holding the current claim may act on it.
    claim_token = Column(String(36), nullable=True)

    __table_args__ = (PrimaryKeyConstraint("consumer", "event_id", name="pk_stripe_webhook_events"),)
