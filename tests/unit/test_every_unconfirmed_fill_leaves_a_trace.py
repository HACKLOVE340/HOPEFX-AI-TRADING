# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Every `unconfirmed` the fill writer returns after a venue fill leaves a trace.

`record_fill_in_one_transaction` runs after the broker filled. Its contract is
that a fill the books could not record is traced in the unconfirmed-fill file,
because that file is what reconciliation (`find_unresolved_fills`) reads. Only
the exception path honoured it. Four returns said `unconfirmed` and wrote
nothing, so the scan reported no discrepancy for a fill the venue executed:

1. no order reference (the early return),
2. `post_fill`'s zero-notional refusal,
3. any other failure `post_fill` reports, because `post_fill` catches every
   exception itself and returns `unconfirmed` instead of raising,
4. a close with no open trade record to close.

What is refused does not change; only the trace is new. A trace with no order
reference carries a generated `trace_id`, and resolving it needs that id, so
resolving one such fill cannot clear the others.
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

pytestmark = pytest.mark.unit


@pytest.fixture()
def session_factory(tmp_path):
    from database.models import Base

    engine = create_engine(f"sqlite:///{tmp_path / 'posting.db'}")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)


@pytest.fixture()
def trace(tmp_path, monkeypatch):
    path = tmp_path / "unconfirmed_fills.jsonl"
    monkeypatch.setenv("HOPEFX_UNCONFIRMED_FILLS_PATH", str(path))
    return path


def _records(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _post(session_factory, **overrides):
    from finance.fill_posting import record_fill_in_one_transaction

    kwargs = {
        "order_ref": "ord-1",
        "account_id": "acct-1",
        "symbol": "XAUUSD",
        "side": "BUY",
        "quantity": 1.0,
        "price": 2000.0,
        "session_factory": session_factory,
    }
    kwargs.update(overrides)
    return record_fill_in_one_transaction(**kwargs)


def test_a_fill_with_no_order_reference_is_traced_with_what_is_known(session_factory, trace):
    state, reason = _post(session_factory, order_ref="")
    assert state == "unconfirmed"
    assert "no order reference" in reason
    [record] = _records(trace)
    assert record["account_id"] == "acct-1"
    assert record["symbol"] == "XAUUSD"
    assert record["side"] == "BUY"
    assert record["quantity"] == 1.0
    assert record["price"] == 2000.0
    assert record["recorded_at"]
    assert record["trace_id"], "a fill with no order reference needs its own identity"
    assert "no order reference" in record["reason"]


def test_a_zero_notional_refusal_is_traced(session_factory, trace):
    state, reason = _post(session_factory, order_ref="ord-zero", price=0.0)
    assert state == "unconfirmed"
    assert "zero notional" in reason
    [record] = _records(trace)
    assert record["order_ref"] == "ord-zero"
    assert "zero notional" in record["reason"]


def test_a_ledger_failure_reported_by_post_fill_is_traced(session_factory, trace, monkeypatch):
    """The real `post_fill` never raises: it returns `unconfirmed`. That return was untraced."""
    from finance.ledger import LedgerService, LedgerTransactionError

    def refuse(self, **_kwargs):
        raise LedgerTransactionError("Failed to post transaction: disk full")

    monkeypatch.setattr(LedgerService, "create_transaction", refuse)
    state, reason = _post(session_factory, order_ref="ord-ledger")
    assert state == "unconfirmed"
    assert "disk full" in reason
    [record] = _records(trace)
    assert record["order_ref"] == "ord-ledger"
    assert "disk full" in record["reason"]


def test_a_close_with_no_open_record_is_traced(session_factory, trace):
    state, reason = _post(
        session_factory,
        order_ref="never-opened",
        side="SELL",
        entry_type="trade_close",
        realized_pnl=5.0,
        entry_price=1995.0,
    )
    assert state == "unconfirmed"
    assert "no open trade record" in reason
    [record] = _records(trace)
    assert record["order_ref"] == "never-opened"


def test_what_is_refused_is_unchanged_and_success_leaves_no_trace(session_factory, trace):
    assert _post(session_factory, order_ref="ok-1") == ("posted", None)
    assert _post(session_factory, order_ref="ok-1") == ("already_posted", None)
    assert _records(trace) == [], "a posted fill and a replay are not discrepancies"


def test_resolving_one_unreferenced_fill_does_not_clear_another(session_factory, trace):
    from finance.fill_posting import read_unconfirmed_fills, resolve_unconfirmed_fill

    _post(session_factory, order_ref="", price=2000.0)
    _post(session_factory, order_ref="", price=2001.0)
    first, second = read_unconfirmed_fills("acct-1")
    assert first["trace_id"] != second["trace_id"]

    # An order-reference resolution cannot match a fill that has no reference.
    resolve_unconfirmed_fill(order_ref="", account_id="acct-1", resolved_by="op", source="statement")
    assert len(read_unconfirmed_fills("acct-1")) == 2

    assert resolve_unconfirmed_fill(
        order_ref="",
        account_id="acct-1",
        resolved_by="op",
        source="statement",
        trace_id=first["trace_id"],
    )
    [left] = read_unconfirmed_fills("acct-1")
    assert left["trace_id"] == second["trace_id"]


def test_the_scan_surfaces_an_unreferenced_fill(session_factory, trace):
    """The scan lists it; its `trace_id` (the handle to resolve it) is read from the trace."""
    from finance.fill_posting import read_unconfirmed_fills
    from finance.reconciliation import ReconciliationService

    _post(session_factory, order_ref="")
    [record] = _records(trace)
    report = ReconciliationService(session_factory=session_factory, intent_reader=None).find_unresolved_fills(
        account_id="acct-1"
    )
    rows = [row for row in report["unresolved"] if row["signal"] == "unconfirmed_fill_posting"]
    assert [(row["order_ref"], row["quantity"], row["entry_price"]) for row in rows] == [("", 1.0, 2000.0)]
    assert [r["trace_id"] for r in read_unconfirmed_fills("acct-1")] == [record["trace_id"]]
