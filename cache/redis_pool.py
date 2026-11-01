# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
cache/redis_pool.py
===================
Centralised Redis connection-pool singleton.

Why a singleton pool?
---------------------
Creating a new ``redis.Redis`` instance per request allocates a new TCP socket
each time.  Under load this exhausts file descriptors and adds 10-50 ms of
TCP handshake latency per operation.  A ``ConnectionPool`` keeps a bounded set
of persistent connections and reuses them across threads.

Usage
-----
    from cache.redis_pool import get_redis_pool, get_sync_client, get_async_client

    # Synchronous (threaded) code
    r = get_sync_client()
    r.set("key", "value", ex=60)

    # Asynchronous code (FastAPI / asyncio)
    r = await get_async_client()
    await r.set("key", "value", ex=60)

Configuration (environment variables)
--------------------------------------
REDIS_URL          — Full Redis URL (default: redis://localhost:6379/0)
REDIS_MAX_CONNECTIONS   — Pool upper bound (default: 50)
REDIS_SOCKET_TIMEOUT    — Socket read/write timeout in seconds (default: 5)
REDIS_SOCKET_CONNECT_TIMEOUT — Socket connect timeout in seconds (default: 3)
REDIS_SOCKET_KEEPALIVE  — Enable TCP keepalive (default: true)
REDIS_HEALTH_CHECK_INTERVAL — Seconds between health pings (default: 30)
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
from importlib import import_module
from typing import Any

from utils.redaction import redact_url

logger = logging.getLogger(__name__)

ConnectionPool: Any
Redis: Any
try:
    redis_module = import_module("redis")
    ConnectionPool = redis_module.ConnectionPool
    Redis = redis_module.Redis
    SYNC_REDIS_AVAILABLE = True
except (ImportError, AttributeError):  # pragma: no cover
    SYNC_REDIS_AVAILABLE = False
    ConnectionPool = None
    Redis = None

aioredis: Any
try:
    aioredis = import_module("redis.asyncio")
    ASYNC_REDIS_AVAILABLE = True
except ImportError:  # pragma: no cover
    ASYNC_REDIS_AVAILABLE = False
    aioredis = None

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


def _resolve_redis_url() -> str:
    """
    Resolve the Redis URL, applying TLS enforcement when IS_FORCE_TLS or
    REDIS_FORCE_TLS is set.  IS_FORCE_TLS takes precedence.
    """
    url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    _is_force = os.getenv("IS_FORCE_TLS", "").lower()
    _redis_force = os.getenv("REDIS_FORCE_TLS", "false").lower()
    force_tls = (_is_force == "true") or (_redis_force == "true")
    if force_tls and url.startswith("redis://"):
        url = "rediss://" + url[len("redis://") :]
        logger.info("Redis pool: IS_FORCE_TLS/REDIS_FORCE_TLS=true — upgraded URL to rediss://")
    return url


_REDIS_URL: str = _resolve_redis_url()
_MAX_CONNECTIONS: int = int(os.getenv("REDIS_MAX_CONNECTIONS", "50"))
_SOCKET_TIMEOUT: float = float(os.getenv("REDIS_SOCKET_TIMEOUT", "1.0"))
_SOCKET_CONNECT_TIMEOUT: float = float(os.getenv("REDIS_SOCKET_CONNECT_TIMEOUT", "0.5"))
_KEEPALIVE: bool = os.getenv("REDIS_SOCKET_KEEPALIVE", "true").lower() in ("true", "1", "yes")
_HEALTH_CHECK_INTERVAL: int = int(os.getenv("REDIS_HEALTH_CHECK_INTERVAL", "30"))

# ---------------------------------------------------------------------------
# Singleton state
# _lock guards sync-path singletons (_sync_pool, _sync_client) — only ever
# acquired from synchronous code, so threading.Lock is correct.
# _async_lock guards _async_client — acquired only from async coroutines, so
# asyncio.Lock must be used to avoid blocking the event loop.
# ---------------------------------------------------------------------------

_lock: threading.Lock = threading.Lock()
# _async_lock is created lazily on first use so it is always bound to the
# running event loop.  Creating asyncio.Lock() at module level before an
# event loop is running causes DeprecationWarning on Python 3.10+ and
# RuntimeError on Windows with ProactorEventLoop.
_async_lock: asyncio.Lock | None = None
_sync_pool: Any | None = None
_sync_client: Any | None = None
_async_client: Any | None = None


def _get_async_lock() -> asyncio.Lock:
    """Return the async lock, creating it lazily inside the running event loop."""
    global _async_lock
    if _async_lock is None:
        _async_lock = asyncio.Lock()
    return _async_lock


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def get_redis_pool() -> Any:
    """
    Return the process-wide synchronous Redis ``ConnectionPool``, creating it
    on first call.

    Raises:
        RuntimeError: If the ``redis`` package is not installed.
    """
    global _sync_pool
    if not SYNC_REDIS_AVAILABLE:
        raise RuntimeError("redis package not installed.  Fix with: pip install 'redis[hiredis]>=4.2'")
    if _sync_pool is not None:
        return _sync_pool
    with _lock:
        if _sync_pool is None:
            _sync_pool = ConnectionPool.from_url(
                redis_url_with_password(_REDIS_URL),
                max_connections=_MAX_CONNECTIONS,
                socket_timeout=_SOCKET_TIMEOUT,
                socket_connect_timeout=_SOCKET_CONNECT_TIMEOUT,
                socket_keepalive=_KEEPALIVE,
                health_check_interval=_HEALTH_CHECK_INTERVAL,
                decode_responses=False,
            )
            logger.info(
                "Redis connection pool created: url=%s max_connections=%d",
                redact_url(_REDIS_URL),
                _MAX_CONNECTIONS,
            )
    return _sync_pool


def get_sync_client() -> Any:
    """
    Return a synchronous ``redis.Redis`` client backed by the shared pool.

    The client is a process-wide singleton — it is safe to share across
    threads because the underlying ``ConnectionPool`` serialises checkouts.

    Raises:
        RuntimeError: If the ``redis`` package is not installed.
    """
    global _sync_client
    if _sync_client is not None:
        return _sync_client
    # Build the pool first (acquires _lock internally), then create the client
    # under _lock.  Calling get_redis_pool() outside the lock avoids a
    # re-entrant deadlock: get_redis_pool() also acquires _lock, and
    # threading.Lock is not re-entrant.
    pool = get_redis_pool()
    with _lock:
        if _sync_client is None:
            _sync_client = Redis(connection_pool=pool)
            logger.debug("Shared sync Redis client created from pool")
    return _sync_client


async def get_async_client() -> Any:
    """
    Return an async ``redis.asyncio.Redis`` client backed by its own pool.

    A new client is created the first time this coroutine is awaited; the
    same client is reused afterwards.

    Raises:
        RuntimeError: If the ``redis`` package is not installed.
    """
    global _async_client
    if not ASYNC_REDIS_AVAILABLE:
        raise RuntimeError("redis[asyncio] not installed.  Fix with: pip install 'redis[hiredis]>=4.2'")
    if _async_client is not None:
        return _async_client
    async with _get_async_lock():
        if _async_client is None:
            _async_client = aioredis.from_url(
                redis_url_with_password(_REDIS_URL),
                max_connections=_MAX_CONNECTIONS,
                socket_timeout=_SOCKET_TIMEOUT,
                socket_connect_timeout=_SOCKET_CONNECT_TIMEOUT,
                socket_keepalive=_KEEPALIVE,
                health_check_interval=_HEALTH_CHECK_INTERVAL,
                decode_responses=False,
            )
            logger.debug("Shared async Redis client created from pool")
    return _async_client


def reset_pool() -> None:
    """
    Tear down and reset the connection pool (used in tests and graceful
    shutdown paths).  All existing connections are closed.
    """
    global _sync_pool, _sync_client, _async_client, _async_lock
    with _lock:
        if _sync_pool is not None:
            try:
                _sync_pool.disconnect()
            except Exception as exc:  # pragma: no cover
                logger.debug("Pool disconnect error: %s", exc)
        _sync_pool = None
        _sync_client = None
        _async_client = None
        _async_lock = None  # reset so next call creates a fresh lock in the new loop
        logger.info("Redis connection pool reset")


def pool_stats() -> dict:
    """
    Return diagnostic statistics about the current pool state.

    Returns:
        Dict with keys: ``available``, ``in_use``, ``max_connections``,
        ``url``, ``pool_created``.  All counts are 0 when the pool has not
        yet been initialised.
    """
    if _sync_pool is None:
        return {
            "pool_created": False,
            "available": 0,
            "in_use": 0,
            "max_connections": _MAX_CONNECTIONS,
            "url": _REDIS_URL,
        }
    # ConnectionPool exposes _created_connections and _available_connections
    # as implementation details — access defensively.
    created = getattr(_sync_pool, "_created_connections", 0)
    available_set: Any = getattr(_sync_pool, "_available_connections", set())
    available = len(available_set) if hasattr(available_set, "__len__") else 0
    return {
        "pool_created": True,
        "available": available,
        "in_use": created - available,
        "max_connections": _MAX_CONNECTIONS,
        "url": _REDIS_URL,
    }


import contextlib
from redis_url import redis_url_with_password


@contextlib.contextmanager
def borrow_client():
    """
    Context manager that yields a healthy synchronous Redis client.

    On entry a PING is issued to verify the connection is alive.  If the
    ping fails the pool is reset and a fresh client is created so the caller
    never receives a stale/broken connection.

    Usage::

        with borrow_client() as r:
            r.set("key", "value", ex=60)

    Raises:
        RuntimeError: If the ``redis`` package is not installed.
        redis.exceptions.ConnectionError: If Redis is unreachable after reset.
    """
    client = get_sync_client()
    try:
        client.ping()
    except Exception as exc:
        logger.warning(
            "Redis health ping failed on borrow (%s) — resetting pool and retrying.",
            exc,
        )
        reset_pool()
        client = get_sync_client()
        # Let a second failure propagate — the caller should handle it.
        client.ping()
    yield client


async def borrow_async_client():
    """
    Async context manager that yields a healthy async Redis client.

    Issues an async PING on borrow; resets the pool and retries once on
    failure so callers never receive a stale connection.

    Usage::

        async with borrow_async_client() as r:
            await r.set("key", "value", ex=60)

    Raises:
        RuntimeError: If the ``redis`` package is not installed.
    """
    client = await get_async_client()
    try:
        await client.ping()
    except Exception as exc:
        logger.warning(
            "Async Redis health ping failed on borrow (%s) — resetting pool and retrying.",
            exc,
        )
        reset_pool()
        client = await get_async_client()
        await client.ping()
    return client
