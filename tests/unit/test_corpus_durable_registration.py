# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The corpus is registered into SqlKnowledgeRegistry, and a database failure never empties chat.

The registry is a gate. When it cannot answer, chat falls back to the in-memory
gate built from the bundled, hash-pinned manifest (still bound by the pins and
the named approver), logs at ERROR and reports the degraded state.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from ai.assistant import corpus_sources as cs
from ai.assistant import knowledge, retrieval
from ai.knowledge import Asset, AssetState, LicenceReview, Source, SourceType, TrustStatus
from ai.knowledge.sql_registry import SqlKnowledgeRegistry
from database.models import (
    Base,
    KnowledgeAssetRow,
    KnowledgeAssetTransitionRow,
    KnowledgeSourceFlagChangeRow,
    KnowledgeSourceRow,
)
from tests.unit.test_retrieval_assistant import PROBES

_TABLES = [
    KnowledgeSourceRow.__table__,
    KnowledgeAssetRow.__table__,
    KnowledgeAssetTransitionRow.__table__,
    KnowledgeSourceFlagChangeRow.__table__,
]


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.delenv("CHAT_CORPUS_LICENCE_APPROVER", raising=False)
    cs.reset_gate()
    yield
    cs.reset_gate()


@pytest.fixture
def factory(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'k.db'}")
    Base.metadata.create_all(engine, tables=_TABLES)
    yield sessionmaker(bind=engine)
    engine.dispose()


def _keys(pool):
    return [(k, s.source, s.heading) for k, s in pool]


def _snapshot():
    return (
        _keys(retrieval.corpus()),
        {q: [c.key for c in retrieval.retrieve(q, limit=5)] for q, _ in PROBES},
        {q: retrieval.answer(q, reranker=None).text for q, _ in PROBES},
        {q: knowledge.platform_brief(q) for q, _ in PROBES[:3]},
    )


def _count(factory, model):
    with factory() as s:
        return s.scalar(select(func.count()).select_from(model))


def _bundled_snapshot():
    cs.reset_gate()
    return _snapshot()


def test_database_up_registers_the_corpus_idempotently_and_answers_identically(factory):
    expected = _bundled_snapshot()
    gate = cs.build_durable_gate(factory, ttl=0)
    cs.set_gate(gate)
    n_sources = len(cs.current_hashes())
    assert _count(factory, KnowledgeSourceRow) == n_sources
    assert _count(factory, KnowledgeAssetRow) == n_sources
    assert _count(factory, KnowledgeAssetTransitionRow) == 4 * n_sources
    with factory() as s:
        approved = s.scalar(
            select(func.count())
            .select_from(KnowledgeSourceFlagChangeRow)
            .where(
                KnowledgeSourceFlagChangeRow.field == "licence_review_status",
                KnowledgeSourceFlagChangeRow.new_value == "approved",
            )
        )
    assert approved == n_sources
    assert _snapshot() == expected
    assert cs.governance_status()["registry"] == "durable"

    # A second startup (another worker, a restart) adds nothing.
    cs.build_durable_gate(factory, ttl=0)
    assert _count(factory, KnowledgeSourceRow) == n_sources
    assert _count(factory, KnowledgeAssetRow) == n_sources
    assert _count(factory, KnowledgeAssetTransitionRow) == 4 * n_sources


def test_a_revoked_flag_in_the_database_removes_that_source(factory):
    cs.set_gate(cs.build_durable_gate(factory, ttl=0))
    assert any(k == "page" for k, _ in retrieval.corpus())
    SqlKnowledgeRegistry(factory).update_source_flags(
        cs.PAGES_SOURCE_ID, "reviewer@hopefx.example", "withdrawn", retrieval_allowed=False
    )
    assert not any(k == "page" for k, _ in retrieval.corpus())
    assert any(k == "fact" for k, _ in retrieval.corpus())
    # A restart does not quietly restore it.
    cs.build_durable_gate(factory, ttl=0)
    assert not any(k == "page" for k, _ in retrieval.corpus())


