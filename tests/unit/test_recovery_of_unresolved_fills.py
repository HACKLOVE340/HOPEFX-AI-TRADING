# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""An unconfirmed fill must be recoverable, and the recovery must be auditable.

Every write path can end in one honest state: the broker filled and the books
could not record it. The executor reports `unconfirmed`, the REST routes report
`accounting_state: unconfirmed`, and the atomic writer rolls both the row and the
posting back. None of that RECOVERS anything — it only refuses to lie. Before
this existed an unconfirmed fill stayed unconfirmed for ever.

What the recovery must not become:

* a silent background mutation of the authoritative record — it requires a named
  operator and a stated source;
* a double post — replaying the same fill twice must not double the book;
* a false "resolved" — a recovery that could not post must say so and leave the
  fill unconfirmed.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

pytestmark = pytest.mark.unit

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture()
def service(tmp_path, monkeypatch):
    from finance.reconciliation import ReconciliationService

    url = f"sqlite:///{tmp_path / 'recovery.db'}"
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

    @event.listens_for(engine, "connect")
    def _fk(dbapi_conn, _rec):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    # The atomic writer defaults to the process-wide SessionLocal, which points
    # at hopefx.db — a DIFFERENT database from this fixture's. Point it at the
    # same one, or the test "fails" for the wrong reason (the open was written
    # somewhere the close cannot see).
    from finance import fill_posting

    # The unconfirmed-fill trace is a real file on disk. Left at its default it is
    # SHARED between tests and between runs: one test's failed posting stayed
    # visible to every later test in the session, which is how
    # `test_a_complete_scan_says_so` started failing for a reason that had nothing
    # to do with the code under test. Point it into the test's own directory.
    monkeypatch.setenv("HOPEFX_UNCONFIRMED_FILLS_PATH", str(tmp_path / "unconfirmed.jsonl"))

    sf = sessionmaker(bind=engine)
    original = fill_posting._default_session_factory
    fill_posting._default_session_factory = lambda: sf
    try:
        yield ReconciliationService(session_factory=sf, intent_reader=None), sf
    finally:
        fill_posting._default_session_factory = original


def _open_a_trade(sf, *, ref, account="acct-1"):
    from finance.fill_posting import record_fill_in_one_transaction

    state, error = record_fill_in_one_transaction(
        order_ref=ref,
        account_id=account,
        symbol="XAUUSD",
        side="BUY",
        quantity=1.0,
        price=2000.0,
        session_factory=sf,
    )
    assert state == "posted", error


def test_a_close_the_books_missed_can_be_found_and_recovered(service):
    svc, sf = service
    _open_a_trade(sf, ref="pos-1")

    report = svc.find_unresolved_fills(account_id="acct-1")
    # The Redis journal is not available in this harness. That is REPORTED, not
    # silently read as clean, and the database signal is still returned — which
    # is the whole reason this returns a report rather than a list.
    assert report["signals"]["local_open_trade"] == "measured"
    assert report["complete"] is False, "an unmeasured journal must not let the scan claim completeness"
    open_rows = [f for f in report["unresolved"] if f["signal"] == "local_open_trade"]
    assert open_rows, "an open trade with no recorded close was not found"

    result = svc.recover_fill(
        order_ref="pos-1",
        account_id="acct-1",
        symbol="XAUUSD",
        side="SELL",
        quantity=1.0,
        price=2010.0,
        realized_pnl=10.0,
        entry_price=2000.0,
        entry_type="trade_close",
        recovered_by="operator@example.test",
        source="broker statement 2026-11-18",
    )

    assert result["accounting_state"] == "posted", result["error"]
    assert result["recovered_by"] == "operator@example.test"

    from database.models import Trade

    session = sf()
    try:
        trade = session.query(Trade).filter(Trade.client_order_id == "pos-1").first()
        assert trade is not None
        assert not trade.is_open, "the recovered close did not close the position"
        assert float(trade.realized_pnl) == pytest.approx(10.0)
    finally:
        session.close()


def test_replaying_the_same_recovery_does_not_double_post(service):
    svc, sf = service
    _open_a_trade(sf, ref="pos-2")
    kwargs = dict(
        order_ref="pos-2",
        account_id="acct-1",
        symbol="XAUUSD",
        side="SELL",
        quantity=1.0,
        price=2010.0,
        realized_pnl=10.0,
        entry_price=2000.0,
        entry_type="trade_close",
        recovered_by="operator@example.test",
        source="broker statement",
    )
    first = svc.recover_fill(**kwargs)
    second = svc.recover_fill(**kwargs)
    assert first["accounting_state"] == "posted", first["error"]
    # The second run must ADMIT it did nothing. Reporting "posted" again would
    # claim work that did not happen, which is the failure this project forbids.
    assert second["accounting_state"] == "already_posted", second["error"]

    from database.models import Trade

    session = sf()
    try:
        # One position, closed once: the realised P&L is 10.0, not 20.0.
        trade = session.query(Trade).filter(Trade.client_order_id == "pos-2").first()
        assert float(trade.realized_pnl) == pytest.approx(10.0), (
            "the replay double-counted the recovered P&L"
        )
        assert float(trade.exit_quantity) == pytest.approx(1.0), (
            "the replay closed the position twice"
        )
    finally:
        session.close()


