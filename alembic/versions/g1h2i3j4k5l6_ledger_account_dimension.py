"""ledger_entries — give the ledger a chart of accounts

The defect this repairs
-----------------------
`LedgerEntry` had one account dimension, `account_id`, which identifies WHOSE book
a row belongs to. It had no way to say WHICH PART of that book moved. So
`_post_trade_to_ledger` wrote a debit to "trading_capital" and a credit to
"position_margin" as two rows carrying the SAME `account_id`, with the
distinction surviving only in free-text memos.

`get_account_balance` then summed credits-minus-debits filtered on `account_id`.
Every balanced pair therefore contributed exactly zero, and every account balance
was zero regardless of how much had been traded. The number was not merely
inaccurate; the schema made it incapable of being correct.

What this migration does
------------------------
1. Adds `ledger_account` — which part of the book the line moves — constrained to
   a fixed chart of accounts.

2. Backfills existing rows to `unclassified` rather than guessing which side of
   each pair was capital and which was margin. That information is genuinely
   absent: both rows carry the same `account_id`, and the only trace is memo text
   written by an older version of the writer. Parsing memos to reconstruct it
   would manufacture an audit trail that LOOKS reconciled and is not — the exact
   failure mode this register exists to catch. Honest gaps are recoverable;
   invented history is not.

3. Leaves `unclassified` out of per-account balances and reports it as an
   explicit reconciliation gap, so the amount of history that cannot be trusted
   is a visible number rather than an absence.

4. Adds `ledger_transactions.reversed_by`, which the model declares and no
   migration ever created. Found while making the ledger work at all: building a
   database from the migration chain and then calling `LedgerService` failed with
   ``table ledger_transactions has no column named reversed_by`` — the idempotency
   read AND the insert both name it. Any deployment whose schema came from
   migrations rather than ``create_all`` could not post a ledger transaction.

   Included here rather than in its own revision because this migration already
   alters this table, and because leaving it would mean the chart-of-accounts work
   shipped on top of a ledger that cannot write. That both paths existed and
   disagreed is the real finding: tests that build schema with ``create_all``
   cannot see a migration gap, and that is why this was invisible.

Deliberately NOT done here
--------------------------
No attempt to reconstruct historical balances. Rows written before this migration
cannot support a per-account balance, and a migration that pretended otherwise
would put a fictional opening balance underneath every future reconciliation.

Revision ID: lz7a1b2c3d4e
Revises: a1c4e7f209b3
Create Date: 2026-11-18
"""

from __future__ import annotations

import contextlib

import sqlalchemy as sa
from alembic import op

# A downgrade is best-effort by design: it must not abort half-way and leave a
# schema in neither state. Guarding each drop individually means a missing index
# (already gone, or never created because the upgrade partly failed) does not
# strand the rest of the teardown. The `noqa` below covers that pattern; the
# UPGRADE path, which is what matters for correctness, has no bare excepts.

revision = "lz7a1b2c3d4e"
down_revision = "a1c4e7f209b3"  # pragma: allowlist secret - an alembic revision id
branch_labels = None
depends_on = None

_TABLE = "ledger_entries"
_COLUMN = "ledger_account"
_CONSTRAINT = "ck_ledger_entry_ledger_account"

#: Kept as literals rather than imported from `database.models`.
#:
#: A migration is a historical record of a schema change at a point in time. If it
#: imported the live constant, a future edit to the chart of accounts would silently
#: change what this migration did — so an old database and a new one would disagree
#: about history. Alembic migrations are allowed to duplicate a constant for exactly
#: this reason.
_ACCOUNTS = (
    "trading_capital",
    "position_margin",
    "realized_pnl",
    "commission",
    "fees",
    "deposits",
    "withdrawals",
    "suspense",
    "unclassified",
)


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if _TABLE not in insp.get_table_names():
        return

    existing = {c["name"] for c in insp.get_columns(_TABLE)}
    if _COLUMN not in existing:
        # `suspense` is the server default so a writer that has not been updated
        # yet cannot insert NULL. It is a visible "someone must classify this",
        # not a silent zero.
        op.add_column(
            _TABLE,
            sa.Column(
                _COLUMN,
                sa.String(32),
                nullable=False,
                server_default="suspense",
            ),
        )

    # Existing rows: no guessing. See the module docstring.
    op.execute(sa.text(f"UPDATE {_TABLE} SET {_COLUMN} = 'unclassified'"))

    # ── ledger_transactions.reversed_by ────────────────────────────────────
    # Declared in the model, created by no migration. The idempotency lookup and
    # the insert both select/assign it, so a migration-built database could not
    # post at all.
    txn_table = "ledger_transactions"
    if txn_table in insp.get_table_names():
        txn_cols = {c["name"] for c in insp.get_columns(txn_table)}
        if "reversed_by" not in txn_cols:
            op.add_column(txn_table, sa.Column("reversed_by", sa.String(36), nullable=True))
            op.create_index("ix_ledger_transactions_reversed_by", txn_table, ["reversed_by"])

    # A database built by `Base.metadata.create_all()` already carries the index
    # (and possibly the CHECK) from the model; creating either again fails with
    # "already exists". Create only what is missing, so this revision upgrades a
    # create_all database as its siblings do.
    values = ", ".join(f"'{a}'" for a in _ACCOUNTS)
    index_name = f"ix_{_TABLE}_{_COLUMN}"
    have_index = index_name in {ix["name"] for ix in insp.get_indexes(_TABLE)}
    have_check = _CONSTRAINT in {ck.get("name") for ck in insp.get_check_constraints(_TABLE)}
    if not (have_index and have_check):
        with op.batch_alter_table(_TABLE) as batch:
            if not have_check:
                batch.create_check_constraint(_CONSTRAINT, f"{_COLUMN} IN ({values})")
            if not have_index:
                batch.create_index(index_name, [_COLUMN])

    # From here on, new rows must name their account explicitly. The default is
    # dropped so a caller cannot inherit 'suspense' by forgetting.
    with op.batch_alter_table(_TABLE) as batch:
        batch.alter_column(_COLUMN, server_default=None)


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if _TABLE not in insp.get_table_names():
        return
    existing = {c["name"] for c in insp.get_columns(_TABLE)}
    txn_table = "ledger_transactions"
    if txn_table in insp.get_table_names():
        txn_cols = {c["name"] for c in insp.get_columns(txn_table)}
        if "reversed_by" in txn_cols:
            with op.batch_alter_table(txn_table) as batch:
                with contextlib.suppress(Exception):  # index may already be gone
                    batch.drop_index("ix_ledger_transactions_reversed_by")
                batch.drop_column("reversed_by")

    if _COLUMN in existing:
        with op.batch_alter_table(_TABLE) as batch:
            with contextlib.suppress(Exception):  # index may already be gone
                batch.drop_index(f"ix_{_TABLE}_{_COLUMN}")
            with contextlib.suppress(Exception):  # constraint may already be gone
                batch.drop_constraint(_CONSTRAINT, type_="check")
            batch.drop_column(_COLUMN)
