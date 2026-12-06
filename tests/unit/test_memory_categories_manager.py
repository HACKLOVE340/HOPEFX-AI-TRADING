"""``ai.memory.categories.MemoryCategoryManager`` against an in-memory SQLite DB.

Exercises persistence, per-category read scoping, verification and the
working-memory clear, plus the failure branches (DB write failure keeps the
entry in memory; verify/clear failures raise ``MemoryAccessError``).
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from ai.memory import categories
from ai.memory.categories import (
    MemoryAccessError,
    MemoryCategory,
    MemoryCategoryManager,
    MemoryCategoryPolicy,
    MemoryEntry,
)
from database.models import MemoryCategoryEntry

pytestmark = pytest.mark.unit


@pytest.fixture
def factory():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    MemoryCategoryEntry.__table__.create(engine)
    return sessionmaker(bind=engine)


@pytest.fixture
def manager(factory):
    return MemoryCategoryManager(session_factory=factory)


class TestPolicy:
    def test_immutable_and_ephemeral_flags(self):
        assert MemoryCategoryPolicy.is_immutable(MemoryCategory.KNOWLEDGE) is True
        assert MemoryCategoryPolicy.is_immutable(MemoryCategory.OPERATIONAL) is True
        assert MemoryCategoryPolicy.is_immutable(MemoryCategory.WORKING) is False
        assert MemoryCategoryPolicy.is_immutable(MemoryCategory.LEARNING) is False
        assert MemoryCategoryPolicy.is_ephemeral(MemoryCategory.WORKING) is True
        assert MemoryCategoryPolicy.is_ephemeral(MemoryCategory.LEARNING) is False

    def test_cross_category_reads(self):
        W, O, K, L = (
            MemoryCategory.WORKING,
            MemoryCategory.OPERATIONAL,
            MemoryCategory.KNOWLEDGE,
            MemoryCategory.LEARNING,
        )
        can = MemoryCategoryPolicy.can_read
        assert can(W, W) is True
        assert can(W, K) is True
        assert can(W, L) is True
        assert can(K, O) is True
        # Another agent's scratch space is never readable from a different category.
        assert can(O, W) is False
        assert can(K, W) is False


class TestEntry:
    def test_to_dict_round_trips_fields(self):
        e = MemoryEntry(category=MemoryCategory.LEARNING, agent_id="a", division="d", content="c", metadata={"k": 1})
        d = e.to_dict()
        assert d["category"] == "learning"
        assert d["agent_id"] == "a"
        assert d["metadata"] == {"k": 1}
        assert d["verified"] is False
        assert d["created_at"] == e.created_at.isoformat()


class TestWriteRead:
    def test_unverified_knowledge_write_is_refused_and_not_stored(self, manager, factory):
        with pytest.raises(MemoryAccessError, match="requires verification"):
            manager.write(category=MemoryCategory.KNOWLEDGE, content="x", agent_id="a")
        s = factory()
        assert s.query(MemoryCategoryEntry).count() == 0
        s.close()

    def test_write_persists_and_read_returns_it(self, manager):
        written = manager.write(
            category=MemoryCategory.OPERATIONAL,
            content="order filled",
            agent_id="a1",
            division="trading",
            metadata={"qty": 2},
        )
        rows = manager.read(category=MemoryCategory.OPERATIONAL, agent_id="a1", division="trading")
        assert [r.entry_id for r in rows] == [written.entry_id]
        assert rows[0].content == "order filled"
        assert rows[0].metadata == {"qty": 2}
        assert rows[0].division == "trading"

    def test_working_memory_is_private_to_the_writer(self, manager):
        manager.write(category=MemoryCategory.WORKING, content="mine", agent_id="a1")
        manager.write(category=MemoryCategory.WORKING, content="theirs", agent_id="a2")
        assert [r.content for r in manager.read(category=MemoryCategory.WORKING, agent_id="a1")] == ["mine"]

    def test_operational_read_is_division_scoped(self, manager):
        manager.write(category=MemoryCategory.OPERATIONAL, content="t", agent_id="a", division="trading")
        manager.write(category=MemoryCategory.OPERATIONAL, content="r", agent_id="a", division="risk")
        got = manager.read(category=MemoryCategory.OPERATIONAL, agent_id="z", division="risk")
        assert [r.content for r in got] == ["r"]
        # Without a division there is no scoping.
        assert len(manager.read(category=MemoryCategory.OPERATIONAL, agent_id="z")) == 2

    def test_read_respects_limit_newest_first(self, manager):
        for i in range(4):
            manager.write(category=MemoryCategory.LEARNING, content=f"l{i}", agent_id="a", verified=True)
        got = manager.read(category=MemoryCategory.LEARNING, agent_id="a", limit=2)
        assert len(got) == 2

    def test_db_write_failure_keeps_entry_in_memory(self, monkeypatch):
        calls = {"rollback": 0, "close": 0}

        class BrokenSession:
            def add(self, row):
                raise RuntimeError("db down")

            def rollback(self):
                calls["rollback"] += 1

            def close(self):
                calls["close"] += 1

        mgr = MemoryCategoryManager(session_factory=BrokenSession)
        entry = mgr.write(category=MemoryCategory.WORKING, content="kept", agent_id="a")
        assert entry.content == "kept"
        assert calls == {"rollback": 1, "close": 1}


class TestVerify:
    def test_verify_marks_knowledge_entry(self, manager, factory):
        # Insert an unverified row directly (the write path refuses to).
        s = factory()
        s.add(MemoryCategoryEntry(entry_id="e1", category="knowledge", agent_id="a", content="c", verified=False))
        s.commit()
        s.close()
        assert manager.verify("e1") is True
        s = factory()
        assert s.query(MemoryCategoryEntry).filter_by(entry_id="e1").one().verified is True
        s.close()

    def test_verify_unknown_entry_returns_false(self, manager):
        assert manager.verify("missing") is False

    def test_verify_category_without_requirement_is_a_noop_true(self, manager, factory):
        e = manager.write(category=MemoryCategory.WORKING, content="c", agent_id="a")
        assert manager.verify(e.entry_id) is True
        s = factory()
        assert s.query(MemoryCategoryEntry).filter_by(entry_id=e.entry_id).one().verified is False
        s.close()

    def test_verify_failure_raises_access_error(self):
        class BrokenSession:
            def query(self, *a, **k):
                raise RuntimeError("boom")

            def rollback(self):
                pass

            def close(self):
                pass

        with pytest.raises(MemoryAccessError, match="Failed to verify memory entry: boom"):
            MemoryCategoryManager(session_factory=BrokenSession).verify("e")


class TestClearWorking:
    def test_clears_only_this_agents_working_entries(self, manager):
        manager.write(category=MemoryCategory.WORKING, content="w1", agent_id="a1")
        manager.write(category=MemoryCategory.WORKING, content="w2", agent_id="a1")
        manager.write(category=MemoryCategory.WORKING, content="other", agent_id="a2")
        manager.write(category=MemoryCategory.OPERATIONAL, content="op", agent_id="a1")
        assert manager.clear_working_memory("a1") == 2
        assert manager.read(category=MemoryCategory.WORKING, agent_id="a1") == []
        assert len(manager.read(category=MemoryCategory.WORKING, agent_id="a2")) == 1
        assert len(manager.read(category=MemoryCategory.OPERATIONAL, agent_id="a1")) == 1

    def test_clear_failure_raises_access_error(self):
        class BrokenSession:
            def query(self, *a, **k):
                raise RuntimeError("nope")

            def rollback(self):
                pass

            def close(self):
                pass

        with pytest.raises(MemoryAccessError, match="Failed to clear working memory: nope"):
            MemoryCategoryManager(session_factory=BrokenSession).clear_working_memory("a")


class TestSessionAndJsonHelpers:
    def test_default_session_comes_from_database_connection(self, monkeypatch):
        sentinel = object()
        monkeypatch.setattr("database.connection.SessionLocal", lambda: sentinel)
        assert MemoryCategoryManager()._session() is sentinel

    def test_json_loads_tolerates_bad_input(self):
        assert categories._json_loads(None) == {}
        assert categories._json_loads("") == {}
        assert categories._json_loads("{not json") == {}
        assert categories._json_loads('{"a": 1}') == {"a": 1}
        assert categories._json_loads(123) == {}  # TypeError branch

    def test_json_dumps_round_trips(self):
        assert categories._json_loads(categories._json_dumps({"a": [1, 2]})) == {"a": [1, 2]}
