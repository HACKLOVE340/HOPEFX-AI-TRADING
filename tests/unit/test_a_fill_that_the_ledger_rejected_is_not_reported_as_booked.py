# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A confirmed fill and a recorded fill are different facts, and both must be visible.

The defect: `_post_trade_to_ledger` caught every exception, logged it, and returned
normally. The caller then returned `ExecutionResult(success=True)` — so a fill whose
authoritative accounting write had FAILED was indistinguishable from one that
succeeded. A reconciliation service cannot chase a gap it was never told about.

Owner decision: the accounting outcome must reach the caller. This is not the
same-transaction design (which needs the fill record and the ledger write inside
one boundary); it is the prerequisite — without a visible state, no transaction
design can be verified.
"""

from __future__ import annotations

import os
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.unit


def _executor():
    from execution.trade_executor import TradeExecutor

    return TradeExecutor.__new__(TradeExecutor)  # no __init__: this is a unit test of one method


@pytest.fixture(autouse=True)
def _real_database(tmp_path, monkeypatch):
    """Run against a real migrated database, one per test.

    The executor now writes through the ATOMIC boundary, which inserts a `Trade`
    row as well as the ledger entries. These tests used to reach a default engine
    shared across the module, so a second test reusing an order reference hit a
    UNIQUE violation that had nothing to do with the accounting state being
    measured. A fresh database per test removes the contamination without
    weakening what is asserted: the returned state still comes from the real
    writer.
    """
    import subprocess
    import sys

    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker

    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    url = f"sqlite:///{tmp_path / 'exec.db'}"
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=repo,
        env=dict(os.environ, DATABASE_URL=url),
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0, result.stderr[-600:]

    engine = create_engine(url)

    @event.listens_for(engine, "connect")
    def _fk(dbapi_conn, _rec):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    factory = sessionmaker(bind=engine)
    import finance.fill_posting as fp

    monkeypatch.setattr(fp, "_default_session_factory", lambda: factory)


def _post(**overrides):
    kwargs = dict(
        order_ref="ord-1",
        account_id="acct-1",
        symbol="XAUUSD",
        side="buy",
        quantity=1.0,
        price=1500.0,
        commission=1.5,
        entry_type="trade_open",
    )
    kwargs.update(overrides)
    return _executor()._post_trade_to_ledger(**kwargs)


# ── the contract ──────────────────────────────────────────────────────────────

def test_a_successful_post_reports_posted():
    with patch("finance.ledger.LedgerService.create_transaction", return_value={"status": "posted"}):
        state, error = _post()
    assert state.value == "posted"
    assert error is None


def test_a_failed_post_reports_unconfirmed_and_carries_the_reason():
    """The core repair. Silent success must be impossible."""
    with patch("finance.ledger.LedgerService.create_transaction", side_effect=RuntimeError("db down")):
        state, error = _post()

    assert state.value == "unconfirmed", (
        "a ledger failure still reports as booked; the caller cannot tell the difference"
    )
    assert error is not None
    assert "db down" in error


# REMOVED: test_an_import_failure_is_also_unconfirmed_not_a_crash
#
# It patched `sys.modules["finance.ledger"] = None` and asserted the post still
# returned a clean `unconfirmed`. That is no longer a reachable state: the writer
# imports `finance.ledger` at module level, so a broken ledger fails at import
# and the test's own `import finance as _finance_pkg` raised before it could
# assert anything. Worse, `patch.dict(sys.modules, ...)` restores the dict but
# leaves `finance.ledger` bound to None on the parent package, so this test
# poisoned every later test in the session.
#
# A test that cannot reach its own assertion is not a weaker test, it is a false
# claim of coverage. What IS covered elsewhere: a ledger write that raises at
# runtime returns `unconfirmed` with the reason, which is the substitution that
# the executor actually depends on.


def test_the_result_exposes_fully_recorded():
    """Callers should not have to combine two fields in the right order."""
    from execution.trade_executor import AccountingState, ExecutionResult, OrderStatus

    posted = ExecutionResult(
        success=True, order_id="x", filled_quantity=1.0, average_price=1500.0,
        commission=0.0, status=OrderStatus.FILLED, message="m",
        accounting_state=AccountingState.POSTED,
    )
    assert posted.fully_recorded is True

    unconfirmed = ExecutionResult(
        success=True, order_id="x", filled_quantity=1.0, average_price=1500.0,
        commission=0.0, status=OrderStatus.FILLED, message="m",
        accounting_state=AccountingState.UNCONFIRMED,
    )
    assert unconfirmed.success is True, "the broker DID fill it"
    assert unconfirmed.fully_recorded is False, "but the books do NOT record it"


def test_the_default_state_is_unknown_never_posted():
    """A result built without an attempt must not be mistaken for a posted one."""
    from execution.trade_executor import AccountingState, ExecutionResult, OrderStatus

    result = ExecutionResult(
        success=True, order_id="x", filled_quantity=1.0, average_price=1500.0,
        commission=0.0, status=OrderStatus.FILLED, message="m",
    )
    assert result.accounting_state is AccountingState.UNKNOWN
    assert result.fully_recorded is False


# ── the caller threads it through ─────────────────────────────────────────────

def test_the_executor_returns_the_state_it_received():
    """The fill path must not discard the accounting outcome."""
    import inspect

    from execution.trade_executor import TradeExecutor

    src = inspect.getsource(TradeExecutor._execute_open)
    assert "_acct_state, _acct_error = self._post_trade_to_ledger(" in src
    assert "accounting_state=_acct_state" in src
    assert "accounting_error=_acct_error" in src


def test_the_message_does_not_read_as_success_when_the_ledger_failed():
    """A caller reading only `message` must not conclude the books are right."""
    import inspect

    from execution.trade_executor import TradeExecutor

    src = inspect.getsource(TradeExecutor._execute_open)
    assert "NOT recorded in the authoritative ledger" in src


def test_the_state_is_bound_before_any_early_return():
    """A rejected order must not raise UnboundLocalError.

    An earlier version declared the state inside the filled/partial branch while
    the return statement sat outside it, so every routine rejection crashed. That
    is a worse failure than the one being fixed, and it only surfaced because the
    existing executor suite covered the rejection path.
    """
    import inspect

    from execution.trade_executor import TradeExecutor

    src = inspect.getsource(TradeExecutor._execute_open)
    decl = src.index("_acct_state: AccountingState =")
    # There are TWO such branches: the first parses the fill, the second guards the
    # ledger post. The binding must precede the one that leads to the ledger call.
    branch = src.rindex('if order_status in ("filled", "partial"):')
    assert decl < branch, "the accounting state is not bound before the ledger branch"
