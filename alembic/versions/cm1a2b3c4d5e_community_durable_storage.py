"""community: rooms, members, messages, DMs, reports, sanctions and moderation actions

Community chat lived in Redis lists capped at 1,000 and in process memory
(PAGE_DEFECTS M-05): lost on a flush, different per worker, with nowhere to keep
a ban, a report or a moderator's action. Redis keeps only presence and fan-out.
Every table carries tenant_id. Existing Redis rooms and messages are not
imported (the seeded rooms are recreated with their legacy ids).

Revision ID: cm1a2b3c4d5e
Revises: c8h9a0t1c2v3
Create Date: 2026-12-07
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "cm1a2b3c4d5e"  # pragma: allowlist secret - an alembic revision id
down_revision = "c8h9a0t1c2v3"  # pragma: allowlist secret - an alembic revision id
branch_labels = None
depends_on = None

TABLES = (
    "community_rooms",
    "community_room_members",
    "community_moderators",
    "community_messages",
    "community_reactions",
    "community_direct_messages",
    "community_reports",
    "community_sanctions",
    "community_moderation_actions",
)


def upgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    if "community_rooms" not in existing:
        op.create_table(
            "community_rooms",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("tenant_id", sa.String(length=64), nullable=False),
            sa.Column("name", sa.String(length=80), nullable=False),
            sa.Column("description", sa.String(length=500), nullable=False),
            sa.Column("kind", sa.String(length=16), nullable=False),
            sa.Column("legacy_type", sa.String(length=32), nullable=True),
            sa.Column("owner_sub", sa.String(length=64), nullable=True),
            sa.Column("created_by", sa.String(length=64), nullable=True),
            sa.Column("pinned", sa.Boolean(), nullable=False),
            sa.Column("slow_mode_s", sa.Integer(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
            sa.CheckConstraint("kind IN ('public', 'private', 'support')", name="ck_community_rooms_kind"),
            sa.CheckConstraint("slow_mode_s >= 0 AND slow_mode_s <= 3600", name="ck_community_rooms_slow_mode"),
            sa.PrimaryKeyConstraint("tenant_id", "id"),
        )
        op.create_index("ix_community_rooms_support_owner", "community_rooms", ["tenant_id", "owner_sub"], unique=False)
        op.create_index("ix_community_rooms_tenant_kind", "community_rooms", ["tenant_id", "kind"], unique=False)
    if "community_room_members" not in existing:
        op.create_table(
            "community_room_members",
            sa.Column("room_id", sa.String(length=64), nullable=False),
            sa.Column("user_sub", sa.String(length=64), nullable=False),
            sa.Column("tenant_id", sa.String(length=64), nullable=False),
            sa.Column("role", sa.String(length=16), nullable=False),
            sa.Column("state", sa.String(length=16), nullable=False),
            sa.Column("invited_by", sa.String(length=64), nullable=True),
            sa.Column("joined_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_read_at", sa.DateTime(timezone=True), nullable=True),
            sa.CheckConstraint("role IN ('owner', 'moderator', 'member')", name="ck_community_members_role"),
            sa.CheckConstraint("state IN ('active', 'invited', 'left', 'removed')", name="ck_community_members_state"),
            sa.PrimaryKeyConstraint("tenant_id", "room_id", "user_sub"),
        )
        op.create_index(
            "ix_community_members_user", "community_room_members", ["tenant_id", "user_sub", "state"], unique=False
        )
    if "community_moderators" not in existing:
        op.create_table(
            "community_moderators",
            sa.Column("tenant_id", sa.String(length=64), nullable=False),
            sa.Column("user_sub", sa.String(length=64), nullable=False),
            # "moderator" or "support": both are explicit grants (owner decision 2026-12-07).
            sa.Column("kind", sa.String(length=16), nullable=False),
            sa.Column("granted_by", sa.String(length=64), nullable=False),
            sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revoked_by", sa.String(length=64), nullable=True),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            # A superadmin's fresh-TOTP self-grant (directive 109); never NULL.
            sa.Column("self_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.PrimaryKeyConstraint("tenant_id", "user_sub", "kind"),
            sa.CheckConstraint("kind IN ('moderator', 'support')", name="ck_community_moderators_kind"),
        )
    if "community_messages" not in existing:
        op.create_table(
            "community_messages",
            sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), autoincrement=True, nullable=False),
            sa.Column("public_id", sa.String(length=36), nullable=False),
            sa.Column("tenant_id", sa.String(length=64), nullable=False),
            sa.Column("room_id", sa.String(length=64), nullable=False),
            sa.Column("author_sub", sa.String(length=64), nullable=False),
            sa.Column("author_name", sa.String(length=100), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("attachments_json", sa.Text(), nullable=True),
            sa.Column("reply_to", sa.String(length=36), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("edited", sa.Boolean(), nullable=False),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("deleted_by", sa.String(length=64), nullable=True),
            sa.Column("delete_reason", sa.String(length=500), nullable=True),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("public_id"),
        )
        op.create_index(
            "ix_community_messages_author",
            "community_messages",
            ["tenant_id", "author_sub", "created_at"],
            unique=False,
        )
        op.create_index(
            "ix_community_messages_room", "community_messages", ["tenant_id", "room_id", "id"], unique=False
        )
    if "community_reactions" not in existing:
        op.create_table(
            "community_reactions",
            sa.Column("message_id", sa.String(length=36), nullable=False),
            sa.Column("user_sub", sa.String(length=64), nullable=False),
            sa.Column("emoji", sa.String(length=16), nullable=False),
            sa.Column("tenant_id", sa.String(length=64), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("message_id", "user_sub", "emoji"),
        )
    if "community_direct_messages" not in existing:
        op.create_table(
            "community_direct_messages",
            sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), autoincrement=True, nullable=False),
            sa.Column("public_id", sa.String(length=36), nullable=False),
            sa.Column("tenant_id", sa.String(length=64), nullable=False),
            sa.Column("user_low", sa.String(length=64), nullable=False),
            sa.Column("user_high", sa.String(length=64), nullable=False),
            sa.Column("sender_sub", sa.String(length=64), nullable=False),
            sa.Column("recipient_sub", sa.String(length=64), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
            sa.CheckConstraint("user_low <> user_high", name="ck_community_dm_pair_order"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("public_id"),
        )
        op.create_index(
            "ix_community_dm_pair",
            "community_direct_messages",
            ["tenant_id", "user_low", "user_high", "id"],
            unique=False,
        )
        op.create_index(
            "ix_community_dm_sender",
            "community_direct_messages",
            ["tenant_id", "sender_sub", "created_at"],
            unique=False,
        )
    if "community_reports" not in existing:
        op.create_table(
            "community_reports",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("tenant_id", sa.String(length=64), nullable=False),
            sa.Column("reporter_sub", sa.String(length=64), nullable=False),
            sa.Column("message_id", sa.String(length=36), nullable=False),
            sa.Column("room_id", sa.String(length=64), nullable=False),
            sa.Column("reason", sa.String(length=32), nullable=False),
            sa.Column("note", sa.String(length=500), nullable=True),
            sa.Column("state", sa.String(length=16), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("resolved_by", sa.String(length=64), nullable=True),
            sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
            sa.CheckConstraint("state IN ('open', 'actioned', 'dismissed')", name="ck_community_reports_state"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("tenant_id", "reporter_sub", "message_id", name="uq_community_report_once"),
        )
        op.create_index(
            "ix_community_reports_queue", "community_reports", ["tenant_id", "state", "created_at"], unique=False
        )
    if "community_sanctions" not in existing:
        op.create_table(
            "community_sanctions",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("tenant_id", sa.String(length=64), nullable=False),
            sa.Column("kind", sa.String(length=8), nullable=False),
            sa.Column("room_id", sa.String(length=64), nullable=True),
            sa.Column("target_sub", sa.String(length=64), nullable=False),
            sa.Column("actor_sub", sa.String(length=64), nullable=False),
            sa.Column("reason", sa.String(length=500), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("lifted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("lifted_by", sa.String(length=64), nullable=True),
            sa.CheckConstraint("kind IN ('mute', 'ban')", name="ck_community_sanctions_kind"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "ix_community_sanctions_target", "community_sanctions", ["tenant_id", "target_sub", "kind"], unique=False
        )
    if "community_moderation_actions" not in existing:
        op.create_table(
            "community_moderation_actions",
            sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), autoincrement=True, nullable=False),
            sa.Column("tenant_id", sa.String(length=64), nullable=False),
            sa.Column("actor_sub", sa.String(length=64), nullable=False),
            sa.Column("action", sa.String(length=32), nullable=False),
            sa.Column("target_sub", sa.String(length=64), nullable=True),
            sa.Column("room_id", sa.String(length=64), nullable=True),
            sa.Column("message_id", sa.String(length=36), nullable=True),
            sa.Column("report_id", sa.String(length=36), nullable=True),
            sa.Column("reason", sa.String(length=500), nullable=False),
            sa.Column("self_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "ix_community_actions_tenant", "community_moderation_actions", ["tenant_id", "created_at"], unique=False
        )


def downgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    for name in reversed(TABLES):
        if name in existing:
            op.drop_table(name)
