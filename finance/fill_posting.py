# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The fill record and its ledger postings, written in one transaction.

Why this lives in `finance` and not in `execution`
--------------------------------------------------
`package_register.toml` records the reviewed import graph, and `execution` may
not import `database`. That is not bureaucracy: the fill row is a financial
record, and the transaction that owns it has to be owned by the layer that owns
the books. Putting it in `execution` produced a real gate failure the moment it
was written (`gate_package_ownership`: execution -> database is not allowed), and
the correct response to a layering gate is to move the code, not to add the edge.

`finance.posting_spec.post_fill` is the single spec of the postings
and is deliberately dependency-free, so both routes still share one definition.
"""

from __future__ import annotations

import logging
import math
from datetime import UTC, datetime
from typing import Any

from pathlib import Path

__all__ = [
    "record_fill_in_one_transaction",
    "resolve_trade_account_pk",
    "read_unconfirmed_fills",
    "resolve_unconfirmed_fill",
    "trace_unconfirmed_fill",
    "unconfirmed_fill_path",
]

logger = logging.getLogger(__name__)


#: Where unconfirmed fills are written. A fill that the venue executed but the
#: books could not record leaves a line HERE, outside the transaction that rolled
#: back — otherwise nothing at all survives, and `find_unresolved_fills` has
#: nothing to find.
#:
#: This file is the one durable trace of a real event the database refused. It is
#: written with the same atomic discipline as campaign state: temp file, fsync,
#: rename. If even this write fails, the caller's `unconfirmed` return is the only
#: signal left, and the log line says so.
def unconfirmed_fill_path() -> Path:
    import os

    override = os.getenv("HOPEFX_UNCONFIRMED_FILLS_PATH")
    if override:
        return Path(override)
    return Path(os.getenv("HOPEFX_STATE_DIR", "var/state")) / "unconfirmed_fills.jsonl"


def _is_finite_number(value: Any) -> bool:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(number)


def _record_unconfirmed_fill(
    *,
    order_ref: str,
    account_id: str,
    symbol: str,
    side: str,
    quantity: float,
    price: float,
    reason: str,
    session_factory: Any = None,
) -> bool:
    """Append one JSON line describing a fill the books could not record.

    With *session_factory*, the same trace (same `trace_id`) is ALSO inserted into
    `unconfirmed_fill_traces`, in its own session, AFTER the file line: the file is
    the trace that survives a database that cannot be written, and the table is
    what makes the trace visible to reconciliation on another host. Returns
    whether at least one durable trace exists.

    Returns whether the trace was written. False means the only remaining signal
    is the value the caller returns, so it says so in the log rather than leaving
    an operator to assume a trace exists.
    """
    import json
    import os
    import uuid

    path = unconfirmed_fill_path()
    record = {
        "order_ref": order_ref,
        "account_id": account_id,
        "symbol": symbol,
        "side": side,
        "quantity": quantity,
        "price": price,
        "reason": reason,
        "recorded_at": datetime.now(UTC).isoformat(),
        # The trace's own identity. A fill with no order reference has nothing
        # else that tells two of them apart, and resolving one must not clear
        # the other; see `resolve_unconfirmed_fill(trace_id=...)`.
        "trace_id": uuid.uuid4().hex,
        "signal": "unconfirmed_fill_posting",
    }
    try:
        # Built INSIDE the try. Outside it, one field json cannot encode raised
        # TypeError from the failure handler of `record_fill_in_one_transaction`,
        # after the venue had filled: no trace, no `unconfirmed` return, and the
        # executor lost the fill result. `Decimal` is such a field. `default=str`
        # keeps a Decimal exact ("3300.25"), the form an operator reposts from;
        # anything else json cannot encode is recorded by its text, not dropped.
        line = json.dumps(record, sort_keys=True, default=str) + "\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        # Rewrite-then-rename would lose concurrent appends, so this appends in
        # place and fsyncs. A torn final line is tolerated by the reader below.
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())
        file_ok = True
    except Exception as exc:
        file_ok = False
        logger.error(
            "COULD NOT write the unconfirmed-fill trace file for %s: %s.",
            order_ref,
            exc,
        )
    db_ok = _record_unconfirmed_fill_row(record, session_factory) if session_factory is not None else False
    if not (file_ok or db_ok):
        logger.error(
            "COULD NOT RECORD an unconfirmed fill for %s. The venue executed this trade and "
            "no durable trace now exists; reconcile against the venue statement.",
            order_ref,
        )
    return file_ok or db_ok


def _record_unconfirmed_fill_row(record: dict[str, Any], session_factory: Any) -> bool:
    """Insert the database copy of one trace. Best effort: returns whether it was written."""
    try:
        from database.models import UnconfirmedFillTrace

        session = session_factory()
        try:
            session.add(
                UnconfirmedFillTrace(
                    trace_id=record["trace_id"],
                    account_id=str(record["account_id"]),
                    order_ref=str(record.get("order_ref") or ""),
                    symbol=record.get("symbol"),
                    side=record.get("side"),
                    quantity=None if record.get("quantity") is None else str(record["quantity"]),
                    price=None if record.get("price") is None else str(record["price"]),
                    reason=record.get("reason"),
                    recorded_at=datetime.fromisoformat(record["recorded_at"]),
                )
            )
            session.commit()
            return True
        finally:
            session.close()
    except Exception as exc:
        logger.warning(
            "unconfirmed fill %s: the database copy of its trace was not written (%s); "
            "only this host's trace file holds it",
            record.get("order_ref"),
            exc,
        )
        return False


def _unconfirmed_fill_rows(session_factory: Any, account_id: str | None) -> list[Any]:
    """Every database trace row, for one account or all. Raises if it cannot be read."""
    from database.models import UnconfirmedFillTrace

    session = session_factory()
    try:
        query = session.query(UnconfirmedFillTrace)
        if account_id is not None:
            query = query.filter(UnconfirmedFillTrace.account_id == str(account_id))
        rows = query.all()
        session.expunge_all()
        return rows
    finally:
        session.close()


def read_unconfirmed_fills(account_id: str | None = None, session_factory: Any = None) -> list[dict[str, Any]]:
    """Unconfirmed fills recorded by :func:`_record_unconfirmed_fill`, minus resolved ones.

    With *session_factory*, the database copies (`unconfirmed_fill_traces`) are
    read as well and merged by `trace_id`, so a trace written on another host is
    listed, and a resolution recorded in either source clears it. A database that
    cannot be read RAISES rather than being treated as empty.

    A malformed line is SKIPPED and reported, never treated as absent: a trace file
    that cannot be parsed is evidence of a problem, not evidence of no problem.

    THE TRACE IS A LEDGER, NOT A LOG. A fill that was later posted by
    :meth:`ReconciliationService.recover_fill` gets a `resolve_unconfirmed_fill`
    line, and that order drops out of this list. Before that existed, the trace was
    append-only: a recovered fill stayed "unresolved" forever, so the report could
    only grow and an operator could never close an item. A discrepancy list that
    cannot shrink is not a reconciliation, and the honest response to it is to stop
    reading it — which is the failure this whole finding is about.
    """
    import json

    path = unconfirmed_fill_path()
    resolved: set[tuple[str, str]] = set()
    resolved_ids: set[str] = set()
    pending: list[dict[str, Any]] = []
    # Database copies: used only for traces this host's file does not hold (the
    # file line keeps the exact values that were traced).
    db_pending: list[dict[str, Any]] = []
    if session_factory is not None:
        for row in _unconfirmed_fill_rows(session_factory, None):
            if row.resolved_at is not None:
                resolved_ids.add(str(row.trace_id))
                continue
            db_pending.append(
                {
                    "trace_id": row.trace_id,
                    "order_ref": row.order_ref,
                    "account_id": row.account_id,
                    "symbol": row.symbol,
                    "side": row.side,
                    "quantity": row.quantity,
                    "price": row.price,
                    "reason": row.reason,
                    "recorded_at": row.recorded_at.isoformat() if row.recorded_at else None,
                    "signal": "unconfirmed_fill_posting",
                    "source": "database",
                }
            )
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            logger.warning("unconfirmed-fill trace has an unparseable line: %r", line[:120])
            continue
        # Anything that is not an explicit resolution is a pending entry. Reading it
        # the other way — "only lines tagged as postings count" — would make an
        # untagged line (an older trace, a hand-written one) silently invisible, and
        # a trace reader that drops lines it does not recognise is the failure this
        # finding exists to prevent.
        if record.get("signal") == "unconfirmed_fill_resolved":
            if record.get("trace_id"):
                resolved_ids.add(str(record["trace_id"]))
            elif record.get("order_ref"):
                resolved.add((str(record.get("account_id")), str(record.get("order_ref"))))
        else:
            pending.append(record)
    file_ids = {str(r.get("trace_id")) for r in pending if r.get("trace_id")}
    pending.extend(r for r in db_pending if str(r["trace_id"]) not in file_ids)
    out: list[dict[str, Any]] = []
    for record in pending:
        if record.get("trace_id") and str(record["trace_id"]) in resolved_ids:
            continue
        # A fill with no order reference is resolved only by its trace id: every
        # such trace shares the empty reference, so resolving by it would clear
        # all of them at once.
        key = (str(record.get("account_id")), str(record.get("order_ref")))
        if record.get("order_ref") and key in resolved:
            continue
        if account_id is not None and str(record.get("account_id")) != str(account_id):
            continue
        out.append(record)
    return out


def resolve_unconfirmed_fill(
    *,
    order_ref: str,
    account_id: str,
    resolved_by: str,
    source: str,
    trace_id: str | None = None,
    session_factory: Any = None,
) -> bool:
    """Record that a previously unconfirmed fill has since been posted.

    With *session_factory*, matching `unconfirmed_fill_traces` rows (by trace id,
    or by account and order reference) are marked resolved as well. Returns
    whether the resolution was recorded in at least one source.

    Appended the same way as the original entry — same file, same fsync — so the
    trace never loses history: the failure and its resolution are both on the
    record, in order. Returns whether the line was written.

    Attribution is required for the same reason `recover_fill` requires it: a
    discrepancy that vanishes with no signature is indistinguishable from one that
    was deleted.

    *trace_id* resolves exactly one trace. It is the only way to resolve a fill
    that was traced with no order reference; with it, *order_ref* is recorded but
    not used to match.
    """
    import json
    import os

    if not resolved_by or not source:
        raise ValueError(
            "resolving an unconfirmed fill requires `resolved_by` and `source`: a "
            "discrepancy that clears itself unattributed cannot be audited"
        )
    path = unconfirmed_fill_path()
    record = {
        "order_ref": order_ref,
        "account_id": account_id,
        "resolved_by": resolved_by,
        "source": source,
        "resolved_at": datetime.now(UTC).isoformat(),
        "signal": "unconfirmed_fill_resolved",
    }
    if trace_id:
        record["trace_id"] = str(trace_id)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        file_ok = True
    except Exception as exc:
        file_ok = False
        logger.error(
            "fill %s was posted but its unconfirmed-fill trace could NOT be resolved: %s. "
            "The report will keep listing it — which is wrong about the books but right to "
            "be loud about it.",
            order_ref,
            exc,
        )
    db_ok = False
    if session_factory is not None:
        try:
            from database.models import UnconfirmedFillTrace

            session = session_factory()
            try:
                query = session.query(UnconfirmedFillTrace).filter(UnconfirmedFillTrace.resolved_at.is_(None))
                if trace_id:
                    query = query.filter(UnconfirmedFillTrace.trace_id == str(trace_id))
                elif order_ref:
                    query = query.filter(
                        UnconfirmedFillTrace.account_id == str(account_id),
                        UnconfirmedFillTrace.order_ref == str(order_ref),
                    )
                else:
                    query = None
                if query is not None:
                    for row in query.all():
                        row.resolved_at = datetime.now(UTC)
                        row.resolved_by = resolved_by
                        row.resolution_source = source
                    session.commit()
                    db_ok = True
            finally:
                session.close()
        except Exception as exc:
            logger.error("fill %s: the database trace could NOT be marked resolved: %s", order_ref, exc)
    return file_ok or db_ok


def resolve_trade_account_pk(session: Any, account_id: str) -> int | None:
    """The `trades.account_id` integer FK for a ledger account string, or None.

    Kept as a named function because existing callers and tests import it, but it
    now delegates to `finance.account_identity` rather than carrying a second
    copy of the resolution rules. There is ONE resolution; this is a view of it.

    It returns None when the identity cannot be resolved, which is honest:
    `trades.account_id` is nullable, so an unresolved mapping loses the link but
    not the trade. What it must NOT do is invent a row — a fabricated account
    would make every later reconciliation compare against a book that describes
    nobody.
    """
    from finance.account_identity import resolve_account_identity

    if not account_id:
        return None
    identity = resolve_account_identity(session, account_id)
    return identity.account_pk if identity.resolved else None


def _default_session_factory() -> Any:
    """The process-wide session factory, resolved lazily and replaceable.

    A module-level seam rather than an inline import so tests can point the whole
    writer at an isolated database without monkeypatching `database.connection`
    itself — patching a shared module's attribute leaks into every other test in
    the session, which is how one suite's fixture starts corrupting another's.

    `database.session` does not exist. The original inline import was never
    exercised because this function had no production caller; the moment the
    executor was wired to it, seven tests failed with ModuleNotFoundError. The
    factories live in database/connection.py.
    """
    from database.connection import SessionLocal

    return SessionLocal


def record_fill_in_one_transaction(
    *,
    order_ref: str,
    account_id: str,
    symbol: str,
    side: str,
    quantity: float,
    price: float,
    commission: float | None = None,
    realized_pnl: float | None = None,
    entry_type: str = "trade_open",
    entry_price: float | None = None,
    fill_ref: str | None = None,
    entry_commission: float | None = None,
    pnl_basis: str = "gross",
    session_factory: Any = None,
) -> tuple[str, str | None]:
    """Record a local fill row AND its ledger postings in ONE transaction.

    The owner's decision was that a ledger failure must roll the fill record
    back, so the order reports `unconfirmed` rather than success. This is that
    boundary — with one thing stated plainly, because it bounds what the
    guarantee can mean:

    **The broker has already filled by the time this runs.** No local
    transaction can un-execute a fill at the venue. What rolls back is the local
    RECORD — and that is the right thing to make atomic, because the failure
    this prevents is subtle and expensive: a local row saying "this fill is
    booked" next to a ledger that does not contain it. That pair is worse than
    no record at all, because consensus downstream treats the row as truth.
    Rolling both back leaves the system in a state that says "this happened at
    the broker and we have not accounted for it", which is exactly what
    reconciliation is built to chase and what the caller now reports.

    The earlier best-effort version could produce the bad pair. It reported the
    accounting state honestly, which was necessary but not sufficient: honesty
    about a split write is not the same as not having one.

    `Trade` is the local fill record. Its `client_order_id` carries the order
    reference and its UNIQUE constraint means a retried post cannot create a
    second row — inside one transaction, a duplicate is a constraint violation
    that rolls the whole thing back, which is the behaviour we want.

    FEES: *commission* is the entry fee on an open and the EXIT fee on a close;
    *entry_commission* on a close is the position's outstanding entry fee, posted
    only if the open never posted one; *realized_pnl* is gross unless *pnl_basis*
    is ``"net"``. See `finance.posting_spec.post_fill`. A fee of None is unknown:
    nothing is posted for it and the trade row's `commission` is left NULL.
    """
    from sqlalchemy import null
    from sqlalchemy.orm import sessionmaker

    from finance.ledger import LedgerService
    from finance.posting_spec import (
        ACCOUNTING_ALREADY_POSTED,
        ACCOUNTING_POSTED,
        post_fill,
    )

    # Every `unconfirmed` below is returned after the venue filled, so every one
    # writes a trace: the trace file is what reconciliation reads, and a refusal
    # with no trace is a fill nothing will ever look for.
    if not order_ref:
        return _trace_unconfirmed(
            "no order reference; a fill cannot be recorded without one",
            order_ref="",
            account_id=account_id,
            symbol=symbol,
            side=side,
            quantity=quantity,
            price=price,
            session_factory=session_factory,
        )

    # A confirmed fill with NO usable price cannot be posted: the ledger needs a
    # notional, and inventing one (from the order's reference price or a mark)
    # would book a figure nobody executed. Refused before any session is opened,
    # with the trace reconciliation reads. The caller keeps the position
    # tracked; this is not an abandonment (owner policy 2026-11-20).
    if price is None or not _is_finite_number(price):
        return _trace_unconfirmed(
            f"no confirmed fill price ({price!r}); the fill cannot be posted until it is reconciled",
            order_ref=order_ref,
            account_id=account_id,
            symbol=symbol,
            side=side,
            quantity=quantity,
            price=None,
            session_factory=session_factory,
        )

    # Opening the session is part of the failure surface. It used to run before
    # the `try` below, so a database that could not hand out a session raised
    # straight out of this function after the venue had filled: no trace and no
    # `unconfirmed` return. It now takes the same path as any other failure.
    try:
        if session_factory is None:
            session_factory = _default_session_factory()
        session = session_factory()
    except Exception as exc:
        return _unconfirmed_after_failure(
            exc,
            order_ref=order_ref,
            account_id=account_id,
            symbol=symbol,
            side=side,
            quantity=quantity,
            price=price,
            session_factory=session_factory,
        )
    try:
        from database.models import Trade, TradeStatus
        from finance.account_identity import resolve_account_identity

        # CANONICALISE ONCE, HERE. The ledger keys account_id as a string and
        # trades.account_id as an integer FK, and the three call sites used to
        # supply three different vocabularies for one trader: the REST route a
        # user id, the executor a broker account id or "default", reconciliation
        # whatever the broker reported. Each spelling opened its own book. Every
        # writer now posts under the one canonical string, so a balance cannot
        # omit activity that was written under another name.
        identity = resolve_account_identity(session, account_id)
        ledger_account = identity.ledger_account or str(account_id)
        if not identity.resolved:
            logger.warning(
                "Fill for %s has an unresolved account %r (%s); posting under the supplied string "
                "so the fill is not lost, but its account link is unconfirmed",
                order_ref,
                account_id,
                identity.reason,
            )

        if entry_type == "trade_open":
            # An OPEN creates the authoritative record for this position.
            # `client_order_id` is UNIQUE, so `order_ref` is the row's identity.
            # Two real fills of one parent order therefore need two order_refs;
            # reusing one is a loud constraint violation, not a silent merge.
            #
            # A REPLAY of the same open is the one case that must not be loud: the
            # row already exists and the ledger already has the posting. Detected
            # here rather than left to blow up on the constraint, so a retried or
            # recovered open reports `already_posted` instead of an IntegrityError
            # that reads like a data fault.
            # Match on `client_order_id` ONLY, because that is the column this
            # function writes from `order_ref` and the one that is UNIQUE. An
            # earlier version also matched `trade_id`, which is the PRIMARY KEY
            # and can legitimately collide with an unrelated row: a test that
            # occupies `trade_id` to force an insert failure then looked like a
            # replay, and a fill that genuinely could not be recorded reported
            # `already_posted` — a false claim that the books had it.
            existing_open = session.query(Trade).filter(Trade.client_order_id == str(order_ref)).first()
            if existing_open is not None:
                session.rollback()
                return ACCOUNTING_ALREADY_POSTED, None
            fill = Trade(
                trade_id=str(order_ref),
                client_order_id=str(order_ref),
                # The resolved PK, not a second independent lookup: one
                # resolution, used for both the ledger string and the trade FK,
                # so the two cannot disagree.
                account_id=identity.account_pk if identity.resolved else None,
                symbol=symbol,
                side=str(side).upper(),
                entry_price=float(price),
                entry_quantity=float(quantity),
                size=float(quantity),
                status=TradeStatus.OPEN,
                is_open=True,
                # An unknown fee is NULL, never 0.0: `float(commission or 0.0)`
                # recorded "not measured" as "free", and nothing could tell them apart.
                # `null()`, not None: the column has default=0.0, and the ORM treats a
                # None on INSERT as "use the default" — measured, it stored 0.0.
                commission=null() if commission is None else float(commission),
            )
            session.add(fill)
        else:
            # A CLOSE UPDATES the position it closes. It does not insert a new
            # row: `client_order_id` is UNIQUE, so a close keyed on the same
            # order reference collided with its own open and rolled the whole
            # transaction back — measured, the close could not be recorded at
            # all. An earlier version also wrote the EXIT price into
            # `entry_price`, left `exit_price`/`exit_quantity`/`exit_time` NULL,
            # never recorded `realized_pnl`, and left `is_open` at the model
            # default of True. That is not a closed trade, it is a second open
            # one.
            fill = (
                session.query(Trade)
                .filter((Trade.client_order_id == str(order_ref)) | (Trade.trade_id == str(order_ref)))
                .first()
            )
            if fill is None:
                # Closing something we never opened is a data-integrity fault,
                # not an accounting entry. Refuse rather than invent an opening
                # record from the exit price.
                session.rollback()
                return _trace_unconfirmed(
                    f"no open trade record for {order_ref!r}; a close cannot be recorded "
                    "against a position that was never opened",
                    order_ref=order_ref,
                    account_id=account_id,
                    symbol=symbol,
                    side=side,
                    quantity=quantity,
                    price=price,
                    session_factory=session_factory,
                )

            # STAGE the row change; do not apply it yet.
            #
            # Applying it before the post meant a REPLAY mutated the row anyway:
            # the ledger deduplicated the posting, but `exit_quantity` was added
            # a second time and the position looked twice as closed as it was.
            # A test caught it — `exit_quantity` read 2.0 after the same recovery
            # ran twice. So the values are computed here, and written only when
            # post_fill says something was actually posted.
            now = datetime.now(UTC)
            # None stays None: a position whose entry fee was never measured has an
            # unknown total cost, and adding the exit fee to it would make it look known.
            _prior_commission = getattr(fill, "commission", None)
            _prior_realized = float(getattr(fill, "realized_pnl", 0.0) or 0.0)

            # PARTIAL closes preserve the remainder. A close for the full size
            # ends the position; anything less leaves it open with the reduced
            # quantity so exposure, margin and the position count stay right.
            # NO `open_quantity` COLUMN EXISTS on Trade — an earlier version
            # invented one and every open failed with an invalid-keyword
            # TypeError. The authoritative quantities on the row are
            # `entry_quantity` (what was opened) and `exit_quantity` (what has
            # been closed so far), so the remainder is their difference.
            opened = float(fill.entry_quantity or 0.0)
            # On a re-read of a still-open row `exit_quantity` holds the prior
            # partial closes; on a first close it is unset.
            already_closed = float(getattr(fill, "exit_quantity", 0.0) or 0.0)
            remaining = opened - already_closed - float(quantity)
            tolerance = 1e-9
            # `exit_quantity` accumulates every close against this position, so a
            # partial close records its own size and leaves the position open.
            staged_exit_quantity = already_closed + float(quantity)
            if remaining > tolerance:
                staged_size = remaining
                staged_status = TradeStatus.OPEN
                staged_is_open = True
            else:
                staged_size = 0.0
                staged_status = TradeStatus.CLOSED
                staged_is_open = False

        state, error = post_fill(
            order_ref=order_ref,
            account_id=ledger_account,
            symbol=symbol,
            side=side,
            quantity=quantity,
            price=price,
            commission=commission,
            realized_pnl=realized_pnl,
            entry_type=entry_type,
            entry_price=entry_price,
            fill_ref=fill_ref,
            entry_commission=entry_commission,
            pnl_basis=pnl_basis,
            service=LedgerService(session_factory=sessionmaker(bind=session.get_bind())),
            # THE SAME SESSION, not a factory that opens a second one. A factory
            # here would post the ledger on a connection this transaction cannot
            # roll back — the rollback below would then undo the fill row and
            # leave the postings committed, which is the split state this
            # function exists to prevent. Verified: with a factory the failed
            # insert left margin at 1,500 and zero fill rows.
            session=session,
        )
        if state == ACCOUNTING_ALREADY_POSTED:
            # The posting was already in the book. Undo the staged row change and
            # commit nothing: a replay must leave the position exactly as the
            # first post left it. Reporting `already_posted` rather than `posted`
            # is what lets a recovery run say "no work was needed" instead of
            # claiming one it did not do.
            session.rollback()
            return ACCOUNTING_ALREADY_POSTED, None

        if state != ACCOUNTING_POSTED:
            # The fill record is rolled back WITH the failed post. A local record
            # that claims a fill we could not account for is the split state this
            # function exists to prevent.
            #
            # `post_fill` catches every exception itself and returns
            # `unconfirmed`, so a ledger failure and the zero-notional refusal
            # both arrive HERE, not in the `except` below. This return used to
            # write no trace, so the most ordinary failure of all was invisible
            # to `find_unresolved_fills`.
            session.rollback()
            return _trace_unconfirmed(
                error or "the ledger did not post this fill",
                order_ref=order_ref,
                account_id=account_id,
                symbol=symbol,
                side=side,
                quantity=quantity,
                price=price,
                session_factory=session_factory,
            )

        if entry_type != "trade_open":
            # NOW write the row change: the post is confirmed to be new, so this
            # is the first time it is applied. A replay rolled back above and
            # never reaches here.
            fill.exit_price = float(price)
            fill.exit_time = now
            fill.exit_quantity = staged_exit_quantity
            # ACCUMULATED across partial closes, like `exit_quantity`. Assigning
            # it left the row holding only the LAST partial's P&L.
            fill.realized_pnl = _prior_realized + float(realized_pnl or 0.0)
            # The exit fee is an addition to what the open paid. Unknown on either
            # side leaves the total unknown.
            if commission is None or _prior_commission is None:
                fill.commission = None
            else:
                fill.commission = float(_prior_commission) + float(commission)
            if pnl_basis == "net":
                # Already net of fees: subtracting them again would count them twice.
                fill.total_pnl = fill.realized_pnl
            elif fill.commission is None:
                fill.total_pnl = None
            else:
                fill.total_pnl = fill.realized_pnl - fill.commission
            fill.size = staged_size
            fill.status = staged_status
            fill.is_open = staged_is_open

        session.commit()
        return ACCOUNTING_POSTED, None
    except Exception as exc:
        try:
            session.rollback()
        except Exception as rollback_exc:
            logger.error("rollback after a failed fill post for %s failed: %s", order_ref, rollback_exc)
        return _unconfirmed_after_failure(
            exc,
            order_ref=order_ref,
            account_id=account_id,
            symbol=symbol,
            side=side,
            quantity=quantity,
            price=price,
            session_factory=session_factory,
        )
    finally:
        session.close()


def _unconfirmed_after_failure(
    exc: BaseException,
    *,
    order_ref: str,
    account_id: str,
    symbol: str,
    side: str,
    quantity: Any,
    price: Any,
    session_factory: Any = None,
) -> tuple[str, str]:
    """Trace a fill the books could not record, and return ``(unconfirmed, reason)``.

    It runs after the venue filled, so it must not raise: an exception here would
    replace the fill result that the caller still has to receive.
    """
    # THE VENUE HAS ALREADY FILLED. The rollback correctly refuses to leave a
    # half-written record — but it also leaves NOTHING, and
    # `find_unresolved_fills` only inspects the database and the intent journal.
    # A fill whose posting failed was therefore invisible to the very scan built
    # to find it: measured before this was added, an `unconfirmed` posting left
    # zero unresolved entries and the scan reported "complete: False" with the
    # order found nowhere.
    #
    # So the failure writes a durable trace OUTSIDE the transaction that rolled
    # back. That is the only way the event survives the rollback it must perform.
    return _trace_unconfirmed(
        f"{type(exc).__name__}: {exc}",
        order_ref=order_ref,
        account_id=account_id,
        symbol=symbol,
        side=side,
        quantity=quantity,
        price=price,
        session_factory=session_factory,
    )


def trace_unconfirmed_fill(
    reason: str,
    *,
    order_ref: str,
    account_id: str,
    symbol: str,
    side: str,
    quantity: Any,
    price: Any,
    session_factory: Any = None,
) -> tuple[str, str]:
    """Record a venue fill the caller cannot classify, WITHOUT posting it.

    For a fill whose effect on the book is not proven (e.g. an opposite-side
    fill on a venue with no closed-trade record: a close, a reduce or a
    reversal). It goes to the same durable trace a failed posting goes to,
    which `ReconciliationService.find_unresolved_fills` reads, so the
    operator resolves it against the venue instead of the route guessing.
    Returns ``(unconfirmed, reason)``. Never raises.
    """
    return _trace_unconfirmed(
        reason,
        order_ref=order_ref,
        account_id=account_id,
        symbol=symbol,
        side=side,
        quantity=quantity,
        price=price,
        session_factory=session_factory,
    )


def _trace_unconfirmed(
    reason: str,
    *,
    order_ref: str,
    account_id: str,
    symbol: str,
    side: str,
    quantity: Any,
    price: Any,
    session_factory: Any = None,
) -> tuple[str, str]:
    """Write the unconfirmed-fill trace and return ``(unconfirmed, reason)``. Never raises."""
    from finance.posting_spec import ACCOUNTING_UNCONFIRMED

    traced = _record_unconfirmed_fill(
        order_ref=order_ref,
        account_id=str(account_id),
        symbol=symbol,
        side=side,
        quantity=quantity,
        price=price,
        reason=reason,
        session_factory=session_factory,
    )
    if not traced:
        logger.critical(
            "Unconfirmed fill for %s has NO durable trace: the ledger failed AND the trace "
            "could not be written. Reconcile this order against the venue statement by hand.",
            order_ref,
        )
    return ACCOUNTING_UNCONFIRMED, reason
