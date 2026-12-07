# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Redis State Persistence for Orders and Positions

Persists open orders and positions to Redis so they can be restored after
a restart. Call :func:`save_order`, :func:`save_position` as state changes
occur, and :func:`load_state_on_boot` once at startup.

Keys used (without namespace):
    hopefx:orders:<order_id>   – JSON-encoded order dict (TTL = 7 days)
    hopefx:orders:index        – Redis set of active order IDs
    hopefx:positions:<symbol>  – JSON-encoded position dict (TTL = 7 days)
    hopefx:positions:index     – Redis set of open position symbols

Keys used (with namespace, e.g. "user-42"):
    hopefx:user-42:orders:<order_id>
    hopefx:user-42:orders:index
    hopefx:user-42:positions:<symbol>
    hopefx:user-42:positions:index

Namespacing isolates broker instances from each other — especially important
in test environments where multiple broker instances share the same Redis DB.
Each instance should be given a stable namespace (e.g. user_id) so its state
persists across restarts without bleeding into other instances.

The synchronous paper account snapshot also stores ``hopefx:<namespace>:market_state``
without a TTL, in the account's lease-checked transaction. Quote timestamps retain
their original source age; restoring a snapshot does not refresh them.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Union

UTC = timezone.utc

logger = logging.getLogger(__name__)

_ORDER_TTL = 7 * 24 * 3600  # 7 days
_POSITION_TTL = 7 * 24 * 3600  # 7 days


def _key_prefixes(namespace: str) -> tuple[str, str, str, str]:
    """Return (order_prefix, position_prefix, order_index, position_index) for namespace.

    When *namespace* is an empty string the legacy un-namespaced layout is used::

        hopefx:orders:<id>
        hopefx:positions:<symbol>
        hopefx:orders:index
        hopefx:positions:index

    When *namespace* is non-empty (e.g. ``"user-42"`` or a UUID) the keys are
    scoped under that namespace to isolate this instance from all others::

        hopefx:user-42:orders:<id>
        hopefx:user-42:positions:<symbol>
        hopefx:user-42:orders:index
        hopefx:user-42:positions:index
    """
    base = f"hopefx:{namespace}:" if namespace else "hopefx:"
    return (
        f"{base}orders:",
        f"{base}positions:",
        f"{base}orders:index",
        f"{base}positions:index",
    )


def _paper_trades_key(namespace: str) -> str:
    base = f"hopefx:{namespace}:" if namespace else "hopefx:"
    return f"{base}paper_trades"


def _equity_key(namespace: str) -> str:
    base = f"hopefx:{namespace}:" if namespace else "hopefx:"
    return f"{base}equity_history"


def _account_lock_key(namespace: str) -> str:
    base = f"hopefx:{namespace}:" if namespace else "hopefx:"
    return f"{base}account_lock"


def _balance_key(namespace: str) -> str:
    """Key holding the account's cash balance for *namespace*.

    Deliberately has no TTL. Paper brokers also disable expiry for orders and
    positions; other store clients retain the legacy seven-day default. An
    expired balance would falsely restore the account's starting capital.
    """
    base = f"hopefx:{namespace}:" if namespace else "hopefx:"
    return f"{base}balance"


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