def test_a_foreign_tenants_approved_source_in_the_database_adds_nothing(factory):
    expected = _bundled_snapshot()
    gate = cs.build_durable_gate(factory, ttl=0)
    cs.set_gate(gate)
    registry = SqlKnowledgeRegistry(factory)
    foreign = Source(
        id="tenant-a:private-notes",
        provider="tenant-a",
        canonical_url="https://tenant-a.example/notes",
        source_type=SourceType.INTERNAL_EXPERIENCE,
        owner="tenant:a",
        retrieval_allowed=True,
        licence_review_status=LicenceReview.APPROVED,
        trust_status=TrustStatus.TRUSTED,
    )
    registry.add_source(foreign)
    from datetime import UTC, datetime

    registry.add_asset(
        Asset(
            id="tenant-a:notes@1",
            source=foreign,
            sha256="ab" * 32,
            event_time=None,
            published_time=None,
            ingested_time=datetime(2026, 1, 1, tzinfo=UTC),
        )
    )
    for st in (AssetState.REVIEWED, AssetState.QUARANTINED, AssetState.VALIDATED, AssetState.APPROVED):
        registry.transition("tenant-a:notes@1", st, reason="tenant approved", actor="tenant:a")
    assert _snapshot() == expected


def test_database_down_at_startup_falls_back_to_the_bundled_gate(caplog):
    expected = _bundled_snapshot()

    def broken():
        raise ConnectionError("db is down")

    with caplog.at_level("ERROR"):
        gate = cs.install_durable_registry(broken)
    assert gate is not None
    assert _snapshot() == expected, "chat must quote identical text with the database down"
    status = cs.governance_status()
    assert status["registry"] == "bundled_fallback"
    assert status["degraded"] is True
    assert "ConnectionError" in status["degraded_reason"]
    assert any(r.levelname == "ERROR" and "knowledge registry" in r.getMessage() for r in caplog.records)


def test_database_unreachable_when_the_tables_are_missing(tmp_path):
    expected = _bundled_snapshot()
    engine = create_engine(f"sqlite:///{tmp_path / 'empty.db'}")  # migration never applied
    cs.install_durable_registry(sessionmaker(bind=engine))
    assert _snapshot() == expected
    assert cs.governance_status()["degraded"] is True


def test_database_lost_after_startup_degrades_without_emptying_chat(factory, caplog):
    expected = _bundled_snapshot()
    gate = cs.build_durable_gate(factory, ttl=0)
    cs.set_gate(gate)
    assert _snapshot() == expected
    assert cs.governance_status()["degraded"] is False

    def boom(*_a, **_k):
        raise RuntimeError("connection lost")

    gate.primary.registry.find_by_hash = boom
    with caplog.at_level("ERROR"):
        assert _snapshot() == expected
    status = cs.governance_status()
    assert status["degraded"] is True and status["registry"] == "durable_degraded_using_bundled"
    assert sum(1 for r in caplog.records if r.levelname == "ERROR") >= 1


def test_the_fallback_is_still_governed_by_pins_and_the_named_approver(monkeypatch, caplog):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("CHAT_CORPUS_LICENCE_APPROVER", raising=False)
    cs.reset_gate()

    def broken():
        raise ConnectionError("down")

    cs.install_durable_registry(broken)
    assert retrieval.corpus() == [], "no named approver: the fallback refuses too"

    monkeypatch.setenv("CHAT_CORPUS_LICENCE_APPROVER", "owner@hopefx.example")
    cs.reset_gate()
    cs.install_durable_registry(broken)
    assert retrieval.corpus(), "a named approver makes the fallback quote"
    pins = cs.load_pins()
    pins.pop(cs.PAGES_SOURCE_ID)
    monkeypatch.setattr(cs, "load_pins", lambda: dict(pins))
    cs.reset_gate()
    cs.install_durable_registry(broken)
    assert not any(k == "page" for k, _ in retrieval.corpus())
    assert any(k == "fact" for k, _ in retrieval.corpus())


def test_the_database_recovers(factory):
    gate = cs.build_durable_gate(factory, ttl=0, retry_after_s=0)
    cs.set_gate(gate)
    real = gate.primary.registry.find_by_hash

    def boom(*_a, **_k):
        raise RuntimeError("blip")

    gate.primary.registry.find_by_hash = boom
    retrieval.corpus()
    assert cs.governance_status()["degraded"] is True
    gate.primary.registry.find_by_hash = real
    retrieval.corpus()
    assert cs.governance_status()["degraded"] is False


def test_startup_installs_the_durable_registry_and_status_reports_it():
    app_src = (Path(__file__).resolve().parents[2] / "app.py").read_text(encoding="utf-8")
    assert "install_durable_registry_async" in app_src, "nothing wires the durable corpus registry at startup"
    from api.chat import _fallback_status

    assert "corpus" in _fallback_status()
    assert set(_fallback_status()["corpus"]) >= {"registry", "degraded", "licence_approver", "pins"}


