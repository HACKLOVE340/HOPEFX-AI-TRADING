# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications

"""
core/event_bus.py
=================
Redis-backed async pub/sub event bus.

Channels
--------
  hopefx:tick      — raw market tick (bid/ask/timestamp)
  hopefx:signal    — ML/RL trade signal (direction, confidence)
  hopefx:order     — order request / fill confirmation
  hopefx:breach    — risk breach / kill event

Design
------
- All messages are JSON-serialised dicts with a mandatory 'type' key.
- publish() retries up to MAX_RETRIES times with exponential back-off.
- subscribe() yields decoded dicts; reconnects automatically on Redis drop.
- A lightweight in-process fallback (asyncio.Queue) activates when Redis
  is unreachable so the rest of the system keeps running in degraded mode.
- Legacy in-memory MemoryMappedEventStore and DomainEvent are preserved
  below for backward compatibility with existing callers.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import logging
import mmap
import os
import struct
import threading
import time
from collections import defaultdict
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO, ClassVar, Protocol, cast

from redis_url import inject_redis_password, redis_url_with_password

UTC = timezone.utc

aioredis: Any = None
_redis_exc: Any = None
try:
    aioredis = importlib.import_module("redis.asyncio")  # redis-py >= 4.2
    _redis_exc = importlib.import_module("redis.exceptions")
    _REDIS_ASYNCIO_AVAILABLE = True
except (ImportError, AttributeError):
    _REDIS_ASYNCIO_AVAILABLE = False

logger = logging.getLogger(__name__)

# ── channel names ─────────────────────────────────────────────────────────────
# Core trading channels
CH_TICK = "hopefx:tick"  # raw market tick (bid/ask/timestamp)
CH_SIGNAL = "hopefx:signal"  # ML/RL trade signal (direction, confidence)
CH_ORDER = "hopefx:order"  # order request / fill confirmation
CH_BREACH = "hopefx:breach"  # risk breach / kill event

# Market microstructure channels (ws_live chart-bot)
CH_MICROSTRUCTURE = "hopefx:microstructure"  # L2 order book snapshot
CH_VOLUME_DELTA = "hopefx:volume_delta"  # cumulative delta bar

# Risk & equity channels
CH_RISK_UPDATE = "hopefx:risk_update"  # risk engine snapshot
CH_EQUITY_UPDATE = "hopefx:equity_update"  # account equity snapshot

# News & sentiment channels
CH_NEWS_ITEM = "hopefx:news_item"  # single news article
CH_SENTIMENT = "hopefx:sentiment"  # sentiment signal + recent articles

# System / admin channels
CH_SYSTEM = "hopefx:system"  # system-level events (halt, maintenance)
CH_HEARTBEAT = "hopefx:heartbeat"  # liveness heartbeat

# Convenience groupings
MARKET_CHANNELS = (CH_TICK, CH_MICROSTRUCTURE, CH_VOLUME_DELTA)
TRADING_CHANNELS = (CH_SIGNAL, CH_ORDER, CH_BREACH)
ACCOUNT_CHANNELS = (CH_RISK_UPDATE, CH_EQUITY_UPDATE)
INFO_CHANNELS = (CH_NEWS_ITEM, CH_SENTIMENT)
SYSTEM_CHANNELS = (CH_SYSTEM, CH_HEARTBEAT)

ALL_CHANNELS = (
    CH_TICK,
    CH_SIGNAL,
    CH_ORDER,
    CH_BREACH,
    CH_MICROSTRUCTURE,
    CH_VOLUME_DELTA,
    CH_RISK_UPDATE,
    CH_EQUITY_UPDATE,
    CH_NEWS_ITEM,
    CH_SENTIMENT,
    CH_SYSTEM,
    CH_HEARTBEAT,
)

# ── retry / back-off config ───────────────────────────────────────────────────
MAX_RETRIES: int = 5
BASE_BACKOFF_S: float = 0.25  # first retry after 250 ms
# While degraded, the bus re-attempts Redis at most this often. Before this, a single
# failed startup ping left publish() and subscribe() on the in-process fallback for the
# life of the process, even after Redis came back.
RECOVER_INTERVAL_S: float = 5.0
MAX_BACKOFF_S: float = 30.0  # cap at 30 s


# ─────────────────────────────────────────────────────────────────────────────
# Legacy domain model (kept for backward compatibility)
# ─────────────────────────────────────────────────────────────────────────────


@dataclass
class DomainEvent:
    """Compact event envelope used by the legacy in-memory store."""

    timestamp: int
    event_type: int
    source: str
    payload: bytes
    priority: int = 5

    _TYPE_CODES: ClassVar[dict[str, int] | None] = None

    @classmethod
    def _codes(cls) -> dict[str, int]:
        if cls._TYPE_CODES is None:
            cls._TYPE_CODES = {
                "PRICE_UPDATE": 1,
                "SIGNAL_GENERATED": 2,
                "ORDER_SUBMITTED": 3,
                "ORDER_FILLED": 4,
                "POSITION_OPENED": 5,
                "POSITION_CLOSED": 6,
                "RISK_VIOLATION": 7,
                "KILL_SWITCH": 8,
                "REGIME_CHANGE": 9,
                "COMPOSITE_SIGNAL": 10,
                "HEARTBEAT": 11,
                # New event types aligned with Redis channels
                "TICK": 12,
                "SIGNAL": 13,
                "ORDER": 14,
                "BREACH": 15,
            }
        return cls._TYPE_CODES

    @classmethod
    def create(
        cls,
        event_type: str,
        source: str,
        data: dict[str, Any],
        priority: int = 5,
    ) -> DomainEvent:
        try:
            lz4_frame = importlib.import_module("lz4.frame")
            msgpack = importlib.import_module("msgpack")

            packed = msgpack.packb(data, use_bin_type=True)
            payload = lz4_frame.compress(packed)
        except ImportError:
            payload = json.dumps(data).encode()
        return cls(
            timestamp=int(datetime.now(UTC).timestamp() * 1e9),
            event_type=cls._codes().get(event_type, 99),
            source=source,
            payload=payload,
            priority=priority,
        )

    def decode(self) -> dict[str, Any]:
        try:
            lz4_frame = importlib.import_module("lz4.frame")
            msgpack = importlib.import_module("msgpack")

            decoded: Any = msgpack.unpackb(lz4_frame.decompress(self.payload), raw=False)
        except Exception:
            decoded = json.loads(self.payload.decode())
        if isinstance(decoded, dict):
            return decoded
        raise ValueError("Decoded event payload must be a dictionary")


class MemoryMappedEventStore:
    """Persistent event store backed by memory-mapped files (legacy)."""

    def __init__(self, base_path: str = "data/events/", max_file_size: int = 1_073_741_824) -> None:
        self.base_path = base_path
        self.max_file_size = max_file_size
        self.current_file: BinaryIO | None = None
        self.current_mmap: mmap.mmap | None = None
        self.current_offset = 0
        self.file_counter = 0
        self._lock = threading.RLock()
        self._index: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self._sequence = 0
        Path(base_path).mkdir(parents=True, exist_ok=True)
        self._rotate_file()

    def _rotate_file(self) -> None:
        if self.current_mmap:
            self.current_mmap.flush()
            self.current_mmap.close()
            if self.current_file is not None:
                self.current_file.close()
        filename = f"{self.base_path}events_{self.file_counter:06d}.bin"
        self.file_counter += 1
        with Path(filename).open("wb") as f:
            f.write(b"\x00" * self.max_file_size)
        current_file = Path(filename).open("r+b")  # noqa: SIM115 — kept open for mmap lifetime
        self.current_file = current_file
        self.current_mmap = mmap.mmap(current_file.fileno(), self.max_file_size)
        self.current_offset = 0

    def append(self, event: DomainEvent) -> int:
        with self._lock:
            self._sequence += 1
            src_bytes = event.source.encode()
            header = struct.pack(">QQH", self._sequence, event.timestamp, event.event_type)
            header += struct.pack("B", len(src_bytes)) + src_bytes
            header += struct.pack(">I", len(event.payload))
            record = header + event.payload
            if self.current_offset + len(record) > self.max_file_size:
                self._rotate_file()
            current_mmap = self.current_mmap
            if current_mmap is None:
                raise RuntimeError("Event store mmap is not open")
            current_mmap[self.current_offset : self.current_offset + len(record)] = record
            self.current_offset += len(record)
            self._index[event.source].append((self.file_counter - 1, self.current_offset - len(record)))
            return self._sequence

    def query(
        self,
        source: str | None = None,
        event_type: int | None = None,
        limit: int = 1000,
    ) -> list[DomainEvent]:
        results: list[DomainEvent] = []
        sources = [source] if source else list(self._index.keys())
        for src in sources:
            for file_num, offset in self._index[src][-limit:]:
                event = self._read_at(file_num, offset)
                if event and (not event_type or event.event_type == event_type):
                    results.append(event)
        return sorted(results, key=lambda e: e.timestamp)[:limit]

    def _read_at(self, file_num: int, offset: int) -> DomainEvent | None:
        filename = f"{self.base_path}events_{file_num:06d}.bin"
        if not Path(filename).exists():
            return None
        with Path(filename).open("rb") as f:
            f.seek(offset)
            header = f.read(19)
            if len(header) < 19:
                return None
            _, ts, evt_type = struct.unpack(">QQH", header[:18])
            src_len = header[18]
            src = f.read(src_len).decode()
            payload_len = struct.unpack(">I", f.read(4))[0]
            payload = f.read(payload_len)
            return DomainEvent(timestamp=ts, event_type=evt_type, source=src, payload=payload)


# ─────────────────────────────────────────────────────────────────────────────
# In-process fallback bus (active when Redis is unreachable)
# ─────────────────────────────────────────────────────────────────────────────
# Module-level constant so the maxsize is evaluated once at import time,
# not re-read from the environment on every subscribe() call.
_LOCAL_QUEUE_MAXSIZE: int = int(os.environ.get("EVENT_BUS_LOCAL_QUEUE_MAXSIZE", "10000"))


# Prometheus counter for fallback queue drops (optional — degrades gracefully)
class _CounterLike(Protocol):
    def labels(self, **labels: str) -> _CounterLike: ...

    def inc(self, amount: float = 1) -> None: ...


_EVENT_BUS_QUEUE_DROPS: _CounterLike
try:
    from prometheus_client import Counter as _PCounter

    _EVENT_BUS_QUEUE_DROPS = _PCounter(
        "hopefx_event_bus_queue_drops_total",
        "Messages dropped from the in-process fallback queue when full",
        ["channel"],
    )
except Exception:  # pragma: no cover

    class _NoopCounter:
        def labels(self, **_kw: Any) -> _NoopCounter:
            return self

        def inc(self, _n: float = 1) -> None:
            pass

    _EVENT_BUS_QUEUE_DROPS = _NoopCounter()


class _LocalBus:
    """
    asyncio.Queue-based fallback for when Redis is unavailable.

    Handlers registered via subscribe_local() receive every published message
    on their channel without going through Redis.
    """

    def __init__(self) -> None:
        # Pre-populate all known channels so callers can subscribe before
        # the first publish without triggering a KeyError.
        self._handlers: dict[str, list[Callable[[dict[str, Any]], Any]]] = {ch: [] for ch in ALL_CHANNELS}

    def subscribe_local(self, channel: str, handler: Callable[[dict[str, Any]], Any]) -> None:
        """Register a handler for a channel. Idempotent — duplicate handlers are not added."""
        handlers = self._handlers.setdefault(channel, [])
        if handler not in handlers:
            handlers.append(handler)

    def unsubscribe_local(self, channel: str, handler: Callable[[dict[str, Any]], Any]) -> None:
        """Remove a previously registered handler. No-op if handler is not registered."""
        import contextlib

        with contextlib.suppress(ValueError):
            self._handlers.get(channel, []).remove(handler)

    def clear_channel(self, channel: str) -> None:
        """Remove all handlers for a channel (e.g. on reconnect to avoid duplicates)."""
        self._handlers[channel] = []

    async def publish_local(self, channel: str, message: dict[str, Any]) -> None:
        """
        Dispatch *message* to every handler registered on *channel*.

        Per-handler isolation: an exception in one handler is caught, logged,
        and does NOT prevent subsequent handlers from receiving the message.
        This is the core guarantee — a misbehaving subscriber cannot kill the bus.
        """
        for handler in list(self._handlers.get(channel, [])):
            try:
                result = handler(message)
                if asyncio.iscoroutine(result):
                    await result
            except asyncio.CancelledError:
                # Propagate cancellation — do not swallow it.
                raise
            except Exception as exc:
                # Log with full traceback so the root cause is visible in logs.
                # The bus continues delivering to remaining handlers.
                logger.exception(
                    "LocalBus: handler %r raised on channel %s — skipping this handler. Error: %s",
                    getattr(handler, "__qualname__", repr(handler)),
                    channel,
                    exc,
                )


_local_bus = _LocalBus()


# ─────────────────────────────────────────────────────────────────────────────
# Redis connection factory
# ─────────────────────────────────────────────────────────────────────────────


def _make_redis() -> Any:
    """
    Create a Redis client — Sentinel-aware.

    If REDIS_SENTINEL_HOSTS is set, connects via Sentinel for HA.
    Falls back to REDIS_URL for single-node / dev environments.
    """
    sentinel_hosts_str = os.environ.get("REDIS_SENTINEL_HOSTS", "").strip()
    password = os.environ.get("REDIS_PASSWORD", "") or None
    master_name = os.environ.get("REDIS_SENTINEL_MASTER", "hopefx-master")

    if sentinel_hosts_str:
        try:
            from redis.asyncio.sentinel import Sentinel as _Sentinel  # pylint: disable=no-name-in-module

            hosts = []
            for _entry in sentinel_hosts_str.split(","):
                entry = _entry.strip()
                if ":" in entry:
                    h, p = entry.rsplit(":", 1)
                    hosts.append((h.strip(), int(p.strip())))
                else:
                    hosts.append((entry, 26379))

            sentinel_factory = cast(Any, _Sentinel)
            sentinel = sentinel_factory(
                hosts,
                sentinel_kwargs={"password": password, "socket_timeout": 0.5},
                password=password,
                socket_timeout=1.0,
                decode_responses=True,
            )
            logger.info("EventBus: using Redis Sentinel (master=%s)", master_name)
            return sentinel.master_for(master_name)
        except Exception as exc:
            logger.warning("EventBus: Sentinel init failed (%s) — falling back to REDIS_URL", exc)

    url = os.environ.get("REDIS_URL", "redis://localhost:6379/0")

    # Inject REDIS_PASSWORD into the URL when it is not already embedded.
    # from_url() only picks up credentials that are part of the URL string;
    # a standalone REDIS_PASSWORD env var is ignored on the standard path
    # (unlike the Sentinel path above which passes password= explicitly).
    # We only inject when the URL has no userinfo component to avoid
    # overwriting credentials that were intentionally embedded in REDIS_URL.
    # Shared helper: the inline version raised ValueError on an empty or
    # schemeless REDIS_URL instead of degrading.
    url = inject_redis_password(url, password)

    # socket_timeout=None: pub/sub connections must not time out on idle channels.
    # socket_connect_timeout=5: fail fast if Redis is unreachable at connect time.
    return aioredis.from_url(
        redis_url_with_password(url),
        decode_responses=True,
        socket_connect_timeout=0.5,
        socket_timeout=None,
    )


def _make_redis_pubsub() -> Any:
    """Create a dedicated Redis client for pub/sub subscriptions.

    Identical to _make_redis() — kept as a separate factory so callers can
    be replaced independently if pubsub-specific tuning is needed later.
    socket_timeout=None is intentional: listen() must block indefinitely.
    """
    return _make_redis()


#: Poll window for one pubsub read. The read runs in its own task (see
#: ``_poll_pubsub_once``) so this window bounds a poll, not the subscription.
_POLL_TIMEOUT_S = 1.0
#: Slack added on top of the poll window before a poll is declared hung. A
#: client that neither returns nor raises must not park a subscription, and a
#: hung poll is a transport failure, not a quiet channel.
_POLL_HARD_CAP_SLACK_S = 5.0
#: Yield between empty polls, for clients that return ``None`` immediately.
#: The poll itself is what normally costs the wait.
_IDLE_POLL_SLEEP_S = 0.01
#: Reconnect policy for the Redis transport. Module-level (rather than locals
#: inside the transport loop) so a test can shrink the budget and still exercise
#: the REAL breaker: a breaker that can only be exercised by waiting out its
#: production backoff is a breaker nobody exercises.
_RECONNECT_MAX_ATTEMPTS = 10
_RECONNECT_BASE_S = 1.0
_RECONNECT_MAX_S = 60.0
#: Bounded teardown budget for one pubsub connection. Never await a dead
#: connection without a deadline — the cancellation path must always finish.
_PUBSUB_RELEASE_TIMEOUT_S = 2.0


class PubsubPollHungError(RuntimeError):
    """A pubsub poll neither returned nor raised inside its hard cap.

    Distinct from an idle poll (which is normal) and from a transport error
    (which redis-py reports): this is a client that stopped answering, so the
    subscription must go through the reconnect path rather than wait forever.
    """


def _consume_task_exception(task: asyncio.Future[Any]) -> None:
    """Mark a finished task's exception as retrieved so it is never logged as unhandled."""
    if not task.cancelled():
        task.exception()


