# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""give trade_journal the columns JournalEntry requires (F-49)

Revision ID: a9b8c7d6e5f4
Revises: e7f8a9b0c1d2
Create Date: 2026-10-13 00:00:00.000000

`api/journal.py` answers with `JournalEntry`, which requires `symbol`, `side`,
`entry_price`, `size` and `opened_at` — and `trade_journal` had none of them. The
table stores a *note* (title, notes, tags, emotion, rating, setup_quality,
lessons_learned, screenshot_url); the API describes a *trade snapshot with a
note*. Every read of a stored row raised `ValidationError`, so `/journal` was
empty for every account and `GET /journal/trades/{id}` answered **500**.

The route names settle which side is canonical — the endpoints are
`/api/journal/trades`, the model is `JournalEntry`, and the list filter reads a
`symbol` column that did not exist — so this migration **adds** the snapshot
columns rather than removing the note columns. Nothing is dropped and no
existing row is rewritten: every new column is nullable, because an entry that
records no trade is still a note this table was built to hold, and a value that
was never recorded must read as absent rather than as zero.

The same revision is mirrored in `database/models.py`, which the
create-all/migration equivalence test compares against this file.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers
revision = "a9b8c7d6e5f4"
down_revision = "e7f8a9b0c1d2"
branch_labels = None
depends_on = None


_TABLE = "trade_journal"

#: The snapshot, as (name, type) — all nullable, for the reasons in the docstring.
_COLUMNS = (
    ("symbol", sa.String(32)),
    ("side", sa.String(16)),
    ("entry_price", sa.Float()),
    ("exit_price", sa.Float()),
    ("size", sa.Float()),
    ("pnl", sa.Float()),
    ("opened_at", sa.DateTime(timezone=True)),
    ("closed_at", sa.DateTime(timezone=True)),
    # Nullable on purpose: "the trader did not record whether they followed the
    # rules" is a different fact from "they did", and a Boolean default of true
    # would have made the two indistinguishable in the self-assessment.
    ("followed_rules", sa.Boolean()),
)


def _existing_columns() -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if _TABLE not in inspector.get_table_names():
        return set()
    return {column["name"] for column in inspector.get_columns(_TABLE)}


def upgrade() -> None:
    """Add what is missing, and only what is missing.

    Guarded like its siblings: a deployment stood up by `create_all()` already
    has these columns (the model carries them), and an unguarded `add_column`
    would fail there with "duplicate column name" — which is precisely the
    defect MIGRATE-OVER-CREATEALL was about, one migration later.
    """
    present = _existing_columns()
    if not present:
        return
    for name, column_type in _COLUMNS:
        if name not in present:
            op.add_column(_TABLE, sa.Column(name, column_type, nullable=True))


def downgrade() -> None:
    present = _existing_columns()
    for name, _type in reversed(_COLUMNS):
        if name in present:
            op.drop_column(_TABLE, name)
