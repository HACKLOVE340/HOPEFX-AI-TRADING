# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""tests/unit/test_trade_executor_ledger_integration.py
=====================================================
Master mission: P0 financial integrity — trade executor to ledger
integration.

Verifies that every confirmed fill (open and close) is posted to the
authoritative double-entry ledger with:
- Correct balanced debit/credit entries
- Deterministic idempotency keys (replay-safe)
- Decimal arithmetic at the accounting boundary
- Realized P&L and commission booked on close
- Best-effort: ledger failure does not fail the trade
- Outbox event emitted atomically with the ledger entry
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from unittest.mock import MagicMock, patch

_MIGRATED_TEMPLATE: str | None = None


def _migrated_template() -> str:
    """One database built by the real migration chain, copied for each test."""
    global _MIGRATED_TEMPLATE
    if _MIGRATED_TEMPLATE is None:
        repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        path = os.path.join(tempfile.mkdtemp(prefix="exec-ledger-"), "template.db")
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=repo,
            env=dict(os.environ, DATABASE_URL=f"sqlite:///{path}"),
            capture_output=True,
            check=False,
            text=True,
        )
        assert result.returncode == 0, result.stderr[-600:]
        _MIGRATED_TEMPLATE = path
    return _MIGRATED_TEMPLATE


class _IsolatedLedgerDatabase(unittest.TestCase):
    """Point the atomic fill writer at a fresh migrated database for each test.

    The executor's ledger post runs through
    `finance.fill_posting.record_fill_in_one_transaction`, which opens a real
    session to resolve the account and write the `Trade` row before it asks the
    ledger to post. Without this the tests reached the process default database,
    failed on its missing tables, and `create_transaction` was never called.
    `LedgerService` stays patched in each test: the assertions are about what the
    executor asks the ledger to post.
    """

    def setUp(self) -> None:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        import finance.fill_posting as fp

        workdir = tempfile.mkdtemp(prefix="exec-ledger-test-")
        self.addCleanup(shutil.rmtree, workdir, True)
        db = os.path.join(workdir, "exec.db")
        shutil.copyfile(_migrated_template(), db)
        engine = create_engine(f"sqlite:///{db}")
        self.addCleanup(engine.dispose)
        factory = sessionmaker(bind=engine)
        factory_patch = patch.object(fp, "_default_session_factory", lambda: factory)
        factory_patch.start()
        self.addCleanup(factory_patch.stop)
        env_patch = patch.dict(
            os.environ, {"HOPEFX_UNCONFIRMED_FILLS_PATH": os.path.join(workdir, "unconfirmed.jsonl")}
        )
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def _open_first(self, executor, mock_ledger, *, order_ref, quantity, price, account_id="acc-1"):
        """A close updates the open it closes, so the open has to exist first."""
        state, error = executor._post_trade_to_ledger(
            order_ref=order_ref,
            account_id=account_id,
            symbol="BTCUSD",
            side="buy",
            quantity=quantity,
            price=price,
            commission=None,
            entry_type="trade_open",
        )
        self.assertEqual(state.value, "posted", error)
        mock_ledger.create_transaction.reset_mock()


