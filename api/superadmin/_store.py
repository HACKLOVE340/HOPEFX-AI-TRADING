# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The store every superadmin control writes through, and the refusal when it is not there.

F-50, measured on this tree 2026-10-16 (`audit-2026-10/probe_redis_substitute_readers.py`,
census in `audit-2026-10/f50-superadmin-store-census.json`): **109 call sites of the synchronous Redis
factory across 25 modules**, of which 21 answered ``{"ok": true, ...}`` on the path where nothing had
been written. The root remedy already refuses the in-process substitute outside development, so those
callers receive ``None`` — and then reported success anyway. The blunt examples are the ones that matter:

* ``block_ip`` → ``{"ok": true, "ip": ...}`` with no store: the IP is not blocked;
* ``revoke_api_key`` → ``{"ok": true}``: the key is still live;
* ``max_risk_override`` / ``activate_hedge`` / ``deactivate_hedge``: the risk posture did not change;
* ``set_user_flag_override``: a per-user override reported as in force that does not exist.

Every one of them is a safety or security control telling its operator that it acted. This module is the
one place that decision is made, so the next control added cannot re-derive it:

``sync_store()``
    The client, or ``None``. Acquires through ``cache.redis_client`` at call time (the modules import
    inside the function to avoid an import cycle, and doing it here keeps that property — a test that
    patches the factory is testing the code path, not a copy of it).

``store_unavailable(control)``
    The refusal, in the shape these endpoints already use for failure: the platform's superadmin
    surfaces report failure **in the body** (``{"ok": false, "error": ...}``), which is what their
    existing ``except`` branches return, so a refusal cannot break a caller that already handles a
    failed control. ``error`` is the machine-readable reason (``redis_unavailable``), ``control`` names
    the operation that did NOT happen, and ``detail`` says why in a sentence an operator can act on.

Failure in the body rather than an HTTP status is deliberate and PRECEDENTED: the alert-history reader
in ``api/superadmin/alerting.py`` answers **503** because it is a read whose *whole* answer is a
measurement (WP-12), while these are controls whose callers read ``ok``. Both fail closed. A control
that returns ``ok: false`` is not claiming success, which is the entire finding.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from fastapi import HTTPException

logger = logging.getLogger(__name__)


def sync_store() -> Any | None:
    """The synchronous Redis client, or ``None`` when no server answers.

    ``None`` is the documented answer outside development (``cache/redis_client.py`` refuses the
    in-process substitute there and records ``redis_unavailable_reason() == connect_failed``), and it is
    what any caller of this function must plan for. Never treat ``None`` as an empty store.
    """
    from cache.redis_client import get_sync_redis_client

    return get_sync_redis_client()


def store_unavailable(control: str, detail: str = "") -> dict:
    """The refusal a control returns when the store is absent: the effect did not happen.

    ``control`` names the operation in the operator's vocabulary (``block_ip``), not the function's, so a
    log line and an API response say the same thing.

    ``detail`` carries the underlying reason when the caller has one — a read that failed before the
    write (``aml_alerts_store_unreadable``), the client the store never gave back (``redis_unreachable``)
    — and is folded into the same sentence rather than replacing it. Every refusal keeps saying the one
    thing that matters: **nothing was written**. A caller that let a custom ``detail`` replace the
    sentence could drop that claim without anyone noticing, which is how F-50 started.
    """
    why = detail or "no reachable Redis and the in-process substitute is refused outside development"
    return {
        "ok": False,
        "error": "redis_unavailable",
        "control": control,
        "detail": f"{control} was NOT applied: {why}. Nothing was written — do not read this as an empty result.",
    }


def _absence_reason(what: str) -> str:
    """Why there is no client, in the vocabulary WP-12's alert reader already uses.

    ``None`` has two causes and they read differently to an operator: nothing was configured, or
    something was configured and could not be reached. Reporting them as one thing is how "check
    REDIS_URL" ends up in front of an operator whose URL is correct.
    """
    return "redis_unreachable" if (os.getenv("REDIS_URL", "") or "").strip() else "redis_not_configured"


def read_json_list(key: str, *, what: str) -> tuple[list[dict], str | None]:
    """The JSON list at ``key``, and whether it could actually be read.

    ``(entries, unavailable_reason)`` — ``None`` as the reason means the store was read and holds what
    it holds; an empty list then really is "none". F-50 measured six readers that all answered ``[]``
    for both cases, so a caller heard *none exist* out of a store that had never answered:

      ``redis_unreachable`` / ``redis_not_configured``   no client (see :func:`_absence_reason`)
      ``redis_substitute_not_connected``                 the in-process dev store, not the real one —
                                                         empty by construction, so an absence read out
                                                         of it is not a measurement
      ``{what}_store_unreadable``                        the read or the JSON decode raised

    A caller with another source (the DB audit log) keeps its rows and carries the reason; a caller
    without one refuses. The shape mirrors WP-12's ``_read_alert_history``: same keys as before plus
    ``availability``, ``measurement_status`` and ``unavailable_reason``.
    """
    try:
        from cache.redis_client import get_sync_redis_client, is_redis_substitute

        rc = get_sync_redis_client()
        if rc is None:
            return [], _absence_reason(what)
        if is_redis_substitute(rc):
            logger.warning("%s read would use the in-process fakeredis substitute — the store is not connected", what)
            return [], "redis_substitute_not_connected"
        raw = rc.get(key)
    except Exception as exc:
        logger.warning("%s store unreadable: %s", what, exc)
        return [], f"{what}_store_unreadable"

    if raw is None:
        return [], None
    try:
        entries = json.loads(raw)
    except Exception as exc:
        logger.warning("%s store holds unreadable JSON: %s", what, exc)
        return [], f"{what}_store_unreadable"
    if not isinstance(entries, list):
        return [], f"{what}_store_not_a_list"
    return entries, None


