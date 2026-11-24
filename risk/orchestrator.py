# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
risk/orchestrator.py
=====================
RiskOrchestrator — central risk control surface for the nuclear supervisor
and any other component that needs to dynamically adjust risk limits.

Responsibilities
----------------
1. set_max_risk(fraction)   — clamp the global max-risk budget [0, 1].
   0.0 = no new risk (nuclear mode), 1.0 = full budget restored.
2. activate_hedge_mode()    — open inverse/hedge positions on a symbol.
3. deactivate_hedge_mode()  — close hedge positions and restore normal mode.
4. get_current_exposure()   — return current portfolio risk exposure [0, 1].
5. get_status()             — snapshot of all risk parameters.

The orchestrator is a thin coordination layer.  It delegates actual order
placement to the broker adapter and actual position sizing to RiskManager.
Both are injected lazily to avoid circular imports.

Thread / async safety
---------------------
All public methods are async-safe.  Internal state is protected by an
asyncio.Lock so concurrent callers (supervisor + engine) do not race.

Usage
-----
    from risk.orchestrator import risk_orchestrator

    await risk_orchestrator.set_max_risk(0.0)          # nuclear
    await risk_orchestrator.set_max_risk(0.15)         # hedge
    await risk_orchestrator.activate_hedge_mode("XAU_USD")
    exposure = await risk_orchestrator.get_current_exposure()
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# ── Prometheus metrics ────────────────────────────────────────────────────────
try:
    from prometheus_client import Counter, Gauge

    _ORCH_MAX_RISK_GAUGE = Gauge(
        "hopefx_orchestrator_max_risk_fraction",
        "Current max-risk fraction set by RiskOrchestrator [0, 1]",
    )
    _ORCH_HEDGE_ACTIVE_GAUGE = Gauge(
        "hopefx_orchestrator_hedge_active",
        "1 when hedge mode is active, 0 otherwise",
    )
    _ORCH_EXPOSURE_GAUGE = Gauge(
        "hopefx_orchestrator_current_exposure",
        "Current portfolio risk exposure fraction [0, 1]",
    )
    _ORCH_RISK_EVENTS_TOTAL = Counter(
        "hopefx_orchestrator_risk_events_total",
        "Total risk control events (set_max_risk, hedge activate/deactivate)",
        ["event_type"],
    )
    _PROM_ORCH_AVAILABLE = True
except ImportError:
    _PROM_ORCH_AVAILABLE = False

# ── Hedge order capability ────────────────────────────────────────────────────

_HEDGE_CALL = "place_order(symbol=, units=, order_type=, label=) with signed units and no side"


def hedge_order_problem(place: Any, adapter: str, **call: Any) -> str | None:
    """Why *place* (adapter *adapter*'s order method) cannot take the hedge call.

    ``None`` when its signature accepts it. The caller looks the method up
    (``getattr(broker, "place_order", None)``), so this inspection is not
    itself an order call site.

    Decided from the adapter's DECLARED signature, before anything is sent. The
    call used to be made blind: no adapter the engine can inject accepts it
    (measured 2026-11-24 -- every ``BrokerFactory`` class and ``OANDAStream``
    require a ``side``, BaseBroker adapters a ``quantity``, and ``MT5Bridge``
    has no ``place_order``), so every real activation failed with a bare
    ``TypeError``, which cannot be told apart from one raised inside a broker
    after it had sent the order.

    It is not translated to those signatures on purpose: ``hedge_units``
    (default 1000) would be 1000 oz on OANDA against the engine's
    ``MAX_LIVE_POSITION_SIZE`` of 1 oz, and this path runs no kill switch, risk
    manager, approval token or decision ledger. Wiring it to a venue is an owner
    decision, not a signature fix.
    """
    call = call or {"symbol": "XAU_USD", "units": -1.0, "order_type": "MARKET", "label": "NUCLEAR_HEDGE"}
    if not callable(place):
        return f"hedge needs a broker adapter accepting {_HEDGE_CALL}; {adapter} has no place_order"
    try:
        signature = inspect.signature(place)
    except (TypeError, ValueError):
        return f"hedge needs a broker adapter accepting {_HEDGE_CALL}; {adapter}.place_order has no readable signature"
    try:
        signature.bind(**call)
    except TypeError as exc:
        return (
            f"hedge needs a broker adapter accepting {_HEDGE_CALL}; "
            f"{adapter}.place_order{signature} does not ({exc}). No shipped adapter does: nothing was sent"
        )
    return None


