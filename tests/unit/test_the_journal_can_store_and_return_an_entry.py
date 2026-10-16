# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""F-49: the journal could not store or return a single entry.

`api/journal.py` answers with `JournalEntry`, which required `symbol`, `side`,
`entry_price`, `size` and `opened_at`; `trade_journal` had none of those columns.
Three consequences, each measured against a seeded row before the repair:

* `GET /api/journal/trades/{id}` raised `ValidationError` on *any* stored row, so
  the endpoint answered **500** for the entry's own owner;
* `POST /api/journal/trades` with a `trade_id` the ledger did not hold let the
  foreign key raise — a raw `IntegrityError` surfaced as a generic 500 where
  "no such trade" is the honest answer;
* `/journal` was therefore empty for every account, and the read path had a
  second failure behind the first: the timestamp columns come back from the
  driver as `datetime` objects while the model declares strings.

These tests run the routes against a real SQLite database built by
`Base.metadata.create_all()`, which is the same schema the migration must agree
with, so a column added to the model and not the migration fails here as well as
in `test_migrations_run_over_a_create_all_database.py`.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture()
def journal_db(tmp_path, monkeypatch):
    """A real database, and the journal module pointed at it."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from database.models import Base

    engine = create_engine(f"sqlite:///{tmp_path / 'journal.db'}")

    # The app turns foreign-key enforcement ON (database/connection.py:253), but a
    # bare SQLite connection leaves it OFF — so a create_all() database is more
    # permissive than the one the routes run against, and F-204 (a fabricated
    # trade_id that the live server refused) was invisible here for exactly that
    # reason. This fixture now matches the engine the routes use.
    from sqlalchemy import event

    @event.listens_for(engine, "connect")
    def _enforce_foreign_keys(dbapi_connection, _record):  # pragma: no cover - driver hook
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)

    # `trade_journal.user_id` is a NOT NULL foreign key onto `users.id`, so the
    # subject the routes write as has to exist — in the app it is a real account
    # behind a verified token. Leaving it out was only invisible while SQLite's
    # foreign-key enforcement was off.
    from database.user_models import User

    with Session() as _seed:
        _seed.add(
            User(
                id="u-journal",
                email="u-journal@example.invalid",
                username="u-journal",
                hashed_password="not-a-login-fixture",
                role="trader",
                status="active",
                is_email_verified=True,
            )
        )
        _seed.commit()

    # An entry may name a trade, and `trade_journal.trade_id` is a foreign key
    # onto `trades` — so a snapshot that names one needs it to exist. The
    # fabricated ids these tests used to rely on are exactly what the live
    # server's foreign-key enforcement refused (F-204).
    from database.models import Trade

    with Session() as _seed:
        _seed.add(
            Trade(
                trade_id="trade-1",
                symbol="EURUSD",
                side="BUY",
                entry_price=1.08,
                entry_quantity=1000,
            )
        )
        _seed.commit()

    from api import journal

    monkeypatch.setattr(journal, "_get_db", lambda: Session())
    yield journal, Session
    engine.dispose()


def _user():
    from api.auth import TokenPayload

    return TokenPayload(sub="u-journal", role="trader")


def _run(coro):
    return asyncio.run(coro)


def test_a_note_is_stored_and_returned_with_its_absences_absent(journal_db) -> None:
    journal, _ = journal_db
    entry = journal.JournalEntry(notes="watching the open", tags=["swing"], emotion="patient")

    created = _run(journal.create_entry(entry, user=_user()))

    # F-204: a note has no trade to point at, and the column is a foreign key
    # onto `trades`, so the pointer stays null. The row's own identity is what
    # the caller keeps instead — and the list is the read path for a note.
    assert created.trade_id is None
    assert isinstance(created.id, int)
    read_back = _run(journal.list_trades(limit=50, offset=0, user=_user()))[0]
    assert read_back.id == created.id
    assert read_back.notes == "watching the open"
    assert read_back.tags == ["swing"]
    assert read_back.emotion == "patient"
    # The point of the repair: a value that was never recorded is absent, not a
    # zero and not a default that looks like a measurement.
    assert read_back.symbol is None
    assert read_back.entry_price is None
    assert read_back.size is None
    assert read_back.opened_at is None
    assert read_back.followed_rules is None
    # And the timestamps, which the driver hands back as datetimes, arrive as
    # the ISO strings the model declares.
    assert isinstance(read_back.created_at, str)
    assert datetime.fromisoformat(read_back.created_at).year >= 2026


def test_a_trade_snapshot_round_trips(journal_db) -> None:
    journal, _ = journal_db
    opened = datetime(2026, 10, 13, 9, 30, tzinfo=UTC).isoformat()
    entry = journal.JournalEntry(
        trade_id="trade-1",
        symbol="EURUSD",
        side="BUY",
        entry_price=1.0865,
        size=10_000,
        opened_at=opened,
        notes="breakout retest",
        tags=["breakout"],
        followed_rules=True,
    )

    created = _run(journal.create_entry(entry, user=_user()))
    read_back = _run(journal.get_entry(created.trade_id, user=_user()))

    assert (read_back.symbol, read_back.side) == ("EURUSD", "BUY")
    assert read_back.entry_price == pytest.approx(1.0865)
    assert read_back.size == pytest.approx(10_000)
    assert read_back.opened_at is not None and read_back.opened_at.startswith("2026-10-13")
    assert read_back.followed_rules is True


def test_the_list_endpoint_returns_what_was_stored(journal_db) -> None:
    journal, _ = journal_db
    _run(journal.create_entry(journal.JournalEntry(symbol="XAUUSD", side="SELL", notes="a"), user=_user()))
    _run(journal.create_entry(journal.JournalEntry(symbol="EURUSD", side="BUY", notes="b"), user=_user()))

    rows = _run(journal.list_trades(limit=50, offset=0, symbol="XAUUSD", user=_user()))

    assert [r.symbol for r in rows] == ["XAUUSD"], "the symbol filter reads a column that now exists"


def test_patching_a_closed_trade_persists_every_field_the_model_declares(journal_db) -> None:
    journal, _ = journal_db
    created = _run(
        journal.create_entry(
            journal.JournalEntry(trade_id="trade-1", symbol="GBPUSD", side="BUY", notes="open"),
            user=_user(),
        )
    )

    updated = _run(
        journal.update_entry(
            created.trade_id,
            journal.JournalUpdate(
                exit_price=1.2705,
                pnl=42.5,
                closed_at=datetime(2026, 10, 13, 15, 0, tzinfo=UTC).isoformat(),
                followed_rules=False,
                rule_deviation="moved the stop",
                notes="closed early",
            ),
            user=_user(),
        )
    )

    assert updated.exit_price == pytest.approx(1.2705)
    assert updated.pnl == pytest.approx(42.5)
    assert updated.closed_at is not None and updated.closed_at.startswith("2026-10-13")
    assert updated.followed_rules is False
    assert updated.notes == "closed early"


def test_a_journal_entry_cannot_point_at_a_trade_that_does_not_exist(journal_db) -> None:
    """The foreign key used to answer this as a raw 500."""
    from fastapi import HTTPException

    journal, _ = journal_db
    entry = journal.JournalEntry(symbol="EURUSD", side="BUY", trade_id="no-such-trade", notes="x")

    with pytest.raises(HTTPException) as raised:
        _run(journal.create_entry(entry, user=_user()))

    assert raised.value.status_code == 404
    assert "no trade" in str(raised.value.detail)


def test_a_malformed_timestamp_is_refused_rather_than_guessed(journal_db) -> None:
    from fastapi import HTTPException

    journal, _ = journal_db
    entry = journal.JournalEntry(symbol="EURUSD", side="BUY", opened_at="yesterday", notes="x")

    with pytest.raises(HTTPException) as raised:
        _run(journal.create_entry(entry, user=_user()))

    assert raised.value.status_code == 422
    assert "opened_at" in str(raised.value.detail)


def test_statistics_on_an_unreadable_store_are_503_not_zero(journal_db, monkeypatch) -> None:
    """ "Could not be read" and "is empty" are different facts."""
    from fastapi import HTTPException

    journal, _ = journal_db
    monkeypatch.setattr(journal, "_get_db", lambda: None)

    with pytest.raises(HTTPException) as raised:
        _run(journal.get_stats(user=_user()))

    assert raised.value.status_code == 503
    assert "not measured" in str(raised.value.detail)


def test_statistics_on_a_readable_empty_store_are_a_real_zero(journal_db) -> None:
    journal, _ = journal_db

    stats = _run(journal.get_stats(user=_user()))

    assert stats.total_trades == 0
    assert stats.by_tag == [] and stats.by_emotion == []


# ── F-202: a store that cannot serve the statement is not a traceback ─────────


class _ColdStore:
    """A session whose first statement raises, the way a cold SQLite file does."""

    def __init__(self, exc: Exception) -> None:
        self._exc = exc

    def execute(self, *args, **kwargs):
        raise self._exc

    def commit(self):
        raise self._exc

    def close(self) -> None:
        return None


def _unreadable(exc: Exception):
    """The module's own session wrapper, around a store that cannot answer."""
    from api import journal

    return journal._DbSession(_ColdStore(exc))


