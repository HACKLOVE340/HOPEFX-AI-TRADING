# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
execution/position_manager.py
==============================
Atomic position lifecycle manager with Redis persistence and Prometheus metrics.

Design invariants
-----------------
- ALL position mutations are executed under ``asyncio.Lock`` — no races.
- Every mutation is atomically persisted to Redis via
  :class:`execution.redis_state.AsyncRedisStateStore`.
- ``open_position()`` raises :exc:`PositionAlreadyOpenError` if a position for
  the symbol already exists — no silent overwrite.
- ``close_position()`` returns :class:`PositionCloseResult` with realized P&L,
  duration, and fill price.
- Full position history is retained in a bounded ``deque`` (max 1 000 entries).
- OTel spans are emitted for every mutation via ``api.tracing.get_tracer``.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import os
import tempfile
import time
import uuid
from collections.abc import Mapping
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from core.side import UnknownSideError, normalise_side

logger = logging.getLogger(__name__)

UTC = timezone.utc


#: Where the unresolved-persistence marker survives a restart. It is the record
#: that Redis is stale, so it cannot live in Redis.
UNRESOLVED_MARKER_ENV = "HOPEFX_POSITION_UNRESOLVED_PATH"
_DEFAULT_UNRESOLVED_MARKER = os.path.join("data", "position_unresolved.json")


@contextlib.contextmanager
def _marker_lock(path: str):
    """An exclusive inter-process lock beside the marker file (POSIX ``flock``)."""
    with open(f"{path}.lock", "a+", encoding="utf-8") as fh:
        try:
            import fcntl
        except ImportError:  # pragma: no cover - non-POSIX: no inter-process lock
            yield
            return
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _load_marker_file(path: str) -> dict[str, dict[str, Any]]:
    """Read the marker file; ``{}`` when absent, ValueError when unreadable."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return {}
    except ValueError as exc:  # JSON decode error (UnicodeDecodeError included)
        raise ValueError(str(exc)) from exc
    if not isinstance(data, dict):
        raise ValueError("marker is not a JSON object")
    return {str(k): (v if isinstance(v, dict) else {"reason": str(v)}) for k, v in data.items()}


def _set_aside(path: str) -> str:
    """Move an unreadable marker to a name that never overwrites an earlier one."""
    for n in range(1000):
        aside = f"{path}.unreadable-{time.time_ns()}-{os.getpid()}-{n}"
        try:
            os.link(path, aside)  # fails if the name exists
        except FileExistsError:
            continue
        os.unlink(path)
        return aside
    raise OSError(f"no free name to set {path} aside")


def _fsync_directory(directory: str) -> None:
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:  # pragma: no cover - e.g. Windows cannot open a directory
        return
    try:
        os.fsync(fd)
    except OSError as exc:  # pragma: no cover - some filesystems refuse a directory fsync
        logger.warning("fsync of %s failed (%s); the last rename may not survive a power loss", directory, exc)
    finally:
        os.close(fd)


def _records_match(a: Any, b: Any) -> bool:
    """Same persisted position, compared normalised (side spelling, float tolerance, key order)."""
    if a is None or b is None:
        return a is None and b is None
    if not isinstance(a, dict) or not isinstance(b, dict):
        return False
    if str(a.get("position_id")) != str(b.get("position_id")):
        return False
    side_a, side_b = _canonical_side(a.get("side")), _canonical_side(b.get("side"))
    if side_a is None or side_a != side_b:
        return False
    for key in ("quantity", "entry_price"):
        try:
            x, y = float(a.get(key)), float(b.get(key))
        except (TypeError, ValueError):
            return False
        if not (math.isfinite(x) and math.isfinite(y) and math.isclose(x, y, rel_tol=1e-9, abs_tol=1e-12)):
            return False
    for key in ("stop_loss", "take_profit", "last_price"):
        va, vb = a.get(key), b.get(key)
        if va is None and vb is None:
            continue
        if va is None or vb is None:
            return False
        try:
            x, y = float(va), float(vb)
        except (TypeError, ValueError):
            return False
        if not (math.isfinite(x) and math.isfinite(y) and math.isclose(x, y, rel_tol=1e-9, abs_tol=1e-12)):
            return False
    return True


def _canonical_side(raw: Any) -> str | None:
    """Map a broker's side spelling to the canonical ``"BUY"`` / ``"SELL"``, else ``None``.

    P&L, risk and the position map treat only the exact string ``"BUY"`` as long,
    so a broker-adopted position must carry the canonical spelling (HFX-POS-012).
    The vocabulary is the owner's single one, ``core.side.normalise_side``
    (MASTER_OUTSTANDING §A9) — this wrapper adds no spellings of its own. An
    unrecognisable value is ``None``: a missing or unknown side is not evidence
    of a long.
    """
    try:
        return normalise_side(raw)
    except UnknownSideError:
        return None


def _positive_finite_or_none(value: Any) -> float | None:
    """Return *value* as a positive finite float, or ``None`` when it is not one."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _require_positive_finite(value: float, name: str) -> None:
    """Reject invalid accounting measurements before a lifecycle mutation."""
    try:
        valid = not isinstance(value, bool) and math.isfinite(value) and value > 0
    except (TypeError, ValueError, OverflowError):
        valid = False
    if not valid:
        raise ValueError(f"{name} must be a positive finite measurement")


# ── Optional Prometheus metrics ───────────────────────────────────────────────
try:
    from prometheus_client import Counter, Gauge, Histogram

    _positions_open_gauge = Gauge(
        "hopefx_positions_open",
        "Number of currently open positions",
        ["symbol"],
    )
    _position_pnl_histogram = Histogram(
        "hopefx_position_pnl_usd",
        "Realized P&L per closed position in USD",
        buckets=[-1000, -500, -200, -100, -50, -20, -10, 0, 10, 20, 50, 100, 200, 500, 1000],
    )
    _position_mutations_counter = Counter(
        "hopefx_position_mutations_total",
        "Total position mutation operations",
        ["operation"],
    )
    _PROM_AVAILABLE = True
except ImportError:
    _PROM_AVAILABLE = False


def _prom_positions_open_set(symbol: str, value: float) -> None:
    if _PROM_AVAILABLE:
        try:
            _positions_open_gauge.labels(symbol=symbol).set(value)
        except (OSError, RuntimeError):
            logger.debug("Suppressed exception (no detail) in %s", __name__)


def _prom_pnl_observe(pnl: float) -> None:
    if _PROM_AVAILABLE:
        try:
            _position_pnl_histogram.observe(pnl)
        except (OSError, RuntimeError):
            logger.debug("Suppressed exception (no detail) in %s", __name__)


