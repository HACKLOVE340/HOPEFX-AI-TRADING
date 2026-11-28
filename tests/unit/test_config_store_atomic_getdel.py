"""`ConfigStore.getdel` must be atomic where the store can be, and honest where it cannot.

The nucleus approval ladder's single-use guarantee now rests on this method, so
what is being tested is not "does a delete work" but *which mechanism made the
read and the removal one step*. Three things would each look fine and be wrong:

* a `get()` + `delete()` pair, which the ladder used to call atomic;
* claiming atomicity for a dialect that cannot provide it — the caller then
  drops its own serialization because it was told it was unnecessary;
* a race test that passes because the timing never interleaved.

So the tests below check the SQL shape per dialect, run the race against a real
SQLite file, and — the part that makes the race test mean something — run the
same race through the naive pair to show it *does* produce two takers.
"""

from __future__ import annotations

import json
import threading
import time
import uuid

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.config_store import ConfigStore, config_store


def _model():
    from database.models import ConfigStore as ConfigStoreModel

    return ConfigStoreModel


class _Engine:
    """A real SQLite file and sessions over it, bound to nothing but itself."""

    def __init__(self, tmp_path) -> None:
        self.url = f"sqlite:///{tmp_path / 'cfg.db'}"
        self.engine = create_engine(self.url, future=True)
        _model().__table__.create(self.engine)
        self.factory = sessionmaker(bind=self.engine, future=True)

    def session(self):
        return self.factory()

    def seed(self, key: str, value: dict) -> None:
        ses = self.session()
        try:
            Model = _model()
            ses.add(Model(key=key, value_json=json.dumps(value), changed_by="test"))
            ses.commit()
        finally:
            ses.close()

    def rows(self) -> list[str]:
        ses = self.session()
        try:
            Model = _model()
            return [r.key for r in ses.query(Model).all()]
        finally:
            ses.close()


@pytest.fixture
def engine_store(tmp_path, monkeypatch):
    """The real store, with `_db_session` pointed at a real SQLite file.

    Only the session *source* is redirected: `_db_getdel` and `getdel` run their
    own queries against a live engine. The app's own DB is unusable here —
    `core.app_state.app_state.db_session_factory` is None in this environment —
    and a store whose session source is a mock would settle the question by
    assertion instead of by SQL. Redis is pinned off so the DB branch is the one
    under test; the Redis branch is one `GETDEL` and is covered by the store's own
    Redis-backed integration tests.
    """
    env = _Engine(tmp_path)
    monkeypatch.setattr(config_store, "_db_session", env.session)
    monkeypatch.setattr(config_store, "_redis", lambda: None)
    return config_store, env


class TestTheStatementShape:
    """The guarantee is a property of the SQL, so the SQL is what gets asserted."""

    @pytest.mark.parametrize(
        ("dialect", "must_contain", "must_not_contain"),
        [
            # Postgres/MySQL: lock the row, then delete it in the same transaction.
            ("postgresql", "FOR UPDATE", "RETURNING"),
            ("mysql", "FOR UPDATE", "RETURNING"),
            # SQLite: one statement that returns what it removed.
            ("sqlite", "RETURNING", "FOR UPDATE"),
        ],
    )
    def test_each_dialect_gets_the_shape_that_is_atomic_there(self, dialect, must_contain, must_not_contain):
        stmt = ConfigStore._getdel_statement(dialect, _model(), "some:key")
        assert stmt is not None, f"{dialect} was reported as unable, though it can be atomic"
        sql = str(stmt.compile(dialect=_compile_dialect(dialect)))
        assert must_contain in sql.upper(), f"{dialect} got a statement with no {must_contain}: {sql}"
        if must_not_contain:
            assert must_not_contain not in sql.upper(), f"{dialect} unexpectedly carries {must_not_contain}: {sql}"

    def test_a_dialect_without_either_is_reported_as_unable(self):
        """The refusal is the important half.

        Returning the ORM's default (a plain SELECT) would leave the caller with a
        read-and-delete it cannot tell apart from the atomic one.
        """
        assert ConfigStore._getdel_statement("mssql", _model(), "some:key") is None


def _compile_dialect(name: str):
    from sqlalchemy.dialects import mysql, postgresql, sqlite

    return {"postgresql": postgresql.dialect(), "mysql": mysql.dialect(), "sqlite": sqlite.dialect()}[name]


