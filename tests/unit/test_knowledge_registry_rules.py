"""ai/knowledge/registry.py: what an asset may be used for, and what the registry refuses."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from ai.knowledge import AssetState, IllegalTransition, LicenceReview, Source, SourceType
from ai.knowledge.registry import (
    Asset,
    DuplicateAsset,
    KnowledgeRegistry,
    TemporalIntegrityError,
    can_retrieve,
    can_train,
)
from ml import training_clearance

T0 = datetime(2026, 1, 1, tzinfo=UTC)
APPROVE_PATH = [AssetState.REVIEWED, AssetState.QUARANTINED, AssetState.VALIDATED, AssetState.APPROVED]


def _source(**kw) -> Source:
    base = dict(
        id="s1",
        provider="p",
        canonical_url="https://example.invalid",
        source_type=SourceType.DOCUMENTATION,
        owner="owner",
    )
    base.update(kw)
    return Source(**base)


def _asset(source: Source, sha: str = "a" * 64, **kw) -> Asset:
    base = dict(
        id="a-" + sha[:4],
        source=source,
        sha256=sha,
        event_time=T0,
        published_time=T0,
        ingested_time=T0 + timedelta(days=1),
    )
    base.update(kw)
    return Asset(**base)


def _approved(asset: Asset) -> Asset:
    for state in APPROVE_PATH:
        asset.transition(state, reason="r", actor="a")
    return asset


def _permitted_source(**kw) -> Source:
    base = dict(retrieval_allowed=True, training_allowed=True, licence_review_status=LicenceReview.APPROVED)
    base.update(kw)
    return _source(**base)


def test_training_needs_every_condition_and_ml_sees_the_same_answer():
    ok = _approved(_asset(_permitted_source()))
    assert can_train(ok) and can_retrieve(ok)
    assert training_clearance.can_train(ok) is True  # ml asks the same rule, not a copy

    cases = {
        "not approved yet": _asset(_permitted_source()),
        "retrieval off": _approved(_asset(_permitted_source(retrieval_allowed=False))),
        "training off": _approved(_asset(_permitted_source(training_allowed=False))),
        "personal data": _approved(_asset(_permitted_source(personal_data_present=True))),
        "licence pending": _approved(_asset(_permitted_source(licence_review_status=LicenceReview.PENDING))),
    }
    for name, asset in cases.items():
        assert can_train(asset) is False, name
        assert training_clearance.can_train(asset) is False, name


def test_retrieval_permission_never_implies_training():
    asset = _approved(_asset(_permitted_source(training_allowed=False)))
    assert can_retrieve(asset) and not can_train(asset)


def test_asset_requires_a_valid_hash_and_aware_timestamps():
    with pytest.raises(ValueError, match="sha256"):
        _asset(_source(), sha="XYZ")
    with pytest.raises(TemporalIntegrityError, match="timezone-aware"):
        _asset(_source(), event_time=datetime(2026, 1, 1))
    with pytest.raises(TemporalIntegrityError, match="available_time"):
        _asset(_source(), available_time=T0 - timedelta(days=1))
    with pytest.raises(TemporalIntegrityError, match="revision_time"):
        _asset(_source(), revision_time=T0 - timedelta(days=1))
    with pytest.raises(TemporalIntegrityError, match="ingested_time is required"):
        _asset(_source(), ingested_time=None)


def test_available_time_defaults_to_ingestion_never_earlier():
    asset = _asset(_source())
    assert asset.available_time == asset.ingested_time and asset.source_id == "s1"


def test_transitions_need_actor_and_reason_and_a_legal_edge_and_are_audited():
    asset = _asset(_source())
    with pytest.raises(IllegalTransition, match="required"):
        asset.transition(AssetState.REVIEWED, reason=" ", actor="a")
    with pytest.raises(IllegalTransition, match="not allowed"):
        asset.transition(AssetState.PRODUCTION, reason="skip", actor="a")
    entry = asset.transition("reviewed", reason="looked", actor="alice", at=T0)
    assert (asset.state, entry.actor, entry.at, len(asset.audit)) == (AssetState.REVIEWED, "alice", T0, 1)
    assert asset.state is not AssetState.DISCOVERED


def test_registry_refuses_duplicates_unknown_sources_and_double_registration():
    reg = KnowledgeRegistry()
    source = reg.add_source(_source())
    with pytest.raises(ValueError, match="already registered"):
        reg.add_source(_source())
    assert reg.get_source("s1") is source
    first = reg.add_asset(_asset(source))
    assert reg.get_asset(first.id) is first and reg.find_by_hash(first.sha256) is first
    assert reg.find_by_hash("b" * 64) is None
    with pytest.raises(DuplicateAsset, match=first.id):
        reg.add_asset(_asset(source, sha="a" * 64, id="other"))
    with pytest.raises(ValueError, match="asset .* already registered"):
        reg.add_asset(first)
    with pytest.raises(ValueError, match="unknown source"):
        reg.add_asset(_asset(_source(id="stranger"), sha="c" * 64))


def test_flag_changes_are_recorded_per_source():
    reg = KnowledgeRegistry()
    reg.add_source(_source())
    reg.add_source(_source(id="s2"))
    changes = reg.update_source_flags("s1", "alice", "licence reviewed", training_allowed=True)
    assert reg.get_source("s1").training_allowed is True
    assert [(c.source_id, c.field, c.new, c.actor) for c in changes] == [("s1", "training_allowed", "true", "alice")]
    assert reg.flag_history("s1") == changes and reg.flag_history("s2") == []