def _prom_mutation(op: str) -> None:
    if _PROM_AVAILABLE:
        try:
            _position_mutations_counter.labels(operation=op).inc()
        except (OSError, RuntimeError):
            logger.debug("Suppressed exception (no detail) in %s", __name__)


# ── Exceptions ─────────────────────────────────────────────────────────────────


class PositionAlreadyOpenError(Exception):
    """Raised when attempting to open a position for a symbol that already has one.

    Attributes:
        symbol: The trading symbol that has an existing open position.
    """

    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        super().__init__(f"Position already open for symbol: {symbol}")


class PositionNotFoundError(Exception):
    """Raised when a position is not found for the given symbol.

    Attributes:
        symbol: The trading symbol that was not found.
    """

    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        super().__init__(f"No open position found for symbol: {symbol}")


class PositionStateUnresolved(RuntimeError):
    """A broker-proven close or reduce is in memory, but persisting it failed.

    The broker already changed the position, so the manager keeps that change
    rather than restoring a position the broker no longer holds (a phantom that
    an SL/TP monitor would try to close again). Redis may still hold the old
    state, so the symbol is recorded as unresolved: new risk in it is refused
    until :meth:`PositionManager.retry_unresolved_persistence` succeeds or the
    position is reconciled against the broker.

    Attributes:
        symbol: The symbol whose persisted state is stale.
        result: The close result or the reduced position kept in memory.
    """

    def __init__(self, symbol: str, message: str, result: Any = None) -> None:
        self.symbol = symbol
        self.result = result
        super().__init__(message)


# ── Data models ────────────────────────────────────────────────────────────────


