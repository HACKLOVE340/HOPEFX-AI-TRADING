# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Gross P&L, and each fee as its own ledger line, posted exactly once.

Owner decision (2026-11-23): GROSS P&L on every route; the entry fee is posted
at OPEN and the exit fee at CLOSE, each as its own line, never double-counted.

What the books did before:
* An open posted margin only; the commission it was handed was written to the
  trade row and never reached the ledger.
* The REST partial close posted the paper broker's NET P&L (gross minus both
  fees) with no fee line, so the fees were invisible inside the P&L.
* The executor close posted the position tracker's commission, which is the
  entry fee PLUS the exit fee — correct only while opens posted none.
* An unknown fee was written to the trade row as 0.0.

Transition: a position opened before this change has no entry-fee line. Its
first close posts the position's outstanding entry fee once; the fee line's key
(`entry_fee:{order_ref}`) is what makes "once" a database fact.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

pytestmark = pytest.mark.unit

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture()
def sf(tmp_path, monkeypatch):
    monkeypatch.setenv("HOPEFX_UNCONFIRMED_FILLS_PATH", str(tmp_path / "unconfirmed.jsonl"))
    url = f"sqlite:///{tmp_path / 'fees.db'}"
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=REPO,
        env=dict(os.environ, DATABASE_URL=url),
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0, result.stderr[-800:]
    return sessionmaker(bind=create_engine(url))


def _record(sf, **kw):
    from finance.fill_posting import record_fill_in_one_transaction

    args = {
        "order_ref": "ord-1",
        "account_id": "t1",
        "symbol": "XAUUSD",
        "side": "BUY",
        "quantity": 2.0,
        "price": 2000.0,
        "session_factory": sf,
    }
    args.update(kw)
    return record_fill_in_one_transaction(**args)


def _close(sf, **kw):
    args = {"entry_type": "trade_close", "side": "SELL", "entry_price": 2000.0}
    args.update(kw)
    return _record(sf, **args)


def _book(sf, ledger_account):
    """Net debit of one part of account t1's book, exact."""
    from database.models import LedgerEntry, LedgerTransaction

    with sf() as s:
        rows = (
            s.query(LedgerEntry.entry_type, LedgerEntry.amount)
            .join(LedgerTransaction, LedgerEntry.transaction_id == LedgerTransaction.transaction_id)
            .filter(LedgerTransaction.account_id == "t1", LedgerEntry.ledger_account == ledger_account)
            .all()
        )
    return sum((Decimal(str(a)) if t == "debit" else -Decimal(str(a)) for t, a in rows), Decimal("0"))


def _keys(sf):
    from database.models import LedgerTransaction

    with sf() as s:
        return sorted(r.idempotency_key for r in s.query(LedgerTransaction).filter_by(account_id="t1"))


def _trade(sf):
    from database.models import Trade

    with sf() as s:
        t = s.query(Trade).filter_by(client_order_id="ord-1").one()
        return t.commission, t.realized_pnl, t.total_pnl


def test_a_round_trip_posts_gross_pnl_and_each_fee_exactly_once(sf):
    # Open 2 @ 2000, entry fee 14.
    assert _record(sf, commission=14.0)[0] == "posted"
    assert _book(sf, "commission") == Decimal("14"), "the entry fee is posted at open"
    # Partial close 0.5 @ 2010: gross +5, exit fee 3.5. The close also states the
    # position's outstanding entry fee; it is NOT posted again.
    assert (
        _close(sf, quantity=0.5, price=2010.0, realized_pnl=5.0, commission=3.5, entry_commission=14.0, fill_ref="f1")[
            0
        ]
        == "posted"
    )
    # Final close 1.5 @ 2020: gross +30, exit fee 10.5.
    assert (
        _close(
            sf, quantity=1.5, price=2020.0, realized_pnl=30.0, commission=10.5, entry_commission=10.5, fill_ref="f2"
        )[0]
        == "posted"
    )
    assert _book(sf, "commission") == Decimal("28"), "entry 14 + exit 3.5 + exit 10.5, each once"
    assert _book(sf, "realized_pnl") == Decimal("-35"), "realized P&L is GROSS (credit-normal: -35 = +35 profit)"
    assert _book(sf, "position_margin") == Decimal("0")
    assert _keys(sf).count("entry_fee:ord-1") == 1
    commission, realized, total = _trade(sf)
    assert commission == pytest.approx(28.0)
    assert realized == pytest.approx(35.0), "the trade row accumulates P&L across partial closes"
    assert total == pytest.approx(7.0)


