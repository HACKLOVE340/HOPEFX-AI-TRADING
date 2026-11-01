"""Refusal and replay paths of the durable experience store.

These tests exercise the fail-closed branches that the happy-path store tests
do not reach: oversized batches, identical-batch replay, conflicting batch
retries, and lookups for rows that do not exist.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from ai.learning import experience_store as store_module


def _factory():
    from database import models

    engine = create_engine("sqlite:///:memory:")
    models.TrainingDatasetManifest.__table__.create(engine)
    models.LearningExperienceEvent.__table__.create(engine)
    models.SharedRLServingPointer.__table__.create(engine)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)


def _event(key: str, payload: dict | None = None) -> dict:
    return {
        "event_type": "decision",
        "idempotency_key": key,
        "occurred_at": datetime(2026, 1, 2, 3, tzinfo=UTC),
        "decision_id": "decision-batch",
        "payload": payload or {"prediction": "up", "confidence": 0.75},
    }


def test_from_row_refuses_missing_required_occurrence_timestamp():
    row = SimpleNamespace(
        event_id="event-1",
        tenant_id="tenant-alpha",
        idempotency_key="key-1",
        event_type="decision",
        occurred_at=None,
        available_at=None,
        decision_id=None,
        parent_event_id=None,
        dataset_id=None,
        sample_id=None,
        symbol=None,
        timeframe=None,
        model_sha256=None,
        fold_id=None,
        payload_json="{}",
        payload_sha256="payload-hash",
        event_sha256="event-hash",
    )

    with pytest.raises(ValueError, match="missing occurred_at"):
        store_module.DurableExperienceStore._from_row(row)


def test_append_many_refuses_batches_over_the_documented_limit():
    engine, factory = _factory()
    try:
        store = store_module.DurableExperienceStore(factory, tenant_id="tenant-alpha")
        oversized = [_event(f"decision:batch:{i}") for i in range(store_module._MAX_BATCH_EVENTS + 1)]
        with pytest.raises(store_module.ExperienceValidationError, match="exceeds"):
            store.append_many(oversized)
        assert store.list_events(decision_id="decision-batch") == []
    finally:
        engine.dispose()


def test_append_many_identical_retry_replays_without_new_rows():
    engine, factory = _factory()
    try:
        store = store_module.DurableExperienceStore(factory, tenant_id="tenant-alpha")
        batch = [_event("decision:batch:1"), _event("decision:batch:2")]
        first = store.append_many(batch)
        assert len(first) == 2
        # A retry of the exact same batch after an uncertain response must not
        # duplicate rows and must not raise.
        replay = store.append_many(batch)
        assert replay == []
        assert len(store.list_events(decision_id="decision-batch")) == 2
    finally:
        engine.dispose()


def test_append_many_refuses_retry_whose_content_changed():
    engine, factory = _factory()
    try:
        store = store_module.DurableExperienceStore(factory, tenant_id="tenant-alpha")
        store.append_many([_event("decision:batch:1")])
        changed = [_event("decision:batch:1", {"prediction": "down", "confidence": 0.75})]
        with pytest.raises(store_module.IdempotencyConflict):
            store.append_many(changed)
        stored = store.get_event_by_idempotency_key("decision:batch:1")
        assert stored is not None
        assert stored.payload["prediction"] == "up"
    finally:
        engine.dispose()


def test_lookups_for_missing_rows_return_none_not_placeholder_values():
    engine, factory = _factory()
    try:
        store = store_module.DurableExperienceStore(factory, tenant_id="tenant-alpha")
        assert store.get_event("missing-event") is None
        assert store.get_event_by_idempotency_key("missing-key") is None
        assert store.get_manifest("0" * 64) is None
        assert store.get_serving_pointer("EURUSD", "M5") is None
        assert store.get_active_rl_candidate("EURUSD", "M5") is None
    finally:
        engine.dispose()
