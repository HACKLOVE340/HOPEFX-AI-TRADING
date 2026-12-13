# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Position reconciliation loop.

Runs as a background asyncio task. Every `interval_seconds` (default: 10) it:
1. Loads open positions from the DB (positions table)
2. Compares them against the in-memory broker/paper state
3. Logs discrepancies and alerts on gaps (RECONCILE_GAP)
4. Updates unrealized P&L on each position using latest market price

This is intentionally conservative: it logs and alerts on mismatches but
does NOT auto-close positions without explicit configuration, to avoid
unintended trades in production.
"""

from __future__ import annotations

import asyncio

from core.task_handles import spawn
import logging
import os
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime, timezone
from typing import Any, Protocol

from core.side import LONG_SPELLINGS, SHORT_SPELLINGS

UTC = timezone.utc

logger = logging.getLogger(__name__)


class _PositionRecord(Protocol):
    """Database position fields consumed by the reconciliation helpers."""

    id: Any
    symbol: str
    quantity: Any
    entry_price: Any
    side: Any
    current_price: Any
    unrealized_pnl: Any


_reconciler_task: asyncio.Task[Any] | None = None

# Spellings of a position side that `database.models.Position.side` actually
# holds. It is a free-text String(10); `database/repositories/position_repository.py`
# nets quantity for both "long" and "buy", which is the evidence that both are
# written. Compared case-insensitively — see `_calc_pnl`. The sets are the ones
# in core/side.py, the repository's single side vocabulary (MASTER_OUTSTANDING §A9).
_LONG_SIDES = LONG_SPELLINGS
_SHORT_SIDES = SHORT_SPELLINGS

# How many consecutive mismatches for the same symbol before escalating to ERROR
_MISMATCH_ALERT_THRESHOLD = 3

# Drift thresholds — breach either to trigger RiskHaltEvent
_DRIFT_QTY_THRESHOLD = float(os.getenv("RECONCILER_DRIFT_QTY", "1.0"))  # units
_DRIFT_VALUE_THRESHOLD = float(os.getenv("RECONCILER_DRIFT_VALUE", "100.0"))  # USD

# Max per-symbol notional exposure (USD). The exposure invariant flags any symbol
# whose summed open notional exceeds this (No Hidden Exposure).
_MAX_SYMBOL_EXPOSURE_USD = float(os.getenv("RISK_MAX_SYMBOL_EXPOSURE_USD", "1000000.0"))

# Approved portfolio VaR limit (USD, positive loss magnitude). 0 disables the
# per-cycle VaR invariant (No Hidden Risk).
_APPROVED_VAR_USD = float(os.getenv("RISK_APPROVED_VAR_USD", "0"))


_HELD_TASKS: set[asyncio.Task[Any]] = set()  # strong refs to fire-and-forget tasks; discarded on completion


def _unadopted_broker_positions() -> tuple[list[Any], str | None]:
    """The process PositionManager's unadopted broker positions, or why they cannot be read."""
    try:
        from execution.position_manager import position_manager as _pm

        reader = getattr(_pm, "unadopted_broker_positions", None)
        if not callable(reader):
            return [], None
        return list(reader()), None
    except Exception as exc:
        return [], f"cannot read unadopted broker positions: {type(exc).__name__}"


async def _retry_unresolved_persistence() -> None:
    """Re-persist positions whose broker-proven close/reduce never reached Redis.

    Until a write succeeds the symbol stays unresolved and new risk in it is
    refused; nothing else in production retried it, so one Redis blip refused
    opens in that symbol until restart.
    """
    try:
        from execution.position_manager import position_manager as _pm

        retry = getattr(_pm, "retry_all_unresolved_persistence", None)
        if not callable(retry):
            return
        outcome = await retry()
    except Exception as exc:
        logger.error("Reconciler: unresolved position-state retry failed: %s", exc)
        return
    still = sorted(symbol for symbol, ok in outcome.items() if not ok)
    if still:
        logger.error("Reconciler: position state still unresolved for %s", ", ".join(still))


def _symbol_key(symbol: Any) -> str:
    try:
        from utils.symbol import canonical

        return str(canonical(str(symbol).strip())).upper()
    except Exception:
        return str(symbol).strip().upper().replace("_", "").replace("/", "")