class RedisStateStore:
    """
    Thin wrapper around a Redis client for persisting trading state.

    Accepts both sync (redis.Redis) and async (redis.asyncio.Redis) clients.
    All methods are synchronous; use :class:`AsyncRedisStateStore` for async.

    Parameters
    ----------
    redis_client : sync Redis client
    state_ttl : int | None
        Working-state expiry in seconds; None preserves paper state indefinitely.
    namespace : str
        Optional namespace that scopes all Redis keys to this broker instance.
        Pass a stable identifier (e.g. user_id or broker name) for production
        deployments so state survives restarts.  Each test broker instance
        should use a unique namespace (e.g. a UUID) to prevent cross-test
        state pollution.  Empty string (default) preserves the legacy
        un-namespaced key layout.
    """

    def __init__(self, redis_client: Any, namespace: str = "", state_ttl: int | None = _ORDER_TTL) -> None:
        self._r = redis_client
        self._state_ttl = state_ttl
        (
            self._order_prefix,
            self._position_prefix,
            self._order_index,
            self._position_index,
        ) = _key_prefixes(namespace)
        self._namespace = namespace
        self._balance_key = _balance_key(namespace)
        self._paper_trades_key = _paper_trades_key(namespace)
        self._equity_key = _equity_key(namespace)
        self._account_lock_key = _account_lock_key(namespace)
        self._market_state_key = self._balance_key.removesuffix("balance") + "market_state"
        self._account_lease = threading.local()

    @contextmanager
    def account_lock(self, *, timeout_s: float = 20.0, blocking_timeout_s: float = 5.0):
        """One cross-process critical section for a paper account."""
        lock_factory = getattr(self._r, "lock", None)
        if lock_factory is None:
            raise RuntimeError("Redis client does not provide distributed locks")
        lock = lock_factory(
            self._account_lock_key,
            timeout=timeout_s,
            blocking_timeout=blocking_timeout_s,
            thread_local=False,
        )
        acquired = lock.acquire()
        if not acquired:
            raise TimeoutError("paper account is busy in another API worker")
        self._account_lease.token = getattr(getattr(lock, "local", None), "token", None)
        try:
            yield
        finally:
            self._account_lease.token = None
            try:
                lock.release()
            except Exception as exc:
                logger.error("RedisStateStore.account_lock release failed: %s", exc)

    def save_account_snapshot(
        self,
        *,
        balance: float,
        orders: list[dict[str, Any]],
        positions: list[dict[str, Any]],
        trades: list[dict[str, Any]],
        equity_history: list[tuple[float, float]],
        market_state: list[dict[str, Any]] | None = None,
    ) -> None:
        """Replace the snapshot only while this worker still owns its lease."""
        # Imported through the cache facade rather than the driver: execution
        # may depend on `cache` (the endpoint that enforces TLS) but not on
        # `redis` itself — see docs/architecture/package-ownership.md.
        from cache.redis_client import WatchError

        token = getattr(self._account_lease, "token", None)
        if token is None:
            raise RuntimeError("paper snapshot requires an owned Redis account lease")

        def decode(value: Any) -> str:
            return value.decode() if isinstance(value, bytes) else str(value)

        with self._r.pipeline(transaction=True) as pipe:
            # Redis 7 expiration or another lock acquisition invalidates WATCH.
            # Read the token and indices on this same connection before MULTI;
            # no stale worker can EXEC after its lease changes.
            pipe.watch(self._account_lock_key)
            current = pipe.get(self._account_lock_key)
            if decode(current) != decode(token):
                raise TimeoutError("paper account lease was lost before snapshot")
            old_order_ids = pipe.smembers(self._order_index) or set()
            old_symbols = pipe.smembers(self._position_index) or set()
            pipe.multi()
            pipe.set(
                self._balance_key,
                json.dumps({"balance": float(balance), "_saved_at": _now_iso()}),
            )
            if market_state is not None:
                pipe.set(self._market_state_key, json.dumps(market_state, allow_nan=False))

            pipe.delete(self._order_index)
            for oid in old_order_ids:
                pipe.delete(f"{self._order_prefix}{decode(oid)}")
            for order in orders:
                oid = str(order.get("id") or order.get("order_id") or "")
                if not oid:
                    continue
                payload = json.dumps({**order, "_saved_at": _now_iso()}, default=str)
                pipe.set(f"{self._order_prefix}{oid}", payload, ex=self._state_ttl)
                pipe.sadd(self._order_index, oid)

            pipe.delete(self._position_index)
            for sym in old_symbols:
                pipe.delete(f"{self._position_prefix}{decode(sym)}")
            for position in positions:
                symbol = str(position.get("symbol") or "")
                if not symbol:
                    continue
                payload = json.dumps({**position, "_saved_at": _now_iso()}, default=str)
                pipe.set(f"{self._position_prefix}{symbol}", payload, ex=self._state_ttl)
                pipe.sadd(self._position_index, symbol)

            pipe.delete(self._paper_trades_key)
            for trade in trades:
                trade_id = str(trade.get("trade_id") or "")
                if trade_id:
                    pipe.hset(self._paper_trades_key, trade_id, json.dumps(trade, default=str))

            pipe.delete(self._equity_key)
            for ts, equity in equity_history[-10000:]:
                pipe.rpush(self._equity_key, json.dumps([float(ts), float(equity)]))

            try:
                pipe.execute()
            except WatchError as exc:
                raise TimeoutError("paper account lease changed during snapshot") from exc

    def save_equity_point(self, timestamp: float, equity: float) -> None:
        self._r.rpush(self._equity_key, json.dumps([float(timestamp), float(equity)]))
        self._r.ltrim(self._equity_key, -10000, -1)

    def load_equity_history(self) -> list[tuple[float, float]]:
        rows = self._r.lrange(self._equity_key, 0, -1) or []
        out: list[tuple[float, float]] = []
        for raw in rows:
            try:
                ts, equity = json.loads(raw)
                if (
                    isinstance(ts, bool)
                    or isinstance(equity, bool)
                    or not isinstance(ts, (int, float))
                    or not isinstance(equity, (int, float))
                    or not math.isfinite(ts)
                    or not math.isfinite(equity)
                ):
                    raise ValueError("Invalid paper equity point")
                out.append((float(ts), float(equity)))
            except (ValueError, TypeError) as exc:
                raise ValueError("Cannot restore paper equity history") from exc
        return out

    # ------------------------------------------------------------------
    # Balance
    # ------------------------------------------------------------------

    def save_balance(self, balance: float) -> None:
        """Persist the account's cash balance.

        Positions were already durable; the balance they settle into was not.
        Every restart therefore replayed open positions against starting
        capital, so realised P&L — every closed trade the account had ever
        made — silently vanished and equity jumped to whatever the initial
        balance was. Nothing logged an error, because from the process's point
        of view a fresh account is a perfectly ordinary thing to be.
        """
        self._r.set(self._balance_key, json.dumps({"balance": float(balance), "_saved_at": _now_iso()}))

    def load_balance(self) -> float | None:
        """Return the persisted balance, or None if this account has none yet.

        None means "never saved", which is different from 0.0 and must not be
        confused with it — a fresh namespace starts at its initial balance, a
        wiped-out account starts at zero.
        """
        raw = self._r.get(self._balance_key)
        if raw is None:
            return None
        try:
            value = json.loads(raw)["balance"]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError("Invalid paper balance")
            return float(value)
        except (ValueError, TypeError, KeyError) as exc:
            raise ValueError("Cannot restore paper balance") from exc

    def save_paper_trade(self, trade: dict[str, Any]) -> None:
        """Persist the owner-scoped paper outcome without expiring its history."""
        # A single Redis hash write is idempotent for the outcome ID.
        self._r.hset(self._paper_trades_key, str(trade["trade_id"]), json.dumps(trade))

    def load_paper_trades(self) -> list[dict[str, Any]]:
        return [json.loads(raw) for raw in self._r.hvals(self._paper_trades_key)]

    # ------------------------------------------------------------------
    # Orders
    # ------------------------------------------------------------------

    def save_order(self, order: dict[str, Any]) -> None:
        """Persist an order dict keyed by its ID."""
        order_id = str(order.get("id") or order.get("order_id", ""))
        if not order_id:
            logger.warning("RedisStateStore.save_order: order has no ID, skipping")
            return
        key = f"{self._order_prefix}{order_id}"
        payload = json.dumps({**order, "_saved_at": _now_iso()})
        try:
            self._r.set(key, payload, ex=self._state_ttl)
            self._r.sadd(self._order_index, order_id)
            logger.debug("RedisStateStore: saved order %s", order_id)
        except (OSError, ValueError) as exc:
            logger.error("RedisStateStore.save_order error: %s", exc)

    def remove_order(self, order_id: str) -> None:
        """Remove a closed/cancelled order from persistence."""
        try:
            self._r.delete(f"{self._order_prefix}{order_id}")
            self._r.srem(self._order_index, order_id)
            logger.debug("RedisStateStore: removed order %s", order_id)
        except (OSError, ValueError) as exc:
            logger.error("RedisStateStore.remove_order error: %s", exc)

    def load_orders(self) -> list[dict[str, Any]]:
        """Return all persisted open orders."""
        orders: list[dict[str, Any]] = []
        order_ids = self._r.smembers(self._order_index)
        for oid in order_ids:
            raw = self._r.get(
                f"{self._order_prefix}{oid.decode() if isinstance(oid, bytes) else oid}",
            )
            if raw is None:
                raise ValueError("Indexed paper order is missing")
            order = json.loads(raw)
            if not isinstance(order, dict):
                raise ValueError("Invalid paper order payload")
            orders.append(order)
        return orders

    # ------------------------------------------------------------------
    # Positions
    # ------------------------------------------------------------------

    def save_position(self, position: dict[str, Any]) -> None:
        """Persist a position dict keyed by its symbol."""
        symbol = str(position.get("symbol", ""))
        if not symbol:
            logger.warning(
                "RedisStateStore.save_position: position has no symbol, skipping",
            )
            return
        key = f"{self._position_prefix}{symbol}"
        payload = json.dumps({**position, "_saved_at": _now_iso()})
        try:
            self._r.set(key, payload, ex=self._state_ttl)
            self._r.sadd(self._position_index, symbol)
            logger.debug("RedisStateStore: saved position %s", symbol)
        except (OSError, ValueError) as exc:
            logger.error("RedisStateStore.save_position error: %s", exc)

    def remove_position(self, symbol: str) -> None:
        """Remove a closed position from persistence."""
        try:
            self._r.delete(f"{self._position_prefix}{symbol}")
            self._r.srem(self._position_index, symbol)
            logger.debug("RedisStateStore: removed position %s", symbol)
        except (OSError, ValueError) as exc:
            logger.error("RedisStateStore.remove_position error: %s", exc)

    def load_positions(self) -> list[dict[str, Any]]:
        """Return all persisted open positions."""
        positions: list[dict[str, Any]] = []
        symbols = self._r.smembers(self._position_index)
        for sym in symbols:
            raw = self._r.get(
                f"{self._position_prefix}{sym.decode() if isinstance(sym, bytes) else sym}",
            )
            if raw is None:
                raise ValueError("Indexed paper position is missing")
            position = json.loads(raw)
            if not isinstance(position, dict):
                raise ValueError("Invalid paper position payload")
            positions.append(position)
        return positions

    def has_open_position_for_symbol(self, symbol: str) -> bool:
        """Check the durable position index before doing full work on a feed tick."""
        normalized = str(symbol).replace("/", "").replace("_", "").upper()
        return any(
            (s.decode() if isinstance(s, bytes) else str(s)).replace("/", "").replace("_", "").upper() == normalized
            for s in self._r.smembers(self._position_index)
        )

    # ------------------------------------------------------------------
    # Boot restore
    # ------------------------------------------------------------------

    def load_state_on_boot(self) -> dict[str, list[dict[str, Any]]]:
        """
        Load all persisted orders and positions at startup.

        Returns:
            dict with keys ``"orders"`` and ``"positions"``.
        """
        orders = self.load_orders()
        positions = self.load_positions()
        if orders:
            logger.info(
                "RedisStateStore: restored %d open order(s) from Redis",
                len(orders),
            )
        if positions:
            logger.info(
                "RedisStateStore: restored %d open position(s) from Redis",
                len(positions),
            )
        state = {"orders": orders, "positions": positions}
        raw_market = self._r.get(self._market_state_key)
        if raw_market is not None:
            market_state = json.loads(raw_market)
            if not isinstance(market_state, list):
                raise ValueError("Invalid paper market state payload")
            state["market_state"] = market_state
        return state


