# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
api/superadmin/alerting.py
===========================
Alerting management sub-router: alert rules, Prometheus integration,
silence windows, and alert history.

Routes
------
GET   /superadmin/alerting/rules                         — list alert rules
POST  /superadmin/alerting/rules                         — create rule
PATCH /superadmin/alerting/rules/{rule_id}               — update rule
DELETE /superadmin/alerting/rules/{rule_id}              — delete rule
POST  /superadmin/alerting/rules/{rule_id}/silence       — silence rule
POST  /superadmin/alerting/rules/{rule_id}/test          — test-fire rule
GET   /superadmin/alerting/history                       — alert fire history
GET   /superadmin/alerting/fired                         — the same history (alias)
GET   /superadmin/alerting/fired/{event_id}               — one incident, with its rule
POST  /superadmin/alerting/fired/{event_id}/acknowledge   — record who has seen it
DEL   /superadmin/alerting/fired/{event_id}/acknowledge   — take that back
GET   /superadmin/alerting/rules/{rule_id}/incidents     — that rule's fired incidents
GET   /superadmin/alerting/channels                      — notification channels

WP-12: the drill-down the fired list was missing. `/alerting/fired` returns whole
entries but nothing to fetch *one* with, so an operator reading a fired alert had
nowhere to go — F-41's finding on `/observability` in a second place. Every entry
already carried an `event_id`; what was missing was the read path.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from api.auth import TokenPayload
from ._shared import _require_superadmin, _utcnow, _log_superadmin_action

logger = logging.getLogger(__name__)
router = APIRouter()

_RULES_KEY = "superadmin:alerting:rules"
_HISTORY_KEY = "superadmin:alerting:history"


def _load_alert_rules() -> list[dict]:
    try:
        from cache.redis_client import get_sync_redis_client

        rc = get_sync_redis_client()
        if rc:
            raw = rc.get(_RULES_KEY)
            if raw:
                return json.loads(raw)
    except Exception:  # nosec B110  # noqa: S110
        pass
    # Bootstrap with sensible defaults
    return [
        {
            "rule_id": "ar_kill_switch",
            "name": "Kill Switch Activated",
            "condition": "kill_switch.active == true",
            "severity": "critical",
            "enabled": True,
            "channels": ["telegram", "email"],
            "last_fired": None,
            "fire_count": 0,
            "created_at": _utcnow().isoformat(),
        },
        {
            "rule_id": "ar_drawdown_10",
            "name": "Portfolio Drawdown > 10%",
            "condition": "drawdown_pct > 0.10",
            "severity": "critical",
            "enabled": True,
            "channels": ["telegram", "email"],
            "last_fired": None,
            "fire_count": 0,
            "created_at": _utcnow().isoformat(),
        },
        {
            "rule_id": "ar_error_rate",
            "name": "API Error Rate > 5%",
            "condition": "error_rate_pct > 5",
            "severity": "warning",
            "enabled": True,
            "channels": ["email"],
            "last_fired": None,
            "fire_count": 0,
            "created_at": _utcnow().isoformat(),
        },
        {
            "rule_id": "ar_redis_down",
            "name": "Redis Unavailable",
            "condition": "redis.status != ok",
            "severity": "critical",
            "enabled": True,
            "channels": ["telegram", "email", "pagerduty"],
            "last_fired": None,
            "fire_count": 0,
            "created_at": _utcnow().isoformat(),
        },
        {
            "rule_id": "ar_ml_drift",
            "name": "ML Model Drift > 0.3",
            "condition": "ml.drift_score > 0.3",
            "severity": "warning",
            "enabled": True,
            "channels": ["email"],
            "last_fired": None,
            "fire_count": 0,
            "created_at": _utcnow().isoformat(),
        },
    ]


def _save_alert_rules(rules: list[dict]) -> None:
    try:
        from cache.redis_client import get_sync_redis_client

        rc = get_sync_redis_client()
        if rc:
            rc.set(_RULES_KEY, json.dumps(rules), ex=86400 * 90)
    except Exception:  # nosec B110  # noqa: S110
        pass


