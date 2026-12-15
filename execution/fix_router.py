# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications

"""
execution/fix_router.py
=======================
Event-driven FIX order router.

Flow
----
  hopefx:order  →  format FIX message  →  FIXAdapter.send_order()
                →  monitor fill / reject  →  publish fill to hopefx:order
                →  on breach / kill       →  halt and publish to hopefx:breach

Features
--------
- Subscribes to hopefx:order for order_request events.
- Formats each request into a FIXOrder (FIX 4.4 NewOrderSingle).
- Sends via the existing FIXAdapter (execution/fix_adapter.py).
- Smart routing: tries primary FIX session first; falls back to OANDA REST
  when FIX is unavailable or circuit-breaker is open.
- Monitors fills: logs fill price, quantity, latency, and slippage.
- On kill_event / breach received on hopefx:breach → stops accepting new orders.
- Publishes fill confirmations back to hopefx:order so other modules can track.
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
import time
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

UTC = timezone.utc

from core.event_bus import CH_BREACH, CH_ORDER, bus
from execution.fix_adapter import (
    FIXAdapter,
    FIXExecType,
    FIXFillReport,
    FIXOrderNotSent,
    FIXOrderOutcomeUnknown,
    FIXOrderRejected,
    FIXOrder,
    FIXOrdType,
    FIXSide,
    report_is_terminal,
)
from execution.order_gate import canonical_symbol

if TYPE_CHECKING:  # pragma: no cover - typing only
    from execution.order_gate import OrderGate

logger = logging.getLogger(__name__)

# ── config ────────────────────────────────────────────────────────────────────
FIX_CONFIG_FILE: str = os.environ.get("FIX_CONFIG_FILE", "fix.cfg")
FIX_SENDER_ID: str = os.environ.get("FIX_SENDER_COMP_ID", "HOPEFX")
FIX_TARGET_ID: str = os.environ.get("FIX_TARGET_COMP_ID", "BROKER")
FIX_HOST: str = os.environ.get("FIX_HOST", "127.0.0.1")
FIX_PORT: int = int(os.environ.get("FIX_PORT", "9876"))
FIX_USERNAME: str = os.environ.get("FIX_USERNAME", "")
FIX_PASSWORD: str = os.environ.get("FIX_PASSWORD", "")
DEFAULT_UNITS: float = float(os.environ.get("FIX_DEFAULT_UNITS", "1000"))
LATENCY_WARN_MS: float = float(os.environ.get("FIX_LATENCY_WARN_MS", "50"))
#: How many applied ExecIDs FIXRouter remembers for redelivery dedupe (FIX-002).
SEEN_EXEC_IDS_MAX: int = int(os.environ.get("FIX_SEEN_EXEC_IDS_MAX", "100000"))
#: How long a sent FIX market order may stay non-terminal before its outcome is
#: treated as unknown (halt, no resend). The adapter's single-report wait is 30 s.
FIX_ORDER_DEADLINE_S: float = float(os.environ.get("FIX_ORDER_DEADLINE_S", "30"))
_QTY_EPS = 1e-9

# Paper trading mode: when PAPER_TRADING=true, route all orders through
# PaperTradingBroker instead of FIX/OANDA. This is the required first step
# before any live execution.
_PAPER_MODE: bool = os.environ.get("PAPER_TRADING", "false").lower() == "true"


# ─────────────────────────────────────────────────────────────────────────────
# OANDA REST fallback sender
# ─────────────────────────────────────────────────────────────────────────────


_HELD_TASKS: set = set()  # strong refs to fire-and-forget tasks; discarded on completion


class _OandaFallback:
    """
    Sends market orders via OANDA v20 REST when FIX is unavailable.

    Returns a minimal fill dict on success, raises on failure.
    """

    def __init__(self) -> None:
        # Accept the same three credential names as brokers/factory.py so the
        # fallback path works regardless of which env var the operator set.
        self._api_key = (
            os.environ.get("OANDA_API_KEY")
            or os.environ.get("BROKER_OANDA_TOKEN")
            or os.environ.get("OANDA_ACCESS_TOKEN")
            or ""
        )
        self._account_id = os.environ.get("OANDA_ACCOUNT_ID", "")
        self._practice = os.environ.get("OANDA_PRACTICE", "true").lower() != "false"
        env_prefix = "practice" if self._practice else "trade"
        self._base_url = f"https://{env_prefix}-api.oanda.com"

        if not self._api_key:
            logger.warning(
                "_OandaFallback: no OANDA API key found. "
                "Set OANDA_API_KEY, BROKER_OANDA_TOKEN, or OANDA_ACCESS_TOKEN. "
                "Orders via the FIX fallback path will fail."
            )

    async def send(self, symbol: str, direction: str, units: float) -> dict[str, Any]:
        """Place a market order; return fill dict."""
        import aiohttp

        # OANDA uses negative units for SELL
        oanda_units = units if direction == "BUY" else -units
        # OANDA requires integer units. Reject an order whose size rounds to zero
        # rather than silently sending a no-op "0" order that looks routed but
        # places nothing.
        rounded_units = round(oanda_units)
        if rounded_units == 0:
            raise ValueError(
                f"_OandaFallback: order size {units} rounds to 0 units — rejected (below OANDA's 1-unit minimum)"
            )
        key = canonical_symbol(symbol)
        instrument = f"{key[:3]}_{key[3:]}" if len(key) == 6 else symbol.replace("/", "_")
        url = f"{self._base_url}/v3/accounts/{self._account_id}/orders"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "order": {
                "type": "MARKET",
                "instrument": instrument,
                "units": str(rounded_units),
            }
        }

        async with (
            aiohttp.ClientSession() as session,
            session.post(
                url,
                json=body,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp,
        ):
            data = await resp.json()
            if resp.status not in (200, 201):
                raise RuntimeError(f"OANDA REST order failed: HTTP {resp.status} — {data}")

        fill = data.get("orderFillTransaction", {})
        price = float(fill.get("price", 0))
        return {
            "type": "fill_confirmation",
            "source": "oanda_rest_fallback",
            "symbol": symbol,
            "direction": direction,
            "units": units,
            "price": price,
            "order_id": fill.get("orderID", ""),
            "timestamp": datetime.now(UTC).isoformat(),
        }


# ─────────────────────────────────────────────────────────────────────────────
# FIX Router
# ─────────────────────────────────────────────────────────────────────────────


#: The only tick provenance a paper fill may be priced from. A quote whose
#: source is not in this set is a synthetic, a seed, or a rumour — none of
#: those may price an execution.
_TRUSTED_QUOTE_SOURCES = frozenset({"oanda_rest_poll", "oanda_stream"})


class PaperQuoteRefused(Exception):
    """The order_request carried no quote evidence a paper fill may trust."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _is_designed_paper_refusal(exc: BaseException) -> bool:
    """True for the paper broker's per-order refusals that prove nothing filled.

    Imported lazily: ``brokers.paper_trading`` imports this module.
    """
    try:
        from brokers.paper_trading import ConversionRateUnavailable, MarginUnmeasured
    except ImportError:
        return False
    return isinstance(exc, (MarginUnmeasured, ConversionRateUnavailable))


