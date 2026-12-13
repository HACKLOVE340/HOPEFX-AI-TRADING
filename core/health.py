# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
core/health.py
==============
Health and status check logic extracted from app.py.

Register with:
    from core.health import register_health_routes
    register_health_routes(app, app_state, kill_switch)
"""

from __future__ import annotations

import logging
import os
from typing import Any

from fastapi import FastAPI
from fastapi.responses import Response
from pydantic import BaseModel

logger = logging.getLogger(__name__)


class HealthResponse(BaseModel):
    status: str
    version: str
    environment: str
    components: dict[str, str]


class StatusResponse(BaseModel):
    application: str
    version: str
    environment: str
    config_loaded: bool
    database_connected: bool
    cache_connected: bool
    api_configs: int


def _schema_verified(app_state: Any) -> bool:
    """True only when startup recorded a schema verified at head. Absent is not verified."""
    return getattr(getattr(app_state, "schema_state", None), "verified", False) is True


def _probe_components(app_state: Any, kill_switch: Any) -> dict[str, str]:
    """Probe each component and return a status dict."""
    components: dict[str, str] = {"api": "healthy"}

    components["config"] = "healthy" if app_state.config else "unavailable"

    if app_state.db_engine:
        try:
            from sqlalchemy import text as _text

            with app_state.db_engine.connect() as _conn:
                _conn.execute(_text("SELECT 1"))
            components["database"] = "healthy"
        except Exception as _dbe:
            logger.warning("DB health probe failed: %s", _dbe)
            components["database"] = "degraded"
    else:
        components["database"] = "unavailable"

    # The schema, as startup established it (core/startup_factories.py::
    # _migrate_or_refuse). "unverified" means a development/test create_all()
    # fallback or a startup that never checked: the version table is not at
    # head, or head's objects were not proven to exist. Production refuses to
    # start in that state, so a production pod never reaches here with it.
    if app_state.db_engine:
        components["schema"] = "healthy" if _schema_verified(app_state) else "unverified"
    else:
        components["schema"] = "unavailable"

    if app_state.cache:
        try:
            ok = app_state.cache.health_check() if hasattr(app_state.cache, "health_check") else True
            components["cache"] = "healthy" if ok else "degraded"
        except Exception:  # nosec B110 — health-check availability probe
            components["cache"] = "degraded"
    else:
        components["cache"] = "unavailable"

    components["auth"] = "healthy" if getattr(app_state, "auth_service", None) else "unavailable"
    components["risk_manager"] = "healthy" if getattr(app_state, "risk_manager", None) else "unavailable"
    components["compliance"] = "healthy" if getattr(app_state, "compliance_manager", None) else "unavailable"

    _pe = getattr(app_state, "prop_enforcer", None)
    if _pe is not None:
        _pe_status = _pe.status()
        components["prop_enforcer"] = "halted" if _pe_status.get("halted") else "healthy"
    else:
        components["prop_enforcer"] = "unavailable"

    components["strategy_brain"] = "healthy" if getattr(app_state, "strategy_brain", None) else "unavailable"
    components["websocket"] = "healthy" if getattr(app_state, "ws_manager", None) else "unavailable"

    _sg_key = os.getenv("SENDGRID_API_KEY", "")
    _smtp_host = os.getenv("SMTP_HOST", "")
    _smtp_user = os.getenv("SMTP_USER", "") or os.getenv("SMTP_USERNAME", "")
    if _sg_key or (_smtp_host and _smtp_user):
        components["email"] = "healthy"
    else:
        components["email"] = "unavailable"

    _broker = getattr(app_state, "broker", None)
    if _broker is not None:
        try:
            if hasattr(_broker, "connected"):
                components["broker"] = "healthy" if _broker.connected else "degraded"
            elif hasattr(_broker, "health_check"):
                components["broker"] = "healthy" if _broker.health_check() else "degraded"
            else:
                components["broker"] = "healthy"
        except Exception as _be:
            logger.warning("Broker health probe failed: %s", _be)
            components["broker"] = "degraded"
    else:
        components["broker"] = "unavailable"

    # The engine. Absent from this probe until 2026-09-14, so `/health` answered
    # identically whether or not a trading engine was running in THIS process —
    # which is what "process health alone does not establish engine readiness"
    # means in practice. Production runs `python app.py`, the component registry
    # registers `engine`, and `init_trading_engine` leaves it idle unless
    # ENGINE_AUTOSTART=true is explicitly selected. The default API deployment
    # reports an initialised but stopped engine.
    #
    # Deliberately NOT folded into the `critical` list that decides the overall
    # verdict: an API-only deployment (ENGINE_AUTOSTART=false) has no engine by
    # design, and marking it degraded forever is how an operator learns to
    # ignore a field.
    _engine = getattr(app_state, "engine", None) or getattr(app_state, "hopefx_engine", None)
    if _engine is None:
        components["engine"] = "unavailable"
    else:
        try:
            running = bool(getattr(_engine, "_running", False))
            components["engine"] = "healthy" if running else "stopped"
        except Exception as _ee:
            logger.warning("Engine health probe failed: %s", _ee)
            components["engine"] = "degraded"

    components["kill_switch"] = "active" if kill_switch.is_active() else "healthy"

    # Which FIX library is loaded and whether it can reach a venue:
    # "<backend>:real" (quickfix, pyfixmsg) or "<backend>:absent" (simplefix is
    # a message codec; "none" is no library). An absent backend refuses orders
    # in production/live and simulates, labelled, only in development/test.
    try:
        from execution.fix_adapter import fix_backend_status

        _fix = fix_backend_status()
        components["fix_backend"] = f"{_fix['backend']}:{_fix['kind']}"
    except Exception as _fe:
        logger.warning("FIX backend probe failed: %s", _fe)
        components["fix_backend"] = "unknown"

    # Portfolio volatility target (ADR 0072): off | on:paper | on:unvalidated_live
    # | on:refusing:<reason>. The latest refusal is shown here, not DEBUG-logged.
    try:
        from risk.vol_target import health_status as _vol_target_health

        components["vol_target"] = _vol_target_health()
    except Exception as _ve:
        logger.warning("vol_target health probe failed: %s", _ve)
        components["vol_target"] = "unknown"
    try:
        from risk.vol_target_trim import health_status as _vol_target_trim_health

        components["vol_target_trim"] = _vol_target_trim_health()
    except Exception as _vte:
        logger.warning("vol_target_trim health probe failed: %s", _vte)
        components["vol_target_trim"] = "unknown"

    return components


def register_health_routes(app: FastAPI, app_state: Any, kill_switch: Any) -> None:
    """Mount /health and /status endpoints on *app*."""

    @app.get("/health", response_model=HealthResponse, tags=["System"])
    async def health_check() -> HealthResponse:
        """Health check — probes each component and reports real status."""
        components = _probe_components(app_state, kill_switch)

        critical = ["api", "config", "database", "schema"]
        overall_status = "healthy" if all(components.get(c) == "healthy" for c in critical) else "degraded"
        if kill_switch.is_active():
            overall_status = "degraded"

        return HealthResponse(
            status=overall_status,
            version="2.0.0",
            environment=app_state.config.environment if app_state.config else "unknown",
            components=components,
        )

    @app.get("/api/system/status", response_model=StatusResponse, tags=["System"], include_in_schema=False)
    async def get_status() -> StatusResponse:
        """System status — returns component availability summary (JSON)."""
        cache_connected = False
        if app_state.cache is not None:
            try:
                cache_connected = app_state.cache.health_check() if hasattr(app_state.cache, "health_check") else True
            except Exception as e:
                logger.warning("Cache health check failed: %s", e)

        return StatusResponse(
            application="HOPEFX AI Trading",
            version="1.0.0",
            environment=app_state.config.environment if app_state.config else "unknown",
            config_loaded=app_state.config is not None,
            database_connected=app_state.db_engine is not None,
            cache_connected=cache_connected,
            api_configs=len(app_state.config.api_configs) if app_state.config else 0,
        )

    # response_model=None: the probe answers JSON on success and 503
    # JSONResponse on every refusal, so no single pydantic model derives
    # from the annotation (a Response union is not a valid field type).
    @app.get("/ready", tags=["System"], include_in_schema=False, response_model=None)
    async def readiness_probe() -> dict[str, Any] | Response:
        """
        Kubernetes readiness probe — faster than /health.

        Returns 200 only when the application has finished initialising and
        is ready to serve traffic.  The Helm readinessProbe (successThreshold=2)
        requires two consecutive 200s before adding the pod to the Service.

        Checks (in order of cost):
          1. app_state.initialized flag set by startup_event()
          2. Database reachable (SELECT 1), and its schema verified at head by
             startup (app_state.schema_state) — absent counts as unverified
          3. Redis reachable — the lockdown flag the next line reads lives
             there, and so does the access-token revocation list. Unreachable
             is 503 `redis_unavailable`: a process that cannot read the kill
             switch, or authenticate a caller, must not be sent traffic.
          4. HOPEFXBrain lockdown not active (pod should not receive traffic
             while a nuclear lockdown is in effect)

        Returns 503 on any failure so Kubernetes removes the pod from rotation.
        """
        from fastapi.responses import JSONResponse as _JSONResponse

        # 1. Startup complete?
        if not getattr(app_state, "initialized", False):
            return _JSONResponse(
                status_code=503,
                content={"ready": False, "reason": "initializing"},
            )

        # 2. Database reachable?
        if app_state.db_engine:
            try:
                from sqlalchemy import text as _text

                with app_state.db_engine.connect() as _conn:
                    _conn.execute(_text("SELECT 1"))
            except Exception as _dbe:
                logger.warning("Readiness: DB probe failed: %s", _dbe)
                return _JSONResponse(
                    status_code=503,
                    content={"ready": False, "reason": "database_unavailable"},
                )

        # 2b. Schema verified at head? A pod whose database the migrations did not
        #     build must not take traffic. Production refuses to start in that
        #     state; this covers the development/test create_all() fallback and a
        #     startup path that never recorded a verdict (absent is not verified).
        if app_state.db_engine and not _schema_verified(app_state):
            _state = getattr(app_state, "schema_state", None)
            return _JSONResponse(
                status_code=503,
                content={
                    "ready": False,
                    "reason": "schema_unverified",
                    "current": getattr(_state, "current", None),
                    "head": getattr(_state, "head", None),
                },
            )

        # 3. Lockdown active? Remove pod from LB during nuclear response.
        try:
            import redis as _redis_sync

            from cache.redis_client import redis_url_for_clients
            from redis_url import redis_url_with_password

            _lockdown_url = redis_url_for_clients()
            if not _lockdown_url:
                # F-33: with no Redis configured there is no latch to read. That is not a
                # lockdown verdict, and it is not a reason to dial a server the deployment
                # never chose: readiness proceeds exactly as it does when Redis is
                # unreachable (the branch below), and the log says which it was.
                logger.debug("Readiness: REDIS_URL is not configured — lockdown state not consulted")
                lockdown = None
            else:
                _r = _redis_sync.from_url(  # type: ignore[attr-defined]
                    redis_url_with_password(_lockdown_url),
                    socket_connect_timeout=1,
                    socket_timeout=1,
                )
                lockdown = _r.get("lockdown:active")
                _r.close()
            if lockdown and lockdown.decode() == "true":
                logger.warning("Readiness: lockdown active — pod not ready")
                return _JSONResponse(
                    status_code=503,
                    content={"ready": False, "reason": "lockdown_active"},
                )
        except Exception as exc:
            # Redis unreachable is a REFUSAL, not a pass.
            #
            # This used to swallow the error — "Redis unavailable is non-fatal
            # for readiness, don't block traffic" — and it was wrong in two
            # directions at once, because two things live in that store:
            #
            #   * the lockdown flag this block exists to read, so a pod that
            #     could not read it took traffic during a lockdown it could not
            #     see; and
            #   * the access-token revocation list. `auth/service.py::
            #     _TokenBlacklist.is_revoked` fails closed when the store cannot
            #     answer, so `api/auth.py` refuses every JWT-bearing request with
            #     503 until Redis returns. Measured on a dev server: a pod in
            #     that state answered `{"ready": true}` to this probe while every
            #     authenticated endpoint answered
            #     "Authentication service temporarily unavailable".
            #
            # Readiness answers one question — should traffic come here — and a
            # process that cannot authenticate, or cannot see the kill switch,
            # must not answer yes. Same posture as `api/health.py::_check_redis`
            # and `_check_ready_sync`.
            logger.warning("Readiness: Redis probe failed — refusing traffic: %s", exc)
            return _JSONResponse(
                status_code=503,
                content={"ready": False, "reason": "redis_unavailable", "detail": str(exc)},
            )

        return {"ready": True}