def test_an_unattributed_recovery_is_refused(service):
    """Replaying a fill with no operator and no source is indistinguishable from invention."""
    from finance.reconciliation import ReconciliationError

    svc, sf = service
    _open_a_trade(sf, ref="pos-3")

    with pytest.raises(ReconciliationError) as caught:
        svc.recover_fill(
            order_ref="pos-3",
            account_id="acct-1",
            symbol="XAUUSD",
            side="SELL",
            quantity=1.0,
            price=2010.0,
            entry_type="trade_close",
            recovered_by="",
            source="",
        )
    assert "unattributed" in str(caught.value).lower() or "requires" in str(caught.value).lower()


def test_an_unavailable_journal_is_reported_not_called_clean(service):
    """An unmeasured journal must not read as 'no unresolved fills'.

    This is rule 2 of the register — an unmeasured value is absent, never zero —
    applied to the recovery path itself. Two ways to get this wrong, and the code
    has been wrong in both: a dead reference that silently finds nothing for
    ever, and a raise that makes recovery unusable exactly when Redis is down.
    The report's `complete` flag is what distinguishes "nothing was found" from
    "nothing was looked for".
    """
    svc, sf = service
    # The fixture builds the service with NO reader, which is the real
    # deployment shape when the executor is not running.
    report = svc.find_unresolved_fills(account_id="acct-1")
    assert report["complete"] is False
    assert "NOT MEASURED" in report["signals"]["pending_order_intent"]
    assert "only meaningful when `complete` is true" in report["note"]


def test_a_complete_scan_says_so(service):
    """The complement: when every signal ran, the report must be willing to say so."""
    from finance.reconciliation import ReconciliationService

    svc, sf = service
    with_reader = ReconciliationService(
        session_factory=svc._session_factory, intent_reader=lambda: []
    )
    report = with_reader.find_unresolved_fills(account_id="acct-1")
    assert report["unresolved"] == []
    assert report["complete"] is True, report["signals"]
    assert all(v == "measured" for v in report["signals"].values())


def test_recovery_refuses_an_order_that_was_never_opened(service):
    """Closing something we never opened is a data-integrity fault, not an entry."""
    svc, sf = service
    result = svc.recover_fill(
        order_ref="never-existed",
        account_id="acct-1",
        symbol="XAUUSD",
        side="SELL",
        quantity=1.0,
        price=2010.0,
        realized_pnl=10.0,
        entry_price=2000.0,
        entry_type="trade_close",
        recovered_by="operator@example.test",
        source="broker statement",
    )
    assert result["accounting_state"] == "unconfirmed"
    assert "never opened" in (result["error"] or "") or "no open trade" in (result["error"] or "")


def test_a_risk_manager_with_no_figures_is_unmeasurable_not_zero():
    """A missing equity must not become 0.0 and then reconcile against a broker.

    The fallback chain ended at a literal `0.0`, so a risk manager exposing none
    of its three equity spellings produced an equity of zero. Zero reconciles
    against a near-zero broker balance as a MATCH — a clean result computed from
    a figure nobody measured — and against a funded account as a real
    discrepancy. Neither is honest, so the cycle is now skipped instead.

    This is rule 2 of the register applied to reconciliation: an unmeasured value
    is absent, never zero.
    """
    import ast
    import inspect

    from finance import reconciliation

    src = inspect.getsource(reconciliation)
    node = next(
        n
        for n in ast.walk(ast.parse(src))
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "run_forever"
    )
    body = ast.get_source_segment(src, node) or ""

    # The fallback must TERMINATE AT None. A first version of this test searched
    # the wrong slice of the function and passed with `0.0` restored — a probe
    # that cannot fail is not a probe, so it now reads the exact expression.
    assert 'next((v for v in _equity_candidates if v is not None), None)' in body, (
        "the equity fallback chain no longer terminates at None; a missing figure can become 0.0 "
        "and reconcile as a clean match against a near-zero broker balance"
    )
    assert "exposes no equity/balance figure" in body, (
        "an unmeasurable risk manager is not reported as such"
    )
    # And nothing may re-introduce a numeric default on that path.
    equity_region = body[body.index("_equity_candidates") : body.index("exposes no equity")]
    assert "0.0" not in equity_region, f"a literal numeric default is back in the equity fallback: {equity_region!r}"
