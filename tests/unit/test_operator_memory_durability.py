# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Operator memory persists across process-cache loss without crossing owners."""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from ai.memory import governance, store, tiers
from ai.memory.operator_sql_backend import SqlOperatorMemoryBackend
from database.models import OperatorMemoryEntry

pytestmark = pytest.mark.unit


@pytest.fixture
def durable_memory():
    engine = create_engine("sqlite:///:memory:")
    OperatorMemoryEntry.__table__.create(engine)
    backend = SqlOperatorMemoryBackend(sessionmaker(bind=engine))
    store.reset_for_testing()
    governance.reset_for_testing()
    tiers.reset_for_testing()
    tiers.set_backend(backend)
    yield backend
    governance.reset_for_testing()
    tiers.reset_for_testing()
    store.reset_for_testing()
    engine.dispose()


def _restart(backend: SqlOperatorMemoryBackend) -> None:
    """Drop process caches while retaining the database, as a restart would."""
    governance.reset_for_testing()
    tiers.reset_for_testing()
    tiers.set_backend(backend)


def test_session_project_and_approved_long_term_survive_restart(durable_memory):
    tiers.remember(
        "session",
        operator="alice",
        session_id="alice:tab-a",
        kind="user_message",
        value="session",
        source="test",
    )
    tiers.remember("project", operator="alice", kind="task", value="project", source="test")
    tiers._remember_approved_long_term(
        operator="alice",
        kind="fact",
        value="approved",
        source="test",
        approved_by="alice",
        approved_at="test",
    )

    _restart(durable_memory)

    assert [row["value"] for row in tiers.recall("session", operator="alice")] == ["session"]
    assert [row["value"] for row in tiers.recall("project", operator="alice")] == ["project"]
    assert [row["value"] for row in tiers.recall("long_term", operator="alice")] == ["approved"]


def test_working_memory_never_survives_restart(durable_memory):
    tiers.remember("working", operator="alice", kind="scratch", value="mid-turn", source="test")
    _restart(durable_memory)
    assert tiers.recall("working", operator="alice") == []


def test_session_clear_deletes_only_that_session_from_durable_storage(durable_memory):
    for session_id in ("alice:tab-a", "alice:tab-b"):
        tiers.remember(
            "session",
            operator="alice",
            session_id=session_id,
            kind="user_message",
            value=session_id,
            source="test",
        )
    _restart(durable_memory)

    tiers.end_session("alice", session_id="alice:tab-a")
    _restart(durable_memory)

    rows = tiers.recall("session", operator="alice")
    assert [row["session_id"] for row in rows] == ["alice:tab-b"]


def test_correction_after_restart_is_durable(durable_memory):
    entry = tiers.remember("project", operator="alice", kind="fact", value="old", source="test")
    _restart(durable_memory)

    corrected = governance.correct(entry["id"], operator="alice", value="new", by="alice")
    assert corrected is not None
    _restart(durable_memory)

    stored = tiers.find(entry["id"], operator="alice")
    assert stored is not None
    assert stored["value"] == "new"
    assert stored["corrected_from"] == "old"


def test_forget_deletes_durable_operator_rows_and_not_another_owner(durable_memory):
    tiers.remember("project", operator="alice", kind="fact", value="alice", source="test")
    tiers.remember("project", operator="bob", kind="fact", value="bob", source="test")
    _restart(durable_memory)

    result = governance.forget(operator="alice")
    assert result.complete is True
    assert result.durable_rows == 1
    _restart(durable_memory)

    assert tiers.recall("project", operator="alice") == []
    assert [row["value"] for row in tiers.recall("project", operator="bob")] == ["bob"]


def test_memory_ids_do_not_repeat_after_process_cache_reset(durable_memory):
    first = tiers.remember("project", operator="alice", kind="fact", value=1, source="test")
    _restart(durable_memory)
    second = tiers.remember("project", operator="alice", kind="fact", value=2, source="test")
    assert first["id"] != second["id"]