class TestTradeExecutorLedgerOpen(_IsolatedLedgerDatabase):
    """Verify position opens post to the ledger."""

    def _make_executor(self):
        from execution.trade_executor import TradeExecutor

        mock_broker = MagicMock()
        mock_broker.account_id = "acc-test-1"
        mock_risk = MagicMock()
        mock_tracker = MagicMock()
        mock_store = MagicMock()

        executor = TradeExecutor(
            broker=mock_broker,
            risk_manager=mock_risk,
            position_tracker=mock_tracker,
            state_store=mock_store,
        )
        return executor, mock_broker, mock_risk, mock_tracker

    def test_open_posts_balanced_transaction(self) -> None:
        """A confirmed open posts a balanced debit/credit to the ledger."""
        executor, mock_broker, mock_risk, mock_tracker = self._make_executor()

        with patch("finance.ledger.LedgerService") as mock_ledger_cls:
            mock_ledger = MagicMock()
            mock_ledger_cls.return_value = mock_ledger
            mock_ledger.create_transaction.return_value = {
                "transaction_id": "txn-1",
                "status": "posted",
            }

            executor._post_trade_to_ledger(
                order_ref="ord-1",
                account_id="acc-test-1",
                symbol="BTCUSD",
                side="buy",
                quantity=1.5,
                price=50000.0,
                commission=5.0,
                entry_type="trade_open",
            )

            # Two transactions since the owner's 2026-11-23 fee decision: the margin
            # reservation, then the ENTRY FEE as its own line under its one key. Before
            # it, the 5.0 commission handed to the open was never posted at all.
            self.assertEqual(mock_ledger.create_transaction.call_count, 2)
            call_args, fee_call = mock_ledger.create_transaction.call_args_list
            self.assertEqual(call_args.kwargs["account_id"], "acc-test-1")
            self.assertEqual(call_args.kwargs["reference"], "ord-1")
            self.assertEqual(fee_call.kwargs["idempotency_key"], "entry_fee:ord-1")
            self.assertEqual(fee_call.kwargs["account_id"], "acc-test-1")
            fee_lines = {(e["entry_type"], e["ledger_account"]): e["amount"] for e in fee_call.kwargs["entries"]}
            self.assertEqual(
                fee_lines, {("debit", "commission"): Decimal("5.0"), ("credit", "trading_capital"): Decimal("5.0")}
            )
            # The quantity is part of the key since 10ee6833f: a partial fill and its
            # remainder share one order reference and must not deduplicate.
            self.assertEqual(call_args.kwargs["idempotency_key"], "trade_open:ord-1:1.5")

            # Verify balanced entries. `post_fill` states the currency on every
            # entry rather than as a transaction-level argument, and the ledger
            # balances per currency, so every line must say USD.
            entries = call_args.kwargs["entries"]
            self.assertEqual({e["currency"] for e in entries}, {"USD"})
            debits = [e for e in entries if e["entry_type"] == "debit"]
            credits = [e for e in entries if e["entry_type"] == "credit"]
            self.assertEqual(len(debits), 1)
            self.assertEqual(len(credits), 1)

            # Both must equal notional (qty * price)
            expected_notional = Decimal("1.5") * Decimal("50000")
            self.assertEqual(debits[0]["amount"], expected_notional)
            self.assertEqual(credits[0]["amount"], expected_notional)

    def test_open_idempotency_key_is_deterministic(self) -> None:
        """The same order reference produces the same idempotency key."""
        executor, _, _, _ = self._make_executor()

        with patch("finance.ledger.LedgerService") as mock_ledger_cls:
            mock_ledger = MagicMock()
            mock_ledger_cls.return_value = mock_ledger

            executor._post_trade_to_ledger(
                order_ref="ord-xyz",
                account_id="acc-1",
                symbol="ETHUSD",
                side="sell",
                quantity=2.0,
                price=3000.0,
                commission=None,
                entry_type="trade_open",
            )
            call1 = mock_ledger.create_transaction.call_args

            executor._post_trade_to_ledger(
                order_ref="ord-xyz",
                account_id="acc-1",
                symbol="ETHUSD",
                side="sell",
                quantity=2.0,
                price=3000.0,
                commission=None,
                entry_type="trade_open",
            )
            call2 = mock_ledger.create_transaction.call_args

            self.assertEqual(call1.kwargs["idempotency_key"], call2.kwargs["idempotency_key"])

    def test_open_ledger_failure_returns_unconfirmed(self) -> None:
        """A failed atomic ledger write is visible to the caller and logged."""
        from execution.trade_executor import AccountingState

        executor, _, _, _ = self._make_executor()

        with (
            patch("finance.fill_posting.record_fill_in_one_transaction", side_effect=RuntimeError("DB down")),
            self.assertLogs("execution.trade_executor", level="ERROR") as captured,
        ):
            state, error = executor._post_trade_to_ledger(
                order_ref="ord-fail",
                account_id="acc-1",
                symbol="BTCUSD",
                side="buy",
                quantity=1.0,
                price=50000.0,
                commission=None,
                entry_type="trade_open",
            )

        self.assertEqual(state, AccountingState.UNCONFIRMED)
        self.assertIn("DB down", error)
        self.assertTrue(any("Ledger post FAILED" in line for line in captured.output))