class MissingOrderGateError(RuntimeError):
    """A FIXRouter was constructed with no pre-trade gate.

    Raised rather than defaulting to an allow-all gate (owner decision OD-14).
    """


#: Breach reasons that latch the router closed. A real kill-switch activation
#: is matched by its ``type`` instead (see ``_breach_listener``), because its
#: ``reason`` is whatever text the operator supplied.
_HALTING_BREACH_REASONS = frozenset(
    {
        "kill_switch_active",
        "kill_event",
        "kill_switch",
        "paper_route_failure",
        "fix_order_outcome_unknown",
    }
)


class FIXRouter:
    """
    Subscribes to hopefx:order, routes each order_request through FIX,
    monitors fills, and publishes confirmations.

    Usage
    -----
    router = FIXRouter(gate=RiskManagerGate(RiskManager()))
    await router.start()   # runs until cancelled or kill received
    """

    def __init__(self, gate: OrderGate | None = None) -> None:
        # Pre-trade gate. F142 added this parameter but defaulted None to
        # AlwaysAllowGate, which warned on every order and still allowed it.
        # That default is what core/main_loop.py -- the deployed `trading`
        # service -- actually ran with: every bus order_request routed at the
        # publisher's own size with no risk manager. A router with no gate now
        # refuses to be built (OD-14, 2026-11-22). A caller that really wants
        # allow-all (tests, deliberate development use) must pass
        # AlwaysAllowGate() by name.
        if gate is None:
            raise MissingOrderGateError(
                "FIXRouter requires a pre-trade gate: construct it as "
                "FIXRouter(gate=RiskManagerGate(RiskManager())) "
                "(execution.order_gate / risk.manager). Pass AlwaysAllowGate() "
                "explicitly only in tests or deliberate development use."
            )
        self._gate: OrderGate = gate
        #: Orders refused by the pre-trade risk gate. Distinct from
        #: ``_reject_count``, which counts rejections that came back from a
        #: broker — these never reached one.
        self._gate_refused_count: int = 0
        #: Orders refused because their side was not a readable BUY/SELL.
        self._side_refused_count: int = 0
        # The gate may skip assess() for a reduce only when the venue confirms
        # the position its book holds; this router is the one place that can
        # read the venue (independent review of #439, B1).
        binder = getattr(gate, "set_position_reader", None)
        if callable(binder):
            binder(self._venue_net_position)
        #: Orders refused because the kill switch was active or unreadable.
        self._kill_switch_refused_count: int = 0
        self._adapter: FIXAdapter | None = None
        self._fallback = _OandaFallback()
        self._paper_broker: Any | None = None
        self._fix_available: bool = False
        self._halted: bool = False
        self._running: bool = False
        self._order_count: int = 0
        self._fill_count: int = 0
        self._reject_count: int = 0
        self._paper_refused_count: int = 0
        #: Per-order refusals by the paper broker itself (never latching).
        self._margin_unmeasured_refused_count: int = 0
        self._conversion_rate_refused_count: int = 0
        self._engine_limit_refused_count: int = 0
        self._fix_outcome_unknown_count: int = 0
        self._unknown_fix_order_ids: set[str] = set()

        if _PAPER_MODE:
            self._paper_broker = self._init_paper_broker()

    # ── lifecycle ─────────────────────────────────────────────────────────────

    async def start(self) -> None:
        """Initialise the permitted route and begin consuming order events."""
        self._running = True
        if _PAPER_MODE:
            self._fix_available = False
            self._adapter = None
        else:
            self._fix_available = self._init_fix()
        route_policy = "paper_only_fail_closed" if _PAPER_MODE else "fix_then_oanda_rest"
        logger.info(
            "FIXRouter starting — fix_available=%s paper_mode=%s route_policy=%s",
            self._fix_available,
            _PAPER_MODE,
            route_policy,
        )
        # Listen for kill/breach events in background
        _t = asyncio.create_task(self._breach_listener())
        _HELD_TASKS.add(_t)
        _t.add_done_callback(_HELD_TASKS.discard)
        # Main order consumer
        await self._order_consumer()

    async def stop(self) -> None:
        """Shut down FIX session cleanly."""
        self._running = False
        if self._adapter:
            try:
                self._adapter.stop()
            except (RuntimeError, ConnectionError, AttributeError) as exc:
                logger.warning("FIXRouter: adapter stop error: %s", exc)
        logger.info(
            "FIXRouter stopped. orders=%d fills=%d rejects=%d",
            self._order_count,
            self._fill_count,
            self._reject_count,
        )

    def _init_paper_broker(self) -> Any | None:
        """
        Instantiate and connect PaperTradingBroker for paper mode.

        Returns the broker on success, None on failure. Paper mode remains
        fail-closed when the broker cannot be initialised.
        """
        try:
            from brokers.paper_trading import PaperTradingBroker

            broker = PaperTradingBroker(
                config={
                    "initial_balance": float(os.environ.get("PAPER_INITIAL_BALANCE", "10000")),
                    "slippage_model": os.environ.get("PAPER_SLIPPAGE_MODEL", "gaussian"),
                }
            )
            # PaperTradingBroker.connect() only sets self.connected=True and
            # loads Redis state — it does not open a network socket.  Set the
            # flag synchronously so the broker is immediately usable regardless
            # of whether an event loop is running.
            broker.connected = True
            logger.info(
                "FIXRouter: PaperTradingBroker initialised (balance=%.2f slippage=%s)",
                broker.initial_balance,
                os.environ.get("PAPER_SLIPPAGE_MODEL", "gaussian"),
            )
            return broker
        except RuntimeError:
            # Fallback: create broker with connected flag set directly.
            try:
                from brokers.paper_trading import PaperTradingBroker

                broker = PaperTradingBroker(
                    config={
                        "initial_balance": float(os.environ.get("PAPER_INITIAL_BALANCE", "10000")),
                        "slippage_model": os.environ.get("PAPER_SLIPPAGE_MODEL", "gaussian"),
                    }
                )
                broker.connected = True
                logger.info("FIXRouter: PaperTradingBroker initialised (deferred connect).")
                return broker
            except Exception as exc:
                logger.error(
                    "FIXRouter: PaperTradingBroker init failed (error_type=%s); paper orders will be refused.",
                    type(exc).__name__,
                )
                return None
        except Exception as exc:
            logger.error(
                "FIXRouter: PaperTradingBroker init failed (error_type=%s); paper orders will be refused.",
                type(exc).__name__,
            )
            return None

    def _init_fix(self) -> bool:
        """Start FIXAdapter; return True on success."""
        try:
            self._adapter = FIXAdapter(
                config_file=FIX_CONFIG_FILE,
                sender_comp_id=FIX_SENDER_ID,
                target_comp_id=FIX_TARGET_ID,
                host=FIX_HOST,
                port=FIX_PORT,
                username=FIX_USERNAME,
                password=FIX_PASSWORD,
            )
            self._adapter.start()
            logger.info("FIXRouter: FIX session started.")
            return True
        except (ImportError, OSError, ValueError, RuntimeError) as exc:
            logger.warning(
                "FIXRouter: FIX session unavailable (%s) — will use OANDA REST fallback.",
                exc,
            )
            return False

    # ── order consumer ────────────────────────────────────────────────────────

    async def _order_consumer(self) -> None:
        """Read order_request events from hopefx:order and route them."""
        async for msg in bus.subscribe(CH_ORDER):
            if not self._running:
                break
            if msg.get("type") != "order_request":
                continue
            try:
                await self._route(msg)
            except asyncio.CancelledError:
                break
            except (TimeoutError, RuntimeError, ValueError, KeyError) as exc:
                logger.error("FIXRouter order error: %s", exc)

    # ── breach listener ───────────────────────────────────────────────────────

    async def _breach_listener(self) -> None:
        """Halt order flow on kill_event or kill_switch breach."""
        async for msg in bus.subscribe(CH_BREACH):
            if not self._running:
                break
            reason = msg.get("reason", "")
            # kill_switch.KillSwitch._publish_event sends
            # {"type": "kill_switch", "reason": <operator text>}; matching on
            # reason alone missed every ordinary activation.
            if msg.get("type") == "kill_switch" or reason in _HALTING_BREACH_REASONS:
                self._halted = True
                logger.critical(
                    "FIXRouter: HALTED by breach event — type=%s reason=%s",
                    msg.get("type"),
                    reason,
                )

    # ── kill switch ───────────────────────────────────────────────────────────

    @staticmethod
    def _kill_switch_refusal() -> str | None:
        """Return why the kill switch forbids routing, or None if it allows it.

        Reads the canonical process-wide switch (``kill_switch.get_kill_switch``).
        Fails closed: a switch that cannot be imported, is missing, raises, or
        answers anything but a bool refuses the order.
        """
        try:
            from kill_switch import get_kill_switch

            switch = get_kill_switch()
            if switch is None:
                logger.error("FIXRouter: kill switch unavailable — REFUSING order (fail closed).")
                return "kill_switch_unavailable"
            active = switch.is_active()
        except Exception as exc:
            logger.error(
                "FIXRouter: kill switch state unreadable (error_type=%s) — REFUSING order (fail closed).",
                type(exc).__name__,
            )
            return "kill_switch_unreadable"
        if not isinstance(active, bool):
            logger.error(
                "FIXRouter: kill switch returned a non-bool state (%s) — REFUSING order (fail closed).",
                type(active).__name__,
            )
            return "kill_switch_unreadable"
        return "kill_switch_active" if active else None

    def _stopped_mid_route(self, stage: str) -> bool:
        """Re-read the halt latch and the kill switch just before a send.

        Every ``await`` in ``_route`` is a point where the breach listener can
        run and latch the router, or another task can activate the switch. The
        check at the top of ``_route`` does not see either, so each send that
        follows an await re-asks here. True means: do not send.
        """
        if self._halted:
            logger.critical(
                "FIXRouter: order #%d NOT sent (%s) — router halted while routing.",
                self._order_count,
                stage,
            )
            return True
        refusal = self._kill_switch_refusal()
        if refusal is not None:
            self._kill_switch_refused_count += 1
            logger.critical(
                "FIXRouter: order #%d NOT sent (%s) — %s.",
                self._order_count,
                stage,
                refusal,
            )
            return True
        return False

    # ── routing logic ─────────────────────────────────────────────────────────

    async def _refuse_paper_order(self, symbol: str, direction: str, error_type: str) -> None:
        """Latch paper routing closed and report a refusal without live fallback."""
        self._paper_refused_count += 1
        self._halted = True
        logger.error(
            "FIXRouter: paper order refused — order=%d symbol=%s direction=%s error_type=%s; "
            "live fallback disabled and router halted.",
            self._order_count,
            symbol,
            direction,
            error_type,
        )
        try:
            await bus.publish_breach(
                {
                    "reason": "paper_route_failure",
                    "order_seq": self._order_count,
                    "symbol": symbol,
                    "direction": direction,
                    "error_type": error_type,
                    "error": "Paper order refused; live fallback disabled",
                    "timestamp": datetime.now(UTC).isoformat(),
                }
            )
        except Exception as exc:
            logger.error(
                "FIXRouter: paper refusal alert was not delivered (error_type=%s); router remains halted.",
                type(exc).__name__,
            )

    async def _refuse_paper_by_broker(self, symbol: str, direction: str, refusal: str) -> None:
        """Refuse one paper order the broker refused by design — counted, never latched."""
        if refusal == "MarginUnmeasured":
            self._margin_unmeasured_refused_count += 1
        else:
            self._conversion_rate_refused_count += 1
        logger.warning(
            "FIXRouter: paper order refused by the broker — order=%d symbol=%s direction=%s refusal=%s; "
            "nothing filled, router stays up",
            self._order_count,
            symbol,
            direction,
            refusal,
        )
        try:
            await bus.publish_breach(
                {
                    "reason": "paper_order_refused_by_broker",
                    "order_seq": self._order_count,
                    "symbol": symbol,
                    "direction": direction,
                    "error_type": refusal,
                    "error": f"Paper order refused by the broker ({refusal}); nothing filled",
                    "timestamp": datetime.now(UTC).isoformat(),
                }
            )
        except Exception as exc:
            logger.error(
                "FIXRouter: broker-refusal alert was not delivered (refusal=%s): %s", refusal, type(exc).__name__
            )

    async def _refuse_paper_quote(self, symbol: str, direction: str, reason: str) -> None:
        """Refuse one paper order for quote-evidence failure — without halting.

        The latch (`_refuse_paper_order`) is for a broken venue; this is for a
        quote that did not prove itself. Counted, published, and the router
        lives to price the next order properly.
        """
        logger.warning(
            "FIXRouter: paper order refused on quote evidence — order=%d symbol=%s direction=%s reason=%s",
            self._order_count,
            symbol,
            direction,
            reason,
        )
        try:
            await bus.publish_breach(
                {
                    "reason": "paper_quote_refused",
                    "order_seq": self._order_count,
                    "symbol": symbol,
                    "direction": direction,
                    "error_type": reason,
                    "error": "Paper order refused: quote evidence failed checks",
                    "timestamp": datetime.now(UTC).isoformat(),
                }
            )
        except Exception as exc:
            logger.error(
                "FIXRouter: quote-refusal alert was not delivered (reason=%s): %s",
                reason,
                type(exc).__name__,
            )

    async def _latch_unknown_fix_outcome(
        self,
        cl_ord_id: str,
        symbol: str,
        direction: str,
        units: float,
        error_type: str,
    ) -> None:
        """Block new entries and publish the venue identity for manual reconciliation."""
        self._fix_outcome_unknown_count += 1
        self._unknown_fix_order_ids.add(cl_ord_id)
        self._halted = True
        logger.critical(
            "FIXRouter: outcome UNKNOWN cl_ord_id=%s symbol=%s direction=%s units=%.4f; "
            "no REST retry; router halted pending venue reconciliation.",
            cl_ord_id,
            symbol,
            direction,
            units,
        )
        try:
            await bus.publish_breach(
                {
                    "reason": "fix_order_outcome_unknown",
                    "order_seq": self._order_count,
                    "client_order_id": cl_ord_id,
                    "symbol": symbol,
                    "direction": direction,
                    "units": units,
                    "error_type": error_type,
                    "error": "FIX order may have been accepted; automatic fallback disabled",
                    "timestamp": datetime.now(UTC).isoformat(),
                }
            )
        except Exception as exc:
            logger.error(
                "FIXRouter: unresolved-order breach alert was not delivered "
                "(cl_ord_id=%s error_type=%s); router remains halted.",
                cl_ord_id,
                type(exc).__name__,
            )

    def _venue_net_position(self, key: str) -> float | None:
        """The venue's signed position for ``key`` (a canonical symbol), or None.

        Only the paper venue can be read synchronously here; on the FIX/REST
        path this answers None, so the gate assesses every order.
        """
        if not _PAPER_MODE or self._paper_broker is None:
            return None
        try:
            from core.side import normalise_side

            pos = self._paper_broker.positions.get(key)
            if pos is None:
                return 0.0
            qty = float(pos.quantity)
            return qty if normalise_side(pos.side) == "BUY" else -qty
        except Exception as exc:
            logger.warning("FIXRouter: venue position for %s unreadable: %s", key, exc)
            return None

    async def _route(self, order_request: dict[str, Any]) -> None:
        """
        Route a single order_request.

        Paper mode uses only PaperTradingBroker and refuses on any failure.
        Non-paper mode keeps the existing FIX-first, OANDA REST fallback route.
        """
        if self._halted:
            logger.warning("FIXRouter: order rejected — router is halted.")
            return

        # The latch above only knows what reached this process's breach
        # listener. Read the switch itself before every order.
        ks_refusal = self._kill_switch_refusal()
        if ks_refusal is not None:
            self._kill_switch_refused_count += 1
            logger.critical(
                "FIXRouter: order REFUSED — %s (%s)",
                ks_refusal,
                order_request.get("symbol"),
            )
            return

        # One reading of the side for the gate and every venue. Anything but an
        # exact "BUY" used to be sent as a SELL while the gate read "LONG" as a
        # buy; a side that cannot be read is refused, never defaulted.
        from core.side import UnknownSideError, normalise_side

        try:
            side_text = normalise_side(order_request.get("direction"))
        except UnknownSideError:
            self._side_refused_count += 1
            logger.error(
                "FIXRouter: order REFUSED — unreadable side %r for %s",
                order_request.get("direction"),
                order_request.get("symbol"),
            )
            return
        order_request = {**order_request, "direction": side_text}

        # The halt above is a kill switch, not a risk assessment. Everything
        # below it used to run with no gate of any kind: no RiskManager, no
        # position sizing, no stop-loss, no drawdown, exposure or correlation
        # limit — and size came from the constant PAPER_ORDER_UNITS (F142).
        # This is the path run.py takes when PAPER_TRADING=true.
        decision = await self._gate.check(order_request)
        if not decision.allowed:
            self._gate_refused_count += 1
            logger.warning(
                "FIXRouter: order REFUSED by pre-trade gate — %s (%s)",
                order_request.get("symbol"),
                decision.reason,
            )
            return
        if decision.quantity is not None:
            # Copy rather than mutate: order_request came off the event bus and
            # may still be held by whatever published it.
            order_request = {**order_request, "units": decision.quantity}

        symbol = order_request.get("symbol", "XAU/USD")
        direction = order_request["direction"]  # normalised above
        units = float(order_request.get("units", DEFAULT_UNITS))
        self._order_count += 1

        logger.info(
            "FIXRouter routing  #%d  %s %s  units=%.0f",
            self._order_count,
            direction,
            symbol,
            units,
        )

        # The gate check above was awaited: a breach or activation may have
        # landed while it ran.
        if self._stopped_mid_route("after the pre-trade gate"):
            return

        # ── Standing limits on a live route (owner decision 2026-12-13) ─────────
        # With live-order approvals on, a live order must fit the limits in force
        # for this router, or nothing is sent. The FIX adapter reports no open
        # positions, so the position cannot be measured and the order is refused:
        # the live FIX route stays shut until it can be. Paper mode is unchanged.
        if not _PAPER_MODE:
            from core.live_order_gate import engine_order_refusal

            limit_refusal = await engine_order_refusal(
                source="fix_router",
                brokers=self._adapter,
                symbol=symbol,
                side=direction,
                quantity=units,
                risk_manager=getattr(self._gate, "_rm", None),
            )
            if limit_refusal is not None:
                self._engine_limit_refused_count += 1
                return

        # ── Paper trading path (highest priority when PAPER_TRADING=true) ──────
        if _PAPER_MODE:
            if self._paper_broker is None:
                await self._refuse_paper_order(symbol, direction, "PaperBrokerUnavailable")
                return
            try:
                fill = await self._send_paper(symbol, direction, units, order_request)
            except PaperQuoteRefused as exc:
                # Bad quote evidence is a feed condition, not a router fault:
                # refuse this order and stay up for the next one. Halting here
                # would let one stale poll take the paper venue down.
                await self._refuse_paper_quote(symbol, direction, exc.reason)
                return
            except Exception as exc:
                if _is_designed_paper_refusal(exc):
                    # The broker's designed refusal of THIS order (it adds risk
                    # while margin is unmeasured, or a cross has no live USD
                    # rate). Nothing was filled and the venue is fine: latching
                    # the halt here dropped the next order, typically the close
                    # that reduces the risk.
                    await self._refuse_paper_by_broker(symbol, direction, type(exc).__name__)
                    return
                await self._refuse_paper_order(symbol, direction, type(exc).__name__)
                return
            await self._on_fill(fill)
            return

        # ── FIX path (live / non-paper) ───────────────────────────────────────
        if not _PAPER_MODE and self._fix_available and self._adapter:
            cb = self._adapter.circuit_breaker
            if not cb.is_open:
                try:
                    fill = await self._send_fix(symbol, direction, units, order_request)
                    # A tracked order's fills were booked one by one inside
                    # _send_fix, as they arrived; only a single-report answer
                    # is applied here.
                    if not fill.get("_applied"):
                        await self._apply_fill(fill)
                    return
                except FIXOrderOutcomeUnknown as exc:
                    await self._latch_unknown_fix_outcome(
                        exc.cl_ord_id,
                        symbol,
                        direction,
                        units,
                        type(exc).__name__,
                    )
                    return
                except FIXOrderRejected as exc:
                    if exc.cum_qty != 0.0:
                        await self._latch_unknown_fix_outcome(
                            exc.cl_ord_id,
                            symbol,
                            direction,
                            units,
                            "FIXOrderRejectedAfterPartialFill",
                        )
                        return
                    logger.warning(
                        "FIXRouter: FIX explicitly rejected order with zero fills "
                        "(cl_ord_id=%s) — using OANDA REST fallback.",
                        exc.cl_ord_id,
                    )
                except FIXOrderNotSent as exc:
                    logger.warning(
                        "FIXRouter: FIX order was not sent (cl_ord_id=%s) — using OANDA REST fallback.",
                        exc.cl_ord_id,
                    )
            else:
                logger.warning("FIXRouter: FIX circuit-breaker OPEN — using OANDA REST fallback.")

        # ── OANDA REST fallback ───────────────────────────────────────────────
        # Reached after a FIX attempt that was proven not sent or rejected with
        # zero fills — and that attempt was awaited, so a stop may have arrived
        # during it. Sending on REST after a halt would be a second venue
        # ignoring the kill switch.
        if self._stopped_mid_route("before the OANDA REST fallback"):
            return
        try:
            fill = await self._fallback.send(symbol, direction, units)
            await self._on_fill(fill)
        except (RuntimeError, OSError, ValueError) as exc:
            self._reject_count += 1
            logger.error("FIXRouter: all routes failed for order #%d: %s", self._order_count, exc, exc_info=True)
            await bus.publish_breach(
                {
                    "reason": "order_route_failure",
                    "order_seq": self._order_count,
                    "symbol": symbol,
                    "direction": direction,
                    "error": "All routes failed — check server logs",
                    "timestamp": datetime.now(UTC).isoformat(),
                }
            )

    # ── FIX send ──────────────────────────────────────────────────────────────

    async def _send_fix(
        self, symbol: str, direction: str, units: float, order_request: dict[str, Any]
    ) -> dict[str, Any]:
        """
        Format and send a FIX NewOrderSingle; await ExecutionReport.

        Returns a normalised fill dict.
        """
        side = FIXSide.BUY if direction == "BUY" else FIXSide.SELL

        # Map symbol to FIX instrument format (XAU/USD → XAUUSD)
        fix_symbol = canonical_symbol(symbol)

        client_order_id = order_request.get("client_order_id")
        if not isinstance(client_order_id, str) or not client_order_id.strip():
            client_order_id = f"hopefx-{uuid.uuid4().hex[:16]}"

        fix_order = FIXOrder(
            symbol=fix_symbol,
            side=side,
            quantity=units,
            ord_type=FIXOrdType.MARKET,
            cl_ord_id=client_order_id,
        )

        t0 = time.monotonic()

        if self._adapter is None:
            raise FIXOrderNotSent(fix_order.cl_ord_id, "FIXAdapter not initialised")
        if getattr(self._adapter, "streams_reports", False) is True:
            return await self._send_fix_tracked(fix_order, symbol, direction, order_request, t0)
        # FIXAdapter.send_order is async-compatible (returns a coroutine or future)
        report: FIXFillReport = await self._adapter.send_order(fix_order)

        latency_ms = (time.monotonic() - t0) * 1000
        if latency_ms > LATENCY_WARN_MS:
            logger.warning(
                "FIXRouter: high latency %.1f ms for order %s",
                latency_ms,
                fix_order.cl_ord_id,
            )

        # Log fill details
        self._log_fill(report, latency_ms, order_request)

        # WP-E (FIX-001): only an execution that proves a fill becomes a
        # fill_confirmation. A NEW ack, a cancel, or a report without a positive
        # cumulative quantity and price is not evidence of exposure either way.
        _good = (
            report.exec_type in (FIXExecType.FILL, FIXExecType.PARTIAL_FILL, FIXExecType.TRADE)
            and math.isfinite(float(report.cum_qty or 0.0))
            and float(report.cum_qty or 0.0) > 0
            and math.isfinite(float(report.avg_px or 0.0))
            and float(report.avg_px or 0.0) > 0
        )
        if not _good:
            raise FIXOrderOutcomeUnknown(
                report.cl_ord_id,
                f"report {report.exec_type.name} cum_qty={report.cum_qty} avg_px={report.avg_px} is not a fill",
            )

        simulated = bool(getattr(report, "simulated", False))
        return {
            "type": "fill_confirmation",
            "partial": report.exec_type == FIXExecType.PARTIAL_FILL or float(report.leaves_qty or 0.0) > 0,
            "exec_id": getattr(report, "exec_id", "") or "",
            "exec_ref_id": getattr(report, "exec_ref_id", "") or "",
            # A development-only simulated report must never read as a venue
            # fill downstream (ledger, positions, learner).
            "source": "fix_simulated" if simulated else "fix",
            "simulated": simulated,
            "cl_ord_id": report.cl_ord_id,
            "order_id": report.order_id,
            "symbol": symbol,
            "direction": direction,
            "units": report.cum_qty,
            "price": report.avg_px,
            "exec_type": report.exec_type.name,
            "latency_ms": round(latency_ms, 2),
            "timestamp": datetime.now(UTC).isoformat(),
        }

    async def _send_fix_tracked(
        self,
        fix_order: FIXOrder,
        symbol: str,
        direction: str,
        order_request: dict[str, Any],
        t0: float,
    ) -> dict[str, Any]:
        """Send, then follow the order report by report until it is terminal.

        A partial fill used to resolve the adapter's one future; every later
        report for the order was dropped as unsolicited, so the rest of the fill
        was never booked. Each report now books the CumQty DELTA since the last
        booked one, priced at LastPx (or at the price AvgPx implies for the
        delta), through ``_apply_fill``, as it arrives. A redelivery books
        nothing. Anything that does not reconcile -- CumQty falling, LastQty not
        equal to the delta, quantity on a non-execution report, an unreadable
        ExecType, no terminal report by the deadline -- raises
        ``FIXOrderOutcomeUnknown`` after booking only what was proven; the
        router then halts and never resends.
        """
        cl = fix_order.cl_ord_id
        adapter = self._adapter
        queue = await adapter.open_order_stream(fix_order)  # type: ignore[union-attr]
        loop = asyncio.get_running_loop()
        deadline = loop.time() + FIX_ORDER_DEADLINE_S
        booked_cum = 0.0
        booked_notional = 0.0
        last_fill: dict[str, Any] | None = None
        try:
            while True:
                remaining = deadline - loop.time()
                try:
                    report: FIXFillReport = await asyncio.wait_for(queue.get(), timeout=max(remaining, 0.001))
                except TimeoutError:
                    raise FIXOrderOutcomeUnknown(
                        cl, f"order not terminal within {FIX_ORDER_DEADLINE_S:g}s (booked CumQty {booked_cum:g})"
                    ) from None
                if not getattr(report, "exec_type_recognised", True):
                    raise FIXOrderOutcomeUnknown(cl, "unrecognised ExecType in the execution report")
                if report.exec_type == FIXExecType.REJECTED:
                    zero = all(float(v or 0.0) == 0.0 for v in (report.filled_qty, report.cum_qty, report.leaves_qty))
                    if report.raw is not None and zero and booked_cum == 0.0:
                        raise FIXOrderRejected(cl, report.text, 0.0)
                    raise FIXOrderOutcomeUnknown(cl, "rejection after fills, or not a parsed venue response")

                cum = float(report.cum_qty or 0.0)
                if not math.isfinite(cum) or cum < 0.0 or cum < booked_cum - _QTY_EPS:
                    raise FIXOrderOutcomeUnknown(cl, f"CumQty {cum} below the {booked_cum} already booked")
                delta = cum - booked_cum
                if delta > _QTY_EPS:
                    fill = self._fill_from_delta(report, delta, cum, booked_notional, symbol, direction, t0)
                    booked_cum = cum
                    booked_notional += delta * fill["price"]
                    self._log_fill(report, fill["latency_ms"], order_request)
                    await self._apply_fill(fill)
                    last_fill = fill

                if report_is_terminal(report):
                    if last_fill is None:
                        raise FIXOrderOutcomeUnknown(
                            cl, f"terminal report {report.exec_type.name} with nothing filled is not a fill"
                        )
                    return {**last_fill, "_applied": True, "cum_qty": booked_cum, "partial": False}
        finally:
            adapter.close_order_stream(cl)  # type: ignore[union-attr]

    def _fill_from_delta(
        self,
        report: FIXFillReport,
        delta: float,
        cum: float,
        booked_notional: float,
        symbol: str,
        direction: str,
        t0: float,
    ) -> dict[str, Any]:
        cl = report.cl_ord_id
        if report.exec_type not in (FIXExecType.FILL, FIXExecType.PARTIAL_FILL, FIXExecType.TRADE):
            raise FIXOrderOutcomeUnknown(cl, f"quantity {delta:g} on a {report.exec_type.name} report")
        last_qty = float(report.filled_qty or 0.0)
        if last_qty > 0.0 and abs(last_qty - delta) > _QTY_EPS:
            raise FIXOrderOutcomeUnknown(cl, f"LastQty {last_qty:g} does not equal the CumQty delta {delta:g}")
        last_px = float(getattr(report, "last_px", 0.0) or 0.0)
        if math.isfinite(last_px) and last_px > 0.0:
            price = last_px
        else:
            avg = float(report.avg_px or 0.0)
            price = (cum * avg - booked_notional) / delta if math.isfinite(avg) and avg > 0.0 else 0.0
        if not math.isfinite(price) or price <= 0.0:
            raise FIXOrderOutcomeUnknown(cl, "execution report carries no usable price")
        return {
            "type": "fill_confirmation",
            "partial": not report_is_terminal(report),
            "exec_id": getattr(report, "exec_id", "") or "",
            "exec_ref_id": getattr(report, "exec_ref_id", "") or "",
            "source": "fix",
            "simulated": False,
            "cl_ord_id": cl,
            "order_id": report.order_id,
            "symbol": symbol,
            "direction": direction,
            # The quantity THIS report added, never the cumulative total, so
            # booking every report sums to CumQty exactly once.
            "units": delta,
            "cum_qty": cum,
            "price": price,
            "exec_type": report.exec_type.name,
            "latency_ms": round((time.monotonic() - t0) * 1000, 2),
            "timestamp": datetime.now(UTC).isoformat(),
        }

    # ── paper send ────────────────────────────────────────────────────────────

    async def _send_paper(
        self, symbol: str, direction: str, units: float, order_request: dict[str, Any]
    ) -> dict[str, Any]:
        """
        Route an order through PaperTradingBroker and return a normalised fill dict.

        The fill is priced only by a quote that proves itself: finite positive
        bid/ask, ordered spread, a timezone-true provider timestamp that is
        neither future nor stale, and a source on the trusted list. Evidence
        that fails is refused (fail closed) — the order request no longer
        prices its own fill by stamping its signal mid into the broker's
        freshness table (register §25).
        """
        from brokers.base import OrderSide, OrderType

        broker = self._paper_broker
        if broker is None:
            raise RuntimeError("PaperTradingBroker not initialised")

        # Normalise symbol: XAU/USD → XAUUSD for the paper broker's price table
        paper_symbol = canonical_symbol(symbol)

        # Quote evidence, judged at the door. Mid-only requests — the old
        # shape — carry no bid/ask and are refused: a single number cannot
        # prove a spread, and a spread cannot be fabricated later.
        try:
            mid_price = float(order_request.get("mid", 0.0))
            bid = float(order_request.get("bid", 0.0))
            ask = float(order_request.get("ask", 0.0))
            quote_ts = float(order_request.get("quote_ts", 0.0))
        except (TypeError, ValueError):
            raise PaperQuoteRefused("quote_evidence_unreadable") from None
        quote_source = order_request.get("quote_source", "")
        if not all(math.isfinite(v) for v in (mid_price, bid, ask, quote_ts)):
            # Named before positivity: NaN fails every comparison, so a NaN
            # bid reported as "missing" would hide a corrupted feed behind a
            # benign-sounding reason.
            raise PaperQuoteRefused("quote_evidence_non_finite")
        if not (mid_price > 0 and bid > 0 and ask > 0):
            raise PaperQuoteRefused("quote_evidence_missing")
        if ask < bid:
            raise PaperQuoteRefused("quote_spread_inverted")
        if quote_source not in _TRUSTED_QUOTE_SOURCES:
            raise PaperQuoteRefused("quote_source_untrusted")
        if quote_ts <= 0 or quote_ts > time.time() + 5:
            raise PaperQuoteRefused("quote_timestamp_future_or_invalid")
        stale_secs = getattr(broker, "_price_stale_secs", 120.0)
        if stale_secs > 0 and time.time() - quote_ts > stale_secs:
            raise PaperQuoteRefused("quote_stale")

        # Submit the observation through the broker's timestamp-aware gate —
        # the same checks the broker applies to any live tick. A refusal here
        # means the broker itself does not believe this quote.
        observation = SimpleNamespace(symbol=paper_symbol, bid=bid, ask=ask, mid=mid_price, timestamp=quote_ts)
        if not broker.observe_tick(observation, symbol=paper_symbol):
            raise PaperQuoteRefused("quote_rejected_by_broker")

        t0 = time.monotonic()
        side = OrderSide.BUY if direction == "BUY" else OrderSide.SELL

        # PaperTradingBroker.place_order is synchronous — run in executor to
        # avoid blocking the event loop during slippage calculation.
        loop = asyncio.get_running_loop()
        order = await loop.run_in_executor(
            None,
            lambda: broker.place_order(
                symbol=paper_symbol,
                side=side,
                order_type=OrderType.MARKET,
                quantity=units,
            ),
        )

        latency_ms = (time.monotonic() - t0) * 1000
        if latency_ms > LATENCY_WARN_MS:
            logger.warning(
                "FIXRouter[paper]: high latency %.1f ms for %s %s",
                latency_ms,
                direction,
                symbol,
            )

        fill_price = getattr(order, "average_price", mid_price) or mid_price

        # FillRecorder is the single owner of paper-clock/gate accounting.
        # Recording here as well counted every paper execution twice. Carry the
        # signal mid in the confirmation so the recorder can compute the real
        # execution-vs-signal return instead of defaulting mid=fill_price (0).
        return {
            "type": "fill_confirmation",
            "source": "paper_trading",
            "order_id": getattr(order, "id", ""),
            "symbol": symbol,
            "direction": direction,
            "units": getattr(order, "filled_quantity", units),
            "price": fill_price,
            "mid": mid_price,
            "latency_ms": round(latency_ms, 2),
            "timestamp": datetime.now(UTC).isoformat(),
        }

    # ── fill handler ──────────────────────────────────────────────────────────

    async def _apply_fill(self, fill: dict[str, Any]) -> None:
        """Apply a FIX fill once per ExecID (FIX-002).

        A fill without an ExecID is applied (nothing to dedupe on); a repeated
        (ClOrdID, ExecID) is logged and dropped, never booked twice. The key
        includes the order: FIX makes an ExecID unique only per trading day,
        and a global key silently dropped the fill of a later order that reused
        one (independent review of #439).
        """
        exec_id = str(fill.get("exec_id") or "")
        if exec_id:
            seen = self.__dict__.setdefault("_seen_exec_ids", {})
            key = (str(fill.get("cl_ord_id") or ""), exec_id)
            if key in seen:
                logger.warning("FIXRouter: duplicate ExecID %s on %s ignored (already applied)", exec_id, key[0])
                return
            seen[key] = None
            # Bounded, oldest first (a dict keeps insertion order): it grew by one
            # entry per fill for the life of the process. A redelivery comes in
            # the same session soon after; an evicted ExecID belongs to an order
            # whose stream has closed, whose late reports the adapter already
            # drops as unsolicited.
            while len(seen) > SEEN_EXEC_IDS_MAX:
                seen.pop(next(iter(seen)))
        await self._on_fill(fill)

    async def _on_fill(self, fill: dict[str, Any]) -> None:
        """Publish fill confirmation back to hopefx:order."""
        self._fill_count += 1
        logger.info(
            "FILL #%d  %s %s  price=%.5f  units=%.0f  source=%s",
            self._fill_count,
            fill.get("direction"),
            fill.get("symbol"),
            fill.get("price", 0),
            fill.get("units", 0),
            fill.get("source"),
        )

        # D5: the gate's risk manager learns of the fill, so open-position,
        # exposure and drawdown limits can bind. A gate with no record_fill
        # (a stub, AlwaysAllowGate) has nothing to update.
        record = getattr(getattr(self, "_gate", None), "record_fill", None)
        if callable(record):
            record(fill)

        # One delivery path only. EventBus.publish() already falls back to the
        # in-process bus when Redis is unavailable/uninitialised. Publishing
        # locally first delivered the same fill twice in degraded mode.
        await bus.publish_order(fill)

    # ── fill logger ───────────────────────────────────────────────────────────

    def _log_fill(self, report: FIXFillReport, latency_ms: float, order_request: dict[str, Any]) -> None:
        """Log fill with slippage calculation."""
        expected_price = float(order_request.get("mid", report.avg_px))
        slippage = abs(report.avg_px - expected_price) if expected_price else 0.0

        if report.exec_type == FIXExecType.REJECTED:
            self._reject_count += 1
            logger.error(
                "FIX REJECT  cl_ord_id=%s  text=%s",
                report.cl_ord_id,
                report.text,
            )
        else:
            logger.info(
                "FIX FILL  cl_ord_id=%s  qty=%.0f  avg_px=%.5f  slippage=%.5f  latency=%.1f ms",
                report.cl_ord_id,
                report.cum_qty,
                report.avg_px,
                slippage,
                latency_ms,
            )

    # ── metrics ───────────────────────────────────────────────────────────────

    def metrics(self) -> dict[str, Any]:
        return {
            "order_count": self._order_count,
            "fill_count": self._fill_count,
            "reject_count": self._reject_count,
            "gate_refused_count": self._gate_refused_count,
            "kill_switch_refused_count": self._kill_switch_refused_count,
            "halted": self._halted,
            "fix_available": self._fix_available,
            "paper_mode": _PAPER_MODE,
            "paper_broker_ready": self._paper_broker is not None,
            "paper_refused_count": self._paper_refused_count,
            "margin_unmeasured_refused_count": self._margin_unmeasured_refused_count,
            "conversion_rate_refused_count": self._conversion_rate_refused_count,
            "fix_outcome_unknown_count": self._fix_outcome_unknown_count,
            "unknown_fix_order_ids": sorted(self._unknown_fix_order_ids),
        }
