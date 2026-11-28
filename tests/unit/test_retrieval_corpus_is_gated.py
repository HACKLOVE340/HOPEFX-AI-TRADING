# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The assistant's reference corpus passes through ``ai.knowledge.can_retrieve``.

Every section the keyless retrieval fallback, the abstention page list and the
model's platform brief draw from must belong to a source named in the committed
manifest (``ai/assistant/corpus_sources.py``) whose registered asset passes
``can_retrieve``. The registry is a GATE, never a content source: a foreign
source in the same registry, however permissive, adds nothing.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from ai.assistant import corpus_sources, knowledge, retrieval
from ai.knowledge import (
    Asset,
    AssetState,
    KnowledgeRegistry,
    LicenceReview,
    Source,
    SourceType,
    TrustStatus,
)
from tests.unit.test_retrieval_assistant import OFF_TOPIC, PROBES


@pytest.fixture(autouse=True)
def _fresh_gate():
    corpus_sources.reset_gate()
    yield
    corpus_sources.reset_gate()


def _keys(pool):
    return [(k, s.source, s.heading) for k, s in pool]


def _gate_with(registry: KnowledgeRegistry) -> corpus_sources.CorpusGate:
    gate = corpus_sources.CorpusGate(registry)
    gate.register(retrieval.ungated_corpus(), actor="test:registrar", reason="test registration")
    return gate


def test_the_default_gate_admits_exactly_the_bundled_corpus_in_order():
    ungated = _keys(retrieval.ungated_corpus())
    assert ungated, "the bundled corpus is empty; nothing to compare"
    assert _keys(retrieval.corpus()) == ungated


def test_an_empty_registry_admits_nothing():
    corpus_sources.set_gate(corpus_sources.CorpusGate(KnowledgeRegistry()))
    assert retrieval.corpus() == []
    assert knowledge.pages_matching("backtest") == []
    ans = retrieval.answer("How does the kill switch work?", reranker=None)
    assert not ans.answered


def test_every_registered_source_is_retrieval_only_and_audited():
    registry = KnowledgeRegistry()
    gate = _gate_with(registry)
    assert gate.registered, "nothing was registered"
    for source_id, asset_id in gate.registered.items():
        src = registry.get_source(source_id)
        assert src.retrieval_allowed is True
        assert src.training_allowed is False, "the corpus is never cleared for training here"
        assert src.licence_review_status is LicenceReview.APPROVED
        asset = registry.get_asset(asset_id)
        assert asset.state is AssetState.APPROVED
        assert [t.to_state for t in asset.audit] == [
            AssetState.REVIEWED,
            AssetState.QUARANTINED,
            AssetState.VALIDATED,
            AssetState.APPROVED,
        ]
        assert all(t.actor == "test:registrar" and t.reason for t in asset.audit)


def test_revoking_retrieval_on_one_source_removes_only_that_source():
    registry = KnowledgeRegistry()
    corpus_sources.set_gate(_gate_with(registry))
    before = retrieval.corpus()
    assert any(k == "page" for k, _ in before)

    registry.update_source_flags(
        corpus_sources.PAGES_SOURCE_ID, "test:owner", "withdrawn for review", retrieval_allowed=False
    )

    after = retrieval.corpus()
    assert not any(k == "page" for k, _ in after)
    assert _keys(after) == [x for x in _keys(before) if x[0] != "page"]
    assert knowledge.pages_matching("backtest") == []
    assert "## Pages in the web app" not in knowledge.platform_brief("where do I run a backtest?")
    # The abstention no longer lists pages either.
    assert "Pages that may help" not in retrieval.answer("recipe for banana bread").text


def test_a_pending_licence_review_or_unapproved_asset_is_refused():
    registry = KnowledgeRegistry()
    corpus_sources.set_gate(_gate_with(registry))
    registry.update_source_flags(
        corpus_sources.FACTS_SOURCE_ID, "test:owner", "licence re-review", licence_review_status="pending"
    )
    assert not any(s.source == "platform_facts" for k, s in retrieval.corpus() if k == "fact")
    assert all(f.source != "platform_facts" for f in knowledge.gated_facts())
    kill_switch_fact = next(s for s in knowledge.curated_facts() if s.source == "platform_facts")
    assert kill_switch_fact.body[:60] not in knowledge.platform_brief(kill_switch_fact.heading)

    # An asset blocked after approval is refused too.
    registry2 = KnowledgeRegistry()
    gate2 = _gate_with(registry2)
    corpus_sources.set_gate(gate2)
    asset = registry2.get_asset(gate2.registered[corpus_sources.PAGES_SOURCE_ID])
    asset.transition(AssetState.BLOCKED, reason="test block", actor="test:owner")
    assert not any(k == "page" for k, _ in retrieval.corpus())


def test_changed_content_is_not_admitted_under_the_old_approval(monkeypatch):
    registry = KnowledgeRegistry()
    corpus_sources.set_gate(_gate_with(registry))
    real = retrieval.ungated_corpus()
    edited = [
        (k, knowledge.Section(s.source, s.heading, s.body + " EDITED")) if k == "registry" else (k, s) for k, s in real
    ]
    monkeypatch.setattr(retrieval, "ungated_corpus", lambda: edited)
    assert not any(k == "registry" for k, _ in retrieval.corpus())


