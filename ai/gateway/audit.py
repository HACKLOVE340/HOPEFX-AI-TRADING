# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""One append-only record per model call.

Before the gateway there was no record at all: `api/brain.py` called a provider
inline and, on failure, raised 502. Nothing could answer "which model answered,
what did it cost, and which legs were tried first" -- and a failed call, the one
you most need a record of, left no trace whatsoever.

**The record never contains the prompt.** Prompts on this platform carry
position data, stop levels and, as the audit found in `changes` payloads,
occasionally credentials. The record holds a SHA-256 of the prompt so two calls
can be recognised as identical without the text being retained anywhere.
"""

from __future__ import annotations

import copy
import hashlib
import logging
import math
import os
from collections.abc import Callable
from datetime import UTC, datetime
from threading import Lock
from typing import Any, Literal
from core.request_correlation import correlation_id

logger = logging.getLogger(__name__)

#: Calls retained in memory for the fast read surface (`/ai-core/calls`). This
#: is a CACHE, not the record of account.
#:
#: This comment used to read "the durable sink is the config store via the
#: control plane". No code wrote there. So the trail was 500 rows in RAM that a
#: restart erased, while spec §6 promised an immutable audit trail and
#: exportable regulatory-grade logs -- a control documented accurately,
#: believed, and never wired. `_SINK` below is the sink that sentence claimed.
_LIMIT = 500

_RECORDS: list[dict[str, Any]] = []

#: Where a record goes to survive the process. Set by
#: `core.startup_factories.init_ai_audit_sink`; None means nothing durable is
#: installed, which `durable_sink_installed()` reports honestly rather than
#: letting the trail quietly become a ring buffer again.
_SINK: Callable[[dict[str, Any]], Any] | None = None
_STATUS_LOCK = Lock()
_WRITE_ATTEMPTS = 0
_WRITE_ACKNOWLEDGEMENTS = 0
_WRITE_FAILURES = 0
_LAST_WRITE_ACKNOWLEDGED: bool | None = None
_LAST_WRITE_AT: str | None = None
_LAST_FAILURE: str | None = None

# ── The alarm ────────────────────────────────────────────────────────────────
#
# `sink_health()` told a reader that the durable writer had stopped
# acknowledging. It told them only if they asked, and the dossier's remainder was
# exact: *nothing yet alarms on a sink that is installed and failing*. A field on
# a health page that nobody polls is the same shape as the audit trail this
# module already had — documented, accurate, and not running.
#
# So a sustained failure fires once per episode through every registered hook,
# at CRITICAL, and the state is reported beside the counters. It fires on the
# TRANSITION rather than on every failed write: an alarm that repeats with each
# request is an alarm people mute, and then it is dead in the second way.
#
# The write path never fails because of this. A hook that raises is caught and
# logged: an alarm that can break the audited call is worse than no alarm.
_ALARM_HOOKS: list[Callable[[dict[str, Any]], Any]] = []
_ALARMED = False
_ALARM_COUNT = 0
_CONSECUTIVE_FAILURES = 0
_ALARM_AFTER = max(1, int(os.getenv("AUDIT_ALARM_AFTER_FAILURES", "1")))


class AuditPersistenceUnavailable(RuntimeError):
    """A call that required an acknowledged durable audit could not be recorded."""


AuditImpact = Literal["high", "low"]


def set_durable_sink(sink: Callable[[dict[str, Any]], Any] | None) -> None:
    """Install the durable writer. One writer, so one hash chain."""
    global _SINK, _WRITE_ATTEMPTS, _WRITE_ACKNOWLEDGEMENTS, _WRITE_FAILURES
    global _LAST_WRITE_ACKNOWLEDGED, _LAST_WRITE_AT, _LAST_FAILURE
    global _ALARMED, _CONSECUTIVE_FAILURES
    _SINK = sink
    with _STATUS_LOCK:
        # A new writer starts a new episode: an alarm from the previous sink must
        # not survive as a claim about this one.
        _ALARMED = False
        _CONSECUTIVE_FAILURES = 0
        _WRITE_ATTEMPTS = 0
        _WRITE_ACKNOWLEDGEMENTS = 0
        _WRITE_FAILURES = 0
        _LAST_WRITE_ACKNOWLEDGED = None
        _LAST_WRITE_AT = None
        _LAST_FAILURE = None


def register_alarm(hook: Callable[[dict[str, Any]], Any]) -> None:
    """Register a hook fired once per failure episode. Idempotent per callable."""
    if hook not in _ALARM_HOOKS:
        _ALARM_HOOKS.append(hook)


def clear_alarms_for_testing() -> None:
    """Drop the hooks and the episode state, so a test cannot inherit an alarm."""
    global _ALARMED, _ALARM_COUNT, _CONSECUTIVE_FAILURES
    _ALARM_HOOKS.clear()
    with _STATUS_LOCK:
        _ALARMED = False
        _ALARM_COUNT = 0
        _CONSECUTIVE_FAILURES = 0


def alarm_state() -> dict[str, Any]:
    """Whether the durable writer is currently alarming, and why.

    ``alerting`` is a fact about the writer, not about configuration: it is true
    only after a write failed and stays true until one is acknowledged.
    """
    with _STATUS_LOCK:
        return {
            "alerting": _ALARMED,
            "consecutive_failures": _CONSECUTIVE_FAILURES,
            "alarm_after": _ALARM_AFTER,
            "alarms_fired": _ALARM_COUNT,
            "last_failure": _LAST_FAILURE,
            "hooks": len(_ALARM_HOOKS),
        }


def _fire_alarm(reason: str) -> None:
    """Fire once per episode. Caller holds no lock; called outside `_STATUS_LOCK`."""
    payload = {
        "state": "unhealthy",
        "reason": reason,
        "consecutive_failures": _CONSECUTIVE_FAILURES,
        "last_write_at": _LAST_WRITE_AT,
        "at": datetime.now(UTC).isoformat(),
    }
    logger.critical(
        "ai.gateway.audit: DURABLE AUDIT SINK IS FAILING — the trail is no longer being "
        "written. reason=%s consecutive_failures=%s. This is an alarm, not a warning: the "
        "regulatory trail the platform documents is not being recorded.",
        reason,
        _CONSECUTIVE_FAILURES,
    )
    for hook in list(_ALARM_HOOKS):
        try:
            hook(payload)
        except Exception:
            logger.exception("ai.gateway.audit: an audit alarm hook raised; the write path is unaffected")


def _note_failure(reason: str) -> None:
    """Count a failure and fire the alarm on the transition into failure."""
    global _ALARMED, _ALARM_COUNT, _CONSECUTIVE_FAILURES
    with _STATUS_LOCK:
        _CONSECUTIVE_FAILURES += 1
        should_fire = _CONSECUTIVE_FAILURES >= _ALARM_AFTER and not _ALARMED
        if should_fire:
            _ALARMED = True
            _ALARM_COUNT += 1
    if should_fire:
        _fire_alarm(reason)


def _note_success() -> None:
    """Acknowledged write: the episode is over, and the next failure is a new one."""
    global _ALARMED, _CONSECUTIVE_FAILURES
    with _STATUS_LOCK:
        _ALARMED = False
        _CONSECUTIVE_FAILURES = 0


def durable_sink_installed() -> bool:
    """Whether records are actually leaving the process.

    The health surface asks this. A deployment answering False is one whose
    audit trail does not survive a restart, and that is worth being able to see
    rather than infer.
    """
    return _SINK is not None


def _read_durable_head() -> tuple[int | None, str]:
    """The highest `sequence_number` committed to the audit log, or why not.

    Read from the store rather than counted here: this module's counters are
    process-local and reset on restart, which is exactly the confusion the
    dossier was about.
    """
    try:
        from sqlalchemy import func

        from database.connection import SessionLocal
        from database.models import AuditLogEntry

        with SessionLocal() as session:
            head = session.query(func.max(AuditLogEntry.sequence_number)).scalar()
        return (int(head) if head is not None else 0), ""
    except Exception as exc:  # reported, never raised from a health read
        return None, f"{type(exc).__name__}: {exc}"


def sink_health() -> dict[str, Any]:
    """Return observed sink health without equating configuration with durability.

    A configured callback is only a seam. It is healthy only after its most
    recent write returned literal ``True``; no writes means the state is
    unknown, and a legacy best-effort writer returning ``None`` is not an
    acknowledgement. Retention and process sequence are explicitly local and
    must not be mistaken for the compliance store's durable sequence.
    """
    durable_head = _read_durable_head()
    configured = _SINK is not None
    with _STATUS_LOCK:
        if not configured:
            state = "not_configured"
        elif _LAST_WRITE_ACKNOWLEDGED is None:
            state = "unknown"
        else:
            state = "healthy" if _LAST_WRITE_ACKNOWLEDGED else "unhealthy"
        return {
            "configured": configured,
            "state": state,
            "last_write_acknowledged": _LAST_WRITE_ACKNOWLEDGED,
            "write_attempts": _WRITE_ATTEMPTS,
            "write_acknowledgements": _WRITE_ACKNOWLEDGEMENTS,
            "write_failures": _WRITE_FAILURES,
            "last_write_at": _LAST_WRITE_AT,
            "last_failure": _LAST_FAILURE,
            "process_sequence": _WRITE_ATTEMPTS,
            # Beside the counters, because a reader who has to compare three
            # numbers to learn that the sink is failing will not.
            "alerting": _ALARMED,
            "consecutive_failures": _CONSECUTIVE_FAILURES,
            "retained_records": len(_RECORDS),
            "retention_limit": _LIMIT,
            # What the compliance store actually holds, as opposed to what this
            # process has attempted. `process_sequence` is a counter that resets
            # with the process; a reader that took it for the audit head would
            # believe the trail was short after a restart and that a missing
            # record had never been written. Reported as None, with the reason,
            # when it cannot be read -- an unreadable head is not a head of 0.
            "durable_head": durable_head[0],
            "durable_head_error": durable_head[1],
        }


def prompt_fingerprint(prompt: str) -> str:
    """A stable hash of the prompt. Never store or log the prompt itself."""
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()


def _safe_timings(value: Any) -> dict[str, Any]:
    """Keep only known path labels and finite, non-negative timing numbers."""
    if not isinstance(value, dict):
        return {}
    result: dict[str, Any] = {}
    path = value.get("execution_path")
    if isinstance(path, str) and path in {"buffered", "streaming", "buffered_fallback", "embedding", "cache"}:
        result["execution_path"] = path
    for name in (
        "provider_call_ms",
        "time_to_first_chunk_ms",
        "generation_after_first_chunk_ms",
        "output_tokens_per_second",
    ):
        number = value.get(name)
        if number is None:
            if name in value:
                result[name] = None
        elif isinstance(number, int | float) and not isinstance(number, bool):
            number = float(number)
            if math.isfinite(number) and number >= 0:
                result[name] = round(number, 3)
    return result


def record_call(
    *,
    operator: str,
    role: str,
    prompt: str,
    attempts: list[dict[str, Any]],
    served_by: str | None,
    model: str | None,
    latency_ms: float,
    cost_usd: float,
    tokens_in: int,
    tokens_out: int,
    timings: dict[str, Any] | None = None,
    require_durable: bool = False,
    impact: AuditImpact | None = None,
    sampling: dict[str, Any] | None = None,
    system_sha256: str | None = None,
    cache_read_tokens: int = 0,
    cache_creation_tokens: int = 0,
) -> dict[str, Any]:
    """Append one record and return it.

    `sampling` (`ai/gateway/sampling.py::report`) is what the request asked
    for, what the serving leg was sent and what it was not. The key is present
    only when the request set a sampling field, so an ordinary record is exactly
    what it was.

    `system_sha256` is the SHA-256 digest of the optional system prompt,
    present only when `system` is non-empty so calls with identical user
    prompts and different governing instructions stay distinguishable without
    retaining system text.

    `cache_read_tokens` and `cache_creation_tokens` are provider prompt-cache
    token counts additive to uncached `tokens_in` (matching `ModelResponse` and
    `ai.gateway.adapters.estimate_cost`), stored only when positive so uncached
    records keep their exact prior shape.

    `attempts` names every leg tried and why each failed, so a chain that
    silently degrades to its third vendor is visible rather than merely slower.
    """
    if impact == "high" and not require_durable:
        raise AuditPersistenceUnavailable("High-impact AI audit records require an acknowledged durable sink.")

    entry: dict[str, Any] = {
        "at": datetime.now(UTC).isoformat(),
        "correlation_id": correlation_id(),
        "operator": operator,
        "role": role,
        "prompt_sha256": prompt_fingerprint(prompt),
        "attempts": attempts,
        "served_by": served_by,
        "model": model,
        "latency_ms": round(latency_ms, 2),
        "cost_usd": round(cost_usd, 6),
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        # The ring is deliberately retained as a read cache, never presented as
        # a compliance store.  ``durability`` is updated after the sink result
        # is known; a record that remains in the ring is therefore still useful
        # for diagnosis without being misrepresented as durable evidence.
        "storage": "in_memory_ring_buffer",
        "durability": "required"
        if require_durable
        else ("best_effort_low_impact" if impact == "low" else "legacy_best_effort"),
    }
    safe_timings = _safe_timings(timings)
    if safe_timings:
        entry["timings"] = safe_timings
    if sampling:
        entry["sampling"] = copy.deepcopy(dict(sampling))
    if system_sha256:
        entry["system_sha256"] = system_sha256
    read_tokens = max(0, int(cache_read_tokens or 0))
    creation_tokens = max(0, int(cache_creation_tokens or 0))
    if read_tokens > 0:
        entry["cache_read_tokens"] = read_tokens
    if creation_tokens > 0:
        entry["cache_creation_tokens"] = creation_tokens
    _RECORDS.append(entry)
    del _RECORDS[:-_LIMIT]
    persisted = _write_durable(entry)
    if require_durable and not persisted:
        entry["durability"] = "refused_not_durable"
        raise AuditPersistenceUnavailable("AI call audit was not durably acknowledged.")
    if persisted:
        entry["durability"] = "acknowledged_durable"
    elif impact == "low":
        entry["durability"] = "best_effort_unavailable"
    if served_by is None:
        logger.warning(
            "ai.gateway: no leg served correlation_id=%s role=%s operator=%s attempts=%s",
            entry["correlation_id"],
            role,
            operator,
            [a.get("reason") for a in attempts],
        )
    return entry


def record_high_impact_call(**kwargs: Any) -> dict[str, Any]:
    """Record a high-impact call only after a durable sink acknowledges it.

    This named entry point keeps callers from accidentally opting a tool,
    trading, or other consequential operation into the in-memory fallback.
    """
    kwargs["require_durable"] = True
    kwargs["impact"] = "high"
    return record_call(**kwargs)


def record_low_impact_call(**kwargs: Any) -> dict[str, Any]:
    """Record an explicitly low-impact operation using best effort semantics."""
    kwargs["require_durable"] = False
    kwargs["impact"] = "low"
    return record_call(**kwargs)


def _write_durable(entry: dict[str, Any]) -> bool:
    """Persist `entry`, or say loudly that it could not be persisted.

    Two rules, and they pull in opposite directions:

    **An audit failure must not fail the trade.** A database outage must not
    take down the model call that was about to answer a risk question. So the
    write is best-effort and the exception is caught.

    **A swallowed failure is worse than no audit at all**, because the
    documentation still promises a regulatory-grade trail and nobody knows it
    stopped. So it is caught at ERROR with the record's identity, never at
    DEBUG, and never bare. `hopefx-dead-controls` exists for exactly the
    variant of this that logs at DEBUG and moves on.
    """
    global _WRITE_ATTEMPTS, _WRITE_ACKNOWLEDGEMENTS, _WRITE_FAILURES
    global _LAST_WRITE_ACKNOWLEDGED, _LAST_WRITE_AT, _LAST_FAILURE
    sink = _SINK
    now = datetime.now(UTC).isoformat()
    with _STATUS_LOCK:
        _WRITE_ATTEMPTS += 1
        _LAST_WRITE_AT = now
    if sink is None:
        with _STATUS_LOCK:
            _WRITE_FAILURES += 1
            _LAST_WRITE_ACKNOWLEDGED = False
            _LAST_FAILURE = "sink_not_configured"
        _note_failure("sink_not_configured")
        return False
    try:
        acknowledged = sink(entry)
        if acknowledged is not True:
            with _STATUS_LOCK:
                _WRITE_FAILURES += 1
                _LAST_WRITE_ACKNOWLEDGED = False
                _LAST_FAILURE = "not_acknowledged"
            _note_failure("not_acknowledged")
            logger.error(
                "ai.gateway.audit: DURABLE WRITE NOT ACKNOWLEDGED -- this call is not confirmed in the "
                "permanent record. correlation_id=%s operator=%s role=%s model=%s at=%s",
                entry.get("correlation_id"),
                entry.get("operator"),
                entry.get("role"),
                entry.get("model"),
                entry.get("at"),
            )
            return False
        with _STATUS_LOCK:
            _WRITE_ACKNOWLEDGEMENTS += 1
            _LAST_WRITE_ACKNOWLEDGED = True
            _LAST_FAILURE = None
        _note_success()
        return True
    except Exception:
        # A copy of what was lost, minus nothing that was ever secret: the
        # entry holds a fingerprint, not a prompt.
        logger.exception(
            "ai.gateway.audit: DURABLE WRITE FAILED -- this call is not in the "
            "permanent record. correlation_id=%s operator=%s role=%s model=%s cost_usd=%s at=%s",
            entry.get("correlation_id"),
            entry.get("operator"),
            entry.get("role"),
            entry.get("model"),
            entry.get("cost_usd"),
            entry.get("at"),
        )
        with _STATUS_LOCK:
            _WRITE_FAILURES += 1
            _LAST_WRITE_ACKNOWLEDGED = False
            _LAST_FAILURE = "sink_error"
        _note_failure("sink_error")
        return False


def records() -> list[dict[str, Any]]:
    """The retained records, newest last."""
    return list(_RECORDS)


def reset_for_testing() -> None:
    """Clear the ring AND the sink.

    Clearing only the ring left one test's fake sink installed for the next,
    which is how a test suite starts asserting against another test's writes.
    """
    _RECORDS.clear()
    set_durable_sink(None)


__all__ = [
    "durable_sink_installed",
    "AuditPersistenceUnavailable",
    "AuditImpact",
    "prompt_fingerprint",
    "record_call",
    "record_high_impact_call",
    "record_low_impact_call",
    "records",
    "reset_for_testing",
    "set_durable_sink",
    "sink_health",
    "alarm_state",
    "register_alarm",
    "clear_alarms_for_testing",
]
