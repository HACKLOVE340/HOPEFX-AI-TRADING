"""finance foundation — Stage 1 financial integrity tables

Creates the seven tables that back HOPEFX's Stage 1 Financial Foundation:

* ``ledger_transactions``  — double-entry transaction header
* ``ledger_entries``       — debit/credit line items
* ``broker_snapshots``     — broker-reported account state for reconciliation
* ``reconciliations``      — internal-vs-broker comparison records
* ``position_events``      — position lifecycle events (Invariant D)
* ``risk_decisions``       — persisted risk decisions with policy version + TTL
* ``event_outbox``         — transactional outbox for durable event delivery

These tables implement the financial invariants defined in the HOPEFX
architecture: balanced double-entry (A), decimal precision (B), immutable
history with append-only reversals (C), position explainability (D),
reconciliation (E), and idempotency (F).

Numeric columns use ``Numeric(20, 8)`` — exact decimal, never float —
matching the application-layer ``Decimal`` arithmetic in ``finance/``.

Revision ID: f6e5d4c3b2a1
Revises: e7k1r2g3s4t5
Create Date: 2026-11-14
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "f6e5d4c3b2a1"
down_revision = "e7k1r2g3s4t5"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    """Idempotent guard, matching the convention in preceding migrations."""
    bind = op.get_bind()
    return sa.inspect(bind).has_table(name)


# BigInteger on PostgreSQL, Integer on SQLite so it aliases rowid.
_PK = sa.BigInteger().with_variant(sa.Integer, "sqlite")


def upgrade() -> None:
    # ── ledger_transactions ──────────────────────────────────────────────────
    if not _has_table("ledger_transactions"):
        op.create_table(
            "ledger_transactions",
            sa.Column("id", _PK, primary_key=True, autoincrement=True),
            sa.Column("transaction_id", sa.String(36), unique=True, nullable=False),
            sa.Column("account_id", sa.String(50), nullable=False),
            sa.Column("reference", sa.String(120), nullable=True),
            sa.Column("idempotency_key", sa.String(120), nullable=True),
            sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
            sa.Column("currency", sa.String(10), nullable=False, server_default="USD"),
            sa.Column("description", sa.String(200), nullable=True),
            sa.Column("created_by", sa.String(100), nullable=True),
            sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint(
                "status IN ('pending', 'posted', 'reversed')",
                name="ck_ledger_txn_status",
            ),
            sa.UniqueConstraint(
                "account_id", "idempotency_key", name="uq_ledger_txn_idempotency"
            ),
        )
        op.create_index("ix_ledger_txn_transaction_id", "ledger_transactions", ["transaction_id"])
        op.create_index("ix_ledger_txn_account_id", "ledger_transactions", ["account_id"])
        op.create_index("ix_ledger_txn_reference", "ledger_transactions", ["reference"])
        op.create_index("ix_ledger_txn_status", "ledger_transactions", ["status"])

    # ── ledger_entries ──────────────────────────────────────────────────────
    if not _has_table("ledger_entries"):
        op.create_table(
            "ledger_entries",
            sa.Column("id", _PK, primary_key=True, autoincrement=True),
            sa.Column("entry_id", sa.String(36), unique=True, nullable=False),
            sa.Column("transaction_id", sa.String(36), nullable=False),
            sa.Column("account_id", sa.String(50), nullable=False),
            sa.Column("entry_type", sa.String(10), nullable=False),
            sa.Column("amount", sa.Numeric(20, 8), nullable=False),
            sa.Column("currency", sa.String(10), nullable=False, server_default="USD"),
            sa.Column("memo", sa.String(200), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint(
                "entry_type IN ('debit', 'credit')",
                name="ck_ledger_entry_type",
            ),
            sa.CheckConstraint(
                "amount >= 0",
                name="ck_ledger_entry_amount_nonneg",
            ),
        )
        op.create_index("ix_ledger_entry_entry_id", "ledger_entries", ["entry_id"])
        op.create_index("ix_ledger_entry_transaction_id", "ledger_entries", ["transaction_id"])
        op.create_index("ix_ledger_entry_account_id", "ledger_entries", ["account_id"])

    # ── broker_snapshots ───────────────────────────────────────────────────
    if not _has_table("broker_snapshots"):
        op.create_table(
            "broker_snapshots",
            sa.Column("id", _PK, primary_key=True, autoincrement=True),
            sa.Column("snapshot_id", sa.String(36), unique=True, nullable=False),
            sa.Column("account_id", sa.String(50), nullable=False),
            sa.Column("broker_name", sa.String(50), nullable=False),
            sa.Column("reported_equity", sa.Numeric(20, 8), nullable=False),
            sa.Column("reported_balance", sa.Numeric(20, 8), nullable=False),
            sa.Column("reported_margin_used", sa.Numeric(20, 8), nullable=False, server_default="0"),
            sa.Column("reported_free_margin", sa.Numeric(20, 8), nullable=False, server_default="0"),
            sa.Column("currency", sa.String(10), nullable=False, server_default="USD"),
            sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("provider", sa.String(100), nullable=True),
        )
        op.create_index("ix_broker_snap_snapshot_id", "broker_snapshots", ["snapshot_id"])
        op.create_index("ix_broker_snap_account_id", "broker_snapshots", ["account_id"])
        op.create_index("ix_broker_snap_observed_at", "broker_snapshots", ["observed_at"])

    # ── reconciliations ────────────────────────────────────────────────────
    if not _has_table("reconciliations"):
        op.create_table(
            "reconciliations",
            sa.Column("id", _PK, primary_key=True, autoincrement=True),
            sa.Column("reconciliation_id", sa.String(36), unique=True, nullable=False),
            sa.Column("account_id", sa.String(50), nullable=False),
            sa.Column("broker_name", sa.String(50), nullable=False),
            sa.Column("snapshot_id", sa.String(36), nullable=True),
            sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
            sa.Column("internal_equity", sa.Numeric(20, 8), nullable=True),
            sa.Column("broker_equity", sa.Numeric(20, 8), nullable=True),
            sa.Column("equity_difference", sa.Numeric(20, 8), nullable=True),
            sa.Column("internal_balance", sa.Numeric(20, 8), nullable=True),
            sa.Column("broker_balance", sa.Numeric(20, 8), nullable=True),
            sa.Column("balance_difference", sa.Numeric(20, 8), nullable=True),
            sa.Column("discrepancy_reason", sa.Text(), nullable=True),
            sa.Column("resolution_note", sa.Text(), nullable=True),
            sa.Column("resolved_by", sa.String(100), nullable=True),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint(
                "status IN ('pending', 'matched', 'discrepancy', 'resolved', 'escalated')",
                name="ck_reconciliation_status",
            ),
        )
        op.create_index("ix_reconciliation_reconciliation_id", "reconciliations", ["reconciliation_id"])
        op.create_index("ix_reconciliation_account_id", "reconciliations", ["account_id"])
        op.create_index("ix_reconciliation_status", "reconciliations", ["status"])
        op.create_index("ix_reconciliation_created_at", "reconciliations", ["created_at"])

    # ── position_events ───────────────────────────────────────────────────
    if not _has_table("position_events"):
        op.create_table(
            "position_events",
            sa.Column("id", _PK, primary_key=True, autoincrement=True),
            sa.Column("event_id", sa.String(36), unique=True, nullable=False),
            sa.Column("account_id", sa.String(50), nullable=False),
            sa.Column("instrument", sa.String(50), nullable=False),
            sa.Column("event_type", sa.String(20), nullable=False),
            sa.Column("quantity_change", sa.Numeric(20, 8), nullable=False),
            sa.Column("entry_price", sa.Numeric(20, 8), nullable=True),
            sa.Column("reference", sa.String(120), nullable=True),
            sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint(
                "event_type IN ('open', 'close', 'adjust', 'corporate_action')",
                name="ck_position_event_type",
            ),
        )
        op.create_index("ix_position_event_event_id", "position_events", ["event_id"])
        op.create_index("ix_position_event_account_id", "position_events", ["account_id"])
        op.create_index("ix_position_event_instrument", "position_events", ["instrument"])
        op.create_index("ix_position_event_occurred_at", "position_events", ["occurred_at"])

    # ── risk_decisions ────────────────────────────────────────────────────
    if not _has_table("risk_decisions"):
        op.create_table(
            "risk_decisions",
            sa.Column("id", _PK, primary_key=True, autoincrement=True),
            sa.Column("decision_id", sa.String(36), unique=True, nullable=False),
            sa.Column("account_id", sa.String(50), nullable=False),
            sa.Column("order_id", sa.String(50), nullable=True),
            sa.Column("decision", sa.String(20), nullable=False),
            sa.Column("policy_version", sa.String(50), nullable=False),
            sa.Column("reason_codes", sa.Text(), nullable=True),
            sa.Column("inputs_json", sa.Text(), nullable=True),
            sa.Column("limits_evaluated", sa.Text(), nullable=True),
            sa.Column("decision_expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("decided_by", sa.String(100), nullable=True),
            sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint(
                "decision IN ('approved', 'rejected', 'suspended')",
                name="ck_risk_decision_decision",
            ),
        )
        op.create_index("ix_risk_decision_decision_id", "risk_decisions", ["decision_id"])
        op.create_index("ix_risk_decision_account_id", "risk_decisions", ["account_id"])
        op.create_index("ix_risk_decision_order_id", "risk_decisions", ["order_id"])
        op.create_index("ix_risk_decision_decision", "risk_decisions", ["decision"])
        op.create_index("ix_risk_decision_expires_at", "risk_decisions", ["decision_expires_at"])
        op.create_index("ix_risk_decision_decided_at", "risk_decisions", ["decided_at"])

    # ── event_outbox ──────────────────────────────────────────────────────
    if not _has_table("event_outbox"):
        op.create_table(
            "event_outbox",
            sa.Column("id", _PK, primary_key=True, autoincrement=True),
            sa.Column("event_id", sa.String(36), unique=True, nullable=False),
            sa.Column("event_type", sa.String(100), nullable=False),
            sa.Column("aggregate_id", sa.String(100), nullable=False),
            sa.Column("payload_json", sa.Text(), nullable=False),
            sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
            sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("error_json", sa.Text(), nullable=True),
            sa.Column("claimed_by", sa.String(100), nullable=True),
            sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
            sa.CheckConstraint(
                "status IN ('pending', 'published', 'retry', 'dead_letter')",
                name="ck_event_outbox_status",
            ),
        )
        op.create_index("ix_event_outbox_event_id", "event_outbox", ["event_id"])
        op.create_index("ix_event_outbox_event_type", "event_outbox", ["event_type"])
        op.create_index("ix_event_outbox_aggregate_id", "event_outbox", ["aggregate_id"])
        op.create_index("ix_event_outbox_status", "event_outbox", ["status"])
        op.create_index("ix_event_outbox_created_at", "event_outbox", ["created_at"])

    # ── lifecycle_states ─────────────────────────────────────────────────
    if not _has_table("lifecycle_states"):
        op.create_table(
            "lifecycle_states",
            sa.Column("id", _PK, primary_key=True, autoincrement=True),
            sa.Column("component_id", sa.String(100), nullable=False),
            sa.Column("component_type", sa.String(20), nullable=False),
            sa.Column("current_status", sa.String(40), nullable=False),
            sa.Column("transition_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("component_type", "component_id", name="uq_lifecycle_component"),
        )
        op.create_index("ix_lifecycle_states_component_id", "lifecycle_states", ["component_id"])
        op.create_index("ix_lifecycle_states_component_type", "lifecycle_states", ["component_type"])
        op.create_index("ix_lifecycle_states_current_status", "lifecycle_states", ["current_status"])
        op.create_index("ix_lifecycle_states_created_at", "lifecycle_states", ["created_at"])

    # ── event_consumer_state ─────────────────────────────────────────────
    if not _has_table("event_consumer_state"):
        op.create_table(
            "event_consumer_state",
            sa.Column("id", _PK, primary_key=True, autoincrement=True),
            sa.Column("scope", sa.String(50), nullable=False),
            sa.Column("event_id", sa.String(36), nullable=False),
            sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("scope", "event_id", name="uq_event_consumer_scope_event"),
        )
        op.create_index("ix_event_consumer_state_scope", "event_consumer_state", ["scope"])
        op.create_index("ix_event_consumer_state_event_id", "event_consumer_state", ["event_id"])

    # ── memory_category_entries ──────────────────────────────────────────
    if not _has_table("memory_category_entries"):
        op.create_table(
            "memory_category_entries",
            sa.Column("id", _PK, primary_key=True, autoincrement=True),
            sa.Column("entry_id", sa.String(36), unique=True, nullable=False),
            sa.Column("category", sa.String(20), nullable=False),
            sa.Column("agent_id", sa.String(100), nullable=False),
            sa.Column("division", sa.String(50), nullable=True),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("metadata_json", sa.Text(), nullable=True),
            sa.Column("verified", sa.Boolean(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_memory_category_entries_entry_id", "memory_category_entries", ["entry_id"])
        op.create_index("ix_memory_category_entries_category", "memory_category_entries", ["category"])
        op.create_index("ix_memory_category_entries_agent_id", "memory_category_entries", ["agent_id"])
        op.create_index("ix_memory_category_entries_division", "memory_category_entries", ["division"])
        op.create_index("ix_memory_category_entries_created_at", "memory_category_entries", ["created_at"])

    # ── red_team_findings ────────────────────────────────────────────────
    if not _has_table("red_team_findings"):
        op.create_table(
            "red_team_findings",
            sa.Column("id", _PK, primary_key=True, autoincrement=True),
            sa.Column("finding_id", sa.String(36), unique=True, nullable=False),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("severity", sa.String(20), nullable=False, server_default="medium"),
            sa.Column("division", sa.String(50), nullable=True),
            sa.Column("reported_by", sa.String(100), nullable=False),
            sa.Column("reported_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("reviewed_by", sa.String(100), nullable=True),
            sa.Column("review_decision", sa.String(20), nullable=True),
            sa.Column("review_notes", sa.Text(), nullable=True),
            sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        )
        op.create_index("ix_red_team_findings_finding_id", "red_team_findings", ["finding_id"])
        op.create_index("ix_red_team_findings_division", "red_team_findings", ["division"])
        op.create_index("ix_red_team_findings_status", "red_team_findings", ["status"])


def downgrade() -> None:
    tables = [
        "red_team_findings",
        "memory_category_entries",
        "event_consumer_state",
        "lifecycle_states",
        "event_outbox",
        "risk_decisions",
        "position_events",
        "reconciliations",
        "broker_snapshots",
        "ledger_entries",
        "ledger_transactions",
    ]
    for table in tables:
        if not _has_table(table):
            continue
        op.drop_table(table)
