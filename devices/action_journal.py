# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The operative action journal: a seam, a read cache, and an honest refusal (F-52).

Everything the operative surface did was remembered in process memory, so a
restart took the platform's view of what it had been asked to do with it. This
module is the seam that fixes it, modelled on ``ai/gateway/audit.py`` (the AI
call audit) because that module already had to answer the same three questions:

1. **Is anything durable actually installed?** ``durable_sink_installed()`` and
   ``journal_health()`` answer from *observed writes*, not from configuration.
   A configured writer that has acknowledged nothing is ``unknown`` — never
   healthy.
2. **What happens if it is not?** ``record()`` returns the entry it wrote and
   raises :class:`ActionJournalUnavailable` when a record was *required* to be
   durable and was not acknowledged. Callers that change something physical
   refuse rather than act unrecorded (DEV-015's spirit: an action without a
   record and an accountable operator is not an action this platform performs).
3. **What survives?** The ring buffer stays as a **read cache** for diagnosis
   and is labelled ``in_memory_ring_buffer``; it is never presented as evidence.
   The durable rows live in ``persistence/operative_action_store.py``.

Restart reconciliation lives here too (``reconcile_after_restart``): an action
that was in flight when the process stopped is written back as ``unknown`` with
the reason naming the restart. That is the only honest terminal state — the
command may have been delivered, may never have arrived, and may have arrived
without any reading to prove it (DEV-009).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any

from infrastructure.logging import get_logger

logger = get_logger(__name__)

#: How many entries the in-process read cache keeps. Sized like the AI audit
#: ring: enough for an operator's session, never mistaken for the journal.
_RING_LIMIT = 2_000

#: States that mean "this action was still moving when we lost sight of it".
_IN_FLIGHT_STATES = frozenset({"sent", "acknowledged", "executing"})

_RECORDS: list[dict[str, Any]] = []
_SINK: Callable[[Mapping[str, Any]], Any] | None = None
_STORE: Any = None
_LOCK = threading.Lock()
_WRITE_ATTEMPTS = 0
_WRITE_ACKNOWLEDGEMENTS = 0
_WRITE_FAILURES = 0
_LAST_WRITE_ACKNOWLEDGED: bool | None = None
_LAST_WRITE_AT: str | None = None
_LAST_FAILURE: str | None = None


class ActionJournalUnavailable(RuntimeError):
    """A record that had to be durable—and was not—so the action must not run."""


def set_durable_sink(sink: Callable[[Mapping[str, Any]], Any] | None, *, store: Any = None) -> None:
    """Install the durable writer for action events.

    ``store`` is kept alongside the sink so restart reconciliation can read the
    journal back rather than the sink having to expose a reader too. One writer,
    one reader, one place that decides what a durable record is.
    """
    global _SINK, _STORE, _WRITE_ATTEMPTS, _WRITE_ACKNOWLEDGEMENTS, _WRITE_FAILURES
    global _LAST_WRITE_ACKNOWLEDGED, _LAST_WRITE_AT, _LAST_FAILURE
    with _LOCK:
        _SINK = sink
        _STORE = store
        _WRITE_ATTEMPTS = 0
        _WRITE_ACKNOWLEDGEMENTS = 0
        _WRITE_FAILURES = 0
        _LAST_WRITE_ACKNOWLEDGED = None
        _LAST_WRITE_AT = None
        _LAST_FAILURE = None


def durable_sink_installed() -> bool:
    """Whether records are actually leaving the process."""
    return _SINK is not None


def durable_store() -> Any:
    """The store backing the sink, when one was installed (else ``None``)."""
    return _STORE


