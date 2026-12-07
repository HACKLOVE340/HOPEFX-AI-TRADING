# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""record on the session whether its login proved a second factor (F-86)

Revision ID: b0c9d8e7f6a5
Revises: a9b8c7d6e5f4
Create Date: 2026-10-13 23:10:00.000000

Reproduced against the running platform before this existed:

    POST /api/v1/auth/login   {password, totp_code}  → 200  two_factor_verified = true
    POST /api/v1/auth/refresh {refresh_token}        → 200  two_factor_verified = false
    GET  /api/superadmin/step-up/status (the rotated) → 403 "log in again with a valid TOTP code"

`AuthService.refresh` issued the rotated access token with no second-factor
argument, so the claim died on the first rotation. It could only ever have died:
the claim lived in the token, and rotation replaces the token. The evidence
belongs to the *session*, which is what actually completed the login.

Why a column and not a derivation. `bool(user.totp_enabled)` is cheaper and
wrong: it reads the account's current setting where the claim must record what
*this session* proved. A session opened before the account enrolled a factor
would be promoted to verified by its own rotation, and a stolen refresh token
from that window would mint a "2FA-verified" superadmin token. The column
carries the evidence; a session that never proved a factor stays false however
the account is configured.

Non-nullable with a false server default (`sa.false()`: `0` on SQLite, `false` on
PostgreSQL, which refuses an integer default on a boolean), deliberately: every session row written
before this revision reads as **not verified**, which is the fail-closed reading
for the guard in `api/superadmin/_shared.require_superadmin_2fa`. Null-as-true
would have handed a rolling upgrade a window in which old sessions looked
verified. Existing sessions are not rewritten here — the token they hold still
works for everything except the nuclear surfaces, and the next login records the
evidence properly.

Guarded per column like its siblings (`a9b8c7d6e5f4` and the ones before it): a
deployment stood up by `create_all()` already has this column from
`database/user_models.py`, and an unguarded `add_column` fails there with
"duplicate column name".
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers
revision = "b0c9d8e7f6a5"
down_revision = "a9b8c7d6e5f4"
branch_labels = None
depends_on = None


_TABLE = "user_sessions"
_COLUMN = "two_factor_verified"


def _existing_columns() -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if _TABLE not in inspector.get_table_names():
        return set()
    return {column["name"] for column in inspector.get_columns(_TABLE)}


def upgrade() -> None:
    present = _existing_columns()
    if not present or _COLUMN in present:
        return
    # `false()`, not `sa.text("0")`: PostgreSQL refuses `DEFAULT 0` on a boolean column
    # ("column is of type boolean but default expression is of type integer"), so this ADD
    # COLUMN could not run on a deployment that reached it without the column. The sibling
    # migration e2f3a4b5c6d7 already used sa.false(); the two had drifted apart in the one
    # place that matters. Existing databases are untouched either way — the `_COLUMN in
    # present` guard above returns early, so correcting the default cannot change a schema
    # that already has it.
    op.add_column(
        _TABLE,
        sa.Column(_COLUMN, sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    present = _existing_columns()
    if _COLUMN in present:
        op.drop_column(_TABLE, _COLUMN)
