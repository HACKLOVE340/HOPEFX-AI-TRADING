"""ConfigStore's Redis and database paths: what each read and write promises when Redis
answers, when it fails, and when the database is the only witness.

Redis is a small in-memory fake that records calls; the database is a real SQLite file.
The properties: a failed Redis write never turns a durable DB write into a failure;
`getdel` takes a key once, decided by the database, and clears the cached copy so a
later `get()` cannot hand back a spent value; and `*_with_status` reads distinguish
"absent" from "nobody answered".
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.config_store import ConfigStore


class FakeRedis:
    def __init__(self, fail: set[str] | None = None) -> None:
        self.data: dict[str, str] = {}
        self.published: list[tuple[str, str]] = []
        self.fail = fail or set()

    def _maybe_fail(self, op: str) -> None:
        if op in self.fail:
            raise ConnectionError(f"redis {op} down")

    def get(self, k):
        self._maybe_fail("get")
        return self.data.get(k)

    def set(self, k, v):
        self._maybe_fail("set")
        self.data[k] = v

    def delete(self, k):
        self._maybe_fail("delete")
        self.data.pop(k, None)

    def getdel(self, k):
        self._maybe_fail("getdel")
        return self.data.pop(k, None)

    def publish(self, ch, msg):
        self._maybe_fail("publish")
        self.published.append((ch, msg))


@pytest.fixture
def db(tmp_path):
    from database.models import ConfigStore as Model

    engine = create_engine(f"sqlite:///{tmp_path / 'cfg.db'}", future=True)
    Model.__table__.create(engine)
    return sessionmaker(bind=engine, future=True)


def _store(db_factory=None, redis=None) -> ConfigStore:
    store = ConfigStore()
    store._db_session = (lambda: db_factory()) if db_factory else (lambda: None)
    store._redis = lambda: redis
    return store


def test_set_then_get_round_trips_through_db_and_redis(db):
    r = FakeRedis()
    store = _store(db, r)
    assert store.set("k", {"a": 1}, changed_by="ops") is True
    assert json.loads(r.data["hopefx:config:k"]) == {"a": 1}
    assert r.published and json.loads(r.published[0][1])["changed_by"] == "ops"
    assert store.get("k") == {"a": 1}


def test_a_failed_redis_write_does_not_fail_a_durable_db_write(db):
    store = _store(db, FakeRedis(fail={"set"}))
    assert store.set("k", 5) is True
    assert _store(db).get("k") == 5


def test_set_refuses_when_the_database_cannot_be_written():
    assert _store(None, FakeRedis()).set("k", 1) is False


def test_get_warms_redis_from_the_db_and_survives_a_redis_read_error(db):
    _store(db).set("k", [1, 2])
    r = FakeRedis(fail={"get"})
    assert _store(db, r).get("k") == [1, 2]
    assert json.loads(r.data["hopefx:config:k"]) == [1, 2]


def test_get_returns_the_default_when_no_source_has_the_key(db):
    assert _store(db, FakeRedis()).get("missing", default="d") == "d"


def test_delete_removes_from_both_and_announces_it(db):
    r = FakeRedis()
    store = _store(db, r)
    store.set("k", 1)
    store.delete("k")
    assert "hopefx:config:k" not in r.data
    assert _store(db).get("k") is None


def test_getdel_takes_the_key_from_the_db_and_the_redis_cache(db):
    r = FakeRedis()
    store = _store(db, r)
    store.set("tok", {"op": "alice"})
    assert store.getdel("tok") == (True, {"op": "alice"})
    assert "hopefx:config:tok" not in r.data, "a stale cached copy would be read back by get()"
    assert _store(db).get("tok") is None, "a spent token must not survive in the DB"
    assert any(json.loads(m).get("deleted") for _c, m in r.published)
    assert store.getdel("tok") == (True, None), "a key can be taken once"


def test_getdel_for_a_missing_key_is_answered_and_empty(db):
    assert _store(db, FakeRedis()).getdel("nothing") == (True, None)


def test_getdel_ignores_a_cached_value_the_db_does_not_hold(db):
    """The database is the source of truth (`set` writes it first and fails without
    it); a Redis-only value is not something anyone can take."""
    r = FakeRedis()
    r.data["hopefx:config:tok"] = json.dumps({"stale": True})
    assert _store(db, r).getdel("tok") == (True, None)


def test_getdel_survives_a_redis_outage_after_the_db_decided(db):
    _store(db).set("tok", 1)
    store = _store(db, FakeRedis(fail={"delete", "publish"}))
    assert store.getdel("tok") == (True, 1)
    assert _store(db).get("tok") is None


def test_getdel_without_a_database_says_so_and_takes_nothing():
    r = FakeRedis()
    r.data["hopefx:config:tok"] = json.dumps("still-here")
    assert _store(None, r).getdel("tok") == (False, None)
    assert "hopefx:config:tok" in r.data


def test_getdel_on_a_broken_session_is_unanswered_not_absent():
    class Broken:
        def query(self, *_a):
            raise RuntimeError("db gone")

        def close(self):
            pass

        def rollback(self):
            pass

    assert _store(lambda: Broken(), None).getdel("k") == (False, None)


def test_two_takers_of_one_key_get_it_once(db):
    """The race that `get()` then `delete()` loses: both takers read the row before
    either deletes it. Forced deterministically here — the second taker runs to
    completion between the first taker's read and its DELETE — so the only thing
    deciding the winner is the DELETE's row count."""
    from sqlalchemy import event

    _store(db).set("tok", {"op": "root"})
    engine = db.kw["bind"]
    results: list[tuple[bool, object]] = []
    fired = {"done": False}

    def before(_conn, _cursor, statement, *_a):
        if statement.lstrip().upper().startswith("DELETE") and not fired["done"]:
            fired["done"] = True
            results.append(_store(db).getdel("tok"))  # the other worker, on its own session

    event.listen(engine, "before_cursor_execute", before)
    try:
        results.insert(0, _store(db).getdel("tok"))
    finally:
        event.remove(engine, "before_cursor_execute", before)

    assert fired["done"], "the interleaving never happened, so this test proved nothing"
    values = [v for _ok, v in results]
    assert all(ok for ok, _v in results)
    assert values.count({"op": "root"}) == 1, f"the key was taken {values.count({'op': 'root'})} times: {values}"
    assert values.count(None) == 1


def test_get_with_status_distinguishes_absent_from_unanswered(db):
    assert _store(db).get_with_status("k") == (None, True)
    _store(db).set("k", 3)
    assert _store(db).get_with_status("k") == (3, True)
    r = FakeRedis()
    r.data["hopefx:config:k"] = json.dumps(7)
    assert _store(None, r).get_with_status("k") == (7, True)
    assert _store(None, FakeRedis(fail={"get"})).get_with_status("k") == (None, False)
    assert _store(None, None).get_with_status("k") == (None, False)


def test_read_with_status_never_trusts_redis(db):
    r = FakeRedis()
    r.data["hopefx:config:egress"] = json.dumps({"allow": True})
    assert _store(None, r).read_with_status("egress") == (None, False)
    assert _store(db, r).read_with_status("egress") == (None, True)
    _store(db).set("egress", {"allow": False})
    assert _store(db, r).read_with_status("egress") == ({"allow": False}, True)


def test_a_broken_session_reads_as_unanswered():
    class Broken:
        def query(self, *_a):
            raise RuntimeError("db gone")

        def close(self):
            pass

        def rollback(self):
            pass

    store = _store(lambda: Broken(), None)
    assert store.read_with_status("k") == (None, False)
    assert store.get_with_status("k") == (None, False)
    assert store.get("k", default=0) == 0