def _append_alert_history(rule_id: str, rule_name: str, severity: str, detail: str) -> bool:
    """Record one fired alert. Returns whether it was actually recorded.

    It used to return nothing and swallow every failure in a bare `pass`, so a
    call that wrote nothing was indistinguishable from one that wrote the
    incident — the operator's "send test alert" reported success either way, and
    the `fire_count` it incremented had no incident behind it. The return value
    is what lets the caller say which happened. A substitute client counts as
    not recorded: the incident would live and die inside this process.
    """
    try:
        from cache.redis_client import get_sync_redis_client, is_redis_substitute

        rc = get_sync_redis_client()
        if not rc:
            logger.warning("Alert history write skipped: no Redis client")
            return False
        if is_redis_substitute(rc):
            logger.warning(
                "Alert history write skipped: Redis is the in-process substitute, "
                "so the incident would not outlive this process"
            )
            return False
        raw = rc.get(_HISTORY_KEY)
        history = json.loads(raw) if raw else []
        history.insert(
            0,
            {
                "event_id": str(uuid.uuid4()),
                "rule_id": rule_id,
                "rule_name": rule_name,
                "severity": severity,
                "detail": detail,
                "fired_at": _utcnow().isoformat(),
            },
        )
        rc.set(_HISTORY_KEY, json.dumps(history[:500]), ex=86400 * 30)
        return True
    except Exception as exc:  # noqa: BLE001 — reported, not swallowed
        logger.warning("Alert history write failed: %s", exc)
        return False
    return False


def _read_alert_history() -> tuple[list[dict], str | None]:
    """The fired-alert history, and whether it could actually be read.

    Returns `(entries, unavailable_reason)`. The reason matters: the list endpoint
    used to swallow every Redis failure and answer `{"history": [], "total": 0}`,
    which reports an unreadable store as "no alerts have ever fired" — an
    unmeasured value presented as a measured zero. Callers now get the same keys
    as before plus `availability`, so nothing that reads `history`/`fired`/`total`
    breaks, and a caller that cares can tell the two apart.
    """
    try:
        from cache.redis_client import get_sync_redis_client, is_redis_substitute

        rc = get_sync_redis_client()
        if rc is None:
            # `None` has two causes, and they read differently to an operator: no
            # Redis was configured at all, or one was configured and could not be
            # reached. Outside development the second case now arrives here rather
            # than as an empty store (F-50 — the substitute is refused there), so
            # the two must not be reported as the same thing.
            if (os.getenv("REDIS_URL", "") or "").strip():
                return [], "redis_unreachable"
            return [], "redis_not_configured"
        if is_redis_substitute(rc):
            # Measured against a dead server (REDIS_URL pointed at a closed
            # port): without this check the answer was `availability: measured`,
            # `total: 0` — "no alert has ever fired" — read out of an empty
            # in-process substitute. The alert store is not this object, so the
            # honest answer is that the history is unreadable, not empty.
            logger.warning(
                "Alert history read would use the in-process fakeredis substitute — "
                "the alert store is not connected"
            )
            return [], "redis_substitute_not_connected"
        raw = rc.get(_HISTORY_KEY)
    except Exception as exc:  # noqa: BLE001 — reported, not swallowed
        logger.warning("Alert history unreadable: %s", exc)
        return [], "history_store_unreadable"
    if not raw:
        return [], None
    try:
        entries = json.loads(raw)
    except (TypeError, ValueError) as exc:
        # Corrupt JSON is not an empty history.
        logger.warning("Alert history is not valid JSON: %s", exc)
        return [], "history_corrupt"
    if not isinstance(entries, list):
        return [], "history_not_a_list"
    return [e for e in entries if isinstance(e, dict)], None


def _incident_id(entry: dict) -> str:
    """The entry's own id, or a stable one derived from its content.

    `_append_alert_history` has always written `event_id`, so the fallback is for
    entries written by some other path. It is derived, never invented: the same
    entry always yields the same id, and `id_origin` says which of the two a
    caller is looking at rather than presenting both as equally durable.
    """
    stored = str(entry.get("event_id") or "").strip()
    if stored:
        return stored
    digest = hashlib.sha256(
        "|".join(
            str(entry.get(key, ""))
            for key in ("rule_id", "rule_name", "severity", "detail", "fired_at")
        ).encode("utf-8")
    ).hexdigest()[:32]
    return f"derived-{digest}"


def _id_origin(entry: dict) -> str:
    return "stored" if str(entry.get("event_id") or "").strip() else "derived_from_content"


