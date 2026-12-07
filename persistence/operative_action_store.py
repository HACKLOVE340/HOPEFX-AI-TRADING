# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Durable, append-only journal of operative action events (F-52).

The operative surface (registry, grants, dispatcher action store, ledger) was
in-process, so a restart took the platform's view of *what it had been asked to
do* with it. This store answers the durability half of that finding, and it is
built the way the neighbouring approval store is built, for the same reasons:

* **Append-only.** Every state change is a row. Nothing is updated in place, so
  the journal cannot be rewritten to tell a better story, and the history of an
  action that went wrong survives exactly as it happened.
* **Its own file, one connection per operation.** A restarted worker (or a
  second worker) sees the same rows, which is the whole point; process memory is
  explicitly refused so "durable" cannot be claimed by an in-memory database.
* **Loud when unavailable.** Callers that must not run unrecorded get
  :class:`OperativeActionStorageUnavailable` and refuse; see
  ``devices/action_journal.py`` for the fail-closed seam and
  ``devices/dispatch.py`` for where a change-action turns that into a refusal.

What this store deliberately does **not** do: it does not decide whether an
action completed. An action that was in flight when the process stopped is
written back as ``unknown`` with the reason naming the restart — never as
completed and never as failed (DEV-009: an acknowledgement is not physical
completion; DEV-006: a reading nobody took is unmeasured, not zero).
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS operative_action_events (
    seq         INTEGER PRIMARY KEY AUTOINCREMENT,
    action_id   TEXT    NOT NULL,
    recorded_at REAL    NOT NULL,
    state       TEXT    NOT NULL,
    reason      TEXT    NOT NULL DEFAULT '',
    durability  TEXT    NOT NULL DEFAULT 'required',
    payload     TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_operative_action_events_action
    ON operative_action_events (action_id, seq);
CREATE INDEX IF NOT EXISTS ix_operative_action_events_state
    ON operative_action_events (state, seq);
"""


class OperativeActionStorageError(RuntimeError):
    """Base class for operative-action journal failures."""


class OperativeActionStorageUnavailable(OperativeActionStorageError):
    """The journal could not be read or written.

    Raised, never swallowed into a false success: an action recorded nowhere is
    an action nobody can review afterwards.
    """


def _as_json(payload: Mapping[str, Any]) -> str:
    try:
        return json.dumps(dict(payload), default=str, sort_keys=True)
    except (TypeError, ValueError) as exc:  # pragma: no cover - defensive
        raise OperativeActionStorageUnavailable(f"action record is not serialisable: {exc}") from exc


class DurableOperativeActionStore:
    """Append-only SQLite journal of operative action events."""

    def __init__(
        self,
        path: str | os.PathLike[str],
        *,
        timeout_seconds: float = 5.0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if not isinstance(path, (str, os.PathLike)) or not str(path).strip():
            raise ValueError("operative action journal path is required")
        if str(path) == ":memory:":
            raise ValueError("operative action journal must be durable, not process-local memory")
        if timeout_seconds <= 0:
            raise ValueError("operative action journal timeout must be positive")
        self.path = Path(path).expanduser()
        self.timeout_seconds = timeout_seconds
        self.clock = clock

    @classmethod
    def from_env(cls, *, clock: Callable[[], float] = time.time) -> DurableOperativeActionStore:
        """Build the configured journal; the default is a local durable data file."""
        path = os.getenv("HOPEFX_OPERATIVE_ACTION_JOURNAL", "data/operative_actions.sqlite3")
        return cls(path, clock=clock)

    # ── writing ───────────────────────────────────────────────────────────────

    def append(
        self,
        *,
        action_id: str,
        state: str,
        payload: Mapping[str, Any],
        reason: str = "",
        durability: str = "required",
        recorded_at: float | None = None,
    ) -> int:
        """Append one event and return its sequence number.

        ``True``-like acknowledgement is the *row* being committed, which is why
        the sequence number is returned rather than a bare success flag.
        """
        if not isinstance(action_id, str) or not action_id.strip():
            raise OperativeActionStorageUnavailable("action_id is required to journal an action event")
        if not isinstance(state, str) or not state.strip():
            raise OperativeActionStorageUnavailable("state is required to journal an action event")
        at = float(self.clock() if recorded_at is None else recorded_at)
        connection = self._connection()
        try:
            cursor = connection.execute(
                "INSERT INTO operative_action_events "
                "(action_id, recorded_at, state, reason, durability, payload) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (action_id, at, state, reason, durability, _as_json(payload)),
            )
            connection.commit()
            return int(cursor.lastrowid or 0)
        except sqlite3.Error as exc:
            raise OperativeActionStorageUnavailable(f"journal write failed: {exc}") from exc
        finally:
            connection.close()

    # ── reading ───────────────────────────────────────────────────────────────

    def history(self, action_id: str) -> list[dict[str, Any]]:
        """Every recorded event for one action, in the order it happened."""
        connection = self._connection()
        try:
            rows = connection.execute(
                "SELECT seq, action_id, recorded_at, state, reason, durability, payload "
                "FROM operative_action_events WHERE action_id = ? ORDER BY seq ASC",
                (action_id,),
            ).fetchall()
        except sqlite3.Error as exc:
            raise OperativeActionStorageUnavailable(f"journal read failed: {exc}") from exc
        finally:
            connection.close()
        return [self._row_to_event(row) for row in rows]

    def latest(self, *, limit: int | None = None) -> list[dict[str, Any]]:
        """The most recent event for each action, newest action first."""
        connection = self._connection()
        try:
            rows = connection.execute(
                "SELECT seq, action_id, recorded_at, state, reason, durability, payload "
                "FROM operative_action_events AS e "
                "WHERE seq = (SELECT MAX(seq) FROM operative_action_events WHERE action_id = e.action_id) "
                "ORDER BY seq DESC"
            ).fetchall()
        except sqlite3.Error as exc:
            raise OperativeActionStorageUnavailable(f"journal read failed: {exc}") from exc
        finally:
            connection.close()
        events = [self._row_to_event(row) for row in rows]
        return events[:limit] if limit is not None else events

    def count(self) -> int:
        """How many events the journal holds — the denominator for any claim about it."""
        connection = self._connection()
        try:
            row = connection.execute("SELECT COUNT(*) FROM operative_action_events").fetchone()
        except sqlite3.Error as exc:
            raise OperativeActionStorageUnavailable(f"journal read failed: {exc}") from exc
        finally:
            connection.close()
        return int(row[0]) if row else 0

    def check_writable(self) -> None:
        """Prove the journal can take a write, without writing an event.

        Opening the store creates the schema (a write on a new file), and
        ``BEGIN IMMEDIATE`` takes SQLite's write lock, which a read-only file
        or directory refuses. Nothing is committed. Raises
        :class:`OperativeActionStorageUnavailable` naming the path.
        """
        connection = self._connection()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("ROLLBACK")
        except sqlite3.Error as exc:
            raise OperativeActionStorageUnavailable(f"journal at {self.path} is not writable: {exc}") from exc
        finally:
            connection.close()

    # ── internals ─────────────────────────────────────────────────────────────

    @staticmethod
    def _row_to_event(row: tuple[Any, ...]) -> dict[str, Any]:
        seq, action_id, recorded_at, state, reason, durability, payload = row
        try:
            record = json.loads(payload)
        except (TypeError, ValueError):
            record = {"payload_unreadable": str(payload)[:200]}
        return {
            "seq": int(seq),
            "action_id": str(action_id),
            "recorded_at": float(recorded_at),
            "state": str(state),
            "reason": str(reason),
            "durability": str(durability),
            "record": record,
        }

    def _connection(self) -> sqlite3.Connection:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(str(self.path), timeout=self.timeout_seconds)
            connection.executescript(_SCHEMA)
        except (OSError, sqlite3.Error) as exc:
            raise OperativeActionStorageUnavailable(f"journal unavailable at {self.path}: {exc}") from exc
        return connection

    def __repr__(self) -> str:  # pragma: no cover - debug helper
        return f"DurableOperativeActionStore(path={str(self.path)!r})"
