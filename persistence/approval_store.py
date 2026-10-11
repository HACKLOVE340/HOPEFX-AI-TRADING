from __future__ import annotations

"""Durable, fail-closed storage for exact-bound AI approvals.

The store deliberately uses SQLite's transactional locking rather than process
memory. Each operation opens its own connection, so a restarted worker or a
second worker observes the same approval and revocation state. The database
path must point at a durable application volume in deployed environments.
"""

import os
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path


class ApprovalStorageError(RuntimeError):
    """Base class for approval persistence failures."""


class ApprovalStorageUnavailable(ApprovalStorageError):
    """The approval store could not be read or written."""


class DurableApprovalStore:
    """SQLite-backed approval records with expiry and durable revocation."""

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
        now = float(self.clock())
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
                    (ref, action, parameters_hash, requester, scope, binding_hash, now, expires_at),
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
        now: float | None = None,
    ) -> bool:
        check_at = float(self.clock() if now is None else now)
        try:
            with self._connection() as connection:
                row = connection.execute(
                    """
                    SELECT ref, action, parameters_hash, requester, scope, binding_hash,
                           expires_at, revoked_at
                    FROM ai_approval_records
                    WHERE ref = ?
                    """,
                    (ref,),
                ).fetchone()
        except (OSError, sqlite3.Error) as exc:
            raise ApprovalStorageUnavailable("approval could not be read") from exc
        if row is None or row[7] is not None or float(row[6]) <= check_at:
            return False
        expected = (ref, action, parameters_hash, requester, scope, binding_hash)
        actual = tuple(row[:6])
        return actual == expected

    def revoke(self, ref: str, *, revoked_by: str, now: float | None = None) -> bool:
        if not isinstance(revoked_by, str) or not revoked_by.strip():
            raise ValueError("revoked_by is required")
        revoked_at = float(self.clock() if now is None else now)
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
                    revoked_by TEXT
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS ix_ai_approval_records_expiry ON ai_approval_records (expires_at)"
            )
            return connection
        except (OSError, sqlite3.Error) as exc:
            raise ApprovalStorageUnavailable("approval storage is unavailable") from exc

    def __repr__(self) -> str:
        return f"DurableApprovalStore(path={self.path!s})"


__all__ = ["ApprovalStorageError", "ApprovalStorageUnavailable", "DurableApprovalStore"]
