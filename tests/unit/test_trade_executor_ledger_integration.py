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


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------------------
# Real-database versions of the seven posting tests (rewritten 2026-11-20).
#
# The originals patched `finance.ledger.LedgerService` and inspected the
# `create_transaction` call. Since 965fe6367 the executor posts through
# `finance.fill_posting.record_fill_in_one_transaction`, which writes the fill
# row and the ledger lines in ONE database transaction, so a mocked service
# was never called and every one of them failed on baccd4c0. These drive the
# executor against a database built by the real migration chain and assert the
# same properties on what was actually written: balanced lines, the notional
# on position_margin, P&L and commission on their own accounts, exact Decimal
# amounts, and replay safety (the old tests pinned the key's string; the
# property it protected — a replay writes nothing twice — is asserted here).
# ---------------------------------------------------------------------------

import os as _os
import subprocess as _subprocess
import sys as _sys

import pytest as _pytest

_REPO = _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))


@_pytest.fixture()
def _ledger_db(tmp_path, monkeypatch):
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker

    url = f"sqlite:///{tmp_path / 'executor_ledger.db'}"
    done = _subprocess.run(
        [_sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=_REPO,
        env=dict(_os.environ, DATABASE_URL=url),
        capture_output=True,
        check=False,
        text=True,
    )
    assert done.returncode == 0, done.stderr[-800:]
    engine = create_engine(url)

    @event.listens_for(engine, "connect")
    def _fk(dbapi_conn, _rec):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    sf = sessionmaker(bind=engine)
    from finance import fill_posting

    monkeypatch.setattr(fill_posting, "_default_session_factory", lambda: sf)
    monkeypatch.setattr(fill_posting, "unconfirmed_fill_path", lambda: tmp_path / "unconfirmed.jsonl")
    return sf


def _real_executor():
    from execution.trade_executor import TradeExecutor

    broker = MagicMock()
    broker.account_id = "acc-real-1"
    return TradeExecutor(broker=broker, risk_manager=MagicMock(), position_tracker=MagicMock(), state_store=MagicMock())


def _post(executor, **kw):
    args = {
        "order_ref": "ord-1",
        "account_id": "acc-real-1",
        "symbol": "BTCUSD",
        "side": "buy",
        "quantity": 1.5,
        "price": 50000.0,
        "commission": None,
        "entry_type": "trade_open",
    }
    args.update(kw)
    return executor._post_trade_to_ledger(**args)


def _lines(sf):
    from database.models import LedgerEntry

    session = sf()
    try:
        return [(e.transaction_id, e.entry_type, e.amount, e.ledger_account) for e in session.query(LedgerEntry).all()]
    finally:
        session.close()


def _balance(sf, ledger_account):
    from finance.ledger import LedgerService

    return LedgerService(session_factory=sf).get_account_balance("acc-real-1", ledger_account=ledger_account)


def _assert_every_transaction_balances(sf):
    by_txn = {}
    for txn, kind, amount, _acct in _lines(sf):
        d, c = by_txn.get(txn, (Decimal(0), Decimal(0)))
        by_txn[txn] = (d + amount, c) if kind == "debit" else (d, c + amount)
    assert by_txn, "nothing was posted"
    for txn, (debits, credits) in by_txn.items():
        assert debits == credits, f"transaction {txn} does not balance: {debits} != {credits}"


def test_open_posts_balanced_transaction(_ledger_db):
    from execution.trade_executor import AccountingState

    state, error = _post(_real_executor())
    assert state == AccountingState.POSTED, error
    _assert_every_transaction_balances(_ledger_db)
    assert _balance(_ledger_db, "position_margin") == Decimal("1.5") * Decimal("50000")


def test_open_idempotency_key_is_deterministic(_ledger_db):
    ex = _real_executor()
    _post(ex, order_ref="ord-xyz", quantity=2.0, price=3000.0)
    first = _lines(_ledger_db)
    state, error = _post(ex, order_ref="ord-xyz", quantity=2.0, price=3000.0)
    assert _lines(_ledger_db) == first, "replaying the same open wrote a second posting"
    # A replay is reported as already posted, not as an accounting failure.
    from execution.trade_executor import AccountingState

    assert state == AccountingState.POSTED, error
    assert _balance(_ledger_db, "position_margin") == Decimal("6000")


def _open_then_close(sf, *, qty, open_price, close_price, pnl, commission):
    ex = _real_executor()
    state, error = _post(ex, order_ref="pos-1", quantity=qty, price=open_price)
    assert str(state.value if hasattr(state, "value") else state) == "posted", error
    state, error = _post(
        ex,
        order_ref="pos-1",
        side="sell",
        quantity=qty,
        price=close_price,
        commission=commission,
        realized_pnl=pnl,
        entry_type="trade_close",
        entry_price=open_price,
    )
    return ex, state, error


def test_close_posts_pnl_and_commission(_ledger_db):
    _ex, state, error = _open_then_close(
        _ledger_db, qty=1.0, open_price=50000.0, close_price=55000.0, pnl=500.0, commission=5.0
    )
    assert str(getattr(state, "value", state)) == "posted", error
    _assert_every_transaction_balances(_ledger_db)
    assert _balance(_ledger_db, "position_margin") == Decimal(0), "the close did not release the margin"
    # realized_pnl is credit-normal and balances read debits-positive, so a profit reads negative.
    assert _balance(_ledger_db, "realized_pnl") == Decimal("-500")
    assert _balance(_ledger_db, "commission") == Decimal("5")


def test_close_with_negative_pnl(_ledger_db):
    _ex, state, error = _open_then_close(
        _ledger_db, qty=2.0, open_price=3000.0, close_price=2800.0, pnl=-200.0, commission=3.0
    )
    assert str(getattr(state, "value", state)) == "posted", error
    _assert_every_transaction_balances(_ledger_db)
    assert _balance(_ledger_db, "realized_pnl") == Decimal("200"), "a loss is a debit to realized_pnl"
    assert _balance(_ledger_db, "commission") == Decimal("3")


def test_close_idempotency_key(_ledger_db):
    ex, state, error = _open_then_close(
        _ledger_db, qty=1.0, open_price=50000.0, close_price=50000.0, pnl=0.0, commission=None
    )
    assert str(getattr(state, "value", state)) == "posted", error
    before = _lines(_ledger_db)
    _post(
        ex,
        order_ref="pos-1",
        side="sell",
        quantity=1.0,
        price=50000.0,
        realized_pnl=0.0,
        entry_type="trade_close",
        entry_price=50000.0,
    )
    assert _lines(_ledger_db) == before, "replaying the same close wrote a second posting"


def test_quantity_and_price_converted_to_decimal(_ledger_db):
    state, error = _post(_real_executor(), quantity=0.1, price=50000.0, commission=0.5)
    assert str(getattr(state, "value", state)) == "posted", error
    rows = _lines(_ledger_db)
    assert rows and all(isinstance(amount, Decimal) for _t, _k, amount, _a in rows)
    # 0.1 * 50000 in float is 5000.000000000001; the ledger must hold the exact figure.
    assert _balance(_ledger_db, "position_margin") == Decimal("5000")
    _assert_every_transaction_balances(_ledger_db)


def test_zero_price_handled(_ledger_db):
    """A zero fill price must neither raise nor book a zero-notional position as confirmed."""
    # The old test asserted only that a zero price did not crash the post. The
    # ledger now refuses a zero-notional fill outright, so the property is
    # stronger: no raise, UNCONFIRMED with a reason, and nothing written.
    state, error = _post(_real_executor(), quantity=1.0, price=0.0)
    assert str(getattr(state, "value", state)) == "unconfirmed"
    assert error and "zero notional" in error
    assert _lines(_ledger_db) == [], "a zero-notional fill was booked"
