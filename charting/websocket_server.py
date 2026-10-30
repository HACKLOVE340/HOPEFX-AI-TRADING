# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
charting/websocket_server.py
==============================
Nuclear dashboard WebSocket server — bridges NuclearAIChartEngine to
the React frontend over a persistent WebSocket connection.

Endpoints
---------
  GET  /ws/nuclear          — main nuclear chart stream (NuclearChartState)
  GET  /ws/live             — existing live feed (price ticks, positions)
  POST /api/nuclear/event   — inject a news event for immediate scoring
  GET  /api/nuclear/snapshot — HTTP snapshot of current chart state
  POST /api/nuclear/resume  — manually resume trading after nuclear halt
  GET  /api/nuclear/history — last N nuclear events

Message types sent to clients
------------------------------
  nuclear_chart_update   — full NuclearChartState (every TICK_INTERVAL_S)
  nuclear_alert          — immediate alert on severity ≥ 7
  nuclear_resume         — trading resumed notification
  heartbeat              — keepalive every 30s

Message types received from clients
-------------------------------------
  subscribe              — { "type": "subscribe", "channels": ["nuclear", "price"] }
  ping                   — keepalive ping
  inject_event           — { "type": "inject_event", "text": "...", "vol": 1.0, "sentiment": 0.0 }

Integration with existing /ws/live
-----------------------------------
The existing useWebSocket hook connects to /ws/live. The nuclear dashboard
uses a separate /ws/nuclear endpoint so it does not interfere with the
existing connection. Both can be active simultaneously.

Usage (standalone)
------------------
    python -m charting.websocket_server          # port 8001
    NUCLEAR_WS_PORT=8002 python -m charting.websocket_server

Usage (embedded in FastAPI app)
--------------------------------
    from charting.websocket_server import mount_nuclear_routes
    mount_nuclear_routes(app)
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import time
from collections.abc import Coroutine
from typing import Any

logger = logging.getLogger(__name__)

# ── Optional FastAPI / WebSockets ─────────────────────────────────────────────
try:
    from fastapi import FastAPI, WebSocket, WebSocketDisconnect
    from fastapi.middleware.cors import CORSMiddleware

    _FASTAPI_AVAILABLE = True
except ImportError:
    _FASTAPI_AVAILABLE = False
    logger.warning("FastAPI not installed — nuclear WebSocket server disabled")

# ── Internal imports ──────────────────────────────────────────────────────────
from charting.nuclear_ai_chart_engine import NuclearAIChartEngine, get_chart_engine

NUCLEAR_WS_PORT: int = int(os.environ.get("NUCLEAR_WS_PORT", "8001"))
HEARTBEAT_INTERVAL_S: int = 30
NUCLEAR_ALERT_SEVERITY: int = 7


# ─────────────────────────────────────────────────────────────────────────────
# JWT token validation helper (mirrors api/ws_live.py:_validate_ws_token)
# ─────────────────────────────────────────────────────────────────────────────


def _validate_ws_token(token: str) -> dict[str, Any] | None:
    """Validate a Bearer token from a WS auth message. Returns payload or None."""
    if not isinstance(token, str):
        # A non-string token (e.g. a JSON number) is a refusal, not a crash.
        return None
    token = token.removeprefix("Bearer ")
    try:
        from auth.jwt import decode_access_token

        return decode_access_token(token)
    except Exception as exc:  # nosec B110
        logger.debug("Nuclear WS token validation failed: %s", exc)
        return None


# ─────────────────────────────────────────────────────────────────────────────
# Connection manager
# ─────────────────────────────────────────────────────────────────────────────


