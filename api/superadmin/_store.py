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

from typing import Any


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
    """
    return {
        "ok": False,
        "error": "redis_unavailable",
        "control": control,
        "detail": detail
        or (
            f"{control} was NOT applied: no reachable Redis and the in-process substitute is refused "
            "outside development. Nothing was written — do not read this as an empty result."
        ),
    }