@dataclass
class Position:
    """Represents an open trading position.

    Attributes:
        position_id: Unique identifier for this position.
        symbol: Trading symbol (e.g. ``"XAUUSD"``).
        side: ``"BUY"`` or ``"SELL"``.
        quantity: Position size in lots/units.
        entry_price: Average fill price.
        stop_loss: Optional stop-loss price.
        take_profit: Optional take-profit price.
        strategy_id: Originating strategy identifier.
        opened_at: UTC timestamp when the position was opened.
        last_price: Most recently observed price (for unrealized P&L).
        metadata: Arbitrary key-value pairs attached at open time.
    """

    position_id: str
    symbol: str
    side: str
    quantity: float
    entry_price: float
    stop_loss: float | None = None
    take_profit: float | None = None
    strategy_id: str = "unknown"
    opened_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    last_price: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialise the position to a JSON-safe dictionary."""
        return {
            "position_id": self.position_id,
            "symbol": self.symbol,
            "side": self.side,
            "quantity": self.quantity,
            "entry_price": self.entry_price,
            "stop_loss": self.stop_loss,
            "take_profit": self.take_profit,
            "strategy_id": self.strategy_id,
            "opened_at": self.opened_at.isoformat(),
            "last_price": self.last_price,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Position:
        """Deserialise a position from a dictionary.

        Args:
            data: Dictionary as produced by :meth:`to_dict`.

        Returns:
            Reconstructed :class:`Position` instance.
        """
        opened_at = data.get("opened_at")
        if isinstance(opened_at, str):
            opened_at = datetime.fromisoformat(opened_at)
        elif opened_at is None:
            opened_at = datetime.now(UTC)
        return cls(
            position_id=data["position_id"],
            symbol=data["symbol"],
            side=data["side"],
            quantity=float(data["quantity"]),
            entry_price=float(data["entry_price"]),
            stop_loss=data.get("stop_loss"),
            take_profit=data.get("take_profit"),
            strategy_id=data.get("strategy_id", "unknown"),
            opened_at=opened_at,
            last_price=data.get("last_price"),
            metadata=data.get("metadata", {}),
        )


@dataclass
class PositionCloseResult:
    """Result of closing a position.

    Attributes:
        position_id: ID of the closed position.
        symbol: Trading symbol.
        side: Original side of the position.
        quantity: Closed quantity.
        entry_price: Original fill price.
        fill_price: Closing fill price.
        realized_pnl: Realized profit/loss in quote currency.
        duration_seconds: How long the position was open.
        closed_at: UTC timestamp of close.
    """

    position_id: str
    symbol: str
    side: str
    quantity: float
    entry_price: float
    fill_price: float
    realized_pnl: float
    duration_seconds: float
    closed_at: datetime = field(default_factory=lambda: datetime.now(UTC))


# ── PositionManager ────────────────────────────────────────────────────────────


class PositionManager:
    """Atomic, Redis-backed position lifecycle manager.

    All mutation methods (``open_position``, ``close_position``,
    ``update_position``) acquire ``_lock`` before reading or writing state,
    guaranteeing that concurrent coroutines never observe a torn write.

    Args:
        redis_client: An async redis client (``redis.asyncio``). May be
            ``None``; in that case mutations are in-memory only with a warning.
        history_maxlen: Maximum number of closed positions retained in history.
    """

    def __init__(
        self,
        redis_client: Any = None,
        history_maxlen: int = 1000,
        unresolved_marker_path: str | None = None,
    ) -> None:
        self._redis = redis_client
        self._lock = asyncio.Lock()
        self._positions: dict[str, Position] = {}
        self._history: deque[PositionCloseResult] = deque(maxlen=history_maxlen)
        self._redis_store: Any = None
        # Unresolved order intents from the last boot audit. Previously the
        # audit's result was computed and dropped, so the only trace of a
        # possibly-live unmanaged position was a log line.
        self._last_order_intent_audit: list[dict] = []
        self._unadopted_broker_positions: list[dict[str, Any]] = []
        #: symbol -> why its persisted state is stale (a broker-proven close or
        #: reduce whose Redis write failed). New risk in it is refused meanwhile.
        self._unresolved_persistence: dict[str, str] = {}
        #: symbol -> the in-memory position at the time of the failed write
        #: (``None`` = closed). Written to the marker file so a restart that
        #: restores from Redis without a broker does not reload the stale record.
        self._unresolved_snapshot: dict[str, dict[str, Any] | None] = {}
        #: symbol -> the Redis record the marker entry overrides (re-review item 1).
        self._unresolved_supersedes: dict[str, dict[str, Any] | None] = {}
        #: symbol -> the last record KNOWN to be in Redis (None = known absent),
        #: set from the restored records and on every successful save/remove.
        #: A marker entry's ``supersedes`` is taken from here, never from memory.
        self._redis_known: dict[str, dict[str, Any] | None] = {}
        #: Redis could not be read at restore: marker symbols stay unresolved
        #: and the reconcile tick retries the restore before anything else.
        self._restore_incomplete = False
        self._restore_broker: Any = None
        #: Symbols restored from Redis with no broker to reconcile against. A
        #: close whose Redis AND marker writes both failed leaves no durable
        #: record, so such a record may be a position the venue already closed.
        #: They stay unresolved (new risk refused); a Redis re-write does not
        #: clear them, only a restore that reconciles with the broker does.
        self._unverified_restore: set[str] = set()
        self._unresolved_marker_path = (
            unresolved_marker_path or os.environ.get(UNRESOLVED_MARKER_ENV) or _DEFAULT_UNRESOLVED_MARKER
        )

        if redis_client is not None:
            try:
                from execution.redis_state import AsyncRedisStateStore

                self._redis_store = AsyncRedisStateStore(redis_client)
            except (ImportError, RuntimeError) as exc:
                logger.warning("PositionManager: could not initialise AsyncRedisStateStore: %s", exc)

        logger.info("PositionManager initialised (redis=%s)", redis_client is not None)

    @staticmethod
    def _make_span_ctx(span_name: str) -> Any:
        """Return an OTel span context manager for *span_name*.

        Lazily imports ``api.tracing.get_tracer`` to avoid circular imports.
        Returns a ``_NullCtx`` no-op when tracing is unavailable.
        """
        try:
            from api.tracing import get_tracer

            tracer = get_tracer("hopefx.position_manager")
            if tracer is not None:
                return tracer.start_as_current_span(span_name)
        except (ImportError, AttributeError):
            logger.debug("Suppressed exception (no detail) in %s", __name__)
        return _NullCtx()

    # ------------------------------------------------------------------
    # Open
    # ------------------------------------------------------------------

    async def open_position(
        self,
        symbol: str,
        side: str,
        quantity: float,
        entry_price: float,
        *,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        strategy_id: str = "unknown",
        position_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Position:
        """Open a new position for ``symbol`` atomically.

        Args:
            symbol: Trading symbol (e.g. ``"XAUUSD"``).
            side: ``"BUY"`` or ``"SELL"``.
            quantity: Position size in lots/units.
            entry_price: Fill price at open.
            stop_loss: Optional stop-loss level.
            take_profit: Optional take-profit level.
            strategy_id: Originating strategy identifier.
            position_id: Override the auto-generated position ID.
            metadata: Additional key-value pairs to attach.

        Returns:
            The newly created :class:`Position`.

        Raises:
            PositionAlreadyOpenError: When a position for *symbol* already exists.
            ValueError: When *side*, *quantity*, or *entry_price* are invalid.
        """
        if side not in ("BUY", "SELL"):
            raise ValueError(f"side must be 'BUY' or 'SELL', got {side!r}")
        _require_positive_finite(quantity, "quantity")
        _require_positive_finite(entry_price, "entry_price")
        for name, value in (("stop_loss", stop_loss), ("take_profit", take_profit)):
            if value is not None:
                _require_positive_finite(value, name)

        with self._make_span_ctx("position_manager.open") as span:
            if hasattr(span, "set_attribute"):
                span.set_attribute("symbol", symbol)
                span.set_attribute("side", side)
                span.set_attribute("quantity", quantity)
                span.set_attribute("entry_price", entry_price)

            async with self._lock:
                if symbol in self._unresolved_persistence:
                    raise RuntimeError(
                        f"PositionManager: {symbol!r} position state is unresolved "
                        f"({self._unresolved_persistence[symbol]}); new risk refused until it is "
                        "persisted or reconciled against the broker"
                    )
                if symbol in self._positions:
                    raise PositionAlreadyOpenError(symbol)

                pos = Position(
                    position_id=position_id or str(uuid.uuid4())[:16],
                    symbol=symbol,
                    side=side,
                    quantity=quantity,
                    entry_price=entry_price,
                    stop_loss=stop_loss,
                    take_profit=take_profit,
                    strategy_id=strategy_id,
                    metadata=metadata or {},
                )
                self._positions[symbol] = pos

                if self._redis_store is not None:
                    record = pos.to_dict()
                    try:
                        await self._redis_store.save_position(record)
                    except (RuntimeError, OSError) as exc:
                        # Two-phase rollback: remove the in-memory record so
                        # state stays consistent if Redis is unavailable.
                        del self._positions[symbol]
                        raise RuntimeError(
                            f"PositionManager: could not persist position for {symbol!r} "
                            f"to Redis — rolling back in-memory state. "
                            f"Original error: {exc}"
                        ) from exc
                    self._redis_known[symbol] = record

        _prom_positions_open_set(symbol, 1)
        _prom_mutation("open")
        logger.info(
            "Position opened | %s %s %.4f @ %.5f | id=%s",
            side,
            symbol,
            quantity,
            entry_price,
            pos.position_id,
        )
        return pos

    # ------------------------------------------------------------------
    # Close
    # ------------------------------------------------------------------

    async def reduce_position(self, symbol: str, quantity: float, *, position_id: str) -> Position:
        """Lower the tracked quantity of ``symbol`` by a broker-proven reduce (D4).

        Refuses (nothing changed) unless the tracked entry is ``position_id`` and
        ``0 < quantity < tracked quantity``: a full close is ``close_position``,
        and an entry this reduce cannot be proven to belong to is left alone.
        """
        _require_positive_finite(quantity, "quantity")
        async with self._lock:
            pos = self._positions.get(symbol)
            if pos is None:
                raise PositionNotFoundError(symbol)
            if str(pos.position_id) != str(position_id):
                raise LookupError(f"{symbol} entry is {pos.position_id!r}, not {position_id!r}")
            if quantity >= pos.quantity - 1e-12:
                raise ValueError(f"reduce of {quantity} is not below the tracked {pos.quantity}; close instead")
            before = pos.quantity
            pos.quantity = before - quantity
            if self._redis_store is not None:
                record = pos.to_dict()
                try:
                    await self._redis_store.save_position(record)
                except (RuntimeError, OSError) as exc:
                    # The broker already reduced it: keep the reduced quantity
                    # (restoring `before` would track exposure the broker no
                    # longer holds) and record the stale persisted state.
                    reason = f"broker reduced {symbol} by {quantity}; state write failed: {exc}"
                    self._mark_unresolved(symbol, reason, pos)
                    logger.critical("PositionManager: %s -- reconcile", reason)
                    raise PositionStateUnresolved(
                        symbol,
                        f"PositionManager: the reduce of {symbol!r} is recorded in memory "
                        f"({before} -> {pos.quantity}) but was not persisted ({exc}); "
                        "unresolved -- reconcile against the broker",
                        pos,
                    ) from exc
                self._redis_known[symbol] = record
                self._clear_unresolved(symbol)
            return pos

    async def close_position(
        self,
        symbol: str,
        fill_price: float,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> PositionCloseResult:
        """Close the open position for ``symbol`` atomically.

        Computes realized P&L as:
        - BUY:  ``(fill_price - entry_price) * quantity``
        - SELL: ``(entry_price - fill_price) * quantity``

        Args:
            symbol: Trading symbol to close.
            fill_price: Execution price for the close.
            metadata: Additional metadata to attach to the close record.

        Returns:
            :class:`PositionCloseResult` with realized P&L, duration, and fill price.

        Raises:
            PositionNotFoundError: When no open position exists for *symbol*.
            ValueError: When *fill_price* is invalid.
        """
        _require_positive_finite(fill_price, "fill_price")

        with self._make_span_ctx("position_manager.close") as span:
            if hasattr(span, "set_attribute"):
                span.set_attribute("symbol", symbol)
                span.set_attribute("fill_price", fill_price)

            async with self._lock:
                pos = self._positions.get(symbol)
                if pos is None:
                    raise PositionNotFoundError(symbol)

                # Restored/publicly mutable records also require valid inputs.
                # Keep exposure visible when reconciliation cannot be measured.
                _require_positive_finite(pos.entry_price, "entry_price")
                _require_positive_finite(pos.quantity, "quantity")

                now = datetime.now(UTC)
                duration_seconds = (now - pos.opened_at).total_seconds()

                if pos.side == "BUY":
                    realized_pnl = (fill_price - pos.entry_price) * pos.quantity
                else:
                    realized_pnl = (pos.entry_price - fill_price) * pos.quantity

                if not math.isfinite(realized_pnl):
                    raise ValueError("realized_pnl must be a finite measurement")

                result = PositionCloseResult(
                    position_id=pos.position_id,
                    symbol=symbol,
                    side=pos.side,
                    quantity=pos.quantity,
                    entry_price=pos.entry_price,
                    fill_price=fill_price,
                    realized_pnl=round(realized_pnl, 6),
                    duration_seconds=round(duration_seconds, 3),
                    closed_at=now,
                )

                del self._positions[symbol]
                self._history.append(result)

                if self._redis_store is not None:
                    try:
                        await self._redis_store.remove_position(symbol)
                    except (RuntimeError, OSError) as exc:
                        # The broker already closed it. Restoring the record
                        # here resurrected a closed position (a phantom an SL/TP
                        # monitor would close again); keep it closed and record
                        # that Redis may still hold it.
                        reason = f"broker closed {symbol}; state write failed: {exc}"
                        self._mark_unresolved(symbol, reason, None)
                        logger.critical("PositionManager: %s -- reconcile", reason)
                        raise PositionStateUnresolved(
                            symbol,
                            f"PositionManager: the close of {symbol!r} is recorded in memory but "
                            f"Redis still holds the position ({exc}); unresolved -- reconcile "
                            "against the broker",
                            result,
                        ) from exc
                    self._redis_known[symbol] = None
                    self._clear_unresolved(symbol)

                if hasattr(span, "set_attribute"):
                    span.set_attribute("realized_pnl", result.realized_pnl)
                    span.set_attribute("duration_seconds", result.duration_seconds)

        _prom_positions_open_set(symbol, 0)
        _prom_pnl_observe(result.realized_pnl)
        _prom_mutation("close")
        logger.info(
            "Position closed | %s %s | pnl=%.4f | duration=%.1fs",
            symbol,
            pos.side,
            result.realized_pnl,
            result.duration_seconds,
        )

        # ── Notify paper trading clock (Sharpe tracker) ───────────────────────
        # record_fill() expects a fractional return: pnl / entry_value.
        # entry_value = entry_price * quantity. Unmeasured notional is absent.
        # Call is best-effort — a clock import error must not block position close.
        try:
            entry_value = pos.entry_price * pos.quantity
            if math.isfinite(entry_value) and entry_value > 0:
                trade_return = result.realized_pnl / entry_value
                from brokers.oanda_paper_clock import get_clock

                get_clock().record_fill(trade_return=trade_return, symbol=symbol)
            else:
                logger.warning("PositionManager: closed return unmeasured; invalid entry notional")
        except Exception as exc:
            logger.debug("PositionManager: paper clock record_fill failed: %s", exc)

        return result

    # ------------------------------------------------------------------
    # Update
    # ------------------------------------------------------------------

    async def update_position(
        self,
        symbol: str,
        *,
        last_price: float | None = None,
        stop_loss: float | None = None,
        take_profit: float | None = None,
    ) -> Position:
        """Update mutable fields of an open position atomically.

        Args:
            symbol: Trading symbol to update.
            last_price: Latest market price (for unrealized P&L calculation).
            stop_loss: New stop-loss level (``None`` leaves unchanged).
            take_profit: New take-profit level (``None`` leaves unchanged).

        Returns:
            Updated :class:`Position`.

        Raises:
            PositionNotFoundError: When no open position exists for *symbol*.
            ValueError: When a supplied mark or protection price is invalid.
        """
        for name, value in (
            ("last_price", last_price),
            ("stop_loss", stop_loss),
            ("take_profit", take_profit),
        ):
            if value is not None:
                _require_positive_finite(value, name)
        async with self._lock:
            pos = self._positions.get(symbol)
            if pos is None:
                raise PositionNotFoundError(symbol)

            if last_price is not None:
                pos.last_price = last_price
            if stop_loss is not None:
                pos.stop_loss = stop_loss
            if take_profit is not None:
                pos.take_profit = take_profit

            if self._redis_store is not None:
                record = pos.to_dict()
                try:
                    await self._redis_store.save_position(record)
                except (RuntimeError, OSError) as exc:
                    logger.warning("PositionManager: Redis persist failed on update: %s", exc)
                else:
                    # The current state is now what Redis holds.
                    self._redis_known[symbol] = record
                    self._clear_unresolved(symbol)

        _prom_mutation("update")
        return pos

    # ------------------------------------------------------------------
    # Read-only queries (no lock needed — dict reads are atomic in CPython)
    # ------------------------------------------------------------------

    def unresolved_persistence(self) -> dict[str, str]:
        """Symbols whose broker-proven close/reduce is in memory but not persisted."""
        return dict(self._unresolved_persistence)

    async def retry_unresolved_persistence(self, symbol: str) -> bool:
        """Write the in-memory state of ``symbol`` to Redis again; True clears it.

        A closed symbol is removed, an open one is saved. A failure leaves the
        symbol unresolved (and new risk in it refused).
        """
        async with self._lock:
            if symbol not in self._unresolved_persistence:
                return True
            if symbol in self._unverified_restore:
                # Re-writing memory to Redis proves nothing about the venue.
                return False
            if self._redis_store is None or self._restore_incomplete:
                # Memory is not a restored state yet: writing it would erase
                # what Redis holds. The restore is retried first (retry_all).
                return False
            pos = self._positions.get(symbol)
            record = pos.to_dict() if pos is not None else None
            try:
                if record is None:
                    await self._redis_store.remove_position(symbol)
                else:
                    await self._redis_store.save_position(record)
            except (RuntimeError, OSError) as exc:
                logger.error("PositionManager: retry of %s persistence failed: %s", symbol, exc)
                return False
            self._redis_known[symbol] = record
            if not self._clear_unresolved(symbol):
                return False
        logger.warning("PositionManager: %s persistence resolved by retry", symbol)
        return True

    async def retry_all_unresolved_persistence(self) -> dict[str, bool]:
        """Retry every unresolved symbol; called from the reconcile tick."""
        if self._restore_incomplete:
            await self.restore_from_redis(broker=self._restore_broker)
            if self._restore_incomplete:
                return dict.fromkeys(self._unresolved_persistence, False)
        return {
            symbol: await self.retry_unresolved_persistence(symbol) for symbol in list(self._unresolved_persistence)
        }

    # -- unresolved marker (caller holds self._lock) ------------------------------------

    def _mark_unresolved(self, symbol: str, reason: str, pos: Position | None) -> None:
        """Record that Redis is stale for ``symbol``.

        ``supersedes`` is the record Redis is KNOWN to hold (``_redis_known``),
        wrapped as ``{"record": ...}`` so "known absent" (``{"record": null}``)
        differs from "unknown" (``null``). A restart applies the snapshot only
        while Redis still holds exactly that record.
        """
        self._unresolved_persistence[symbol] = reason
        self._unresolved_snapshot[symbol] = pos.to_dict() if pos is not None else None
        self._unresolved_supersedes[symbol] = self._known_supersedes(symbol)
        self._write_unresolved_marker({symbol: self._marker_entry(symbol)})

    def _known_supersedes(self, symbol: str) -> dict[str, Any] | None:
        if symbol not in self._redis_known:
            return None  # unknown: a restart keeps Redis and the symbol stays unresolved
        return {"record": self._redis_known[symbol]}

    def _clear_unresolved(self, symbol: str) -> bool:
        """Drop ``symbol`` from the marker file, then from memory. False if the file kept it."""
        if symbol not in self._unresolved_persistence:
            return True
        if not self._write_unresolved_marker({symbol: None}):
            # Keep the in-memory entry (new risk stays refused, the retry tick
            # tries again) and track the state Redis now has. The file still
            # holds the older entry, but its ``supersedes`` no longer matches
            # Redis, so a restart ignores its snapshot.
            pos = self._positions.get(symbol)
            self._unresolved_snapshot[symbol] = pos.to_dict() if pos is not None else None
            self._unresolved_supersedes[symbol] = self._known_supersedes(symbol)
            return False
        self._unresolved_persistence.pop(symbol, None)
        self._unresolved_snapshot.pop(symbol, None)
        self._unresolved_supersedes.pop(symbol, None)
        return True

    def _marker_entry(self, symbol: str) -> dict[str, Any]:
        return {
            "reason": self._unresolved_persistence[symbol],
            "position": self._unresolved_snapshot.get(symbol),
            "supersedes": self._unresolved_supersedes.get(symbol),
        }

    def _write_unresolved_marker(self, changes: dict[str, dict[str, Any] | None]) -> bool:
        """Merge ``changes`` (symbol -> entry, or None to drop) into the marker file.

        Several worker processes may share the path, so the read-merge-write runs
        under an inter-process lock and touches only these symbols. The write is
        atomic: a unique temporary file, fsync, rename, fsync of the directory.
        An unreadable existing file is set aside (``<path>.unreadable-<time>``)
        for the operator rather than merged into or silently lost.
        """
        path = self._unresolved_marker_path
        symbols = ", ".join(sorted(changes)) or "-"
        try:
            directory = os.path.dirname(path) or "."
            os.makedirs(directory, exist_ok=True)
            with _marker_lock(path):
                try:
                    current = _load_marker_file(path)
                except ValueError as exc:
                    # Only a JSON or shape error is corruption; an OSError
                    # (EMFILE, EIO, EACCES) propagates and fails this write.
                    aside = _set_aside(path)
                    logger.critical(
                        "PositionManager: unresolved-state marker %s was unreadable (%s); moved to %s",
                        path,
                        exc,
                        aside,
                    )
                    current = {}
                for symbol, entry in changes.items():
                    if entry is None:
                        current.pop(symbol, None)
                    else:
                        current[symbol] = entry
                fd, tmp = tempfile.mkstemp(prefix=os.path.basename(path) + ".", suffix=".tmp", dir=directory)
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as fh:
                        json.dump(current, fh, default=str)
                        fh.flush()
                        os.fsync(fh.fileno())
                    os.replace(tmp, path)
                except BaseException:
                    with contextlib.suppress(OSError):
                        os.unlink(tmp)
                    raise
                _fsync_directory(directory)
            return True
        except OSError as exc:
            logger.critical(
                "PositionManager: could not write the unresolved-state marker %s (%s) for %s; "
                "the in-memory marker still refuses new risk in %s",
                path,
                exc,
                symbols,
                symbols,
            )
            return False

    def _read_unresolved_marker(self) -> dict[str, dict[str, Any]]:
        """The marker file's entries; raises ValueError when it cannot be read."""
        return _load_marker_file(self._unresolved_marker_path)

    def get_position(self, symbol: str) -> Position | None:
        """Return the open position for *symbol*, or ``None`` if not open.

        Args:
            symbol: Trading symbol.

        Returns:
            :class:`Position` if open, ``None`` otherwise.
        """
        return self._positions.get(symbol)

    def get_all_positions(self) -> dict[str, Position]:
        """Return a snapshot of all open positions keyed by symbol.

        Returns:
            Dictionary mapping symbol → :class:`Position`.
        """
        return dict(self._positions)

    def get_total_exposure(self) -> float:
        """Compute total notional exposure across all open positions.

        Exposure is ``sum(quantity * last_price)`` for each position where
        ``last_price`` is known, falling back to ``entry_price`` otherwise.

        Returns:
            Total notional exposure as a float.
        """
        total = 0.0
        for pos in self._positions.values():
            price = pos.last_price if pos.last_price is not None else pos.entry_price
            total += pos.quantity * price
        return round(total, 6)

    def get_unrealized_pnl(self) -> dict[str, float]:
        """Compute unrealized P&L for every open position.

        Uses ``last_price`` when available, otherwise returns ``0.0`` for
        positions with no current price.

        Returns:
            Dictionary mapping symbol → unrealized P&L float.
        """
        result: dict[str, float] = {}
        for symbol, pos in self._positions.items():
            if pos.last_price is None:
                result[symbol] = 0.0
                continue
            if pos.side == "BUY":
                pnl = (pos.last_price - pos.entry_price) * pos.quantity
            else:
                pnl = (pos.entry_price - pos.last_price) * pos.quantity
            result[symbol] = round(pnl, 6)
        return result

    def get_history(self, limit: int = 100) -> list[PositionCloseResult]:
        """Return the most recent closed position records.

        Args:
            limit: Maximum number of records to return.

        Returns:
            List of :class:`PositionCloseResult`, newest first.
        """
        history = list(self._history)
        return list(reversed(history))[:limit]

    async def restore_from_redis(self, broker: Any = None) -> int:
        """Reload open positions from Redis on startup.

        Pass *broker* to reconcile the restored state against the broker's live
        positions — the only authority on what is actually open. Without it the
        persisted state is trusted as-is, which is the pre-S7-03 behaviour and
        is kept only for callers that have no broker available.

        This should be called once during application startup after the Redis
        connection is available.

        Returns:
            Number of positions restored.
        """
        if self._redis_store is None:
            return 0
        # The marker is read BEFORE Redis: it is the record that Redis is stale,
        # and it matters most when Redis cannot be read.
        marker_unreadable: str | None = None
        try:
            marker = self._read_unresolved_marker()
        except (ValueError, OSError) as exc:
            # Unreadable is unknown, not clean. Restore anyway, still reconcile
            # with the broker, and treat every restored symbol as unresolved so
            # new risk in it is refused until its state is re-persisted.
            marker_unreadable = f"unresolved-state marker {self._unresolved_marker_path} unreadable ({exc})"
            logger.critical(
                "PositionManager: %s; every restored symbol is treated as unresolved. Operator: reconcile against "
                "the broker; each symbol clears when the reconcile tick re-persists it, after which the file is "
                "rewritten (a corrupt one is moved aside as <path>.unreadable-<ns>-<pid>-<n>).",
                marker_unreadable,
            )
            marker = {}
        try:
            state = await self._redis_store.load_state_on_boot()
            records = state.get("positions", [])
        except (RuntimeError, OSError) as exc:
            # Redis down at restart: nothing is restored, so every symbol the
            # marker names stays unresolved (new risk refused) and the reconcile
            # tick retries this restore before any retry write.
            self._restore_incomplete = True
            self._restore_broker = broker
            async with self._lock:
                for symbol, entry in marker.items():
                    self._unresolved_persistence[symbol] = (
                        f"Redis unreadable at restore ({exc}); {entry.get('reason') or 'unresolved marker'}"
                    )
                    self._unresolved_snapshot[symbol] = entry.get("position")
            logger.critical(
                "PositionManager: failed to restore from Redis: %s; %s unresolved until a restore succeeds%s",
                exc,
                ", ".join(sorted(marker)) or "no marker symbol",
                f" ({marker_unreadable})" if marker_unreadable else "",
            )
            return 0
        self._restore_incomplete = False
        self._restore_broker = None

        # Parse the whole batch FIRST, per record, then swap in under the lock.
        # The loop used to mutate self._positions inside the try while catching
        # only (RuntimeError, OSError), so a KeyError/ValueError from
        # from_dict() on record 3 of 5 propagated after records 1-2 were
        # already inserted — leaving partial state with the success log line
        # never reached. See docs/HARDENING_BACKLOG.md S7-04.
        parsed: dict[str, Position] = {}
        for p_dict in records:
            try:
                pos = Position.from_dict(p_dict)
            except Exception as exc:
                logger.error("PositionManager: skipping unparseable persisted position %r: %s", p_dict, exc)
                continue
            parsed[pos.symbol] = pos

        # Reconcile against the broker, which is the only authority on what is
        # actually open. Redis was previously treated as authoritative, so a
        # position closed while the process was down was resurrected (the
        # system believed it was exposed when flat), one opened while down
        # stayed unmanaged, and a partial close left a stale quantity.
        # See docs/HARDENING_BACKLOG.md S7-03.
        # A symbol whose broker-proven close/reduce never reached Redis is stale
        # there. The marker file is the record of that. Its snapshot wins over
        # Redis only while Redis still holds the record the entry overrides: if
        # Redis holds anything else, a later write landed and Redis is newer
        # (an older snapshot must never resurrect a position, re-review item 1).
        redis_records = {
            str(r.get("symbol")): r for r in records if isinstance(r, dict) and r.get("symbol") is not None
        }
        for symbol, entry in marker.items():
            if broker is not None:
                continue
            supersedes = entry.get("supersedes")
            if not (isinstance(supersedes, dict) and "record" in supersedes):
                # Old format (no or null supersedes, or a bare record): what
                # Redis held when it was written is unknown. Keep Redis, keep the
                # symbol unresolved (new risk refused) and let the broker decide.
                logger.critical(
                    "PositionManager: marker entry for %s is old-format (superseded record unknown); Redis kept, "
                    "symbol unresolved until re-persisted or reconciled against the broker",
                    symbol,
                )
                continue
            if not _records_match(redis_records.get(symbol), supersedes["record"]):
                logger.warning(
                    "PositionManager: Redis changed since the %s marker entry was written; Redis is newer", symbol
                )
                continue
            snapshot = entry.get("position")
            if snapshot is None:
                parsed.pop(symbol, None)
            else:
                try:
                    parsed[symbol] = Position.from_dict(snapshot)
                except Exception as exc:
                    logger.critical("PositionManager: unresolved snapshot for %s unparseable: %s", symbol, exc)
                    parsed.pop(symbol, None)

        if broker is not None:
            parsed = await self._reconcile_with_broker(parsed, broker)

        async with self._lock:
            # What Redis holds now is known for every symbol it was read for;
            # a marker symbol or a broker-adopted one it lacks is known absent.
            self._redis_known = dict(redis_records)
            for symbol in set(marker) | set(parsed):
                self._redis_known.setdefault(symbol, None)
            for symbol, entry in marker.items():
                # Still unresolved: Redis is stale until a write for it succeeds.
                self._unresolved_persistence[symbol] = str(entry.get("reason") or "restored unresolved marker")
                pos = parsed.get(symbol)
                self._unresolved_snapshot[symbol] = pos.to_dict() if pos is not None else None
                self._unresolved_supersedes[symbol] = self._known_supersedes(symbol)
            if marker_unreadable is not None:
                for symbol in set(parsed) | set(redis_records):
                    self._unresolved_persistence.setdefault(symbol, marker_unreadable)
                    pos = parsed.get(symbol)
                    self._unresolved_snapshot.setdefault(symbol, pos.to_dict() if pos is not None else None)
                    self._unresolved_supersedes.setdefault(symbol, self._known_supersedes(symbol))
                # Moves the unreadable file aside and records these symbols in a
                # fresh one, so a second restart does not start from nothing.
                self._write_unresolved_marker({sym: self._marker_entry(sym) for sym in self._unresolved_persistence})
            if broker is None:
                for symbol, pos in parsed.items():
                    self._unverified_restore.add(symbol)
                    self._unresolved_persistence.setdefault(
                        symbol,
                        "restored from Redis with no broker to reconcile against; the venue may no longer hold it",
                    )
                    self._unresolved_snapshot.setdefault(symbol, pos.to_dict())
            else:
                self._unverified_restore.clear()
            for symbol, pos in parsed.items():
                self._positions[symbol] = pos
                _prom_positions_open_set(symbol, 1)
            if broker is None and parsed:
                logger.critical(
                    "PositionManager: %s restored without a broker reconcile; new risk in them is refused until "
                    "a restart reconciles against the broker",
                    ", ".join(sorted(parsed)),
                )

        logger.info(
            "PositionManager: restored %d position(s) (%d persisted, broker-reconciled=%s)",
            len(parsed),
            len(records),
            broker is not None,
        )

        # Any order intent still journalled is one TradeExecutor submitted but
        # never finished recording — i.e. we may have died between the broker
        # ack and add_position. Surface it, or the write-ahead record is state
        # nothing ever reads. See docs/HARDENING_BACKLOG.md S7-02.
        self._last_order_intent_audit = await self.audit_order_intents(parsed)

        return len(parsed)

    async def audit_order_intents(self, restored: dict[str, Position] | None = None) -> list[dict]:
        """Report order intents that were never completed (S7-02).

        Returns unresolved intent records so a caller can act on them. A broker
        position with the same symbol is not sufficient evidence that this
        client order ID filled: it may predate the intent or belong to another
        order. Without venue-level order-ID reconciliation, never clear it.
        """
        if self._redis_store is None:
            return []
        try:
            orders = await self._redis_store.load_orders()
        except Exception as exc:
            logger.warning("PositionManager: could not load order intents: %s", exc)
            return []

        intents = [o for o in orders if str(o.get("status", "")).lower() == "intent"]
        if not intents:
            self._last_order_intent_audit = []
            return []

        open_symbols = set(restored if restored is not None else self._positions)
        orphans: list[dict] = []

        for intent in intents:
            symbol = intent.get("symbol")
            order_id = intent.get("client_order_id") or intent.get("id")
            aged = await self._age_intent(intent)
            orphans.append(aged)
            position_now_open = symbol in open_symbols
            logger.critical(
                "UNRECONCILED ORDER INTENT | client_order_id=%s symbol=%s side=%s qty=%s "
                "position_now_open=%s first_seen=%s boots_survived=%s — client-order outcome "
                "is not proven. A same-symbol position does not identify this order; verify "
                "the client order ID against the venue before clearing or replacing it.",
                order_id,
                symbol,
                intent.get("side"),
                intent.get("quantity"),
                position_now_open,
                aged.get("first_seen_at"),
                aged.get("boots_survived"),
            )

        if orphans:
            logger.critical(
                "PositionManager: %d unreconciled order intent(s) found at boot (oldest survived %d boot(s))",
                len(orphans),
                max(o.get("boots_survived", 1) for o in orphans),
            )

        self._last_order_intent_audit = orphans
        return orphans

    async def _resolve_intent(self, order_id: str | None, symbol: str | None) -> None:
        """Clear a journal record the broker has already confirmed.

        This touches the journal only. It never closes, cancels or places
        anything at the broker.
        """
        if not order_id:
            return
        try:
            await self._redis_store.remove_order(order_id)
        except Exception as exc:
            # Failing to clear costs another boot's alert, not correctness.
            logger.warning(
                "PositionManager: could not clear resolved order intent %s (%s): %s",
                order_id,
                symbol,
                exc,
            )
            return
        logger.info(
            "PositionManager: order intent %s for %s resolved — the broker holds the "
            "position, so the order completed and only the journal write was lost",
            order_id,
            symbol,
        )

    async def _age_intent(self, intent: dict) -> dict:
        """Stamp an unresolved intent with how long it has been unresolved.

        Without this every boot prints the same undifferentiated CRITICAL line,
        so a new intent — the one that may mean money is moving unwatched right
        now — is invisible beside a backlog from weeks ago.
        """
        aged = dict(intent)
        aged["first_seen_at"] = intent.get("first_seen_at") or datetime.now(timezone.utc).isoformat()
        aged["boots_survived"] = int(intent.get("boots_survived", 0) or 0) + 1

        order_id = aged.get("client_order_id") or aged.get("id")
        if order_id:
            try:
                await self._redis_store.save_order(aged)
            except Exception as exc:
                logger.debug("PositionManager: could not stamp order intent %s: %s", order_id, exc)
        return aged

    def last_order_intent_audit(self) -> list[dict]:
        """Unresolved order intents from the most recent audit.

        The audit result used to be computed inside restore_from_redis and
        dropped, so no caller could act on it — the only trace was a log line.
        """
        return list(self._last_order_intent_audit)

    async def _reconcile_with_broker(self, parsed: dict[str, Position], broker: Any) -> dict[str, Position]:
        """Diff persisted positions against the broker's live positions.

        Broker-only positions are adopted, Redis-only positions are dropped,
        and quantity mismatches take the broker's number — each with an alert,
        because every one of them means the system's view was wrong.
        """
        try:
            live = await broker.get_positions()
        except Exception as exc:
            # Cannot reconcile — keep the persisted view rather than losing it,
            # but say so loudly: the restored state is unverified.
            logger.error("PositionManager: broker reconciliation failed (%s) — restored state is UNVERIFIED", exc)
            return parsed

        self._unadopted_broker_positions = []

        live_by_symbol: dict[str, Any] = {}
        for p in live or []:
            symbol = _broker_field(p, "symbol")
            if symbol:
                live_by_symbol[str(symbol)] = p

        reconciled: dict[str, Position] = {}

        for symbol, pos in parsed.items():
            broker_pos = live_by_symbol.get(symbol)
            if broker_pos is None:
                logger.warning(
                    "PositionManager: %s was persisted but the broker holds no such position — "
                    "dropping (closed while this process was down)",
                    symbol,
                )
                continue
            broker_qty = _broker_field(broker_pos, "quantity")
            if (
                isinstance(broker_qty, (int, float))
                and not isinstance(broker_qty, bool)
                and abs(float(broker_qty) - float(pos.quantity)) > 1e-9
            ):
                logger.warning(
                    "PositionManager: %s quantity mismatch — persisted=%s broker=%s; taking the broker's",
                    symbol,
                    pos.quantity,
                    broker_qty,
                )
                pos.quantity = float(broker_qty)

            # Side and entry basis too (HFX-POS-013): a position reversed or
            # re-priced while the process was down kept its stale direction and
            # basis, and every later P&L figure inherited the error. A record
            # that omits a field must not erase what we already know.
            persisted_side = _canonical_side(pos.side)
            if persisted_side is not None:
                pos.side = persisted_side  # also normalises a legacy "long"/"short"
            broker_side = _canonical_side(_broker_field(broker_pos, "side"))
            if broker_side is not None and broker_side != persisted_side:
                logger.warning(
                    "PositionManager: %s side mismatch — persisted=%s broker=%s; taking the broker's",
                    symbol,
                    pos.side,
                    broker_side,
                )
                pos.side = broker_side
            broker_entry = _positive_finite_or_none(_broker_field(broker_pos, "entry_price"))
            if broker_entry is not None and abs(broker_entry - pos.entry_price) > 1e-9:
                logger.warning(
                    "PositionManager: %s entry price mismatch — persisted=%s broker=%s; taking the broker's",
                    symbol,
                    pos.entry_price,
                    broker_entry,
                )
                pos.entry_price = broker_entry
            reconciled[symbol] = pos

        for symbol, broker_pos in live_by_symbol.items():
            if symbol in reconciled:
                continue
            adopted, problems = self._parse_broker_position(broker_pos, symbol)
            if adopted is None:
                # Exposure exists at the venue that this process cannot track.
                # Do not invent a side, a zero quantity or a zero basis for it.
                self._unadopted_broker_positions.append(
                    {
                        "symbol": symbol,
                        "problems": problems,
                        "side": repr(_broker_field(broker_pos, "side"))[:80],
                        "quantity": repr(_broker_field(broker_pos, "quantity"))[:80],
                        "entry_price": repr(_broker_field(broker_pos, "entry_price"))[:80],
                    }
                )
                logger.critical(
                    "PositionManager: the broker holds %s but its record is unusable (%s) — exposure "
                    "exists that this process cannot track; it was NOT adopted and needs an operator",
                    symbol,
                    "; ".join(problems),
                )
                continue
            logger.warning(
                "PositionManager: adopting %s held by the broker but absent from persisted state — "
                "it was opened while this process was down and has been unmanaged since",
                symbol,
            )
            reconciled[symbol] = adopted

        return reconciled

    def unadopted_broker_positions(self) -> list[dict[str, Any]]:
        """Broker-held positions the last reconciliation could not adopt, with why.

        Each entry means real exposure that this manager does not track. A caller
        that gates new risk on reconciliation health should treat a non-empty
        list as unverified.
        """
        return list(getattr(self, "_unadopted_broker_positions", []))

    @staticmethod
    def _parse_broker_position(broker_pos: Any, symbol: str) -> tuple[Position | None, list[str]]:
        """Build a Position from a broker record; ``(None, problems)`` when it is unusable.

        Requires a recognisable side, a positive finite quantity and a positive
        finite entry price. Nothing is defaulted: a missing side is not a long
        and a missing quantity or basis is not zero (HFX-POS-012,
        HFX-EXEC-009, HFX-RECON-003).
        """
        problems: list[str] = []
        side = _canonical_side(_broker_field(broker_pos, "side"))
        if side is None:
            problems.append("side missing or not recognised")
        quantity = _positive_finite_or_none(_broker_field(broker_pos, "quantity"))
        if quantity is None:
            problems.append("quantity missing or not a positive finite number")
        entry_price = _positive_finite_or_none(_broker_field(broker_pos, "entry_price"))
        if entry_price is None:
            problems.append("entry price missing or not a positive finite number")
        if problems or side is None or quantity is None or entry_price is None:
            return None, problems
        return (
            Position(
                position_id=str(_broker_field(broker_pos, "id") or f"broker-{symbol}"),
                symbol=symbol,
                side=side,
                quantity=quantity,
                entry_price=entry_price,
                strategy_id="broker_reconciliation",
            ),
            [],
        )

    @staticmethod
    def _position_from_broker(broker_pos: Any, symbol: str) -> Position | None:
        """Build a Position from a broker position object, or None if unusable."""
        position, problems = PositionManager._parse_broker_position(broker_pos, symbol)
        if position is None:
            logger.error("PositionManager: could not adopt broker position %s: %s", symbol, "; ".join(problems))
        return position


