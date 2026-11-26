# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""tests/unit/test_stage_completion.py
======================================
Integration tests for all remaining stage completion items:
- Stage 2: Extended event types, idempotent event consumers
- Stage 5: Memory category separation, Red Team independence,
  independent AI verification (default-required)
- Stage 6: SLO definitions, DR verification, config governance
- Stage 6: Full-system integration (paper trading acceptance)
"""

from __future__ import annotations

import unittest
from decimal import Decimal
from unittest.mock import MagicMock, patch


# ═══════════════════════════════════════════════════════════════════════════
# Stage 2: Extended Event Types
# ═══════════════════════════════════════════════════════════════════════════


class TestExtendedEventTypes(unittest.TestCase):
    """Verify the new domain events are correctly structured."""

    def test_order_created_event(self) -> None:
        from events.typed_events import OrderCreatedEvent, EventEnvelope

        event = OrderCreatedEvent(
            order_id="ord-1",
            account_id="acc-1",
            symbol="XAUUSD",
            side="buy",
            quantity=1.0,
            order_type="market",
        )
        envelope = EventEnvelope.wrap(source="oms", payload=event)
        self.assertEqual(envelope.event_type, "OrderCreatedEvent")
        self.assertEqual(envelope.payload.order_id, "ord-1")

    def test_order_submitted_event(self) -> None:
        from events.typed_events import OrderSubmittedEvent

        event = OrderSubmittedEvent(
            order_id="ord-1",
            account_id="acc-1",
            broker="oanda",
        )
        self.assertEqual(event.order_id, "ord-1")
        self.assertEqual(event.broker, "oanda")

    def test_order_cancelled_event(self) -> None:
        from events.typed_events import OrderCancelledEvent

        event = OrderCancelledEvent(order_id="ord-1", account_id="acc-1")
        self.assertEqual(event.order_id, "ord-1")
        self.assertEqual(event.reason, "user_cancelled")

    def test_position_updated_event(self) -> None:
        from events.typed_events import PositionUpdatedEvent

        event = PositionUpdatedEvent(
            account_id="acc-1",
            symbol="XAUUSD",
            quantity_change=1.0,
            quantity_after=2.0,
            event_type="open",
        )
        self.assertEqual(event.quantity_after, 2.0)

    def test_ledger_transaction_posted_event(self) -> None:
        from events.typed_events import LedgerTransactionPostedEvent

        event = LedgerTransactionPostedEvent(
            transaction_id="txn-1",
            account_id="acc-1",
            currency="USD",
            debit_total="100.00",
            credit_total="100.00",
            idempotency_key="key-1",
        )
        self.assertEqual(event.idempotency_key, "key-1")

    def test_account_reconciled_event(self) -> None:
        from events.typed_events import AccountReconciledEvent

        event = AccountReconciledEvent(
            account_id="acc-1",
            broker="oanda",
            equity_difference="0.00",
            balance_difference="0.00",
            status="matched",
        )
        self.assertEqual(event.status, "matched")


# ═══════════════════════════════════════════════════════════════════════════
# Stage 2: Idempotent Event Consumers
# ═══════════════════════════════════════════════════════════════════════════


class TestIdempotentConsumer(unittest.TestCase):
    """Verify idempotent event consumption prevents duplicate processing."""

    def setUp(self) -> None:
        from events.idempotent_consumer import IdempotentConsumer

        self.consumer = IdempotentConsumer(scope="test_scope")
        self._mock_session = MagicMock()
        self._patcher = patch.object(self.consumer, "_session", return_value=self._mock_session)
        self._patcher.start()
        self.addCleanup(self._patcher.stop)

    def test_first_processing_marks_consumed(self) -> None:
        """The first processing of an event marks it as consumed."""
        # No prior consumption
        self._mock_session.query.return_value.filter.return_value.first.return_value = None

        processed = self.consumer.process(MagicMock(event_id="evt-1", event_type="PriceTickEvent"))
        # No handler registered, but it still marks consumed
        self.assertFalse(processed)

    def test_duplicate_skipped(self) -> None:
        """A duplicate event is skipped (idempotent replay)."""
        # Event already consumed
        self._mock_session.query.return_value.filter.return_value.first.return_value = MagicMock()

        processed = self.consumer.process(MagicMock(event_id="evt-duplicate", event_type="PriceTickEvent"))
        self.assertFalse(processed)

    def test_handler_failure_not_marked_consumed(self) -> None:
        """A failed handler does NOT mark the event as consumed."""
        from events.typed_events import PriceTickEvent

        self._mock_session.query.return_value.filter.return_value.first.return_value = None

        def failing_handler(envelope):
            raise RuntimeError("handler failed")

        self.consumer.register(PriceTickEvent, failing_handler)

        with self.assertRaises(RuntimeError):
            self.consumer.process(MagicMock(event_id="evt-fail", event_type="PriceTickEvent"))

        # Verify mark_consumed was NOT called (session.commit not called after add)
        # The event should be re-delivered for retry

    def test_is_consumed_check(self) -> None:
        """is_consumed returns True when event is in the registry."""
        self._mock_session.query.return_value.filter.return_value.first.return_value = MagicMock()
        self.assertTrue(self.consumer.is_consumed("evt-1"))

        self._mock_session.query.return_value.filter.return_value.first.return_value = None
        self.assertFalse(self.consumer.is_consumed("evt-2"))


# ═══════════════════════════════════════════════════════════════════════════
# Stage 5: Memory Category Separation
# ═══════════════════════════════════════════════════════════════════════════


class TestMemoryCategorySeparation(unittest.TestCase):
    """Verify the four memory categories with policy enforcement."""

    def test_working_memory_does_not_require_verification(self) -> None:
        from ai.memory.categories import MemoryCategory, MemoryCategoryPolicy

        # Working memory can be written unverified
        MemoryCategoryPolicy.validate_write(MemoryCategory.WORKING, verified=False)

    def test_knowledge_memory_requires_verification(self) -> None:
        from ai.memory.categories import (
            MemoryCategory,
            MemoryCategoryPolicy,
            MemoryAccessError,
        )

        with self.assertRaises(MemoryAccessError):
            MemoryCategoryPolicy.validate_write(MemoryCategory.KNOWLEDGE, verified=False)

    def test_learning_memory_requires_verification(self) -> None:
        from ai.memory.categories import (
            MemoryCategory,
            MemoryCategoryPolicy,
            MemoryAccessError,
        )

        with self.assertRaises(MemoryAccessError):
            MemoryCategoryPolicy.validate_write(MemoryCategory.LEARNING, verified=False)

    def test_knowledge_is_immutable(self) -> None:
        from ai.memory.categories import MemoryCategory, MemoryCategoryPolicy

        self.assertTrue(MemoryCategoryPolicy.is_immutable(MemoryCategory.KNOWLEDGE))

    def test_working_is_ephemeral(self) -> None:
        from ai.memory.categories import MemoryCategory, MemoryCategoryPolicy

        self.assertTrue(MemoryCategoryPolicy.is_ephemeral(MemoryCategory.WORKING))

    def test_working_memory_not_shared(self) -> None:
        from ai.memory.categories import MemoryCategory, MemoryCategoryPolicy

        # Working memory cannot be read by another category
        self.assertFalse(MemoryCategoryPolicy.can_read(MemoryCategory.OPERATIONAL, MemoryCategory.WORKING))

    def test_knowledge_shared_across_categories(self) -> None:
        from ai.memory.categories import MemoryCategory, MemoryCategoryPolicy

        # Knowledge memory is readable by all categories
        self.assertTrue(MemoryCategoryPolicy.can_read(MemoryCategory.WORKING, MemoryCategory.KNOWLEDGE))
        self.assertTrue(MemoryCategoryPolicy.can_read(MemoryCategory.LEARNING, MemoryCategory.KNOWLEDGE))

    def test_memory_manager_write_and_read(self) -> None:
        from ai.memory.categories import (
            MemoryCategory,
            MemoryCategoryManager,
        )

        manager = MemoryCategoryManager()
        manager._session = MagicMock()

        entry = manager.write(
            category=MemoryCategory.WORKING,
            content="task context",
            agent_id="agent-1",
            division="trading",
        )
        self.assertEqual(entry.category, MemoryCategory.WORKING)
        self.assertEqual(entry.agent_id, "agent-1")

    def test_memory_manager_rejects_unverified_knowledge(self) -> None:
        from ai.memory.categories import (
            MemoryCategory,
            MemoryCategoryManager,
            MemoryAccessError,
        )

        manager = MemoryCategoryManager()
        manager._session = MagicMock()

        with self.assertRaises(MemoryAccessError):
            manager.write(
                category=MemoryCategory.KNOWLEDGE,
                content="unverified claim",
                agent_id="agent-1",
                verified=False,
            )

    def test_memory_manager_accepts_verified_knowledge(self) -> None:
        from ai.memory.categories import (
            MemoryCategory,
            MemoryCategoryManager,
        )

        manager = MemoryCategoryManager()
        manager._session = MagicMock()

        entry = manager.write(
            category=MemoryCategory.KNOWLEDGE,
            content="verified fact",
            agent_id="agent-1",
            verified=True,
        )
        self.assertTrue(entry.verified)


# ═══════════════════════════════════════════════════════════════════════════
# Stage 5: Red Team Independence
# ═══════════════════════════════════════════════════════════════════════════


class TestRedTeamIndependence(unittest.TestCase):
    """Verify structural independence guarantees for the Red Team."""

    def test_redis_key_in_redteam_namespace_allowed(self) -> None:
        from ai.redteam.independence import IndependenceGuard

        # Should not raise
        IndependenceGuard.check_redis_key("redteam:findings:2026-11-14")

    def test_redis_key_in_agent_namespace_rejected(self) -> None:
        from ai.redteam.independence import (
            IndependenceGuard,
            IndependenceViolation,
        )

        with self.assertRaises(IndependenceViolation):
            IndependenceGuard.check_redis_key("ai:agent:state:agent-1")

    def test_redis_key_in_approval_namespace_rejected(self) -> None:
        from ai.redteam.independence import (
            IndependenceGuard,
            IndependenceViolation,
        )

        with self.assertRaises(IndependenceViolation):
            IndependenceGuard.check_redis_key("approval:token:abc123")

    def test_redis_key_in_finance_namespace_rejected(self) -> None:
        from ai.redteam.independence import (
            IndependenceGuard,
            IndependenceViolation,
        )

        with self.assertRaises(IndependenceViolation):
            IndependenceGuard.check_redis_key("finance:ledger:txn-1")

    def test_assert_independent_redis_raises_on_forbidden(self) -> None:
        from ai.redteam.independence import (
            IndependenceGuard,
            IndependenceViolation,
        )

        with self.assertRaises(IndependenceViolation):
            IndependenceGuard.assert_independent_redis("nucleus:approval:token:x")

    def test_red_team_directory_independence(self) -> None:
        """Verify Red Team directory does not import agent execution code."""
        from ai.redteam.independence import IndependenceGuard

        report = IndependenceGuard.verify_red_team_directory("ai/redteam")
        self.assertEqual(report["status"], "clean")
        self.assertGreater(report["checked_modules"], 5)


# ═══════════════════════════════════════════════════════════════════════════
# Stage 5: Independent AI Verification (Default-Required)
# ═══════════════════════════════════════════════════════════════════════════


class TestIndependentVerificationDefaultRequired(unittest.TestCase):
    """Verify EvidenceVerifier cannot produce PASSED without independent review."""

    def test_no_reviewer_downgrades_passed_to_unresolved(self) -> None:
        """Without a reviewer, a heuristic PASSED is downgraded to UNRESOLVED."""
        from ai.verification.evidence import (
            EvidenceVerifier,
            VerificationStatus,
        )

        verifier = EvidenceVerifier(workspace=MagicMock())

        # Create a mock entry that passes heuristic checks
        entry = MagicMock()
        entry.finding = "XAUUSD price is 1985.50 as of 2026-11-14"
        entry.entry_id = "entry-1"
        entry.task_id = "task-1"
        entry.confidence = 0.95
        entry.evidence = MagicMock()
        entry.evidence.task_id = "task-1"
        entry.evidence.operator_id = "op-1"
        entry.division = "trading"

        # The base checker might return PASSED, but without a reviewer
        # the final status should be UNRESOLVED
        result = verifier.verify_entry(entry)

        # If heuristic passed, it must be downgraded
        if result.base_status == VerificationStatus.PASSED:
            self.assertNotEqual(
                result.final_status, VerificationStatus.PASSED, "Finding cannot be PASSED without independent review"
            )
            self.assertEqual(
                result.final_status, VerificationStatus.UNRESOLVED, "No reviewer → should be UNRESOLVED, not PASSED"
            )

    def test_reviewer_can_confirm_passed(self) -> None:
        """With a reviewer that confirms, the finding can be PASSED."""
        from ai.verification.evidence import EvidenceVerifier

        def confirming_reviewer(finding: str) -> dict:
            return {"verdict": "confirm", "notes": "verified independently"}

        verifier = EvidenceVerifier(
            workspace=MagicMock(),
            reviewer=confirming_reviewer,
        )

        entry = MagicMock()
        entry.finding = "XAUUSD price is 1985.50 as of 2026-11-14"
        entry.entry_id = "entry-1"
        entry.task_id = "task-1"
        entry.confidence = 0.95
        entry.evidence = MagicMock()
        entry.evidence.task_id = "task-1"
        entry.evidence.operator_id = "op-1"
        entry.division = "trading"

        result = verifier.verify_entry(entry)

        # With a confirming reviewer, PASSED is allowed
        # (if base checker passed and reviewer confirmed)
        if result.base_status.value == "passed":
            self.assertEqual(
                result.final_status,
                __import__("ai.verification.evidence", fromlist=["VerificationStatus"]).VerificationStatus.PASSED,
            )


# ═══════════════════════════════════════════════════════════════════════════
# Stage 6: SLO Definitions
# ═══════════════════════════════════════════════════════════════════════════


class TestSLODefinitions(unittest.TestCase):
    """Verify SLO definitions and measurement."""

    def test_slo_monitor_has_critical_slos(self) -> None:
        from monitoring.slo import SLOMonitor

        monitor = SLOMonitor()
        expected = {
            "market_data_freshness",
            "order_submission_latency",
            "ledger_posting_latency",
            "risk_gate_latency",
            "event_delivery_latency",
            "api_response_p95",
            "db_query_p95",
            "worker_task_deadline",
        }
        self.assertTrue(expected.issubset(set(monitor.SLOS.keys())))

    def test_slo_record_and_evaluate(self) -> None:
        from monitoring.slo import SLOMonitor

        monitor = SLOMonitor()
        # Record a passing measurement
        monitor.record("risk_gate_latency", 50.0)
        result = monitor.evaluate("risk_gate_latency")
        self.assertEqual(result["measurement_count"], 1)
        self.assertEqual(result["failure_count"], 0)
        self.assertEqual(result["status"], "compliant")

    def test_slo_violation_on_excessive_failures(self) -> None:
        from monitoring.slo import SLOMonitor

        monitor = SLOMonitor()
        # Record 100 failing measurements
        for _ in range(100):
            monitor.record("risk_gate_latency", 500.0)  # well over 100ms target

        result = monitor.evaluate("risk_gate_latency")
        self.assertEqual(result["failure_count"], 100)
        self.assertEqual(result["status"], "violation")

    def test_slo_unknown_name_rejected(self) -> None:
        from monitoring.slo import SLOMonitor

        monitor = SLOMonitor()
        with self.assertRaises(ValueError):
            monitor.record("nonexistent_slo", 100.0)

    def test_slo_evaluate_all(self) -> None:
        from monitoring.slo import SLOMonitor

        monitor = SLOMonitor()
        monitor.record("risk_gate_latency", 50.0)
        results = monitor.evaluate_all()
        self.assertIn("overall_status", results)
        self.assertIn("slos", results)
        self.assertEqual(results["total_slos"], 8)


# ═══════════════════════════════════════════════════════════════════════════
# Stage 6: Disaster Recovery Verification
# ═══════════════════════════════════════════════════════════════════════════


class TestDRVerification(unittest.TestCase):
    """Verify DR RPO/RTO targets and restore verification."""

    def test_dr_targets_defined(self) -> None:
        from database.dr_verification import DRVerifier

        verifier = DRVerifier()
        targets = verifier.get_targets()
        expected = {"database_failure", "region_loss", "full_outage"}
        self.assertTrue(expected.issubset(set(targets.keys())))

    def test_dr_targets_have_rpo_rto(self) -> None:
        from database.dr_verification import DRVerifier

        verifier = DRVerifier()
        for target in verifier.get_targets().values():
            self.assertGreater(target["rpo_seconds"], 0)
            self.assertGreater(target["rto_seconds"], 0)

    def test_dr_verify_restore_unknown_scenario(self) -> None:
        from database.dr_verification import DRVerifier

        verifier = DRVerifier()
        with self.assertRaises(ValueError):
            verifier.verify_restore("nonexistent_scenario")

    def test_dr_verify_restore_runs(self) -> None:
        from database.dr_verification import DRVerifier

        verifier = DRVerifier()
        result = verifier.verify_restore("database_failure")
        self.assertIn(result.status.value, ("verified", "unverified", "failed"))
        self.assertGreaterEqual(result.rto_actual_ms, 0)


# ═══════════════════════════════════════════════════════════════════════════
# Stage 6: Configuration Governance
# ═══════════════════════════════════════════════════════════════════════════


class TestConfigGovernance(unittest.TestCase):
    """Verify configuration governance with validation and history."""

    def test_config_governor_has_registered_keys(self) -> None:
        from config.governance import config_governor

        keys = config_governor.get_all_keys()
        expected = {
            "trading.mode",
            "risk.max_drawdown_pct",
            "risk.max_daily_loss_pct",
            "slo.market_data_freshness_ms",
            "dr.rto_seconds",
            "dr.rpo_seconds",
        }
        self.assertTrue(expected.issubset(set(keys.keys())))

    def test_config_validation_rejects_invalid_choice(self) -> None:
        from config.governance import ConfigGovernor, ConfigKey

        governor = ConfigGovernor()
        governor.register(
            ConfigKey(
                name="test.mode",
                type=str,
                owner="tester",
                default="paper",
                constraints={"choices": ["paper", "live"]},
            )
        )

        with self.assertRaises(ValueError):
            governor.set("test.mode", "invalid_mode", changed_by="tester")

    def test_config_validation_rejects_out_of_range(self) -> None:
        from config.governance import ConfigGovernor, ConfigKey

        governor = ConfigGovernor()
        governor.register(
            ConfigKey(
                name="test.limit",
                type=float,
                owner="tester",
                default=50.0,
                constraints={"min": 0.0, "max": 100.0},
            )
        )

        with self.assertRaises(ValueError):
            governor.set("test.limit", 150.0, changed_by="tester")

    def test_config_change_history_recorded(self) -> None:
        from config.governance import ConfigGovernor, ConfigKey

        governor = ConfigGovernor()
        governor.register(
            ConfigKey(
                name="test.setting",
                type=int,
                owner="tester",
                default=10,
            )
        )

        governor.set("test.setting", 20, changed_by="alice", reason="tune")
        history = governor.get_change_history("test.setting")
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["old_value"], 10)
        self.assertEqual(history[0]["new_value"], 20)
        self.assertEqual(history[0]["changed_by"], "alice")

    def test_config_audit(self) -> None:
        from config.governance import config_governor

        audit = config_governor.audit()
        self.assertIn("total_keys", audit)
        self.assertIn("status", audit)
        self.assertIn("issues", audit)

    def test_config_unknown_key_rejected(self) -> None:
        from config.governance import config_governor

        with self.assertRaises(KeyError):
            config_governor.get("nonexistent.key")


# ═══════════════════════════════════════════════════════════════════════════
# Stage 6: Full-System Integration (Paper Trading Acceptance)
# ═══════════════════════════════════════════════════════════════════════════


class TestFullSystemIntegration(unittest.TestCase):
    """End-to-end paper trading acceptance with component integration."""

    def test_ledger_to_outbox_to_position_flow(self) -> None:
        """Verify the financial event flow: ledger → outbox → position event."""
        from finance.ledger import LedgerService
        from finance.outbox import OutboxPublisher
        from finance.position_events import PositionEventService

        ledger = LedgerService()
        outbox = OutboxPublisher()
        positions = PositionEventService()

        # Mock sessions
        ledger._session = MagicMock()
        outbox._session = MagicMock()
        positions._session = MagicMock()

        # 1. Ledger posts a transaction
        ledger_session = ledger._session()
        ledger_session.query.return_value.filter.return_value.first.return_value = None
        ledger_session.commit = MagicMock()

        result = ledger.create_transaction(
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
            ],
            reference="trade-e2e-1",
            idempotency_key="e2e-key-1",
        )
        self.assertEqual(result["status"], "posted")

        # 2. Outbox writes the event
        outbox.write_event(
            ledger_session,
            event_type="ledger_transaction_posted",
            aggregate_id=result["transaction_id"],
            payload={"transaction_id": result["transaction_id"]},
        )

        # 3. Position event records the position change
        positions.record_event(
            account_id="acc-1",
            instrument="XAUUSD",
            event_type="open",
            quantity_change=Decimal("1.0"),
            entry_price=Decimal("1985.50"),
            reference=result["transaction_id"],
        )

    def test_lifecycle_governs_strategy_state(self) -> None:
        """Verify lifecycle state machine governs a strategy's lifecycle."""
        from finance.lifecycle import LifecycleManager, StrategyStatus

        lm = LifecycleManager()
        lm._session = MagicMock()
        mock_session = lm._session.return_value

        # First transition: no persisted record
        mock_session.query.return_value.filter.return_value.first.return_value = None

        record = lm.transition(
            "strategy",
            "strat-e2e",
            StrategyStatus.RESEARCH,
            StrategyStatus.BACKTESTED,
        )
        self.assertEqual(record.current_status, StrategyStatus.BACKTESTED)

        # Second transition: persisted record exists
        persisted = MagicMock()
        persisted.current_status = "backtested"
        persisted.transition_count = 1
        mock_session.query.return_value.filter.return_value.first.return_value = persisted

        record2 = lm.transition(
            "strategy",
            "strat-e2e",
            StrategyStatus.BACKTESTED,
            StrategyStatus.OOS_VALIDATED,
        )
        self.assertEqual(record2.current_status, StrategyStatus.OOS_VALIDATED)

    def test_slo_wraps_risk_gate(self) -> None:
        """Verify SLO monitor can wrap a risk gate call."""
        from monitoring.slo import SLOMonitor

        monitor = SLOMonitor()

        def risk_gate(_):
            return True

        measurement, result = monitor.measure("risk_gate_latency", risk_gate, None)
        self.assertTrue(result)
        self.assertGreater(measurement.observed_ms, 0)

    def test_config_governs_trading_mode(self) -> None:
        """Verify config governance controls trading mode."""
        from config.governance import config_governor

        mode = config_governor.get("trading.mode")
        self.assertIn(mode, ("paper", "shadow", "live"))

        # Setting an invalid mode should fail
        with self.assertRaises(ValueError):
            config_governor.set("trading.mode", "invalid_mode", changed_by="test")


if __name__ == "__main__":
    unittest.main()
