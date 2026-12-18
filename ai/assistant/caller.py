# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The signed-in user, as the AI assistant's tools reach the platform.

Owner requirement for chat tools (Tier 3.1, 2026-10-02): every tool goes
through *the exact same authenticated API endpoints and risk gates a human user
hits* — never a shortcut. So a tool does not read ``app_state`` or call a
manager directly. It issues an HTTP request, in-process, to the running app,
carrying the user's own access token: the full middleware stack, the route's
own auth dependency, its plan gate and its rate limit all apply, exactly as
they would to that user's browser.

**Where the credential comes from is the security property.** The chat route
binds a :class:`UserCaller` for the duration of one turn from the request it
is serving (:func:`from_request`). A model never supplies, sees or chooses a
credential: tool parameters come from the model, the caller comes from the
route, and the two never meet. A tool invoked with no bound caller — by the
health sweep, a scheduled job, a test — refuses.

Tools run in a worker thread (``ai.agent.loop.run_loop`` is synchronous) while
the app runs on the event loop, so :meth:`UserCaller.get` schedules the request
onto that loop and waits for it.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import json
import logging
from collections.abc import Iterator
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

#: Seconds one tool's HTTP request may take. The chat turn has its own,
#: larger timeout around the whole loop.
REQUEST_TIMEOUT_S = 20.0

#: Maximum serialized JSON characters returned from a single tool GET call.
#: Prevents oversized endpoints from flooding the assistant context window.
MAX_RESPONSE_CHARS = 65_536

_CURRENT: ContextVar[UserCaller | None] = ContextVar("hopefx_assistant_caller", default=None)


@dataclass(frozen=True)
class UserCaller:
    """One user's identity for the length of one chat turn."""

    app: Any
    token: str
    subject: str
    client_host: str
    loop: asyncio.AbstractEventLoop | None

    def get(self, path: str, params: dict[str, Any] | None = None) -> tuple[int, Any]:
        """``GET path`` as this user. Returns (status, parsed JSON or text).

        Must be called off the event loop (from the tool worker thread):
        waiting on the loop from the loop would deadlock, so that is refused.
        """
        if self.loop is None or self.app is None:
            raise RuntimeError("no running app is bound to this caller")
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self.loop:
            raise RuntimeError("UserCaller.get must run off the event loop (tools run in a worker thread)")
        future = asyncio.run_coroutine_threadsafe(self._aget(path, params or {}), self.loop)
        try:
            return future.result(timeout=REQUEST_TIMEOUT_S + 5.0)
        except concurrent.futures.TimeoutError:
            # Stopping the worker's wait is not enough: request cancellation on
            # the event loop so the in-process HTTP task does not keep running.
            future.cancel()
            raise

    async def _aget(self, path: str, params: dict[str, Any]) -> tuple[int, Any]:
        import httpx

        transport = httpx.ASGITransport(app=self.app, client=(self.client_host or "assistant-tool", 0))
        async with httpx.AsyncClient(
            transport=transport, base_url="http://assistant.internal", timeout=REQUEST_TIMEOUT_S
        ) as client:
            response = await client.get(path, params=params, headers={"Authorization": f"Bearer {self.token}"})
        try:
            body: Any = response.json()
            try:
                serialized = json.dumps(body, default=str, ensure_ascii=False)
            except (TypeError, ValueError):
                serialized = str(body)
            if len(serialized) > MAX_RESPONSE_CHARS:
                body = {
                    "_truncated": True,
                    "original_chars": len(serialized),
                    "max_chars": MAX_RESPONSE_CHARS,
                    "preview": serialized[:MAX_RESPONSE_CHARS],
                }
        except ValueError:
            body = response.text[:2000]
        return response.status_code, body


def current() -> UserCaller | None:
    """The caller bound for this turn, or None."""
    return _CURRENT.get()


@contextlib.contextmanager
def bound(caller: UserCaller | None) -> Iterator[None]:
    """Bind `caller` for the enclosed block (and threads started from it)."""
    token = _CURRENT.set(caller)
    try:
        yield
    finally:
        _CURRENT.reset(token)


def from_request(request: Any, subject: str) -> UserCaller | None:
    """A caller for the user `request` authenticated as, or None.

    The token is read exactly where ``api.auth.get_current_user`` reads it —
    the bearer header, then the ``hopefx_access_token`` cookie — so the tool's
    request authenticates as the same person the chat route just did. None
    when there is no token (tools are then not offered for the turn).
    """
    if request is None:
        return None
    try:
        header = request.headers.get("authorization") or ""
        token = header[7:].strip() if header.lower().startswith("bearer ") else ""
        if not token:
            token = request.headers.get("x-access-token") or ""
        if not token:
            token = request.cookies.get("hopefx_access_token") or ""
        if not token:
            return None
        client = getattr(request, "client", None)
        return UserCaller(
            app=request.app,
            token=token,
            subject=subject,
            client_host=getattr(client, "host", "") or "",
            loop=asyncio.get_running_loop(),
        )
    except Exception as exc:  # tools are an addition to chat, never a reason it fails
        logger.warning("ai.assistant.caller: could not bind the user for tools (%s)", type(exc).__name__)
        return None


__all__ = ["REQUEST_TIMEOUT_S", "UserCaller", "bound", "current", "from_request"]