async def _poll_pubsub_once(pubsub: Any, *, timeout: float | None = None) -> Any:
    """Read one pubsub message without letting the client cancel our task.

    ``redis-py`` implements ``get_message(timeout=…)`` with a cancellation-based
    timeout: its asyncio timeout shim records ``asyncio.current_task()`` when the
    read starts and calls ``task.cancel()`` when it expires. That is safe *only*
    if the shim converts the resulting ``CancelledError`` back into a timeout on
    the way out, and it does not when the calling task is already carrying a
    pending cancellation — which is the normal state of a long-lived subscriber
    that polls back to back. The cancellation then escapes into the subscriber,
    which sees a ``CancelledError`` nobody asked for.

    Running the read in its own task makes that impossible: whatever the client
    cancels, it cancels the reader. A cancelled reader is reported as an empty
    poll, never as the end of the subscription; a real transport error is
    re-raised to the caller's reconnect logic, and a reader that exceeds the
    hard cap raises ``PubsubPollHungError``.
    """
    # Resolved at call time, not bound as a default: the poll window is a
    # tunable the tests shrink, and a default argument would freeze it.
    timeout = _POLL_TIMEOUT_S if timeout is None else timeout
    reader = asyncio.ensure_future(pubsub.get_message(ignore_subscribe_messages=True, timeout=timeout))
    reader.add_done_callback(_consume_task_exception)
    try:
        done, _pending = await asyncio.wait({reader}, timeout=timeout + _POLL_HARD_CAP_SLACK_S)
        if not done:
            raise PubsubPollHungError(f"pubsub read did not complete within {timeout + _POLL_HARD_CAP_SLACK_S:.0f}s")
        if reader.cancelled():
            # The client's own timeout cancelled the reader. That is an empty
            # poll: the subscription is still healthy.
            return None
        exc = reader.exception()
        if exc is not None:
            raise exc
        return reader.result()
    finally:
        if not reader.done():
            reader.cancel()