def test_a_content_cache_reset_keeps_the_durable_gate_installed(factory):
    gate = cs.build_durable_gate(factory, ttl=0)
    cs.set_gate(gate)
    knowledge.reset_caches()
    retrieval.reset_caches()
    assert cs.default_gate() is gate, "a cache reset must not silently swap the durable gate for the bundled one"
    assert cs.governance_status()["registry"] == "durable"
    assert retrieval.corpus()

    def boom(*_a, **_k):
        raise RuntimeError("db down during refresh")

    gate.primary.registry.register_probe = None
    gate.primary.register = boom
    knowledge.reset_caches()  # refresh cannot reach the registry: degrade, never empty
    assert cs.default_gate() is gate and gate.degraded
    assert retrieval.corpus()


def test_a_hanging_database_at_startup_is_recorded_and_chat_still_quotes():
    import asyncio
    import threading

    expected = _bundled_snapshot()
    release = threading.Event()

    def hang():
        release.wait(5)
        raise ConnectionError("never answers")

    async def main():
        await cs.install_durable_registry_async(hang, timeout=0.05)
        seen = cs.governance_status()
        snap = _snapshot()
        release.set()
        return seen, snap

    status, snap = asyncio.run(main())
    assert status["registry"] == "bundled_fallback" and status["degraded"] is True
    assert status["degraded_reason"] == "TimeoutError"
    assert snap == expected


def test_first_start_without_an_approver_then_one_is_named_and_the_app_restarts(factory, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("CHAT_CORPUS_LICENCE_APPROVER", raising=False)
    cs.reset_gate()
    cs.set_gate(cs.build_durable_gate(factory, ttl=0))
    assert retrieval.corpus() == []
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(KnowledgeSourceFlagChangeRow)) == 0

    monkeypatch.setenv("CHAT_CORPUS_LICENCE_APPROVER", "owner@hopefx.example")
    cs.reset_gate()
    cs.set_gate(cs.build_durable_gate(factory, ttl=0))
    assert retrieval.corpus(), "naming the approver and restarting must make the corpus retrievable"
    with factory() as s:
        actors = set(
            s.scalars(
                select(KnowledgeSourceFlagChangeRow.actor).where(
                    KnowledgeSourceFlagChangeRow.field == "licence_review_status"
                )
            )
        )
    assert actors == {"owner@hopefx.example"}


def test_an_asset_left_part_way_by_a_crashed_worker_is_completed(factory):
    pool = retrieval.ungated_corpus()
    sections = [(k, s) for k, s in pool if cs.source_id_for(k, s) == cs.PAGES_SOURCE_ID]
    registry = SqlKnowledgeRegistry(factory)
    gate = cs.CorpusGate(registry)
    # Simulate a worker that crashed after REVIEWED.
    gate._ensure_source(next(m for m in cs.MANIFEST if m.source_id == cs.PAGES_SOURCE_ID))
    gate._first_licence_decision(cs.PAGES_SOURCE_ID, gate._approver())
    sha = cs.content_sha256(s for _, s in sections)
    from datetime import UTC, datetime

    registry.add_asset(
        Asset(
            id=f"{cs.PAGES_SOURCE_ID}@{sha[:16]}",
            source=registry.get_source(cs.PAGES_SOURCE_ID),
            sha256=sha,
            event_time=None,
            published_time=None,
            ingested_time=datetime.now(UTC),
        )
    )
    registry.transition(f"{cs.PAGES_SOURCE_ID}@{sha[:16]}", AssetState.REVIEWED, reason="started", actor=cs.REGISTRAR)
    assert not gate.admitted_sources(pool)

    cs.set_gate(cs.build_durable_gate(factory, ttl=0))
    assert any(k == "page" for k, _ in retrieval.corpus())
    assert registry.get_asset(f"{cs.PAGES_SOURCE_ID}@{sha[:16]}").state is AssetState.APPROVED


def test_a_blocked_asset_is_not_resurrected_by_a_restart(factory):
    cs.set_gate(cs.build_durable_gate(factory, ttl=0))
    registry = SqlKnowledgeRegistry(factory)
    aid = cs.default_gate().registered[cs.PAGES_SOURCE_ID]
    registry.transition(aid, AssetState.BLOCKED, reason="withdrawn", actor="reviewer@hopefx.example")
    cs.set_gate(cs.build_durable_gate(factory, ttl=0))
    assert registry.get_asset(aid).state is AssetState.BLOCKED
    assert not any(k == "page" for k, _ in retrieval.corpus())