def _find_incident(entries: list[dict], incident_id: str) -> dict | None:
    for entry in entries:
        if _incident_id(entry) == incident_id:
            return entry
    return None


@router.get("/alerting/rules")
async def get_alert_rules(
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    rules = _load_alert_rules()
    return {"rules": rules, "total": len(rules)}


@router.post("/alerting/rules")
async def create_alert_rule(
    body: dict,
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    rule_id = f"ar_{uuid.uuid4().hex[:8]}"
    rule: dict[str, Any] = {
        "rule_id": rule_id,
        "name": body.get("name", "New Alert"),
        "condition": body.get("condition", ""),
        "severity": body.get("severity", "warning"),
        "enabled": bool(body.get("enabled", True)),
        "channels": body.get("channels", ["email"]),
        "last_fired": None,
        "fire_count": 0,
        "created_at": _utcnow().isoformat(),
        "created_by": user.sub,
    }
    rules = _load_alert_rules()
    rules.append(rule)
    _save_alert_rules(rules)
    _log_superadmin_action(user, "alert_rule_create", {"rule_id": rule_id})
    return {"ok": True, "rule": rule}


@router.patch("/alerting/rules/{rule_id}")
async def update_alert_rule(
    rule_id: str,
    body: dict,
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    rules = _load_alert_rules()
    for r in rules:
        if r["rule_id"] == rule_id:
            for k, v in body.items():
                if k not in ("rule_id", "created_at", "fire_count"):
                    r[k] = v
            r["updated_at"] = _utcnow().isoformat()
            _save_alert_rules(rules)
            _log_superadmin_action(user, "alert_rule_update", {"rule_id": rule_id})
            return {"ok": True, "rule": r}
    raise HTTPException(status_code=404, detail="Alert rule not found")


@router.delete("/alerting/rules/{rule_id}")
async def delete_alert_rule(
    rule_id: str,
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    rules = _load_alert_rules()
    before = len(rules)
    rules = [r for r in rules if r["rule_id"] != rule_id]
    if len(rules) == before:
        raise HTTPException(status_code=404, detail="Alert rule not found")
    _save_alert_rules(rules)
    _log_superadmin_action(user, "alert_rule_delete", {"rule_id": rule_id})
    return {"ok": True}


@router.post("/alerting/rules/{rule_id}/silence")
async def silence_alert_rule(
    rule_id: str,
    body: dict,
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    duration_minutes = int(body.get("duration_minutes", 60))
    rules = _load_alert_rules()
    for r in rules:
        if r["rule_id"] == rule_id:
            from datetime import timedelta

            r["silenced_until"] = (_utcnow() + timedelta(minutes=duration_minutes)).isoformat()
            r["silenced_by"] = user.sub
            _save_alert_rules(rules)
            _log_superadmin_action(user, "alert_rule_silence", {"rule_id": rule_id, "minutes": duration_minutes})
            return {"ok": True, "silenced_until": r["silenced_until"]}
    raise HTTPException(status_code=404, detail="Alert rule not found")


@router.post("/alerting/rules/{rule_id}/test")
async def test_alert_rule(
    rule_id: str,
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    rules = _load_alert_rules()
    rule = next((r for r in rules if r["rule_id"] == rule_id), None)
    if not rule:
        raise HTTPException(status_code=404, detail="Alert rule not found")

    # Fire test notification
    sent_channels: list[str] = []
    try:
        from notifications import get_alert_engine

        engine = get_alert_engine()
        if engine:
            delivered = await engine.send_alert(
                rule["severity"],
                f"[TEST] {rule['name']}: {rule['condition']}",
            )
            # Report what actually happened. This used to echo the rule's
            # configured channel list unconditionally, so the operator's "send
            # test alert" button reported delivery on channels the alert never
            # reached (F159) — the exact failure a test alert exists to detect.
            sent_channels = list(rule.get("channels", [])) if delivered else []
    except Exception as exc:
        logger.warning("Test alert send: %s", exc)

    # Update fire count
    rule["fire_count"] = rule.get("fire_count", 0) + 1
    rule["last_fired"] = _utcnow().isoformat()
    _save_alert_rules(rules)
    history_recorded = _append_alert_history(
        rule_id, rule["name"], rule["severity"], "Test fire by superadmin"
    )
    _log_superadmin_action(user, "alert_rule_test", {"rule_id": rule_id})
    return {
        "ok": True,
        "sent_channels": sent_channels,
        # `fire_count` was incremented either way; this says whether the incident
        # that count refers to actually exists somewhere retrievable.
        "history_recorded": history_recorded,
        "history_note": None
        if history_recorded
        else (
            "the incident could not be recorded — the alert store is not connected, so "
            "/alerting/fired will not show this firing"
        ),
    }


@router.get("/alerting/history")
@router.get("/alerting/fired")  # alias used by frontend AlertingSection
async def get_alert_history(
    severity: str | None = Query(None, pattern="^(critical|warning|info)$"),
    rule_id: str | None = Query(None),
    limit: int = Query(100, ge=1, le=500),
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    """Fired alerts, newest first, with the scope that produced this page.

    Filters are additive — the default call returns what it always did — and the
    response says what it applied, so a caller that drills into one incident can
    come back to the same view rather than to an unfiltered list.

    `total` counts the rows in the response, not the rows in the store: the
    research's rule for filterable tables is that the number the operator sees
    equals the number the server filtered, and a total that ignored the filter
    would be the `138`-against-`3` defect this repository has already fixed twice
    (WP-04). `total_unfiltered` is what the store holds.
    """
    entries, unavailable = _read_alert_history()

    filtered = entries
    if severity:
        filtered = [e for e in filtered if e.get("severity") == severity]
    if rule_id:
        filtered = [e for e in filtered if e.get("rule_id") == rule_id]

    # A copy per row, carrying both the id and where it came from. The earlier
    # draft did `entry.setdefault("event_id", ...)` and then labelled the entry:
    # writing the id first made `_id_origin` read back the value it had just
    # stored, so a derived id was labelled `stored`. Copies also keep the
    # caller's rows untouched.
    page = [
        {**entry, "event_id": _incident_id(entry), "id_origin": _id_origin(entry)}
        for entry in filtered[:limit]
    ]

    return {
        # Keys the existing frontend reads, unchanged.
        "history": page,
        "fired": page,
        "total": len(page),
        # `None`, not 0, when the store could not be read: the number of alerts the
        # store holds is unmeasured in that case, and 0 would be a measurement
        # nobody made. `total` stays a row count — it counts what was returned.
        "total_unfiltered": None if unavailable else len(entries),
        "scope": {"severity": severity, "rule_id": rule_id, "limit": limit},
        "availability": "unavailable" if unavailable else "measured",
        "measurement_status": "unmeasured" if unavailable else "measured",
        "unavailable_reason": unavailable,
    }


def _incident_payload(entry: dict, rules: list[dict], scope: dict) -> dict:
    """One fired alert, its rule, and what the platform does not record about it.

    Factored out of the GET route so the acknowledge routes answer the same shape
    the page already renders — a second hand-built payload is how the record read
    back differently from the list it came from (X18).
    """
    incident_rule_id = str(entry.get("rule_id") or "")
    rule = next((r for r in rules if r.get("rule_id") == incident_rule_id), None)
    return {
        "incident_id": _incident_id(entry),
        "id_origin": _id_origin(entry),
        "incident": entry,
        "rule": rule,
        "rule_state": "found" if rule else ("not_found" if incident_rule_id else "not_recorded"),
        "rule_id": incident_rule_id or None,
        "rule_fire_count": (rule or {}).get("fire_count"),
        "rule_last_fired": (rule or {}).get("last_fired"),
        # What this platform does not record about a fired alert. Named rather
        # than omitted, so a reader can tell "not recorded" from "empty".
        "trace": {
            "trace_id": entry.get("trace_id"),
            "correlation_id": entry.get("correlation_id"),
            "reason": None
            if (entry.get("trace_id") or entry.get("correlation_id"))
            else (
                "the alert writer records no trace or correlation id "
                "(api/superadmin/alerting.py::_append_alert_history), so an incident cannot be "
                "joined to /api/observability/traces from here"
            ),
        },
        "unstated": [
            field
            for field, present in (
                ("trace_id", bool(entry.get("trace_id"))),
                ("correlation_id", bool(entry.get("correlation_id"))),
                ("measured_value", bool(entry.get("measured_value"))),
                ("threshold", bool(entry.get("threshold"))),
                ("acknowledged_by", bool(entry.get("acknowledged_by"))),
                ("resolved_at", bool(entry.get("resolved_at"))),
            )
            if not present
        ],
        "scope": scope,
    }


def _write_alert_history_entry(incident_id: str, patch: dict) -> tuple[dict | None, str | None]:
    """Patch one entry of the alert history. Returns `(entry, failure_reason)`.

    The history lives under a single key, so this is a read-modify-write — and a
    plain one would erase any alert that fired between the read and the write,
    i.e. a control that silently deletes incidents. It is therefore done with
    WATCH/MULTI: if the key moves under us the transaction aborts and the whole
    read is retried. After the bounded retries the answer is a named failure, not
    a silent success.

    The substitute client counts as unreadable *and* unwritable here, exactly as
    it does on the read path: an acknowledgement written into an in-process
    fakeredis would be reported to the operator and lost with the process.
    """
    try:
        from cache.redis_client import get_sync_redis_client, is_redis_substitute

        rc = get_sync_redis_client()
    except Exception as exc:  # noqa: BLE001 — reported, not swallowed
        logger.warning("Alert history write unavailable: %s", exc)
        return None, "history_store_unreadable"

    if rc is None:
        if (os.getenv("REDIS_URL", "") or "").strip():
            return None, "redis_unreachable"
        return None, "redis_not_configured"
    if is_redis_substitute(rc):
        logger.warning(
            "Refusing to acknowledge an incident through the in-process fakeredis "
            "substitute — the acknowledgement would not outlive this process"
        )
        return None, "redis_substitute_not_connected"

    try:
        from redis.exceptions import WatchError
    except Exception:  # pragma: no cover - redis is a hard dependency of this path
        return None, "history_store_unreadable"

    for _attempt in range(5):
        try:
            with rc.pipeline() as pipe:
                pipe.watch(_HISTORY_KEY)
                raw = pipe.get(_HISTORY_KEY)
                if not raw:
                    pipe.unwatch()
                    return None, "unknown_incident"
                try:
                    history = json.loads(raw)
                except (TypeError, ValueError):
                    pipe.unwatch()
                    return None, "history_corrupt"
                if not isinstance(history, list):
                    pipe.unwatch()
                    return None, "history_not_a_list"

                updated: dict | None = None
                for entry in history:
                    if isinstance(entry, dict) and _incident_id(entry) == incident_id:
                        # An entry whose id was derived from its content gets the id
                        # written down, so the acknowledgement is attached to a
                        # durable key rather than to a hash of the fields it may
                        # then change.
                        entry["event_id"] = incident_id
                        entry.update(patch)
                        updated = entry
                        break
                if updated is None:
                    pipe.unwatch()
                    return None, "unknown_incident"

                pipe.multi()
                pipe.set(_HISTORY_KEY, json.dumps(history[:500]), ex=86400 * 30)
                pipe.execute()
                return updated, None
        except WatchError:
            # Another writer (a rule test-fire, another operator) changed the key
            # between the read and the write. Re-read rather than overwrite.
            continue
        except Exception as exc:  # noqa: BLE001 — reported, not swallowed
            logger.warning("Alert history write failed: %s", exc)
            return None, "history_write_failed"
    logger.warning("Alert history write gave up after repeated concurrent modification")
    return None, "history_write_conflict"


@router.post("/alerting/fired/{event_id}/acknowledge")
async def acknowledge_fired_incident(
    event_id: str,
    severity: str | None = Query(None, pattern="^(critical|warning|info)$"),
    rule_id: str | None = Query(None),
    limit: int = Query(100, ge=1, le=500),
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    """Acknowledge one fired alert, and record who did.

    The first acknowledgement stands: a second operator acknowledging the same
    incident gets the record that says who saw it first, not their own name
    written over it. The response says which of the two happened.

    Ack is not resolution, and this route does not pretend otherwise: it writes
    `acknowledged_by`/`acknowledged_at` and leaves `resolved_at` unrecorded, so
    the incident keeps saying what the platform cannot tell you.

    A write that did not land is never reported as an acknowledgement — an
    unreadable or unwritable store is a 503 with a reason, and the substitute
    client is refused outright.
    """
    entries, unavailable = _read_alert_history()
    if unavailable:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "alert_history_unavailable",
                "reason": unavailable,
                "note": "the incident store could not be read — nothing was acknowledged",
            },
        )
    entry = _find_incident(entries, event_id)
    if entry is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "unknown_incident",
                "incident_id": event_id,
                "known_incident_count": len(entries),
            },
        )

    already = bool(str(entry.get("acknowledged_by") or "").strip())
    if already:
        payload = _incident_payload(entry, _load_alert_rules(), {"severity": severity, "rule_id": rule_id, "limit": limit})
        payload["acknowledgement"] = {
            "acknowledged_by": entry.get("acknowledged_by"),
            "acknowledged_at": entry.get("acknowledged_at"),
            "changed": False,
            "already_acknowledged": True,
        }
        return payload

    by = str(getattr(user, "email", None) or getattr(user, "sub", "") or "unknown")
    updated, reason = _write_alert_history_entry(
        event_id,
        {"acknowledged_by": by, "acknowledged_at": _utcnow().isoformat()},
    )
    if updated is None:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "incident_not_acknowledged",
                "reason": reason,
                "note": "the acknowledgement was not written — the incident is still unacknowledged",
            },
        )
    _log_superadmin_action(user, "alert_incident_acknowledge", {"incident_id": event_id})
    payload = _incident_payload(updated, _load_alert_rules(), {"severity": severity, "rule_id": rule_id, "limit": limit})
    payload["acknowledgement"] = {
        "acknowledged_by": updated.get("acknowledged_by"),
        "acknowledged_at": updated.get("acknowledged_at"),
        "changed": True,
        "already_acknowledged": False,
    }
    return payload


@router.delete("/alerting/fired/{event_id}/acknowledge")
async def unacknowledge_fired_incident(
    event_id: str,
    severity: str | None = Query(None, pattern="^(critical|warning|info)$"),
    rule_id: str | None = Query(None),
    limit: int = Query(100, ge=1, le=500),
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    """Take an acknowledgement back — the undo behind the inline control.

    An acknowledgement is one operator's statement that they have seen something.
    Withdrawing it is not a resolution either, so `resolved_at` stays unrecorded
    and the incident returns to its unacknowledged state with the field clear.
    """
    entries, unavailable = _read_alert_history()
    if unavailable:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "alert_history_unavailable",
                "reason": unavailable,
                "note": "the incident store could not be read — nothing was changed",
            },
        )
    if _find_incident(entries, event_id) is None:
        raise HTTPException(
            status_code=404,
            detail={"error": "unknown_incident", "incident_id": event_id, "known_incident_count": len(entries)},
        )

    updated, reason = _write_alert_history_entry(
        event_id,
        {"acknowledged_by": None, "acknowledged_at": None},
    )
    if updated is None:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "incident_not_changed",
                "reason": reason,
                "note": "the acknowledgement was not cleared — the record still shows it",
            },
        )
    _log_superadmin_action(user, "alert_incident_unacknowledge", {"incident_id": event_id})
    payload = _incident_payload(updated, _load_alert_rules(), {"severity": severity, "rule_id": rule_id, "limit": limit})
    payload["acknowledgement"] = {
        "acknowledged_by": None,
        "acknowledged_at": None,
        "changed": True,
        "already_acknowledged": False,
    }
    return payload