async def _release_pubsub(pubsub: Any) -> None:
    """Best-effort, BOUNDED teardown of a pubsub connection. Never raises.

    The cancellation path used to ``await pubsub.unsubscribe()`` directly. On a
    connection whose peer is already gone that await never completes, and
    because the cancellation had been swallowed by the same handler the task
    could not be cancelled again — shutdown blocked indefinitely (measured:
    blocked past a 120 s teardown budget). This runs the release in its own task
    and waits a bounded time; if the budget expires the release task is
    cancelled and the caller proceeds.
    """
    if pubsub is None:
        return

    async def _release() -> None:
        try:
            await pubsub.unsubscribe()
        except BaseException as exc:  # noqa: B036 - teardown must not raise, cancellation included (see docstring)
            logger.debug("EventBus: pubsub unsubscribe failed during release: %s", exc)
        close = getattr(pubsub, "aclose", None) or getattr(pubsub, "close", None)
        if close is None:
            return
        try:
            result = close()
            if asyncio.iscoroutine(result):
                await result
        except BaseException as exc:  # noqa: B036 - teardown must not raise, cancellation included (see docstring)
            logger.debug("EventBus: pubsub close failed during release: %s", exc)

    release = asyncio.ensure_future(_release())
    release.add_done_callback(_consume_task_exception)
    try:
        await asyncio.wait({release}, timeout=_PUBSUB_RELEASE_TIMEOUT_S)
    finally:
        if not release.done():
            logger.warning(
                "EventBus: pubsub release exceeded %.1fs — abandoning it on a dead connection.",
                _PUBSUB_RELEASE_TIMEOUT_S,
            )
            release.cancel()


