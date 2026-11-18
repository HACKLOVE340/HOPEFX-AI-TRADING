# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The fill record and its ledger postings share one transaction.

Owner decision: a ledger failure must roll the fill record back and the order
must report `unconfirmed`, not success.

The defect this replaces: the fill row was written, the ledger post was attempted
separately, and a failure left a local record saying "this fill is booked" beside
a ledger that did not contain it. That pair is worse than no record, because
every consumer treats the local row as truth.

What the guarantee can and cannot mean — stated because it bounds the claim
----------------------------------------------------------------------------
The broker has ALREADY filled by the time this runs. No local transaction can
un-execute a fill at a venue. What rolls back is the local RECORD, leaving a
state that says "this happened at the broker and we have not accounted for it" —
which is precisely what reconciliation exists to chase and what the caller now
reports. Claiming more than that would be the kind of overstatement this whole
body of work is meant to remove.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

pytestmark = pytest.mark.unit

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture()
def factory(tmp_path):
    url = f"sqlite:///{tmp_path / 'atomic.db'}"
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

    return engine, sessionmaker(bind=engine)


def _fund(engine):
    from decimal import Decimal

    from finance.ledger import LedgerService

    service = LedgerService(session_factory=sessionmaker(bind=engine))
    service.create_transaction(
        account_id="t1",
        idempotency_key="dep",
        entries=[
            {"entry_type": "debit", "amount": Decimal("100000"), "ledger_account": "deposits"},
            {"entry_type": "credit", "amount": Decimal("100000"), "ledger_account": "trading_capital"},
        ],
    )
    return service


def _post(sf, **kw):
    from finance.fill_posting import record_fill_in_one_transaction

    args = {
        "order_ref": "o1",
        "account_id": "t1",
        "symbol": "XAUUSD",
        "side": "BUY",
        "quantity": 1.0,
        "price": 1500.0,
        "session_factory": sf,
    }
    args.update(kw)
    return record_fill_in_one_transaction(**args)


def _fill_rows(sf, ref="o1"):
    from database.models import Trade

    session = sf()
    try:
        return session.query(Trade).filter(Trade.client_order_id == ref).count()
    finally:
        session.close()


# ── the success path ─────────────────────────────────────────────────────────

def test_a_successful_post_writes_both_the_fill_and_the_ledger(factory):
    engine, sf = factory
    _fund(engine)
    state, error = _post(sf)
    assert state == "posted", error
    assert _fill_rows(sf) == 1, "the local fill record is missing"
    from finance.ledger import LedgerService

    service = LedgerService(session_factory=sf)
    assert service.get_account_balance("t1", ledger_account="position_margin") == 1500


def test_the_fill_record_carries_the_order_reference(factory):
    engine, sf = factory
    _fund(engine)
    _post(sf, order_ref="abc123")
    assert _fill_rows(sf, "abc123") == 1


# ── the failure path, which is the whole point ───────────────────────────────

def test_a_ledger_failure_rolls_the_fill_record_back(factory):
    """THE core assertion of the same-transaction design.

    Before this, the fill row stayed and the ledger post did not. A local record
    claiming a booked fill that the books do not contain is the split state that
    makes reconciliation impossible to reason about.
    """
    engine, sf = factory
    _fund(engine)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE ledger_entries"))

    state, error = _post(sf, order_ref="oFAIL")

    assert state == "unconfirmed"
    assert error is not None
    assert _fill_rows(sf, "oFAIL") == 0, "the fill record survived a failed ledger post"


def test_the_rolled_back_post_leaves_no_orphan_transaction(factory):
    """The ledger row must not be committed on a connection the rollback cannot reach.

    This was a REAL bug in the first implementation: the ledger service was given
    a session FACTORY, so it opened its own connection and committed there. The
    rollback then undid the fill row and left the postings committed — the exact
    split state, produced by the code meant to prevent it. Measured: margin 1,500
    with zero fill rows.
    """
    engine, sf = factory
    _fund(engine)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE ledger_entries"))

    _post(sf, order_ref="oORPHAN")

    session = sf()
    try:
        from database.models import LedgerTransaction

        count = session.query(LedgerTransaction).count()
    finally:
        session.close()
    # No postings reached the book beyond the funding pair, so nothing was
    # committed behind the rollback's back.
    assert count == 1, f"an orphan ledger transaction survived the rollback (count={count})"