def _no_such_table() -> Exception:
    from sqlalchemy.exc import OperationalError

    return OperationalError(
        "SELECT * FROM trade_journal WHERE trade_id = :tid",
        {"tid": "t-1"},
        Exception("no such table: trade_journal"),
    )


def test_a_store_that_cannot_serve_the_statement_is_503_not_a_traceback(monkeypatch) -> None:
    """F-202: SQLite raises at the first statement, not when the session opens.

    `_get_db()` can therefore only see the "no session" half of an unusable
    database; the other half used to escape as a raw driver traceback (a 500)
    from every read route in the module. The caller gets the module's own
    "Database unavailable" answer instead, and no driver detail with it.
    """
    from fastapi import HTTPException

    from api import journal

    monkeypatch.setattr(journal, "_get_db", lambda: _unreadable(_no_such_table()))

    with pytest.raises(HTTPException) as raised:
        _run(journal.get_entry("t-1", user=_user()))

    assert raised.value.status_code == 503
    assert raised.value.detail == "Database unavailable"
    assert "trade_journal" not in str(raised.value.detail)


def test_a_constraint_fault_is_not_reported_as_an_unavailable_database(monkeypatch) -> None:
    """`IntegrityError` means the statement ran — the database was reachable.

    Answering 503 for it would say the server is down when the row is at fault,
    and would hide the 404/422 the routes answer for their own domain.
    """
    from sqlalchemy.exc import IntegrityError

    from api import journal

    refusal = IntegrityError("INSERT INTO trade_journal", {}, Exception("FOREIGN KEY constraint failed"))
    monkeypatch.setattr(journal, "_get_db", lambda: _unreadable(refusal))

    with pytest.raises(IntegrityError):
        _run(journal.get_entry("t-1", user=_user()))


