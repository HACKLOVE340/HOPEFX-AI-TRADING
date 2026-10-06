# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""§16: five memory tiers, distinguished by how long they last.

`ai/memory/store.py` holds what a *department* has seen. This holds what the AI
knows about working with one *operator*, and the two are different questions:
"what has Risk & Compliance observed" versus "what were we in the middle of".

## The tiers differ by retention, and the retention is enforced

Working memory that survives the turn is not working memory, it is a leak with
a label. Each boundary below actually clears its tier, and a test asserts it —
because a tier list in a docstring with one dict behind it is five names for one
thing.

    working    the current turn      cleared by end_turn
    session    the current session   cleared by end_session (which ends the turn)
    episodic   significant events    survives a session, bounded
    project    long-running work     survives a session, bounded
    long_term  approved facts        written only through ai/memory/governance.py

`long_term` has no public `remember` path of its own by design: reaching it
requires an approval, and a second door into the same room is the shape
`ai/policy/roles.py` exists to prevent.

## Everything carries provenance and is scanned

`source` is required. An unattributable memory is one nobody can check, and it
will be handed back to a model later as though somebody had. And every value
goes through `scan_output` before it is stored, at every tier: memory is
durable, so a secret written here outlives the conversation that leaked it.
"""

from __future__ import annotations

import itertools
import json
import logging
import threading
from copy import deepcopy
from collections import deque
from datetime import UTC, datetime
from typing import Any

from ai.guardrails.output import scan_output

logger = logging.getLogger(__name__)

#: Ordered shortest-lived to longest.
TIERS: tuple[str, ...] = ("working", "session", "episodic", "project", "long_term")

#: Entries kept per (operator, tier).
#:
#: Working and session are small because they are a scratchpad, not a record.
#: Episodic is larger because a significant event is worth keeping and there are
#: not many. The durable record of what happened is the audit trail, which has
#: its own retention and its own hash chain; none of this is that.
LIMITS: dict[str, int] = {
    "working": 50,
    "session": 200,
    "episodic": 500,
    "project": 500,
    "long_term": 500,
}

#: Cleared when a turn ends. Anything not here survives it.
_TURN_SCOPED = ("working",)

#: Cleared when a session ends — including the turn inside it, because a turn
#: cannot outlive the session it happened in.
_SESSION_SCOPED = ("working", "session")

_LOCK = threading.Lock()
_IDS = itertools.count(1)
#: A plain dict, not a defaultdict: `_bucket` creates each deque with the
#: tier's own maxlen, and a default factory would silently create an
#: unbounded one for anything that reached this dict another way.
_ENTRIES: dict[tuple[str, str], deque[dict[str, Any]]] = {}


def _bucket(operator: str, tier: str) -> deque[dict[str, Any]]:
    key = (operator, tier)
    if key not in _ENTRIES:
        _ENTRIES[key] = deque(maxlen=LIMITS[tier])
    return _ENTRIES[key]


def _scan_for_secrets(value: Any) -> None:
    """Scan raw leaves before JSON escaping can hide a credential pattern."""
    if isinstance(value, str):
        scan_output(value)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            _scan_for_secrets(str(key))
            _scan_for_secrets(item)
        return
    if isinstance(value, (list, tuple, set)):
        for item in value:
            _scan_for_secrets(item)
        return
    scan_output(str(value))


def remember(
    tier: str,
    *,
    operator: str,
    kind: str,
    value: Any,
    source: str,
    session_id: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """Store one thing at one tier, and return the stored entry."""
    if tier not in LIMITS:
        raise ValueError(f"unknown tier {tier!r}; a typo must not open a memory nobody reads")
    if not operator.strip():
        raise ValueError("a memory entry belongs to one operator")
    if not kind.strip():
        raise ValueError("a memory entry needs a kind")
    if not source.strip():
        # An unattributable memory is one nobody can check, and it will be
        # handed back to a model later as though somebody had.
        raise ValueError("a memory entry needs a source; provenance is not optional")
    if session_id is not None and not session_id.strip():
        raise ValueError("a scoped memory entry needs a session id")

    if tier == "long_term":
        raise PermissionError("long-term memory requires the governance approval path")

    try:
        json.dumps(value, sort_keys=True, default=str)
    except TypeError as exc:
        raise ValueError(f"memory value is not JSON-serialisable: {exc}") from None

    # Scan RAW fields as well as values. JSON escaping can otherwise transform a
    # credential containing quotes/backslashes before the guardrail sees it.
    _scan_for_secrets(
        {
            "operator": operator,
            "kind": kind,
            "value": value,
            "source": source,
            "session_id": session_id,
            "extra": extra,
        }
    )

    entry = {
        "id": f"m{next(_IDS)}",
        "tier": tier,
        "operator": operator,
        "kind": kind,
        "value": value,
        "source": source,
        "at": datetime.now(UTC).isoformat(),
        **extra,
    }
    if session_id is not None:
        entry["session_id"] = session_id
    with _LOCK:
        _bucket(operator, tier).append(deepcopy(entry))
    return deepcopy(entry)


def _remember_approved_long_term(
    *,
    operator: str,
    kind: str,
    value: Any,
    source: str,
    approved_by: str,
    approved_at: str,
) -> dict[str, Any]:
    """Governance-only writer for approved long-term facts.

    Public remember() deliberately refuses the long-term tier even when a
    caller supplies approval-looking metadata. Keeping the sole write door in
    a separately named private function makes an attempted bypass visible in
    code review and source scans instead of turning two strings into authority.
    """
    if not approved_by.strip() or not approved_at.strip():
        raise PermissionError("long-term memory requires an identified approval")
    if not operator.strip():
        raise ValueError("a memory entry belongs to one operator")
    if not kind.strip():
        raise ValueError("a memory entry needs a kind")
    if not source.strip():
        raise ValueError("a memory entry needs a source; provenance is not optional")

    try:
        json.dumps(value, sort_keys=True, default=str)
    except TypeError as exc:
        raise ValueError(f"memory value is not JSON-serialisable: {exc}") from None

    _scan_for_secrets(
        {
            "operator": operator,
            "kind": kind,
            "value": value,
            "source": source,
            "approved_by": approved_by,
            "approved_at": approved_at,
        }
    )
    entry = {
        "id": f"m{next(_IDS)}",
        "tier": "long_term",
        "operator": operator,
        "kind": kind,
        "value": value,
        "source": source,
        "at": datetime.now(UTC).isoformat(),
        "approved_by": approved_by,
        "approved_at": approved_at,
    }
    with _LOCK:
        _bucket(operator, "long_term").append(deepcopy(entry))
    return deepcopy(entry)

def recall(tier: str, *, operator: str, kind: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    """What this operator has at this tier, newest first."""
    if tier not in LIMITS:
        raise ValueError(f"unknown tier {tier!r}")
    with _LOCK:
        rows = deepcopy(list(_bucket(operator, tier)))
    if kind:
        rows = [r for r in rows if r["kind"] == kind]
    return list(reversed(rows))[: max(0, limit)]


def recall_all(*, operator: str) -> dict[str, list[dict[str, Any]]]:
    """Every tier at once, for review and for deletion."""
    return {tier: recall(tier, operator=operator, limit=LIMITS[tier]) for tier in TIERS}


def end_turn(operator: str, *, session_id: str | None = None) -> int:
    """End a turn, optionally restricting cleanup to its authenticated session.

    Existing operator-wide callers keep their behaviour. A session-scoped
    caller cannot clear another tab's entries or unscoped legacy entries.
    """
    return _clear(operator, _TURN_SCOPED, session_id=session_id)


def end_session(operator: str, *, session_id: str | None = None) -> int:
    """A session ended. Ends the turn inside it too, for that session only."""
    return _clear(operator, _SESSION_SCOPED, session_id=session_id)


def _clear(operator: str, scoped: tuple[str, ...], *, session_id: str | None = None) -> int:
    if session_id is not None and not session_id.strip():
        raise ValueError("session cleanup needs an identified session")
    removed = 0
    with _LOCK:
        for tier in scoped:
            bucket = _ENTRIES.get((operator, tier))
            if bucket:
                if session_id is None:
                    removed += len(bucket)
                    bucket.clear()
                else:
                    kept = [entry for entry in bucket if entry.get("session_id") != session_id]
                    removed += len(bucket) - len(kept)
                    bucket.clear()
                    bucket.extend(kept)
    return removed


def forget_operator(operator: str) -> int:
    """Drop everything at every tier for one operator.

    Used by `ai/memory/governance.py`. Deliberately not exported as a casual
    convenience: deletion has a governed path with a report, and a second
    unreported one would make the report a partial truth.
    """
    removed = 0
    with _LOCK:
        for tier in TIERS:
            bucket = _ENTRIES.pop((operator, tier), None)
            if bucket:
                removed += len(bucket)
    return removed


def find(entry_id: str, *, operator: str) -> dict[str, Any] | None:
    """One entry, if it belongs to this operator.

    Scoped on purpose: an id is a guessable handle, and a lookup that ignored
    the owner would be a read of somebody else's memory by trying numbers.
    """
    with _LOCK:
        for tier in TIERS:
            for entry in _ENTRIES.get((operator, tier), ()):
                if entry["id"] == entry_id:
                    return deepcopy(entry)
    return None


def _find_mutable(entry_id: str, *, operator: str) -> dict[str, Any] | None:
    """Governance-only mutable lookup.

    Public readers receive defensive copies; correction needs one internal
    mutation point so callers cannot edit retained memory by holding a reference.
    """
    with _LOCK:
        for tier in TIERS:
            for entry in _ENTRIES.get((operator, tier), ()):
                if entry["id"] == entry_id:
                    return entry
    return None


def stats(*, operator: str) -> dict[str, int]:
    return {tier: len(_ENTRIES.get((operator, tier), ())) for tier in TIERS}


def reset_for_testing() -> None:
    with _LOCK:
        _ENTRIES.clear()


__all__ = [
    "LIMITS",
    "TIERS",
    "end_session",
    "end_turn",
    "find",
    "forget_operator",
    "recall",
    "recall_all",
    "remember",
    "reset_for_testing",
    "stats",
]