def test_an_unbooked_fill_is_never_reported_as_posted(factory):
    engine, sf = factory
    _fund(engine)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE ledger_entries"))
    state, _ = _post(sf, order_ref="oBAD")
    assert state != "posted"


def test_a_missing_order_reference_is_refused(factory):
    """Without a reference the fill cannot be bound to a ledger post."""
    engine, sf = factory
    _fund(engine)
    state, error = _post(sf, order_ref="")
    assert state == "unconfirmed"
    assert "reference" in (error or "")
    assert _fill_rows(sf, "") == 0


def test_a_fill_insert_failure_also_rolls_back_the_ledger_post(factory):
    """The other direction, and the only case that can actually tell the designs apart.

    If the ledger post fails, a shared transaction and a separate one both leave
    nothing behind — so that scenario cannot distinguish them. The discriminating
    case is a ledger post that SUCCEEDS while the fill insert FAILS. With one
    shared transaction the successful postings disappear with the failed insert;
    with a separate connection they are already committed and survive as an
    orphan, which is the split state in mirror image.

    Forced here by occupying the trade_id primary key, so the ledger write lands
    first and the fill insert then violates the constraint.
    """
    from database.models import Trade, TradeStatus

    engine, sf = factory
    _fund(engine)

    session = sf()
    try:
        session.add(
            Trade(
                trade_id="oCLASH",
                client_order_id="occupier",
                symbol="XAUUSD",
                side="BUY",
                entry_price=1.0,
                entry_quantity=1.0,
                size=1.0,
                status=TradeStatus.OPEN,
            )
        )
        session.commit()
    finally:
        session.close()

    state, error = _post(sf, order_ref="oCLASH")

    assert state == "unconfirmed", "a fill that could not be recorded must not report posted"
    assert error is not None

    session = sf()
    try:
        from database.models import LedgerTransaction

        ledger_rows = session.query(LedgerTransaction).count()
        fills = session.query(Trade).filter(Trade.client_order_id == "oCLASH").count()
    finally:
        session.close()

    assert fills == 0
    assert ledger_rows == 1, (
        f"the ledger post committed while the fill insert failed — orphan rows ({ledger_rows})"
    )


# ── the boundary is honestly described ───────────────────────────────────────

def test_the_module_states_what_the_transaction_cannot_do():
    """The broker filled before this runs; no local txn can undo that."""
    import inspect

    from finance import fill_posting

    doc = inspect.getdoc(fill_posting.record_fill_in_one_transaction) or ""
    assert "already filled" in doc
    assert "cannot un-execute" in doc or "un-execute" in doc
    # Normalise the docstring: it wraps, so the phrase spans a newline.
    flat = " ".join(doc.split()).lower()
    assert "local record" in flat


def test_both_paths_still_shallow_the_shared_spec():
    """The atomic path must not fork a second set of postings."""
    import inspect

    from finance import fill_posting

    src = inspect.getsource(fill_posting.record_fill_in_one_transaction)
    assert "post_fill(" in src, "the atomic path reimplemented the postings"
    assert "from finance.posting_spec import" in src, (
        "the atomic path does not use the shared posting spec"
    )


def test_there_is_exactly_one_definition_of_the_postings():
    """A second copy is how the routes diverge again.

    There used to be an `execution/accounting_bridge` facade re-exporting these.
    Once both routes moved to the atomic writer nothing imported it, and
    `gate_e_dead_files` was right to fail it — a module kept "for compatibility"
    with no importers is a place for a second definition to grow.
    """
    import inspect

    from finance import posting_spec

    src = inspect.getsource(posting_spec)
    assert "def post_fill(" in src
    repo = __import__("pathlib").Path(__file__).resolve().parents[2]
    assert not (repo / "execution" / "accounting_bridge.py").exists(), (
        "a second posting module has reappeared"
    )


def test_the_layering_gate_permits_every_edge_used():
    """finance must not import execution; the postings live in finance for that reason."""
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, "scripts/ci/gate_package_ownership.py"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