@router.get("/alerting/fired/{event_id}")
async def get_fired_incident(
    event_id: str,
    severity: str | None = Query(None, pattern="^(critical|warning|info)$"),
    rule_id: str | None = Query(None),
    limit: int = Query(100, ge=1, le=500),
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    """One fired alert and the context it can be explained with (WP-12).

    Answers three questions the fired list cannot: *what fired* (the entry),
    *what was supposed to fire it* (the rule, looked up by `rule_id`), and *what
    the platform does not record about it* (`unstated`, and nulls with a reason).

    Two distinctions this route keeps, because collapsing either one would make it
    lie:

    * **Unreadable is not absent.** If the store cannot be read the answer is 503
      with `unavailable_reason` — a 404 would assert that no such incident exists,
      which is exactly what the list used to do with its silent empty read.
    * **A deleted rule is not a missing incident.** A fired alert outlives the rule
      that produced it. That is reported as `rule: null` with
      `rule_state: "not_found"` and the rule id preserved, not as an error.

    The scope parameters are echoed back so the caller can restore the list it
    came from without losing its filters.
    """
    entries, unavailable = _read_alert_history()
    if unavailable:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "alert_history_unavailable",
                "reason": unavailable,
                "note": "the incident store could not be read — this is not a claim that it is absent",
            },
        )

    entry = _find_incident(entries, event_id)
    if entry is None:
        known = [_incident_id(e) for e in entries][:20]
        raise HTTPException(
            status_code=404,
            detail={
                "error": "unknown_incident",
                "incident_id": event_id,
                "known_incident_count": len(entries),
                "known_incident_ids": known,
            },
        )

    return _incident_payload(entry, _load_alert_rules(), {"severity": severity, "rule_id": rule_id, "limit": limit})


