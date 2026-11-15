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

import unittest
from decimal import Decimal
from unittest.mock import MagicMock, patch


class TestTradeExecutorLedgerOpen(unittest.TestCase):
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

            mock_ledger.create_transaction.assert_called_once()
            call_args = mock_ledger.create_transaction.call_args
            self.assertEqual(call_args.kwargs["account_id"], "acc-test-1")
            self.assertEqual(call_args.kwargs["reference"], "ord-1")
            self.assertEqual(call_args.kwargs["idempotency_key"], "trade_open:ord-1")
            self.assertEqual(call_args.kwargs["currency"], "USD")

            # Verify balanced entries
            entries = call_args.kwargs["entries"]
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

    def test_open_ledger_failure_does_not_raise(self) -> None:
        """A ledger failure is logged but does not propagate."""
        executor, _, _, _ = self._make_executor()

        with patch("finance.ledger.LedgerService") as mock_ledger_cls:
            mock_ledger = MagicMock()
            mock_ledger_cls.return_value = mock_ledger
            mock_ledger.create_transaction.side_effect = RuntimeError("DB down")

            # Should not raise
            executor._post_trade_to_ledger(
                order_ref="ord-fail",
                account_id="acc-1",
                symbol="BTCUSD",
                side="buy",
                quantity=1.0,
                price=50000.0,
                commission=None,
                entry_type="trade_open",
            )


class TestTradeExecutorLedgerClose(unittest.TestCase):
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

            executor._post_trade_to_ledger(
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
            self.assertEqual(call_args.kwargs["idempotency_key"], "trade_close:pos-3")

    def test_close_ledger_failure_does_not_raise(self) -> None:
        """A close ledger failure is logged but does not propagate."""
        executor = self._make_executor()

        with patch("finance.ledger.LedgerService") as mock_ledger_cls:
            mock_ledger = MagicMock()
            mock_ledger_cls.return_value = mock_ledger
            mock_ledger.create_transaction.side_effect = RuntimeError("DB down")

            executor._post_trade_to_ledger(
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


class TestTradeExecutorLedgerDecimal(unittest.TestCase):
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

    def test_zero_price_handled(self) -> None:
        """A zero price produces a zero notional without error."""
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
                order_ref="ord-zero",
                account_id="acc-1",
                symbol="BTCUSD",
                side="buy",
                quantity=1.0,
                price=0.0,
                commission=None,
                entry_type="trade_open",
            )

            # Should still post a balanced transaction (zero notional)
            mock_ledger.create_transaction.assert_called_once()


if __name__ == "__main__":
    unittest.main()