class NuclearConnectionManager:
    """Manages all active WebSocket connections to the nuclear dashboard."""

    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket, *, already_accepted: bool = False) -> None:
        # The endpoint accepts the socket itself so it can send "connected" and
        # run the auth handshake first. A second accept() is an ASGI protocol
        # error, so the caller passes already_accepted=True in that case.
        if not already_accepted:
            await ws.accept()
        async with self._lock:
            self._connections.add(ws)
        logger.info("Nuclear WS client connected. Total: %d", len(self._connections))

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self._connections.discard(ws)
        logger.info("Nuclear WS client disconnected. Total: %d", len(self._connections))

    async def broadcast(self, message: dict[str, Any]) -> None:
        """Broadcast a message to all connected clients."""
        if not self._connections:
            return
        payload = json.dumps(message, default=str)
        dead: set[WebSocket] = set()
        async with self._lock:
            connections = set(self._connections)
        for ws in connections:
            try:
                await ws.send_text(payload)
            except Exception:  # nosec B110
                dead.add(ws)
        if dead:
            async with self._lock:
                self._connections -= dead

    async def send_to(self, ws: WebSocket, message: dict[str, Any]) -> None:
        """Send a message to a single client."""
        try:
            await ws.send_text(json.dumps(message, default=str))
        except Exception as exc:
            logger.debug("Send error: %s", exc)

    @property
    def count(self) -> int:
        return len(self._connections)


# Module-level manager
_manager = NuclearConnectionManager()


# ─────────────────────────────────────────────────────────────────────────────
# Broadcast bridge — connects chart engine to WebSocket manager
# ─────────────────────────────────────────────────────────────────────────────


# asyncio keeps only weak references to tasks. A task nobody else holds can be
# garbage-collected while it is still running, which silently drops the
# broadcast or stops the engine. Every fire-and-forget task is held here until
# it finishes.
_background_tasks: set[asyncio.Task[None]] = set()


def _spawn(coro: Coroutine[Any, Any, None]) -> asyncio.Task[None]:
    """Schedule *coro* on the running loop and keep a strong reference to it."""
    task = asyncio.get_running_loop().create_task(coro)
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    return task