def _broker_field(record: Any, name: str) -> Any:
    """Read *name* from a broker position record, mapping or object.

    G-01. This loop used `getattr(p, name, None)` only. Brokers in this codebase
    do not agree on the shape: `OANDABroker.get_open_positions()` returns
    `list[dict]`, and a dict has no `.symbol` attribute — so `live_by_symbol`
    came back empty, **every persisted position was dropped as closed**, and no
    broker-only position was ever adopted. An empty broker view is the most
    dangerous possible misreading here, because it looks exactly like "the
    account is flat".

    `OANDABroker` now returns proper `Position` objects, which fixes the case
    that prompted this. The mapping path stays because it costs one function and
    the next broker adapter to return dicts should degrade to a wrong number, not
    to a silent flat account. An enum `side` is rendered via `.value` so string
    comparison downstream behaves the same for both shapes.
    """
    value = record.get(name) if isinstance(record, Mapping) else getattr(record, name, None)
    return getattr(value, "value", value)


# ── Null context manager for no-op span ───────────────────────────────────────


class _NullCtx:
    """Minimal context manager used when tracing is unavailable."""

    def __enter__(self) -> _NullCtx:
        return self

    def __exit__(self, *_: Any) -> None:
        pass


# ── Module-level singleton ─────────────────────────────────────────────────────

position_manager = PositionManager()
