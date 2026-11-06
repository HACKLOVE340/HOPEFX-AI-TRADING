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
)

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
        instrument = symbol.replace("/", "_")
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


class FIXRouter:
    """
    Subscribes to hopefx:order, routes each order_request through FIX,
    monitors fills, and publishes confirmations.

    Usage
    -----
    router = FIXRouter()
    await router.start()   # runs until cancelled or kill received
    """

    def __init__(self, gate: OrderGate | None = None) -> None:
        # Pre-trade gate. None means no risk layer at all, which AlwaysAllowGate
        # announces on every order rather than passing silently — a quiet default
        # here would recreate F142 inside its own fix.
        from execution.order_gate import AlwaysAllowGate

        self._gate: OrderGate = gate if gate is not None else AlwaysAllowGate()
        #: Orders refused by the pre-trade risk gate. Distinct from
        #: ``_reject_count``, which counts rejections that came back from a
        #: broker — these never reached one.
        self._gate_refused_count: int = 0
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
            if reason in (
                "kill_switch_active",
                "kill_event",
                "kill_switch",
                "paper_route_failure",
                "fix_order_outcome_unknown",
            ):
                self._halted = True
                logger.critical("FIXRouter: HALTED by breach event — reason=%s", reason)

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

    async def _route(self, order_request: dict[str, Any]) -> None:
        """
        Route a single order_request.

        Paper mode uses only PaperTradingBroker and refuses on any failure.
        Non-paper mode keeps the existing FIX-first, OANDA REST fallback route.
        """
        if self._halted:
            logger.warning("FIXRouter: order rejected — router is halted.")
            return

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
        direction = order_request.get("direction", "BUY").upper()
        units = float(order_request.get("units", DEFAULT_UNITS))
        self._order_count += 1

        logger.info(
            "FIXRouter routing  #%d  %s %s  units=%.0f",
            self._order_count,
            direction,
            symbol,
            units,
        )

        # ── Paper trading path (highest priority when PAPER_TRADING=true) ──────
        if _PAPER_MODE:
            if self._paper_broker is None:
                await self._refuse_paper_order(symbol, direction, "PaperBrokerUnavailable")
                return
            try:
                fill = await self._send_paper(symbol, direction, units, order_request)
            except Exception as exc:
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
                    await self._on_fill(fill)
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
        fix_symbol = symbol.replace("/", "")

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

        return {
            "type": "fill_confirmation",
            "source": "fix",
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

    # ── paper send ────────────────────────────────────────────────────────────

    async def _send_paper(
        self, symbol: str, direction: str, units: float, order_request: dict[str, Any]
    ) -> dict[str, Any]:
        """
        Route an order through PaperTradingBroker and return a normalised fill dict.

        Accepts only a fresh, timestamped OANDA quote. An order mid alone is not
        market evidence and must never refresh the broker's stale-price clock.
        """
        from brokers.base import OrderSide, OrderType

        broker = self._paper_broker
        if broker is None:
            raise RuntimeError("PaperTradingBroker not initialised")

        # Normalise symbol: XAU/USD → XAUUSD for the paper broker's price table
        paper_symbol = symbol.replace("/", "")

        # Preserve the provider observation time through the event-bus queue;
        # do not stamp an arbitrary mid as fresh at dispatch time.
        source = order_request.get("price_source")
        raw_timestamp = order_request.get("price_timestamp")
        try:
            mid_price = float(order_request.get("mid"))
            bid = float(order_request.get("bid"))
            ask = float(order_request.get("ask"))
            if isinstance(raw_timestamp, bool):
                raise ValueError("boolean quote timestamp")
            quote_timestamp = float(raw_timestamp)
            max_age = float(getattr(broker, "_price_stale_secs", os.getenv("PAPER_PRICE_STALE_SECONDS", "120")))
        except (TypeError, ValueError, OverflowError) as exc:
            raise RuntimeError("Paper order rejected: missing valid quote evidence") from exc
        age = time.time() - quote_timestamp
        if (
            source != "oanda_rest_poll"
            or not all(math.isfinite(value) and value > 0 for value in (bid, ask, mid_price, quote_timestamp))
            or not math.isfinite(max_age)
            or not bid <= mid_price <= ask
            or quote_timestamp > time.time() + 5
            or (max_age > 0 and age > max_age)
        ):
            raise RuntimeError("Paper order rejected: quote evidence is not fresh and valid")
        observe_tick = getattr(broker, "observe_tick", None)
        quote = SimpleNamespace(
            symbol=paper_symbol,
            bid=bid,
            ask=ask,
            mid=mid_price,
            timestamp=quote_timestamp,
            source=source,
        )
        if not callable(observe_tick) or not observe_tick(quote, paper_symbol):
            raise RuntimeError("Paper order rejected: broker refused quote evidence")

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
            "halted": self._halted,
            "fix_available": self._fix_available,
            "paper_mode": _PAPER_MODE,
            "paper_broker_ready": self._paper_broker is not None,
            "paper_refused_count": self._paper_refused_count,
            "fix_outcome_unknown_count": self._fix_outcome_unknown_count,
            "unknown_fix_order_ids": sorted(self._unknown_fix_order_ids),
        }
