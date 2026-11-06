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
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)

    import api.journal as journal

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

    assert created.trade_id, "the route generates an id when the caller does not name a trade"
    read_back = _run(journal.get_entry(created.trade_id, user=_user()))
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
        journal.create_entry(journal.JournalEntry(symbol="GBPUSD", side="BUY", notes="open"), user=_user())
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
    """"Could not be read" and "is empty" are different facts."""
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