def test_export_refuses_to_hand_back_an_empty_file_for_an_unreadable_store(monkeypatch) -> None:
    """A download that cannot be told apart from "you have no entries" is a lie.

    This route used to answer any read fault with `entries = []` and to select
    from a table (`journal`) that no migration creates, so every export was a
    silently empty file (F-202).
    """
    from fastapi import HTTPException

    from api import journal

    monkeypatch.setattr(journal, "_get_db", lambda: _unreadable(_no_such_table()))

    with pytest.raises(HTTPException) as raised:
        _run(journal.export_journal(format="csv", user=_user()))

    assert raised.value.status_code == 503
    assert raised.value.detail == "Database unavailable"


async def _download(response) -> str:
    chunks = []
    async for chunk in response.body_iterator:
        chunks.append(chunk if isinstance(chunk, bytes) else chunk.encode())
    return b"".join(chunks).decode()


def test_the_export_carries_what_was_stored(journal_db) -> None:
    """The header is the journal's own shape, and the row reaches the cells."""
    journal, _ = journal_db

    _run(
        journal.create_entry(
            journal.JournalEntry(symbol="EURUSD", side="BUY", notes="exported", tags=["trend"]),
            user=_user(),
        )
    )
    body = _run(_download(_run(journal.export_journal(format="csv", user=_user()))))

    header, first_row = body.splitlines()[0], body.splitlines()[1]
    assert "symbol" in header and "side" in header and "entry_price" in header
    assert "EURUSD" in first_row and "BUY" in first_row and "exported" in first_row
    assert "trend" in first_row


def test_a_fabricated_trade_pointer_is_refused_by_the_database(journal_db) -> None:
    """The constraint the running server enforced and a create_all() database did not.

    F-204 was invisible in this suite because SQLite leaves foreign-key
    enforcement off unless it is asked for: the route wrote an invented
    `trade_id`, the test database accepted it, and the live server — which turns
    enforcement on (database/connection.py:253) — refused the insert and answered
    a generic 500. The fixture now asks for the same enforcement, and this test
    pins it, so the next fabricated pointer fails here instead of in production.
    """
    from sqlalchemy.exc import IntegrityError

    journal, Session = journal_db
    session = Session()
    try:
        with pytest.raises(IntegrityError):
            session.execute(
                journal._text(
                    "INSERT INTO trade_journal (user_id, trade_id, notes, created_at, updated_at) "
                    "VALUES (:uid, :tid, :notes, :now, :now)"
                ),
                {
                    "uid": "u-journal",
                    "tid": "not-a-trade",
                    "notes": "x",
                    "now": datetime.now(UTC),
                },
            )
            session.commit()
    finally:
        session.close()
