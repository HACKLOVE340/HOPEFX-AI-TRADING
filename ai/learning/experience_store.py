"""Tenant-scoped durable manifests and append-only learning experience events."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable, Mapping

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

_EVENT_NAMESPACE = uuid.UUID("e34d6f3c-2dc1-5b6c-9a55-083741ab1f42")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_EVENT_TYPE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_SENSITIVE_KEY = re.compile(
    r"(?:secret|password|authorization|api[_-]?key|access[_-]?token|refresh[_-]?token|credential|private[_-]?key)",
    re.IGNORECASE,
)
_MAX_TENANT_ID_LENGTH = 128
_MAX_EVENT_ID_LENGTH = 36
_MAX_IDEMPOTENCY_KEY_LENGTH = 255
_MAX_EVENT_QUERY_LIMIT = 20_000
_MAX_PAYLOAD_BYTES = 1_000_000
_MAX_BATCH_EVENTS = 20_000


from ml.shared_serving import ServingPointerConflict  # ai -> ml is an allowed edge


class ExperienceStoreError(RuntimeError):
    """Base class for durable experience-store failures."""


class ExperienceValidationError(ExperienceStoreError, ValueError):
    """Event or manifest failed privacy, type, timestamp, or provenance validation."""


class IdempotencyConflict(ExperienceStoreError):
    """An idempotency key already names different immutable content."""


@dataclass(frozen=True)
class StoredExperienceEvent:
    event_id: str
    tenant_id: str
    idempotency_key: str
    event_type: str
    occurred_at: datetime
    available_at: datetime | None
    decision_id: str | None
    parent_event_id: str | None
    dataset_id: str | None
    sample_id: str | None
    symbol: str | None
    timeframe: str | None
    model_sha256: str | None
    fold_id: int | None
    payload: dict[str, Any]
    payload_sha256: str
    event_sha256: str


@dataclass(frozen=True)
class PersistedBundle:
    manifest_id: str
    event_count: int
    manifest_sha256: str


def _canonical_json(value: Any) -> str:
    try:
        return json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
            default=_json_default,
        )
    except (TypeError, ValueError) as exc:
        raise ExperienceValidationError("payload is not finite JSON data") from exc


def _json_default(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("non-finite Decimal")
        return str(value)
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Path):
        return str(value)
    if hasattr(value, "item"):
        return value.item()
    if hasattr(value, "isoformat"):
        return value.isoformat()
    raise TypeError(f"unsupported JSON value type: {type(value).__name__}")


def _sha256(value: str | bytes) -> str:
    raw = value.encode("utf-8") if isinstance(value, str) else value
    return hashlib.sha256(raw).hexdigest()


def _datetime(value: Any, *, required: bool) -> datetime | None:
    if value is None:
        if required:
            raise ExperienceValidationError("occurred_at is required")
        return None
    if isinstance(value, str):
        candidate = value.strip().replace("Z", "+00:00")
        try:
            value = datetime.fromisoformat(candidate)
        except ValueError as exc:
            raise ExperienceValidationError("timestamp must be ISO-8601") from exc
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ExperienceValidationError("timestamps must be timezone-aware")
    return value.astimezone(timezone.utc)


def _reject_sensitive_keys(value: Any, path: str = "payload") -> None:
    if isinstance(value, Mapping):
        for key, nested in value.items():
            if _SENSITIVE_KEY.search(str(key)):
                raise ExperienceValidationError("sensitive credential-like payload key is prohibited")
            _reject_sensitive_keys(nested, f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for nested in value:
            _reject_sensitive_keys(nested, path)


def _validate_content_for_storage(value: Any, *, kind: str) -> tuple[str, str]:
    _reject_sensitive_keys(value)
    encoded = _canonical_json(value)
    if len(encoded.encode("utf-8")) > _MAX_PAYLOAD_BYTES:
        raise ExperienceValidationError(f"{kind} exceeds the {_MAX_PAYLOAD_BYTES}-byte limit")
    try:
        from ai.guardrails.output import GuardrailViolation, scan_output

        scan_output(encoded)
    except GuardrailViolation as exc:
        # The guardrail's refusal names only the LABEL (never the value), so
        # propagating it keeps the refusal actionable without reproducing the
        # secret — "which registered credential matched" is the question any
        # investigator asks next.
        raise ExperienceValidationError(f"credential-like content is prohibited ({exc})") from exc
    return encoded, _sha256(encoded)


def _event_uuid(tenant_id: str, idempotency_key: str) -> str:
    return str(uuid.uuid5(_EVENT_NAMESPACE, f"{tenant_id}\x1f{idempotency_key}"))


class DurableExperienceStore:
    """Append-only, idempotent storage with mandatory application tenant scope.

    ``session_factory`` must return a SQLAlchemy Session. PostgreSQL sessions set
    ``app.current_tenant_id`` transaction-locally before any data access so RLS
    is active; every read and write also carries an explicit tenant predicate.
    """

    def __init__(self, session_factory: Any, *, tenant_id: str) -> None:
        if session_factory is None:
            raise ValueError("session_factory is required")
        if not isinstance(tenant_id, str) or not tenant_id.strip():
            raise ValueError("tenant_id is required")
        if len(tenant_id) > _MAX_TENANT_ID_LENGTH:
            raise ValueError(f"tenant_id exceeds {_MAX_TENANT_ID_LENGTH} characters")
        self._session_factory = session_factory
        self.tenant_id = tenant_id.strip()

    def _set_database_tenant(self, session: Any) -> None:
        bind = session.get_bind()
        if bind.dialect.name == "postgresql":
            session.execute(
                text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"),
                {"tenant_id": self.tenant_id},
            )

    @staticmethod
    def event_id_for(tenant_id: str, idempotency_key: str) -> str:
        """Stable event identity helper for source-event links."""
        return _event_uuid(tenant_id, idempotency_key)

    def register_manifest(
        self,
        manifest: Mapping[str, Any],
        *,
        manifest_type: str = "shared_ml_rl_dataset",
        source_manifest_id: str | None = None,
    ) -> str:
        from database.models import TrainingDatasetManifest

        prepared, manifest_json, digest = self._prepare_manifest(
            manifest,
            manifest_type=manifest_type,
            source_manifest_id=source_manifest_id,
        )
        try:
            with self._session_factory() as session, session.begin():
                self._set_database_tenant(session)
                self._insert_manifest(session, TrainingDatasetManifest, prepared, manifest_json, digest)
        except IntegrityError as exc:
            existing = self.get_manifest(prepared["manifest_id"])
            if existing is None or existing["manifest_sha256"] != digest:
                raise IdempotencyConflict("manifest ID conflicts with different immutable content") from exc
        return prepared["manifest_id"]

    def persist_bundle(self, bundle: Any) -> PersistedBundle:
        """Persist a complete data manifest and its evidence events in one transaction."""
        from database.models import LearningExperienceEvent, TrainingDatasetManifest

        if getattr(bundle, "tenant_id", None) != self.tenant_id:
            raise ExperienceValidationError("bundle tenant does not match store tenant")
        manifest = getattr(bundle, "manifest", None)
        if not isinstance(manifest, Mapping):
            raise ExperienceValidationError("bundle has no manifest")
        prepared, manifest_json, manifest_digest = self._prepare_manifest(
            manifest,
            manifest_type="shared_ml_rl_dataset",
            source_manifest_id=None,
        )
        raw_events = bundle.to_learning_events()
        events = [self._prepare_event(item) for item in raw_events]
        inserted = 0
        try:
            with self._session_factory() as session, session.begin():
                self._set_database_tenant(session)
                self._insert_manifest(session, TrainingDatasetManifest, prepared, manifest_json, manifest_digest)
                inserted = self._insert_events(
                    session,
                    LearningExperienceEvent,
                    events,
                    return_records=False,
                )
        except IntegrityError as exc:
            # A retry after an uncertain client response is safe only when every
            # immutable key already exists with exactly the same content.
            if not self._all_events_match(events):
                raise IdempotencyConflict("bundle retry conflicts with different immutable content") from exc
            stored = self.get_manifest(prepared["manifest_id"])
            if stored is None or stored["manifest_sha256"] != manifest_digest:
                raise IdempotencyConflict("bundle manifest conflicts with different immutable content") from exc
            inserted = 0
        return PersistedBundle(prepared["manifest_id"], inserted, manifest_digest)

    def append(
        self,
        *,
        event_type: str,
        idempotency_key: str,
        occurred_at: datetime | str,
        payload: Mapping[str, Any],
        available_at: datetime | str | None = None,
        decision_id: str | None = None,
        parent_event_id: str | None = None,
        dataset_id: str | None = None,
        sample_id: str | None = None,
        symbol: str | None = None,
        timeframe: str | None = None,
        model_sha256: str | None = None,
        fold_id: int | None = None,
    ) -> StoredExperienceEvent:
        event = self._prepare_event(
            {
                "event_type": event_type,
                "idempotency_key": idempotency_key,
                "occurred_at": occurred_at,
                "available_at": available_at,
                "decision_id": decision_id,
                "parent_event_id": parent_event_id,
                "dataset_id": dataset_id,
                "sample_id": sample_id,
                "symbol": symbol,
                "timeframe": timeframe,
                "model_sha256": model_sha256,
                "fold_id": fold_id,
                "payload": payload,
            }
        )
        inserted = self.append_many([event])
        if not inserted:
            existing = self._event_by_key(event["idempotency_key"])
            if existing is None:
                raise ExperienceStoreError("idempotent event was not readable after append")
            return existing
        return inserted[0]

    def append_many(self, events: Iterable[Mapping[str, Any]]) -> list[StoredExperienceEvent]:
        from database.models import LearningExperienceEvent

        raw = list(events)
        if len(raw) > _MAX_BATCH_EVENTS:
            raise ExperienceValidationError(f"event batch exceeds {_MAX_BATCH_EVENTS} items")
        prepared = [self._prepare_event(event) for event in raw]
        try:
            with self._session_factory() as session, session.begin():
                self._set_database_tenant(session)
                return self._insert_events(session, LearningExperienceEvent, prepared, return_records=True)
        except IntegrityError as exc:
            if self._all_events_match(prepared):
                return []
            raise IdempotencyConflict("event ID or idempotency key conflicts with different content") from exc

    def list_events(
        self,
        *,
        decision_id: str | None = None,
        dataset_id: str | None = None,
        event_type: str | None = None,
        limit: int = 1000,
    ) -> list[StoredExperienceEvent]:
        from database.models import LearningExperienceEvent

        if not 1 <= limit <= _MAX_EVENT_QUERY_LIMIT:
            raise ValueError(f"limit must be between 1 and {_MAX_EVENT_QUERY_LIMIT}")
        with self._session_factory() as session:
            self._set_database_tenant(session)
            query = session.query(LearningExperienceEvent).filter(LearningExperienceEvent.tenant_id == self.tenant_id)
            if decision_id is not None:
                query = query.filter(LearningExperienceEvent.decision_id == decision_id)
            if dataset_id is not None:
                query = query.filter(LearningExperienceEvent.dataset_id == dataset_id)
            if event_type is not None:
                query = query.filter(LearningExperienceEvent.event_type == event_type)
            rows = (
                query.order_by(LearningExperienceEvent.occurred_at, LearningExperienceEvent.event_id).limit(limit).all()
            )
            return [self._from_row(row) for row in rows]

    def get_event(self, event_id: str) -> StoredExperienceEvent | None:
        """Read one event by ID inside this store's mandatory tenant boundary."""
        from database.models import LearningExperienceEvent

        if not isinstance(event_id, str) or not event_id.strip() or len(event_id) > _MAX_EVENT_ID_LENGTH:
            return None
        with self._session_factory() as session:
            self._set_database_tenant(session)
            row = (
                session.query(LearningExperienceEvent)
                .filter(
                    LearningExperienceEvent.tenant_id == self.tenant_id,
                    LearningExperienceEvent.event_id == event_id,
                )
                .one_or_none()
            )
            return self._from_row(row) if row is not None else None

    def get_event_by_idempotency_key(self, idempotency_key: str) -> StoredExperienceEvent | None:
        """Read one event by idempotency key within this store's tenant boundary."""
        if (
            not isinstance(idempotency_key, str)
            or not idempotency_key.strip()
            or len(idempotency_key) > _MAX_IDEMPOTENCY_KEY_LENGTH
        ):
            return None
        return self._event_by_key(idempotency_key)

    def get_serving_pointer(self, symbol: str, timeframe: str) -> dict[str, Any] | None:
        """Return the tenant-owned active shared-policy projection, if present."""
        from database.models import SharedRLServingPointer

        with self._session_factory() as session:
            self._set_database_tenant(session)
            row = (
                session.query(SharedRLServingPointer)
                .filter(
                    SharedRLServingPointer.tenant_id == self.tenant_id,
                    SharedRLServingPointer.symbol == symbol,
                    SharedRLServingPointer.timeframe == timeframe,
                )
                .one_or_none()
            )
            if row is None:
                return None
            return {
                "tenant_id": row.tenant_id,
                "symbol": row.symbol,
                "timeframe": row.timeframe,
                "active_manifest_id": row.active_manifest_id,
                "activation_event_id": row.activation_event_id,
                "revision": row.revision,
                "updated_at": row.updated_at,
            }

    def get_active_rl_candidate(self, symbol: str, timeframe: str) -> str | None:
        """Return only the current tenant-scoped PPO candidate activation."""
        pointer = self.get_serving_pointer(symbol, timeframe)
        return pointer.get("active_manifest_id") if pointer else None

    def activate_shared_rl_candidate(
        self,
        *,
        candidate_manifest_id: str,
        source_manifest_id: str,
        symbol: str,
        timeframe: str,
        expected_active_manifest_id: str | None,
        event: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Atomically CAS the serving projection and append its audit event.

        The active pointer is a mutable projection by design. Its every change
        is paired transactionally with a tenant-scoped append-only event, so a
        deployment can read the current value cheaply without losing history.
        """
        from database.models import LearningExperienceEvent, SharedRLServingPointer, TrainingDatasetManifest

        if not _SHA256.fullmatch(candidate_manifest_id) or not _SHA256.fullmatch(source_manifest_id):
            raise ExperienceValidationError("candidate and source manifest IDs must be lowercase SHA-256 digests")
        prepared_event = self._prepare_event(event)
        if (
            prepared_event["event_type"] != "rl_policy_activation"
            or prepared_event["dataset_id"] != source_manifest_id
            or prepared_event["symbol"] != symbol
            or prepared_event["timeframe"] != timeframe
        ):
            raise ExperienceValidationError("activation event does not match candidate scope")

        with self._session_factory() as session, session.begin():
            self._set_database_tenant(session)
            candidate = (
                session.query(TrainingDatasetManifest)
                .filter(
                    TrainingDatasetManifest.tenant_id == self.tenant_id,
                    TrainingDatasetManifest.manifest_id == candidate_manifest_id,
                    TrainingDatasetManifest.manifest_type == "shared_rl_candidate",
                    TrainingDatasetManifest.source_manifest_id == source_manifest_id,
                )
                .one_or_none()
            )
            if candidate is None:
                raise ExperienceValidationError("shared PPO candidate is absent or outside this tenant/source scope")

            key_columns = ["tenant_id", "symbol", "timeframe"]
            values = {
                "tenant_id": self.tenant_id,
                "symbol": symbol,
                "timeframe": timeframe,
                "active_manifest_id": None,
                "activation_event_id": None,
                "revision": 0,
            }
            dialect = session.get_bind().dialect.name
            if dialect == "postgresql":
                from sqlalchemy.dialects.postgresql import insert as postgresql_insert

                session.execute(
                    postgresql_insert(SharedRLServingPointer)
                    .values(**values)
                    .on_conflict_do_nothing(index_elements=key_columns)
                )
            elif dialect == "sqlite":
                from sqlalchemy.dialects.sqlite import insert as sqlite_insert

                session.execute(
                    sqlite_insert(SharedRLServingPointer)
                    .values(**values)
                    .on_conflict_do_nothing(index_elements=key_columns)
                )
            else:
                existing_pointer = (
                    session.query(SharedRLServingPointer)
                    .filter_by(tenant_id=self.tenant_id, symbol=symbol, timeframe=timeframe)
                    .one_or_none()
                )
                if existing_pointer is None:
                    session.add(SharedRLServingPointer(**values))
                    session.flush()

            pointer = (
                session.query(SharedRLServingPointer)
                .filter_by(tenant_id=self.tenant_id, symbol=symbol, timeframe=timeframe)
                .with_for_update()
                .one()
            )
            existing_event = (
                session.query(LearningExperienceEvent)
                .filter(
                    LearningExperienceEvent.tenant_id == self.tenant_id,
                    LearningExperienceEvent.idempotency_key == prepared_event["idempotency_key"],
                )
                .one_or_none()
            )
            if existing_event is not None:
                if (
                    existing_event.payload_sha256 != prepared_event["payload_sha256"]
                    or existing_event.dataset_id != prepared_event["dataset_id"]
                    or existing_event.symbol != prepared_event["symbol"]
                    or existing_event.timeframe != prepared_event["timeframe"]
                    or existing_event.model_sha256 != prepared_event["model_sha256"]
                ):
                    raise IdempotencyConflict("activation idempotency key conflicts with another action")
                return {
                    "tenant_id": pointer.tenant_id,
                    "symbol": pointer.symbol,
                    "timeframe": pointer.timeframe,
                    "active_manifest_id": pointer.active_manifest_id,
                    "activation_event_id": pointer.activation_event_id,
                    "revision": pointer.revision,
                    "updated_at": pointer.updated_at,
                }
            if pointer.active_manifest_id != expected_active_manifest_id:
                raise ServingPointerConflict(
                    f"active candidate changed; expected {expected_active_manifest_id!r}, "
                    f"found {pointer.active_manifest_id!r}"
                )

            self._insert_events(session, LearningExperienceEvent, [prepared_event])
            pointer.active_manifest_id = candidate_manifest_id
            pointer.activation_event_id = prepared_event["event_id"]
            pointer.revision += 1
            pointer.updated_at = prepared_event["occurred_at_value"]
            session.flush()
            return {
                "tenant_id": pointer.tenant_id,
                "symbol": pointer.symbol,
                "timeframe": pointer.timeframe,
                "active_manifest_id": pointer.active_manifest_id,
                "activation_event_id": pointer.activation_event_id,
                "revision": pointer.revision,
                "updated_at": pointer.updated_at,
            }

    def deactivate_shared_rl_policy(
        self,
        *,
        candidate_manifest_id: str,
        source_manifest_id: str,
        symbol: str,
        timeframe: str,
        expected_active_manifest_id: str,
        event: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Fail closed by clearing the active pointer and appending an audit event."""
        from database.models import LearningExperienceEvent, SharedRLServingPointer, TrainingDatasetManifest

        if not _SHA256.fullmatch(candidate_manifest_id) or not _SHA256.fullmatch(source_manifest_id):
            raise ExperienceValidationError("candidate and source manifest IDs must be lowercase SHA-256 digests")
        prepared_event = self._prepare_event(event)
        if (
            prepared_event["event_type"] != "rl_policy_activation"
            or prepared_event["dataset_id"] != source_manifest_id
            or prepared_event["symbol"] != symbol
            or prepared_event["timeframe"] != timeframe
            or prepared_event["payload"].get("action") != "deactivate"
            or prepared_event["payload"].get("candidate_manifest_id") != candidate_manifest_id
        ):
            raise ExperienceValidationError("deactivation event does not match active candidate scope")

        with self._session_factory() as session, session.begin():
            self._set_database_tenant(session)
            existing_event = (
                session.query(LearningExperienceEvent)
                .filter(
                    LearningExperienceEvent.tenant_id == self.tenant_id,
                    LearningExperienceEvent.idempotency_key == prepared_event["idempotency_key"],
                )
                .one_or_none()
            )
            pointer = (
                session.query(SharedRLServingPointer)
                .filter_by(tenant_id=self.tenant_id, symbol=symbol, timeframe=timeframe)
                .with_for_update()
                .one_or_none()
            )
            if pointer is None:
                raise ServingPointerConflict("no shared PPO policy is active for this scope")
            if existing_event is not None:
                if (
                    existing_event.payload_sha256 != prepared_event["payload_sha256"]
                    or existing_event.dataset_id != prepared_event["dataset_id"]
                    or existing_event.symbol != prepared_event["symbol"]
                    or existing_event.timeframe != prepared_event["timeframe"]
                    or existing_event.model_sha256 != prepared_event["model_sha256"]
                ):
                    raise IdempotencyConflict("deactivation idempotency key conflicts with another action")
                return {
                    "tenant_id": pointer.tenant_id,
                    "symbol": pointer.symbol,
                    "timeframe": pointer.timeframe,
                    "active_manifest_id": pointer.active_manifest_id,
                    "activation_event_id": pointer.activation_event_id,
                    "revision": pointer.revision,
                    "updated_at": pointer.updated_at,
                }
            if pointer.active_manifest_id != expected_active_manifest_id:
                raise ServingPointerConflict(
                    f"active candidate changed; expected {expected_active_manifest_id!r}, "
                    f"found {pointer.active_manifest_id!r}"
                )
            candidate = (
                session.query(TrainingDatasetManifest)
                .filter(
                    TrainingDatasetManifest.tenant_id == self.tenant_id,
                    TrainingDatasetManifest.manifest_id == candidate_manifest_id,
                    TrainingDatasetManifest.manifest_type == "shared_rl_candidate",
                    TrainingDatasetManifest.source_manifest_id == source_manifest_id,
                )
                .one_or_none()
            )
            if candidate is None or candidate_manifest_id != expected_active_manifest_id:
                raise ExperienceValidationError("deactivation candidate is absent or is not the active candidate")
            self._insert_events(session, LearningExperienceEvent, [prepared_event])
            pointer.active_manifest_id = None
            pointer.activation_event_id = prepared_event["event_id"]
            pointer.revision += 1
            pointer.updated_at = prepared_event["occurred_at_value"]
            session.flush()
            return {
                "tenant_id": pointer.tenant_id,
                "symbol": pointer.symbol,
                "timeframe": pointer.timeframe,
                "active_manifest_id": pointer.active_manifest_id,
                "activation_event_id": pointer.activation_event_id,
                "revision": pointer.revision,
                "updated_at": pointer.updated_at,
            }

    def get_manifest(self, manifest_id: str) -> dict[str, Any] | None:
        from database.models import TrainingDatasetManifest

        with self._session_factory() as session:
            self._set_database_tenant(session)
            row = (
                session.query(TrainingDatasetManifest)
                .filter(
                    TrainingDatasetManifest.tenant_id == self.tenant_id,
                    TrainingDatasetManifest.manifest_id == manifest_id,
                )
                .one_or_none()
            )
            if row is None:
                return None
            return {
                "manifest_id": row.manifest_id,
                "tenant_id": row.tenant_id,
                "manifest_type": row.manifest_type,
                "source_manifest_id": row.source_manifest_id,
                "manifest_sha256": row.manifest_sha256,
                "manifest": json.loads(row.manifest_json),
            }

    def _prepare_manifest(
        self,
        manifest: Mapping[str, Any],
        *,
        manifest_type: str,
        source_manifest_id: str | None,
    ) -> tuple[dict[str, Any], str, str]:
        if not _EVENT_TYPE.fullmatch(manifest_type):
            raise ExperienceValidationError("invalid manifest type")
        prepared_manifest = dict(manifest)
        if prepared_manifest.get("tenant_id") != self.tenant_id:
            raise ExperienceValidationError("manifest tenant does not match store tenant")
        manifest_id = prepared_manifest.get("manifest_id")
        if not isinstance(manifest_id, str) or not _SHA256.fullmatch(manifest_id):
            raise ExperienceValidationError("manifest_id must be a lowercase SHA-256 hex digest")
        core = {key: value for key, value in prepared_manifest.items() if key != "manifest_id"}
        encoded_core, digest = _validate_content_for_storage(core, kind="manifest")
        del encoded_core
        if digest != manifest_id:
            raise ExperienceValidationError("manifest_id does not match canonical manifest content")
        manifest_json, _ = _validate_content_for_storage(prepared_manifest, kind="manifest")
        if source_manifest_id is None:
            source_manifest_id = prepared_manifest.get("source_manifest_id")
        if source_manifest_id is not None and not _SHA256.fullmatch(source_manifest_id):
            raise ExperienceValidationError("source_manifest_id must be a lowercase SHA-256 digest")
        if len(manifest_json.encode("utf-8")) > _MAX_PAYLOAD_BYTES:
            raise ExperienceValidationError("manifest exceeds the 1 MB limit")
        return (
            {
                "manifest_id": manifest_id,
                "tenant_id": self.tenant_id,
                "manifest_type": manifest_type,
                "source_manifest_id": source_manifest_id,
            },
            manifest_json,
            digest,
        )

    def _insert_manifest(
        self,
        session: Any,
        model: Any,
        prepared: dict[str, Any],
        manifest_json: str,
        digest: str,
    ) -> bool:
        if prepared["source_manifest_id"]:
            source = (
                session.query(model)
                .filter(
                    model.manifest_id == prepared["source_manifest_id"],
                    model.tenant_id == self.tenant_id,
                )
                .one_or_none()
            )
            if source is None:
                raise ExperienceValidationError("source manifest is absent or belongs to another tenant")
        existing = (
            session.query(model)
            .filter(model.manifest_id == prepared["manifest_id"], model.tenant_id == self.tenant_id)
            .one_or_none()
        )
        if existing is not None:
            if existing.manifest_sha256 != digest or existing.manifest_json != manifest_json:
                raise IdempotencyConflict("manifest ID already exists with different content")
            return False
        session.add(
            model(
                manifest_id=prepared["manifest_id"],
                tenant_id=self.tenant_id,
                manifest_type=prepared["manifest_type"],
                source_manifest_id=prepared["source_manifest_id"],
                manifest_sha256=digest,
                manifest_json=manifest_json,
            )
        )
        session.flush()
        return True

    def _prepare_event(self, raw: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(raw, Mapping):
            raise ExperienceValidationError("event must be a mapping")
        event_type = raw.get("event_type")
        if not isinstance(event_type, str) or not _EVENT_TYPE.fullmatch(event_type):
            raise ExperienceValidationError("invalid event_type")
        idempotency_key = raw.get("idempotency_key")
        if (
            not isinstance(idempotency_key, str)
            or not idempotency_key.strip()
            or len(idempotency_key) > _MAX_IDEMPOTENCY_KEY_LENGTH
        ):
            raise ExperienceValidationError(
                f"idempotency_key must be non-empty and at most {_MAX_IDEMPOTENCY_KEY_LENGTH} characters"
            )
        occurred_at = _datetime(raw.get("occurred_at"), required=True)
        available_at = _datetime(raw.get("available_at"), required=False)
        if available_at is not None and occurred_at is not None and available_at < occurred_at:
            raise ExperienceValidationError("available_at cannot precede occurred_at")
        decision_id = raw.get("decision_id")
        if event_type in {"decision", "outcome", "rl_transition"} and (
            not isinstance(decision_id, str) or not decision_id.strip()
        ):
            raise ExperienceValidationError(f"{event_type} event requires decision_id")
        parent_event_id = raw.get("parent_event_id")
        dataset_id = raw.get("dataset_id")
        sample_id = raw.get("sample_id")
        model_sha256 = raw.get("model_sha256")
        if model_sha256 is not None and (not isinstance(model_sha256, str) or not _SHA256.fullmatch(model_sha256)):
            raise ExperienceValidationError("model_sha256 must be a lowercase SHA-256 digest")
        fold_id = raw.get("fold_id")
        if fold_id is not None and (not isinstance(fold_id, int) or fold_id < 1):
            raise ExperienceValidationError("fold_id must be a positive integer")
        for value, field_name, maximum in (
            (decision_id, "decision_id", 128),
            (parent_event_id, "parent_event_id", 36),
            (dataset_id, "dataset_id", 64),
            (sample_id, "sample_id", 64),
            (raw.get("symbol"), "symbol", 40),
            (raw.get("timeframe"), "timeframe", 20),
        ):
            if value is not None and (not isinstance(value, str) or len(value) > maximum):
                raise ExperienceValidationError(f"{field_name} has invalid length/type")
        if dataset_id is not None and not _SHA256.fullmatch(dataset_id):
            raise ExperienceValidationError("dataset_id must be a lowercase SHA-256 digest")
        if sample_id is not None and not _SHA256.fullmatch(sample_id):
            raise ExperienceValidationError("sample_id must be a lowercase SHA-256 digest")
        payload = raw.get("payload")
        if not isinstance(payload, Mapping):
            raise ExperienceValidationError("payload must be a JSON object")
        payload_json, payload_sha256 = _validate_content_for_storage(dict(payload), kind="payload")
        if occurred_at is None:
            raise ExperienceValidationError("occurred_at is required")
        normalized = {
            "tenant_id": self.tenant_id,
            "idempotency_key": idempotency_key.strip(),
            "event_type": event_type,
            "occurred_at": occurred_at.isoformat(),
            "available_at": available_at.isoformat() if available_at else None,
            "decision_id": decision_id,
            "parent_event_id": parent_event_id,
            "dataset_id": dataset_id,
            "sample_id": sample_id,
            "symbol": raw.get("symbol"),
            "timeframe": raw.get("timeframe"),
            "model_sha256": model_sha256,
            "fold_id": fold_id,
            "payload_sha256": payload_sha256,
        }
        event_sha256 = _sha256(_canonical_json(normalized))
        return {
            **normalized,
            "event_id": _event_uuid(self.tenant_id, idempotency_key.strip()),
            "occurred_at_value": occurred_at,
            "available_at_value": available_at,
            "payload_json": payload_json,
            "payload": dict(payload),
            "event_sha256": event_sha256,
        }

    def _insert_events(
        self,
        session: Any,
        model: Any,
        events: list[dict[str, Any]],
        *,
        return_records: bool = True,
    ) -> Any:
        inserted: list[StoredExperienceEvent] = []
        for event in events:
            existing = (
                session.query(model)
                .filter(
                    model.tenant_id == self.tenant_id,
                    model.idempotency_key == event["idempotency_key"],
                )
                .one_or_none()
            )
            if existing is not None:
                if existing.event_sha256 != event["event_sha256"]:
                    raise IdempotencyConflict("idempotency key already exists with different event content")
                continue
            if event["dataset_id"] is not None:
                from database.models import TrainingDatasetManifest

                manifest = (
                    session.query(TrainingDatasetManifest)
                    .filter(
                        TrainingDatasetManifest.manifest_id == event["dataset_id"],
                        TrainingDatasetManifest.tenant_id == self.tenant_id,
                    )
                    .one_or_none()
                )
                if manifest is None:
                    raise ExperienceValidationError("event dataset is absent or belongs to another tenant")
            if event["parent_event_id"] is not None:
                parent = (
                    session.query(model)
                    .filter(
                        model.event_id == event["parent_event_id"],
                        model.tenant_id == self.tenant_id,
                    )
                    .one_or_none()
                )
                if parent is None:
                    raise ExperienceValidationError("parent event is absent or belongs to another tenant")
            row = model(
                event_id=event["event_id"],
                tenant_id=self.tenant_id,
                idempotency_key=event["idempotency_key"],
                event_type=event["event_type"],
                occurred_at=event["occurred_at_value"],
                available_at=event["available_at_value"],
                decision_id=event["decision_id"],
                parent_event_id=event["parent_event_id"],
                dataset_id=event["dataset_id"],
                sample_id=event["sample_id"],
                symbol=event["symbol"],
                timeframe=event["timeframe"],
                model_sha256=event["model_sha256"],
                fold_id=event["fold_id"],
                payload_json=event["payload_json"],
                payload_sha256=event["payload_sha256"],
                event_sha256=event["event_sha256"],
            )
            session.add(row)
            session.flush()
            inserted.append(self._from_row(row))
        return inserted if return_records else len(inserted)

    def _all_events_match(self, events: list[dict[str, Any]]) -> bool:
        from database.models import LearningExperienceEvent

        with self._session_factory() as session:
            self._set_database_tenant(session)
            for event in events:
                row = (
                    session.query(LearningExperienceEvent)
                    .filter(
                        LearningExperienceEvent.tenant_id == self.tenant_id,
                        LearningExperienceEvent.idempotency_key == event["idempotency_key"],
                    )
                    .one_or_none()
                )
                if row is None or row.event_sha256 != event["event_sha256"]:
                    return False
        return True

    def _event_by_key(self, idempotency_key: str) -> StoredExperienceEvent | None:
        from database.models import LearningExperienceEvent

        with self._session_factory() as session:
            self._set_database_tenant(session)
            row = (
                session.query(LearningExperienceEvent)
                .filter(
                    LearningExperienceEvent.tenant_id == self.tenant_id,
                    LearningExperienceEvent.idempotency_key == idempotency_key,
                )
                .one_or_none()
            )
            return self._from_row(row) if row is not None else None

    @staticmethod
    def _from_row(row: Any) -> StoredExperienceEvent:
        def as_utc(value: datetime | None) -> datetime | None:
            if value is None:
                return None
            # PostgreSQL preserves timestamptz awareness; SQLite drops the
            # offset for DateTime(timezone=True). Stored naive SQLite values
            # are known UTC because append validation normalizes before insert.
            if value.tzinfo is None or value.utcoffset() is None:
                return value.replace(tzinfo=timezone.utc)
            return value.astimezone(timezone.utc)

        occurred_at = as_utc(row.occurred_at)
        if occurred_at is None:
            raise ValueError("stored experience event is missing occurred_at")

        return StoredExperienceEvent(
            event_id=row.event_id,
            tenant_id=row.tenant_id,
            idempotency_key=row.idempotency_key,
            event_type=row.event_type,
            occurred_at=occurred_at,
            available_at=as_utc(row.available_at),
            decision_id=row.decision_id,
            parent_event_id=row.parent_event_id,
            dataset_id=row.dataset_id,
            sample_id=row.sample_id,
            symbol=row.symbol,
            timeframe=row.timeframe,
            model_sha256=row.model_sha256,
            fold_id=row.fold_id,
            payload=json.loads(row.payload_json),
            payload_sha256=row.payload_sha256,
            event_sha256=row.event_sha256,
        )