def test_a_foreign_tenants_approved_source_adds_nothing():
    """Isolation: the registry gates the manifest; it is never read as content."""
    registry = KnowledgeRegistry()
    gate = _gate_with(registry)
    corpus_sources.set_gate(gate)
    keys_before = _keys(retrieval.corpus())
    briefs_before = {q: knowledge.platform_brief(q) for q, _ in PROBES[:3]}
    answers_before = {q: retrieval.answer(q, reranker=None).text for q, _ in PROBES[:3]}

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
    asset = Asset(
        id="tenant-a:notes@1",
        source=foreign,
        sha256="ab" * 32,
        event_time=None,
        published_time=None,
        ingested_time=datetime(2026, 1, 1, tzinfo=UTC),
    )
    registry.add_asset(asset)
    for state in (AssetState.REVIEWED, AssetState.QUARANTINED, AssetState.VALIDATED, AssetState.APPROVED):
        asset.transition(state, reason="tenant approved", actor="tenant:a")

    assert _keys(retrieval.corpus()) == keys_before
    assert {q: knowledge.platform_brief(q) for q, _ in PROBES[:3]} == briefs_before
    assert {q: retrieval.answer(q, reranker=None).text for q, _ in PROBES[:3]} == answers_before
    assert all(not s.source.startswith("tenant-a") for _, s in retrieval.corpus())


def test_the_gate_works_on_the_durable_registry(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from ai.knowledge.sql_registry import SqlKnowledgeRegistry
    from database.models import (
        Base,
        KnowledgeAssetRow,
        KnowledgeAssetTransitionRow,
        KnowledgeSourceFlagChangeRow,
        KnowledgeSourceRow,
    )

    engine = create_engine(f"sqlite:///{tmp_path / 'k.db'}")
    Base.metadata.create_all(
        engine,
        tables=[
            KnowledgeSourceRow.__table__,
            KnowledgeAssetRow.__table__,
            KnowledgeAssetTransitionRow.__table__,
            KnowledgeSourceFlagChangeRow.__table__,
        ],
    )
    registry = SqlKnowledgeRegistry(sessionmaker(bind=engine))
    gate = corpus_sources.CorpusGate(registry)
    gate.register(retrieval.ungated_corpus(), actor="test:registrar", reason="durable registration")
    corpus_sources.set_gate(gate)
    assert _keys(retrieval.corpus()) == _keys(retrieval.ungated_corpus())
    # Registering again is idempotent: same assets, no duplicate rows.
    again = corpus_sources.CorpusGate(registry)
    again.register(retrieval.ungated_corpus(), actor="test:registrar", reason="durable registration")
    assert again.registered == gate.registered

    registry.update_source_flags(corpus_sources.PAGES_SOURCE_ID, "test:owner", "withdrawn", retrieval_allowed=False)
    assert not any(k == "page" for k, _ in retrieval.corpus())


def test_the_eval_is_unchanged_under_the_gate(monkeypatch):
    """Per-probe ranks and answer texts under the gate equal the ungated ones."""
    gated = {q: [c.key for c in retrieval.retrieve(q, limit=5)] for q, _ in PROBES}
    gated_text = {q: retrieval.answer(q, reranker=None).text for q, _ in PROBES}
    gated_abstain = [retrieval.answer(q, reranker=None).answered for q in OFF_TOPIC]
    monkeypatch.setattr(retrieval, "corpus", retrieval.ungated_corpus)
    assert {q: [c.key for c in retrieval.retrieve(q, limit=5)] for q, _ in PROBES} == gated
    assert {q: retrieval.answer(q, reranker=None).text for q, _ in PROBES} == gated_text
    assert gated_abstain == [False] * len(OFF_TOPIC)


def test_reset_caches_rebuilds_the_gate_from_the_current_text():
    first = corpus_sources.default_gate()
    retrieval.reset_caches()
    second = corpus_sources.default_gate()
    assert second is not first
    assert second.registered == first.registered  # same text, same content-addressed assets
    knowledge.reset_caches()
    assert corpus_sources.default_gate() is not second


def test_an_unreadable_document_registry_contributes_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(knowledge, "_ROOT", tmp_path)
    retrieval._registry_sections.cache_clear()
    try:
        assert retrieval._registry_sections() == ()
    finally:
        retrieval._registry_sections.cache_clear()


def test_lookup_rendering_and_refusals_without_a_caller():
    import asyncio

    assert "not available (down)" in retrieval._render("account_balance", {"available": False, "reason": "down"})
    text = retrieval._render("account_balance", {"available": True, "data": {"balance": 10, "nested": {}}})
    assert "balance: 10" in text and "nested" not in text
    assert "(no scalar fields)" in retrieval._render("risk_status", {"available": True, "data": {}})
    assert asyncio.run(retrieval.lookup("how does prop-firm mode work", object())) is None
    assert asyncio.run(retrieval.lookup("what is my balance?", None)) is None