def journal_health() -> dict[str, Any]:
    """Observed journal health — configuration is not durability.

    ``state`` is ``unknown`` until a write has been attempted, and
    ``unhealthy`` after a failure or an unacknowledged write. ``process_sequence``
    is this process's write count: it is explicitly local and must not be
    mistaken for the durable sequence in the store.
    """
    with _LOCK:
        if _SINK is None:
            state = "not_configured"
        elif _LAST_WRITE_ACKNOWLEDGED is None:
            state = "unknown"
        else:
            state = "healthy" if _LAST_WRITE_ACKNOWLEDGED else "unhealthy"
        return {
            "configured": _SINK is not None,
            "state": state,
            "last_write_acknowledged": _LAST_WRITE_ACKNOWLEDGED,
            "write_attempts": _WRITE_ATTEMPTS,
            "write_acknowledgements": _WRITE_ACKNOWLEDGEMENTS,
            "write_failures": _WRITE_FAILURES,
            "last_write_at": _LAST_WRITE_AT,
            "last_failure": _LAST_FAILURE,
            "process_sequence": _WRITE_ATTEMPTS,
            "retained_records": len(_RECORDS),
            "retention_limit": _RING_LIMIT,
        }


def recent(limit: int | None = None) -> list[dict[str, Any]]:
    """The read cache, newest last. Never a compliance store — see the docstring."""
    with _LOCK:
        entries = list(_RECORDS)
    return entries[-limit:] if limit is not None else entries


def _acknowledged(result: Any) -> bool:
    """A durable write is acknowledged only by literal ``True``.

    Anything else — ``None`` from a best-effort writer, an int, a truthy object —
    is not an acknowledgement, which is the same rule ``ai/gateway/audit.py``
    applies to its own sink.
    """
    return result is True


def record(
    entry: Mapping[str, Any],
    *,
    action_id: str,
    state: str,
    reason: str = "",
    require_durable: bool = True,
) -> dict[str, Any]:
    """Journal one action event; raise if a required durable record was not acknowledged."""
    global _WRITE_ATTEMPTS, _WRITE_ACKNOWLEDGEMENTS, _WRITE_FAILURES
    global _LAST_WRITE_ACKNOWLEDGED, _LAST_WRITE_AT, _LAST_FAILURE

    recorded_at = datetime.now(UTC).isoformat()
    event: dict[str, Any] = {
        "action_id": action_id,
        "state": state,
        "reason": reason,
        "at": recorded_at,
        "storage": "in_memory_ring_buffer",
        "durability": "required" if require_durable else "best_effort",
        "record": dict(entry),
    }

    with _LOCK:
        _RECORDS.append(event)
        del _RECORDS[:-_RING_LIMIT]
        sink = _SINK

    if sink is None:
        if require_durable:
            event["durability"] = "refused_not_durable"
            with _LOCK:
                _LAST_FAILURE = "no durable journal is installed"
                _LAST_WRITE_ACKNOWLEDGED = False
            raise ActionJournalUnavailable("no durable action journal is installed, so this action cannot be recorded")
        event["durability"] = "best_effort_unavailable"
        with _LOCK:
            _LAST_FAILURE = "no durable journal is installed"
        return event

    with _LOCK:
        _WRITE_ATTEMPTS += 1
    try:
        acknowledged = _acknowledged(sink(event))
    except Exception as exc:  # the writer decides nothing; the record still must not vanish
        acknowledged = False
        with _LOCK:
            _WRITE_FAILURES += 1
            _LAST_FAILURE = f"{type(exc).__name__}: {exc}"
        logger.exception("action journal: durable write raised")

    with _LOCK:
        _LAST_WRITE_AT = recorded_at
        _LAST_WRITE_ACKNOWLEDGED = acknowledged
        if acknowledged:
            _WRITE_ACKNOWLEDGEMENTS += 1
        else:
            _LAST_FAILURE = _LAST_FAILURE or "the durable writer did not acknowledge the record"

    if acknowledged:
        event["durability"] = "acknowledged_durable"
        return event

    if require_durable:
        event["durability"] = "refused_not_durable"
        raise ActionJournalUnavailable(
            "the action journal did not acknowledge this record, so the action was not performed"
        )
    event["durability"] = "best_effort_unavailable"
    return event


