# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Durable knowledge registry (AI domains 28/43)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from ai.knowledge import (
    Asset,
    AssetState,
    DuplicateAsset,
    IllegalTransition,
    KnowledgeRegistry,
    LicenceReview,
    Source,
    SourceType,
    can_retrieve,
    can_train,
)
from ai.knowledge.sql_registry import SqlKnowledgeRegistry
from database.models import (
    Base,
    KnowledgeAssetRow,
    KnowledgeAssetTransitionRow,
    KnowledgeSourceFlagChangeRow,
    KnowledgeSourceRow,
)

T0 = datetime(2026, 1, 1, tzinfo=UTC)
TABLES = [
    KnowledgeSourceRow.__table__,
    KnowledgeAssetRow.__table__,
    KnowledgeAssetTransitionRow.__table__,
    KnowledgeSourceFlagChangeRow.__table__,
]
PATH = [
    AssetState.REVIEWED,
    AssetState.QUARANTINED,
    AssetState.VALIDATED,
    AssetState.APPROVED,
]


def _factory(url: str):
    engine = create_engine(url)
    event.listen(engine, "connect", lambda c, _r: c.execute("PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(engine, tables=TABLES)
    return sessionmaker(bind=engine)


@pytest.fixture
def db_url(tmp_path) -> str:
    return f"sqlite:///{tmp_path / 'knowledge.db'}"


@pytest.fixture
def reg(db_url) -> SqlKnowledgeRegistry:
    return SqlKnowledgeRegistry(_factory(db_url))


def src(**kw) -> Source:
    base = {
        "id": "s1",
        "provider": "p",
        "canonical_url": "https://example.invalid",
        "source_type": SourceType.DOCUMENTATION,
        "owner": "hope",
    }
    base.update(kw)
    return Source(**base)


def asset(source: Source, h: str = "a" * 64, aid: str | None = None) -> Asset:
    return Asset(
        id=aid or "x" + h[:4],
        source=source,
        sha256=h,
        event_time=T0,
        published_time=T0,
        ingested_time=T0 + timedelta(days=1),
    )


def test_round_trip_source_and_asset(reg):
    s = reg.add_source(src(licence="CC-BY-4.0", retention_days=30))
    reg.add_asset(asset(s))
    got = reg.get_source("s1")
    assert got == s
    a = reg.get_asset("xaaaa")
    assert a.source == s
    assert a.state is AssetState.DISCOVERED
    assert a.ingested_time == T0 + timedelta(days=1)
    assert a.ingested_time.tzinfo is not None
    assert a.available_time == a.ingested_time
    assert reg.find_by_hash("a" * 64).id == "xaaaa"
    assert reg.find_by_hash("b" * 64) is None


def test_survives_restart_and_guards_reuse_same_logic(db_url):
    first = SqlKnowledgeRegistry(_factory(db_url))
    s = first.add_source(src())
    first.add_asset(asset(s))
    first.update_source_flags(
        "s1", "hope", "licence reviewed", retrieval_allowed=True, licence_review_status=LicenceReview.APPROVED
    )
    for to in PATH:
        first.transition("xaaaa", to, reason="ok", actor="hope")

    second = SqlKnowledgeRegistry(_factory(db_url))
    a = second.get_asset("xaaaa")
    assert a.state is AssetState.APPROVED
    assert [t.to_state for t in a.audit] == PATH
    assert can_retrieve(a) is True
    assert can_train(a) is False  # training needs its own flag
    assert len(second.flag_history("s1")) == 2


def test_duplicate_hash_refused(reg):
    s = reg.add_source(src())
    reg.add_asset(asset(s))
    with pytest.raises(DuplicateAsset):
        reg.add_asset(asset(s, aid="other"))


def test_dedup_is_enforced_by_the_database(reg, db_url, monkeypatch):
    s = reg.add_source(src())
    reg.add_asset(asset(s))
    # Bypass the Python check: the registry must still refuse via the constraint.
    monkeypatch.setattr(reg, "find_by_hash", lambda _h: None)
    with pytest.raises(DuplicateAsset):
        reg.add_asset(asset(s, aid="other"))
    # And a raw insert that never touches the registry is refused too.
    session = _factory(db_url)()
    session.add(
        KnowledgeAssetRow(
            id="raw",
            source_id="s1",
            sha256="a" * 64,
            state="discovered",
            ingested_time=T0,
            available_time=T0,
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()
    session.close()


def test_transition_history_is_ordered(reg):
    s = reg.add_source(src())
    reg.add_asset(asset(s))
    for i, to in enumerate(PATH):
        reg.transition("xaaaa", to, reason=f"step {i}", actor="hope", at=T0 + timedelta(hours=i))
    audit = reg.get_asset("xaaaa").audit
    assert [(t.from_state, t.to_state) for t in audit] == list(
        zip([AssetState.DISCOVERED, *PATH[:-1]], PATH, strict=True)
    )
    assert [t.reason for t in audit] == [f"step {i}" for i in range(len(PATH))]
    assert all(t.at.tzinfo is not None for t in audit)


def test_illegal_transition_still_refused_and_writes_nothing(reg):
    s = reg.add_source(src())
    reg.add_asset(asset(s))
    with pytest.raises(IllegalTransition):
        reg.transition("xaaaa", AssetState.PRODUCTION, reason="skip", actor="hope")
    with pytest.raises(IllegalTransition):
        reg.transition("xaaaa", AssetState.REVIEWED, reason=" ", actor="hope")
    a = reg.get_asset("xaaaa")
    assert a.state is AssetState.DISCOVERED
    assert a.audit == []


def test_flag_audit_records_who_when_field_old_new_reason(reg):
    reg.add_source(src())
    entries = reg.update_source_flags("s1", "hope", "terms allow it", training_allowed=True, retention_days=90)
    assert {e.field for e in entries} == {"training_allowed", "retention_days"}
    hist = reg.flag_history("s1")
    by_field = {h.field: h for h in hist}
    assert (by_field["training_allowed"].old, by_field["training_allowed"].new) == ("false", "true")
    assert (by_field["retention_days"].old, by_field["retention_days"].new) == ("null", "90")
    assert all(h.actor == "hope" and h.reason == "terms allow it" and h.at.tzinfo for h in hist)
    assert reg.get_source("s1").training_allowed is True


def test_flag_change_and_audit_are_atomic(reg, monkeypatch):
    reg.add_source(src())
    import database.models as m

    def boom(**_kw):
        raise RuntimeError("audit write failed")

    # The source row is mutated before the audit row is built; if the audit
    # cannot be written the flag change must not land either.
    monkeypatch.setattr(m, "KnowledgeSourceFlagChangeRow", boom)
    with pytest.raises(RuntimeError):
        reg.update_source_flags("s1", "hope", "x", retrieval_allowed=True)
    monkeypatch.undo()
    assert reg.get_source("s1").retrieval_allowed is False
    assert reg.flag_history("s1") == []


def test_flag_update_validation(reg):
    reg.add_source(src())
    with pytest.raises(ValueError):
        reg.update_source_flags("s1", "hope", "x", owner="mallory")
    with pytest.raises(ValueError):
        reg.update_source_flags("s1", "", "x", retrieval_allowed=True)
    with pytest.raises(ValueError):
        reg.update_source_flags("s1", "hope", "x", retrieval_allowed="yes")
    assert reg.flag_history("s1") == []


def test_in_memory_registry_audits_flag_changes_too():
    reg = KnowledgeRegistry()
    reg.add_source(src())
    entries = reg.update_source_flags("s1", "hope", "approved", licence_review_status="approved")
    assert [(e.field, e.old, e.new) for e in entries] == [("licence_review_status", "pending", "approved")]
    assert reg.get_source("s1").licence_review_status is LicenceReview.APPROVED
    assert reg.flag_history("s1") == entries
    # A no-op change writes no audit entry.
    assert reg.update_source_flags("s1", "hope", "again", licence_review_status="approved") == []