def write_json_list(key: str, items: list[Any], *, what: str, ex: int, cap: int | None = None) -> str | None:
    """Store ``items`` at ``key``; ``None`` when it was written, else the reason it was not.

    A silent no-op is the write half of F-50: five ``_save_*`` helpers in this package ended in
    ``except Exception: pass`` and their callers returned ``{"ok": true}`` regardless, so a tenant or a
    report was reported created while nothing was stored. Callers must turn a reason into a refusal.

    The in-process substitute is accepted here, and deliberately: in development it IS the store, a
    write to it really happens, and 18 test files plus every local run depend on it. What must not
    happen is a *reading* taken out of it (see :func:`read_json_list`) or a write reported as stored
    when there was no client at all.
    """
    try:
        from cache.redis_client import get_sync_redis_client

        rc = get_sync_redis_client()
        if rc is None:
            return _absence_reason(what)
        payload = json.dumps(items[:cap] if cap is not None else items)
        rc.set(key, payload, ex=ex)
        return None
    except Exception as exc:
        logger.warning("%s store write failed: %s", what, exc)
        return f"{what}_store_write_failed"


def availability_fields(reason: str | None, *, unfiltered: int | None = None) -> dict[str, Any]:
    """The keys a read route adds when the store may not have been read (F-50, WP-12 shape).

    Same three keys WP-12's alert reader introduced, so an operator — and a frontend — reads one
    vocabulary across the platform: ``availability`` / ``measurement_status`` / ``unavailable_reason``.
    ``unfiltered`` is the row count the store held before the route's own filters; it is reported as
    ``None`` when the store was not read, because a count nobody took is not a number.
    """
    fields: dict[str, Any] = {
        "availability": "unavailable" if reason else "measured",
        "measurement_status": "unmeasured" if reason else "measured",
        "unavailable_reason": reason,
    }
    if unfiltered is not None:
        fields["total_unfiltered"] = None if reason else unfiltered
    return fields


def store_read_note(reason: str | None) -> dict[str, Any]:
    """The note a *multi-source* read adds when one of its sources could not be read (F-50).

    The AML, sanctions and GDPR views merge the store's own list with rows from the audit log. When the
    store is unreadable the answer is still a real measurement of the other source, so it is not refused
    — but ``total`` counts only what was returned, and a caller has to be able to tell that the store's
    half of the page was not read. Scoped to the store, unlike :func:`availability_fields`, which
    describes a single-source answer.
    """
    return {
        "store_availability": "unavailable" if reason else "measured",
        "store_unavailable_reason": reason,
    }


def read_text_value(key: str, *, what: str) -> tuple[str | None, str | None]:
    """A plain string at ``key`` (no JSON decode), and whether it could be read.

    For artifacts stored as text rather than JSON — the generated report CSVs. Key absent is
    ``(None, None)``: the store answered and the artifact is not there. Every other failure returns a
    reason, because "the cached CSV could not be read" and "there is no cached CSV" must not lead to the
    same behaviour: the first cannot be answered by regenerating a document and handing it back under
    the same name.
    """
    try:
        from cache.redis_client import get_sync_redis_client, is_redis_substitute

        rc = get_sync_redis_client()
        if rc is None:
            return None, _absence_reason(what)
        if is_redis_substitute(rc):
            logger.warning("%s read would use the in-process fakeredis substitute — the store is not connected", what)
            return None, "redis_substitute_not_connected"
        raw = rc.get(key)
    except Exception as exc:
        logger.warning("%s store unreadable: %s", what, exc)
        return None, f"{what}_store_unreadable"
    if raw is None:
        return None, None
    if isinstance(raw, bytes):
        return raw.decode("utf-8", "replace"), None
    return str(raw), None


def store_unreadable(control: str, reason: str) -> HTTPException:
    """The HTTP refusal a READ route raises when the store could not be read (WP-12 shape).

    Returned rather than raised, so the decision sits on the route's own line:
    ``raise store_unreadable("get_tenant", store_reason)``. A read whose whole answer is a measurement
    must not answer "none" — with no store the whitelabel GETs raised **404 Tenant not found** and the
    report download **404 Report not found**, asserting an absence nobody measured. The alert-history
    reader (``api/superadmin/alerting.py``) set this precedent: **503**, with the machine-readable
    reason and a note that the answer is unavailable rather than empty.
    """
    return HTTPException(
        status_code=503,
        detail={
            "error": "redis_unavailable",
            "reason": reason,
            "note": f"{control}: the store could not be read — this is not a claim that the record is absent",
        },
    )