# ── Data classes ──────────────────────────────────────────────────────────────


@dataclass
class HedgePosition:
    """Tracks an open hedge position."""

    symbol: str
    units: float
    direction: str  # "short" or "long"
    opened_at: float = field(default_factory=time.time)
    order_id: str | None = None


@dataclass
class RiskSnapshot:
    """Point-in-time risk state."""

    max_risk_fraction: float
    current_exposure: float
    hedge_active: bool
    hedge_positions: list[HedgePosition]
    trading_allowed: bool
    timestamp: float = field(default_factory=time.time)


# ── Orchestrator ──────────────────────────────────────────────────────────────


class RiskOrchestrator:
    """
    Central risk control surface.

    Parameters
    ----------
    default_max_risk : float
        Starting max-risk fraction (default 1.0 = full budget).
    hedge_units : float
        Default units for hedge positions (default 1000). On OANDA XAU_USD a
        unit is one troy ounce, so 1000 would be 10 standard lots -- not the
        0.01 lot this line used to claim (the engine caps live orders at 1 oz).
    broker : optional
        Broker adapter whose ``place_order`` accepts
        ``place_order(symbol=, units=, order_type=, label=)`` (signed units, no
        side). Injected lazily if not provided at construction. No shipped
        adapter accepts that call (see ``hedge_order_problem``), so with a real
        adapter every hedge is refused before the broker is called.
    """

    # Default path for hedge-state persistence (env-overridable)
    _DEFAULT_STATE_FILE = Path(os.environ.get("RISK_ORCHESTRATOR_STATE_FILE", "risk_orchestrator_state.json"))

    def __init__(
        self,
        default_max_risk: float = 1.0,
        hedge_units: float = 1_000.0,
        broker: Any | None = None,
        state_file: Any | None = None,
    ) -> None:
        self._max_risk: float = float(default_max_risk)
        self._hedge_units = hedge_units
        self._broker = broker
        self._hedge_active: bool = False
        self._hedge_positions: list[HedgePosition] = []
        self._trading_allowed: bool = True
        self._lock = asyncio.Lock()
        self._history: deque[dict[str, Any]] = deque(maxlen=200)  # last 200 risk events
        self._state_file: Path = Path(state_file) if state_file is not None else self._DEFAULT_STATE_FILE

        # Restore hedge positions from the previous process so we know which
        # hedges are already open and don't double-open them on restart.
        self._restore_state()

        logger.info(
            "RiskOrchestrator initialised | max_risk=%.2f hedge_units=%.0f state_file=%s",
            self._max_risk,
            self._hedge_units,
            self._state_file,
        )

    # ── State persistence ─────────────────────────────────────────────────────

    def _persist_state(self) -> None:
        """Write hedge positions and max_risk to disk for restart recovery."""
        try:
            state = {
                "max_risk": self._max_risk,
                "trading_allowed": self._trading_allowed,
                "hedge_active": self._hedge_active,
                "hedge_positions": [
                    {
                        "symbol": p.symbol,
                        "units": p.units,
                        "direction": p.direction,
                        "opened_at": p.opened_at,
                        "order_id": p.order_id,
                    }
                    for p in self._hedge_positions
                ],
            }
            self._state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")
            logger.debug("RiskOrchestrator state persisted to %s", self._state_file)
        except OSError as exc:
            logger.warning("RiskOrchestrator: could not persist state: %s", exc)

    def _restore_state(self) -> None:
        """Restore hedge positions and max_risk from disk on startup."""
        if not self._state_file.exists():
            return
        try:
            data = json.loads(self._state_file.read_text(encoding="utf-8"))
            self._max_risk = float(data.get("max_risk", self._max_risk))
            self._trading_allowed = bool(data.get("trading_allowed", True))
            self._hedge_active = bool(data.get("hedge_active", False))
            self._hedge_positions = [
                HedgePosition(
                    symbol=p["symbol"],
                    units=float(p["units"]),
                    direction=p["direction"],
                    opened_at=float(p.get("opened_at", time.time())),
                    order_id=p.get("order_id"),
                )
                for p in data.get("hedge_positions", [])
            ]
            logger.info(
                "RiskOrchestrator state restored | max_risk=%.2f hedge_active=%s hedge_positions=%d",
                self._max_risk,
                self._hedge_active,
                len(self._hedge_positions),
            )
        except Exception as exc:
            logger.warning("RiskOrchestrator: could not restore state: %s", exc)

    def _clear_state(self) -> None:
        """Remove the state file after hedge positions are fully closed."""
        try:
            if self._state_file.exists():
                self._state_file.unlink()
        except OSError as exc:
            logger.warning("RiskOrchestrator: could not clear state file: %s", exc)

    # ── Broker injection ──────────────────────────────────────────────────────

    def inject_broker(self, broker: Any) -> None:
        """Inject broker adapter after construction."""
        self._broker = broker
        logger.info("RiskOrchestrator: broker injected (%s)", type(broker).__name__)

    def _get_broker(self) -> Any | None:
        """Lazy-load broker from hopefx_engine if not injected."""
        if self._broker is not None:
            return self._broker
        try:
            # Access the module-level engine instance if available
            import hopefx_engine as _eng

            engine = getattr(_eng, "_engine_instance", None)
            if engine is not None:
                broker = getattr(engine, "_broker", None)
                if broker is not None:
                    self._broker = broker
                    return broker
        except Exception as _exc:
            logger.debug("Suppressed exception: %s", _exc)
        return None

    # ── Core risk controls ────────────────────────────────────────────────────

    async def set_max_risk(self, fraction: float) -> None:
        """
        Set the global max-risk budget.

        Parameters
        ----------
        fraction : float
            Risk fraction [0.0, 1.0].
            0.0 = no new positions (nuclear mode).
            1.0 = full budget restored.
        """
        fraction = float(max(0.0, min(1.0, fraction)))
        async with self._lock:
            old = self._max_risk
            self._max_risk = fraction
            self._trading_allowed = fraction > 0.0

            self._record_event(
                "set_max_risk",
                {
                    "old_fraction": old,
                    "new_fraction": fraction,
                    "trading_allowed": self._trading_allowed,
                },
            )

            logger.warning(
                "RiskOrchestrator: max_risk %.2f → %.2f | trading_allowed=%s",
                old,
                fraction,
                self._trading_allowed,
            )

            if _PROM_ORCH_AVAILABLE:
                try:
                    _ORCH_MAX_RISK_GAUGE.set(fraction)
                    _ORCH_RISK_EVENTS_TOTAL.labels(event_type="set_max_risk").inc()
                except Exception as _pe:
                    logger.debug("Prometheus orchestrator metric failed: %s", _pe)

            self._persist_state()

            # Propagate to RiskManager if available
            await self._propagate_to_risk_manager(fraction)

    async def _propagate_to_risk_manager(self, fraction: float) -> None:
        """Push the new max-risk fraction into RiskManager."""
        try:
            from risk.manager import risk_manager

            if hasattr(risk_manager, "config"):
                # RiskManager sizes from this canonical fractional field.
                risk_manager.config.max_position_size_pct = fraction * 0.02  # 2% base × fraction
                logger.debug(
                    "RiskManager updated: max_position_size_pct=%.4f",
                    risk_manager.config.max_position_size_pct,
                )
        except Exception as exc:
            logger.warning("Could not propagate risk to RiskManager: %s", exc)

    # ── Hedge mode ────────────────────────────────────────────────────────────

    async def activate_hedge_mode(self, symbol: str = "XAU_USD") -> bool:
        """
        Open an inverse hedge position on the given symbol.

        In nuclear/hedge mode we open a short on XAU_USD to offset long
        exposure.  The hedge size is self._hedge_units.

        Returns True only when the venue accepted the order and returned an id.

        State is mutated **after** the order, never before. Setting
        ``_hedge_active`` first meant a rejected order left the process, the
        state file, the Prometheus gauge and every dashboard reading "hedged"
        while the account carried no hedge — during the exact event the hedge
        exists for — and the duplicate-activation guard then latched, so no
        retry was possible without a restart (F81).
        """
        async with self._lock:
            if self._hedge_active:
                logger.info("Hedge already active — skipping duplicate activation")
                return True

            logger.warning("RiskOrchestrator: activating hedge mode on %s", symbol)

            broker = self._get_broker()
            order_id: str | None = None
            failure: str | None = None

            if broker is None:
                failure = "no broker configured"
            else:
                hedge_call = {
                    "symbol": symbol,
                    "units": -self._hedge_units,  # negative = short
                    "order_type": "MARKET",
                    "label": "NUCLEAR_HEDGE",
                }
                # Refused BEFORE the call when the adapter cannot take it.
                failure = hedge_order_problem(getattr(broker, "place_order", None), type(broker).__name__, **hedge_call)
                if failure is None:
                    try:
                        result = await broker.place_order(**hedge_call)
                        from execution.broker_call import read_order_answer

                        order_id, failure = read_order_answer(result)
                        if failure is None:
                            logger.info("Hedge order placed: %s", order_id)
                    except Exception as exc:
                        failure = f"{type(exc).__name__}: {exc}"

            if failure is not None:
                logger.error(
                    "HEDGE NOT PLACED on %s (%.0f units short) — %s. "
                    "The account is UNHEDGED and manual intervention is required.",
                    symbol,
                    self._hedge_units,
                    failure,
                )
                self._record_event(
                    "activate_hedge_failed",
                    {"symbol": symbol, "units": self._hedge_units, "error": failure},
                )
                self._alert_hedge_failure(symbol, failure)
                # _hedge_active stays False, nothing is appended, nothing is
                # persisted: the next call is a real retry.
                return False

            self._hedge_active = True
            self._hedge_positions.append(
                HedgePosition(
                    symbol=symbol,
                    units=self._hedge_units,
                    direction="short",
                    order_id=order_id,
                )
            )
            self._record_event(
                "activate_hedge",
                {
                    "symbol": symbol,
                    "units": self._hedge_units,
                    "order_id": order_id,
                },
            )

            if _PROM_ORCH_AVAILABLE:
                try:
                    _ORCH_HEDGE_ACTIVE_GAUGE.set(1.0)
                    _ORCH_RISK_EVENTS_TOTAL.labels(event_type="hedge_activate").inc()
                except Exception as _pe:
                    logger.debug("Prometheus hedge metric failed: %s", _pe)

            self._persist_state()
            return True

    @staticmethod
    def _alert_hedge_failure(symbol: str, reason: str) -> None:
        """Escalate an unplaced or unclosed hedge off the log."""
        try:
            from notifications import send_alert_nowait

            send_alert_nowait(
                "critical",
                f"HEDGE FAILURE on {symbol}: {reason}. Manual intervention required.",
                {"event": "hedge_failure", "symbol": symbol, "reason": reason},
            )
        except Exception as exc:  # nosec B110 — must never block the risk path
            logger.error("Could not alert hedge failure on %s: %s", symbol, exc)

    async def deactivate_hedge_mode(self) -> bool:
        """Close all open hedge positions and restore normal mode.

        Returns True only when every hedge was closed.

        F81's mirror image, and the worse half: this used to
        ``self._hedge_positions.clear()`` unconditionally, so a close order the
        venue rejected — or one attempted with no broker at all — dropped the
        position from tracking while the short stayed open at the venue. That
        leaves a live, unhedged, *untracked* short. A position that could not be
        closed is kept, and the mode stays active so a retry still has something
        to close.
        """
        async with self._lock:
            if not self._hedge_active:
                return True

            broker = self._get_broker()
            closed: list[str] = []
            still_open: list[HedgePosition] = []

            for pos in self._hedge_positions:
                if broker is None:
                    logger.error(
                        "No broker — hedge on %s NOT closed and still open at the venue. Manual close required.",
                        pos.symbol,
                    )
                    self._alert_hedge_failure(pos.symbol, "no broker configured to close the hedge")
                    still_open.append(pos)
                    continue
                close_call = {
                    "symbol": pos.symbol,
                    "units": pos.units,  # positive = buy back short
                    "order_type": "MARKET",
                    "label": "NUCLEAR_HEDGE_CLOSE",
                }
                cannot = hedge_order_problem(getattr(broker, "place_order", None), type(broker).__name__, **close_call)
                if cannot is not None:
                    logger.error("Hedge close on %s NOT sent (%s) — the short is STILL OPEN", pos.symbol, cannot)
                    self._alert_hedge_failure(pos.symbol, f"close not sent: {cannot}")
                    still_open.append(pos)
                    continue
                try:
                    # Close by placing opposite order
                    close_result = await broker.place_order(**close_call)
                    # The answer used to be discarded, so a refused or silent
                    # close dropped a still-open short from tracking.
                    from execution.broker_call import read_order_answer

                    _close_id, close_failure = read_order_answer(close_result)
                    if close_failure is not None:
                        logger.error(
                            "Hedge close on %s NOT confirmed (%s) — the short is STILL OPEN",
                            pos.symbol,
                            close_failure,
                        )
                        self._alert_hedge_failure(pos.symbol, f"close not confirmed: {close_failure}")
                        still_open.append(pos)
                        continue
                    closed.append(pos.symbol)
                    logger.info("Hedge closed on %s (order %s)", pos.symbol, _close_id)
                except Exception as exc:
                    logger.error("Failed to close hedge on %s: %s — the short is STILL OPEN", pos.symbol, exc)
                    self._alert_hedge_failure(pos.symbol, f"close failed: {type(exc).__name__}: {exc}")
                    still_open.append(pos)

            self._hedge_positions = still_open
            fully_closed = not still_open
            self._hedge_active = not fully_closed
            self._record_event(
                "deactivate_hedge" if fully_closed else "deactivate_hedge_partial",
                {"closed_symbols": closed, "still_open": [p.symbol for p in still_open]},
            )
            if fully_closed:
                logger.info("RiskOrchestrator: hedge mode deactivated")
            else:
                logger.error(
                    "RiskOrchestrator: hedge mode STILL ACTIVE — %d position(s) could not be closed",
                    len(still_open),
                )

            if _PROM_ORCH_AVAILABLE:
                try:
                    _ORCH_HEDGE_ACTIVE_GAUGE.set(0.0 if fully_closed else 1.0)
                    _ORCH_RISK_EVENTS_TOTAL.labels(event_type="hedge_deactivate").inc()
                except Exception as _pe:
                    logger.debug("Prometheus hedge deactivate metric failed: %s", _pe)

            if fully_closed:
                self._clear_state()
            else:
                self._persist_state()
            return fully_closed

    # ── Exposure query ────────────────────────────────────────────────────────

    async def get_current_exposure(self) -> float:
        """
        Return current portfolio risk exposure as a fraction [0, 1].

        Tries to read from the engine's trade logger or risk manager.
        Falls back to 0.5 (conservative estimate) if unavailable.
        """
        try:
            from risk.manager import risk_manager

            if hasattr(risk_manager, "get_current_exposure"):
                return float(risk_manager.get_current_exposure())
        except Exception as _exc:
            logger.debug("Suppressed exception: %s", _exc)

        try:
            from data_layer.orchestrator import orchestrator

            tick = orchestrator.get_latest_tick()
            if tick and hasattr(tick, "exposure"):
                return float(tick.exposure)
        except Exception as _exc:
            logger.debug("Suppressed exception: %s", _exc)

        # Derive from max_risk as a proxy
        exposure = min(1.0, 1.0 - self._max_risk + 0.1)
        if _PROM_ORCH_AVAILABLE:
            try:
                _ORCH_EXPOSURE_GAUGE.set(exposure)
            except Exception as _exc:
                logger.debug("Suppressed exception: %s", _exc)
        return exposure

    # ── Status ────────────────────────────────────────────────────────────────

    def get_status(self) -> dict[str, Any]:
        """Return a snapshot of current risk orchestrator state."""
        return {
            "max_risk_fraction": self._max_risk,
            "trading_allowed": self._trading_allowed,
            "hedge_active": self._hedge_active,
            "hedge_positions": [
                {
                    "symbol": p.symbol,
                    "units": p.units,
                    "direction": p.direction,
                    "order_id": p.order_id,
                    "age_seconds": round(time.time() - p.opened_at, 1),
                }
                for p in self._hedge_positions
            ],
            "event_count": len(self._history),
            "last_event": self._history[-1] if self._history else None,
        }

    def is_trading_allowed(self) -> bool:
        """Quick check — False when max_risk == 0 (nuclear mode)."""
        return self._trading_allowed

    def get_max_risk(self) -> float:
        """Return current max-risk fraction."""
        return self._max_risk

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _record_event(self, event_type: str, data: dict[str, Any]) -> None:
        """Append to internal audit history (capped at 200 entries)."""
        self._history.append(
            {
                "ts": time.time(),
                "type": event_type,
                **data,
            }
        )


