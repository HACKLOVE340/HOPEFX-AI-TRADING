# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A durable, revocable consent store for ``ai.privacy.consent`` (stdlib SQLite).

Owner decision (ADR 0060): camera consent is stored and revocable, with a
privacy and retention design first. This is that store.

## What is stored, and what is not

Per operator and sensor: whether consent is currently granted, its scope, when
it was granted and when it was withdrawn. Plus an append-only history of grant
and revoke events with the same fields. **No frame, image, landmark, position
or any other sensor output is ever written here.** Nothing about the camera's
content is retained by this module at all.

## Retention

* The current state of each (operator, sensor) is kept until the operator's
  account is deleted: deleting it would turn "withdrew consent" back into
  "never asked", which ``consent.py`` treats as different facts.
* History events older than ``RETENTION_DAYS`` (365, matching the one-year
  record retention the owner chose in ADR 0060) are removed by
  :meth:`SqliteConsentStore.purge_history`. Nothing calls it on a schedule yet;
  that is a deployment decision.

## Location

``HOPEFX_CONSENT_STORE`` names the file; the default is
``data/privacy_consent.sqlite3`` (``data/`` is gitignored). Containers with a
read-only root should point it at their writable state mount, as the action
journal does.

An unreadable store raises from every method, and ``consent.check`` turns that
into a refusal: an unreadable permission is not a granted one.
"""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Final

from ai.privacy.consent import _Record

RETENTION_DAYS: Final[int] = 365

PRIVACY_NOTE: Final[str] = (
    "Only whether you consented, its scope and when it was granted or withdrawn is stored. "
    "No camera frames, images, landmarks or positions are stored by the consent record. "
    f"Grant and withdrawal history older than {RETENTION_DAYS} days is purged; the current state "
    "is kept so a withdrawal is never mistaken for never having been asked. "
    "Withdraw at any time; the camera stops being used on the next check."
)

_DEFAULT = Path(__file__).resolve().parents[2] / "data" / "privacy_consent.sqlite3"


def default_path() -> Path:
    raw = os.environ.get("HOPEFX_CONSENT_STORE", "").strip()
    return Path(raw) if raw else _DEFAULT


class SqliteConsentStore:
    """The ``read`` / ``write`` / ``sensors`` interface ``consent.set_store`` expects."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path is not None else default_path()
        self._lock = threading.RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS consent_current (
                    operator TEXT NOT NULL, sensor TEXT NOT NULL,
                    granted INTEGER NOT NULL, scope TEXT NOT NULL,
                    at REAL NOT NULL, revoked_at REAL,
                    PRIMARY KEY (operator, sensor));
                CREATE TABLE IF NOT EXISTS consent_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    operator TEXT NOT NULL, sensor TEXT NOT NULL,
                    event TEXT NOT NULL, scope TEXT NOT NULL, at REAL NOT NULL);
                """
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=5.0)

    def read(self, operator: str, sensor: str) -> _Record | None:
        with self._lock, self._connect() as db:
            row = db.execute(
                "SELECT granted, scope, at, revoked_at FROM consent_current WHERE operator=? AND sensor=?",
                (operator, sensor),
            ).fetchone()
        if row is None:
            return None
        return _Record(granted=bool(row[0]), scope=row[1], at=row[2], revoked_at=row[3])

    def write(self, operator: str, sensor: str, record: _Record) -> None:
        event = "granted" if record.granted else "revoked"
        event_at = record.at if record.granted else (record.revoked_at or time.time())
        with self._lock, self._connect() as db:
            db.execute(
                "INSERT INTO consent_current (operator, sensor, granted, scope, at, revoked_at) "
                "VALUES (?,?,?,?,?,?) ON CONFLICT(operator, sensor) DO UPDATE SET "
                "granted=excluded.granted, scope=excluded.scope, at=excluded.at, revoked_at=excluded.revoked_at",
                (operator, sensor, int(record.granted), record.scope, record.at, record.revoked_at),
            )
            db.execute(
                "INSERT INTO consent_history (operator, sensor, event, scope, at) VALUES (?,?,?,?,?)",
                (operator, sensor, event, record.scope, event_at),
            )

    def sensors(self, operator: str) -> dict[str, _Record]:
        with self._lock, self._connect() as db:
            rows = db.execute(
                "SELECT sensor, granted, scope, at, revoked_at FROM consent_current WHERE operator=?", (operator,)
            ).fetchall()
        return {r[0]: _Record(granted=bool(r[1]), scope=r[2], at=r[3], revoked_at=r[4]) for r in rows}

    def history(self, operator: str) -> list[dict[str, Any]]:
        with self._lock, self._connect() as db:
            rows = db.execute(
                "SELECT sensor, event, scope, at FROM consent_history WHERE operator=? ORDER BY id", (operator,)
            ).fetchall()
        return [{"sensor": r[0], "event": r[1], "scope": r[2], "at": r[3]} for r in rows]

    def purge_history(self, *, now: float | None = None) -> int:
        cutoff = (now if now is not None else time.time()) - RETENTION_DAYS * 86400
        with self._lock, self._connect() as db:
            return db.execute("DELETE FROM consent_history WHERE at < ?", (cutoff,)).rowcount


_installed = False
_install_lock = threading.Lock()


def install_durable_store() -> bool:
    """Make ``consent`` use the durable store. Idempotent; False (logged by caller) if it cannot open."""
    global _installed
    from ai.privacy import consent

    with _install_lock:
        if _installed:
            return True
        if "PYTEST_CURRENT_TEST" in os.environ and not os.environ.get("HOPEFX_CONSENT_STORE", "").strip():
            # Under a test run with no explicit path, keep whatever store the
            # test set up rather than writing the repository's data/ file.
            return False
        consent.set_store(SqliteConsentStore())
        _installed = True
        return True
