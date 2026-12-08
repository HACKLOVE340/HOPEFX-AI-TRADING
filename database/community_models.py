# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Community rooms, messages, DMs and moderation: the durable record.

Before this, every room, message, reaction and DM lived in Redis lists capped at
1,000 or in process memory (PAGE_DEFECTS M-05): lost on a Redis flush, different
per worker, and with no place to keep a ban, a report or a moderator's action.
Redis now carries only presence and cross-worker fan-out.

Every table carries ``tenant_id`` (``COMMUNITY_TENANT_ID``, never from a request)
and every store query filters on it. Migration ``cm1a2b3c4d5e``.
"""

from __future__ import annotations

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)

from database.models import Base, PKBigInt, _utcnow

ROOM_KINDS = ("public", "private", "support")
MEMBER_ROLES = ("owner", "moderator", "member")
MEMBER_STATES = ("active", "invited", "left", "removed")
REPORT_STATES = ("open", "actioned", "dismissed")
SANCTION_KINDS = ("mute", "ban")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class CommunityRoom(Base):
    __tablename__ = "community_rooms"

    #: Unique per tenant: every tenant has its own "general".
    tenant_id = Column(String(64), primary_key=True)
    id = Column(String(64), primary_key=True)
    name = Column(String(80), nullable=False)
    description = Column(String(500), nullable=False, default="")
    kind = Column(String(16), nullable=False)
    #: The free-text type a legacy client sent, kept for audit.
    legacy_type = Column(String(32), nullable=True)
    #: For a support room: the one customer it belongs to.
    owner_sub = Column(String(64), nullable=True)
    created_by = Column(String(64), nullable=True)
    pinned = Column(Boolean, nullable=False, default=False)
    slow_mode_s = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    last_message_at = Column(DateTime(timezone=True), nullable=True)
    archived_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(_in("kind", ROOM_KINDS), name="ck_community_rooms_kind"),
        CheckConstraint("slow_mode_s >= 0 AND slow_mode_s <= 3600", name="ck_community_rooms_slow_mode"),
        Index("ix_community_rooms_tenant_kind", "tenant_id", "kind"),
        Index("ix_community_rooms_support_owner", "tenant_id", "owner_sub"),
    )


class CommunityRoomMember(Base):
    __tablename__ = "community_room_members"

    tenant_id = Column(String(64), primary_key=True)
    room_id = Column(String(64), primary_key=True)
    user_sub = Column(String(64), primary_key=True)
    role = Column(String(16), nullable=False, default="member")
    state = Column(String(16), nullable=False, default="active")
    invited_by = Column(String(64), nullable=True)
    joined_at = Column(DateTime(timezone=True), nullable=True)
    last_read_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(_in("role", MEMBER_ROLES), name="ck_community_members_role"),
        CheckConstraint(_in("state", MEMBER_STATES), name="ck_community_members_state"),
        Index("ix_community_members_user", "tenant_id", "user_sub", "state"),
    )


#: The two staff rights a superadmin grants (owner decision 2026-12-07): no
#: account role carries either one.
GRANT_KINDS = ("moderator", "support")


class CommunityModerator(Base):
    """An explicit, audited community grant: platform moderator or support staff.

    Owner decision 2026-12-07: an admin or superadmin account holds neither right
    by its role. A superadmin grants each one to someone else (never to itself).
    """

    __tablename__ = "community_moderators"
    __table_args__ = (CheckConstraint(_in("kind", GRANT_KINDS), name="ck_community_moderators_kind"),)

    tenant_id = Column(String(64), primary_key=True)
    user_sub = Column(String(64), primary_key=True)
    kind = Column(String(16), primary_key=True, default="moderator")
    #: True only when a superadmin granted the right to itself with a fresh TOTP
    #: step-up (directive 109, ADR 0060). Never NULL, so a missing marker is a defect.
    self_approved = Column(Boolean, nullable=False, default=False)
    granted_by = Column(String(64), nullable=False)
    granted_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    revoked_by = Column(String(64), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)


class CommunityMessage(Base):
    __tablename__ = "community_messages"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    public_id = Column(String(36), nullable=False, unique=True)
    tenant_id = Column(String(64), nullable=False)
    room_id = Column(String(64), nullable=False)
    author_sub = Column(String(64), nullable=False)
    author_name = Column(String(100), nullable=False)
    content = Column(Text, nullable=False)
    attachments_json = Column(Text, nullable=True)
    reply_to = Column(String(36), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    edited = Column(Boolean, nullable=False, default=False)
    #: A deleted message stays as a tombstone: who removed it, when and why.
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(String(64), nullable=True)
    delete_reason = Column(String(500), nullable=True)

    __table_args__ = (
        Index("ix_community_messages_room", "tenant_id", "room_id", "id"),
        Index("ix_community_messages_author", "tenant_id", "author_sub", "created_at"),
    )


class CommunityReaction(Base):
    __tablename__ = "community_reactions"

    message_id = Column(String(36), primary_key=True)
    user_sub = Column(String(64), primary_key=True)
    emoji = Column(String(16), primary_key=True)
    tenant_id = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class CommunityDirectMessage(Base):
    """One DM. The pair is two columns (low, high), never a joined string."""

    __tablename__ = "community_direct_messages"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    public_id = Column(String(36), nullable=False, unique=True)
    tenant_id = Column(String(64), nullable=False)
    user_low = Column(String(64), nullable=False)
    user_high = Column(String(64), nullable=False)
    sender_sub = Column(String(64), nullable=False)
    recipient_sub = Column(String(64), nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    read_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        # "<>" not "<": the pair is ordered by Python's code-point sort, and a
        # database comparing text under its own collation could disagree.
        CheckConstraint("user_low <> user_high", name="ck_community_dm_pair_order"),
        Index("ix_community_dm_pair", "tenant_id", "user_low", "user_high", "id"),
        Index("ix_community_dm_sender", "tenant_id", "sender_sub", "created_at"),
    )


class CommunityReport(Base):
    __tablename__ = "community_reports"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(String(64), nullable=False)
    reporter_sub = Column(String(64), nullable=False)
    message_id = Column(String(36), nullable=False)
    room_id = Column(String(64), nullable=False)
    reason = Column(String(32), nullable=False)
    note = Column(String(500), nullable=True)
    state = Column(String(16), nullable=False, default="open")
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    resolved_by = Column(String(64), nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(_in("state", REPORT_STATES), name="ck_community_reports_state"),
        UniqueConstraint("tenant_id", "reporter_sub", "message_id", name="uq_community_report_once"),
        Index("ix_community_reports_queue", "tenant_id", "state", "created_at"),
    )


class CommunitySanction(Base):
    """A mute or ban, in one room (room_id) or everywhere (room_id NULL)."""

    __tablename__ = "community_sanctions"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(String(64), nullable=False)
    kind = Column(String(8), nullable=False)
    room_id = Column(String(64), nullable=True)
    target_sub = Column(String(64), nullable=False)
    actor_sub = Column(String(64), nullable=False)
    reason = Column(String(500), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    lifted_at = Column(DateTime(timezone=True), nullable=True)
    lifted_by = Column(String(64), nullable=True)

    __table_args__ = (
        CheckConstraint(_in("kind", SANCTION_KINDS), name="ck_community_sanctions_kind"),
        Index("ix_community_sanctions_target", "tenant_id", "target_sub", "kind"),
    )


class CommunityModerationAction(Base):
    """Append-only: who did what to whom, where, why and when."""

    __tablename__ = "community_moderation_actions"

    id = Column(PKBigInt, primary_key=True, autoincrement=True)
    tenant_id = Column(String(64), nullable=False)
    actor_sub = Column(String(64), nullable=False)
    action = Column(String(32), nullable=False)
    target_sub = Column(String(64), nullable=True)
    room_id = Column(String(64), nullable=True)
    message_id = Column(String(36), nullable=True)
    report_id = Column(String(36), nullable=True)
    reason = Column(String(500), nullable=False)
    #: The action was approved by the person it benefits (directive 109). Never NULL.
    self_approved = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (Index("ix_community_actions_tenant", "tenant_id", "created_at"),)


__all__ = [
    "CommunityDirectMessage",
    "CommunityMessage",
    "CommunityModerationAction",
    "CommunityModerator",
    "CommunityReaction",
    "CommunityReport",
    "CommunityRoom",
    "CommunityRoomMember",
    "CommunitySanction",
]