# ── FastAPI router (optional) ─────────────────────────────────────────────────


def create_orchestrator_router(orchestrator_instance: RiskOrchestrator):
    """
    Create a FastAPI router exposing risk orchestrator controls via HTTP.

    Mount with:
        app.include_router(create_orchestrator_router(risk_orchestrator),
                           prefix="/risk/orchestrator", tags=["risk"])
    """
    try:
        from fastapi import APIRouter
        from pydantic import BaseModel, Field
    except ImportError:
        return None

    router = APIRouter()

    class SetMaxRiskRequest(BaseModel):
        fraction: float = Field(..., ge=0.0, le=1.0, description="Risk fraction [0, 1]")

    class HedgeRequest(BaseModel):
        symbol: str = Field(default="XAU_USD", description="Symbol to hedge")

    @router.get("/status")
    async def get_status():
        return orchestrator_instance.get_status()

    @router.post("/set_max_risk")
    async def set_max_risk(req: SetMaxRiskRequest):
        await orchestrator_instance.set_max_risk(req.fraction)
        return {"status": "ok", "max_risk": orchestrator_instance.get_max_risk()}

    @router.post("/hedge/activate")
    async def activate_hedge(req: HedgeRequest):
        placed = await orchestrator_instance.activate_hedge_mode(req.symbol)
        return {
            "status": "ok" if placed else "failed",
            "hedge_active": orchestrator_instance._hedge_active,
        }

    @router.post("/hedge/deactivate")
    async def deactivate_hedge():
        closed = await orchestrator_instance.deactivate_hedge_mode()
        return {
            "status": "ok" if closed else "failed",
            "hedge_active": orchestrator_instance._hedge_active,
        }

    @router.get("/exposure")
    async def get_exposure():
        exposure = await orchestrator_instance.get_current_exposure()
        return {"current_exposure": exposure}

    return router


# ── Module-level singleton ────────────────────────────────────────────────────

risk_orchestrator = RiskOrchestrator()