class PositionStateWriteError(RuntimeError):
    """A position write to Redis failed; the caller must not report it recorded."""


class AsyncRedisStateStore:
    """
    Async version of :class:`RedisStateStore` for use with ``redis.asyncio``.

    A ``redis.asyncio`` client's connections are bound to the event loop that
    created them, and this store lives in a **process-global** singleton
    (``position_manager``), so the loop that built the client is not necessarily
    the loop that calls it. Measured consequence: the second use raises
    ``RuntimeError: got Future <Future pending> attached to a different loop``,
    which ``TradeExecutor._refuse_if_unresolved_intent`` correctly converts into
    "Cannot verify prior order outcomes; replacement order refused" — and then
    every subsequent order in that loop is refused too, because the client never
    becomes usable again. Fail-closed in the right direction, wrong in
    availability: a rolling restart, a reloading dev server or a second loop in
    a thread left the deployment unable to trade.

    ``client_factory`` is the remedy: a zero-argument callable returning a client
    for the *running* loop. When the store is entered from a different loop than
    the one its client was built in, it asks the factory for a new one instead of
    reusing a dead client. Callers that inject a client without a factory keep
    the previous behaviour exactly — the fallback is deliberate, so nothing that
    worked can change behaviour silently.

    Parameters
    ----------
    redis_client : async Redis client
    namespace : str
        Optional namespace to scope all Redis keys.  See :class:`RedisStateStore`
        for the full description of namespace semantics.
    client_factory : callable or None
        Zero-argument callable returning a client bound to the running loop.
    """

    def __init__(self, redis_client: Any, namespace: str = "", client_factory: Any = None) -> None:
        self._client = redis_client
        self._client_factory = client_factory
        self._client_loop: Any = None
        (
            self._order_prefix,
            self._position_prefix,
            self._order_index,
            self._position_index,
        ) = _key_prefixes(namespace)
        self._balance_key = _balance_key(namespace)

    def _client_for_running_loop(self) -> Any:
        """The client to use for the loop this coroutine is running in.

        Without a factory the injected client is returned unchanged, whatever
        loop it came from: the store does not second-guess a caller who supplied
        its own object. With one, the client is re-derived whenever the loop
        changes, so a store built during startup is still usable from the loop
        that later calls it.
        """
        if self._client_factory is None:
            return self._client
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:  # no loop running: nothing to re-derive for
            return self._client
        if self._client is not None and self._client_loop is loop:
            return self._client
        try:
            client = self._client_factory()
        except Exception as exc:
            logger.warning(
                "AsyncRedisStateStore: could not build a client for this event loop (%s: %s); "
                "using the existing client",
                type(exc).__name__,
                exc,
            )
            return self._client
        self._client = client
        self._client_loop = loop
        return client

    @property
    def _r(self) -> Any:
        """The client for the running loop — see :meth:`_client_for_running_loop`."""
        return self._client_for_running_loop()

    async def save_balance(self, balance: float) -> None:
        """See :meth:`RedisStateStore.save_balance`."""
        try:
            await self._r.set(self._balance_key, json.dumps({"balance": float(balance), "_saved_at": _now_iso()}))
        except (OSError, ValueError, TypeError) as exc:
            logger.error("AsyncRedisStateStore.save_balance error: %s", exc)

    async def load_balance(self) -> float | None:
        """See :meth:`RedisStateStore.load_balance`."""
        raw = await self._r.get(self._balance_key)
        if raw is None:
            return None
        try:
            value = json.loads(raw)["balance"]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError("Invalid paper balance")
            return float(value)
        except (ValueError, TypeError, KeyError) as exc:
            raise ValueError("Cannot restore paper balance") from exc

    async def save_order(self, order: dict[str, Any]) -> None:
        order_id = str(order.get("id") or order.get("order_id", ""))
        if not order_id:
            logger.warning("AsyncRedisStateStore.save_order: order has no ID, skipping")
            return
        key = f"{self._order_prefix}{order_id}"
        payload = json.dumps({**order, "_saved_at": _now_iso()})
        try:
            await self._r.set(key, payload, ex=_ORDER_TTL)
            await self._r.sadd(self._order_index, order_id)
        except (OSError, ValueError) as exc:
            logger.error("AsyncRedisStateStore.save_order error: %s", exc)

    async def remove_order(self, order_id: str) -> None:
        try:
            await self._r.delete(f"{self._order_prefix}{order_id}")
            await self._r.srem(self._order_index, order_id)
        except (OSError, ValueError) as exc:
            logger.error("AsyncRedisStateStore.remove_order error: %s", exc)

    async def load_orders(self) -> list[dict[str, Any]]:
        orders: list[dict[str, Any]] = []
        # An unreachable index raises: reporting [] here would look like "no open
        # orders" while Redis is down (owner decision, 2026-10-09).
        order_ids = await self._r.smembers(self._order_index)
        for oid in order_ids:
            raw = await self._r.get(
                f"{self._order_prefix}{oid.decode() if isinstance(oid, bytes) else oid}",
            )
            if raw is None:
                raise ValueError("Indexed paper order is missing")
            order = json.loads(raw)
            if not isinstance(order, dict):
                raise ValueError("Invalid paper order payload")
            orders.append(order)
        return orders

    async def save_position(self, position: dict[str, Any]) -> None:
        symbol = str(position.get("symbol", ""))
        if not symbol:
            logger.warning(
                "AsyncRedisStateStore.save_position: position has no symbol, skipping",
            )
            return
        key = f"{self._position_prefix}{symbol}"
        payload = json.dumps({**position, "_saved_at": _now_iso()})
        try:
            await self._r.set(key, payload, ex=_POSITION_TTL)
            await self._r.sadd(self._position_index, symbol)
        except Exception as exc:
            # Raised, not logged and swallowed: the position manager reports an
            # open, reduce or update as recorded only when it was (Codex P2, PR #434).
            logger.error("AsyncRedisStateStore.save_position error: %s", exc)
            raise PositionStateWriteError(f"save_position({symbol!r}) failed: {type(exc).__name__}: {exc}") from exc

    async def remove_position(self, symbol: str) -> None:
        try:
            await self._r.delete(f"{self._position_prefix}{symbol}")
            await self._r.srem(self._position_index, symbol)
        except Exception as exc:
            logger.error("AsyncRedisStateStore.remove_position error: %s", exc)
            raise PositionStateWriteError(f"remove_position({symbol!r}) failed: {type(exc).__name__}: {exc}") from exc

    async def load_positions(self) -> list[dict[str, Any]]:
        positions: list[dict[str, Any]] = []
        # Raises when the index is unreachable, for the same reason as load_orders.
        symbols = await self._r.smembers(self._position_index)
        for sym in symbols:
            raw = await self._r.get(
                f"{self._position_prefix}{sym.decode() if isinstance(sym, bytes) else sym}",
            )
            if raw is None:
                raise ValueError("Indexed paper position is missing")
            position = json.loads(raw)
            if not isinstance(position, dict):
                raise ValueError("Invalid paper position payload")
            positions.append(position)
        return positions

    async def load_state_on_boot(self) -> dict[str, list[dict[str, Any]]]:
        """Load all persisted orders and positions at startup."""
        orders = await self.load_orders()
        positions = await self.load_positions()
        if orders:
            logger.info(
                "AsyncRedisStateStore: restored %d open order(s) from Redis",
                len(orders),
            )
        if positions:
            logger.info(
                "AsyncRedisStateStore: restored %d open position(s) from Redis",
                len(positions),
            )
        return {"orders": orders, "positions": positions}


def create_state_store(
    redis_client: Any,
    *,
    async_client: bool = False,
    namespace: str = "",
    client_factory: Any = None,
) -> Union[AsyncRedisStateStore, RedisStateStore]:
    """
    Factory that returns the appropriate store type.

    Args:
        redis_client: A sync or async Redis client instance.
        async_client: Pass ``True`` for ``redis.asyncio`` clients.
        client_factory: For async clients, a zero-argument callable returning a
            client for the running event loop. See :class:`AsyncRedisStateStore`.
        namespace: Optional namespace string to scope all Redis keys.
            Each broker instance should pass a stable unique identifier so its
            keys do not collide with other broker instances on the same Redis DB.

    Returns:
        :class:`AsyncRedisStateStore` or :class:`RedisStateStore`.
    """
    if async_client:
        return AsyncRedisStateStore(redis_client, namespace=namespace, client_factory=client_factory)
    return RedisStateStore(redis_client, namespace=namespace)
