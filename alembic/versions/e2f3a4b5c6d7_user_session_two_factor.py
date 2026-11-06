"""Carry TOTP verification on refresh sessions

Revision ID: e2f3a4b5c6d7
Revises: d1e2f3a4b5c6
Create Date: 2026-10-18

Why: the Super Admin 2FA dependency (``require_superadmin_2fa``) reads the
``two_factor_verified`` claim on the access token. Access tokens are reissued
on every refresh, and the refresh path had no record of whether the session
was TOTP-verified at login, so the claim was silently lost after the first
refresh. Storing it on the refresh session lets rotation carry it forward.

Existing rows default to false, so pre-migration sessions must log in again
with TOTP before they can reach 2FA-gated routes. That is the fail-closed
direction.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e2f3a4b5c6d7"  # pragma: allowlist secret
down_revision = "d1e2f3a4b5c6"  # pragma: allowlist secret
branch_labels = None
depends_on = None

_TABLE = "user_sessions"
_COLUMN = "two_factor_verified"


def _has_column(bind) -> bool:
    inspector = sa.inspect(bind)
    return any(col["name"] == _COLUMN for col in inspector.get_columns(_TABLE))


def upgrade() -> None:
    bind = op.get_bind()
    if _has_column(bind):
        return
    op.add_column(
        _TABLE,
        sa.Column(
            _COLUMN,
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    bind = op.get_bind()
    if not _has_column(bind):
        return
    with op.batch_alter_table(_TABLE) as batch:
        batch.drop_column(_COLUMN)
