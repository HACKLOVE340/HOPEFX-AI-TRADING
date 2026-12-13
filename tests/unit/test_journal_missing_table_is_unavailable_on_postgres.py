# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""A journal store with no `trade_journal` table answers 503 on PostgreSQL too.

`GET /api/journal/trades/{trade_id}` documents that a store which cannot answer
("table not migrated, file gone") is "Database unavailable", a 503. It caught
only `OperationalError`, which is how SQLite reports a missing table. PostgreSQL
reports it as a `ProgrammingError` (SQLSTATE 42P01, UndefinedTable), so on the
platform's production database the same fact answered a bare 500 with the
driver's traceback (hosted CI, 2026-12-13, test_record_routes_resolve.py).

A `ProgrammingError` that is NOT a missing table or column is a defect in the
query, and it must still surface rather than be relabelled "unavailable".
"""

from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.unit


class _PgError(Exception):
    """The DBAPI error psycopg2 raises, reduced to the attribute SQLAlchemy keeps."""

    def __init__(self, pgcode: str, message: str) -> None:
        super().__init__(message)
        self.pgcode = pgcode


class _FailingSession:
    def __init__(self, exc: Exception) -> None:
        self._exc = exc
        self.closed = False

    def execute(self, *args, **kwargs):
        raise self._exc

    def close(self):
        self.closed = True


def _programming_error(pgcode: str, message: str):
    from sqlalchemy.exc import ProgrammingError

    return ProgrammingError("SELECT * FROM trade_journal", {}, _PgError(pgcode, message))


def _get_entry(monkeypatch, exc: Exception):
    from api import journal
    from api.auth import TokenPayload

    session = _FailingSession(exc)
    monkeypatch.setattr(journal, "_get_db", lambda: session)
    coro = journal.get_entry("00000000-0000-4000-8000-0000000000ff", user=TokenPayload(sub="u", role="trader"))
    return session, coro


@pytest.mark.parametrize(
    ("pgcode", "message"),
    [
        ("42P01", 'relation "trade_journal" does not exist'),
        ("42703", 'column "followed_rules" does not exist'),
    ],
)
def test_a_missing_schema_on_postgres_is_database_unavailable(monkeypatch, pgcode, message):
    from fastapi import HTTPException

    session, coro = _get_entry(monkeypatch, _programming_error(pgcode, message))
    with pytest.raises(HTTPException) as raised:
        asyncio.run(coro)
    assert raised.value.status_code == 503
    assert raised.value.detail == "Database unavailable"
    assert session.closed


def test_the_sqlite_form_is_still_database_unavailable(monkeypatch):
    from fastapi import HTTPException
    from sqlalchemy.exc import OperationalError

    exc = OperationalError("SELECT * FROM trade_journal", {}, Exception("no such table: trade_journal"))
    _session, coro = _get_entry(monkeypatch, exc)
    with pytest.raises(HTTPException) as raised:
        asyncio.run(coro)
    assert raised.value.status_code == 503


def test_a_broken_query_is_not_relabelled_unavailable(monkeypatch):
    from sqlalchemy.exc import ProgrammingError

    exc = _programming_error("42601", 'syntax error at or near "FORM"')
    session, coro = _get_entry(monkeypatch, exc)
    with pytest.raises(ProgrammingError):
        asyncio.run(coro)
    assert session.closed
