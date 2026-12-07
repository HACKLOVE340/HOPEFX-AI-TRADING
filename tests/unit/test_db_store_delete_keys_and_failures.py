"""api.db_store: delete, prefix listing, and what each helper does when the database fails.

These helpers back the 2FA secret store and other configuration keys. A failed
write or delete must say so (False), and an unreadable store must read as
"nothing found" rather than raise, because callers (e.g. the 2FA router) decide
what an absent value means. Each test also proves the happy path against a real
in-memory SQLite table, so a silent no-op cannot pass.
"""

from __future__ import annotations

import pytest


@pytest.fixture()
def factory(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    import database.connection as dbc
    from database.models import Configuration

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Configuration.__table__.create(engine)
    fac = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(dbc, "SessionLocal", fac)
    yield fac
    engine.dispose()


class _BrokenSession:
    """A session whose every operation raises, to drive the failure branches."""

    def query(self, *_a, **_k):
        raise RuntimeError("database exploded")

    def add(self, *_a, **_k):
        raise RuntimeError("database exploded")

    def commit(self):
        raise RuntimeError("database exploded")

    def close(self):
        return None


@pytest.fixture()
def broken(monkeypatch):
    import database.connection as dbc

    monkeypatch.setattr(dbc, "SessionLocal", lambda: _BrokenSession())


@pytest.fixture()
def unavailable(monkeypatch):
    import database.connection as dbc

    def _boom():
        raise RuntimeError("no database")

    monkeypatch.setattr(dbc, "SessionLocal", _boom)


def test_delete_removes_a_stored_key(factory):
    from api.db_store import db_delete, db_get, db_set

    assert db_set("k:one", {"a": 1}) is True
    assert db_get("k:one") == {"a": 1}
    assert db_delete("k:one") is True
    assert db_get("k:one") is None


def test_deleting_a_missing_key_is_not_an_error(factory):
    from api.db_store import db_delete

    assert db_delete("k:never-stored") is True


def test_prefix_lists_only_matching_keys(factory):
    from api.db_store import db_keys_prefix, db_set

    for key in ("p:a", "p:b", "q:c"):
        assert db_set(key, 1) is True
    assert sorted(db_keys_prefix("p:")) == ["p:a", "p:b"]
    assert db_keys_prefix("zzz:") == []


def test_a_failed_write_reports_false(broken):
    from api.db_store import db_set

    assert db_set("k:x", 1) is False


def test_a_failed_delete_reports_false(broken):
    from api.db_store import db_delete

    assert db_delete("k:x") is False


def test_a_failed_prefix_listing_reads_as_empty(broken):
    from api.db_store import db_keys_prefix

    assert db_keys_prefix("p:") == []


def test_with_no_database_every_helper_degrades_instead_of_raising(unavailable):
    from api.db_store import db_delete, db_get, db_keys_prefix, db_set

    assert db_set("k:x", 1) is False
    assert db_get("k:x") is None
    assert db_delete("k:x") is False
    assert db_keys_prefix("p:") == []
