# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
api/superadmin/broker_management.py
=====================================
Broker Management sub-router: broker health, TCA metrics, routing config.

Routes
------
GET  /superadmin/brokers/health                          — all broker health
POST /superadmin/brokers/{broker_id}/reconnect           — reconnect broker
POST /superadmin/brokers/{broker_id}/disconnect          — disconnect broker
GET  /superadmin/brokers/tca                             — TCA metrics
GET  /superadmin/brokers/routing                         — routing config
PATCH /superadmin/brokers/routing                        — update routing
"""

from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, Query

from api.auth import TokenPayload
from ._shared import _require_superadmin, _utcnow, _log_superadmin_action
from api.error_details import safe_error

from ._store import store_unavailable, sync_store

logger = logging.getLogger(__name__)
router = APIRouter()

_BROKER_HEALTH_KEY = "superadmin:brokers:health"
_BROKER_ROUTING_KEY = "superadmin:brokers:routing"
_TCA_KEY = "superadmin:brokers:tca"


def _get_broker_health_from_app() -> list[dict]:
    """Return observed connection status without inventing performance metrics."""
    try:
        from api.admin import app_state

        if app_state and hasattr(app_state, "broker"):
            broker = app_state.broker
            broker_type = getattr(broker, "broker_type", "unknown")
            connected = getattr(broker, "connected", None)
            status = "connected" if connected is True else "disconnected" if connected is False else "unknown"
            heartbeat = getattr(broker, "last_heartbeat", None)
            return [
                {
                    "broker_id": broker_type,
                    "name": str(broker_type).title(),
                    "type": broker_type,
                    "status": status,
                    "latency_ms": None,
                    "fill_rate_pct": None,
                    "slippage_avg_pips": None,
                    "orders_today": None,
                    "uptime_pct": None,
                    "last_heartbeat": heartbeat.isoformat()
                    if heartbeat is not None and hasattr(heartbeat, "isoformat")
                    else None,
                }
            ]
    except Exception:  # nosec B110  # noqa: S110
        pass
    return []


@router.get("/brokers/health")
async def get_broker_health(
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    brokers = _get_broker_health_from_app()

    if not brokers:
        # Fall back to Redis cache
        try:
            from cache.redis_client import get_sync_redis_client

            rc = get_sync_redis_client()
            if rc:
                raw = rc.get(_BROKER_HEALTH_KEY)
                if raw:
                    brokers = json.loads(raw)
        except Exception:  # nosec B110  # noqa: S110
            pass

    if not brokers:
        # Configuration identifies the intended adapter, not its runtime health.
        import os

        broker_type = os.getenv("BROKER_TYPE", os.getenv("BROKER_DEFAULT", "paper"))
        brokers = [
            {
                "broker_id": broker_type,
                "name": broker_type.title(),
                "type": broker_type,
                "status": "unknown",
                "latency_ms": None,
                "fill_rate_pct": None,
                "slippage_avg_pips": None,
                "orders_today": None,
                "uptime_pct": None,
                "last_heartbeat": None,
            }
        ]

    # Enrich with persisted order counts when the database is available.
    try:
        from database.connection import SessionLocal
        from database.models import Order

        db = SessionLocal()
        try:
            today = _utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
            for broker in brokers:
                count = (
                    db.query(Order)
                    .filter(
                        Order.broker == broker["broker_id"],
                        Order.created_at >= today,
                    )
                    .count()
                )
                broker["orders_today"] = count
        finally:
            db.close()
    except Exception as exc:
        logger.warning("Broker order count unavailable: %s", exc)

    return {"brokers": brokers, "total": len(brokers)}


def _broker_leg(broker_id: str, *, verb: str) -> tuple[str, str, str]:
    """Resolve the process's broker and say which outcome applies, without acting.

    Returns ``(status, broker_id_or_empty, message)``.

    Two things are reported here that the handler used to collapse into `{"ok": true}`: whether
    there is a broker object at all, and whether it exposes the verb being claimed. The second is
    not hypothetical — `disconnect` is not implemented on every adapter in this repository, and the
    route used to answer ok for an adapter that had nothing to disconnect.

    `broker_id` is carried back rather than trusted: these routes act on the single broker the
    process holds, so a request for `broker-7` that reconnected a differently-named session must
    say which one it touched. That is the honest half of "one broker per process" — renaming the
    route would be a larger API change than the lie is worth.
    """
    try:
        from api.admin import app_state
    except Exception as exc:  # the admin module is what holds the session
        return "no_app_state", "", f"the broker session could not be reached ({exc.__class__.__name__})"

    broker = getattr(app_state, "broker", None)
    if broker is None:
        return "no_broker", "", "no broker is initialised in this process"

    actual = str(getattr(broker, "broker_id", "") or getattr(broker, "name", "") or "")
    method = getattr(broker, verb, None)
    if not callable(method):
        return "no_verb", actual, f"the connected broker exposes no {verb}()"
    return "resolved", actual, ""


async def _run_broker_verb(broker_id: str, verb: str, *, control: str) -> dict:
    """Act, and report the venue's answer. A refusal says which leg failed.

    503 for "nothing was done", 502 for "it was attempted and the answer is unknown", because an
    operator's retry decision differs between those two.
    """
    from fastapi import HTTPException

    state, actual, message = _broker_leg(broker_id, verb=verb)
    if state != "resolved":
        raise HTTPException(
            status_code=503,
            detail={
                "error": "broker_action_not_performed",
                "control": control,
                "reason": state,
                "requested_broker_id": broker_id,
                "detail": (
                    f"{control} did NOT happen: {message}. Nothing was changed — do not read this as a reconnect."
                ),
            },
        )

    try:
        from api.admin import app_state

        result = await getattr(app_state.broker, verb)()
    except Exception as exc:
        from api.error_details import safe_error

        raise HTTPException(
            status_code=502,
            detail={
                "error": "broker_action_failed",
                "control": control,
                "requested_broker_id": broker_id,
                "broker_id": actual,
                "detail": (
                    f"{control} was attempted and the broker raised: {safe_error(exc)}. "
                    "The connection state is unknown — verify it before trading."
                ),
            },
        ) from exc

    # `result is False` is a refusal by the adapter, not a success: some `connect()` implementations
    # return a bool rather than raising, and reporting ok for a False return would re-open the exact
    # finding this helper exists to close.
    if result is False:
        raise HTTPException(
            status_code=502,
            detail={
                "error": "broker_action_refused",
                "control": control,
                "broker_id": actual,
                "detail": f"The broker declined the {verb}() call and returned False. No connection was changed.",
            },
        )

    out = {"ok": True, "broker_id": actual or broker_id}
    if actual and broker_id and actual != broker_id:
        out["warning"] = (
            f"The process holds one broker session, named {actual!r}; the request named {broker_id!r}. "
            f"That session was {'reconnected' if verb in ('reconnect', 'connect') else 'disconnected'} "
            "— not the one asked for by id."
        )
    return out


@router.post("/brokers/{broker_id}/reconnect")
async def reconnect_broker(
    broker_id: str,
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    """Reconnect the live broker session, or say why nothing was reconnected.

    The handler used to read `try: if app_state and hasattr(...): ... except Exception: warning`,
    then return `{"ok": true, "broker_id": broker_id}` from every path — including the one where
    `app_state` had no broker at all. `connect` is tried as the fallback verb, as before, because
    an adapter that can only connect fresh is still a reconnect from the operator's side.
    """
    from fastapi import HTTPException

    try:
        out = await _run_broker_verb(broker_id, "reconnect", control="reconnect_broker")
    except HTTPException as exc:
        # `connect` as a second chance, and only for the missing-verb case. A missing broker or an
        # app_state that could not be imported must not be papered over by trying again.
        detail = exc.detail if isinstance(exc.detail, dict) else {}
        if detail.get("reason") != "no_verb":
            _log_superadmin_action(user, "broker_reconnect", {"broker_id": broker_id, "refused": detail.get("reason")})
            raise
        out = await _run_broker_verb(broker_id, "connect", control="reconnect_broker")
        out["via"] = "connect"
    _log_superadmin_action(user, "broker_reconnect", {"broker_id": broker_id, "ok": out.get("ok")})
    return out


@router.post("/brokers/{broker_id}/disconnect")
async def disconnect_broker(
    broker_id: str,
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    """No `connect` fallback here: a failed disconnect leaves the account trading.

    That is why this route gets a refusal rather than a warning — an operator who believes a broker
    was disconnected while positions stay open is not looking at the account at all, and 502 with
    "the connection state is unknown" is what tells them to go and check.
    """
    out = await _run_broker_verb(broker_id, "disconnect", control="disconnect_broker")
    _log_superadmin_action(user, "broker_disconnect", {"broker_id": broker_id, "ok": out.get("ok")})
    return out


@router.get("/brokers/tca")
async def get_tca_metrics(
    period: str | None = Query("7d"),
    broker_id: str | None = Query(None),
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    metrics: list[dict] = []

    try:
        from datetime import timedelta

        from database.connection import SessionLocal
        from database.models import Order

        db = SessionLocal()
        try:
            cutoff = _utcnow()
            if period == "1d":
                cutoff -= timedelta(days=1)
            elif period == "7d":
                cutoff -= timedelta(days=7)
            elif period == "30d":
                cutoff -= timedelta(days=30)

            query = db.query(Order).filter(Order.created_at >= cutoff)
            if broker_id:
                query = query.filter(Order.broker == broker_id)
            orders = query.all()

            # Group missing broker identity as unknown; never label it as paper.
            by_broker: dict[str, list[Order]] = {}
            for order in orders:
                name = order.broker or "unknown"
                by_broker.setdefault(name, []).append(order)

            for name, broker_orders in by_broker.items():
                resolved = [
                    order
                    for order in broker_orders
                    if order.is_filled
                    or order.is_cancelled
                    or order.rejection_reason
                    or order.status in {"filled", "cancelled", "rejected"}
                ]
                filled = [order for order in resolved if order.is_filled or order.status == "filled"]
                rejected = [order for order in resolved if order.rejection_reason or order.status == "rejected"]
                execution_ms = [
                    (order.filled_at - order.submitted_at).total_seconds() * 1000
                    for order in filled
                    if order.submitted_at is not None
                    and order.filled_at is not None
                    and order.filled_at >= order.submitted_at
                ]
                metrics.append(
                    {
                        "broker_id": name,
                        "broker_name": name.title(),
                        # The schema's slippage field has no documented unit and
                        # defaults to zero, so it cannot support a pips claim.
                        "avg_slippage_pips": None,
                        "fill_rate_pct": round(len(filled) * 100 / len(resolved), 2) if resolved else None,
                        "rejection_rate_pct": round(len(rejected) * 100 / len(resolved), 2) if resolved else None,
                        "avg_execution_ms": round(sum(execution_ms) / len(execution_ms), 2) if execution_ms else None,
                        "total_orders": len(broker_orders),
                        "period": period,
                    }
                )
        finally:
            db.close()
    except Exception as exc:
        logger.warning("TCA metrics error: %s", exc)

    return {"metrics": metrics, "period": period}


@router.get("/brokers/routing")
async def get_broker_routing(
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    config: dict[str, Any] = {}
    try:
        from cache.redis_client import get_sync_redis_client

        rc = get_sync_redis_client()
        if rc:
            raw = rc.get(_BROKER_ROUTING_KEY)
            if raw:
                config = json.loads(raw)
    except Exception:  # nosec B110  # noqa: S110
        pass

    if not config:
        import os

        config = {
            "default_broker": os.getenv("BROKER_DEFAULT", "paper"),
            "routing_mode": "smart",
            "failover_enabled": True,
            "latency_threshold_ms": 100,
            "rules": [],
        }
    return config


@router.patch("/brokers/routing")
async def update_broker_routing(
    body: dict,
    user: TokenPayload = Depends(_require_superadmin),
) -> dict:
    rc = sync_store()
    if rc is None:
        return store_unavailable("update_broker_routing")
    try:
        if rc:
            raw = rc.get(_BROKER_ROUTING_KEY)
            config = json.loads(raw) if raw else {}
            config.update(body)
            rc.set(_BROKER_ROUTING_KEY, json.dumps(config), ex=86400 * 30)
    except Exception as exc:
        return {"ok": False, "error": safe_error(exc)}
    _log_superadmin_action(user, "broker_routing_update", body)
    return {"ok": True}
