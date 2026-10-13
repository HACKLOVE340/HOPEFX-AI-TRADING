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

import json
import logging
import threading
import uuid
from collections import deque
from copy import deepcopy
from datetime import UTC, datetime
from typing import Any

from ai.guardrails.output import scan_output
from ai.memory.provenance import EvidenceEnvelope, content_digest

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

#: Optional durable backend for operator-scoped tiers. Working memory is
#: deliberately never persisted: a process restart ends the interrupted turn.
_BACKEND: Any | None = None


class MemoryPersistenceUnavailable(RuntimeError):
    """A durable operator-memory mutation was not acknowledged."""


def set_backend(backend: Any | None) -> None:
    """Install the operator-memory backend used by durable tiers."""
    global _BACKEND
    _BACKEND = backend


def current_backend() -> Any | None:
    """Return the installed operator-memory backend, if any."""
    return _BACKEND


def backend_is_durable() -> bool:
    """Whether session/project/episodic/long-term memory can survive restart."""
    return _BACKEND is not None


def _new_id(prefix: str) -> str:
    """Collision-safe across workers and restarts."""
    return f"{prefix}{uuid.uuid4().hex}"


def _persist(entry: dict[str, Any], *, require_durable: bool = False) -> bool:
    """Persist every tier except working memory, optionally failing closed."""
    if entry["tier"] == "working" or _BACKEND is None:
        if require_durable:
            raise MemoryPersistenceUnavailable("AI operator memory has no durable backend.")
        return False
    try:
        acknowledged = _BACKEND.write_entry(deepcopy(entry))
    except Exception as exc:
        # Remembering context must not take chat/trading down, but the loss of
        # durability must be visible rather than silently presented as stored.
        logger.exception(
            "ai.memory: durable operator-memory write failed for tier=%s",
            entry["tier"],
        )
        if require_durable:
            raise MemoryPersistenceUnavailable("AI operator-memory write failed.") from exc
        return False
    if acknowledged is not True:
        logger.error("ai.memory: operator-memory write was not acknowledged for tier=%s", entry["tier"])
        if require_durable:
            raise MemoryPersistenceUnavailable("AI operator-memory write was not acknowledged.")
        return False
    return True


#: A plain dict, not a defaultdict: `_bucket` creates each deque with the
#: tier's own maxlen, and a default factory would silently create an
#: unbounded one for anything that reached this dict another way.
_ENTRIES: dict[tuple[str, str], deque[dict[str, Any]]] = {}


#: The record shape this module writes. The reader treats a row without a
#: version as this one, so an entry written before the field existed stays
#: readable rather than being read as "unknown provenance".
MEMORY_ENTRY_VERSION = "memory-v1"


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
    tenant_id: str | None = None,
    scope: str | None = None,
    version: str | None = None,
    require_durable: bool = False,
    **extra: Any,
) -> dict[str, Any]:
    """Store one thing at one tier, and return the stored entry.

    `tenant_id`, `scope` and `version` are the provenance a caller may hold
    better than this function does: which tenant the entry belongs to, what it
    is scoped to, and which writer produced it. They are optional because every
    in-repo writer omits them and the tier itself carries the rest, but a blank
    value is refused rather than stored as though it named something. They are
    scanned for credentials along with the other raw fields, and they are
    recorded on the entry, because a consumer cannot tell an unscoped entry from
    a scoped one it was not told about. The defaults are the ones this module
    already used when scanning: the tenant is the operator, the scope is the tier
    and session, and the version is the shape written here. A legacy row that
    lacks them still reads, through the reader's own fallbacks.
    """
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
    if tenant_id is not None and not tenant_id.strip():
        raise ValueError("tenant_id cannot be blank")
    if scope is not None and not scope.strip():
        raise ValueError("scope cannot be blank")
    if version is not None and not version.strip():
        raise ValueError("version cannot be blank")

    from ai.memory.provenance import content_digest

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
            "tenant_id": tenant_id or operator,
            "scope": scope or f"{tier}:{session_id or 'operator'}",
            "version": version or MEMORY_ENTRY_VERSION,
            "extra": extra,
        }
    )

    entry = {
        "id": _new_id("m"),
        "tier": tier,
        "operator": operator,
        "kind": kind,
        "value": value,
        "source": source,
        "at": datetime.now(UTC).isoformat(),
        # Provenance travels with the entry, so a reader does not have to infer
        # it, and a digest of the value makes a later edit detectable. None of
        # these can arrive through `extra`: they are named parameters above.
        "tenant_id": tenant_id or operator,
        "scope": scope or f"{tier}:{session_id or 'operator'}",
        "version": version or MEMORY_ENTRY_VERSION,
        "digest": content_digest(value),
        **extra,
    }
    if session_id is not None:
        entry["session_id"] = session_id
    if require_durable:
        _persist(entry, require_durable=True)
    with _LOCK:
        _bucket(operator, tier).append(deepcopy(entry))
    if not require_durable:
        _persist(entry)
    return deepcopy(entry)