class TestTradeExecutorLedgerClose(_IsolatedLedgerDatabase):
    """Verify position closes post P&L and commission to the ledger."""

    def _make_executor(self):
        from execution.trade_executor import TradeExecutor

        mock_broker = MagicMock()
        mock_broker.account_id = "acc-test-2"
        mock_risk = MagicMock()
        mock_tracker = MagicMock()
        mock_store = MagicMock()

        executor = TradeExecutor(
            broker=mock_broker,
            risk_manager=mock_risk,
            position_tracker=mock_tracker,
            state_store=mock_store,
        )
        return executor

    def test_close_posts_pnl_and_commission(self) -> None:
        """A close posts balanced entries including P&L and commission."""
        executor = self._make_executor()

        with patch("finance.ledger.LedgerService") as mock_ledger_cls:
            mock_ledger = MagicMock()
            mock_ledger_cls.return_value = mock_ledger
            mock_ledger.create_transaction.return_value = {
                "transaction_id": "txn-2",
                "status": "posted",
            }
            self._open_first(executor, mock_ledger, order_ref="pos-1", quantity=1.0, price=50000.0)

            executor._post_trade_to_ledger(
                order_ref="pos-1",
                account_id="acc-test-2",
                symbol="BTCUSD",
                side="long",
                quantity=1.0,
                price=55000.0,
                commission=5.0,
                realized_pnl=500.0,
                entry_type="trade_close",
            )

            mock_ledger.create_transaction.assert_called_once()
            call_args = mock_ledger.create_transaction.call_args
            entries = call_args.kwargs["entries"]

            debits = [e for e in entries if e["entry_type"] == "debit"]
            credits = [e for e in entries if e["entry_type"] == "credit"]

            # Should have: margin debit/credit + P&L debit/credit + commission debit/credit
            self.assertEqual(len(debits), 3)
            self.assertEqual(len(credits), 3)

            # All must balance per currency
            total_debit = sum(Decimal(str(e["amount"])) for e in debits)
            total_credit = sum(Decimal(str(e["amount"])) for e in credits)
            self.assertEqual(total_debit, total_credit)

    def test_close_with_negative_pnl(self) -> None:
        """A losing close posts balanced P&L entries."""
        executor = self._make_executor()

        with patch("finance.ledger.LedgerService") as mock_ledger_cls:
            mock_ledger = MagicMock()
            mock_ledger_cls.return_value = mock_ledger
            self._open_first(executor, mock_ledger, order_ref="pos-2", quantity=2.0, price=3000.0)

            state, error = executor._post_trade_to_ledger(
                order_ref="pos-2",
                account_id="acc-test-2",
                symbol="ETHUSD",
                side="long",
                quantity=2.0,
                price=2800.0,
                commission=3.0,
                realized_pnl=-200.0,
                entry_type="trade_close",
            )
            self.assertEqual(state.value, "posted", error)

            call_args = mock_ledger.create_transaction.call_args
            entries = call_args.kwargs["entries"]
            debits = [e for e in entries if e["entry_type"] == "debit"]
            credits = [e for e in entries if e["entry_type"] == "credit"]

            total_debit = sum(Decimal(str(e["amount"])) for e in debits)
            total_credit = sum(Decimal(str(e["amount"])) for e in credits)
            self.assertEqual(total_debit, total_credit)

    def test_close_idempotency_key(self) -> None:
        """Close idempotency key uses trade_close prefix."""
        executor = self._make_executor()

        with patch("finance.ledger.LedgerService") as mock_ledger_cls:
            mock_ledger = MagicMock()
            mock_ledger_cls.return_value = mock_ledger
            self._open_first(executor, mock_ledger, order_ref="pos-3", quantity=1.0, price=50000.0)

            executor._post_trade_to_ledger(
                order_ref="pos-3",
                account_id="acc-1",
                symbol="BTCUSD",
                side="short",
                quantity=1.0,
                price=50000.0,
                commission=None,
                realized_pnl=0.0,
                entry_type="trade_close",
            )

            call_args = mock_ledger.create_transaction.call_args
            self.assertEqual(call_args.kwargs["idempotency_key"], "trade_close:pos-3:1")

    def test_close_ledger_failure_returns_unconfirmed(self) -> None:
        """A failed close accounting write is reported without escaping."""
        from execution.trade_executor import AccountingState

        executor = self._make_executor()

        with (
            patch("finance.fill_posting.record_fill_in_one_transaction", side_effect=RuntimeError("DB down")),
            self.assertLogs("execution.trade_executor", level="ERROR") as captured,
        ):
            state, error = executor._post_trade_to_ledger(
                order_ref="pos-4",
                account_id="acc-1",
                symbol="BTCUSD",
                side="long",
                quantity=1.0,
                price=50000.0,
                commission=None,
                realized_pnl=100.0,
                entry_type="trade_close",
            )

        self.assertEqual(state, AccountingState.UNCONFIRMED)
        self.assertIn("DB down", error)
        self.assertTrue(any("Ledger post FAILED" in line for line in captured.output))


