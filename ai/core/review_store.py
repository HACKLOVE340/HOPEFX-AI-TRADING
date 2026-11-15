"""Durable, operator-scoped review tasks for the AI Core.

This store intentionally has a small surface: it persists review context and
human decisions, never trading state, credentials, prompts, or tool arguments.
When the database is unavailable it keeps a bounded process-local fallback and
reports that fact to callers instead of pretending durability exists.
"""

from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime
from typing import Any

from ai.guardrails.output import scan_output
from api.db_store import db_delete, db_get, db_set

_MAX_ROWS = 200
_LOCK = threading.RLock()
_MEMORY: dict[str, list[dict[str, Any]]] = {}


def _key(operator: str) -> str:
    return f"ai_core.review_tasks:{operator}"


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _read(operator: str) -> tuple[list[dict[str, Any]], bool]:
    key = _key(operator)
    stored = db_get(key)
    if isinstance(stored, list):
        rows = [row for row in stored if isinstance(row, dict)][-_MAX_ROWS:]
        _MEMORY[operator] = rows
        return rows, True
    return list(_MEMORY.get(operator, [])), False


def _write(operator: str, rows: list[dict[str, Any]]) -> bool:
    rows = rows[-_MAX_ROWS:]
    _MEMORY[operator] = rows
    return bool(db_set(_key(operator), rows, changed_by=operator))


def list_tasks(operator: str) -> dict[str, Any]:
    with _LOCK:
        rows, durable = _read(operator)
        return {"tasks": list(reversed(rows)), "durable": durable}


def create_task(
    operator: str, *, title: str, rationale: str, source: str, evidence_digest: str | None
) -> dict[str, Any]:
    scan_output(f"{title}\n{rationale}\n{source}\n{evidence_digest or ''}")
    row = {
        "id": uuid.uuid4().hex,
        "created_at": _now(),
        "updated_at": _now(),
        "operator": operator,
        "title": title.strip(),
        "rationale": rationale.strip(),
        "source": source.strip(),
        "evidence_digest": evidence_digest,
        "status": "open",
        "decision": None,
        "decision_note": None,
        "decided_at": None,
    }
    with _LOCK:
        rows, _ = _read(operator)
        durable = _write(operator, rows + [row])
    return {"task": row, "durable": durable}


def decide_task(operator: str, task_id: str, *, decision: str, note: str) -> dict[str, Any] | None:
    scan_output(f"{task_id}\n{decision}\n{note}")
    with _LOCK:
        rows, _ = _read(operator)
        for stored_row in rows:
            if stored_row.get("id") != task_id:
                continue
            decided = dict(stored_row)
            decided.update(
                {
                    "updated_at": _now(),
                    "status": "completed" if decision in {"accepted", "rejected"} else "deferred",
                    "decision": decision,
                    "decision_note": note.strip() or None,
                    "decided_at": _now(),
                }
            )
            updated = [decided if item.get("id") == task_id else item for item in rows]
            durable = _write(operator, updated)
            return {"task": decided, "durable": durable}
    return None


def reset_for_testing() -> None:
    """Drop every task, durable rows included.

    Clearing only the process-local fallback is not a reset: `_read` prefers
    the database, so orphaned rows from an earlier run would walk straight
    back into `list_tasks` and the "empty" store would be a lie.
    """
    with _LOCK:
        _MEMORY.clear()
        db_delete(_key("owner-a"))
        db_delete(_key("owner-b"))
