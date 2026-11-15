# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
HOPEFX API Server
FastAPI application with logging, health checks, and metrics
"""

import asyncio
from contextlib import asynccontextmanager
from typing import Any

import contextlib

from infrastructure.health import HealthStatus, get_health_checker
from infrastructure.logging import get_logger
from infrastructure.metrics import get_metrics_registry
from api.error_details import safe_error

logger = get_logger(__name__)

try:
    from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import JSONResponse, PlainTextResponse
    from pydantic import BaseModel

    FASTAPI_AVAILABLE = True
except ImportError:
    FASTAPI_AVAILABLE = False
    logger.warning("FastAPI not available, API server disabled")


# Pydantic models
_HELD_TASKS: set = set()  # strong refs to fire-and-forget tasks; discarded on completion


class TradeRequest(BaseModel):
    symbol: str
    side: str  # buy or sell
    quantity: float
    order_type: str = "market"


class ConfigUpdate(BaseModel):
    key: str
    value: Any


async def _start_nuclear_streamer() -> Any:
    """Start NuclearStreamer if streaming API keys are configured. Returns the task or None."""
    import os

    _has_key = any([os.getenv("FINNHUB_API_KEY"), os.getenv("TWELVE_API_KEY"), os.getenv("POLYGON_API_KEY")])
    if not _has_key:
        logger.info("No streaming API keys set — live tick stream disabled.")
        return None
    try:
        from data_feed import NuclearStreamer
        from core.event_bus import bus, CH_TICK

        class _EventBusSubscriber:
            async def on_new_price(self, price: float) -> None:
                try:
                    await bus.publish(CH_TICK, {"price": price, "symbol": "XAUUSD"})
                except Exception as _exc:
                    logger.debug("NuclearStreamer EventBus forward error: %s", _exc)

        _streamer = NuclearStreamer()
        _streamer.subscribe(_EventBusSubscriber())
        task = asyncio.create_task(_streamer.run())
        logger.info(
            "NuclearStreamer started — finnhub=%s twelvedata=%s polygon=%s",
            bool(os.getenv("FINNHUB_API_KEY")),
            bool(os.getenv("TWELVE_API_KEY")),
            bool(os.getenv("POLYGON_API_KEY")),
        )
        return task
    except Exception as _exc:
        logger.warning("NuclearStreamer init failed (non-fatal): %s", _exc)
        return None


async def _stop_nuclear_streamer(task: Any) -> None:
    """Cancel and await the NuclearStreamer task."""
    if task and not task.done():
        task.cancel()
        with contextlib.suppress(TimeoutError, asyncio.CancelledError):
            await asyncio.wait_for(task, timeout=3.0)


def _start_scheduler() -> Any:
    """Start APScheduler for weekly reports and leaderboard cache refresh."""
    try:
        from apscheduler.schedulers.asyncio import AsyncIOScheduler  # type: ignore
        from reports.weekly_report import schedule_weekly_report

        scheduler = AsyncIOScheduler()
        schedule_weekly_report(scheduler)

        # Refresh leaderboard cache every 15 minutes so GET /leaderboard
        # serves pre-built data without hitting the profile store per request.
        try:
            from api.social_feed import refresh_leaderboard_cache

            scheduler.add_job(
                refresh_leaderboard_cache,
                trigger="interval",
                minutes=15,
                id="leaderboard_refresh",
                replace_existing=True,
                misfire_grace_time=60,
            )
            logger.info("Leaderboard cache refresh scheduled (every 15 min)")
        except Exception as _lb_err:
            logger.warning("Leaderboard refresh job not scheduled: %s", _lb_err)

        scheduler.start()

        # Run an immediate refresh so the cache is warm on startup
        try:
            from api.social_feed import refresh_leaderboard_cache as _rlc

            _rlc()
        except Exception as _warm_err:
            logger.debug("Leaderboard warm-up skipped: %s", _warm_err)

        return scheduler
    except ImportError:
        logger.info("APScheduler not installed — weekly report scheduling disabled.")
        return None
    except Exception as _exc:
        logger.warning("Scheduler init failed (non-fatal): %s", _exc)
        return None


def _stop_scheduler(scheduler: Any) -> None:
    """Shut down APScheduler if running."""
    if scheduler is not None:
        try:
            scheduler.shutdown(wait=False)
        except Exception as _exc:
            logger.debug("Suppressed exception: %s", _exc)


def create_api_app(trading_app: Any = None) -> Any | None:
    """Create FastAPI application"""
    if not FASTAPI_AVAILABLE:
        return None

    import os

    from fastapi.security import HTTPBearer
    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.requests import Request as StarletteRequest

    # ── Config resolved before app construction ───────────────────────────────
    _raw_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:3000")
    _allowed_origins = [o.strip() for o in _raw_origins.split(",") if o.strip()]

    # Hard-fail in production if ALLOWED_ORIGINS is still localhost — the
    # frontend can never reach the API from a real domain in that state.
    if os.getenv("APP_ENV") == "production" and all("localhost" in o or "127." in o for o in _allowed_origins):
        import sys as _sys

        logger.critical(
            "STARTUP BLOCKED: ALLOWED_ORIGINS is localhost-only in production. "
            "Set ALLOWED_ORIGINS=https://app.yourdomain.com before deploying."
        )
        _sys.exit(1)
    # Imported, not repeated. The literal that used to live here omitted ETHUSD
    # while api/auth.py's included it, so the order routes and
    # validate_order_symbol() enforced two different instrument lists.
    from api.auth import DEFAULT_ALLOWED_SYMBOLS, parse_allowed_symbols

    _ALLOWED_SYMBOLS = parse_allowed_symbols(os.getenv("ALLOWED_SYMBOLS", DEFAULT_ALLOWED_SYMBOLS))
    _MAX_QTY = float(os.getenv("MAX_ORDER_QUANTITY", "100.0"))

    # ── Health checker resolved before lifespan ───────────────────────────────
    health_checker = get_health_checker(trading_app) if trading_app else get_health_checker()

    # ── Lifespan defined before FastAPI() so it can be passed at construction ─
    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> Any:
        logger.info("API server starting...")
        if trading_app:
            _t = asyncio.create_task(health_checker.start_monitoring())
            _HELD_TASKS.add(_t)
            _t.add_done_callback(_HELD_TASKS.discard)

        # ── NuclearStreamer — live tick stream → EventBus → WebSocket clients ──
        # Streams XAUUSD from Finnhub / Twelve Data / Polygon concurrently.
        # OANDA is NOT used for streaming; it is execution-only.
        # At least one of FINNHUB_API_KEY / TWELVE_API_KEY / POLYGON_API_KEY
        # must be set for live ticks.  If none are set the stream is skipped
        # gracefully and the WebSocket falls back to no_live_feed.
        _nuclear_stream_task = None
        _has_any_stream_key = any(
            [
                os.getenv("FINNHUB_API_KEY"),
                os.getenv("TWELVE_API_KEY"),
                os.getenv("POLYGON_API_KEY"),
            ]
        )

        if _has_any_stream_key:
            try:
                from core.event_bus import CH_TICK, bus
                from data_feed import NuclearStreamer

                class _EventBusSubscriber:
                    """Bridge: forwards NuclearStreamer ticks onto the EventBus."""

                    async def on_new_price(self, price: float) -> None:
                        try:
                            await bus.publish(CH_TICK, {"price": price, "symbol": "XAUUSD"})
                        except Exception as _exc:
                            logger.debug("NuclearStreamer EventBus forward error: %s", _exc)

                _streamer = NuclearStreamer()
                _streamer.subscribe(_EventBusSubscriber())
                _nuclear_stream_task = asyncio.create_task(_streamer.run())
                logger.info(
                    "NuclearStreamer started — sources: finnhub=%s twelvedata=%s polygon=%s",
                    bool(os.getenv("FINNHUB_API_KEY")),
                    bool(os.getenv("TWELVE_API_KEY")),
                    bool(os.getenv("POLYGON_API_KEY")),
                )
            except Exception as _exc:
                logger.warning("NuclearStreamer init failed (non-fatal): %s", _exc)
        else:
            logger.info(
                "No streaming API keys set (FINNHUB_API_KEY / TWELVE_API_KEY / "
                "POLYGON_API_KEY) — live tick stream disabled."
            )

        # ── AI calibration record: use the shared database, or say it does not ──
        # Nothing called `calibration.configure_storage` at boot, so the record of
        # stated confidences and their outcomes lived in process memory and was
        # lost on every restart. Wire it here, and log the scope either way —
        # "process_local" is an acceptable dev posture and a serious production
        # one, and the difference is only visible if somebody writes it down.
        try:
            from ai.core import calibration as _calibration

            if _calibration.configure_from_database():
                _cal_scope = _calibration.storage_status()
                logger.info(
                    "AI calibration record: scope=%s verified=%s",
                    _cal_scope.get("scope"),
                    _cal_scope.get("verified"),
                )
            else:
                logger.warning(
                    "AI calibration record is process-local (%s) — confidences and outcomes will not survive a restart",
                    _calibration.storage_status().get("error") or "no session factory",
                )
        except Exception as _cal_exc:
            logger.warning("AI calibration storage wiring skipped: %s", _cal_exc)

        # ── Weekly performance report scheduler ───────────────────────────────
        _scheduler = None
        try:
            from apscheduler.schedulers.asyncio import AsyncIOScheduler

            from reports.weekly_report import schedule_weekly_report

            _scheduler = AsyncIOScheduler()
            schedule_weekly_report(_scheduler)

            # Leaderboard cache refresh every 15 minutes
            try:
                from api.social_feed import refresh_leaderboard_cache as _rlc_job

                _scheduler.add_job(
                    _rlc_job,
                    trigger="interval",
                    minutes=15,
                    id="leaderboard_refresh",
                    replace_existing=True,
                    misfire_grace_time=60,
                )
            except Exception as _lb_err:
                logger.debug("Leaderboard refresh job skipped: %s", _lb_err)

            _scheduler.start()

            # Warm up leaderboard cache immediately
            try:
                from api.social_feed import refresh_leaderboard_cache as _rlc_warm

                _rlc_warm()
            except Exception as _warm_err:
                logger.debug("Leaderboard warm-up skipped: %s", _warm_err)

        except ImportError:
            logger.info(
                "APScheduler not installed — weekly report scheduling disabled. Install: pip install apscheduler"
            )
        except Exception as _exc:
            logger.warning("Scheduler init failed (non-fatal): %s", _exc)

        yield
        _stop_scheduler(_scheduler)
        await _stop_nuclear_streamer(_nuclear_stream_task)
        logger.info("API server shutting down...")
        health_checker.stop_monitoring()

    # ── Single app construction ───────────────────────────────────────────────
    app = FastAPI(
        title="HOPEFX Trading API",
        description="Production trading system API",
        version="2.1.0",
        docs_url=None if os.getenv("APP_ENV") == "production" else "/docs",
        redoc_url=None if os.getenv("APP_ENV") == "production" else "/redoc",
        lifespan=lifespan,
    )

    # ── Middleware ────────────────────────────────────────────────────────────
    _configure_middleware(app, _allowed_origins, BaseHTTPMiddleware, StarletteRequest)

    # ── Auth dependencies ─────────────────────────────────────────────────────
    _bearer = HTTPBearer(auto_error=True)
    _get_current_user, _require_trader, _require_admin = _build_auth_deps(_bearer)

    # Store reference to trading app
    app.state.trading_app = trading_app

    _register_probe_routes(app, trading_app, health_checker)
    _register_trading_routes(app, trading_app, _get_current_user, _require_trader, _ALLOWED_SYMBOLS, _MAX_QTY)

    # The dedicated trading router owns the paper-trading controls and the
    # authenticated trading API under /api/trading. Keep it mounted alongside
    # the legacy /api/v1 routes so existing clients remain compatible.
    from api.trading import router as trading_router

    app.include_router(trading_router)
    from api.superadmin.ai_operations import router as ai_operations_router

    app.include_router(ai_operations_router)
    # Authorised scan runner — mounted here, next to ai_operations, rather than
    # in api/superadmin/__init__.py, so importing the scan package cannot change
    # what the superadmin bundle pulls in. Every route is behind 2FA.
    from data_layer.tick_store import get_tick_store
    from security.authorized_scan import anomalies as _scan_anomalies
    from security.authorized_scan.api import router as authorized_scan_router

    _scan_anomalies.set_default_tick_provider(lambda symbol, limit: list(get_tick_store().query(symbol, limit=limit)))  # type: ignore[arg-type]
    app.include_router(authorized_scan_router, prefix="/api/superadmin")
    _register_brain_routes(app, trading_app, _get_current_user, _require_admin)
    _register_system_routes(app, trading_app, _require_admin)

    return app


# ── Helpers extracted from create_api_app ─────────────────────────────────────


def _configure_middleware(app: Any, allowed_origins: Any, BaseHTTPMiddleware: Any, StarletteRequest: Any) -> Any:
    """Add CORS and security-headers middleware."""
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE", "PUT", "PATCH", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-CSRF-Token"],
    )

    class _SecurityHeaders(BaseHTTPMiddleware):
        async def dispatch(self: Any, request: StarletteRequest, call_next: Any) -> Any:
            response = await call_next(request)
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["X-XSS-Protection"] = "1; mode=block"
            response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
            response.headers["Permissions-Policy"] = "geolocation=(), microphone=(self), camera=(self)"
            return response

    app.add_middleware(_SecurityHeaders)


def _build_auth_deps(bearer: Any) -> Any:
    """Return (get_current_user, require_trader, require_admin) dependency callables."""
    _role_rank = {"user": 0, "trader": 1, "admin": 2, "superadmin": 3}

    def _get_current_user(credentials: Any =Depends(bearer)) -> Any:
        try:
            from api.auth import _decode_token

            return _decode_token(credentials.credentials)
        except Exception as exc:
            logger.warning("Token decode failed: %s", exc)
            raise HTTPException(
                status_code=401,
                detail="Invalid or expired token",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc

    def _require_trader(credentials: Any =Depends(bearer)) -> Any:
        user = _get_current_user(credentials)
        if _role_rank.get(user.role, -1) < _role_rank["trader"]:
            raise HTTPException(status_code=403, detail="Role 'trader' required")
        return user

    def _require_admin(credentials: Any =Depends(bearer)) -> Any:
        user = _get_current_user(credentials)
        if _role_rank.get(user.role, -1) < _role_rank["admin"]:
            raise HTTPException(status_code=403, detail="Role 'admin' required")
        return user

    return _get_current_user, _require_trader, _require_admin


def _register_probe_routes(app: Any, trading_app: Any, health_checker: Any) -> Any:
    """Register /health, /ready, /live, /metrics probes."""

    @app.get("/health")
    async def health() -> Any:
        health_data = await health_checker.run_all_checks()
        status_code = 503 if health_data.status in (HealthStatus.UNHEALTHY, HealthStatus.DEGRADED) else 200
        return JSONResponse(content=health_data.to_dict(), status_code=status_code)

    @app.get("/ready")
    async def ready() -> Any:
        if not trading_app:
            return JSONResponse(content={"ready": False}, status_code=503)
        is_ready = trading_app._components_initialized and trading_app.running
        return JSONResponse(content={"ready": is_ready}, status_code=200 if is_ready else 503)

    @app.get("/live")
    async def live() -> Any:
        return {"alive": True}

    @app.get("/metrics")
    async def metrics() -> Any:
        registry = get_metrics_registry()
        return PlainTextResponse(content=registry.export_prometheus(), media_type="text/plain")

    @app.get("/health/invariants")
    async def invariants_health() -> Any:
        """Live constitutional-invariant enforcement status for the control center.

        Surfaces the enforcement mode (off/monitor/enforce), engine self-check,
        counters, and recent violations.  Returns 503 only when the invariant
        engine itself is unhealthy (monitor the monitors) — not on detected
        violations, which are reported in the body.
        """
        try:
            from invariants.enforcement import status as _inv_status

            data = _inv_status()
            return JSONResponse(content=data, status_code=200 if data.get("engine_healthy") else 503)
        except Exception as exc:  # pragma: no cover - defensive
            logger.error("invariants health endpoint error: %s", exc)
            return JSONResponse(content={"ok": False, "error": safe_error(exc)}, status_code=503)


def _register_account_routes(app: Any, trading_app: Any, get_current_user: Any) -> None:
    """Register status, account, and position read routes."""

    @app.get("/api/v1/status")
    async def get_status(user: Any =Depends(get_current_user)) -> Any:
        if not trading_app:
            raise HTTPException(status_code=503, detail="Trading app not available")
        return trading_app.get_status()

    from api import trading

    @app.get("/api/v1/account")
    async def get_account(user: Any =Depends(trading.get_current_user)) -> Any:
        # Preserve the legacy AccountInfo contract, including venue metadata,
        # while resolving the same personal account as the canonical router.
        return await trading._user_broker_call(user.sub, "get_account_info")

    @app.get("/api/v1/positions")
    async def get_positions(positions: Any =Depends(trading.get_positions)) -> Any:
        return {"positions": positions, "count": len(positions)}


def _register_order_routes(
    app: Any, trading_app: Any, require_trader: Any, allowed_symbols: Any, max_qty: float
) -> None:
    """Register order placement and position close routes."""

    # Compatibility routes use the canonical caller boundary. Forwarding
    # directly to a broker here bypassed risk, kill, live-mode, KYC and account
    # ownership controls while the guarded /api/trading route existed beside it.
    from api import trading

    @app.post("/api/v1/orders", status_code=201)
    async def place_order(result: Any =Depends(trading.place_order)) -> Any:
        return {
            "order_id": result["order_id"],
            "status": "filled" if result["status"] == "success" else result["status"],
            "filled_quantity": result["filled_quantity"],
            "average_price": result["filled_price"],
            "reason": result.get("reason"),
        }

    @app.delete("/api/v1/positions/{position_id}")
    async def close_position(result: Any =Depends(trading.close_position)) -> Any:
        return {"success": True, "position_id": result["position_id"]}


def _register_trading_routes(app: Any, trading_app: Any, get_current_user: Any, require_trader: Any, allowed_symbols: Any, max_qty: Any) -> Any:
    """Register account, position, and order endpoints."""
    _register_account_routes(app, trading_app, get_current_user)
    _register_order_routes(app, trading_app, require_trader, allowed_symbols, max_qty)


def _register_brain_routes(app: Any, trading_app: Any, get_current_user: Any, require_admin: Any) -> Any:
    """Register brain control and state endpoints."""

    @app.post("/api/v1/brain/pause")
    async def pause_brain(user: Any =Depends(require_admin)) -> Any:
        if not trading_app or not trading_app.brain:
            raise HTTPException(status_code=503, detail="Brain not available")
        trading_app.brain.pause()
        logger.info("Brain paused by user=%s", user.sub)
        return {"status": "paused"}

    @app.post("/api/v1/brain/resume")
    async def resume_brain(user: Any =Depends(require_admin)) -> Any:
        if not trading_app or not trading_app.brain:
            raise HTTPException(status_code=503, detail="Brain not available")
        trading_app.brain.resume()
        logger.info("Brain resumed by user=%s", user.sub)
        return {"status": "resumed"}

    @app.get("/api/v1/brain/state")
    async def get_brain_state(user: Any =Depends(get_current_user)) -> Any:
        if not trading_app or not trading_app.brain:
            raise HTTPException(status_code=503, detail="Brain not available")
        return {
            "state": trading_app.brain.state.to_dict(),
            "health": trading_app.brain.get_health(),
            "decision_history_count": len(trading_app.brain.decision_history),
        }

    @app.get("/api/v1/metrics/json")
    async def get_metrics_json(user: Any =Depends(require_admin)) -> Any:
        return get_metrics_registry().get_all_metrics()


def _register_system_routes(app: Any, trading_app: Any, require_admin: Any) -> Any:
    """Register logs and system-control endpoints."""

    @app.get("/api/v1/logs/recent")
    async def get_recent_logs(lines: int = 100, user: Any =Depends(require_admin)) -> Any:
        import json as _json
        import os as _os
        from pathlib import Path as _Path

        log_dir = _os.getenv("LOG_DIR", "logs")
        app_name = _os.getenv("APP_NAME", "hopefx")
        log_path = _Path(log_dir) / f"{app_name}.log"

        if not log_path.exists():
            return {"logs": [], "source": str(log_path), "error": f"Log file not found: {log_path}"}

        try:
            max_bytes = 512 * 1024
            with _Path(log_path).open("rb") as fh:
                fh.seek(0, 2)
                file_size = fh.tell()
                fh.seek(max(0, file_size - max_bytes))
                raw = fh.read().decode("utf-8", errors="replace")
            all_lines = [line for line in raw.splitlines() if line.strip()]
            tail = all_lines[-lines:] if len(all_lines) > lines else all_lines
            parsed = []
            for line in tail:
                try:
                    parsed.append(_json.loads(line))
                except _json.JSONDecodeError:
                    parsed.append({"message": line})
            return {"logs": parsed, "source": str(log_path), "total_returned": len(parsed)}
        except OSError as exc:
            # Log the full exception server-side; return a generic message to
            # the caller to avoid leaking internal filesystem paths or OS errors.
            logger.warning("get_recent_logs: could not read %s: %s", log_path, exc)
            return {"logs": [], "source": str(log_path), "error": "Log file unavailable — check server logs"}

    @app.post("/api/v1/system/shutdown")
    async def shutdown_system(background_tasks: BackgroundTasks, user: Any =Depends(require_admin)) -> Any:
        if not trading_app:
            raise HTTPException(status_code=503, detail="Trading app not available")
        logger.critical("System shutdown initiated by user=%s", user.sub)
        background_tasks.add_task(trading_app.shutdown)
        return {"status": "shutdown_initiated"}


# Standalone server starter
async def start_api_server(host: str = "0.0.0.0", port: int = 8000, trading_app: Any =None) -> Any:  # nosec B104 - host configurable via parameter
    """Start API server"""
    if not FASTAPI_AVAILABLE:
        logger.error(
            "FastAPI required for API server. Install: pip install fastapi uvicorn",
        )
        return

    import uvicorn

    app = create_api_app(trading_app)
    if not app:
        return

    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_level="info",
        access_log=True,
    )

    server = uvicorn.Server(config)

    logger.info("API server starting on http://%s:%s", host, port)

    logger.info("  - API docs: http://%s:%s/docs", host, port)

    logger.info("  - Health:   http://%s:%s/health", host, port)

    logger.info("  - Metrics:  http://%s:%s/metrics", host, port)

    await server.serve()