class TestTradeExecutorLedgerDecimal(_IsolatedLedgerDatabase):
    """Verify Decimal precision at the accounting boundary."""

    def test_quantity_and_price_converted_to_decimal(self) -> None:
        """Float quantities and prices are converted to Decimal via str."""
        from execution.trade_executor import TradeExecutor

        mock_broker = MagicMock()
        mock_broker.account_id = "acc-1"
        executor = TradeExecutor(
            broker=mock_broker,
            risk_manager=MagicMock(),
            position_tracker=MagicMock(),
            state_store=MagicMock(),
        )

        with patch("finance.ledger.LedgerService") as mock_ledger_cls:
            mock_ledger = MagicMock()
            mock_ledger_cls.return_value = mock_ledger

            executor._post_trade_to_ledger(
                order_ref="ord-dec",
                account_id="acc-1",
                symbol="BTCUSD",
                side="buy",
                quantity=0.1,
                price=50000.0,
                commission=0.5,
                entry_type="trade_open",
            )

            call_args = mock_ledger.create_transaction.call_args
            entries = call_args.kwargs["entries"]
            # Amounts should be Decimal, not float
            for entry in entries:
                self.assertIsInstance(entry["amount"], Decimal)

    def test_zero_price_is_refused_not_posted(self) -> None:
        """A zero price is a reporting gap, not a trade with no value.

        Since a64f6afa1 `post_fill` refuses a zero notional, so the fill reports
        `unconfirmed` and nothing is posted. This test used to require a posting
        of the zero notional.
        """
        from execution.trade_executor import TradeExecutor

        mock_broker = MagicMock()
        mock_broker.account_id = "acc-1"
        executor = TradeExecutor(
            broker=mock_broker,
            risk_manager=MagicMock(),
            position_tracker=MagicMock(),
            state_store=MagicMock(),
        )

        with patch("finance.ledger.LedgerService") as mock_ledger_cls:
            mock_ledger = MagicMock()
            mock_ledger_cls.return_value = mock_ledger

            state, error = executor._post_trade_to_ledger(
                order_ref="ord-zero",
                account_id="acc-1",
                symbol="BTCUSD",
                side="buy",
                quantity=1.0,
                price=0.0,
                commission=None,
                entry_type="trade_open",
            )

            self.assertEqual(state.value, "unconfirmed")
            self.assertIn("zero notional", error)
            mock_ledger.create_transaction.assert_not_called()


if __name__ == "__main__":
    unittest.main()
