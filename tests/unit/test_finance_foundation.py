# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Tests for the Stage 1 Financial Foundation services.

Covers:
- LedgerService: balanced double-entry posting, idempotency, reversals
- ReconciliationService: snapshot recording, tolerance comparison
- RiskDecisionService: decision recording, TTL expiry, validity checks
- PositionEventService: event recording, position consistency verification
- LifecycleManager: strategy/model/agent lifecycle state machines
- OutboxPublisher: transactional outbox event recording
- RiskEnforcementService: unified risk enforcement with decision persistence
- OMS OrderStatus: extended state machine transitions

These tests use in-memory SQLite where possible and mock the
database session to avoid external dependencies.
"""

from __future__ import annotations

import json
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch


# ═══════════════════════════════════════════════════════════════════════════
# LedgerService Tests (UNI-002)
# ═══════════════════════════════════════════════════════════════════════════


class TestLedgerService(unittest.TestCase):
    """Verify double-entry ledger posting and idempotency."""

    def setUp(self) -> None:
        from finance.ledger import LedgerService

        self.service = LedgerService()
        self._patch_session()

    def _patch_session(self) -> None:
        self._mock_session = MagicMock()
        self._mock_session.query.return_value.filter.return_value.first.return_value = None
        self._patcher = patch.object(self.service, "_session", return_value=self._mock_session)
        self._patcher.start()
        self.addCleanup(self._patcher.stop)

    def test_create_balanced_transaction(self) -> None:
        """A transaction with equal debits and credits succeeds."""
        result = self.service.create_transaction(
            account_id="acc-1",
            entries=[
                {
                    "entry_type": "debit",
                    "amount": Decimal("100.00"),
                    "account": "cash",
                    "ledger_account": "trading_capital",
                },
                {
                    "entry_type": "credit",
                    "amount": Decimal("100.00"),
                    "account": "margin",
                    "ledger_account": "position_margin",
                },
            ],
            reference="trade-001",
            idempotency_key="key-001",
        )
        self.assertEqual(result["status"], "posted")
        self.assertEqual(result["entry_count"], 2)

    def test_create_unbalanced_transaction_fails(self) -> None:
        """A transaction where debits != credits is rejected."""
        from finance.ledger import LedgerTransactionError

        with self.assertRaises(LedgerTransactionError):
            self.service.create_transaction(
                account_id="acc-1",
                entries=[
                    {
                        "entry_type": "debit",
                        "amount": Decimal("100.00"),
                        "account": "cash",
                        "ledger_account": "trading_capital",
                    },
                    {
                        "entry_type": "credit",
                        "amount": Decimal("50.00"),
                        "account": "margin",
                        "ledger_account": "position_margin",
                    },
                ],
                reference="trade-001",
                idempotency_key="key-002",
            )

    def test_idempotent_transaction(self) -> None:
        """The same idempotency key returns the same transaction, not a new one."""
        # First call returns a transaction
        self.service.create_transaction(
            account_id="acc-1",
            entries=[
                {
                    "entry_type": "debit",
                    "amount": Decimal("100.00"),
                    "account": "cash",
                    "ledger_account": "trading_capital",
                },
                {
                    "entry_type": "credit",
                    "amount": Decimal("100.00"),
                    "account": "margin",
                    "ledger_account": "position_margin",
                },
            ],
            reference="trade-001",
            idempotency_key="key-003",
        )
        # Second call with same key — mock existing lookup
        existing = MagicMock()
        existing.transaction_id = "existing-id"
        self._mock_session.query.return_value.filter.return_value.first.return_value = existing
        result = self.service.create_transaction(
            account_id="acc-1",
            entries=[
                {
                    "entry_type": "debit",
                    "amount": Decimal("100.00"),
                    "account": "cash",
                    "ledger_account": "trading_capital",
                },
                {
                    "entry_type": "credit",
                    "amount": Decimal("100.00"),
                    "account": "margin",
                    "ledger_account": "position_margin",
                },
            ],
            reference="trade-001",
            idempotency_key="key-003",
        )
        self.assertTrue(result["idempotent_replay"])

    def test_get_account_balance(self) -> None:
        """An empty ledger reads 0, and a posted sum is returned as summed.

        Rewritten 2026-11-19 for 965fe6367. The old version mocked
        `query().filter().all()`, a chain the balance query never used, and it
        passed only because the old query raised and `except` returned 0 (the
        commit records that the old query never executed). The balance is now
        one SQL aggregate read with `.first()`, debits positive. This test
        drives that chain: an empty sum (NULL) must read as 0, and a real sum
        must come back unchanged rather than being replaced by 0. The sign
        convention and real-database behaviour are pinned in
        tests/unit/test_ledger_balance_is_meaningful.py.
        """
        chain = self._mock_session.query.return_value.join.return_value.filter.return_value
        chain.first.return_value = (None,)
        self.assertEqual(self.service.get_account_balance("acc-1", "USD"), Decimal("0"))
        chain.first.return_value = (Decimal("42.50"),)
        self.assertEqual(self.service.get_account_balance("acc-1", "USD"), Decimal("42.50"))

    def test_currency_mismatch_blocks_balance(self) -> None:
        """A transaction that balances globally but not per-currency is rejected.

        USD debit of 100 + EUR credit of 100 sums to the same numeric
        value but is a currency mismatch — they cannot cancel.
        """
        from finance.ledger import LedgerTransactionError

        with self.assertRaises(LedgerTransactionError) as ctx:
            self.service.create_transaction(
                account_id="acc-1",
                entries=[
                    {
                        "entry_type": "debit",
                        "amount": Decimal("100.00"),
                        "currency": "USD",
                        "account": "cash",
                        "ledger_account": "trading_capital",
                    },
                    {
                        "entry_type": "credit",
                        "amount": Decimal("100.00"),
                        "currency": "EUR",
                        "account": "margin",
                        "ledger_account": "position_margin",
                    },
                ],
                reference="trade-fx-mismatch",
                idempotency_key="key-fx-001",
            )
        self.assertIn("per currency", str(ctx.exception))

    def test_multi_currency_balanced_transaction_succeeds(self) -> None:
        """A transaction that balances per-currency succeeds."""
        result = self.service.create_transaction(
            account_id="acc-1",
            entries=[
                {
                    "entry_type": "debit",
                    "amount": Decimal("100.00"),
                    "currency": "USD",
                    "account": "cash",
                    "ledger_account": "trading_capital",
                },
                {
                    "entry_type": "credit",
                    "amount": Decimal("100.00"),
                    "currency": "USD",
                    "account": "margin",
                    "ledger_account": "position_margin",
                },
                {
                    "entry_type": "debit",
                    "amount": Decimal("200.00"),
                    "currency": "EUR",
                    "account": "cash",
                    "ledger_account": "trading_capital",
                },
                {
                    "entry_type": "credit",
                    "amount": Decimal("200.00"),
                    "currency": "EUR",
                    "account": "margin",
                    "ledger_account": "position_margin",
                },
            ],
            reference="trade-multi-ccy",
            idempotency_key="key-fx-002",
        )
        self.assertEqual(result["status"], "posted")
        self.assertEqual(result["entry_count"], 4)

    def test_missing_idempotency_key_rejected(self) -> None:
        """Financial transactions require an idempotency key (Invariant F)."""
        from finance.ledger import LedgerTransactionError

        with self.assertRaises(LedgerTransactionError) as ctx:
            self.service.create_transaction(
                account_id="acc-1",
                entries=[
                    {
                        "entry_type": "debit",
                        "amount": Decimal("100.00"),
                        "account": "cash",
                        "ledger_account": "trading_capital",
                    },
                    {
                        "entry_type": "credit",
                        "amount": Decimal("100.00"),
                        "account": "margin",
                        "ledger_account": "position_margin",
                    },
                ],
                reference="trade-no-key",
                # no idempotency_key — must be rejected
            )
        self.assertIn("mandatory", str(ctx.exception))

    def test_empty_idempotency_key_rejected(self) -> None:
        """An empty-string idempotency key is treated as missing and rejected."""
        from finance.ledger import LedgerTransactionError

        with self.assertRaises(LedgerTransactionError) as ctx:
            self.service.create_transaction(
                account_id="acc-1",
                entries=[
                    {
                        "entry_type": "debit",
                        "amount": Decimal("100.00"),
                        "account": "cash",
                        "ledger_account": "trading_capital",
                    },
                    {
                        "entry_type": "credit",
                        "amount": Decimal("100.00"),
                        "account": "margin",
                        "ledger_account": "position_margin",
                    },
                ],
                reference="trade-empty-key",
                idempotency_key="",
            )
        self.assertIn("mandatory", str(ctx.exception))


# ═══════════════════════════════════════════════════════════════════════════
# ReconciliationService Tests (UNI-004)
# ═══════════════════════════════════════════════════════════════════════════


class TestReconciliationService(unittest.TestCase):
    """Verify broker snapshot recording and reconciliation."""

    def setUp(self) -> None:
        from finance.reconciliation import ReconciliationService

        self.service = ReconciliationService()
        self._mock_session = MagicMock()
        self._patcher = patch.object(self.service, "_session", return_value=self._mock_session)
        self._patcher.start()
        self.addCleanup(self._patcher.stop)

    def test_record_broker_snapshot(self) -> None:
        """A broker snapshot is recorded."""
        result = self.service.record_broker_snapshot(
            account_id="acc-1",
            broker_name="mt5",
            reported_equity=Decimal("10000.00"),
            reported_balance=Decimal("9000.00"),
        )
        self.assertEqual(result["broker_name"], "mt5")
        self.assertEqual(result["reported_equity"], "10000.00")

    def test_reconcile_matched(self) -> None:
        """Internal equity matching broker equity produces a matched record."""
        snapshot = MagicMock()
        snapshot.id = "snap-1"
        snapshot.snapshot_id = "snap-1"
        snapshot.reported_equity = Decimal("10000.00")
        snapshot.reported_balance = Decimal("9000.00")
        snapshot.broker_name = "mt5"
        self._mock_session.query.return_value.filter.return_value.first.return_value = snapshot

        result = self.service.reconcile(
            account_id="acc-1",
            broker_name="mt5",
            snapshot_id="snap-1",
            internal_equity=Decimal("10000.00"),
            internal_balance=Decimal("9000.00"),
            equity_tolerance=Decimal("0.01"),
            balance_tolerance=Decimal("0.01"),
        )
        self.assertEqual(result["status"], "matched")
        self.assertEqual(result["equity_difference"], "0.00")

    def test_reconcile_discrepancy(self) -> None:
        """A difference beyond tolerance produces a discrepancy."""
        snapshot = MagicMock()
        snapshot.id = "snap-2"
        snapshot.snapshot_id = "snap-2"
        snapshot.reported_equity = Decimal("10000.00")
        snapshot.reported_balance = Decimal("9000.00")
        snapshot.broker_name = "mt5"
        self._mock_session.query.return_value.filter.return_value.first.return_value = snapshot

        result = self.service.reconcile(
            account_id="acc-1",
            broker_name="mt5",
            snapshot_id="snap-2",
            internal_equity=Decimal("9500.00"),
            internal_balance=Decimal("9000.00"),
            equity_tolerance=Decimal("0.01"),
            balance_tolerance=Decimal("0.01"),
        )
        self.assertEqual(result["status"], "discrepancy")
        self.assertEqual(result["equity_difference"], "-500.00")


# ═══════════════════════════════════════════════════════════════════════════
# RiskDecisionService Tests (UNI-011)
# ═══════════════════════════════════════════════════════════════════════════


class TestRiskDecisionService(unittest.TestCase):
    """Verify risk decision recording, TTL, and validity."""

    def setUp(self) -> None:
        from finance.risk_decision import RiskDecisionService

        self.service = RiskDecisionService()
        self._mock_session = MagicMock()
        self._patcher = patch.object(self.service, "_session", return_value=self._mock_session)
        self._patcher.start()
        self.addCleanup(self._patcher.stop)

    def test_record_decision(self) -> None:
        """A risk decision is recorded with policy version."""
        result = self.service.record_decision(
            account_id="acc-1",
            decision="approved",
            policy_version="v1.0",
            reason_codes=["ok"],
            inputs={"symbol": "EURUSD"},
            limits_evaluated={"max_notional": "100000"},
        )
        self.assertEqual(result["decision"], "approved")
        self.assertEqual(result["policy_version"], "v1.0")

    def test_is_decision_valid_not_found(self) -> None:
        """An unknown decision ID is invalid."""
        self._mock_session.query.return_value.filter.return_value.first.return_value = None
        self.assertFalse(self.service.is_decision_valid("unknown-id"))

    def test_is_decision_valid_expired(self) -> None:
        """An expired decision is invalid."""
        record = MagicMock()
        record.decision = "approved"
        record.decision_expires_at = datetime.now(UTC) - timedelta(hours=1)
        self._mock_session.query.return_value.filter.return_value.first.return_value = record
        self.assertFalse(self.service.is_decision_valid("expired-id"))

    def test_is_decision_valid_active(self) -> None:
        """An approved, non-expired decision is valid."""
        record = MagicMock()
        record.decision = "approved"
        record.decision_expires_at = datetime.now(UTC) + timedelta(hours=1)
        self._mock_session.query.return_value.filter.return_value.first.return_value = record
        self.assertTrue(self.service.is_decision_valid("active-id"))

    def test_is_decision_valid_rejected(self) -> None:
        """A rejected decision is invalid."""
        record = MagicMock()
        record.decision = "rejected"
        record.decision_expires_at = None
        self._mock_session.query.return_value.filter.return_value.first.return_value = record
        self.assertFalse(self.service.is_decision_valid("rejected-id"))


# ═══════════════════════════════════════════════════════════════════════════
# PositionEventService Tests (UNI-010)
# ═══════════════════════════════════════════════════════════════════════════


class TestPositionEventService(unittest.TestCase):
    """Verify position event recording and consistency verification."""

    def setUp(self) -> None:
        from finance.position_events import PositionEventService

        self.service = PositionEventService()
        self._mock_session = MagicMock()
        self._patcher = patch.object(self.service, "_session", return_value=self._mock_session)
        self._patcher.start()
        self.addCleanup(self._patcher.stop)

    def test_record_event(self) -> None:
        """A position event is recorded."""
        result = self.service.record_event(
            account_id="acc-1",
            instrument="EURUSD",
            event_type="open",
            quantity_change=Decimal("1.0"),
            entry_price=Decimal("1.1000"),
            reference="trade-001",
        )
        self.assertEqual(result["event_type"], "open")
        self.assertEqual(result["quantity_change"], "1.0")

    def test_record_invalid_event_type(self) -> None:
        """An invalid event type is rejected."""
        from finance.position_events import PositionEventError

        with self.assertRaises(PositionEventError):
            self.service.record_event(
                account_id="acc-1",
                instrument="EURUSD",
                event_type="invalid_type",
                quantity_change=Decimal("1.0"),
            )

    def test_verify_position_consistency(self) -> None:
        """Position consistency check compares event sum vs expected."""
        from decimal import Decimal

        mock_event1 = MagicMock()
        mock_event1.quantity_change = Decimal("1.0")
        mock_event2 = MagicMock()
        mock_event2.quantity_change = Decimal("2.0")

        # verify_position_consistency now queries directly (no limit)
        self._mock_session.query.return_value.filter.return_value.order_by.return_value.all.return_value = [
            mock_event1,
            mock_event2,
        ]
        result = self.service.verify_position_consistency(
            account_id="acc-1",
            instrument="EURUSD",
            expected_quantity=Decimal("3.0"),
        )
        self.assertTrue(result["matches"])
        self.assertEqual(result["computed_quantity"], "3.0")
        self.assertEqual(result["event_count"], 2)

    def test_verify_position_inconsistent(self) -> None:
        """Position consistency check flags mismatches."""
        from decimal import Decimal

        mock_event1 = MagicMock()
        mock_event1.quantity_change = Decimal("1.0")
        mock_event2 = MagicMock()
        mock_event2.quantity_change = Decimal("1.0")

        self._mock_session.query.return_value.filter.return_value.order_by.return_value.all.return_value = [
            mock_event1,
            mock_event2,
        ]
        result = self.service.verify_position_consistency(
            account_id="acc-1",
            instrument="EURUSD",
            expected_quantity=Decimal("5.0"),
        )
        self.assertFalse(result["matches"])
        self.assertEqual(result["computed_quantity"], "2.0")

    def test_verify_position_full_history_no_limit(self) -> None:
        """Verification uses full history, not a capped sample.

        If more than 100 events exist, the computed quantity must include
        all of them — not just the most recent 100 (or any display limit).
        """
        from decimal import Decimal

        # Simulate 150 events, each adding 1.0 — total = 150.0
        mock_events = []
        for _ in range(150):
            mock_event = MagicMock()
            mock_event.quantity_change = Decimal("1.0")
            mock_events.append(mock_event)

        self._mock_session.query.return_value.filter.return_value.order_by.return_value.all.return_value = mock_events

        result = self.service.verify_position_consistency(
            account_id="acc-1",
            instrument="EURUSD",
            expected_quantity=Decimal("150.0"),
        )
        self.assertTrue(result["matches"])
        self.assertEqual(result["computed_quantity"], "150.0")
        self.assertEqual(result["event_count"], 150)


# ═══════════════════════════════════════════════════════════════════════════
# LifecycleManager Tests (UNI-006/007/008)
# ═══════════════════════════════════════════════════════════════════════════


class TestLifecycleManager(unittest.TestCase):
    """Verify strategy, model, and agent lifecycle state machines."""

    def setUp(self) -> None:
        from finance.lifecycle import LifecycleManager

        self.lm = LifecycleManager()
        self._mock_session = MagicMock()
        self._patcher = patch.object(self.lm, "_session", return_value=self._mock_session)
        self._patcher.start()
        self.addCleanup(self._patcher.stop)

    def _make_persisted(self, status_value: str, transition_count: int = 0):
        """Create a mock LifecycleState record."""
        record = MagicMock()
        record.current_status = status_value
        record.transition_count = transition_count
        return record

    def test_strategy_forward_transition(self) -> None:
        """A valid strategy lifecycle transition succeeds."""
        from finance.lifecycle import StrategyStatus

        # First transition: no persisted record, so current is the initial state
        self._mock_session.query.return_value.filter.return_value.first.return_value = None

        record = self.lm.transition("strategy", "strat-1", StrategyStatus.RESEARCH, StrategyStatus.BACKTESTED)
        self.assertEqual(record.current_status, StrategyStatus.BACKTESTED)
        self.assertEqual(len(record.transitions), 1)

    def test_strategy_invalid_transition(self) -> None:
        """An invalid strategy transition raises LifecycleError."""
        from finance.lifecycle import LifecycleError, StrategyStatus

        self._mock_session.query.return_value.filter.return_value.first.return_value = None

        with self.assertRaises(LifecycleError):
            self.lm.transition("strategy", "strat-1", StrategyStatus.RESEARCH, StrategyStatus.APPROVED)

    def test_model_lifecycle(self) -> None:
        """A full model lifecycle path works."""
        from finance.lifecycle import ModelStatus

        # First transition creates the record
        self._mock_session.query.return_value.filter.return_value.first.return_value = None
        r1 = self.lm.transition("model", "m-1", ModelStatus.TRAINING, ModelStatus.EVALUATED)

        # Second transition: persisted record now exists at EVALUATED
        persisted = self._make_persisted(ModelStatus.EVALUATED.value, 1)
        self._mock_session.query.return_value.filter.return_value.first.return_value = persisted
        r2 = self.lm.transition("model", "m-1", ModelStatus.EVALUATED, ModelStatus.APPROVED)

        # Third transition: persisted at APPROVED
        persisted.current_status = ModelStatus.APPROVED.value
        persisted.transition_count = 2
        r3 = self.lm.transition("model", "m-1", ModelStatus.APPROVED, ModelStatus.DEPLOYED)

        self.assertEqual(r1.current_status, ModelStatus.EVALUATED)
        self.assertEqual(r2.current_status, ModelStatus.APPROVED)
        self.assertEqual(r3.current_status, ModelStatus.DEPLOYED)

    def test_agent_lifecycle(self) -> None:
        """A full agent lifecycle path works."""
        from finance.lifecycle import AgentStatus

        # Create initial record
        self._mock_session.query.return_value.filter.return_value.first.return_value = None
        self.lm.transition("agent", "a-1", AgentStatus.REGISTERED, AgentStatus.CONFIGURED)

        persisted = self._make_persisted(AgentStatus.CONFIGURED.value, 1)
        self._mock_session.query.return_value.filter.return_value.first.return_value = persisted
        self.lm.transition("agent", "a-1", AgentStatus.CONFIGURED, AgentStatus.EVALUATED)

        persisted.current_status = AgentStatus.EVALUATED.value
        persisted.transition_count = 2
        self.lm.transition("agent", "a-1", AgentStatus.EVALUATED, AgentStatus.APPROVED)

        persisted.current_status = AgentStatus.APPROVED.value
        persisted.transition_count = 3
        r4 = self.lm.transition("agent", "a-1", AgentStatus.APPROVED, AgentStatus.ACTIVE)

        self.assertEqual(r4.current_status, AgentStatus.ACTIVE)

    def test_terminal_state_rejects_transition(self) -> None:
        """Terminal states (retired) accept no further transitions."""
        from finance.lifecycle import LifecycleError, ModelStatus

        self._mock_session.query.return_value.filter.return_value.first.return_value = None

        with self.assertRaises(LifecycleError):
            self.lm.transition("model", "m-1", ModelStatus.RETIRED, ModelStatus.DEPLOYED)

    def test_string_status_normalization(self) -> None:
        """String status values are normalized to enum members."""
        from finance.lifecycle import StrategyStatus

        self._mock_session.query.return_value.filter.return_value.first.return_value = None

        record = self.lm.transition("strategy", "strat-1", "research", "backtested")
        self.assertEqual(record.current_status, StrategyStatus.BACKTESTED)

    def test_stale_current_state_rejected(self) -> None:
        """A caller-supplied current that mismatches persisted state is rejected.

        This is the core Item 6 fix: the manager no longer trusts the
        caller's assertion of current state — it validates against the
        authoritative persisted record.
        """
        from finance.lifecycle import LifecycleError, StrategyStatus

        # Persisted state is BACKTESTED, but caller claims RESEARCH
        persisted = self._make_persisted(StrategyStatus.BACKTESTED.value, 1)
        self._mock_session.query.return_value.filter.return_value.first.return_value = persisted

        with self.assertRaises(LifecycleError) as ctx:
            self.lm.transition("strategy", "strat-1", StrategyStatus.RESEARCH, StrategyStatus.BACKTESTED)
        self.assertIn("mismatch", str(ctx.exception).lower())

    def test_get_current_status_returns_persisted(self) -> None:
        """get_current_status loads the authoritative persisted state."""
        from finance.lifecycle import StrategyStatus

        persisted = self._make_persisted(StrategyStatus.MONITORED.value, 5)
        self._mock_session.query.return_value.filter.return_value.first.return_value = persisted

        status = self.lm.get_current_status("strategy", "strat-1")
        self.assertEqual(status, StrategyStatus.MONITORED)

    def test_get_current_status_none_when_no_record(self) -> None:
        """get_current_status returns None when no record exists."""
        self._mock_session.query.return_value.filter.return_value.first.return_value = None

        status = self.lm.get_current_status("strategy", "strat-unknown")
        self.assertIsNone(status)

    def test_get_allowed_transitions(self) -> None:
        """Allowed transitions are returned correctly."""
        from finance.lifecycle import StrategyStatus

        allowed = self.lm.get_allowed_transitions("strategy", StrategyStatus.RESEARCH)
        self.assertIn("backtested", allowed)
        self.assertIn("retired", allowed)
        self.assertNotIn("approved", allowed)

    def test_unknown_component_type(self) -> None:
        """Unknown component types raise LifecycleError."""
        from finance.lifecycle import LifecycleError

        with self.assertRaises(LifecycleError):
            self.lm.is_valid_transition("unknown", "a", "b")


# ═══════════════════════════════════════════════════════════════════════════
# OutboxPublisher Tests (UNI-005)
# ═══════════════════════════════════════════════════════════════════════════


class TestOutboxPublisher(unittest.TestCase):
    """Verify transactional outbox event recording and publishing."""

    def setUp(self) -> None:
        from finance.outbox import OutboxPublisher

        self.publisher = OutboxPublisher()
        self._mock_session = MagicMock()
        self._patcher = patch.object(self.publisher, "_session", return_value=self._mock_session)
        self._patcher.start()
        self.addCleanup(self._patcher.stop)

    def test_write_event_envelope(self) -> None:
        """Event envelope is correctly structured."""
        event_id = self.publisher.write_event(
            self._mock_session,
            event_type="order_submitted",
            aggregate_id="order-1",
            payload={"symbol": "EURUSD"},
        )
        self.assertIsInstance(event_id, str)
        self.assertEqual(len(event_id), 36)  # UUID

    def test_publish_pending(self) -> None:
        """Publishing pending events updates status."""
        mock_record = MagicMock()
        mock_record.status = "pending"
        mock_record.event_id = "evt-1"
        mock_record.payload_json = json.dumps(
            {
                "event_id": "evt-1",
                "event_type": "order_submitted",
                "aggregate_id": "order-1",
                "payload": {},
            }
        )
        mock_record.attempt_count = 0

        self._mock_session.query.return_value.filter.return_value.order_by.return_value.limit.return_value.with_for_update.return_value.all.return_value = [
            mock_record
        ]
        self.publisher._event_publisher = lambda envelope: None

        result = self.publisher.publish_pending()
        self.assertEqual(result["published"], 1)
        self.assertEqual(mock_record.status, "published")

    def test_publish_dead_letter_after_retries(self) -> None:
        """Events that fail 5 times go to dead letter."""
        mock_record = MagicMock()
        mock_record.status = "pending"
        mock_record.event_id = "evt-2"
        mock_record.payload_json = json.dumps(
            {
                "event_id": "evt-2",
                "event_type": "order_submitted",
                "aggregate_id": "order-1",
                "payload": {},
            }
        )
        mock_record.attempt_count = 4

        self._mock_session.query.return_value.filter.return_value.order_by.return_value.limit.return_value.with_for_update.return_value.all.return_value = [
            mock_record
        ]
        self.publisher._event_publisher = lambda envelope: (_ for _ in ()).throw(RuntimeError("bus down"))

        result = self.publisher.publish_pending()
        self.assertEqual(result["dead_lettered"], 1)
        self.assertEqual(mock_record.status, "dead_letter")

    def test_publish_marks_claim(self) -> None:
        """Each processed record is marked with a claimant before publishing."""
        mock_record = MagicMock()
        mock_record.status = "pending"
        mock_record.event_id = "evt-3"
        mock_record.payload_json = json.dumps(
            {
                "event_id": "evt-3",
                "event_type": "order_submitted",
                "aggregate_id": "order-1",
                "payload": {},
            }
        )
        mock_record.attempt_count = 0
        mock_record.claimed_by = None
        mock_record.claimed_at = None

        self._mock_session.query.return_value.filter.return_value.order_by.return_value.limit.return_value.with_for_update.return_value.all.return_value = [
            mock_record
        ]
        self.publisher._event_publisher = lambda envelope: None

        result = self.publisher.publish_pending()
        self.assertEqual(result["published"], 1)
        self.assertIsNotNone(result.get("worker_id"))
        # Claim cleared after successful publish
        self.assertIsNone(mock_record.claimed_by)
        self.assertIsNone(mock_record.claimed_at)

    def test_failed_publish_keeps_claim(self) -> None:
        """A failed publish leaves the claim in place for TTL-based reclaim."""
        mock_record = MagicMock()
        mock_record.status = "pending"
        mock_record.event_id = "evt-4"
        mock_record.payload_json = json.dumps(
            {
                "event_id": "evt-4",
                "event_type": "order_submitted",
                "aggregate_id": "order-1",
                "payload": {},
            }
        )
        mock_record.attempt_count = 0
        mock_record.claimed_by = None
        mock_record.claimed_at = None

        self._mock_session.query.return_value.filter.return_value.order_by.return_value.limit.return_value.with_for_update.return_value.all.return_value = [
            mock_record
        ]
        self.publisher._event_publisher = lambda envelope: (_ for _ in ()).throw(RuntimeError("bus down"))

        result = self.publisher.publish_pending()
        self.assertEqual(result["failed"], 1)
        # Record stays in "retry" with claim intact
        self.assertEqual(mock_record.status, "retry")
        self.assertIsNotNone(mock_record.claimed_by)
        self.assertIsNotNone(mock_record.claimed_at)

    def test_reclaim_stale_claims(self) -> None:
        """Stale claims are reset back to pending for retry."""
        from datetime import UTC, datetime, timedelta

        stale_record = MagicMock()
        stale_record.status = "retry"
        stale_record.claimed_by = "dead-worker"
        stale_record.claimed_at = datetime.now(UTC) - timedelta(seconds=200)

        self._mock_session.query.return_value.filter.return_value.all.return_value = [stale_record]

        count = self.publisher.reclaim_stale_claims(ttl_seconds=120)
        self.assertEqual(count, 1)
        self.assertEqual(stale_record.status, "pending")
        self.assertIsNone(stale_record.claimed_by)
        self.assertIsNone(stale_record.claimed_at)

    def test_reclaim_skips_fresh_claims(self) -> None:
        """Claims within the TTL are not reclaimed."""
        from datetime import UTC, datetime

        fresh_record = MagicMock()
        fresh_record.status = "retry"
        fresh_record.claimed_by = "active-worker"
        fresh_record.claimed_at = datetime.now(UTC)

        # The query filters by claimed_at < cutoff, so fresh claims
        # return no rows from the database — the mock returns [].
        self._mock_session.query.return_value.filter.return_value.all.return_value = []

        count = self.publisher.reclaim_stale_claims(ttl_seconds=120)
        self.assertEqual(count, 0)
        # fresh_record was never returned, so its state is unchanged
        self.assertEqual(fresh_record.status, "retry")


# ═══════════════════════════════════════════════════════════════════════════
# RiskEnforcementService Tests (UNI-009)
# ═══════════════════════════════════════════════════════════════════════════


class TestRiskEnforcementService(unittest.TestCase):
    """Verify unified risk enforcement across execution routes."""

    def setUp(self) -> None:
        from finance.risk_enforcement import RiskEnforcementService

        self.service = RiskEnforcementService()
        self._patch_risk_decision()

    def _patch_risk_decision(self) -> None:
        """Patch the risk_decision_service to avoid DB."""
        self._mock_decision = MagicMock()
        self._mock_decision.record_decision.return_value = {"decision_id": "decision-1"}
        self._mock_decision.is_decision_valid.return_value = True
        self._patcher = patch("finance.risk_decision.risk_decision_service", self._mock_decision)
        self._patcher.start()
        self.addCleanup(self._patcher.stop)

    def test_enforce_fail_closed_without_manager(self) -> None:
        """Fail-closed: no risk manager or gatekeeper means REJECT."""
        result = self.service.enforce(
            account_id="acc-1",
            symbol="EURUSD",
            side="buy",
            quantity=Decimal("1.0"),
        )
        # FAIL-CLOSED: with no risk validator configured, the order is rejected
        self.assertFalse(result.approved)
        self.assertIn("no_risk_manager_configured", result.reason_codes)
        self.assertEqual(result.policy_version, "hopefx-risk-v1")

    def test_enforce_gatekeeper_approves(self) -> None:
        """A gatekeeper that approves produces an approved decision."""
        gate = MagicMock()
        gate.evaluate.return_value = MagicMock(
            passed=True,
            reasons=[],
            message="",
            limits={"max_drawdown": "20%"},
        )
        self.service._gate = gate

        result = self.service.enforce(
            account_id="acc-1",
            symbol="EURUSD",
            side="buy",
            quantity=Decimal("1.0"),
        )
        self.assertTrue(result.approved)

    def test_enforce_with_gatekeeper_reject(self) -> None:
        """A gatekeeper that rejects produces an unapproved decision."""
        gate = MagicMock()
        gate.evaluate.return_value = MagicMock(
            passed=False,
            reasons=["drawdown_limit_breached"],
            message="Drawdown limit exceeded",
            limits={"max_drawdown": "20%"},
        )
        self.service._gate = gate

        result = self.service.enforce(
            account_id="acc-1",
            symbol="EURUSD",
            side="buy",
            quantity=Decimal("1.0"),
        )
        self.assertFalse(result.approved)
        self.assertIn("drawdown_limit_breached", result.reason_codes)

    def test_enforce_with_risk_manager_reject(self) -> None:
        """A risk manager that rejects produces an unapproved decision."""
        rm = MagicMock()
        rm.check.return_value = {
            "approved": False,
            "reason_codes": ["position_limit_exceeded"],
            "message": "Position limit exceeded",
            "limits": {"max_positions": 10},
        }
        self.service._risk = rm

        result = self.service.enforce(
            account_id="acc-1",
            symbol="EURUSD",
            side="buy",
            quantity=Decimal("1.0"),
        )
        self.assertFalse(result.approved)
        self.assertIn("position_limit_exceeded", result.reason_codes)

    def test_verify_approval(self) -> None:
        """verify_approval delegates to the risk_decision_service."""
        self._mock_decision.is_decision_valid.return_value = True
        self.assertTrue(self.service.verify_approval("decision-1"))

    def test_enforce_persists_decision(self) -> None:
        """Every enforcement call persists a decision record."""
        self.service.enforce(
            account_id="acc-1",
            symbol="EURUSD",
            side="buy",
            quantity=Decimal("1.0"),
        )
        self._mock_decision.record_decision.assert_called_once()


# ═══════════════════════════════════════════════════════════════════════════
# OMS OrderStatus State Machine Tests (UNI-003)
# ═══════════════════════════════════════════════════════════════════════════


class TestOMSOrderStatus(unittest.TestCase):
    """Verify the extended OMS order state machine."""

    def setUp(self) -> None:
        from execution.oms import OrderStatus

        self.status = OrderStatus

    def test_submission_unknown_state_exists(self) -> None:
        """SUBMISSION_UNKNOWN state exists for broker submission uncertainty."""
        self.assertTrue(hasattr(self.status, "SUBMISSION_UNKNOWN"))

    def test_risk_approved_state_exists(self) -> None:
        """RISK_APPROVED state exists for the risk approval step."""
        self.assertTrue(hasattr(self.status, "RISK_APPROVED"))

    def test_valid_transition_created_to_validating(self) -> None:
        """CREATED → VALIDATING is a valid transition."""
        from execution.oms import OrderLifecycleManager

        oms = OrderLifecycleManager()
        order = oms.create_order(symbol="EURUSD", side="buy", quantity=1.0)
        self.assertTrue(oms._transition(order, self.status.VALIDATING))

    def test_valid_transition_validating_to_risk_approved(self) -> None:
        """VALIDATING → RISK_APPROVED is a valid transition."""
        from execution.oms import OrderLifecycleManager

        oms = OrderLifecycleManager()
        order = oms.create_order(symbol="EURUSD", side="buy", quantity=1.0)
        oms._transition(order, self.status.VALIDATING)
        self.assertTrue(oms._transition(order, self.status.RISK_APPROVED))

    def test_valid_transition_to_submission_unknown(self) -> None:
        """PENDING_NEW → SUBMISSION_UNKNOWN is a valid transition."""
        from execution.oms import OrderLifecycleManager

        oms = OrderLifecycleManager()
        order = oms.create_order(symbol="EURUSD", side="buy", quantity=1.0)
        oms._transition(order, self.status.VALIDATING)
        oms._transition(order, self.status.RISK_APPROVED)
        oms._transition(order, self.status.READY)
        oms._transition(order, self.status.SUBMITTING)
        oms._transition(order, self.status.PENDING_NEW)
        self.assertTrue(oms._transition(order, self.status.SUBMISSION_UNKNOWN))

    def test_invalid_transition_rejected(self) -> None:
        """CREATED → FILLED is invalid (must go through risk approval)."""
        from execution.oms import OrderLifecycleManager

        oms = OrderLifecycleManager()
        order = oms.create_order(symbol="EURUSD", side="buy", quantity=1.0)
        self.assertFalse(oms._transition(order, self.status.FILLED))

    def test_reconciliation_required_state(self) -> None:
        """SUBMISSION_UNKNOWN → RECONCILIATION_REQUIRED is valid."""
        from execution.oms import OrderLifecycleManager

        oms = OrderLifecycleManager()
        order = oms.create_order(symbol="EURUSD", side="buy", quantity=1.0)
        oms._transition(order, self.status.VALIDATING)
        oms._transition(order, self.status.RISK_APPROVED)
        oms._transition(order, self.status.READY)
        oms._transition(order, self.status.SUBMITTING)
        oms._transition(order, self.status.PENDING_NEW)
        oms._transition(order, self.status.SUBMISSION_UNKNOWN)
        self.assertTrue(oms._transition(order, self.status.RECONCILIATION_REQUIRED))


if __name__ == "__main__":
    unittest.main()