def test_an_unknown_fee_posts_nothing_and_is_flagged(sf, caplog):
    with caplog.at_level(logging.WARNING):
        assert _record(sf, commission=None)[0] == "posted"
    assert _book(sf, "commission") == Decimal("0")
    assert "entry_fee:ord-1" not in _keys(sf)
    assert _trade(sf)[0] is None, "an unknown fee is recorded as unknown, never as 0.0"
    assert any("fee" in r.getMessage().lower() and "unknown" in r.getMessage().lower() for r in caplog.records)

    with caplog.at_level(logging.WARNING):
        assert _close(sf, quantity=2.0, price=2010.0, realized_pnl=20.0, commission=None)[0] == "posted"
    assert _book(sf, "commission") == Decimal("0")
    assert _trade(sf)[0] is None
    assert _trade(sf)[2] is None, "total P&L is unknown while a fee is unknown"


def test_a_position_opened_before_the_change_gets_its_entry_fee_once_at_close(sf):
    from finance.ledger import LedgerService
    from finance.posting_spec import _qty_tag

    # Exactly what the old open wrote: a margin posting under the legacy key, no
    # fee line, and the fee on the trade row only.
    from database.models import Trade, TradeStatus

    with sf() as s:
        s.add(
            Trade(
                trade_id="ord-1",
                client_order_id="ord-1",
                symbol="XAUUSD",
                side="BUY",
                entry_price=2000.0,
                entry_quantity=2.0,
                size=2.0,
                status=TradeStatus.OPEN,
                is_open=True,
                commission=14.0,
            )
        )
        s.commit()
    LedgerService(session_factory=sf).create_transaction(
        account_id="t1",
        idempotency_key=f"trade_open:ord-1:{_qty_tag(2.0)}",
        entries=[
            {"entry_type": "debit", "amount": Decimal("4000"), "ledger_account": "position_margin"},
            {"entry_type": "credit", "amount": Decimal("4000"), "ledger_account": "trading_capital"},
        ],
    )
    assert _book(sf, "commission") == Decimal("0")

    # Two partial closes, each stating the outstanding entry fee at that moment.
    _close(sf, quantity=0.5, price=2010.0, realized_pnl=5.0, commission=3.5, entry_commission=14.0, fill_ref="f1")
    _close(sf, quantity=1.5, price=2020.0, realized_pnl=30.0, commission=10.5, entry_commission=10.5, fill_ref="f2")
    assert _book(sf, "commission") == Decimal("28"), "the entry fee is posted once, in full, at the first close"
    assert _keys(sf).count("entry_fee:ord-1") == 1
    assert _book(sf, "position_margin") == Decimal("0")
    assert _trade(sf)[0] == pytest.approx(28.0)


def test_a_net_only_close_is_marked_net(sf):
    from database.models import LedgerEntry

    _record(sf, commission=14.0)
    assert _close(sf, quantity=2.0, price=2010.0, realized_pnl=6.0, commission=None, pnl_basis="net")[0] == "posted"
    with sf() as s:
        memos = [e.memo for e in s.query(LedgerEntry).filter(LedgerEntry.ledger_account == "realized_pnl")]
    assert memos and all("NET" in m for m in memos)
    # An unrecognised basis is not guessed at: the close is reported unconfirmed.
    assert _close(sf, quantity=1.0, realized_pnl=1.0, pnl_basis="guess")[0] == "unconfirmed"
