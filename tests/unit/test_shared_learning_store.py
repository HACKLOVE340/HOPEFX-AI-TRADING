from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def _store_module():
    try:
        from ai.learning import experience_store

        return experience_store
    except ImportError as exc:
        pytest.fail(f"durable shared-learning event store is not implemented yet: {exc}")


def _models():
    from database import models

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
                "VALUES ('"
                + "m" * 64
                + "', 'tenant-alpha', 'dataset', '"
                + "a" * 64
                + "', '{}', '2026-01-02T03:00:00+00:00')"
            )
            connection.exec_driver_sql(
                "INSERT INTO learning_experience_events "
                "(event_id, tenant_id, idempotency_key, event_type, occurred_at, payload_json, payload_sha256, event_sha256) "
                "VALUES ('"
                + "e" * 36
                + "', 'tenant-alpha', 'e1', 'decision', '2026-01-02T03:00:00+00:00', '{}', '"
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


def test_store_persists_content_addressed_bundle_and_replays_it_idempotently():
    import hashlib
    import json
    from types import SimpleNamespace

    module = _store_module()
    engine, factory = _session_factory()
    try:
        store = module.DurableExperienceStore(factory, tenant_id="tenant-alpha")
        core = {"tenant_id": store.tenant_id, "manifest_schema_version": "bundle.v1", "source": "oof"}
        manifest_id = hashlib.sha256(
            json.dumps(core, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
        ).hexdigest()
        manifest = {**core, "manifest_id": manifest_id}
        event = {
            "event_type": "market_observation",
            "idempotency_key": "bundle:observation:1",
            "occurred_at": datetime(2026, 1, 2, 3, tzinfo=UTC),
            "available_at": datetime(2026, 1, 2, 3, tzinfo=UTC),
            "dataset_id": manifest_id,
            "sample_id": "a" * 64,
            "symbol": "XAU_USD",
            "timeframe": "H1",
            "payload": {"feature_count": 32},
        }
        bundle = SimpleNamespace(
            tenant_id=store.tenant_id,
            manifest=manifest,
            to_learning_events=lambda: [event],
        )

        first = store.persist_bundle(bundle)
        replay = store.persist_bundle(bundle)
        assert first.manifest_id == manifest_id and first.event_count == 1
        assert replay.manifest_id == manifest_id and replay.event_count == 0
        assert store.get_manifest(manifest_id)["manifest"] == manifest
        [stored] = store.list_events(dataset_id=manifest_id, event_type="market_observation")
        assert stored.sample_id == "a" * 64
        assert stored.available_at == datetime(2026, 1, 2, 3, tzinfo=UTC)
        with pytest.raises(module.ExperienceValidationError, match="tenant"):
            module.DurableExperienceStore(factory, tenant_id="tenant-beta").persist_bundle(bundle)
    finally:
        engine.dispose()


def test_store_query_and_batch_apis_keep_tenant_and_idempotency_boundaries():
    module = _store_module()
    engine, factory = _session_factory()
    try:
        store = module.DurableExperienceStore(factory, tenant_id="tenant-alpha")
        core = {"tenant_id": store.tenant_id, "manifest_schema_version": "read.v1"}
        manifest_id = (
            __import__("hashlib")
            .sha256(__import__("json").dumps(core, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode())
            .hexdigest()
        )
        store.register_manifest({**core, "manifest_id": manifest_id})
        rows = store.append_many(
            [
                {
                    "event_type": "market_observation",
                    "idempotency_key": f"batch:{index}",
                    "occurred_at": datetime(2026, 1, 2, 3 + index, tzinfo=UTC),
                    "dataset_id": manifest_id,
                    "payload": {"index": index},
                }
                for index in range(2)
            ]
        )
        assert len(rows) == 2
        assert store.append_many([]) == []
        assert store._all_events_match(
            [
                store._prepare_event(
                    {
                        "event_type": "market_observation",
                        "idempotency_key": "batch:0",
                        "occurred_at": datetime(2026, 1, 2, 3, tzinfo=UTC),
                        "dataset_id": manifest_id,
                        "payload": {"index": 0},
                    }
                )
            ]
        )
        assert not store._all_events_match(
            [
                store._prepare_event(
                    {
                        "event_type": "market_observation",
                        "idempotency_key": "absent",
                        "occurred_at": datetime(2026, 1, 2, 3, tzinfo=UTC),
                        "payload": {},
                    }
                )
            ]
        )

        [filtered] = store.list_events(dataset_id=manifest_id, event_type="market_observation", limit=1)
        assert filtered.event_id == rows[0].event_id
        assert store.get_event(rows[0].event_id) == rows[0]
        assert store.get_event_by_idempotency_key("batch:0") == rows[0]
        assert store.get_event("") is None
        assert store.get_event("x" * 37) is None
        assert store.get_event_by_idempotency_key("x" * 256) is None
        assert store.get_manifest("f" * 64) is None
        for limit in (0, 20_001):
            with pytest.raises(ValueError):
                store.list_events(limit=limit)
    finally:
        engine.dispose()


def test_store_validates_manifest_event_json_and_timestamp_contracts():
    import json
    import uuid
    from datetime import date
    from decimal import Decimal

    module = _store_module()
    engine, factory = _session_factory()
    try:
        store = module.DurableExperienceStore(factory, tenant_id="tenant-alpha")
        core = {"tenant_id": store.tenant_id, "manifest_schema_version": "validation.v1"}
        manifest_id = (
            __import__("hashlib")
            .sha256(json.dumps(core, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode())
            .hexdigest()
        )
        manifest = {**core, "manifest_id": manifest_id}
        prepared, encoded, digest = store._prepare_manifest(
            manifest, manifest_type="shared_ml_rl_dataset", source_manifest_id=None
        )
        assert prepared["manifest_id"] == manifest_id and digest == manifest_id
        assert json.loads(encoded) == manifest
        for bad_manifest, bad_type, source in (
            (manifest, "bad-type", None),
            ({**manifest, "tenant_id": "tenant-beta"}, "shared_ml_rl_dataset", None),
            ({**manifest, "manifest_id": "x" * 64}, "shared_ml_rl_dataset", None),
            (manifest, "shared_ml_rl_dataset", "g" * 64),
        ):
            with pytest.raises(module.ExperienceValidationError):
                store._prepare_manifest(bad_manifest, manifest_type=bad_type, source_manifest_id=source)

        base = {
            "event_type": "market_observation",
            "idempotency_key": "validation:1",
            "occurred_at": datetime(2026, 1, 2, 3, tzinfo=UTC),
            "payload": {},
        }
        invalid_events = (
            {"event_type": "Bad-Type"},
            {"idempotency_key": " "},
            {"idempotency_key": "x" * 256},
            {"occurred_at": "not-iso"},
            {"occurred_at": datetime(2026, 1, 2, 3)},
            {"available_at": datetime(2026, 1, 2, 2, tzinfo=UTC)},
            {"event_type": "decision"},
            {"model_sha256": "bad"},
            {"fold_id": 0},
            {"decision_id": "d" * 129},
            {"dataset_id": "g" * 64},
            {"sample_id": "g" * 64},
            {"symbol": "X" * 41},
            {"timeframe": "H" * 21},
            {"payload": []},
        )
        for override in invalid_events:
            with pytest.raises(module.ExperienceValidationError):
                store._prepare_event({**base, **override})

        encoded = module._canonical_json(
            {
                "date": date(2026, 1, 2),
                "decimal": Decimal("1.25"),
                "uuid": uuid.UUID("12345678-1234-5678-1234-567812345678"),
                "path": Path("artifact.bin"),
            }
        )
        assert "2026-01-02" in encoded and "1.25" in encoded

        class ItemValue:
            def item(self):
                return 7

        class IsoValue:
            def isoformat(self):
                return "iso-value"

        assert module._json_default(ItemValue()) == 7
        assert module._json_default(IsoValue()) == "iso-value"
        with pytest.raises(module.ExperienceValidationError):
            module._canonical_json(object())
        with pytest.raises(module.ExperienceValidationError):
            module._canonical_json(float("nan"))
        with pytest.raises(module.ExperienceValidationError):
            store._prepare_event(
                {**base, "payload": {"items": [{"access_token": "placeholder"}]}}  # pragma: allowlist secret
            )
    finally:
        engine.dispose()


def test_store_constructor_and_postgres_tenant_session_setup_are_fail_closed():
    from types import SimpleNamespace

    module = _store_module()
    with pytest.raises(ValueError, match="session_factory"):
        module.DurableExperienceStore(None, tenant_id="tenant-alpha")
    for tenant_id in ("", " ", "t" * 129):
        with pytest.raises(ValueError):
            module.DurableExperienceStore(lambda: None, tenant_id=tenant_id)

    store = module.DurableExperienceStore(lambda: None, tenant_id="tenant-alpha")
    calls = []
    postgres = SimpleNamespace(
        get_bind=lambda: SimpleNamespace(dialect=SimpleNamespace(name="postgresql")),
        execute=lambda statement, params: calls.append((str(statement), params)),
    )
    sqlite = SimpleNamespace(get_bind=lambda: SimpleNamespace(dialect=SimpleNamespace(name="sqlite")))
    store._set_database_tenant(postgres)
    store._set_database_tenant(sqlite)
    assert len(calls) == 1 and calls[0][1] == {"tenant_id": "tenant-alpha"}