# ─────────────────────────────────────────────────────────────────────────────
# EventBus — Redis pub/sub with retry/backoff + local fallback
# ─────────────────────────────────────────────────────────────────────────────


class EventBus:
    """
    Async Redis pub/sub event bus.

    Quick start
    -----------
    bus = EventBus()
    await bus.connect()

    await bus.publish(CH_TICK, {"type": "tick", "bid": 1923.5, "ask": 1923.7})

    async for msg in bus.subscribe(CH_SIGNAL):
        process(msg)

    await bus.close()
    """

    def __init__(self) -> None:
        self._redis: aioredis.Redis | None = None
        self._degraded: bool = False
        self._next_recover_at: float = 0.0
        self._metrics: dict[str, int] = {
            "published": 0,
            "delivered": 0,
            "errors": 0,
            "retries": 0,
        }

    # ── connection ────────────────────────────────────────────────────────────

    async def connect(self) -> None:
        """Open Redis connection; activate local fallback on failure.

        Safe to call multiple times — subsequent calls while already connected
        are no-ops. If already in degraded mode, re-attempts the connection
        silently and only logs if the state changes.
        """
        if self._redis is not None and not self._degraded:
            # Already connected — skip redundant connect attempt
            return
        try:
            self._redis = _make_redis()
            await self._redis.ping()
            if self._degraded:
                logger.info("EventBus reconnected to Redis — exiting local fallback mode.")
            else:
                logger.info("EventBus connected to Redis.")
            self._degraded = False
        except Exception as exc:
            if not self._degraded:
                # Log the warning only on the first failure, not on every
                # repeated connect() call while Redis remains unavailable.
                logger.warning(
                    "EventBus: Redis unavailable (%s) — local fallback active.",
                    exc,
                )
            self._degraded = True
            self._next_recover_at = time.monotonic() + RECOVER_INTERVAL_S
            self._ensure_recovery_task()

    def _ensure_recovery_task(self) -> None:
        """Start a background task that retries Redis while the bus is degraded.

        Recovery on demand (publish and the degraded subscribe loop) only runs when
        traffic arrives. A quiet process, for example one whose price feeds are down,
        would otherwise stay on the in-process fallback indefinitely. This task
        retries every RECOVER_INTERVAL_S and exits as soon as the bus is connected.
        """
        task = getattr(self, "_recovery_task", None)
        if task is not None and not task.done():
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return  # no running loop: publish/subscribe still recover on demand
        self._recovery_task = loop.create_task(self._recovery_loop())

    async def _recovery_loop(self) -> None:
        while self._degraded:
            await asyncio.sleep(RECOVER_INTERVAL_S)
            if not self._degraded:
                break
            self._next_recover_at = 0.0  # this attempt is due now
            await self._maybe_recover()
        logger.debug("EventBus recovery task finished (degraded=%s)", self._degraded)

    async def close(self) -> None:
        """Close Redis connection gracefully."""
        if self._redis:
            await self._redis.aclose()
            logger.info("EventBus Redis connection closed.")

    # ── publish ───────────────────────────────────────────────────────────────

    async def publish(self, channel: str, message: dict[str, Any]) -> None:
        """
        Publish a dict to a Redis channel.

        Injects the current OpenTelemetry trace context (W3C traceparent/
        tracestate) into the message payload so consumers can create child
        spans linked to the publisher's trace.

        Retries MAX_RETRIES times with exponential back-off before falling
        back to the local in-process bus.
        """
        # Inject trace context for cross-service propagation
        try:
            from tracing.setup import inject_trace_context

            trace_headers = inject_trace_context()
            if trace_headers:
                message = {**message, "_trace": trace_headers}
        except Exception as _exc:
            logger.debug("Suppressed exception: %s", _exc)

        payload = json.dumps(message)
        # NOTE: The wire format is JSON over Redis pub/sub.  For ultra-low-latency
        # paths (sub-millisecond, co-located with CME) consider upgrading to a
        # binary protocol such as MessagePack (already used in DomainEvent above)
        # or FlatBuffers/SBE, which can reduce serialisation overhead ~10×.
        # That optimisation is tracked as a future improvement.

        # Fast-path: if already in degraded mode skip Redis entirely and go
        # straight to the local fallback.  This prevents the log from being
        # flooded with "attempt N/5 failed" lines when Redis is persistently
        # unavailable — the degraded state is already logged at connect time.
        if self._degraded:
            await self._maybe_recover()
        if self._degraded or self._redis is None:
            self._metrics["published"] += 1  # counts as delivered via local bus
            logger.debug("EventBus: Redis degraded — routing %s to local fallback.", channel)
            await _local_bus.publish_local(channel, message)
            return

        attempt = 0
        backoff = BASE_BACKOFF_S

        while attempt < MAX_RETRIES:
            try:
                await self._redis.publish(channel, payload)
                self._metrics["published"] += 1
                return
            except Exception as exc:
                attempt += 1
                self._metrics["retries"] += 1
                logger.warning(
                    "EventBus publish attempt %d/%d failed on %s: %s",
                    attempt,
                    MAX_RETRIES,
                    channel,
                    exc,
                )
                if attempt >= MAX_RETRIES:
                    break
                await asyncio.sleep(min(backoff, MAX_BACKOFF_S))
                backoff *= 2  # exponential back-off

        # Exhausted retries — mark degraded so future publishes skip Redis
        # immediately, then route through local fallback.
        self._degraded = True
        self._metrics["errors"] += 1
        logger.error(
            "EventBus: all retries exhausted for %s — switching to local fallback. "
            "Redis will be retried on next connect() call.",
            channel,
        )
        await _local_bus.publish_local(channel, message)

    # ── subscribe ─────────────────────────────────────────────────────────────

    async def _maybe_recover(self) -> bool:
        """Re-attempt the Redis connection if degraded, at most every RECOVER_INTERVAL_S.

        Returns True when the bus is connected (not degraded) after the attempt.
        """
        if not self._degraded:
            return True
        now = time.monotonic()
        # getattr: some tests build a bus with __new__, which skips __init__.
        if now < getattr(self, "_next_recover_at", 0.0):
            return False
        self._next_recover_at = now + RECOVER_INTERVAL_S
        try:
            await asyncio.wait_for(self.connect(), timeout=RECOVER_INTERVAL_S)
        except TimeoutError:
            self._degraded = True
        if not self._degraded:
            logger.info("EventBus: Redis recovered — publish and subscribe use Redis again.")
        return not self._degraded

    async def subscribe(self, *channels: str) -> AsyncGenerator[dict[str, Any], None]:
        """
        Async generator yielding decoded dicts from the given channels.

        Reconnects automatically when the Redis connection drops.
        Switches to local fallback when Redis is permanently unavailable.
        """
        if self._degraded:
            # Local fallback: feed a bounded queue from _local_bus handlers.
            # _LOCAL_QUEUE_MAXSIZE is a module-level constant (default 10 000)
            # so it is evaluated once at import time, not on every subscribe().
            queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=_LOCAL_QUEUE_MAXSIZE)

            async def _enqueue(msg: dict[str, Any]) -> None:
                try:
                    queue.put_nowait(msg)
                except asyncio.QueueFull:
                    # Drop oldest message to make room (LIFO-style eviction)
                    import contextlib

                    with contextlib.suppress(asyncio.QueueEmpty):
                        queue.get_nowait()
                    try:
                        queue.put_nowait(msg)
                    except asyncio.QueueFull:
                        ch_label = channels[0] if channels else "unknown"
                        logger.warning(
                            "EventBus local queue full (maxsize=%d) — dropping message on %s",
                            _LOCAL_QUEUE_MAXSIZE,
                            channels,
                        )
                        _EVENT_BUS_QUEUE_DROPS.labels(channel=ch_label).inc()

            for ch in channels:
                _local_bus.subscribe_local(ch, _enqueue)

            recovered = False
            try:
                while not recovered:
                    try:
                        msg = await asyncio.wait_for(queue.get(), timeout=RECOVER_INTERVAL_S)
                    except TimeoutError:
                        # Quiet period: use it to check whether Redis is back.
                        recovered = await self._maybe_recover()
                        continue
                    self._metrics["delivered"] += 1
                    yield msg
            finally:
                # Always unregister the handler when the generator exits (normal
                # or via GeneratorExit / cancellation) to prevent handler list
                # growth and the associated memory leak.
                for ch in channels:
                    _local_bus.unsubscribe_local(ch, _enqueue)
            # Redis is back: fall through to the Redis subscription below.

        # Redis path with auto-reconnect. It is its own generator so that its
        # final release is bounded and runs on every exit (see the method).
        # The caller-isolation guard lives HERE, at the public entry: an
        # `athrow` lands on THIS yield, not on the transport's inner one, so a
        # guard only on the transport would be unreachable through the only
        # seam consumers use (measured: `subscribe().athrow(RuntimeError)`
        # escaped and killed the consumer the inner guard believed it
        # protected). GeneratorExit and cancellation still pass through.
        async for msg in self._subscribe_redis(tuple(channels)):
            try:
                yield msg
            except GeneratorExit:
                raise
            except asyncio.CancelledError:
                raise
            except Exception as _caller_exc:
                logger.exception(
                    "EventBus: caller raised inside async-for on channels %s — subscription continues. Error: %s",
                    channels,
                    _caller_exc,
                )

    async def _subscribe_redis(self, channels: tuple[str, ...]) -> AsyncIterator[dict[str, Any]]:
        """Redis transport for `subscribe`: reconnect, breaker, bounded release.

        Extracted so that ONE bounded release of the pubsub connection covers
        every exit path — normal end, transport error, cancellation, and a
        consumer that simply stops iterating (which closes the generator and
        used to leak the connection). A `finally` in the caller could not do
        this without indenting the whole transport.
        """
        try:
            # Redis path with auto-reconnect.
            # Circuit-breaker: after _RECONNECT_MAX_ATTEMPTS consecutive failures the
            # loop gives up and falls through to local fallback — it does NOT loop
            # forever consuming CPU and filling logs when Redis is permanently down.
            # The policy constants live at module level so the breaker stays
            # reachable from a test.

            _pubsub_redis: aioredis.Redis | None = None
            _consecutive_errors: int = 0
            while True:
                pubsub = None
                try:
                    if _pubsub_redis is None:
                        _pubsub_redis = _make_redis_pubsub()
                    pubsub = _pubsub_redis.pubsub()
                    await pubsub.subscribe(*channels)
                    logger.info("EventBus subscribed to channels: %s", channels)
                    _consecutive_errors = 0  # reset on successful subscribe

                    while True:
                        try:
                            # One poll in an isolated reader task. An idle window is
                            # an empty poll and keeps THIS subscription — rebuilding
                            # it every second would leave a gap in which published
                            # messages are lost, and would re-log the channel once
                            # per poll.
                            raw = await _poll_pubsub_once(pubsub)
                        except (TimeoutError, _redis_exc.TimeoutError):
                            # No message within the poll window — normal for idle channels
                            raw = None
                        except Exception:
                            raise  # propagate real errors to the outer except

                        if raw is None:
                            # No message ready — yield control and poll again
                            await asyncio.sleep(_IDLE_POLL_SLEEP_S)
                            continue

                        if raw.get("type") != "message":
                            continue

                        try:
                            msg = json.loads(raw["data"])
                            # Restore trace context from publisher so this consumer's
                            # spans appear as children in the same distributed trace.
                            try:
                                from tracing.setup import extract_trace_context

                                trace_carrier = msg.pop("_trace", {})
                                if trace_carrier:
                                    msg["_trace_context"] = extract_trace_context(trace_carrier)
                            except Exception as _exc:
                                logger.debug("Suppressed exception: %s", _exc)
                            self._metrics["delivered"] += 1
                            # FIX: wrap yield in try/except so an exception thrown
                            # into the generator by the caller (e.g. from inside an
                            # `async for` body) does NOT crash the subscription loop.
                            # GeneratorExit is re-raised so the generator can be
                            # properly closed by the runtime.
                            try:
                                yield msg
                            except GeneratorExit:
                                raise
                            except asyncio.CancelledError:
                                raise
                            except Exception as _caller_exc:
                                logger.exception(
                                    "EventBus: caller raised inside async-for on channel %s — "
                                    "subscription loop continues. Error: %s",
                                    raw.get("channel"),
                                    _caller_exc,
                                )
                        except json.JSONDecodeError as exc:
                            logger.warning("EventBus: bad JSON on %s: %s", raw.get("channel"), exc)

                except asyncio.CancelledError:
                    # RE-RAISE. Returning here is what made a cancelled subscription
                    # uncancellable: the cancellation was consumed, the task kept
                    # running, and a shutdown that cannot finish is a process that
                    # gets SIGKILLed instead. The release happens in the `finally`
                    # below, which every exit path passes through.
                    raise
                except (TimeoutError, _redis_exc.TimeoutError) as exc:
                    # A timeout from the SUBSCRIBE handshake (an idle poll is
                    # converted to an empty poll above). Counted like any other
                    # transport failure so this loop always carries a delay and the
                    # circuit breaker below still fires, but logged at DEBUG: on a
                    # quiet channel this is not an error worth waking anyone for.
                    _pubsub_redis = None
                    _consecutive_errors += 1
                    self._metrics["errors"] += 1
                    if _consecutive_errors >= _RECONNECT_MAX_ATTEMPTS:
                        self._degraded = True
                        logger.warning(
                            "EventBus: %d consecutive subscribe timeouts — giving up, "
                            "switching to local fallback. Last error: %s",
                            _consecutive_errors,
                            exc,
                        )
                        async for msg in self._delegate_to_local_fallback(channels):
                            yield msg
                        return  # unreachable while the fallback subscription runs
                    _timeout_backoff_s = min(_RECONNECT_BASE_S * (2 ** (_consecutive_errors - 1)), _RECONNECT_MAX_S)
                    logger.debug(
                        "EventBus: subscribe timed out (attempt %d/%d) — retrying in %.0fs",
                        _consecutive_errors,
                        _RECONNECT_MAX_ATTEMPTS,
                        _timeout_backoff_s,
                    )
                    await asyncio.sleep(_timeout_backoff_s)
                    continue
                except Exception as exc:
                    self._metrics["errors"] += 1
                    _consecutive_errors += 1

                    # In non-production, Redis is optional — the in-process local bus
                    # handles everything — so a missing Redis is expected and must not
                    # spam ERROR. Log the first failure (WARNING in dev, ERROR in prod)
                    # then drop to DEBUG for the retries.
                    _redis_optional = os.getenv("APP_ENV", "development").lower() != "production"
                    _first = _consecutive_errors == 1
                    _emit = (logger.warning if _redis_optional else logger.error) if _first else logger.debug

                    if _consecutive_errors >= _RECONNECT_MAX_ATTEMPTS:
                        self._degraded = True
                        (logger.warning if _redis_optional else logger.error)(
                            "EventBus: %d consecutive reconnect failures — giving up, "
                            "switching to local fallback. Last error: %s",
                            _consecutive_errors,
                            exc,
                        )
                        async for msg in self._delegate_to_local_fallback(channels):
                            yield msg
                        return  # unreachable while the fallback subscription runs

                    # Exponential backoff capped at _RECONNECT_MAX_S
                    backoff_s = min(_RECONNECT_BASE_S * (2 ** (_consecutive_errors - 1)), _RECONNECT_MAX_S)
                    _emit(
                        "EventBus subscribe error (attempt %d/%d): %s — reconnecting in %.0fs",
                        _consecutive_errors,
                        _RECONNECT_MAX_ATTEMPTS,
                        exc,
                        backoff_s,
                    )
                    _pubsub_redis = None
                    await asyncio.sleep(backoff_s)
                    try:
                        self._redis = _make_redis()
                        await self._redis.ping()
                        logger.info("EventBus reconnected to Redis.")
                        _consecutive_errors = 0
                    except Exception as _reconnect_exc:
                        self._degraded = True
                        (logger.debug if (_redis_optional or not _first) else logger.error)(
                            "EventBus: Redis reconnect failed (attempt %d/%d): %s",
                            _consecutive_errors,
                            _RECONNECT_MAX_ATTEMPTS,
                            _reconnect_exc,
                        )
        finally:
            # One release point for every exit. Bounded: `_release_pubsub`
            # waits at most `_PUBSUB_RELEASE_TIMEOUT_S` and never raises, so a
            # dead peer cannot park the cancellation path.
            await _release_pubsub(pubsub)

    async def _delegate_to_local_fallback(self, channels: tuple[str, ...]) -> AsyncIterator[dict[str, Any]]:
        """Yield from the in-process fallback once the transport has given up.

        ``subscribe``'s contract is that a subscription ends when its CONSUMER
        stops it, never when a transport does — the docstring says it
        "switches to local fallback when Redis is permanently unavailable".
        Returning from the circuit breaker instead broke that contract, and a
        subscriber cannot tell the difference between a subscription that ended
        and a channel that is quiet: the kill-switch watcher, the breach router
        and the tick fan-out all read the bus with a bare ``async for``, so an
        ended generator ended the listener — silently and permanently, exactly
        where a safety net is expected to be. (2026-10-13: ws_live logged a
        fresh "connected to EventBus" once a second, and every one of those
        ended subscriptions was a hole in the live feed.)

        ``_degraded`` is set HERE rather than trusted to the caller so the
        delegation cannot re-enter the transport path and recurse: the fallback
        branch below is chosen by that flag.
        """
        self._degraded = True
        async for msg in self.subscribe(*channels):
            yield msg

    # ── local subscription (in-process handlers) ──────────────────────────────

    def subscribe_local(self, channel: str, handler: Callable[[dict[str, Any]], Any]) -> None:
        """Register a handler for local fallback delivery on a channel."""
        _local_bus.subscribe_local(channel, handler)

    def unsubscribe_local(self, channel: str, handler: Callable[[dict[str, Any]], Any]) -> None:
        """Remove a previously registered local handler. No-op if not registered."""
        _local_bus.unsubscribe_local(channel, handler)

    def clear_local_channel(self, channel: str) -> None:
        """Remove all local handlers for a channel (use on reconnect to prevent duplicates)."""
        _local_bus.clear_channel(channel)

    async def publish_local(self, channel: str, message: dict[str, Any]) -> None:
        """Publish directly to in-process handlers without Redis transport."""
        await _local_bus.publish_local(channel, message)

    async def dispatch_to_handlers(
        self,
        channel: str,
        message: dict[str, Any],
        handlers: list[Callable[[dict[str, Any]], Any]],
    ) -> None:
        """
        Fan out *message* to every handler in *handlers* with per-handler isolation.

        An exception in one handler is caught and logged; remaining handlers
        still receive the message.  This is the correct way to call multiple
        subscribers from a single Redis message — it prevents one bad handler
        from killing the entire bus.

        Usage::

            async for msg in bus.subscribe(CH_TICK):
                await bus.dispatch_to_handlers(CH_TICK, msg, [handler_a, handler_b])

        CancelledError and GeneratorExit are re-raised immediately so the
        caller's cancellation is not swallowed.
        """
        for handler in handlers:
            try:
                result = handler(message)
                if asyncio.iscoroutine(result):
                    await result
            except (asyncio.CancelledError, GeneratorExit):
                raise
            except Exception as exc:
                logger.exception(
                    "EventBus.dispatch_to_handlers: handler %r raised on channel %s — "
                    "continuing with remaining handlers. Error: %s",
                    getattr(handler, "__qualname__", repr(handler)),
                    channel,
                    exc,
                )

    async def run_subscriber(
        self,
        channel: str,
        handler: Callable[[dict[str, Any]], Any],
        *extra_channels: str,
    ) -> None:
        """
        Long-running coroutine that subscribes to *channel* (and any
        *extra_channels*) and dispatches every message to *handler* with
        full exception isolation.

        Designed to be run as an asyncio.Task::

            task = asyncio.create_task(bus.run_subscriber(CH_TICK, on_tick))

        The task runs until cancelled.  A handler exception is logged but
        does NOT stop the subscription — the next message is delivered normally.
        """
        async for msg in self.subscribe(channel, *extra_channels):
            try:
                result = handler(msg)
                if asyncio.iscoroutine(result):
                    await result
            except (asyncio.CancelledError, GeneratorExit):
                raise
            except Exception as exc:
                logger.exception(
                    "EventBus.run_subscriber: handler %r raised on channel %s — subscription continues. Error: %s",
                    getattr(handler, "__qualname__", repr(handler)),
                    channel,
                    exc,
                )

    # ── convenience publishers ────────────────────────────────────────────────

    async def publish_tick(self, data: dict[str, Any]) -> None:
        await self.publish(CH_TICK, {"type": "tick", **data})

    async def publish_signal(self, data: dict[str, Any]) -> None:
        await self.publish(CH_SIGNAL, {"type": "signal", **data})

    async def publish_order(self, data: dict[str, Any]) -> None:
        await self.publish(CH_ORDER, {"type": "order", **data})

    async def publish_breach(self, data: dict[str, Any]) -> None:
        await self.publish(CH_BREACH, {"type": "breach", **data})

    def metrics(self) -> dict[str, int | bool]:
        return {**self._metrics, "degraded": self._degraded}


# ─────────────────────────────────────────────────────────────────────────────
# Module-level singleton — imported by all sub-systems
# ─────────────────────────────────────────────────────────────────────────────

bus: EventBus = EventBus()


async def publish(channel: str, message: dict[str, Any]) -> None:
    """Module-level convenience wrapper — delegates to the global bus singleton.

    Allows callers to write::

        from core.event_bus import publish, CH_TICK
        await publish(CH_TICK, {...})

    instead of importing ``bus`` directly.
    """
    await bus.publish(channel, message)


async def resilient_subscribe(*channels: str) -> AsyncGenerator[dict[str, Any], None]:
    """Module-level subscribe over the global bus — the receiving twin of `publish`.

    The same convenience, named for the semantics a cross-process listener
    actually cares about: `EventBus.subscribe` reconnects a dropped Redis
    connection and degrades to the local bus when Redis is gone, so a caller
    that wants breach/tick events reaches for *this* name rather than the
    singleton. The kill-switch's cross-pod listener imports it by name.
    """
    async for message in bus.subscribe(*channels):
        yield message