@router.get("/alerting/rules/{rule_id}/incidents")
async def get_rule_incidents(
    rule_id: str,
    limit: int = Query(100, ge=1, le=500),
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    """The reverse link: which fired incidents belong to this rule.

    "Alert → cause **and back** without losing filters" needs both directions; the
    rule page otherwise shows a `fire_count` with no way to see the firings behind
    it.
    """
    rules = _load_alert_rules()
    rule = next((r for r in rules if r.get("rule_id") == rule_id), None)
    if rule is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "unknown_rule",
                "rule_id": rule_id,
                "known_rule_ids": [r.get("rule_id") for r in rules],
            },
        )

    entries, unavailable = _read_alert_history()
    if unavailable:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "alert_history_unavailable",
                "reason": unavailable,
                "note": "the incidents for this rule could not be read — not a claim that there are none",
            },
        )

    matching = [
        {**entry, "event_id": _incident_id(entry), "id_origin": _id_origin(entry)}
        for entry in entries
        if entry.get("rule_id") == rule_id
    ]

    return {
        "rule": rule,
        "incidents": matching[:limit],
        "total": len(matching[:limit]),
        "total_matching": len(matching),
        "rule_fire_count": rule.get("fire_count"),
        "fire_count_disagrees_with_history": (
            rule.get("fire_count") is not None and int(rule.get("fire_count") or 0) != len(matching)
        ),
        "scope": {"rule_id": rule_id, "limit": limit},
    }


