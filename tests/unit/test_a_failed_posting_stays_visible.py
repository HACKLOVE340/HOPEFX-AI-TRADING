"""A fill whose ledger posting failed was invisible to the scan built to find it.

`record_fill_in_one_transaction` rolls the local row back when the ledger cannot
post. That behaviour is right — a row saying "booked" next to a ledger that does
not contain it is worse than no row at all, because consensus downstream treats the
row as truth. The caller is told `unconfirmed`, and the REST layer reports it.

But the rollback leaves NOTHING, and `find_unresolved_fills` looked in exactly three
places: open local trades, the order-intent journal, and broker-reported fills
against ledger postings. A fill whose posting failed appears in none of them. It
had no row (rolled back), no intent row (it was past intent), and no ledger postings
to be missing against.

Measured before this was fixed:

    post status       : unconfirmed
    unresolved entries: 0
    ord-FAILED found  : False
    complete          : False

So the system was honest in the return value and silent in every durable record.
`complete: False` said *something* was unmeasured, but nothing named the order, and
an operator reading `unresolved: []` would reasonably conclude there was nothing to
chase. Recovering it relied on someone noticing the log line.

This file pins the fix: the failure writes a durable trace OUTSIDE the transaction
that rolled back, and the scan reads it as a fourth signal.

`--id F270`
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

REPO = Path(__file__).resolve().parents[2]

#: The real ledger-posting function, captured by `broken_ledger` so a test can put
#: the ledger back mid-test to simulate an outage ending.
_REAL_POST_FILL = None
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))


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


@pytest.fixture()
def broken_ledger(monkeypatch):
    """Make the ledger step raise, after the fill row is written."""
    import finance.fill_posting as fp
    import finance.posting_spec as ps

    global _REAL_POST_FILL
    _REAL_POST_FILL = ps.post_fill

    def boom(*args, **kwargs):
        raise RuntimeError("ledger unavailable")

    monkeypatch.setattr(ps, "post_fill", boom)
    if hasattr(fp, "post_fill"):
        monkeypatch.setattr(fp, "post_fill", boom)
    yield
    # `real` was never defined here (F821), so this teardown raised NameError
    # whenever `finance.fill_posting` re-exports `post_fill`. The saved original
    # is `_REAL_POST_FILL`; monkeypatch also undoes both setattrs afterwards.
    if hasattr(fp, "post_fill"):
        fp.post_fill = _REAL_POST_FILL


def _post(session_factory, order_ref="ord-1", **overrides):
    from finance.fill_posting import record_fill_in_one_transaction

    kwargs = {
        "order_ref": order_ref,
        "account_id": "acct-1",
        "symbol": "XAUUSD",
        "side": "buy",
        "quantity": 1.0,
        "price": 2000.0,
        "session_factory": session_factory,
    }
    kwargs.update(overrides)
    return record_fill_in_one_transaction(**kwargs)


# ---------------------------------------------------------------------------
# The trace is written when, and only when, the posting fails
# ---------------------------------------------------------------------------


def test_a_successful_post_leaves_no_trace(session_factory, trace):
    status, detail = _post(session_factory)
    assert status == "posted", f"the clean path did not post: {detail}"
    assert not trace.exists() or trace.read_text().strip() == ""


def test_a_failed_post_leaves_a_trace(session_factory, trace, broken_ledger):
    status, detail = _post(session_factory, order_ref="ord-FAILED")
    assert status == "unconfirmed"
    assert trace.exists(), "an unconfirmed fill left no durable trace at all"

    records = [json.loads(line) for line in trace.read_text().splitlines() if line.strip()]
    assert len(records) == 1
    assert records[0]["order_ref"] == "ord-FAILED"
    assert records[0]["symbol"] == "XAUUSD"
    assert "ledger unavailable" in records[0]["reason"]


def test_the_trace_records_enough_to_recover_the_fill(session_factory, trace, broken_ledger):
    """A trace that cannot be turned back into a posting is not recoverable."""
    _post(session_factory, order_ref="ord-R")
    record = json.loads(trace.read_text().splitlines()[0])
    for field in ("order_ref", "account_id", "symbol", "side", "quantity", "price", "reason"):
        assert record.get(field) is not None, f"the trace omits {field}, so it cannot be re-posted"


def test_a_failed_trace_write_is_reported_not_silent(session_factory, monkeypatch, tmp_path):
    """If even the trace fails, the caller must still say `unconfirmed`."""
    import finance.fill_posting as fp

    monkeypatch.setenv("HOPEFX_UNCONFIRMED_FILLS_PATH", "/proc/nonexistent/trace.jsonl")
    monkeypatch.setattr(
        "finance.posting_spec.post_fill",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("ledger down")),
    )
    if hasattr(fp, "post_fill"):
        monkeypatch.setattr(fp, "post_fill", fp.post_fill)
    status, _ = _post(session_factory, order_ref="ord-NOTRACE")
    assert status == "unconfirmed"


# ---------------------------------------------------------------------------
# The scan finds it — which is the whole point
# ---------------------------------------------------------------------------


def test_the_scan_reports_a_failed_posting_as_unresolved(session_factory, trace, broken_ledger):
    from finance.reconciliation import ReconciliationService

    _post(session_factory, order_ref="ord-FAILED")

    report = ReconciliationService(session_factory=session_factory).find_unresolved_fills(account_id="acct-1")
    refs = {entry.get("order_ref") for entry in report["unresolved"]}
    assert "ord-FAILED" in refs, (
        f"a fill the venue executed and the books never recorded is not in the unresolved list. Found: {sorted(refs)}"
    )
    entry = next(e for e in report["unresolved"] if e["order_ref"] == "ord-FAILED")
    assert entry["signal"] == "unconfirmed_fill_posting"
    assert "ledger" in entry["note"].lower()


def test_the_scan_signal_is_reported_as_measured(session_factory, trace):
    from finance.reconciliation import ReconciliationService

    report = ReconciliationService(session_factory=session_factory).find_unresolved_fills(account_id="acct-1")
    assert report["signals"]["unconfirmed_fill_posting"] == "measured", (
        "the unconfirmed-fill signal did not run, so 'no unresolved fills' does not mean clean"
    )


def test_a_different_account_does_not_see_the_trace(session_factory, trace, broken_ledger):
    from finance.reconciliation import ReconciliationService

    _post(session_factory, order_ref="ord-A", account_id="acct-1")
    report = ReconciliationService(session_factory=session_factory).find_unresolved_fills(account_id="acct-2")
    assert not any(e.get("order_ref") == "ord-A" for e in report["unresolved"])


def test_an_unparseable_trace_line_is_reported_not_treated_as_absent(trace):
    from finance.fill_posting import read_unconfirmed_fills

    trace.parent.mkdir(parents=True, exist_ok=True)
    trace.write_text('{"order_ref": "ok", "account_id": "acct-1"}\nNOT JSON AT ALL\n')
    records = read_unconfirmed_fills("acct-1")
    assert len(records) == 1, "a torn line made the readable traces disappear"
    assert records[0]["order_ref"] == "ok"


# ---------------------------------------------------------------------------
# The rolled-back row must stay rolled back
# ---------------------------------------------------------------------------


def test_the_local_row_is_still_rolled_back(session_factory, trace, broken_ledger):
    """The trace is an addition, not a reason to keep the half-written row."""
    from database.models import Trade

    _post(session_factory, order_ref="ord-ROLLBACK")
    session = session_factory()
    try:
        rows = session.query(Trade).all()
        assert not [r for r in rows if getattr(r, "client_order_id", None) == "ord-ROLLBACK"], (
            "a trade row survived a failed posting; the books now say 'booked' with no ledger entry"
        )
    finally:
        session.close()


# ---------------------------------------------------------------------------
# A discrepancy list that cannot shrink is not a reconciliation
#
# The trace was append-only at first: once a fill failed to post it stayed
# "unresolved" forever, even after `recover_fill` posted it. An operator closes an
# item and the report still lists it, so the report stops being read — which is
# the same end state as not recording it at all.
# ---------------------------------------------------------------------------


def test_a_recovered_posting_stops_being_unresolved(session_factory, trace, broken_ledger):
    from finance.fill_posting import read_unconfirmed_fills, resolve_unconfirmed_fill

    assert _post(session_factory, order_ref="ord-RECOVER")[0] == "unconfirmed"
    assert len(read_unconfirmed_fills("acct-1")) == 1

    assert resolve_unconfirmed_fill(
        order_ref="ord-RECOVER",
        account_id="acct-1",
        resolved_by="operator@example.test",
        source="broker statement",
    )
    assert read_unconfirmed_fills("acct-1") == []


def test_resolving_one_fill_leaves_the_others_unresolved(session_factory, trace, broken_ledger):
    from finance.fill_posting import read_unconfirmed_fills, resolve_unconfirmed_fill

    for ref in ("ord-A", "ord-B"):
        _post(session_factory, order_ref=ref)
    resolve_unconfirmed_fill(order_ref="ord-A", account_id="acct-1", resolved_by="op@x.test", source="stmt")
    remaining = [r["order_ref"] for r in read_unconfirmed_fills("acct-1")]
    assert remaining == ["ord-B"], remaining


def test_resolution_is_scoped_to_its_account(session_factory, trace, broken_ledger):
    """Two accounts can use the same order ref. Resolving one must not clear the other."""
    from finance.fill_posting import read_unconfirmed_fills, resolve_unconfirmed_fill

    for account in ("acct-1", "acct-2"):
        _post(session_factory, order_ref="ord-SAME", account_id=account)
    resolve_unconfirmed_fill(order_ref="ord-SAME", account_id="acct-1", resolved_by="op@x.test", source="stmt")
    assert read_unconfirmed_fills("acct-1") == []
    assert len(read_unconfirmed_fills("acct-2")) == 1


def test_an_unattributed_resolution_is_refused(trace):
    """A discrepancy that clears itself with no signature is indistinguishable from a deletion."""
    from finance.fill_posting import resolve_unconfirmed_fill

    with pytest.raises(ValueError, match="resolved_by"):
        resolve_unconfirmed_fill(order_ref="ord-X", account_id="acct-1", resolved_by="", source="stmt")
    with pytest.raises(ValueError, match="source"):
        resolve_unconfirmed_fill(order_ref="ord-X", account_id="acct-1", resolved_by="op@x.test", source="")


def test_the_trace_keeps_the_failure_after_it_is_resolved(trace):
    """Resolution ADDS a line; it does not delete the record of the failure."""
    from finance.fill_posting import _record_unconfirmed_fill, resolve_unconfirmed_fill
    from finance.fill_posting import unconfirmed_fill_path

    _record_unconfirmed_fill(
        order_ref="ord-HIST",
        account_id="acct-1",
        symbol="XAUUSD",
        side="buy",
        quantity=1.0,
        price=2000.0,
        reason="RuntimeError: ledger down",
    )
    resolve_unconfirmed_fill(order_ref="ord-HIST", account_id="acct-1", resolved_by="op@x.test", source="stmt")
    text = unconfirmed_fill_path().read_text(encoding="utf-8")
    assert "unconfirmed_fill_posting" in text
    assert "unconfirmed_fill_resolved" in text
    assert text.index("unconfirmed_fill_posting") < text.index("unconfirmed_fill_resolved")


def test_recovering_a_fill_clears_its_trace(session_factory, trace, broken_ledger, monkeypatch):
    """The full loop: fail to post, then recover, and the item closes.

    This is the mutation that first survived: `recover_fill` was wired to resolve
    the trace, but nothing asserted it, so the resolution could be switched off with
    every test still green.

    `record_fill_in_one_transaction` is stubbed to return `posted` here rather than
    driving a real second posting: the ledger transaction resolves its own database
    from the process-wide factory, which is a different database from this fixture's
    (the same trap `test_recovery_of_unresolved_fills.py` documents). What is under
    test is the CONTRACT between a successful recovery and the trace, not the
    posting machinery, which the recovery suite already covers against a migrated
    database.
    """
    from finance.fill_posting import read_unconfirmed_fills
    from finance.reconciliation import ReconciliationService

    assert _post(session_factory, order_ref="ord-LOOP")[0] == "unconfirmed"
    assert len(read_unconfirmed_fills("acct-1")) == 1

    import finance.fill_posting as fp

    monkeypatch.setattr(fp, "record_fill_in_one_transaction", lambda **kw: ("posted", None))
    svc = ReconciliationService(session_factory=session_factory, intent_reader=lambda: [])
    result = svc.recover_fill(
        order_ref="ord-LOOP",
        account_id="acct-1",
        symbol="XAUUSD",
        side="buy",
        quantity=1.0,
        price=2000.0,
        recovered_by="operator@example.test",
        source="broker statement",
    )
    assert result["accounting_state"] == "posted", result
    assert result["trace_resolved"] is True, result

    assert read_unconfirmed_fills("acct-1") == [], "the resolved fill is still reported unresolved"
    report = svc.find_unresolved_fills(account_id="acct-1")
    assert "unconfirmed_fill_posting" not in {e["signal"] for e in report["unresolved"]}


def test_a_failed_recovery_leaves_the_trace_open(session_factory, trace, broken_ledger, monkeypatch):
    """The complement: if the replay does not post, the item must stay on the list."""
    from finance.fill_posting import read_unconfirmed_fills
    from finance.reconciliation import ReconciliationService

    assert _post(session_factory, order_ref="ord-STILLOPEN")[0] == "unconfirmed"

    import finance.fill_posting as fp

    monkeypatch.setattr(fp, "record_fill_in_one_transaction", lambda **kw: ("unconfirmed", "ledger still down"))
    svc = ReconciliationService(session_factory=session_factory, intent_reader=lambda: [])
    result = svc.recover_fill(
        order_ref="ord-STILLOPEN",
        account_id="acct-1",
        symbol="XAUUSD",
        side="buy",
        quantity=1.0,
        price=2000.0,
        recovered_by="operator@example.test",
        source="broker statement",
    )
    assert result["accounting_state"] == "unconfirmed"
    assert "trace_resolved" not in result
    remaining = [r["order_ref"] for r in read_unconfirmed_fills("acct-1")]
    assert remaining == ["ord-STILLOPEN"], remaining
