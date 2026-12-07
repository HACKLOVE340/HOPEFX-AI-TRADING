"""stripe_webhook_events and users.trial_ends_at — subscription state that survives a restart

T0-07 (owner decision 2026-11-27, option A). Two records only:

* ``stripe_webhook_events``: the Stripe event ids each consumer has processed.
  The replay guard was a process-memory dict, so after a restart or on a second
  worker a replayed ``checkout.session.completed`` extended a subscription for
  free. The composite primary key (consumer, event_id) is the guard; the
  application's read before the insert is the normal path, the constraint is the
  backstop that makes concurrent deliveries safe.
* ``users.trial_ends_at``: the end of the new-user trial. NULL means no trial
  was ever granted. ``users.plan`` stays the plan authority (MO:A25 item 1).

Revision ID: v2s3t4r5i6p7
Revises: u1f2t3r4a5c6
Create Date: 2026-11-27
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "v2s3t4r5i6p7"  # pragma: allowlist secret - an alembic revision id
down_revision = "u1f2t3r4a5c6"  # pragma: allowlist secret - an alembic revision id
branch_labels = None
depends_on = None

_TABLE = "stripe_webhook_events"


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def _has_column(table: str, column: str) -> bool:
    if not _has_table(table):
        return False
    return column in {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if not _has_table(_TABLE):
        op.create_table(
            _TABLE,
            sa.Column("consumer", sa.String(64), nullable=False),
            sa.Column("event_id", sa.String(255), nullable=False),
            sa.Column("event_type", sa.String(100), nullable=False, server_default=""),
            sa.Column("processed_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("consumer", "event_id", name="pk_stripe_webhook_events"),
        )
    if _has_table("users") and not _has_column("users", "trial_ends_at"):
        with op.batch_alter_table("users") as batch:
            batch.add_column(sa.Column("trial_ends_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    if _has_column("users", "trial_ends_at"):
        with op.batch_alter_table("users") as batch:
            batch.drop_column("trial_ends_at")
    if _has_table(_TABLE):
        op.drop_table(_TABLE)