def _still_held(unadopted: list[Any], raw_positions: list[Any]) -> list[Any]:
    """Unadopted entries whose exposure the live broker snapshot still shows.

    Conservative by construction: only an entry with a usable symbol that is
    absent from every record of the snapshot is dropped. Anything else -- a
    non-dict entry, a missing or blank symbol, a snapshot record without a
    readable symbol -- keeps the entry, so the latch is never cleared while
    exposure may exist.
    """
    held: set[str] = set()
    for position in raw_positions:
        sym = position.get("symbol") if isinstance(position, dict) else getattr(position, "symbol", None)
        if not sym or not str(sym).strip():
            return list(unadopted)  # an unreadable record could be the exposure
        held.add(_symbol_key(sym))
    kept = []
    for entry in unadopted:
        sym = entry.get("symbol") if isinstance(entry, dict) else None
        if not sym or not str(sym).strip() or _symbol_key(sym) in held:
            kept.append(entry)
    return kept


class PositionReconciler:
    """
    Lightweight reconciler that keeps the DB positions table in sync with
    the in-memory broker state and refreshes unrealized P&L.

    Polls every ``interval_seconds`` (default 10 s per the problem spec).
    Emits a WARNING for each mismatch and escalates to ERROR after
    ``_MISMATCH_ALERT_THRESHOLD`` consecutive mismatches for the same symbol.
    """

    def __init__(
        self,
        session_factory: Callable[[], AbstractContextManager[Any]],
        broker: Any | None = None,
        risk_manager: Any | None = None,
        ws_manager: Any | None = None,
        alert_engine: Any | None = None,
        interval_seconds: int = 10,
        drift_qty_threshold: float = _DRIFT_QTY_THRESHOLD,
        drift_value_threshold: float = _DRIFT_VALUE_THRESHOLD,
    ) -> None:
        self._sf = session_factory
        self._broker = broker
        self._risk_manager = risk_manager
        self._ws = ws_manager
        self._alert_engine = alert_engine
        self._interval = interval_seconds
        self._drift_qty = drift_qty_threshold
        self._drift_value = drift_value_threshold
        self._running = False
        self._cycles = 0
        self._mismatches = 0
        # Track consecutive mismatches per symbol for gap alerting
        self._consecutive_mismatches: dict[str, int] = {}
        # Track symbols already halted this session to avoid repeat halts
        self._halted_symbols: set[str] = set()

    async def start(self) -> None:
        self._running = True
        logger.info("Position reconciler started (interval=%ds)", self._interval)
        _t = asyncio.create_task(self._loop())
        _HELD_TASKS.add(_t)
        _t.add_done_callback(_HELD_TASKS.discard)

    async def stop(self) -> None:
        self._running = False

    async def _loop(self) -> None:
        while self._running:
            try:
                await self._reconcile_once()
            except Exception as exc:
                logger.error("Reconciliation cycle error: %s", exc)
            await asyncio.sleep(self._interval)

    async def _reconcile_once(self) -> None:
        self._cycles += 1
        await _retry_unresolved_persistence()
        try:
            from database.models import Position as DBPosition
        except ImportError:
            return

        # The broker snapshot is the authority for exposure.  A successful
        # snapshot, including an honest empty list, is the only event allowed
        # to clear the RiskManager's restart-persistent unknown-state latch.
        broker_positions: dict[str, Any] = {}
        broker_snapshot_available = False
        if self._broker and hasattr(self._broker, "get_positions"):
            try:
                raw = self._broker.get_positions()
                if asyncio.iscoroutine(raw):
                    raw = await raw
                if raw is None:
                    raise RuntimeError("broker returned no position snapshot")
                raw_positions = list(raw)
                for position in raw_positions:
                    if isinstance(position, dict):  # noqa: SIM108 — audit-critical branch
                        symbol = position.get("symbol")
                    else:
                        symbol = getattr(position, "symbol", None)
                    if symbol:
                        broker_positions[str(symbol)] = position
                broker_snapshot_available = True
                if self._risk_manager is not None:
                    # K5: exposure the PositionManager could not adopt is real and
                    # untracked; it keeps the latch set instead of being cleared.
                    unadopted, why = _unadopted_broker_positions()
                    # The list is written at startup restore only. An entry
                    # whose instrument this live snapshot no longer holds (the
                    # operator closed it) is stale; one still held in any
                    # spelling, or with no usable symbol, keeps the latch.
                    unadopted = _still_held(unadopted, raw_positions)
                    if why is not None:
                        self._risk_manager.mark_position_state_unknown(why)
                    elif unadopted:
                        symbols = sorted({str(u.get("symbol", "?")) for u in unadopted if isinstance(u, dict)})
                        self._risk_manager.mark_position_state_unknown(
                            f"broker holds {len(unadopted)} position(s) the position manager could not adopt: "
                            f"{', '.join(symbols) or '?'}",
                        )
                    else:
                        self._risk_manager.clear_position_state_unknown(raw_positions)
            except Exception as exc:
                logger.warning("Could not fetch broker positions: %s", exc)
                if self._risk_manager is not None:
                    self._risk_manager.mark_position_state_unknown(
                        f"authoritative broker position snapshot unavailable: {exc}",
                    )
        elif self._risk_manager is not None:
            self._risk_manager.mark_position_state_unknown(
                "authoritative broker position source is not configured",
            )

        with self._sf() as session:
            db_positions = session.query(DBPosition).filter_by(status="open").all()

        # Broker-side orphans: positions the broker holds that no open DB row
        # covers. Checked before the empty-DB early return so that a broker-only
        # position is not hidden when the DB has no open rows.
        if broker_snapshot_available:
            self._check_broker_orphans({p.symbol for p in db_positions}, broker_positions)

        if not db_positions:
            return

        # Fetch latest prices and update unrealized P&L
        updated = 0
        # Aggregate book value (DB vs broker) for the constitutional
        # reconciliation invariant run after the loop.
        agg_db_value = 0.0
        agg_broker_value = 0.0
        have_broker_values = False
        # Per-symbol notional exposure (sums multiple positions on the same
        # symbol) for the No Hidden Exposure invariant run after the loop.
        symbol_exposure: dict[str, float] = {}
        for pos in db_positions:
            price = await self._get_price(pos.symbol)
            if price is not None:
                updated += self._update_pnl_and_exposure(pos, price, symbol_exposure)
            # No live price: P&L and exposure are skipped, but the presence and
            # quantity drift checks below do not need a price and still run.

            # ── Drift detection ───────────────────────────────────────────────
            if broker_snapshot_available:
                if pos.symbol not in broker_positions:
                    self._mismatches += 1
                    self._consecutive_mismatches[pos.symbol] = self._consecutive_mismatches.get(pos.symbol, 0) + 1
                    count = self._consecutive_mismatches[pos.symbol]
                    if count >= _MISMATCH_ALERT_THRESHOLD:
                        logger.error(
                            "RECONCILE_GAP: position %s (%s) missing from broker "
                            "for %d consecutive cycles — manual review required",
                            pos.id,
                            pos.symbol,
                            count,
                        )
                    else:
                        logger.warning(
                            "RECONCILE: position %s (%s) in DB but not in broker state",
                            pos.id,
                            pos.symbol,
                        )
                else:
                    # Symbol present — check quantity and value drift
                    self._consecutive_mismatches.pop(pos.symbol, None)
                    broker_pos = broker_positions[pos.symbol]
                    raw_broker_qty = (
                        broker_pos.get("quantity", broker_pos.get("qty", 0))
                        if isinstance(broker_pos, dict)
                        else getattr(broker_pos, "quantity", 0)
                    )
                    broker_qty = float(raw_broker_qty) if raw_broker_qty is not None else 0.0
                    db_qty = float(pos.quantity or 0)
                    qty_diff = abs(db_qty - broker_qty)

                    if price is not None:
                        db_value = db_qty * price
                        broker_value = broker_qty * price
                        value_diff = abs(db_value - broker_value)
                        agg_db_value += db_value
                        agg_broker_value += broker_value
                        have_broker_values = True
                    else:
                        db_value = broker_value = 0.0
                        value_diff = 0.0

                    if qty_diff > self._drift_qty or (price is not None and value_diff > self._drift_value):
                        await self._trigger_drift_halt(
                            symbol=pos.symbol,
                            db_qty=db_qty,
                            broker_qty=broker_qty,
                            qty_diff=qty_diff,
                            db_value=db_value,
                            broker_value=broker_value,
                            value_diff=value_diff,
                        )

        # ── Constitutional reconciliation invariant (feature-flagged) ─────────
        # Aggregate book value the platform believes (DB) vs. what the broker
        # reports must reconcile.  In MONITOR mode this only logs; in ENFORCE
        # mode a CONSTITUTIONAL breach trips the kill switch (No Hidden Loss).
        if have_broker_values:
            await self._enforce_reconciliation(agg_db_value, agg_broker_value)

        # ── Per-symbol exposure invariant (feature-flagged) ───────────────────
        if symbol_exposure:
            self._enforce_exposure(symbol_exposure)

        # ── Portfolio VaR invariant (No Hidden Risk, feature-flagged) ─────────
        if _APPROVED_VAR_USD > 0:
            self._enforce_var()

        if updated:
            logger.debug(
                "Reconciler cycle %d: updated P&L for %d positions",
                self._cycles,
                updated,
            )

        # Broadcast updated positions over WebSocket
        if self._ws and updated:
            try:
                await self._ws.broadcast_to_all(
                    {
                        "type": "positions_updated",
                        "count": updated,
                        "timestamp": datetime.now(UTC).isoformat(),
                    },
                )
            except Exception as _exc:
                logger.debug("Suppressed exception: %s", _exc)

    def _update_pnl_and_exposure(self, pos: _PositionRecord, price: float, symbol_exposure: dict[str, float]) -> int:
        """Refresh unrealized P&L for one DB position and accumulate its exposure.
        Needs a live price. Returns 1 if the DB row was updated, else 0."""
        from database.models import Position as DBPosition

        symbol_exposure[pos.symbol] = symbol_exposure.get(pos.symbol, 0.0) + abs(float(pos.quantity or 0) * price)

        pnl = self._calc_pnl(pos, price)
        with self._sf() as session:
            db_pos = session.query(DBPosition).filter_by(id=pos.id).first()
            if db_pos:
                db_pos.current_price = price
                db_pos.unrealized_pnl = pnl
                session.commit()
                return 1
        return 0

    def _check_broker_orphans(self, db_symbols: set[str], broker_positions: dict[str, Any]) -> None:
        """Flag broker-open positions that have no open DB row. Uses the same
        escalation policy as the DB-side missing-from-broker check. Does not need a price."""
        for symbol in broker_positions:
            key = "broker-orphan:" + str(symbol)
            if symbol in db_symbols:
                self._consecutive_mismatches.pop(key, None)
                continue
            self._mismatches += 1
            count = self._consecutive_mismatches.get(key, 0) + 1
            self._consecutive_mismatches[key] = count
            if count >= _MISMATCH_ALERT_THRESHOLD:
                logger.error(
                    "RECONCILE_GAP: broker holds %s with no open DB position for %d consecutive cycles — manual review required",
                    symbol,
                    count,
                )
            else:
                logger.warning("RECONCILE: broker holds %s with no open DB position", symbol)

    async def _enforce_reconciliation(self, db_value: float, broker_value: float) -> None:
        """Run the constitutional reconciliation invariant on aggregate book value
        and, in ENFORCE mode, trip the kill switch on a CONSTITUTIONAL breach.

        Fail-safe: any error here is logged and swallowed — a bug in the
        invariant layer must never crash the reconciliation loop.
        """
        try:
            from invariants.enforcement import enforce_reconciliation

            result = enforce_reconciliation(
                internal_value=db_value,
                external_value=broker_value,
                value_tol=self._drift_value,
            )
            if result.should_halt:
                reason = (
                    f"Reconciliation breach: DB book ${db_value:.2f} vs broker ${broker_value:.2f} — {result.reason}"
                )
                logger.critical("RECONCILE_KILL: %s", reason)
                try:
                    from kill_switch import get_kill_switch

                    get_kill_switch().activate(reason)
                except Exception as ks_exc:
                    logger.error("Could not activate kill switch on reconciliation breach: %s", ks_exc)
        except Exception as exc:
            logger.warning("Reconciliation invariant check failed (suppressed): %s", exc)

    def _enforce_exposure(self, symbol_exposure: dict[str, float]) -> None:
        """Run the No Hidden Exposure invariant on per-symbol notional. In MONITOR
        mode this only logs; in ENFORCE mode an over-limit symbol is surfaced via
        the facade (and counted) for the control center. Fail-safe: swallow errors.
        """
        try:
            from invariants.enforcement import enforce_exposure

            limits = dict.fromkeys(symbol_exposure, _MAX_SYMBOL_EXPOSURE_USD)
            result = enforce_exposure(symbol_exposure, limits)
            if result.violations:
                logger.warning("EXPOSURE: %s", result.reason)
        except Exception as exc:
            logger.warning("Exposure invariant check failed (suppressed): %s", exc)

    def _enforce_var(self) -> None:
        """Run the portfolio-VaR invariant each cycle (No Hidden Risk): current
        VaR must stay within the approved limit. Reads the live risk manager;
        MONITOR logs, fail-safe (errors suppressed)."""
        try:
            from core.app_state import app_state

            rm = getattr(app_state, "risk_manager", None)
            if rm is None or not hasattr(rm, "value_at_risk"):
                return
            current_var = abs(float(rm.value_at_risk()))
            from invariants.enforcement import enforce_var

            result = enforce_var(current_var, _APPROVED_VAR_USD)
            if result.violations:
                logger.warning("VAR: %s", result.reason)
        except Exception as exc:
            logger.warning("VaR invariant check failed (suppressed): %s", exc)

    async def _trigger_drift_halt(
        self,
        symbol: str,
        db_qty: float,
        broker_qty: float,
        qty_diff: float,
        db_value: float,
        broker_value: float,
        value_diff: float,
    ) -> None:
        """
        Trigger a RiskHaltEvent and notify via alert engine when broker
        positions diverge from DB positions beyond configured thresholds.
        """
        if symbol in self._halted_symbols:
            return  # already halted this session — don't spam

        self._halted_symbols.add(symbol)
        reason = (
            f"Position drift on {symbol}: "
            f"DB qty={db_qty:.4f} broker qty={broker_qty:.4f} "
            f"(diff={qty_diff:.4f} units / ${value_diff:.2f})"
        )
        logger.error("POSITION DRIFT HALT: %s", reason)

        # Publish typed RiskHaltEvent
        try:
            from events.typed_events import (
                EventEnvelope,
                PositionDriftEvent,
                RiskHaltEvent,
                publish_sync,
            )

            drift_event = PositionDriftEvent(
                symbol=symbol,
                db_quantity=db_qty,
                broker_quantity=broker_qty,
                quantity_diff=qty_diff,
                db_value=db_value,
                broker_value=broker_value,
                value_diff=value_diff,
            )
            publish_sync(
                EventEnvelope.wrap(
                    source="position_reconciler",
                    payload=drift_event,
                ),
            )
            halt_event = RiskHaltEvent(
                reason=reason,
                triggered_by="position_reconciler",
            )
            publish_sync(
                EventEnvelope.wrap(
                    source="position_reconciler",
                    payload=halt_event,
                ),
            )
        except Exception as ev_exc:
            logger.warning("Could not publish drift events: %s", ev_exc)

        # Notify via alert engine
        if self._alert_engine is not None:
            try:
                # Positional: send_alert(level, message, data). The previous call
                # passed title=, which is not a parameter, so every drift alert
                # raised TypeError into the except below (F248).
                await self._alert_engine.send_alert(
                    "critical",
                    f"⚠ Position Drift Detected: {reason}",
                    {"event": "position_drift", "reason": reason},
                )
            except Exception as ae_exc:
                logger.error("Alert engine notification failed: %s", ae_exc)

        # Instruct risk manager to halt if available
        try:
            from core.app_state import app_state

            rm = getattr(app_state, "risk_manager", None)
            if rm is not None and hasattr(rm, "_halt_trading"):
                rm._halt_trading(reason, duration_hours=1.0)
                logger.error("Risk manager halted due to position drift on %s", symbol)
        except Exception as rm_exc:
            logger.warning("Could not halt risk manager: %s", rm_exc)

    async def _get_price(self, symbol: str) -> float | None:
        """Fetch the latest price from the platform's own market-data feed.

        Reads `data_layer.orchestrator` — the canonical public surface for
        market data (see CLAUDE.md "Canonical vs. legacy directories") —
        rather than a third-party feed. `data_layer.orchestrator.orchestrator`
        is the module-level singleton the rest of the codebase reads.

        Previously this pulled `XAUUSD` from yfinance, which does not quote
        that symbol (its gold tickers are `GC=F` / `XAUUSD=X`) and failed
        silently at `logger.debug`. See MASTER_OUTSTANDING A10. Do not add a
        yfinance ticker for XAUUSD here or anywhere else — CLAUDE.md explains
        why (Yahoo delisted XAUUSD spot; a previous hand-maintained copy
        quietly served delisted `GC=F` futures as spot).

        A `None` return means "refuse": the caller (`_reconcile_once`) skips
        this position for the cycle rather than reconciling against a
        fabricated price, and that refusal is now logged at ERROR — loud,
        not swallowed — so a reconciler that cannot price a position leaves
        a trace instead of a quietly healthy-looking cycle counter.
        """
        try:
            from data_layer.orchestrator import orchestrator

            tick = orchestrator.get_latest_tick(symbol)
        except Exception as exc:
            logger.error(
                "RECONCILE_PRICE_UNAVAILABLE: data_layer.orchestrator raised fetching %s: %s",
                symbol,
                exc,
            )
            return None

        if tick is None or getattr(tick, "mid", None) is None:
            logger.error(
                "RECONCILE_PRICE_UNAVAILABLE: no live price for %s from data_layer.orchestrator "
                "— this position is skipped for the current reconciliation cycle",
                symbol,
            )
            return None

        return float(tick.mid)

    @staticmethod
    def _calc_pnl(pos: _PositionRecord, current_price: float) -> float:
        """Unrealized P&L for one open position.

        This compared `pos.side == "buy"` and nothing else.
        `database.models.Position.side` is a free-text `String(10)` holding more
        than one spelling — the proof is in this repository, in SQL:
        `database/repositories/position_repository.py:147` nets open quantity
        with a case for `"long"` *and* a case for `"buy"`, because both are
        written. So a long stored as `"long"` fell through to the short branch
        and was priced with its sign inverted: a 2-unit long at 1900 marked at
        1950 reconciled as **-$100** instead of +$100.

        That number is not only displayed. `_reconcile_once` writes it back with
        `db_pos.unrealized_pnl = pnl` and broadcasts it over the WebSocket.

        The alias sets come from `core/side.py`, which `brokers/base.py` and the
        position repository also read. They are not imported from
        `brokers/base.py`: that would execute `brokers/__init__.py` — the whole
        broker package, optional-SDK guards and all — for a string comparison,
        and invert the core-to-brokers dependency (MASTER_OUTSTANDING A9).
        """
        qty = pos.quantity or 0.0
        entry = pos.entry_price or 0.0
        side = str(pos.side or "").strip().lower()

        if side in _LONG_SIDES:
            return (current_price - entry) * qty
        if side not in _SHORT_SIDES:
            # Still returns a number — the caller writes one to the database
            # either way — but never picks a direction in silence, which is how
            # "long" stayed inverted without anyone noticing.
            logger.error(
                "RECONCILE: position side %r is not a recognised long or short spelling; "
                "pricing it as a short. Known: %s / %s",
                pos.side,
                sorted(_LONG_SIDES),
                sorted(_SHORT_SIDES),
            )
        return (entry - current_price) * qty

    def broker_orphan_symbols(self) -> list[str]:
        """Read-only. Symbols the broker holds with no open DB position in the latest
        reconciliation cycles. The count is the number of consecutive cycles it has
        persisted. Reads the mismatch state; does not check the broker or the DB."""
        prefix = "broker-orphan:"
        return sorted(
            k[len(prefix) :] for k, n in self._consecutive_mismatches.items() if k.startswith(prefix) and n >= 1
        )

    @property
    def stats(self) -> dict[str, int | bool]:
        return {
            "cycles": self._cycles,
            "mismatches": self._mismatches,
            "running": self._running,
        }


def start_reconciler(
    session_factory: Callable[[], AbstractContextManager[Any]],
    broker: Any | None = None,
    ws_manager: Any | None = None,
    interval_seconds: int = 10,
) -> PositionReconciler:
    """Create and start the reconciler. Returns the instance for status queries."""
    rec = PositionReconciler(
        session_factory=session_factory,
        broker=broker,
        ws_manager=ws_manager,
        interval_seconds=interval_seconds,
    )
    # require_loop: `_start(rec)` only returns when the reconciler stops. Scheduling
    # it is right; running it synchronously would hang whoever called the factory, so
    # `spawn` refuses rather than falling back, and the reference is held either way.
    spawn(_start(rec), name="position_reconciler", require_loop=True)
    return rec


async def _start(rec: PositionReconciler) -> None:
    await rec.start()
