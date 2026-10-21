from __future__ import annotations

import importlib
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def _store_module():
    try:
        return importlib.import_module("ai.learning.experience_store")
    except ImportError as exc:
        pytest.fail(f"durable shared-learning event store is not implemented yet: {exc}")


def _models():
    import database.models as models

    assert hasattr(models, "LearningExperienceEvent"), "learning event ORM table has not been added"
    assert hasattr(models, "TrainingDatasetManifest"), "training manifest ORM table has not been added"
    return models


def _session_factory():
    models = _models()
    engine = create_engine("sqlite:///:memory:")
    models.TrainingDatasetManifest.__table__.create(engine)
    models.LearningExperienceEvent.__table__.create(engine)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)


def test_store_is_idempotent_and_keeps_decision_and_outcome_events_linked_per_tenant():
    module = _store_module()
    engine, factory = _session_factory()
    try:
        store = module.DurableExperienceStore(factory, tenant_id="tenant-alpha")
        occurred = datetime(2026, 1, 2, 3, tzinfo=UTC)
        decision = store.append(
            event_type="decision",
            idempotency_key="decision:alpha:1",
            occurred_at=occurred,
            decision_id="decision-1",
            payload={"prediction": "up", "confidence": 0.75},
        )
        duplicate = store.append(
            event_type="decision",
            idempotency_key="decision:alpha:1",
            occurred_at=occurred,
            decision_id="decision-1",
            payload={"prediction": "up", "confidence": 0.75},
        )
        assert duplicate.event_id == decision.event_id

        outcome = store.append(
            event_type="outcome",
            idempotency_key="outcome:alpha:1",
            occurred_at=datetime(2026, 1, 3, 3, tzinfo=UTC),
            decision_id="decision-1",
            parent_event_id=decision.event_id,
            payload={"observed": "up", "held": True},
        )
        linked = store.list_events(decision_id="decision-1")
        assert [(event.event_type, event.event_id) for event in linked] == [
            ("decision", decision.event_id),
            ("outcome", outcome.event_id),
        ]

        other_tenant = module.DurableExperienceStore(factory, tenant_id="tenant-beta")
        assert other_tenant.list_events(decision_id="decision-1") == []
        assert store.list_events(decision_id="decision-1")[0].tenant_id == "tenant-alpha"
    finally:
        engine.dispose()


def test_store_rejects_idempotency_key_reuse_with_different_content():
    module = _store_module()
    engine, factory = _session_factory()
    try:
        store = module.DurableExperienceStore(factory, tenant_id="tenant-alpha")
        args = {
            "event_type": "decision",
            "idempotency_key": "decision:one",
            "occurred_at": datetime(2026, 1, 2, 3, tzinfo=UTC),
            "decision_id": "decision-1",
        }
        store.append(**args, payload={"prediction": "up"})
        with pytest.raises(module.IdempotencyConflict):
            store.append(**args, payload={"prediction": "down"})
    finally:
        engine.dispose()


def test_store_rejects_secrets_nonfinite_values_and_decisionless_outcomes():
    module = _store_module()
    engine, factory = _session_factory()
    try:
        store = module.DurableExperienceStore(factory, tenant_id="tenant-alpha")
        with pytest.raises(module.ExperienceValidationError):
            store.append(
                event_type="decision",
                idempotency_key="secret:1",
                occurred_at=datetime(2026, 1, 2, 3, tzinfo=UTC),
                decision_id="decision-1",
                payload={"authorization": "Bearer secret-token-value"},
            )
        with pytest.raises(module.ExperienceValidationError):
            store.append(
                event_type="market_observation",
                idempotency_key="nan:1",
                occurred_at=datetime(2026, 1, 2, 3, tzinfo=UTC),
                payload={"feature": float("nan")},
            )
        with pytest.raises(module.ExperienceValidationError):
            store.append(
                event_type="outcome",
                idempotency_key="orphan-outcome:1",
                occurred_at=datetime(2026, 1, 2, 3, tzinfo=UTC),
                payload={"held": True},
            )
        assert store.list_events() == []
    finally:
        engine.dispose()


def test_alembic_migration_prevents_database_level_updates_and_deletes():
    models_path = Path("alembic/versions")
    migration_files = list(models_path.glob("*_shared_learning_experience_store.py"))
    assert len(migration_files) == 1, "append-only learning store migration has not been added"

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy.exc import DatabaseError
    import importlib.util

    spec = importlib.util.spec_from_file_location("shared_learning_migration", migration_files[0])
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine("sqlite:///:memory:")
    try:
        with engine.begin() as connection:
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()
            connection.exec_driver_sql(
                "INSERT INTO training_dataset_manifests "
                "(manifest_id, tenant_id, manifest_type, manifest_sha256, manifest_json, created_at) "
                "VALUES ('" + "m" * 64 + "', 'tenant-alpha', 'dataset', '" + "a" * 64 + "', '{}', '2026-01-02T03:00:00+00:00')"
            )
            connection.exec_driver_sql(
                "INSERT INTO learning_experience_events "
                "(event_id, tenant_id, idempotency_key, event_type, occurred_at, payload_json, payload_sha256, event_sha256) "
                "VALUES ('" + "e" * 36 + "', 'tenant-alpha', 'e1', 'decision', '2026-01-02T03:00:00+00:00', '{}', '"
                + "b" * 64
                + "', '"
                + "c" * 64
                + "')"
            )
            with pytest.raises(DatabaseError):
                connection.exec_driver_sql(
                    "UPDATE learning_experience_events SET payload_json='{}' WHERE event_id='" + "e" * 36 + "'"
                )
            with pytest.raises(DatabaseError):
                connection.exec_driver_sql(
                    "DELETE FROM training_dataset_manifests WHERE manifest_id='" + "m" * 64 + "'"
                )
    finally:
        engine.dispose()
