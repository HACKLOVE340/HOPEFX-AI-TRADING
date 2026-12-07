# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A fill the books could not record must come back as UNCONFIRMED, never as an exception.

`record_fill_in_one_transaction` runs after the venue has filled. Its contract is
that a failed post rolls back, writes a durable trace OUTSIDE the transaction,
and returns ``(unconfirmed, reason)`` so the executor still returns the fill to
its caller. Two doors let an exception out instead:

1. ``_record_unconfirmed_fill`` built its JSON line before its ``try``, so one
   field ``json`` cannot encode raised ``TypeError`` from inside the failure
   handler. ``Decimal`` is such a field, and a ``Decimal`` price is ordinary at
   the accounting edge. The exception left ``execute_signal`` after the broker
   had filled: the fill result was lost and no trace was written.
2. ``_default_session_factory()`` and ``session_factory()`` ran before the
   ``try``. A database that cannot open a session raised straight out, with no
   trace and no ``unconfirmed`` return.

These tests assert the contract on the writer itself.
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

pytestmark = pytest.mark.unit


class _BrokenSession:
    """A session whose first read fails, as a database that is down does."""

    def query(self, *_a, **_k):
        raise RuntimeError("database unavailable")

    def rollback(self):
        pass

    def close(self):
        pass


@pytest.fixture
def trace_path(tmp_path, monkeypatch):
    path = tmp_path / "unconfirmed_fills.jsonl"
    monkeypatch.setenv("HOPEFX_UNCONFIRMED_FILLS_PATH", str(path))
    return path


def _post(**overrides):
    from finance.fill_posting import record_fill_in_one_transaction

    kwargs = dict(
        order_ref="ord-decimal-1",
        account_id="acct-1",
        symbol="XAUUSD",
        side="BUY",
        quantity=Decimal("1.5"),
        price=Decimal("3300.25"),
        commission=Decimal("0.75"),
        entry_type="trade_open",
        session_factory=_BrokenSession,
    )
    kwargs.update(overrides)
    return record_fill_in_one_transaction(**kwargs)


def _lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def test_a_decimal_fill_whose_post_failed_returns_unconfirmed(trace_path):
    state, error = _post()

    assert state == "unconfirmed"
    assert error is not None and "database unavailable" in error


def test_a_decimal_fill_whose_post_failed_leaves_an_exact_trace(trace_path):
    _post()

    (record,) = _lines(trace_path)
    assert record["order_ref"] == "ord-decimal-1"
    # Exact, not float-rounded: the trace is what an operator reposts from.
    assert Decimal(record["price"]) == Decimal("3300.25")
    assert Decimal(record["quantity"]) == Decimal("1.5")
    assert record["signal"] == "unconfirmed_fill_posting"


def test_a_session_that_cannot_be_opened_returns_unconfirmed_and_traces(trace_path):
    def _cannot_connect():
        raise RuntimeError("could not open a session")

    state, error = _post(order_ref="ord-no-session", session_factory=_cannot_connect)

    assert state == "unconfirmed"
    assert "could not open a session" in error
    (record,) = _lines(trace_path)
    assert record["order_ref"] == "ord-no-session"


def test_a_default_factory_that_cannot_be_resolved_returns_unconfirmed_and_traces(trace_path, monkeypatch):
    import finance.fill_posting as fp

    def _unresolvable():
        raise RuntimeError("database layer not initialised")

    monkeypatch.setattr(fp, "_default_session_factory", _unresolvable)

    state, error = _post(order_ref="ord-no-factory", session_factory=None)

    assert state == "unconfirmed"
    assert "not initialised" in error
    (record,) = _lines(trace_path)
    assert record["order_ref"] == "ord-no-factory"


def test_a_trace_that_cannot_be_written_still_returns_unconfirmed(tmp_path, monkeypatch):
    # The trace path is a directory, so the append fails. The caller's return
    # value is then the only signal left, and it must still arrive.
    blocked = tmp_path / "blocked"
    blocked.mkdir()
    monkeypatch.setenv("HOPEFX_UNCONFIRMED_FILLS_PATH", str(blocked))

    state, _error = _post()

    assert state == "unconfirmed"
