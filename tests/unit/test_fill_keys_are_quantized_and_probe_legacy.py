# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A fill's ledger idempotency key is a stable identity, and old keys still count.

`_qty_tag` said it quantized to eight decimal places. It did not:
`Decimal(str(q)).normalize()` renders `0.1 + 0.2` as `0.30000000000000004`, so a
retry whose quantity was recomputed through float arithmetic produced a
DIFFERENT key from the original and posted the fill a second time. On a close,
that releases the margin twice and books the P&L twice.

Owner decision (2026-11-23): new fills use a corrected key — the venue's fill
id when the caller has one, otherwise the quantity quantized to a fixed
precision — and before posting, the LEGACY key form for the same fill is also
looked up and treated as already posted. Stored keys are never rewritten.
"""

from __future__ import annotations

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
def factory(tmp_path):
    url = f"sqlite:///{tmp_path / 'keys.db'}"
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=REPO,
        env=dict(os.environ, DATABASE_URL=url),
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0, result.stderr[-800:]
    engine = create_engine(url)
    return engine, sessionmaker(bind=engine)


def _service(sf):
    from finance.ledger import LedgerService

    return LedgerService(session_factory=sf)


def _txns(sf, account="t1"):
    from database.models import LedgerTransaction

    with sf() as s:
        return [r.idempotency_key for r in s.query(LedgerTransaction).filter_by(account_id=account).all()]


def _close(sf, quantity, *, fill_ref=None, order_ref="pos-1"):
    from finance.posting_spec import post_fill

    return post_fill(
        order_ref=order_ref,
        account_id="t1",
        symbol="XAUUSD",
        side="SELL",
        quantity=quantity,
        price=2010.0,
        realized_pnl=10.0,
        entry_type="trade_close",
        entry_price=2000.0,
        fill_ref=fill_ref,
        service=_service(sf),
    )


def test_the_quantity_tag_is_quantized_as_its_docstring_says():
    from finance.posting_spec import FILL_QUANTITY_KEY_DECIMALS, _quantized_qty_tag

    assert FILL_QUANTITY_KEY_DECIMALS == 8
    assert _quantized_qty_tag(0.1 + 0.2) == "0.3"
    assert _quantized_qty_tag(1.0000000000000002) == "1"
    # A real difference at the eighth place is kept, not rounded away.
    assert _quantized_qty_tag(1.00000001) == "1.00000001"
    assert _quantized_qty_tag(1.5) == "1.5"
    assert _quantized_qty_tag(100) == "100"


def test_the_key_uses_the_venue_fill_id_when_there_is_one():
    from finance.posting_spec import fill_idempotency_key

    assert fill_idempotency_key("trade_close", "pos-1", 0.5, "fill-a") == "trade_close:pos-1:fill:fill-a"
    # Quantity noise cannot change a fill-id key.
    assert fill_idempotency_key("trade_close", "pos-1", 0.1 + 0.2, "f") == fill_idempotency_key(
        "trade_close", "pos-1", 0.3, "f"
    )
    assert fill_idempotency_key("trade_open", "ord-1", 1.5, None) == "trade_open:ord-1:1.5"


def test_a_float_noise_retry_posts_one_record(factory):
    _, sf = factory
    assert _close(sf, 0.3)[0] == "posted"
    assert _close(sf, 0.1 + 0.2)[0] == "already_posted"
    assert len(_txns(sf)) == 1


def test_a_legacy_keyed_row_stops_a_new_form_replay(factory):
    """A row written under the OLD key, replayed under the new one, is not posted twice."""
    from finance.posting_spec import _qty_tag, _ref_tag

    _, sf = factory
    # Exactly what the pre-change code wrote for this fill.
    legacy_key = f"trade_close:pos-1:{_qty_tag(0.1 + 0.2)}"
    _service(sf).create_transaction(
        account_id="t1",
        idempotency_key=legacy_key,
        entries=[
            {"entry_type": "debit", "amount": Decimal("600"), "ledger_account": "trading_capital"},
            {"entry_type": "credit", "amount": Decimal("600"), "ledger_account": "position_margin"},
        ],
    )
    assert _close(sf, 0.1 + 0.2)[0] == "already_posted"
    assert _txns(sf) == [legacy_key]

    # The fill-id form: the old key was quantity + fill id.
    legacy_ref_key = f"trade_close:pos-1:{_qty_tag(0.5)}{_ref_tag('fill-a')}"
    _service(sf).create_transaction(
        account_id="t1",
        idempotency_key=legacy_ref_key,
        entries=[
            {"entry_type": "debit", "amount": Decimal("1000"), "ledger_account": "trading_capital"},
            {"entry_type": "credit", "amount": Decimal("1000"), "ledger_account": "position_margin"},
        ],
    )
    assert _close(sf, 0.5, fill_ref="fill-a")[0] == "already_posted"
    assert sorted(_txns(sf)) == sorted([legacy_key, legacy_ref_key])


def test_two_genuine_partial_fills_remain_two_records(factory):
    _, sf = factory
    assert _close(sf, 0.5, fill_ref="fill-a")[0] == "posted"
    assert _close(sf, 0.5, fill_ref="fill-b")[0] == "posted"
    assert sorted(_txns(sf)) == ["trade_close:pos-1:fill:fill-a", "trade_close:pos-1:fill:fill-b"]


def test_the_database_still_refuses_a_duplicate_key(factory):
    from sqlalchemy.exc import IntegrityError

    from database.models import LedgerTransaction

    _, sf = factory
    assert _close(sf, 0.5)[0] == "posted"
    existing = _txns(sf)[0]
    with sf() as s:
        s.add(
            LedgerTransaction(
                transaction_id="dup-1",
                account_id="t1",
                idempotency_key=existing,
                status="posted",
            )
        )
        with pytest.raises(IntegrityError):
            s.commit()