def _remember_approved_long_term(
    *,
    operator: str,
    kind: str,
    value: Any,
    source: str,
    approved_by: str,
    approved_at: str,
    require_durable: bool = False,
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
        "id": _new_id("m"),
        "tier": "long_term",
        "operator": operator,
        "kind": kind,
        "value": value,
        "source": source,
        "at": datetime.now(UTC).isoformat(),
        "approved_by": approved_by,
        "approved_at": approved_at,
    }
    if require_durable:
        _persist(entry, require_durable=True)
    with _LOCK:
        _bucket(operator, "long_term").append(deepcopy(entry))
    if not require_durable:
        _persist(entry)
    return deepcopy(entry)


def recall(tier: str, *, operator: str, kind: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    """What this operator has at this tier, newest first.

    SQL is authoritative for durable tiers. A worker-local copy cannot prove
    that another worker has not corrected or deleted a retained fact.
    """
    if tier not in LIMITS:
        raise ValueError(f"unknown tier {tier!r}")
    with _LOCK:
        local_rows = deepcopy(list(_bucket(operator, tier)))

    rows = local_rows
    if tier != "working" and _BACKEND is not None:
        try:
            rows = _BACKEND.read_entries(
                operator=operator,
                tier=tier,
                kind=kind,
                limit=LIMITS[tier],
            )
        except Exception:
            logger.exception(
                "ai.memory: durable operator-memory read failed for tier=%s",
                tier,
            )
            # Neither a stale cache nor an empty success can establish what
            # the operator currently retains during a database outage.
            raise RuntimeError("durable memory read unavailable") from None
    if kind:
        rows = [r for r in rows if r["kind"] == kind]
    rows.sort(key=lambda r: str(r.get("at", "")), reverse=True)
    return deepcopy(rows[: max(0, limit)])


def recall_all(*, operator: str) -> dict[str, list[dict[str, Any]]]:
    """Every tier at once, for review and for deletion."""
    return {tier: recall(tier, operator=operator, limit=LIMITS[tier]) for tier in TIERS}


def evidence(
    tier: str,
    *,
    operator: str,
    tenant_id: str | None = None,
    scope: str | None = None,
    limit: int = 50,
) -> list[EvidenceEnvelope]:
    """Adapt authoritative SQL rows or the working cache to one envelope.

    The storage source is explicit: durable tiers are ``sql`` and working
    memory is ``cache``.  The original entry ``source`` remains in the payload
    as attribution and is never silently replaced.
    """
    rows = recall(tier, operator=operator, limit=limit)
    tenant = tenant_id or operator
    effective_scope = scope or f"{tier}:{operator}"
    storage_source = "cache" if tier == "working" else "sql"
    return [
        EvidenceEnvelope.from_payload(
            row["value"],
            tenant_id=str(row.get("tenant_id", tenant)),
            scope=str(row.get("scope", effective_scope)),
            source=storage_source,
            version=str(row.get("version", MEMORY_ENTRY_VERSION)),
            record_id=str(row["id"]),
            observed_at=str(row.get("at", "")),
        )
        for row in rows
    ]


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

    durable_tiers = tuple(tier for tier in scoped if tier != "working")
    if durable_tiers and _BACKEND is not None:
        try:
            _BACKEND.delete_scope(
                operator=operator,
                tiers=durable_tiers,
                session_id=session_id,
            )
        except Exception:
            logger.exception("ai.memory: durable session cleanup failed")
            # A history endpoint must not say "cleared" when rows that survive a
            # restart are still present.
            raise RuntimeError("durable memory cleanup failed") from None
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

    Scoped on purpose: an id is a handle, and a lookup that ignored the owner
    would be a read of somebody else's memory by trying ids.
    """
    with _LOCK:
        for tier in TIERS:
            if tier != "working" and _BACKEND is not None:
                continue
            for entry in _ENTRIES.get((operator, tier), ()):
                if entry["id"] == entry_id:
                    return deepcopy(entry)

    if _BACKEND is not None:
        try:
            entry = _BACKEND.find_entry(entry_id=entry_id, operator=operator)
        except Exception:
            logger.exception("ai.memory: durable operator-memory lookup failed")
            raise RuntimeError("durable memory lookup unavailable") from None
        if entry is not None:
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


def _cache_entry(entry: dict[str, Any]) -> None:
    """Cache an entry already committed by the durable backend."""
    operator = str(entry.get("operator", ""))
    tier = str(entry.get("tier", ""))
    if tier not in LIMITS or not operator:
        raise ValueError("cached memory entry must retain its owner and tier")
    with _LOCK:
        bucket = _bucket(operator, tier)
        if not any(current["id"] == entry["id"] for current in bucket):
            bucket.append(deepcopy(entry))


def _replace_entry(entry: dict[str, Any], *, require_durable: bool = False) -> None:
    """Persist and cache a governed correction to one existing entry."""
    operator = str(entry.get("operator", ""))
    tier = str(entry.get("tier", ""))
    if tier not in LIMITS or not operator:
        raise ValueError("replacement memory entry must retain its owner and tier")

    if require_durable and tier == "working":
        raise MemoryPersistenceUnavailable("working memory cannot satisfy durable correction.")
    if tier != "working" and _BACKEND is None and require_durable:
        raise MemoryPersistenceUnavailable("AI operator memory has no durable backend.")
    if tier != "working" and _BACKEND is not None:
        # Correcting retained memory is a user-governed mutation. Unlike an
        # ordinary remember(), it must not report success if durable state did
        # not change.
        try:
            acknowledged = _BACKEND.update_entry(deepcopy(entry))
        except Exception as exc:
            if require_durable:
                raise MemoryPersistenceUnavailable("AI operator-memory correction failed.") from exc
            raise
        if acknowledged is not True:
            raise MemoryPersistenceUnavailable("AI operator-memory correction was not acknowledged.")

    with _LOCK:
        bucket = _bucket(operator, tier)
        for index, current in enumerate(bucket):
            if current["id"] == entry["id"]:
                bucket[index] = deepcopy(entry)
                break
        else:
            bucket.append(deepcopy(entry))


def stats(*, operator: str) -> dict[str, int]:
    return {tier: len(recall(tier, operator=operator, limit=LIMITS[tier])) for tier in TIERS}


def reset_for_testing() -> None:
    global _BACKEND
    with _LOCK:
        _ENTRIES.clear()
    _BACKEND = None


__all__ = [
    "LIMITS",
    "MemoryPersistenceUnavailable",
    "TIERS",
    "backend_is_durable",
    "current_backend",
    "evidence",
    "end_session",
    "end_turn",
    "find",
    "forget_operator",
    "recall",
    "recall_all",
    "remember",
    "reset_for_testing",
    "set_backend",
    "stats",
]