def _sync_broadcast_callback(state: dict[str, Any]) -> None:
    """
    Synchronous callback registered with NuclearAIChartEngine.
    Schedules the async broadcast on the running event loop.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return  # no running loop, so there is nothing to broadcast to
    _spawn(_async_broadcast(state))


async def _async_broadcast(state: dict[str, Any]) -> None:
    await _manager.broadcast(state)

    # Also send an immediate nuclear_alert if severity is high
    nuclear = state.get("nuclear", {})
    if nuclear.get("alert_active") and nuclear.get("severity", 0) >= NUCLEAR_ALERT_SEVERITY:
        alert = {
            "type": "nuclear_alert",
            "ts": state.get("ts"),
            "severity": nuclear.get("severity"),
            "action": nuclear.get("action"),
            "rl_action_label": nuclear.get("rl_action_label"),
            "explanation": nuclear.get("explanation"),
            "historical_analog": nuclear.get("historical_analog"),
            "gauge": state.get("geopolitical_gauge"),
        }
        await _manager.broadcast(alert)


# ─────────────────────────────────────────────────────────────────────────────
# FastAPI route mounting
# ─────────────────────────────────────────────────────────────────────────────


def mount_nuclear_routes(app: FastAPI, engine: NuclearAIChartEngine | None = None) -> None:
    """
    Mount nuclear dashboard routes onto an existing FastAPI app.

    Call this from app.py or the main FastAPI application:
        from charting.websocket_server import mount_nuclear_routes
        mount_nuclear_routes(app)

    HTTP REST routes (/api/nuclear/*) are registered by the nuclear APIRouter
    in api/nuclear.py and do not need to be duplicated here.
    This function only mounts the WebSocket endpoint (/ws/nuclear) which
    cannot be expressed as an APIRouter route.
    """
    if not _FASTAPI_AVAILABLE:
        logger.warning("FastAPI not available — cannot mount nuclear routes")
        return

    chart_engine = engine or get_chart_engine()
    chart_engine.add_broadcast_callback(_sync_broadcast_callback)

    # ── WebSocket endpoint ────────────────────────────────────────────────────

    @app.websocket("/ws/nuclear")
    async def nuclear_ws_endpoint(ws: WebSocket) -> None:
        from rate_limiting.websocket_limiter import get_client_ip, get_ws_limiter

        limiter = get_ws_limiter()
        client_ip = get_client_ip(ws)

        allowed, reason = await limiter.check_and_register(ws, client_ip)
        if not allowed:
            return

        await ws.accept()
        await ws.send_text(json.dumps({"type": "connected", "auth_required": True}))

        # ── In-band JWT auth handshake ─────────────────────────────────────────
        # Client must send { "type": "auth", "token": "Bearer <jwt>" } within
        # 10 seconds of connecting, matching the same pattern as /ws/live and
        # /ws/nuclear in api/ws_live.py.
        try:
            raw = await asyncio.wait_for(ws.receive_text(), timeout=10.0)
            auth_msg = json.loads(raw)
        except TimeoutError:
            await ws.send_text(json.dumps({"type": "error", "code": "AUTH_TIMEOUT"}))
            await ws.close(code=4001)
            await limiter.release(client_ip)
            return
        except WebSocketDisconnect:
            await limiter.release(client_ip)
            return
        except json.JSONDecodeError:
            await ws.send_text(json.dumps({"type": "error", "code": "INVALID_JSON"}))
            await ws.close(code=4001)
            await limiter.release(client_ip)
            return

        if not isinstance(auth_msg, dict) or auth_msg.get("type") != "auth":
            await ws.send_text(json.dumps({"type": "error", "code": "AUTH_REQUIRED"}))
            await ws.close(code=4001)
            await limiter.release(client_ip)
            return

        payload = _validate_ws_token(auth_msg.get("token", ""))
        if not payload:
            await ws.send_text(
                json.dumps({"type": "error", "code": "AUTH_FAILED", "message": "Invalid or expired token"})
            )
            await ws.close(code=4001)
            await limiter.release(client_ip)
            return

        user_id = str(payload.get("sub", "unknown"))
        await ws.send_text(json.dumps({"type": "auth_ok", "user_id": user_id}))

        # The limiter slot is released on every exit from here on, including a
        # failure to register the connection. The old code leaked the slot when
        # registration raised.
        try:
            await _manager.connect(ws, already_accepted=True)
            # Send immediate snapshot on connect
            snapshot = chart_engine.get_snapshot()
            await _manager.send_to(ws, snapshot)

            heartbeat_task = _spawn(_heartbeat_loop(ws))
            try:
                while True:
                    try:
                        raw = await asyncio.wait_for(ws.receive_text(), timeout=60.0)
                        msg = json.loads(raw)
                        await _handle_client_message(ws, msg, chart_engine)
                    except TimeoutError:
                        # Client silent for 60s — send ping
                        await _manager.send_to(ws, {"type": "ping", "ts": int(time.time() * 1000)})
                    except WebSocketDisconnect:
                        break
                    except json.JSONDecodeError:
                        await _manager.send_to(ws, {"type": "error", "message": "Invalid JSON"})
            finally:
                heartbeat_task.cancel()
                await _manager.disconnect(ws)
        finally:
            await limiter.release(client_ip)

    logger.info("Nuclear dashboard routes mounted: /ws/nuclear, /api/nuclear/*")


# ─────────────────────────────────────────────────────────────────────────────
# Client message handler
# ─────────────────────────────────────────────────────────────────────────────


async def _handle_client_message(
    ws: WebSocket, msg: dict[str, Any], engine: NuclearAIChartEngine
) -> None:
    if not isinstance(msg, dict):
        # Valid JSON that is not an object (an array, a number, a string) used
        # to raise AttributeError here and drop the session.
        await _manager.send_to(
            ws, {"type": "error", "code": "INVALID_MESSAGE", "message": "Message must be a JSON object"}
        )
        return

    msg_type = msg.get("type", "")

    if msg_type == "ping":
        await _manager.send_to(ws, {"type": "pong", "ts": int(time.time() * 1000)})

    elif msg_type == "subscribe":
        # Acknowledge subscription — actual data flows via broadcast
        channels = msg.get("channels", [])
        await _manager.send_to(
            ws,
            {
                "type": "subscribed",
                "channels": channels,
                "ts": int(time.time() * 1000),
            },
        )

    elif msg_type == "inject_event":
        text = msg.get("text", "")
        try:
            vol = float(msg.get("vol", 1.0))
            sentiment = float(msg.get("sentiment", 0.0))
        except (TypeError, ValueError):
            await _manager.send_to(
                ws, {"type": "error", "code": "BAD_NUMERIC", "message": "vol and sentiment must be numbers"}
            )
            return
        if not math.isfinite(vol) or not math.isfinite(sentiment):
            await _manager.send_to(
                ws, {"type": "error", "code": "BAD_NUMERIC", "message": "vol and sentiment must be finite"}
            )
            return
        if not isinstance(text, str):
            await _manager.send_to(ws, {"type": "error", "code": "BAD_TEXT", "message": "text must be a string"})
            return
        if text:
            result = engine.inject_news_event(text, vol, sentiment)
            await _manager.send_to(
                ws,
                {
                    "type": "event_scored",
                    "result": result,
                    "ts": int(time.time() * 1000),
                },
            )

    elif msg_type == "get_snapshot":
        snapshot = engine.get_snapshot()
        await _manager.send_to(ws, snapshot)

    elif msg_type == "get_history":
        try:
            n = int(msg.get("n", 20))
        except (TypeError, ValueError):
            await _manager.send_to(ws, {"type": "error", "code": "BAD_NUMERIC", "message": "n must be an integer"})
            return
        try:
            from brain.nuclear_supervisor import get_nuclear_supervisor

            history = get_nuclear_supervisor().get_event_history(n)
        except ImportError:
            history = []
        await _manager.send_to(
            ws,
            {
                "type": "nuclear_history",
                "events": history,
                "ts": int(time.time() * 1000),
            },
        )


# ─────────────────────────────────────────────────────────────────────────────
# Heartbeat loop
# ─────────────────────────────────────────────────────────────────────────────


async def _heartbeat_loop(ws: WebSocket) -> None:
    while True:
        await asyncio.sleep(HEARTBEAT_INTERVAL_S)
        try:
            await ws.send_text(
                json.dumps(
                    {
                        "type": "heartbeat",
                        "ts": int(time.time() * 1000),
                    }
                )
            )
        except Exception:  # nosec B110
            break


# ─────────────────────────────────────────────────────────────────────────────
# Standalone server entry point
# ─────────────────────────────────────────────────────────────────────────────


def create_standalone_app() -> FastAPI:
    """Create a standalone FastAPI app for the nuclear WebSocket server."""
    if not _FASTAPI_AVAILABLE:
        raise RuntimeError("FastAPI is required for standalone mode")

    app = FastAPI(title="HOPEFX Nuclear Dashboard WS", version="1.0.0")
    _ws_origins = [
        o.strip()
        for o in os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:3000").split(",")
        if o.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_ws_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    engine = get_chart_engine()
    mount_nuclear_routes(app, engine)

    @app.on_event("startup")
    async def _startup() -> None:
        _spawn(engine.start())
        logger.info("Nuclear chart engine started on app startup.")

    @app.on_event("shutdown")
    async def _shutdown() -> None:
        await engine.stop()

    return app


if __name__ == "__main__":
    import uvicorn

    logging.basicConfig(level=logging.INFO)
    standalone_app = create_standalone_app()
    uvicorn.run(standalone_app, host="0.0.0.0", port=NUCLEAR_WS_PORT, log_level="info")  # nosec B104 - container/K8s deployment requires 0.0.0.0