class TestTheRealRace:
    def test_two_takers_on_sqlite_leave_one_winner(self, engine_store):
        store, env = engine_store
        key = f"nucleus:approval:token:{uuid.uuid4().hex[:8]}"
        env.seed(key, {"operator_id": "probe", "action": "a"})

        results: list[object] = []
        handled: list[bool] = []
        barrier = threading.Barrier(2)
        lock = threading.Lock()

        def take() -> None:
            barrier.wait()
            atomic, value = store.getdel(key)
            with lock:
                handled.append(atomic)
                results.append(value)

        threads = [threading.Thread(target=take) for _ in range(2)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()

        winners = [r for r in results if isinstance(r, dict)]
        assert len(winners) == 1, f"one durable record was handed to {len(winners)} takers: {results}"
        assert winners[0] == {"operator_id": "probe", "action": "a"}, winners
        assert handled == [True, True], (
            f"a taker was told the removal was not atomic ({handled}); the DB path can do this in one "
            "statement, and reporting False makes the caller fall back to a process lock it does not need"
        )
        assert env.rows() == [], "the spent record is still in the table"

    def test_the_same_race_through_a_get_then_a_delete_has_two_winners(self, engine_store):
        """The control that makes the test above a test.

        Without it, "exactly one winner" could just mean the threads never
        overlapped. Same store, same barrier, same seed, one real database — the
        only difference is that the read and the removal are two statements with a
        sleep between them. That yields the record twice, which is the defect the
        ladder shipped with.
        """
        store, env = engine_store
        key = f"nucleus:approval:token:{uuid.uuid4().hex[:8]}"
        env.seed(key, {"operator_id": "probe", "action": "a"})

        got: list[object] = []
        barrier = threading.Barrier(2)
        lock = threading.Lock()

        def take_naively() -> None:
            barrier.wait()
            value = store._db_get(key)
            time.sleep(0.15)  # both readers are inside the window before either deletes
            store._db_delete(key)
            with lock:
                if value is not None:
                    got.append(value)

        threads = [threading.Thread(target=take_naively) for _ in range(2)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()

        assert len(got) == 2, (
            f"the naive read-then-delete produced {len(got)} winners, so this environment does not "
            "interleave two threads and the atomicity test above proves nothing either — it needs a "
            "stronger window, not a pass"
        )

    def test_an_unreachable_database_reports_not_atomic_rather_than_guessing(self, monkeypatch):
        """No session, no claim: `getdel` must answer `(False, default)`.

        A store that cannot see the row and still reports `atomic=True` would tell
        the ladder to drop its in-process lock on the strength of a database that
        is not there.
        """
        store = ConfigStore()
        monkeypatch.setattr(store, "_redis", lambda: None)
        monkeypatch.setattr(store, "_db_session", lambda: None)
        seen: list[str] = []

        def fake_get(key, default=None):
            seen.append(key)
            return default

        monkeypatch.setattr(store, "get", fake_get)
        atomic, value = store.getdel("anything")
        assert atomic is False and value is None, (atomic, value)
        assert seen == ["anything"], (
            "the fallback never reached the plain read, so the caller got silence instead of a value"
        )


class TestTheLadderStillSerializesItsOwnFallback:
    """`api/nucleus.py` keeps the in-process lock for the case the store cannot help with."""

    def test_a_store_that_cannot_retire_atomically_is_still_single_use_in_process(self, monkeypatch):
        from api import nucleus

        class _Dumb:
            def __init__(self) -> None:
                self.data: dict[str, object] = {}

            def get(self, key, default=None):
                value = self.data.get(key, default)
                time.sleep(0.08)  # hold the window open, as a slow DB would
                return value

            def set(self, key, value, changed_by="system"):
                self.data[key] = value
                return True

            def delete(self, key):
                return self.data.pop(key, None) is not None

            # deliberately no `getdel`: this is the fallback shape

        dumb = _Dumb()
        now = time.time()
        tok = "fallback-token"
        dumb.data[f"{nucleus._APPROVAL_TOKEN_PREFIX}{tok}"] = {
            "action": "a",
            "granted_level": "execute_approved",
            "operator_id": "probe",
            "created_at": now,
            "expires_at": now + 300,
        }
        monkeypatch.setattr(nucleus, "_config_store", dumb)
        monkeypatch.setattr(nucleus, "_DISTRIBUTED_STORE", True)

        from types import SimpleNamespace

        got: list[object] = []
        barrier = threading.Barrier(2)
        caller = SimpleNamespace(sub="probe")

        def consume() -> None:
            barrier.wait()
            record = nucleus._consume_approval(tok, caller)
            if record is not None:
                got.append(record)

        threads = [threading.Thread(target=consume) for _ in range(2)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()

        assert len(got) == 1, (
            f"a store with no atomic retirement left the lock as the only serialization, and it still "
            f"produced {len(got)} winners"
        )
