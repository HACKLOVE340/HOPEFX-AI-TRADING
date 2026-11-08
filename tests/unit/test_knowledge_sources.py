# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
from __future__ import annotations

from dataclasses import FrozenInstanceError, fields
from datetime import UTC, datetime, timedelta
from itertools import pairwise

import pytest

from ai.knowledge import (
    ALLOWED_TRANSITIONS,
    Asset,
    AssetState,
    DuplicateAsset,
    IllegalTransition,
    KnowledgeRegistry,
    LicenceReview,
    Source,
    SourceType,
    TemporalIntegrityError,
    TrustStatus,
    can_retrieve,
    can_train,
)

T0 = datetime(2026, 1, 1, tzinfo=UTC)
PATH = [
    AssetState.REVIEWED,
    AssetState.QUARANTINED,
    AssetState.VALIDATED,
    AssetState.APPROVED,
    AssetState.STAGED,
    AssetState.EVALUATED,
    AssetState.CANARY,
    AssetState.PRODUCTION,
]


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


def asset(source: Source, h: str = "a" * 64, **kw) -> Asset:
    base = {
        "id": "x" + h[:4],
        "source": source,
        "sha256": h,
        "event_time": T0,
        "published_time": T0,
        "ingested_time": T0 + timedelta(days=1),
    }
    base.update(kw)
    return Asset(**base)


def advance(a: Asset, to: AssetState) -> None:
    for st in PATH:
        a.transition(st, reason="r", actor="t")
        if st is to:
            return


def open_source() -> Source:
    return src(
        retrieval_allowed=True,
        training_allowed=True,
        licence_review_status=LicenceReview.APPROVED,
    )


def test_defaults_most_restrictive():
    s = src()
    for f in fields(s):
        if f.name.endswith("_allowed"):
            assert getattr(s, f.name) is False
    assert s.licence_review_status is LicenceReview.PENDING
    assert s.trust_status is TrustStatus.UNTRUSTED
    assert s.personal_data_present is False


def test_source_validation():
    with pytest.raises(ValueError):
        src(id=" ")
    with pytest.raises(ValueError):
        src(retention_days=-1)
    with pytest.raises(ValueError):
        src(source_type="nope")


def test_guard_refusals():
    a = asset(open_source())
    advance(a, AssetState.APPROVED)
    assert can_retrieve(a)
    for kw in (
        {"retrieval_allowed": False},
        {"licence_review_status": LicenceReview.PENDING},
        {"licence_review_status": LicenceReview.REJECTED},
    ):
        s = open_source()
        for k, v in kw.items():
            setattr(s, k, v)
        b = asset(s)
        advance(b, AssetState.APPROVED)
        assert not can_retrieve(b)
    early = asset(open_source())
    advance(early, AssetState.VALIDATED)
    assert not can_retrieve(early)
    assert not can_retrieve(asset(open_source()))


def test_rejected_and_blocked_not_retrievable():
    a = asset(open_source())
    advance(a, AssetState.APPROVED)
    a.transition(AssetState.BLOCKED, reason="r", actor="t")
    assert not can_retrieve(a)
    r = asset(open_source(), "b" * 64)
    r.transition(AssetState.REJECTED, reason="r", actor="t")
    assert not can_retrieve(r)


def test_knowledge_is_not_training_data():
    s = open_source()
    s.training_allowed = False
    a = asset(s)
    advance(a, AssetState.PRODUCTION)
    assert can_retrieve(a)
    assert not can_train(a)


def test_train_refusals():
    a = asset(open_source())
    advance(a, AssetState.APPROVED)
    assert can_train(a)
    a.source.personal_data_present = True
    assert not can_train(a)
    a.source.personal_data_present = False
    a.source.retrieval_allowed = False
    assert not can_train(a)


def test_transition_table_exhaustive():
    assert set(ALLOWED_TRANSITIONS) == set(AssetState)
    assert ALLOWED_TRANSITIONS[AssetState.REJECTED] == frozenset()
    assert ALLOWED_TRANSITIONS[AssetState.BLOCKED] == frozenset()
    for a, b in pairwise(PATH):
        assert b in ALLOWED_TRANSITIONS[a]
    for st in AssetState:
        for to in AssetState:
            x = asset(src())
            x.state = st
            if to in ALLOWED_TRANSITIONS[st]:
                x.transition(to, reason="r", actor="t")
            else:
                with pytest.raises(IllegalTransition):
                    x.transition(to, reason="r", actor="t")
                assert x.state is st


def test_no_skipping_and_no_late_reject():
    a = asset(src())
    with pytest.raises(IllegalTransition):
        a.transition(AssetState.PRODUCTION, reason="r", actor="t")
    advance(a, AssetState.APPROVED)
    with pytest.raises(IllegalTransition):
        a.transition(AssetState.REJECTED, reason="r", actor="t")


def test_audit_append_only_records_fields():
    a = asset(src())
    when = T0 + timedelta(hours=2)
    a.transition(AssetState.REVIEWED, reason="looked", actor="alice", at=when)
    a.transition(AssetState.QUARANTINED, reason="q", actor="bob")
    assert [t.to_state for t in a.audit] == [AssetState.REVIEWED, AssetState.QUARANTINED]
    e = a.audit[0]
    assert (e.reason, e.actor, e.at, e.from_state) == (
        "looked",
        "alice",
        when,
        AssetState.DISCOVERED,
    )
    assert a.audit[1].at.tzinfo is not None
    with pytest.raises(FrozenInstanceError):
        e.reason = "x"
    with pytest.raises(IllegalTransition):
        a.transition(AssetState.VALIDATED, reason="", actor="bob")
    with pytest.raises(IllegalTransition):
        a.transition(AssetState.VALIDATED, reason="r", actor=" ")
    assert len(a.audit) == 2


def test_temporal_checks():
    s = src()
    with pytest.raises(TemporalIntegrityError):
        asset(s, available_time=T0 - timedelta(days=1))
    with pytest.raises(TemporalIntegrityError):
        asset(s, ingested_time=None)
    with pytest.raises(TemporalIntegrityError):
        asset(s, ingested_time=datetime(2026, 1, 2))
    with pytest.raises(TemporalIntegrityError):
        asset(s, revision_time=T0 - timedelta(days=1))
    with pytest.raises(ValueError):
        asset(s, "nothex")
    ok = asset(s)
    assert ok.available_time == ok.ingested_time
    assert asset(s, "c" * 64, available_time=T0).available_time == T0


def test_dedup_by_content_hash():
    reg = KnowledgeRegistry()
    s = reg.add_source(src())
    first = reg.add_asset(asset(s))
    assert reg.find_by_hash("a" * 64) is first
    with pytest.raises(DuplicateAsset):
        reg.add_asset(asset(s, id="other"))
    reg.add_asset(asset(s, "d" * 64))
    with pytest.raises(ValueError):
        reg.add_source(src())
    with pytest.raises(ValueError):
        reg.add_asset(asset(src(id="unregistered"), "e" * 64))
    assert reg.find_by_hash("f" * 64) is None
