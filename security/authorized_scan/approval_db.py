"""Canonical database persistence for authorized-scan approvals.

Approval state is security-sensitive and must not silently fall back to the
JSON state directory in production.  This adapter deliberately uses the
application's canonical ``SessionLocal`` factory and the tables created by
Alembic revision ``d1e2f3a4b5c6``.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator
from urllib.parse import urlparse


UTC = timezone.utc


class ApprovalStorageRefused(RuntimeError):
    """Raised when approval durability cannot be demonstrated."""


def _is_production() -> bool:
    return os.getenv("APP_ENV", "production").strip().lower() in {"production", "prod"}


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


def validate_production_storage() -> None:
    """Require the supported production database and an owner-attested backup.

    ``DATABASE_URL`` and ``BACKUP_DIR`` are existing project configuration.
    ``APPROVAL_DB_BACKUP_VERIFIED=true`` is an explicit owner/deployment
    contract: it must only be set after the configured backup job has produced
    and verified a restorable backup in that durable directory.  No backup
    provider is selected or invented here.
    """
    if not _is_production():
        return
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise ApprovalStorageRefused(
            "production approvals require DATABASE_URL; the implicit SQLite fallback is refused"
        )
    scheme = urlparse(database_url).scheme.split("+", 1)[0].lower()
    if scheme not in {"postgresql", "postgres"}:
        raise ApprovalStorageRefused(
            "production approvals require a PostgreSQL DATABASE_URL; ephemeral or SQLite storage is refused"
        )
    backup_raw = os.getenv("BACKUP_DIR", "").strip()
    if not backup_raw:
        raise ApprovalStorageRefused(
            "production approvals require BACKUP_DIR pointing at the configured durable backup volume"
        )
    backup_dir = Path(backup_raw).expanduser()
    if not backup_dir.is_dir() or not os.access(backup_dir, os.W_OK | os.X_OK):
        raise ApprovalStorageRefused(
            f"production approval backup directory is not a writable durable directory: {backup_dir}"
        )
    if not _truthy(os.getenv("APPROVAL_DB_BACKUP_VERIFIED")):
        raise ApprovalStorageRefused(
            "production approvals require APPROVAL_DB_BACKUP_VERIFIED=true only after a restorable "
            "backup has been verified in BACKUP_DIR"
        )


def _as_datetime(value: Any, *, field: str) -> datetime:
    if isinstance(value, datetime):
        moment = value
    else:
        try:
            moment = datetime.fromisoformat(str(value))
        except (TypeError, ValueError) as exc:
            raise ApprovalStorageRefused(f"approval {field} is not a readable timestamp") from exc
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def _optional_datetime(value: Any, *, field: str) -> datetime | None:
    return None if value in (None, "") else _as_datetime(value, field=field)


class ApprovalDatabase:
    """Small transaction boundary around the migrated approval tables."""

    def __init__(self, session_factory: Any) -> None:
        self._session_factory = session_factory
        self._load_models()
        self._verify_schema()

    def _load_models(self) -> None:
        try:
            from database.models import ApprovalRecord, ApprovalRevocation
        except Exception as exc:  # pragma: no cover - dependency failure is environment-specific
            raise ApprovalStorageRefused(f"canonical approval models unavailable: {exc}") from exc
        self._record_model = ApprovalRecord
        self._revocation_model = ApprovalRevocation

    @classmethod
    def from_canonical(cls) -> ApprovalDatabase:
        validate_production_storage()
        try:
            from database.connection import SessionLocal
        except Exception as exc:  # pragma: no cover - dependency failure is environment-specific
            raise ApprovalStorageRefused(f"canonical database session unavailable: {exc}") from exc
        return cls(SessionLocal)

    @contextmanager
    def _session(self) -> Iterator[Any]:
        try:
            session = self._session_factory()
        except Exception as exc:
            raise ApprovalStorageRefused(f"canonical approval database session unavailable: {exc}") from exc
        try:
            yield session
        except ApprovalStorageRefused:
            session.rollback()
            raise
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def _verify_schema(self) -> None:
        """Fail closed when migrations did not create the canonical tables."""
        try:
            with self._session() as session:
                session.query(self._record_model).limit(1).all()
        except ApprovalStorageRefused:
            raise
        except Exception as exc:
            raise ApprovalStorageRefused(
                "approval persistence requires Alembic d1e2f3a4b5c6 tables; schema probe failed"
            ) from exc

    def _to_dict(self, row: Any, revocation: Any = None) -> dict[str, Any]:
        try:
            checks = json.loads(row.checks_json)
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            raise ApprovalStorageRefused(f"approval {row.approval_id} has corrupt checks_json") from exc
        if not isinstance(checks, list) or not all(isinstance(item, str) for item in checks):
            raise ApprovalStorageRefused(f"approval {row.approval_id} has invalid checks_json")

        def iso(value: Any) -> str | None:
            if not isinstance(value, datetime):
                return None
            moment = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
            return moment.isoformat()

        record = {
            "id": row.approval_id,
            "host": row.host,
            "checks": checks,
            "state": row.state,
            "requested_by": row.requested_by,
            "requested_at": iso(row.requested_at),
            "note": row.note or "",
            "expires_at": iso(row.expires_at),
            "approved_by": row.approved_by,
            "approved_at": iso(row.approved_at),
            "approval_note": row.approval_note,
            "rejected_by": row.rejected_by,
            "rejected_at": iso(row.rejected_at),
            "rejection_note": row.rejection_note,
            "used_at": iso(row.used_at),
            "used_by": row.used_by,
            "run_id": row.run_id,
        }
        if revocation is not None:
            record.update(
                {
                    "revoked_by": revocation.revoked_by,
                    "revoked_at": iso(revocation.revoked_at),
                    "revocation_reason": revocation.reason,
                }
            )
        return record

    def approvals(self) -> list[dict[str, Any]]:
        try:
            with self._session() as session:
                rows = session.query(self._record_model).order_by(self._record_model.requested_at).all()
                revocations = {row.approval_id: row for row in session.query(self._revocation_model).all()}
                return [self._to_dict(row, revocations.get(row.approval_id)) for row in rows]
        except ApprovalStorageRefused:
            raise
        except Exception as exc:
            raise ApprovalStorageRefused(f"approval read failed; refusing JSON fallback: {exc}") from exc

    def replace(self, records: list[dict[str, Any]]) -> None:
        ids = [str(record.get("id", "")) for record in records]
        if any(not value for value in ids) or len(ids) != len(set(ids)):
            raise ApprovalStorageRefused("approval write contains a missing or duplicate id")
        now = datetime.now(UTC)
        try:
            with self._session() as session, session.begin():
                existing = {row.approval_id: row for row in session.query(self._record_model).all()}
                for record in records:
                    approval_id = str(record["id"])
                    row = existing.pop(approval_id, None)
                    if row is None:
                        row = self._record_model(approval_id=approval_id)
                        session.add(row)
                    row.host = str(record.get("host", ""))
                    row.checks_json = json.dumps(list(record.get("checks", [])), separators=(",", ":"))
                    row.state = str(record.get("state", ""))
                    row.requested_by = str(record.get("requested_by", ""))
                    row.requested_at = _as_datetime(record.get("requested_at"), field="requested_at")
                    row.note = str(record.get("note", ""))
                    row.expires_at = _as_datetime(record.get("expires_at"), field="expires_at")
                    row.approved_by = record.get("approved_by")
                    row.approved_at = _optional_datetime(record.get("approved_at"), field="approved_at")
                    row.approval_note = record.get("approval_note")
                    row.rejected_by = record.get("rejected_by")
                    row.rejected_at = _optional_datetime(record.get("rejected_at"), field="rejected_at")
                    row.rejection_note = record.get("rejection_note")
                    row.used_at = _optional_datetime(record.get("used_at"), field="used_at")
                    row.used_by = record.get("used_by")
                    row.run_id = record.get("run_id")
                    row.updated_at = now
                # Match the historical list replacement API.  Normal approval
                # transitions always submit the complete current list.
                for row in existing.values():
                    session.delete(row)
        except ApprovalStorageRefused:
            raise
        except Exception as exc:
            raise ApprovalStorageRefused(f"approval write failed; refusing JSON fallback: {exc}") from exc

    def consume(
        self,
        approval_id: str,
        *,
        actor: str,
        run_id: str,
        used_at: datetime,
        check: Callable[[dict[str, Any] | None], tuple[bool, str]],
    ) -> dict[str, Any]:
        """Single-use transition as one conditional UPDATE, checked by rowcount.

        ``UPDATE ... WHERE approval_id = :id AND state = 'approved' AND
        expires_at > :now`` is atomic on PostgreSQL and SQLite: of N concurrent
        consumers exactly one sees rowcount 1. Actor and run id are written in
        the same statement. A loser gets the reason from ``check`` on the row
        as it now stands (already used, revoked, expired, ...).
        """
        moment = used_at.astimezone(UTC) if used_at.tzinfo else used_at.replace(tzinfo=UTC)
        model = self._record_model
        try:
            with self._session() as session:
                with session.begin():
                    updated = (
                        session.query(model)
                        .filter(
                            model.approval_id == approval_id,
                            model.state == "approved",
                            model.expires_at > moment,
                        )
                        .update(
                            {
                                model.state: "consumed",
                                model.used_at: moment,
                                model.used_by: actor,
                                model.run_id: run_id,
                                model.updated_at: moment,
                            },
                            synchronize_session=False,
                        )
                    )
                    row = session.query(model).filter_by(approval_id=approval_id).one_or_none()
                    record = None if row is None else self._to_dict(row)
                if updated != 1 or record is None:
                    usable, reason = check(record)
                    raise ApprovalStorageRefused(
                        reason if not usable else "Approval could not be consumed; it changed concurrently."
                    )
                return record
        except ApprovalStorageRefused:
            raise
        except Exception as exc:
            raise ApprovalStorageRefused(f"approval consumption failed; refusing JSON fallback: {exc}") from exc

    def revoke(self, approval_id: str, actor: str, reason: str) -> dict[str, Any]:
        if not actor.strip() or not reason.strip():
            raise ApprovalStorageRefused("revocation requires a non-empty actor and reason")
        now = datetime.now(UTC)
        try:
            with self._session() as session:
                with session.begin():
                    row = (
                        session.query(self._record_model)
                        .filter_by(approval_id=approval_id)
                        .with_for_update()
                        .one_or_none()
                    )
                    if row is None:
                        raise ApprovalStorageRefused("Approval not found.")
                    if row.state == "consumed":
                        raise ApprovalStorageRefused("Consumed approvals cannot be revoked.")
                    if row.state == "revoked":
                        raise ApprovalStorageRefused("Approval is already revoked.")
                    row.state = "revoked"
                    row.updated_at = now
                    session.add(
                        self._revocation_model(
                            approval_id=approval_id,
                            revoked_by=actor,
                            revoked_at=now,
                            reason=reason,
                        )
                    )
                return self._to_dict(row)
        except ApprovalStorageRefused:
            raise
        except Exception as exc:
            raise ApprovalStorageRefused(f"approval revocation failed; refusing JSON fallback: {exc}") from exc