def reconcile_after_restart(*, now: str | None = None) -> list[dict[str, Any]]:
    """Write back every action that was in flight when the process stopped.

    Returns the events it appended (empty when there is no store, or nothing was
    in flight). Each one is ``unknown``: the command may have been delivered,
    may never have arrived, and may have arrived with no reading to prove it.
    A restart is not evidence of completion, and it is not evidence of failure.
    """
    store = _STORE
    if store is None:
        return []

    from devices.dispatch import ActionState  # local import: dispatch imports this module

    stamp = now or datetime.now(UTC).isoformat()
    reconciled: list[dict[str, Any]] = []
    try:
        latest = store.latest()
    except Exception as exc:
        logger.warning("action journal: restart reconciliation could not read the journal: %s", exc)
        return []

    for item in latest:
        if item.get("state") not in _IN_FLIGHT_STATES:
            continue
        record_payload = dict(item.get("record") or {})
        record_payload["state"] = ActionState.UNKNOWN.value
        reason = (
            f"the process restarted while this action was in flight (last recorded state "
            f"{item.get('state')!r} at {item.get('recorded_at')}); its physical outcome is unmeasured"
        )
        try:
            event = record(
                record_payload,
                action_id=str(item.get("action_id") or ""),
                state=ActionState.UNKNOWN.value,
                reason=reason,
                require_durable=True,
            )
        except ActionJournalUnavailable as exc:
            logger.error("action journal: reconciliation could not be recorded: %s", exc)
            continue
        reconciled.append(event)
        logger.warning(
            "action journal: action %s was in flight across a restart — recorded as unknown",
            item.get("action_id"),
        )
    if reconciled:
        logger.warning(
            "action journal: %d action(s) recorded as unknown outcome after a restart (at %s)",
            len(reconciled),
            stamp,
        )
    return reconciled


def build_db_sink(store: Any) -> Callable[[Mapping[str, Any]], Any]:
    """Adapt a durable store to the sink protocol, acknowledging by row identity.

    The sink returns literal ``True`` only when the store committed a row and
    reported its sequence number. That is what ``record()`` treats as an
    acknowledgement, so "durable" means a row exists, not that a function ran.
    """
    from persistence.operative_action_store import OperativeActionStorageUnavailable

    def _sink(event: Mapping[str, Any]) -> bool:
        try:
            seq = store.append(
                action_id=str(event.get("action_id") or ""),
                state=str(event.get("state") or ""),
                payload=dict(event.get("record") or {}),
                reason=str(event.get("reason") or ""),
                durability=str(event.get("durability") or "required"),
            )
        except OperativeActionStorageUnavailable as exc:
            logger.error("action journal: durable store refused the write: %s", exc)
            return False
        return seq > 0

    return _sink


def verify_durable_store() -> None:
    """Health-check the installed durable store; raise if it cannot take a write.

    ``install_durable_store`` does not open the file (it installs a sink), so a
    path on a read-only filesystem "installs" cleanly and fails only at the
    first action. Callers that track installation call this before treating the
    journal as installed. Raises :class:`ActionJournalUnavailable` when no store
    is installed, and the store's own unavailable error when it is unwritable.
    """
    store = _STORE
    if store is None or _SINK is None:
        raise ActionJournalUnavailable("no durable action journal is installed")
    check = getattr(store, "check_writable", None)
    if callable(check):
        check()


def install_durable_store(store: Any = None) -> dict[str, Any]:
    """Install the journal's durable store (and its sink) and report what happened.

    Called once at startup. Returns the health snapshot *after* installation, and
    a ``reconciled`` list from the restart reconciliation when one ran, so the
    caller can log the outcome instead of assuming it.
    """
    from persistence.operative_action_store import (
        DurableOperativeActionStore,
        OperativeActionStorageUnavailable,
    )

    if store is None:
        store = DurableOperativeActionStore.from_env()
    set_durable_sink(build_db_sink(store), store=store)
    reconciled: list[dict[str, Any]] = []
    try:
        reconciled = reconcile_after_restart()
    except OperativeActionStorageUnavailable as exc:  # pragma: no cover - defensive
        logger.warning("action journal: reconciliation skipped: %s", exc)
    health = journal_health()
    health["path"] = str(getattr(store, "path", "unknown"))
    health["reconciled"] = [e.get("action_id") for e in reconciled]
    return health