@router.get("/alerting/prometheus")
async def get_prometheus_status(
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    """Return Prometheus scrape status and alert manager connectivity."""
    import os

    prom_url = os.getenv("PROMETHEUS_URL", "http://localhost:9090")
    am_url = os.getenv("ALERTMANAGER_URL", "http://localhost:9093")

    prom_ok = False
    am_ok = False
    prom_version = "unknown"

    try:
        import httpx

        async with httpx.AsyncClient(timeout=3) as client:
            r = await client.get(f"{prom_url}/api/v1/status/buildinfo")
            if r.status_code == 200:
                prom_ok = True
                prom_version = r.json().get("data", {}).get("version", "unknown")
    except Exception:  # nosec B110  # noqa: S110
        pass

    try:
        import httpx

        async with httpx.AsyncClient(timeout=3) as client:
            r = await client.get(f"{am_url}/-/healthy")
            am_ok = r.status_code == 200
    except Exception:  # nosec B110  # noqa: S110
        pass

    return {
        "prometheus": {
            "url": prom_url,
            "status": "ok" if prom_ok else "unavailable",
            "version": prom_version,
        },
        "alertmanager": {
            "url": am_url,
            "status": "ok" if am_ok else "unavailable",
        },
        "checked_at": _utcnow().isoformat(),
    }


@router.get("/alerting/channels")
async def get_alert_channels(
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    import os

    channels = [
        {
            "channel_id": "email",
            "name": "Email",
            "type": "email",
            "enabled": bool(os.getenv("SMTP_HOST")),
            "config": {"host": os.getenv("SMTP_HOST", ""), "port": os.getenv("SMTP_PORT", "587")},
        },
        {
            "channel_id": "telegram",
            "name": "Telegram",
            "type": "telegram",
            "enabled": bool(os.getenv("TELEGRAM_BOT_TOKEN")),
            "config": {"chat_id": os.getenv("TELEGRAM_CHAT_ID", "")},
        },
        {
            "channel_id": "pagerduty",
            "name": "PagerDuty",
            "type": "pagerduty",
            "enabled": bool(os.getenv("PAGERDUTY_KEY")),
            "config": {},
        },
        {
            "channel_id": "slack",
            "name": "Slack",
            "type": "slack",
            "enabled": bool(os.getenv("SLACK_WEBHOOK_URL")),
            "config": {},
        },
    ]
    return {"channels": channels}
