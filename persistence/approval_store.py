from __future__ import annotations

"""Durable, fail-closed storage for exact-bound AI approvals.

The store deliberately uses SQLite's transactional locking rather than process
memory. Each operation opens its own connection, so a restarted worker or a
second worker observes the same approval and revocation state. The database
path must point at a durable application volume in deployed environments.
"""

import math
import os
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path
from typing import SupportsFloat, cast

from core.ai_tool_permissions import ApprovalStorageError


class ApprovalStorageUnavailable(ApprovalStorageError):
    """The approval store could not be read or written."""


def _finite_timestamp(value: object, *, field_name: str) -> float:
    """Return a finite Unix timestamp or reject the value before persistence."""
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a finite Unix timestamp")
    try:
        timestamp = float(cast(SupportsFloat, value))
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{field_name} must be a finite Unix timestamp") from exc
    if not math.isfinite(timestamp):
        raise ValueError(f"{field_name} must be a finite Unix timestamp")
    return timestamp


class DurableApprovalStore:
    """SQLite-backed approval records with expiry, revocation, and one-use consumption."""

    def __init__(
        self,
        path: str | os.PathLike[str],
        *,
        timeout_seconds: float = 5.0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if not isinstance(path, (str, os.PathLike)) or not str(path).strip():
            raise ValueError("approval store path is required")
        if str(path) == ":memory:":
            raise ValueError("approval storage must be durable, not process-local memory")
        if timeout_seconds <= 0:
            raise ValueError("approval store timeout must be positive")
        self.path = Path(path).expanduser()
        self.timeout_seconds = timeout_seconds
        self.clock = clock

    @classmethod
    def from_env(cls, *, clock: Callable[[], float] = time.time) -> DurableApprovalStore:
        """Build the configured store; the default is a local durable data file."""
        path = os.getenv("HOPEFX_APPROVAL_STORE_PATH", "data/ai_approvals.sqlite3")
        return cls(path, clock=clock)

    def issue(
        self,
        *,
        ref: str,
        action: str,
        parameters_hash: str,
        requester: str,
        scope: str,
        binding_hash: str,
        expires_at: float,
    ) -> None:
        if not isinstance(scope, str) or not scope.strip():
            raise ValueError("scope is required")
        now = self._clock_now()
        expiry = _finite_timestamp(expires_at, field_name="expires_at")
        if expiry <= now:
            raise ValueError("expires_at must be later than the current approval time")
        try:
            with self._connection() as connection:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute(
                    """
                    INSERT INTO ai_approval_records
                        (ref, action, parameters_hash, requester, scope, binding_hash,
                         created_at, expires_at, revoked_at, revoked_by)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL)
                    """,
                    (ref, action, parameters_hash, requester, scope, binding_hash, now, expiry),
                )
                connection.commit()
        except (OSError, sqlite3.Error) as exc:
            raise ApprovalStorageUnavailable("approval could not be durably stored") from exc

    def is_active(
        self,
        *,
        ref: str,
        action: str,
        parameters_hash: str,
        requester: str,
        scope: str,
        binding_hash: str,
        expires_at: float | None = None,
        now: float | None = None,
    ) -> bool:
        if not isinstance(scope, str) or not scope.strip():
            return False
        if now is None:
            check_at = self._clock_now()
        else:
            try:
                check_at = _finite_timestamp(now, field_name="now")
            except ValueError:
                return False
        try:
            with self._connection() as connection:
                row = connection.execute(
                    """
                    SELECT ref, action, parameters_hash, requester, scope, binding_hash,
                           expires_at, revoked_at, consumed_at
                    FROM ai_approval_records
                    WHERE ref = ?
                    """,
                    (ref,),
                ).fetchone()
        except (OSError, sqlite3.Error) as exc:
            raise ApprovalStorageUnavailable("approval could not be read") from exc
        if row is None or row[7] is not None or row[8] is not None:
            return False
        try:
            stored_expiry = _finite_timestamp(row[6], field_name="expires_at")
        except ValueError:
            return False
        if stored_expiry <= check_at:
            return False
        if expires_at is not None:
            try:
                expected_expiry = _finite_timestamp(expires_at, field_name="expires_at")
            except ValueError:
                return False
            if stored_expiry != expected_expiry:
                return False
        expected = (ref, action, parameters_hash, requester, scope, binding_hash)
        actual = tuple(row[:6])
        return actual == expected

    def consume(
        self,
        *,
        ref: str,
        action: str,
        parameters_hash: str,
        requester: str,
        scope: str,
        binding_hash: str,
        expires_at: float | None = None,
        now: float | None = None,
    ) -> bool:
        """Atomically consume one active approval for its exact bound invocation.

        ``BEGIN IMMEDIATE`` serializes competing consumers across processes. The
        record is re-read, revalidated, and transitioned only while the write
        lock is held, so at most one worker can receive ``True``.
        """
        if not isinstance(scope, str) or not scope.strip():
            return False
        if now is None:
            check_at = self._clock_now()
        else:
            try:
                check_at = _finite_timestamp(now, field_name="now")
            except ValueError:
                return False
        expected = (ref, action, parameters_hash, requester, scope, binding_hash)
        try:
            with self._connection() as connection:
                connection.execute("BEGIN IMMEDIATE")
                row = connection.execute(
                    """
                    SELECT ref, action, parameters_hash, requester, scope, binding_hash,
                           expires_at, revoked_at, consumed_at
                    FROM ai_approval_records
                    WHERE ref = ?
                    """,
                    (ref,),
                ).fetchone()
                if row is None or row[7] is not None or row[8] is not None:
                    connection.rollback()
                    return False
                try:
                    stored_expiry = _finite_timestamp(row[6], field_name="expires_at")
                except ValueError:
                    connection.rollback()
                    return False
                if stored_expiry <= check_at or tuple(row[:6]) != expected:
                    connection.rollback()
                    return False
                if expires_at is not None:
                    try:
                        expected_expiry = _finite_timestamp(expires_at, field_name="expires_at")
                    except ValueError:
                        connection.rollback()
                        return False
                    if stored_expiry != expected_expiry:
                        connection.rollback()
                        return False
                cursor = connection.execute(
                    """
                    UPDATE ai_approval_records
                    SET consumed_at = ?
                    WHERE ref = ? AND action = ? AND parameters_hash = ?
                      AND requester = ? AND scope = ? AND binding_hash = ?
                      AND revoked_at IS NULL AND consumed_at IS NULL
                    """,
                    (check_at, *expected),
                )
                connection.commit()
                return cursor.rowcount == 1
        except (OSError, sqlite3.Error) as exc:
            raise ApprovalStorageUnavailable("approval could not be consumed") from exc

    def revoke(self, ref: str, *, revoked_by: str, now: float | None = None) -> bool:
        if not isinstance(revoked_by, str) or not revoked_by.strip():
            raise ValueError("revoked_by is required")
        revoked_at = self._clock_now() if now is None else _finite_timestamp(now, field_name="now")
        try:
            with self._connection() as connection:
                connection.execute("BEGIN IMMEDIATE")
                cursor = connection.execute(
                    """
                    UPDATE ai_approval_records
                    SET revoked_at = ?, revoked_by = ?
                    WHERE ref = ? AND revoked_at IS NULL
                    """,
                    (revoked_at, revoked_by, ref),
                )
                connection.commit()
                return cursor.rowcount == 1
        except (OSError, sqlite3.Error) as exc:
            raise ApprovalStorageUnavailable("approval could not be revoked") from exc

    def _connection(self) -> sqlite3.Connection:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.path, timeout=self.timeout_seconds)
            connection.execute(f"PRAGMA busy_timeout = {int(self.timeout_seconds * 1000)}")
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS ai_approval_records (
                    ref TEXT PRIMARY KEY,
                    action TEXT NOT NULL,
                    parameters_hash TEXT NOT NULL,
                    requester TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    binding_hash TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    revoked_at REAL,
                    revoked_by TEXT,
                    consumed_at REAL
                )
                """
            )
            columns = {row[1] for row in connection.execute("PRAGMA table_info(ai_approval_records)")}
            if "consumed_at" not in columns:
                try:
                    connection.execute("ALTER TABLE ai_approval_records ADD COLUMN consumed_at REAL")
                except sqlite3.OperationalError as exc:
                    # Another worker may have completed this idempotent migration
                    # after both connections inspected the old schema.
                    if "duplicate column name" not in str(exc).lower():
                        raise
            connection.execute(
                "CREATE INDEX IF NOT EXISTS ix_ai_approval_records_expiry ON ai_approval_records (expires_at)"
            )
            return connection
        except (OSError, sqlite3.Error) as exc:
            raise ApprovalStorageUnavailable("approval storage is unavailable") from exc

    def _clock_now(self) -> float:
        try:
            return _finite_timestamp(self.clock(), field_name="clock")
        except Exception as exc:
            if isinstance(exc, ApprovalStorageUnavailable):
                raise
            raise ApprovalStorageUnavailable("approval clock is unavailable or invalid") from exc

    def __repr__(self) -> str:
        return f"DurableApprovalStore(path={self.path!s})"


__all__ = ["ApprovalStorageError", "ApprovalStorageUnavailable", "DurableApprovalStore"]
