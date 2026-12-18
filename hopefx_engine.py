# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
HOPEFX Engine — unified trading engine entry point.

    python hopefx_engine.py

What runs
---------
1. Broker selection  — BROKER env var (oanda | mt5 | paper | alpaca …)
2. NuclearStreamer   — live price ticks (Finnhub / Twelve Data / Polygon)
3. HOPEFXBrain       — regime detection, ML predictor, strategy routing
4. RiskManager       — drawdown tracker, prop-firm enforcement
5. TradeLogger       — fills + equity snapshots to CSV + Prometheus
6. HeartbeatService  — Telegram "I'm alive" ping every hour
7. Live loop         — tick → brain.process_bar() → risk gate → order

Data / Execution separation
----------------------------
  NuclearStreamer  — SOLE source of live price ticks (WebSocket, broker-free)
  BROKER=oanda     — OANDA REST execution only (orders, positions, account)
  BROKER=mt5       — MT5Bridge execution only
  BROKER=paper     — PaperTradingBroker (no real orders)

OANDA is NEVER used for streaming.  All ticks come from NuclearStreamer.

All credentials are read from environment variables (see .env.example).
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import logging
import math
import os
import signal
import sys
from collections import deque
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, ClassVar

if TYPE_CHECKING:
    from brain.hopefx_brain import HOPEFXBrain
    from data_feed.nuclear_streamer import NuclearStreamer
    from data_layer.orchestrator import MarketDataOrchestrator
    from execution.engine import ExecutionEngine
    from execution.oms import OrderLifecycleManager
    from execution.position_tracker import PositionTracker
    from execution.smart_router import SmartRouter
    from ml.advanced_predictor import AdvancedPredictor
    from monitoring.trade_logger import TradeLogger
    from notifications.heartbeat import HeartbeatService
    from nuclear.nuclear_agent import NuclearStrategyAgent
    from risk.manager import RiskManager
    from strategies.sniper_entry_engine import SniperEntryEngine

# ── Prometheus metrics ────────────────────────────────────────────────────────
# Imported from core.metrics so they are registered in the shared Prometheus
# registry and exported via /metrics regardless of import order.
# core.metrics provides no-op stubs when prometheus_client is not installed.
try:
    from core.metrics import NEWS_QUEUE_DROPS as _NEWS_QUEUE_DROPS
    from core.metrics import NEWS_QUEUE_ENQUEUED as _NEWS_QUEUE_ENQUEUED
except Exception:  # pragma: no cover — core.metrics import failure (test isolation)

    class _NoopCounter:
        def inc(self, amount: float = 1) -> None:
            pass

    _NEWS_QUEUE_DROPS = _NoopCounter()  # type: ignore[assignment]
    _NEWS_QUEUE_ENQUEUED = _NoopCounter()  # type: ignore[assignment]


import pandas as pd

# ── logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("hopefx")


def _confirmed_execution_fill(report: object) -> bool:
    """Require a measured, identifiable fill before recording its effects."""
    if getattr(getattr(report, "status", None), "name", None) not in ("FILLED", "PARTIAL"):
        return False
    order_id = getattr(report, "order_id", None)
    if not isinstance(order_id, str) or not order_id.strip():
        return False
    measurements = (
        getattr(report, "filled_quantity", None),
        getattr(report, "average_price", None),
    )
    try:
        return all(
            not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value) and value > 0
            for value in measurements
        )
    except (TypeError, ValueError, OverflowError):
        return False


# ── config helpers ────────────────────────────────────────────────────────────


def _optional(key: str, default: str = "") -> str:
    return os.environ.get(key, default).strip()


# ── startup environment validation ────────────────────────────────────────────


def validate_startup_environment() -> list[str]:
    """
    Validate that required environment variables and runtime conditions are
    present before the engine starts.

    Returns a list of warning strings (non-fatal) and raises RuntimeError
    for any fatal misconfiguration when APP_ENV=production.

    Checks
    ------
    - SECURITY_JWT_SECRET is set and meets minimum length (32 chars)
    - BROKER=oanda requires OANDA_API_KEY + OANDA_ACCOUNT_ID
    - BROKER=mt5 requires MT5_LOGIN + MT5_PASSWORD + MT5_SERVER
    - TRADING_MODE=live requires a non-paper broker
    - INITIAL_BALANCE is a positive number when set
    - Kill switch is NOT already active at startup (warns if it is)
    - Python version >= 3.10
    """

    warnings: list[str] = []
    errors: list[str] = []
    is_production = os.environ.get("APP_ENV", "development") == "production"
    is_test = os.environ.get("APP_ENV", "") == "test"

    # Python version
    if sys.version_info < (3, 10):
        errors.append(
            f"Python {sys.version_info.major}.{sys.version_info.minor} is not supported; Python >= 3.10 is required"
        )

    # JWT secret
    jwt_secret = os.environ.get("SECURITY_JWT_SECRET", "")
    if not jwt_secret:
        if is_production:
            errors.append("SECURITY_JWT_SECRET is not set (required in production)")
        else:
            warnings.append("SECURITY_JWT_SECRET is not set — using insecure default")
    elif len(jwt_secret) < 32:
        errors.append(f"SECURITY_JWT_SECRET is too short ({len(jwt_secret)} chars); minimum 32 characters required")

    # Broker-specific credentials
    broker = os.environ.get("BROKER", "").lower()
    if not broker:
        broker = "oanda" if os.environ.get("OANDA_API_KEY") else "paper"

    if broker == "oanda":
        if not os.environ.get("OANDA_API_KEY"):
            errors.append("BROKER=oanda but OANDA_API_KEY is not set")
        if not os.environ.get("OANDA_ACCOUNT_ID"):
            errors.append("BROKER=oanda but OANDA_ACCOUNT_ID is not set")
    elif broker == "mt5":
        for var in ("MT5_LOGIN", "MT5_PASSWORD", "MT5_SERVER"):
            if not os.environ.get(var):
                errors.append(f"BROKER=mt5 but {var} is not set")

    # Live trading safety check
    trading_mode = os.environ.get("TRADING_MODE", "paper").lower()
    if trading_mode == "live" and broker == "paper":
        errors.append("TRADING_MODE=live but BROKER=paper — live mode requires a real broker")

    # INITIAL_BALANCE sanity
    initial_balance_str = os.environ.get("INITIAL_BALANCE", "")
    if initial_balance_str:
        try:
            bal = float(initial_balance_str)
            if bal <= 0:
                errors.append(f"INITIAL_BALANCE={bal} must be positive")
        except ValueError:
            errors.append(f"INITIAL_BALANCE={initial_balance_str!r} is not a valid number")

    # Kill switch pre-check
    try:
        from kill_switch import kill_switch as _ks

        if _ks.is_active():
            msg = (
                f"Kill switch is ACTIVE at startup (reason={_ks.reason!r}). "
                "Trading will be blocked until it is deactivated."
            )
            if is_production:
                errors.append(msg)
            else:
                warnings.append(msg)
    except Exception as _ks_exc:
        warnings.append(f"Could not check kill switch at startup: {_ks_exc}")

    # Report
    for w in warnings:
        logger.warning("⚠️  Startup validation: %s", w)

    if errors:
        for e in errors:
            logger.critical("❌  Startup validation FAILED: %s", e)
        if is_production and not is_test:
            raise RuntimeError(f"Engine startup aborted — {len(errors)} validation error(s). See logs above.")
        # Non-production: log errors but continue (allows CI/dev to run)
        logger.warning(
            "Startup validation errors present but APP_ENV=%s — continuing anyway",
            os.environ.get("APP_ENV", "development"),
        )

    return warnings + [f"ERROR: {e}" for e in errors]


# ── engine ────────────────────────────────────────────────────────────────────


#: Router refusal reasons that mean "no venue was reachable" rather than "this
#: order is not permitted". Everything else `SmartRouter` refuses is a POLICY
#: denial and is terminal — see `_router_refusal_is_terminal`.
#:
#: Deliberately an allow-list of the transport cases, not a deny-list of the
#: policy ones. A deny-list means a policy reason added to `smart_router.py`
#: later is silently treated as a transport gap and overruled, which is exactly
#: how this defect would come back.
_ROUTER_TRANSPORT_GAPS: tuple[str, ...] = ("no_brokers_available",)


def _router_refusal_is_terminal(reason: object) -> bool:
    """Is this router refusal a policy denial that the caller must not overrule?

    `SmartRouter.route_and_execute` returns ``status="rejected"`` for two
    different kinds of thing, and the fallback path in `_execute_decision` used
    to treat them identically — logging a warning and placing the order
    directly:

    * **Policy denials**, which must be terminal —
      ``unauthorized:…`` (``enforce_order_authorization`` refused; the router
      logs it at CRITICAL as "Router BLOCKED order"), ``spread_too_wide:…``,
      ``sentiment_blackout:…``, ``macro_impact_blackout:…`` and
      ``fia_throttle:…`` (the FIA 3.4 regulatory message throttle), and
      ``algo_delegation_disabled:…`` (a large order the router refuses to slice).
    * **Transport gaps**, where nothing was transmitted and the pre-route gates
      already passed to get there — ``no_brokers_available``.

    `all_brokers_failed:…` and `timeout:…` are transport failures but NOT gaps:
    a broker was reached, so an order may be in flight. They are terminal here
    too, because sending another is the duplicate fill ROUTER-TO was fixed to
    prevent. Recovering them needs order-identity reconciliation, not a retry.

    An unknown or missing reason is terminal. Rule 3: fail closed on anything
    that trades.
    """
    if not isinstance(reason, str) or not reason:
        return True
    return reason.strip().split(":", 1)[0] not in _ROUTER_TRANSPORT_GAPS


class EquityUnknownError(RuntimeError):
    """A broker connected but did not report a positive, finite equity.

    Raised at startup instead of passing 0 (or nothing) to
    ``RiskManager.update_equity``, where it would halt trading by accident and
    be indistinguishable from a real loss. The engine refuses to start.
    """


def _reported_equity(value: Any) -> float:
    """The broker's equity as a positive finite float, or raise EquityUnknownError."""
    try:
        equity = float(value)
    except (TypeError, ValueError):
        raise EquityUnknownError(f"broker reported equity {value!r}") from None
    if not math.isfinite(equity) or equity <= 0:
        raise EquityUnknownError(f"broker reported equity {value!r}")
    return equity


async def _connect_candidate(candidate: Any) -> bool:
    """Connect a fallback broker; True only for an explicit ``True`` answer.

    ``MT5Broker.connect`` is async: ``if candidate.connect():`` tested a
    coroutine (always truthy, never awaited), so an unconnected broker was
    registered with the SmartRouter. A raise, a non-bool or ``False`` refuses.
    """
    connect = getattr(candidate, "connect", None)
    if not callable(connect):
        return False
    try:
        answer = connect()
        if inspect.isawaitable(answer):
            answer = await answer
    except Exception as exc:  # a broker that cannot connect is not registered
        logger.warning(
            "SmartRouter: %s connect() raised %s -- not registered", type(candidate).__name__, type(exc).__name__
        )
        return False
    if answer is not True:
        logger.warning("SmartRouter: %s connect() answered %r -- not registered", type(candidate).__name__, answer)
        return False
    return True


class _SizedAs:
    """``decision`` as RiskManager.size_order reads it, with ``direction`` set to the order side."""

    __slots__ = ("_decision", "direction")

    def __init__(self, decision: Any, side: str) -> None:
        self._decision = decision
        self.direction = side

    def __getattr__(self, name: str) -> Any:
        return getattr(self._decision, name)


class HopeFXEngine:
    """
    Unified trading engine.

    Wires HOPEFXBrain (ML + regime + strategy) → RiskManager → Broker.
    Broker is selected via BROKER env var; defaults to OANDA when
    OANDA_API_KEY is set, otherwise paper trading.
    """

    # Safety caps on position size to prevent runaway sizing.
    # Units are troy ounces (oz) for XAU/USD gold spot.
    # 1 standard lot = 100 oz; mini lot = 10 oz.
    MAX_LIVE_POSITION_SIZE: ClassVar[float] = 1.0  # max 1 oz (0.01 standard lot) for live trading
    MAX_PAPER_POSITION_SIZE: ClassVar[float] = 10.0  # max 10 oz (0.1 standard lot) for paper/test trading

    def __init__(self) -> None:
        # ── broker config ─────────────────────────────────────────────────────
        self.broker_name = _optional("BROKER", "").lower()
        if not self.broker_name:
            self.broker_name = "oanda" if os.environ.get("OANDA_API_KEY") else "paper"

        self.practice = _optional("OANDA_PRACTICE", "true").lower() != "false"
        self.instruments = _optional("OANDA_INSTRUMENTS", "XAU_USD,EUR_USD").split(",")
        self.primary_symbol = self.instruments[0]
        self.timeframe = _optional("TIMEFRAME", "H1")
        self.trading_mode = _optional("TRADING_MODE", "paper")

        # ── component handles ─────────────────────────────────────────────────
        self._broker: Any | None = None
        # NuclearStreamer instance — live price ticks (WebSocket, broker-free).
        # OANDA / MT5 are NEVER used for streaming; they are execution-only.
        self._streamer: NuclearStreamer | None = None
        self._streamer_task: asyncio.Task[Any] | None = None
        self._brain: HOPEFXBrain | None = None
        self._risk_manager: RiskManager | None = None
        self._trade_logger: TradeLogger | None = None
        self._heartbeat: HeartbeatService | None = None
        self._predictor: AdvancedPredictor | None = None
        # Data layer orchestrator — started in start(), stopped in stop().
        # Provides live gold ticks, sentiment, macro features to all components.
        self._dl_orchestrator: MarketDataOrchestrator | None = None

        # Rolling OHLCV window per symbol
        self._ohlcv_window: dict[str, deque] = {}
        self._min_bars = int(_optional("PREDICTOR_MIN_BARS", "100"))

        self._running = False
        self._bar_count = 0  # completed H1 bars processed

        # Per-symbol H1 bar aggregation state
        self._current_bar: dict = {}  # sym_key -> {open, high, low, close, volume}
        self._current_bar_time: dict = {}  # sym_key -> datetime (hour boundary)

        # Symbols actively streamed via NuclearStreamer (skip in poll loop)
        self._streamer_active_symbols: set = set()

        # Smart router (lazy-initialised on first live order)
        self._smart_router: SmartRouter | None = None

        # ── Canonical execution path ──────────────────────────────────────────
        # ExecutionEngine provides OTel tracing, Redis state persistence, TCA
        # recording, SL/TP monitoring, and the 12-check pre-trade gate.
        # Initialised in start() after broker and risk manager are ready.
        self._execution_engine: ExecutionEngine | None = None

        # ── Position tracking ─────────────────────────────────────────────────
        # PositionTracker maintains real-time P&L for all open positions.
        # OMS tracks the full order lifecycle (created → filled → closed).
        self._position_tracker: PositionTracker | None = None
        self._oms: OrderLifecycleManager | None = None

        # ── NuclearStrategyAgent ──────────────────────────────────────────────
        # Runs the full nuclear pipeline (Redis → features → regime → signal).
        # Approved signals are merged with HOPEFXBrain decisions in the main loop.
        self._nuclear_agent: NuclearStrategyAgent | None = None
        self._nuclear_agent_task: asyncio.Task[Any] | None = None

        # Drift monitor interval
        self._bars_since_drift_check: int = 0
        self._drift_check_interval: int = int(os.getenv("DRIFT_CHECK_EVERY_N_BARS", "100"))

        # ── SniperEntryEngine (lazy-initialised on first qualifying signal) ───
        # Refines SMC brain decisions into precision limit-order setups using
        # HTF OB detection + LTF (M5) BOS/CHoCH + displacement CE placement.
        self._sniper: SniperEntryEngine | None = None

        # ── Nuclear supervisor integration ────────────────────────────────────
        # News events are pushed here by _on_news_event() and drained by the
        # nuclear supervisor via register_news_callback() or poll mode.
        self._news_queue: asyncio.Queue = asyncio.Queue(maxsize=500)
        self._news_callbacks: list = []  # coroutine functions registered externally

    # ── nuclear supervisor hooks ──────────────────────────────────────────────

    def register_news_callback(self, coro_fn) -> None:
        """
        Register an async callback invoked on every news event.

        The callback receives a single dict argument with keys:
            text, volatility, sentiment, current_exposure (optional)

        Used by LifeSupervisor to wire NuclearHopeFXSupervisor without
        requiring any changes to the engine's internal loop.

        Example::
            engine.register_news_callback(supervisor.on_new_event)
        """
        self._news_callbacks.append(coro_fn)
        logger.info(
            "News callback registered: %s (total=%d)",
            getattr(coro_fn, "__qualname__", repr(coro_fn)),
            len(self._news_callbacks),
        )

    async def _on_news_event(self, event: dict) -> None:
        """
        Dispatch a news event to all registered callbacks and the queue.

        Called internally whenever the engine receives a news item from
        the broker stream, economic calendar, or sentiment feed.
        """
        # Push to queue for poll-mode consumers (non-blocking).
        # Log and count drops so queue saturation is visible in dashboards.
        try:
            self._news_queue.put_nowait(event)
            _NEWS_QUEUE_ENQUEUED.inc()
        except asyncio.QueueFull:
            _NEWS_QUEUE_DROPS.inc()
            logger.warning(
                "news_queue full (maxsize=%d) — dropping event type=%r source=%r. "
                "Increase EVENT_BUS_NEWS_QUEUE_MAXSIZE or speed up consumers.",
                self._news_queue.maxsize,
                event.get("type", "unknown"),
                event.get("source", "unknown"),
            )

        # Fire all registered async callbacks concurrently
        if self._news_callbacks:
            results = await asyncio.gather(
                *(cb(event) for cb in self._news_callbacks),
                return_exceptions=True,
            )
            # Log any callback errors so they don't vanish silently.
            for cb, result in zip(self._news_callbacks, results, strict=False):
                if isinstance(result, BaseException):
                    logger.error(
                        "News callback %s raised: %s",
                        getattr(cb, "__qualname__", repr(cb)),
                        result,
                    )

    # ── lifecycle ─────────────────────────────────────────────────────────────

    async def start(self) -> None:
        logger.info("═══ HOPEFX Engine starting ═══")
        logger.info(
            "Broker: %s  Mode: %s  Symbol: %s  TF: %s",
            self.broker_name,
            self.trading_mode,
            self.primary_symbol,
            self.timeframe,
        )

        # 0. Startup environment validation — aborts in production on fatal errors
        validate_startup_environment()

        # 0a. Start data layer orchestrator — MUST be first so all downstream
        #     components (RiskManager, InferenceEngine, features_extended) have
        #     live gold ticks, sentiment, and macro features from the moment
        #     the engine begins processing bars.
        try:
            from data_layer.orchestrator import orchestrator as _dl_orch

            self._dl_orchestrator = _dl_orch
            await _dl_orch.start()
            logger.info(
                "Data layer orchestrator started — %d ML features available",
                len(_dl_orch.get_ml_features()),
            )
        except Exception as _dl_exc:
            logger.error(
                "Data layer orchestrator failed to start: %s — ML features will be zero until resolved",
                _dl_exc,
            )
            self._dl_orchestrator = None

        # 1. Risk manager — wired to orchestrator for data quality + macro gating
        from risk.manager import RiskManager

        initial_balance = float(_optional("INITIAL_BALANCE", "100000"))
        risk_manager = RiskManager(
            initial_balance=initial_balance,
            orchestrator=self._dl_orchestrator,
            lineage_store=getattr(self._dl_orchestrator, "_lineage", None) if self._dl_orchestrator else None,
        )
        self._risk_manager = risk_manager
        logger.info("RiskManager initialised (balance=%.2f)", initial_balance)

        # 2. HOPEFXBrain
        from brain.hopefx_brain import get_brain

        brain = get_brain()
        self._brain = brain
        brain.inject(risk_manager=risk_manager)
        logger.info("HOPEFXBrain initialised")

        # Inject strategy manager into brain
        try:
            from strategies import StrategyManager

            sm = StrategyManager()
            brain.inject(strategy_manager=sm)
            logger.info("StrategyManager injected into brain (%d strategies)", len(sm.list_strategies()))
        except Exception as exc:
            logger.warning("StrategyManager injection failed: %s", exc)

        # 2a. SniperEntryEngine — precision limit-order refinement
        try:
            from strategies.sniper_entry_engine import SniperEntryEngine

            sniper = SniperEntryEngine()
            self._sniper = sniper
            logger.info(
                "SniperEntryEngine initialised — enabled=%s htf=%s ltf=%s",
                sniper.enabled,
                sniper.htf_timeframe,
                sniper.ltf_timeframe,
            )
        except Exception as exc:
            logger.warning("SniperEntryEngine init failed (will use market orders): %s", exc)
            self._sniper = None

        # 3. ML predictors are resolved lazily by the requested symbol in HOPEFXBrain.
        self._predictor = None

        # 4. Trade logger
        from monitoring.trade_logger import get_trade_logger

        trade_logger = get_trade_logger()
        self._trade_logger = trade_logger
        logger.info(
            "TradeLogger initialised — log_dir=%s",
            trade_logger.stats["log_dir"],
        )

        # 5. Telegram heartbeat
        from notifications.heartbeat import start_heartbeat

        heartbeat = start_heartbeat(get_status_fn=self._get_status)
        self._heartbeat = heartbeat
        logger.info("HeartbeatService started — stats=%s", heartbeat.stats)

        # 6. Broker
        await self._init_broker()

        # 6a. Inject broker into RiskOrchestrator so hedge orders can be placed
        try:
            from risk.orchestrator import risk_orchestrator

            risk_orchestrator.inject_broker(self._broker)
            logger.info("RiskOrchestrator: broker injected (%s)", self.broker_name)
        except Exception as exc:
            logger.warning("RiskOrchestrator broker injection failed: %s", exc)

        # 7. PositionTracker + OMS
        try:
            from execution.position_tracker import PositionTracker
            from execution.oms import OMS

            position_tracker = PositionTracker()
            oms = OMS()
            self._position_tracker = position_tracker
            self._oms = oms
            logger.info("PositionTracker and OMS initialised")
        except Exception as exc:
            logger.warning("PositionTracker/OMS init failed: %s", exc)

        # 7a. ExecutionEngine — canonical execution path with OTel, TCA, SL/TP
        try:
            from execution.engine import ExecutionEngine

            execution_engine = ExecutionEngine(
                broker_manager=self._broker,
                risk_manager=self._risk_manager,
                position_manager=self._position_tracker,
            )
            self._execution_engine = execution_engine
            await execution_engine.start()
            # Bridge tick feed so ExecutionEngine always has fresh bid/ask
            execution_engine.update_last_tick(self.primary_symbol.replace("_", "/"), None)
            logger.info("ExecutionEngine started (canonical execution path)")
        except Exception as exc:
            logger.warning(
                "ExecutionEngine init failed (%s) — falling back to direct broker calls",
                exc,
            )
            self._execution_engine = None

        # 7b. NuclearStrategyAgent — parallel signal source alongside HOPEFXBrain
        try:
            from nuclear.nuclear_agent import get_nuclear_agent

            nuclear_agent = get_nuclear_agent(symbol=self.primary_symbol.replace("/", "_"))
            self._nuclear_agent = nuclear_agent
            await nuclear_agent.start()
            brain.inject(cone_provider=nuclear_agent)
            logger.info("NuclearStrategyAgent started and cone evidence injected (symbol=%s)", self.primary_symbol)
        except Exception as exc:
            logger.warning("NuclearStrategyAgent init failed: %s", exc)
            self._nuclear_agent = None

        # 8. Equity snapshotter (background thread)
        trade_logger.start_equity_snapshotter(
            get_equity_fn=self._get_equity_for_snapshot,
        )

        # 9. Main loop
        self._running = True
        logger.info("═══ All systems live ═══")
        await self._run_loop()

    async def _init_broker(self) -> None:
        if self.broker_name == "oanda":
            await self._init_oanda()
        elif self.broker_name == "mt5":
            self._init_mt5()
        else:
            self._init_generic_broker()
        # The paper connector starts disconnected. Never advertise execution
        # before its account restore / multi-worker consistency check succeeds.
        from brokers.paper_trading import PaperTradingBroker

        if (
            isinstance(self._broker, PaperTradingBroker)
            and not self._broker.connected
            and not await self._broker.connect()
        ):
            raise RuntimeError("Paper broker connection refused; execution unavailable")

    async def _init_oanda(self) -> None:
        """
        Initialise the OANDA execution broker (REST only).

        OANDA is used exclusively for order placement, account queries, and
        position management.  Live price streaming is handled by NuclearStreamer.
        """
        risk_manager = self._risk_manager
        trade_logger = self._trade_logger
        if risk_manager is None or trade_logger is None:
            raise RuntimeError("Risk manager and trade logger must be ready before OANDA initialization")

        oanda_key = _optional("OANDA_API_KEY")
        oanda_account = _optional("OANDA_ACCOUNT_ID")
        if not oanda_key or not oanda_account:
            logger.warning("OANDA credentials missing — falling back to paper broker")
            self._init_generic_broker()
            return
        try:
            from brokers.oanda_stream import OANDAStream

            broker = OANDAStream(
                api_key=oanda_key,
                account_id=oanda_account,
                instruments=self.instruments,
                practice=self.practice,
            )
            await broker.__aenter__()
            connected = await broker.connect()
            if not connected:
                logger.error("OANDA connection failed — falling back to paper")
                self._init_generic_broker()
                return
            account = await broker.get_account_info()
            if account:
                logger.info(
                    "OANDA account: balance=%.2f equity=%.2f",
                    account.balance,
                    account.equity,
                )
                risk_manager.update_equity(_reported_equity(account.equity))
                trade_logger.log_equity(
                    equity=account.equity,
                    balance=account.balance,
                )
            self._broker = broker
            logger.info("OANDA execution broker ready (streaming via NuclearStreamer)")
        except EquityUnknownError as exc:
            logger.critical("OANDA connected but equity is unknown (%s) — refusing to start", exc)
            raise
        except Exception as exc:
            logger.error("OANDA init failed: %s — falling back to paper", exc)
            self._init_generic_broker()

    def _init_mt5(self) -> None:
        risk_manager = self._risk_manager
        if risk_manager is None:
            raise RuntimeError("Risk manager must be ready before MT5 initialization")
        try:
            from brokers.mt5_bridge import MT5Bridge

            self._broker = MT5Bridge.from_env()
            connected = self._broker.connect()
            if connected:
                acct = self._broker.get_account()
                logger.info(
                    "MT5 account: balance=%.2f equity=%.2f server=%s",
                    acct.get("balance", 0),
                    acct.get("equity", 0),
                    acct.get("server", "?"),
                )
                risk_manager.update_equity(_reported_equity(acct.get("equity")))
            else:
                logger.warning("MT5 connect failed — running in signal-export mode")
            logger.info("MT5Bridge ready")
        except EquityUnknownError as exc:
            logger.critical("MT5 connected but equity is unknown (%s) — refusing to start", exc)
            raise
        except Exception as exc:
            logger.error("MT5 init failed: %s — falling back to paper", exc)
            self._init_generic_broker()

    def _init_generic_broker(self) -> None:
        from brokers.factory import BrokerFactory

        name = self.broker_name if self.broker_name not in ("oanda", "mt5") else "paper"
        self._broker = BrokerFactory.create_broker(name)
        if self._broker is None:
            # Say the fallback out loud, and at a level above the success line it replaces.
            # Measured 2026-11-17: this function logged `Broker ready: <requested venue>`
            # whether or not the requested venue existed, because `create_broker` answers an
            # unloadable name with a bare `None` and the paper fallback then filled in. An
            # operator reading that line of a paper-only process sees a live venue connected.
            reason = BrokerFactory.availability_report()["unavailable"].get(name)
            logger.error(
                "broker %r is not available — %s. The engine is running on `paper` instead: "
                "no order from this process will reach %r",
                name,
                reason or "unknown broker name",
                name,
            )
            self._broker = BrokerFactory.create_broker("paper")
            name = "paper"
        logger.info("Broker ready: %s", name)

    # ── main loop ─────────────────────────────────────────────────────────────

    async def _run_loop(self) -> None:
        """
        Start NuclearStreamer for live ticks and the poll loop as fallback.

        NuclearStreamer feeds _on_tick via the _NuclearTickBridge subscriber.
        The poll loop runs concurrently and handles symbols not covered by
        the streamer (e.g. when no API keys are configured).
        """
        has_stream_key = any(
            [
                _optional("FINNHUB_API_KEY"),
                _optional("TWELVE_API_KEY"),
                _optional("POLYGON_API_KEY"),
            ]
        )

        tasks = []
        if has_stream_key:
            tasks += [self._nuclear_loop(), self._poll_loop()]
        else:
            logger.info(
                "No streaming API keys set — running poll loop only. "
                "Set FINNHUB_API_KEY / TWELVE_API_KEY / POLYGON_API_KEY for WebSocket ticks."
            )
            tasks.append(self._poll_loop())

        # Run NuclearStrategyAgent loop concurrently — approved signals are
        # delivered via _on_nuclear_signal() and merged with brain decisions.
        if self._nuclear_agent is not None:
            tasks.append(
                self._nuclear_agent.run_loop(
                    interval_s=float(_optional("NUCLEAR_INTERVAL_S", "5")),
                    on_signal=self._on_nuclear_signal,
                )
            )

        await asyncio.gather(*tasks, return_exceptions=True)

    async def _on_nuclear_signal(self, signal) -> None:
        """
        Callback invoked by NuclearStrategyAgent when an APPROVED signal is ready.

        Converts the NuclearSignal into an ExecutionRequest and routes it through
        the canonical ExecutionEngine path (OTel, TCA, pre-trade gate, SL/TP).
        Falls back to _execute_decision() if ExecutionEngine is unavailable.
        """
        if not self._execution_binding_is_safe():
            return
        try:
            # Kill-switch gate (fail closed). The ExecutionEngine path enforces
            # this too, but the fallback to direct broker calls below does not —
            # so check here as well, mirroring _on_tick. Any error blocks.
            try:
                from kill_switch import kill_switch as _ks

                if _ks.is_active():
                    logger.warning(
                        "Kill switch active (reason=%s) — nuclear signal dropped",
                        _ks.reason,
                    )
                    return
            except Exception as _ks_err:  # fail closed on any error
                logger.error(
                    "kill_switch check failed (%s) — dropping nuclear signal (fail-safe)",
                    _ks_err,
                )
                return

            # Skill gate. The agent's approval is its own shadow backtest of
            # the last 30 ticks and 5 bars — not an out-of-sample skill test —
            # and every approved signal used to be executed. A signal source
            # acts only once it has measured OOS skill over the base rate
            # (ml.component_skill, the promotion rule); until then its signal is
            # recorded and dropped. Fail closed: any error reading the weight
            # drops the signal too.
            try:
                from ml.component_skill import component_weight

                _nuc_skill = component_weight("NuclearStrategyAgent")
            except Exception as _sk_err:
                logger.error("Nuclear skill weight unreadable (%s) — dropping signal (fail-safe)", _sk_err)
                return
            if _nuc_skill.weight <= 0.0:
                logger.info(
                    "NuclearSignal %s %s conf=%.3f NOT executed — no measured skill: %s",
                    getattr(signal, "direction", "?"),
                    getattr(signal, "symbol", self.primary_symbol),
                    float(getattr(signal, "confidence", 0.0) or 0.0),
                    _nuc_skill.reason,
                )
                return

            direction = getattr(signal, "direction", "long")
            side = "BUY" if direction == "long" else "SELL"
            symbol = getattr(signal, "symbol", self.primary_symbol).replace("_", "/")
            confidence = float(getattr(signal, "confidence", 0.7))
            entry_price = float(getattr(signal, "entry_price", 0.0))
            stop_loss = getattr(signal, "stop_loss", None)
            take_profit = getattr(signal, "take_profit", None)

            logger.info(
                "NuclearSignal APPROVED: %s %s conf=%.3f entry=%.5f",
                side,
                symbol,
                confidence,
                entry_price,
            )

            risk_manager = self._risk_manager
            if risk_manager is None:
                logger.error("Risk manager unavailable — dropping nuclear signal (fail-safe)")
                return

            execution_engine = self._execution_engine
            if execution_engine is not None:
                from execution.engine import ExecutionRequest

                # Size via risk manager before submitting to ExecutionEngine
                class _NuclearDecision:
                    def __init__(self) -> None:
                        self.action = direction
                        self.confidence = confidence
                        self.reason = f"nuclear:{getattr(signal, 'strategy_id', 'unknown')}"

                sized = risk_manager.size_order(_NuclearDecision())
                if sized.quantity == 0:
                    logger.info("NuclearSignal blocked by risk manager (quantity=0)")
                    return

                req = ExecutionRequest(
                    symbol=symbol,
                    side=side,
                    quantity=sized.quantity,
                    order_type="LIMIT" if entry_price > 0 else "MARKET",
                    price=entry_price if entry_price > 0 else None,
                    stop_loss=float(stop_loss) if stop_loss else sized.stop_loss_usd,
                    take_profit=float(take_profit) if take_profit else sized.take_profit_usd,
                    strategy_id=f"nuclear:{getattr(signal, 'strategy_id', 'agent')}",
                    metadata={"confidence": confidence, "source": "nuclear_agent"},
                )
                trade_logger = self._trade_logger
                if trade_logger is None:
                    logger.error("Trade logger unavailable — dropping nuclear execution (fail-safe)")
                    return

                from core.live_order_gate import engine_order_refusal

                bound_broker = execution_engine._broker
                _limit_refusal = await engine_order_refusal(
                    source="root_engine",
                    brokers=bound_broker,
                    symbol=symbol,
                    side=side,
                    quantity=sized.quantity,
                    risk_manager=getattr(self, "_risk_manager", None),
                )
                if _limit_refusal is not None:
                    return
                if (
                    self._execution_engine is not execution_engine
                    or self._broker is not bound_broker
                    or execution_engine._broker is not bound_broker
                    or not self._execution_binding_is_safe()
                ):
                    logger.error("Execution broker binding changed during standing-limit check; order refused")
                    return
                report = await execution_engine.execute(req)
                if _confirmed_execution_fill(report):
                    order_id = report.order_id
                    if not isinstance(order_id, str) or not order_id.strip():
                        logger.error("Nuclear execution fill lacks an order ID; refusing to record it")
                        return
                    trade_logger.log_fill(
                        symbol=symbol,
                        side=side,
                        lots=report.filled_quantity,
                        requested_price=entry_price,
                        fill_price=report.average_price,
                        broker=self.broker_name,
                        order_id=order_id,
                        notes=f"nuclear|latency={report.latency_ms:.1f}ms",
                    )
                    risk_manager.notify_position_opened(symbol)
                    if self._position_tracker is not None:
                        from execution.position_tracker import Position

                        pos = Position(
                            id=order_id,
                            symbol=symbol,
                            side="long" if side == "BUY" else "short",
                            quantity=report.filled_quantity,
                            entry_price=report.average_price,
                            current_price=report.average_price,
                            stop_loss=float(stop_loss) if stop_loss else sized.stop_loss_usd,
                            take_profit=float(take_profit) if take_profit else sized.take_profit_usd,
                        )
                        await self._position_tracker.add_position(pos)
                    self._record_execution_in_oms(req, report)
                    logger.info(
                        "NuclearSignal executed: fill=%.5f latency=%.1fms",
                        report.average_price,
                        report.latency_ms,
                    )
                else:
                    logger.warning("NuclearSignal not filled (%s): %s", report.status.value, report.message)
            else:
                # Fallback: synthesise a brain-compatible decision and execute directly
                class _FallbackDecision:
                    action: str
                    confidence: float
                    reason: str

                d = _FallbackDecision()
                d.action = direction
                d.confidence = confidence
                d.reason = f"nuclear:{getattr(signal, 'strategy_id', 'agent')}"
                await self._execute_decision(d, entry_price, symbol)
        except Exception as exc:
            # Log with full traceback so the failure is visible in production logs.
            logger.exception(
                "_on_nuclear_signal FAILED — signal dropped: symbol=%s side=%s exc=%s",
                getattr(signal, "symbol", "?"),
                "BUY" if getattr(signal, "direction", "long") == "long" else "SELL",
                exc,
            )
            # Enqueue to dead-letter buffer so operators can inspect dropped signals.
            _dead_letter: deque[Any] | None = getattr(self, "_nuclear_dead_letter", None)
            if _dead_letter is None:
                self._nuclear_dead_letter: deque = deque(maxlen=100)
                _dead_letter = self._nuclear_dead_letter
            _dead_letter.append(
                {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "symbol": getattr(signal, "symbol", "?"),
                    "direction": getattr(signal, "direction", "?"),
                    "confidence": getattr(signal, "confidence", None),
                    "error": str(exc),
                    "error_type": type(exc).__name__,
                }
            )
            # Publish breach event so monitoring / alerting picks it up.
            try:
                from core.event_bus import bus as _eb

                await _eb.publish_breach(
                    {
                        "type": "nuclear_signal_dropped",
                        "symbol": getattr(signal, "symbol", "?"),
                        "error": str(exc),
                        "dead_letter_queue_depth": len(_dead_letter),
                    }
                )
            except Exception as _pub_exc:
                logger.debug("Could not publish nuclear breach event: %s", _pub_exc)

    async def _nuclear_loop(self) -> None:
        """
        Start NuclearStreamer and bridge ticks into the engine pipeline.

        NuclearStreamer is the SOLE source of live price data.
        OANDA / MT5 are never used for streaming.
        """
        from data_feed import NuclearStreamer

        engine_ref = self  # captured for the inner subscriber class

        class _NuclearTickBridge:
            """Subscriber that forwards NuclearStreamer ticks to the engine."""

            async def on_new_price(self, price: float) -> None:
                if not engine_ref._running:
                    return
                # NuclearStreamer delivers a single mid price; use it for bid/ask/mid.
                symbol = engine_ref.primary_symbol.replace("_", "/")
                await engine_ref._on_tick(
                    symbol=symbol,
                    bid=price,
                    ask=price,
                    mid=price,
                )

        self._streamer = NuclearStreamer(symbol="XAUUSD")
        self._streamer.subscribe(_NuclearTickBridge())
        # Mark the primary symbol in both formats (XAU_USD and XAU/USD) so the
        # poll loop can skip it regardless of which format instruments[] uses.
        _sym = self.primary_symbol
        self._streamer_active_symbols.add(_sym)
        self._streamer_active_symbols.add(_sym.replace("_", "/"))
        self._streamer_active_symbols.add(_sym.replace("/", "_"))
        logger.info(
            "NuclearStreamer starting — sources: finnhub=%s twelvedata=%s polygon=%s",
            bool(_optional("FINNHUB_API_KEY")),
            bool(_optional("TWELVE_API_KEY")),
            bool(_optional("POLYGON_API_KEY")),
        )
        try:
            self._streamer_task = asyncio.current_task()
            await self._streamer.run()
        except asyncio.CancelledError:
            ...  # nosec B110
        except Exception as exc:
            logger.error("NuclearStreamer error: %s", exc)

    async def _poll_loop(self) -> None:
        interval = float(_optional("POLL_INTERVAL_S", "5"))
        logger.info("Starting poll loop (interval=%.1fs)", interval)
        while self._running:
            try:
                for symbol in self.instruments:
                    # Skip symbols already covered by the NuclearStreamer WebSocket
                    sym_norm = symbol.replace("/", "_")
                    if sym_norm in self._streamer_active_symbols or symbol in self._streamer_active_symbols:
                        continue
                    await self._poll_symbol(symbol)
            except Exception as exc:
                logger.error("Poll loop error: %s", exc)
            await asyncio.sleep(interval)

    async def _poll_symbol(self, symbol: str) -> None:
        broker = self._broker
        if broker is None:
            logger.error("Broker unavailable; refusing poll for %s", symbol)
            return
        try:
            price_data: Any = None
            from brokers.paper_trading import PaperTradingBroker

            if isinstance(broker, PaperTradingBroker):
                # The seed table is not feed evidence. Replay only the original
                # timestamped tick; _on_tick validates its age before marking.
                tick = broker._read_tick(symbol)
                if tick is None:
                    return
                await self._on_tick(
                    symbol=symbol.replace("_", "/"),
                    bid=tick.bid,
                    ask=tick.ask,
                    mid=tick.mid,
                    tick_timestamp=tick.timestamp,
                )
                return
            if hasattr(broker, "get_price"):
                price_data = broker.get_price(symbol)
            elif hasattr(broker, "market_prices"):
                price_data = broker.market_prices.get(symbol, {})
            if price_data is None or not price_data:
                return
            # get_price() may return a scalar mid-price (float — e.g.
            # MultiSourceFeed) or a bid/ask dict, depending on the broker/feed
            # implementation. Handle both rather than assuming a dict.
            if isinstance(price_data, (int, float)) and not isinstance(price_data, bool):
                bid = ask = float(price_data)
            elif isinstance(price_data, dict):
                raw_bid = price_data.get("bid")
                if raw_bid is None:
                    raw_bid = price_data.get("price")
                if raw_bid is None:
                    return
                bid = float(raw_bid)
                raw_ask = price_data.get("ask")
                ask = float(raw_ask) if raw_ask is not None else bid
            else:
                return
            mid = (bid + ask) / 2
            if mid <= 0:
                return
            await self._on_tick(symbol=symbol.replace("_", "/"), bid=bid, ask=ask, mid=mid)
        except Exception as exc:
            logger.debug("Poll symbol %s error: %s", symbol, exc)

    # ── tick handler ──────────────────────────────────────────────────────────

    async def _on_tick(
        self,
        symbol: str,
        bid: float,
        ask: float,
        mid: float,
        tick_timestamp: datetime | None = None,
    ) -> None:
        """
        Full intelligence pipeline for one tick.

        Accumulates ticks into a rolling OHLCV window, then on every
        BARS_PER_SIGNAL tick fires brain.process_bar() → risk gate → order.

        Price enrichment: NuclearStreamer delivers a single mid price with no
        spread. We enrich bid/ask/spread from the data layer orchestrator's
        consensus tick (which has real bid/ask from GoldAPI). This ensures the
        OHLCV window has realistic spread-derived high/low rather than doji bars.
        """
        import math
        from types import SimpleNamespace

        if (
            any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in (bid, ask, mid))
            or not all(math.isfinite(value) and value > 0 for value in (bid, ask, mid))
            or not bid <= mid <= ask
        ):
            logger.warning("Invalid market tick refused for %s", symbol)
            return

        broker = self._broker
        if broker is None:
            logger.error("Broker unavailable; refusing market tick for %s", symbol)
            return

        sym_key = symbol.replace("/", "_")
        received_at = datetime.now(timezone.utc)
        source_timestamp = received_at if tick_timestamp is None else tick_timestamp
        source_seconds = received_at.timestamp()
        if tick_timestamp is not None:
            try:
                if isinstance(tick_timestamp, bool):
                    raise TypeError("Boolean timestamp is not a tick time")
                source_seconds = (
                    source_timestamp.timestamp() if isinstance(source_timestamp, datetime) else float(source_timestamp)
                )
                if not math.isfinite(source_seconds) or source_seconds > received_at.timestamp() + 5:
                    logger.warning("Invalid source tick time refused for %s", symbol)
                    return
            except (TypeError, ValueError, OverflowError):
                logger.warning("Invalid source timestamp refused for %s", symbol)
                return
        if (
            self.trading_mode == "paper"
            and broker._price_stale_secs > 0
            and received_at.timestamp() - source_seconds > broker._price_stale_secs
        ):
            logger.warning("Stale paper source tick refused for %s", symbol)
            return
        # Enrich with real bid/ask from data layer orchestrator when available.
        # NuclearStreamer delivers bid=ask=mid (no spread). The orchestrator's
        # consensus tick has real bid/ask from GoldAPI — use it to compute a
        # realistic spread for the OHLCV bar's high/low.
        _real_bid, _real_ask, spread = bid, ask, 0.0
        if self._dl_orchestrator:
            try:
                dl_tick = self._dl_orchestrator.get_latest_tick()
                dl_stamp = getattr(dl_tick, "timestamp", None)
                dl_symbol = str(getattr(dl_tick, "symbol", ""))
                dl_age = (
                    (received_at - dl_stamp).total_seconds()
                    if isinstance(dl_stamp, datetime) and dl_stamp.tzinfo is not None
                    else float("inf")
                )
                dl_limit = 120.0
                if self.trading_mode == "paper" and broker._price_stale_secs > 0:
                    dl_limit = min(dl_limit, broker._price_stale_secs)
                previously_seen = float("-inf")
                if self.trading_mode == "paper":
                    previously_seen = max(
                        (
                            stamp
                            for alias, stamp in broker._price_timestamps.items()
                            if alias.replace("/", "").replace("_", "").upper()
                            == symbol.replace("/", "").replace("_", "").upper()
                            and alias in broker._fed_symbols
                        ),
                        default=float("-inf"),
                    )
                if (
                    isinstance(dl_stamp, datetime)
                    and dl_tick
                    and dl_tick.is_valid()
                    and dl_symbol.replace("/", "").replace("_", "").upper()
                    == symbol.replace("/", "").replace("_", "").upper()
                    and -5 <= dl_age <= dl_limit
                    and dl_stamp.timestamp() > previously_seen
                    and (tick_timestamp is None or dl_stamp.timestamp() >= source_seconds)
                    and all(math.isfinite(value) and value > 0 for value in (dl_tick.bid, dl_tick.mid, dl_tick.ask))
                    and dl_tick.bid <= dl_tick.mid <= dl_tick.ask
                    and abs(dl_tick.mid - mid) / max(mid, 1.0) < 0.005
                ):
                    # Use orchestrator mid if NuclearStreamer price is within 0.5%
                    # (sanity check — reject if sources diverge significantly)
                    _real_bid = dl_tick.bid
                    _real_ask = dl_tick.ask
                    spread = dl_tick.spread
                    mid = dl_tick.mid
                    source_timestamp = dl_stamp
            except Exception:  # nosec B110 - intentional fallback to NuclearStreamer price
                ...  # nosec B110

        if (
            not all(math.isfinite(value) and value > 0 for value in (_real_bid, _real_ask, mid))
            or not _real_bid <= mid <= _real_ask
        ):
            logger.warning("Invalid enriched quote refused for %s", symbol)
            return

        # The source tick's timestamp stays attached through polling, so a
        # stale quote cannot become fresh merely by being polled again.
        tick = SimpleNamespace(
            symbol=symbol,
            bid=_real_bid,
            ask=_real_ask,
            mid=mid,
            timestamp=source_timestamp,
            source="hopefx_engine",
        )
        if self.trading_mode == "paper":
            from brokers.paper_trading import PaperTradingBroker

            if not isinstance(broker, PaperTradingBroker):
                logger.error("Paper tick refused: canonical broker unavailable")
                return
            try:
                if not broker.observe_tick(tick):
                    logger.warning("Paper tick refused for %s", symbol)
                    return
            except (RuntimeError, ValueError, ConnectionError) as exc:
                logger.error("Paper tick unavailable for %s: %s", symbol, type(exc).__name__)
                return

        if self.trading_mode == "paper" and self._position_tracker is not None:
            reconciled_trade_ids: set[str] = set()
            # Committed broker history can contain a closure made by another
            # worker. Consume it only for an exact locally tracked opening ID.
            local_open_ids = {pos.id for pos in self._position_tracker.get_all_positions()}
            pending_closures = {closed.trade_id: closed for closed in broker._last_observed_closures}
            for closed in broker._closed_trades:
                position_id = getattr(closed, "position_id", None)
                if isinstance(position_id, str) and position_id in local_open_ids:
                    pending_closures.setdefault(closed.trade_id, closed)
            for closed in pending_closures.values():
                closed_symbol = str(closed.symbol).replace("/", "").replace("_", "").upper()
                from core.side import normalise_side

                same_symbol = [
                    pos
                    for pos in self._position_tracker.get_all_positions()
                    if pos.symbol.replace("/", "").replace("_", "").upper() == closed_symbol
                ]
                candidates = [
                    pos
                    for pos in same_symbol
                    if pos.id == getattr(closed, "position_id", None)
                    and normalise_side(pos.side) == normalise_side(closed.side)
                ]
                exit_quantity = float(closed.exit_quantity)
                if (
                    not getattr(closed, "position_id", None)
                    or len(candidates) != len(same_symbol)
                    or not candidates
                    # An unknown entry price cannot be matched against the broker's
                    # entry: reconcile it first (owner policy 2026-11-20).
                    or any(getattr(pos, "price_unknown", False) or pos.entry_price is None for pos in candidates)
                    or not math.isclose(sum(pos.quantity for pos in candidates), exit_quantity, rel_tol=1e-9)
                    or not math.isclose(
                        sum(pos.entry_price * pos.quantity for pos in candidates) / exit_quantity,
                        float(closed.entry_price),
                        rel_tol=1e-9,
                        abs_tol=1e-8,
                    )
                ):
                    logger.error("Paper closure exposure mismatch for %s; reconciliation required", closed.symbol)
                    continue
                candidate_evidence = [(pos, pos.symbol, pos.side, pos.quantity, pos.entry_price) for pos in candidates]
                closed_positions = []
                for pos, symbol_at_match, side_at_match, quantity_at_match, entry_at_match in candidate_evidence:
                    settled = await self._position_tracker.close_position(
                        pos.id,
                        float(closed.exit_price),
                        expected=(pos, symbol_at_match, side_at_match, quantity_at_match, entry_at_match),
                    )
                    if settled is None:
                        logger.error(
                            "Paper tracker close unavailable for %s; reconciliation required",
                            closed.trade_id,
                        )
                        break
                    closed_positions.append(settled)
                if len(closed_positions) != len(candidates):
                    continue
                reconciled_trade_ids.add(closed.trade_id)
                if self._risk_manager is not None:
                    self._risk_manager.notify_position_closed(closed.symbol)
            if reconciled_trade_ids:
                broker.acknowledge_observed_closures(reconciled_trade_ids)

        if self._execution_engine is not None:
            self._execution_engine.update_last_tick(symbol, tick)
        if self._position_tracker is not None:
            for alias in dict.fromkeys((symbol, sym_key, sym_key.replace("_", ""))):
                await self._position_tracker.update_prices(alias, mid)

        # Feed mid-price into rolling correlation calculator for risk checks.
        if self._risk_manager is not None:
            with contextlib.suppress(Exception):
                self._risk_manager.update_correlation_prices(sym_key, mid)

        if sym_key not in self._ohlcv_window:
            self._ohlcv_window[sym_key] = deque(maxlen=500)

        # Build OHLCV bar: use spread to give high/low realistic range.
        # Without spread, every bar is a doji — the ML model gets zero ATR signal.
        half_spread = spread / 2.0 if spread > 0 else mid * 0.0001

        # ── H1 bar aggregation ────────────────────────────────────────────────
        now = datetime.now(timezone.utc)
        bar_time = now.replace(minute=0, second=0, microsecond=0)

        if sym_key not in self._current_bar_time:
            # First tick for this symbol — start a new bar
            self._current_bar_time[sym_key] = bar_time
            self._current_bar[sym_key] = {
                "open": mid - half_spread,
                "high": mid + half_spread,
                "low": mid - half_spread,
                "close": mid,
                "volume": 1.0,
            }
            return  # wait for the bar to close before firing

        if bar_time > self._current_bar_time[sym_key]:
            # New hour — previous bar is complete; append it
            completed = self._current_bar[sym_key]
            self._ohlcv_window[sym_key].append(completed)
            self._bar_count += 1

            # Start fresh bar for this tick
            self._current_bar_time[sym_key] = bar_time
            self._current_bar[sym_key] = {
                "open": mid - half_spread,
                "high": mid + half_spread,
                "low": mid - half_spread,
                "close": mid,
                "volume": 1.0,
            }
            # Fall through: process the completed bar
        else:
            # Same bar — update OHLC in place
            bar = self._current_bar[sym_key]
            bar["high"] = max(bar["high"], mid + half_spread)
            bar["low"] = min(bar["low"], mid - half_spread)
            bar["close"] = mid
            bar["volume"] += 1.0
            return  # don't fire brain mid-bar

        window = list(self._ohlcv_window[sym_key])
        if len(window) < self._min_bars:
            logger.debug(
                "Waiting for %d bars (have %d) for %s",
                self._min_bars,
                len(window),
                sym_key,
            )
            return

        ohlcv_df = pd.DataFrame(window)

        # ── Brain decision (ML + regime + strategy) ───────────────────────────
        brain = self._brain
        if brain is None:
            logger.error("Brain unavailable; refusing to process a trade signal for %s", sym_key)
            return
        try:
            decision = brain.process_bar(ohlcv_df, symbol=sym_key)
        except Exception as exc:
            logger.error("Brain.process_bar failed for %s: %s", sym_key, exc)
            return

        logger.info(
            "Brain[%s]: action=%s conf=%.3f regime=%s strategy=%s ml_prob=%s ml_conf=%.3f abstain=%s reason=%s",
            sym_key,
            decision.action,
            decision.confidence,
            decision.regime,
            decision.strategy,
            "unmeasured" if decision.ml_probability is None else f"{decision.ml_probability:.3f}",
            decision.ml_confidence,
            decision.ml_abstain,
            decision.reason,
        )

        # ── Execute if signal is strong enough ────────────────────────────────
        # Block execution if kill switch or risk orchestrator has halted trading.
        # Fail-safe: any import/runtime error defaults to blocking the order so
        # a broken kill-switch never silently allows trading to continue.
        trading_blocked = False
        try:
            from kill_switch import kill_switch as _ks

            if _ks.is_active():
                logger.warning(
                    "Kill switch active (reason=%s) — order blocked for %s",
                    _ks.reason,
                    sym_key,
                )
                trading_blocked = True
        except ImportError as _ks_err:
            # kill_switch module missing — block as a safety measure
            logger.error(
                "kill_switch import failed (%s) — blocking order for %s (fail-safe)",
                _ks_err,
                sym_key,
            )
            trading_blocked = True
        except Exception as _ks_err:
            logger.error(
                "kill_switch check raised %s — blocking order for %s (fail-safe)",
                _ks_err,
                sym_key,
            )
            trading_blocked = True

        if not trading_blocked:
            try:
                from risk.orchestrator import risk_orchestrator as _ro

                if not _ro.is_trading_allowed():
                    logger.warning(
                        "RiskOrchestrator: trading halted (max_risk=%.2f) — order blocked for %s",
                        _ro.get_max_risk(),
                        sym_key,
                    )
                    trading_blocked = True
            except ImportError as _ro_err:
                logger.error(
                    "risk.orchestrator import failed (%s) — blocking order for %s (fail-safe)",
                    _ro_err,
                    sym_key,
                )
                trading_blocked = True
            except Exception as _ro_err:
                logger.error(
                    "RiskOrchestrator check raised %s — blocking order for %s (fail-safe)",
                    _ro_err,
                    sym_key,
                )
                trading_blocked = True

        # ── LiveTradingGate — all 5 statistical safety checks ─────────────────
        # Checks: kill switch, 30-day paper clock, OOS accuracy >= 0.60,
        # Sharpe SE gate (N >= 600 trades), FEATURE_LIVE_TRADING=true.
        # Fail-safe: any import/runtime error blocks the order.
        if not trading_blocked:
            try:
                from core.live_trading_gate import get_gate as _get_gate

                _gate_result = _get_gate().check()
                if not _gate_result.allowed:
                    logger.warning(
                        "LiveTradingGate blocked order for %s: %s",
                        sym_key,
                        _gate_result.reason,
                    )
                    trading_blocked = True
            except ImportError as _gate_err:
                logger.error(
                    "live_trading_gate import failed (%s) — blocking order for %s (fail-safe)",
                    _gate_err,
                    sym_key,
                )
                trading_blocked = True
            except Exception as _gate_err:
                logger.error(
                    "LiveTradingGate check raised %s — blocking order for %s (fail-safe)",
                    _gate_err,
                    sym_key,
                )
                trading_blocked = True

        min_conf = float(_optional("MIN_SIGNAL_CONFIDENCE", "0.35"))
        if not trading_blocked and decision.action in ("long", "short") and decision.confidence >= min_conf:
            # Stamp the live mid-price onto the decision so RiskManager.size_order()
            # can use the real current price instead of the hardcoded 1900.0 fallback.
            decision.tick_mid = mid

            # ── SniperEntryEngine refinement ──────────────────────────────────
            # Attempt to refine the brain signal into a precision limit-order
            # setup (HTF OB + LTF M5 BOS/CHoCH + displacement CE).
            # Falls back to market order when sniper conditions are not met.
            sniper_setup = None
            if self._sniper is not None:
                try:
                    ohlcv_df_for_sniper = pd.DataFrame(list(self._ohlcv_window.get(sym_key, [])))
                    # Estimate current spread from the OHLCV window (high - low of last bar)
                    _spread = 0.0
                    if not ohlcv_df_for_sniper.empty:
                        _last = ohlcv_df_for_sniper.iloc[-1]
                        _spread = float(_last.get("high", mid) - _last.get("low", mid))
                    sniper_setup = self._sniper.refine(
                        decision=decision,
                        htf_df=ohlcv_df_for_sniper,
                        orchestrator=self._dl_orchestrator,
                        spread=_spread,
                    )
                    if sniper_setup:
                        logger.info(
                            "Sniper setup confirmed for %s: entry=%.5f sl=%.5f tp=%.5f conf=%.3f",
                            sym_key,
                            sniper_setup.entry_price,
                            sniper_setup.stop_loss,
                            sniper_setup.take_profit,
                            sniper_setup.confidence,
                        )
                        # Promote sniper confidence back onto the decision for logging
                        decision.confidence = sniper_setup.confidence
                        decision.reason = sniper_setup.reason
                except Exception as _sniper_exc:
                    logger.warning(
                        "SniperEntryEngine.refine raised %s for %s — falling back to market order",
                        _sniper_exc,
                        sym_key,
                    )
                    sniper_setup = None

            await self._execute_decision(decision, mid, sym_key, sniper_setup=sniper_setup)

        # ── Drift monitor check (every N completed bars) ──────────────────────
        self._bars_since_drift_check += 1
        if self._bars_since_drift_check >= self._drift_check_interval:
            self._bars_since_drift_check = 0
            try:
                from ml.drift_monitor import get_drift_monitor

                dm = get_drift_monitor()
                report = dm.compute(ohlcv_df)
                if report.n_features_checked == 0:
                    logger.warning("Drift monitor could not compare any live features; drift status remains unknown.")
                elif report.requires_retrain:
                    logger.warning("Feature drift detected — consider retraining: %s", report)
            except Exception as _drift_exc:
                logger.debug("Drift check failed: %s", _drift_exc)

        # ── Dispatch news/sentiment event to nuclear supervisor ───────────────
        # Extract sentiment from brain decision metadata if available
        if self._news_callbacks or not self._news_queue.empty():
            await self._maybe_dispatch_news_event(ohlcv_df, decision, mid)

        # ── Equity snapshot ───────────────────────────────────────────────────
        await self._update_equity()

    async def _maybe_dispatch_news_event(self, ohlcv_df, decision, mid: float) -> None:
        """
        Build a news event from available signals and dispatch to nuclear supervisor.

        Pulls sentiment from the brain decision, volatility from recent price
        action, and current exposure from the risk orchestrator.  Only fires
        when there is something meaningful to report (sentiment != 0 or
        volatility is elevated).
        """
        try:
            # Sentiment: from brain decision metadata or ML features
            sentiment = 0.0
            if hasattr(decision, "metadata") and isinstance(decision.metadata, dict):
                sentiment = float(decision.metadata.get("sentiment", 0.0))
            elif getattr(decision, "ml_probability", None) is not None:
                # Proxy: ml_probability > 0.5 = bullish, < 0.5 = bearish
                sentiment = float(decision.ml_probability) * 2 - 1.0

            # Volatility: std of last 20 closes normalised to 1.0 = normal
            vol = 1.0
            if len(ohlcv_df) >= 20:
                closes = ohlcv_df["close"].tail(20).values
                std = float(closes.std())
                mean = float(abs(closes.mean()))
                if mean > 0:
                    vol = max(0.1, (std / mean) * 100)  # % vol, 1.0 = 1% = normal

            # Current exposure from orchestrator
            exposure = 0.5
            try:
                from risk.orchestrator import risk_orchestrator as _ro

                exposure = await _ro.get_current_exposure()
            except Exception as _exc:
                logger.debug("Suppressed exception: %s", _exc)

            # Only dispatch if there's an elevated signal worth checking
            if abs(sentiment) < 0.1 and vol < 1.5:
                return

            # Build a synthetic news text from the decision reason
            text = getattr(decision, "reason", "") or ""
            if not text:
                return

            event = {
                "text": text,
                "volatility": vol,
                "sentiment": sentiment,
                "current_exposure": exposure,
            }
            await self._on_news_event(event)
        except Exception as exc:
            logger.debug("_maybe_dispatch_news_event error: %s", exc)

    def _record_execution_in_oms(self, request, report) -> None:
        """Record execution evidence without a second order submission."""
        if self._oms is None:
            return
        from decimal import Decimal

        try:
            self._oms.record_execution_fill(
                order_id=report.order_id,
                symbol=request.symbol,
                side=request.side,
                quantity=Decimal(str(request.quantity)),
                filled_quantity=Decimal(str(report.filled_quantity)),
                fill_price=Decimal(str(report.average_price)),
                status=report.status.name,
                order_type=request.order_type,
                price=Decimal(str(request.price)) if request.price is not None else None,
                strategy_id=request.strategy_id,
                request_id=request.request_id,
            )
        except (ValueError, TypeError, AttributeError) as exc:
            logger.error(
                "Confirmed execution %s could not be recorded in OMS; reconciliation required: %s",
                report.order_id,
                exc,
            )

    def _algo_context_for_router(self):
        """The SmartRouter algo context, or None unless all three parts exist.

        A large order may run as an algo only when the risk manager (per-child
        re-approval), the data orchestrator (per-child price) and the position
        tracker (one aggregated position) are all wired. With None the router
        refuses large orders (``algo_delegation_disabled``). At defaults this
        fallback path is live-only and capped at MAX_LIVE_POSITION_SIZE (1.0),
        below ALGO_LARGE_ORDER_THRESHOLD (10.0), so it never sends a large order.
        """
        risk_manager = getattr(self, "_risk_manager", None)
        orchestrator = getattr(self, "_dl_orchestrator", None)
        tracker = getattr(self, "_position_tracker", None)
        if risk_manager is None or orchestrator is None or tracker is None:
            return None
        from execution.smart_router import AlgoExecutionContext

        return AlgoExecutionContext(risk_manager=risk_manager, data_orchestrator=orchestrator, fill_sink=tracker)

    def _execution_binding_is_safe(self) -> bool:
        """Canonical execution must use the root broker; paper must also be simulated."""
        if self.trading_mode == "live":
            executor = getattr(self, "_execution_engine", None)
            if executor is None:
                return True  # The fallback has its own broker and authorization checks.
            broker = getattr(self, "_broker", None)
            if broker is not None and getattr(executor, "_broker", None) is broker:
                return True
            logger.error("Live order refused: canonical execution broker binding unavailable or mismatched")
            return False
        if self.trading_mode != "paper":
            logger.error("Order refused: unknown trading mode %r", self.trading_mode)
            return False
        try:
            from brokers.paper_trading import PaperTradingBroker

            broker = getattr(self, "_broker", None)
            executor = getattr(self, "_execution_engine", None)
            if (
                executor is not None
                and isinstance(broker, PaperTradingBroker)
                and getattr(executor, "_broker", None) is broker
            ):
                return True
        except ImportError as exc:
            logger.error("Paper execution binding unavailable: %s", type(exc).__name__)
            return False
        logger.error("Paper order refused: canonical paper execution binding unavailable")
        return False

    async def _execute_decision(
        self,
        decision,
        price: float,
        symbol: str,
        sniper_setup=None,
    ) -> None:
        """
        Execute a brain decision through the canonical ExecutionEngine path.

        Routes paper and live through ExecutionEngine (OTel tracing, TCA,
        pre-trade gate, SL/TP monitor, Redis state persistence). Paper refuses
        when its canonical simulated broker binding is unavailable. The existing
        direct broker fallback is restricted to live mode.

        When ``sniper_setup`` is provided the order is placed as a LIMIT order
        at the CE level with sniper-derived SL/TP; otherwise MARKET at ``price``.
        """
        if not self._execution_binding_is_safe():
            return

        risk_manager = self._risk_manager
        trade_logger = self._trade_logger
        if risk_manager is None or trade_logger is None:
            logger.error("Risk manager or trade logger unavailable; refusing order (fail-safe)")
            return

        execution_engine = self._execution_engine
        import inspect as _inspect

        side = "BUY" if decision.action == "long" else "SELL"

        # ── Resolve order parameters (sniper limit vs market fallback) ────────
        if sniper_setup is not None:
            order_type = "LIMIT"
            exec_price = sniper_setup.entry_price
            stop_loss_price = sniper_setup.stop_loss
            take_profit_price = sniper_setup.take_profit
        else:
            order_type = "MARKET"
            exec_price = price
            stop_loss_price = None
            take_profit_price = None

        # ── Risk-manager position sizing ──────────────────────────────────────
        # A brain decision names its side as ``action``; size_order reads
        # ``direction`` and defaulted every decision to long, so a short was sized,
        # stopped and token-bound as a long. Size it as the side we will send.
        sized = risk_manager.size_order(_SizedAs(decision, side))
        if sized.quantity == 0:
            logger.info(
                "Order rejected by risk manager for %s — reason=%s",
                symbol,
                getattr(sized, "reject_reason", "quantity=0"),
            )
            return

        # Use sniper SL/TP when available; fall back to risk-manager values
        if stop_loss_price is None:
            stop_loss_price = sized.stop_loss_usd
        if take_profit_price is None:
            take_profit_price = sized.take_profit_usd

        quantity = sized.quantity
        is_live = self.trading_mode == "live"
        max_qty = self.MAX_LIVE_POSITION_SIZE if is_live else self.MAX_PAPER_POSITION_SIZE
        if quantity > max_qty:
            logger.warning(
                "Position size %.4f exceeds safety cap %.1f (%s mode) — capping",
                quantity,
                max_qty,
                self.trading_mode,
            )
            quantity = max_qty

        # ── Measured execution — route through ExecutionEngine ────────────────
        # ExecutionEngine provides: OTel tracing, TCA recording, 12-check
        # pre-trade gate, SL/TP monitor, Redis state persistence, and circuit
        # breaker.  Falls back to direct SmartRouter → broker call only when
        # ExecutionEngine is unavailable (startup failure or import error).
        try:
            fill_price = exec_price

            if execution_engine is not None:
                # ── Canonical path: ExecutionEngine ───────────────────────────
                from execution.engine import ExecutionRequest

                req = ExecutionRequest(
                    symbol=symbol,
                    side=side,
                    quantity=quantity,
                    order_type=order_type,
                    price=exec_price if order_type == "LIMIT" else None,
                    stop_price=exec_price if order_type == "STOP" else None,
                    stop_loss=stop_loss_price,
                    take_profit=take_profit_price,
                    strategy_id=getattr(decision, "reason", "brain"),
                    metadata={
                        "confidence": getattr(decision, "confidence", 0.0),
                        "source": "hopefx_engine",
                    },
                )
                from core.live_order_gate import engine_order_refusal

                bound_broker = execution_engine._broker
                _limit_refusal = await engine_order_refusal(
                    source="root_engine",
                    brokers=bound_broker,
                    symbol=symbol,
                    side=side,
                    quantity=quantity,
                    risk_manager=getattr(self, "_risk_manager", None),
                )
                if _limit_refusal is not None:
                    return
                if (
                    self._execution_engine is not execution_engine
                    or self._broker is not bound_broker
                    or execution_engine._broker is not bound_broker
                    or not self._execution_binding_is_safe()
                ):
                    logger.error("Execution broker binding changed during standing-limit check; order refused")
                    return
                report = await execution_engine.execute(req)

                if report.status.name not in ("FILLED", "PARTIAL"):
                    # A refusal, pending acceptance, or unknown outcome ends this
                    # attempt. Retrying via another broker bypasses the canonical
                    # pre-trade gate and can duplicate an in-flight order.
                    logger.warning("ExecutionEngine order not filled (%s): %s", report.status.value, report.message)
                    return
                if not _confirmed_execution_fill(report):
                    logger.error(
                        "ExecutionEngine returned an unconfirmed fill for %s — reconcile before retry",
                        req.request_id,
                    )
                    return
                else:
                    order_id = report.order_id
                    if not isinstance(order_id, str) or not order_id.strip():
                        logger.error("ExecutionEngine fill lacks an order ID; refusing to record it")
                        return
                    fill_price = report.average_price
                    trade_logger.log_fill(
                        symbol=symbol,
                        side=side,
                        lots=report.filled_quantity,
                        requested_price=exec_price,
                        fill_price=fill_price,
                        broker=self.broker_name,
                        order_id=order_id,
                        notes=f"{getattr(decision, 'reason', 'brain')}|latency={report.latency_ms:.1f}ms",
                    )
                    logger.info(
                        "ExecutionEngine fill: %s %s %s %.4f @ %.5f  sl=%.5f tp=%.5f  latency=%.1fms",
                        order_type,
                        side,
                        symbol,
                        report.filled_quantity,
                        fill_price,
                        stop_loss_price or 0.0,
                        take_profit_price or 0.0,
                        report.latency_ms,
                    )
                    risk_manager.notify_position_opened(symbol)

                    # Register fill with PositionTracker
                    if self._position_tracker is not None:
                        from execution.position_tracker import Position

                        pos = Position(
                            id=order_id,
                            symbol=symbol,
                            side="long" if side == "BUY" else "short",
                            quantity=report.filled_quantity,
                            entry_price=fill_price,
                            current_price=fill_price,
                            stop_loss=stop_loss_price,
                            take_profit=take_profit_price,
                        )
                        await self._position_tracker.add_position(pos)

                    # Observe the already executed fill; never submit it again.
                    self._record_execution_in_oms(req, report)

                    # Opening simulated fills are not settled model outcomes.
                    if self.trading_mode == "paper":
                        return

                    # Online learner feedback
                    try:
                        from core.signal_engine import notify_fill as _notify_fill

                        _notify_fill(
                            pd.DataFrame(
                                [
                                    {
                                        "symbol": symbol,
                                        "direction": side,
                                        "fill_price": fill_price,
                                        "confidence": getattr(decision, "confidence", 0.0),
                                        "source": "hopefx_engine",
                                    }
                                ]
                            ),
                            label=1,
                            primary_prob=getattr(decision, "confidence", None),
                        )
                    except Exception as _ol_exc:
                        logger.debug("notify_fill skipped: %s", _ol_exc)
                    return  # ExecutionEngine handled it — done

            # ── Fallback path: SmartRouter → direct broker call ───────────────
            # Used only when ExecutionEngine was unavailable before this order.
            broker = self._broker
            if broker is None:
                logger.error("Broker unavailable; refusing direct fallback order for %s", symbol)
                return
            # The kill switch must also be enforced here, including if reading
            # its persisted state fails; this path bypasses ExecutionEngine.
            try:
                from kill_switch import KillSwitch

                if KillSwitch().is_active():
                    logger.critical("Fallback order blocked by kill switch: %s", symbol)
                    return
            except Exception as ks_exc:
                logger.critical("Fallback kill-switch check failed for %s: %s", symbol, ks_exc)
                return
            # Check for existing opposite position — close first
            if hasattr(broker, "get_positions"):
                _pos_coro = broker.get_positions()
                positions = await _pos_coro if _inspect.isawaitable(_pos_coro) else _pos_coro
                for pos in positions or []:
                    pos_symbol = getattr(pos, "symbol", "")
                    pos_side = str(getattr(pos, "side", "")).upper()
                    if pos_symbol == symbol:
                        opposite = (pos_side in ("SELL", "SHORT") and side == "BUY") or (
                            pos_side in ("BUY", "LONG") and side == "SELL"
                        )
                        if opposite:
                            # This close is part of an automated reversal, not an
                            # independent emergency close. Validate the proposed
                            # opening before changing the existing position. Keep
                            # the token unspent for the eventual opening send.
                            try:
                                from invariants import enforcement as _enforcement

                                _reversal_auth = _enforcement.enforce_order_authorization(
                                    {
                                        "symbol": symbol,
                                        "direction": side,
                                        "quantity": quantity,
                                        "risk_approval_token": getattr(sized, "risk_approval_token", None),
                                        "decision_id": getattr(decision, "decision_id", None),
                                    },
                                    consume=False,
                                )
                                if (
                                    _reversal_auth.allowed is not True
                                    or _reversal_auth.mode != _enforcement.MODE_ENFORCE
                                    or _reversal_auth.reason != "ok"
                                    or _reversal_auth.violations
                                ):
                                    logger.error("Reversal refused before close: authorization not enforced or invalid")
                                    return
                            except Exception as _auth_exc:
                                logger.error("Reversal authorization failed before close: %s", type(_auth_exc).__name__)
                                return
                            logger.info(
                                "Closing existing %s %s before opening %s",
                                pos_side,
                                symbol,
                                side,
                            )
                            if not hasattr(broker, "close_position"):
                                logger.error(
                                    "Broker cannot close the opposite %s %s — reversal to %s refused",
                                    pos_side,
                                    symbol,
                                    side,
                                )
                                return
                            _close = broker.close_position(symbol)
                            _close_raw = await _close if _inspect.isawaitable(_close) else _close
                            # The answer used to be discarded: a refused close
                            # (False, OANDA's truthy {"status": "rejected"}) was
                            # reported to risk as closed and the reversal was
                            # placed on top of the position that stayed open.
                            from brokers.cancel_outcome import (
                                CLOSE_CONFIRMED,
                                CLOSE_REFUSED,
                                CancelOutcome,
                                interpret_broker_ack,
                            )

                            _close_outcome = interpret_broker_ack(_close_raw, CLOSE_CONFIRMED, CLOSE_REFUSED)
                            if _close_outcome is not CancelOutcome.CONFIRMED:
                                logger.error(
                                    "Close of opposite %s %s NOT confirmed (%s: %r) — reversal to %s refused; "
                                    "reconcile the position before retrying",
                                    pos_side,
                                    symbol,
                                    _close_outcome.name,
                                    _close_raw,
                                    side,
                                )
                                return
                            risk_manager.notify_position_closed(symbol)

            if not hasattr(broker, "place_order"):
                logger.warning("Broker has no place_order — skipping live order")
                return

            from brokers.oanda_stream import OANDAStream

            # MUST come from brokers.base — that is the enum OANDAStream
            # compares against. `brokers.OrderSide` is a *separate* class whose
            # members ('buy'/'sell') never equal base's ('BUY'/'SELL'), so
            # importing it here made every BUY fall through to the sell branch
            # and reach OANDA as negative units. See S13-03.
            from brokers.base import OrderSide as _OrderSide

            if isinstance(broker, OANDAStream):
                order_kwargs: dict = {
                    "symbol": symbol,
                    "side": _OrderSide.BUY if side == "BUY" else _OrderSide.SELL,
                    "units": quantity,
                    "stop_loss": stop_loss_price,
                    "take_profit": take_profit_price,
                }
            else:
                order_kwargs = {
                    "symbol": symbol,
                    "side": side,
                    "lots": quantity,
                }

            result = None
            _used_smart_router = False
            try:
                from execution.smart_router import SmartRouter as _SmartRouter

                if self._smart_router is None:
                    # Large orders run as an algo only with all three of these
                    # wired; otherwise the router refuses them (owner decision).
                    self._smart_router = _SmartRouter(algo_context=self._algo_context_for_router())
                    self._smart_router.add_broker("primary", broker)
                    try:
                        from brokers.factory import BrokerFactory as _BF

                        _seen_classes: set[type] = {type(broker)}
                        for _broker_name in _BF.list_brokers():
                            if _broker_name in ("primary",):
                                continue
                            try:
                                _candidate = _BF.create_broker(_broker_name)
                                if _candidate is None or type(_candidate) in _seen_classes:
                                    continue
                                _seen_classes.add(type(_candidate))
                                if await _connect_candidate(_candidate):
                                    self._smart_router.add_broker(_broker_name, _candidate)
                            except Exception as _reg_exc:
                                logger.debug("SmartRouter: skipping %s (%s)", _broker_name, _reg_exc)
                    except Exception as _factory_exc:
                        logger.warning("SmartRouter broker registration failed: %s", _factory_exc)

                sr_request = {
                    "symbol": symbol,
                    "direction": "long" if side == "BUY" else "short",
                    "quantity": quantity,
                    "order_type": order_type.lower(),
                    "mid_price": exec_price,
                    "bid": exec_price,
                    "ask": exec_price,
                    "spread": 0.0,
                    "confidence": getattr(decision, "confidence", 0.5),
                    "sentiment": 0.0,
                    "impact": 0.0,
                    "features": {},
                    # Proof the order passed the risk gate, and the decision it
                    # serves: enforce_order_authorization reads both (F0-04G).
                    "risk_approval_token": getattr(sized, "risk_approval_token", None),
                    "decision_id": getattr(decision, "decision_id", None),
                    # A large order run as an algo applies these once, to its one position.
                    "stop_loss": stop_loss_price,
                    "take_profit": take_profit_price,
                    # The strategy the router checks standing limits under.
                    "strategy": "root_engine",
                }
                sr_result = await self._smart_router.route_and_execute(sr_request)
                if sr_result.get("status") == "algo_submitted":
                    # Handed off: the router re-approves, prices and books every
                    # child into one position. Nothing is booked here, and no
                    # direct order may follow.
                    logger.info(
                        "SmartRouter: %s %s %.4f handed to the algo layer (algo_id=%s)",
                        side,
                        symbol,
                        quantity,
                        sr_result.get("algo_id"),
                    )
                    return
                if sr_result.get("status") == "filled":
                    result = sr_result
                    _used_smart_router = True
                    logger.info(
                        "SmartRouter fill: broker=%s fill=%.5f",
                        sr_result.get("broker"),
                        sr_result.get("fill_price", price),
                    )
                elif _router_refusal_is_terminal(sr_result.get("reason")):
                    # A POLICY denial, not a transport gap. This branch used to
                    # log a warning and then place the order directly anyway, so
                    # `enforce_order_authorization` could log "Router BLOCKED
                    # order" at CRITICAL and the order still reached the broker.
                    # Five controls were bypassed this way: the authorization
                    # token check, the spread guard, the news blackout, the
                    # macro blackout and the FIA 3.4 regulatory throttle.
                    logger.error(
                        "SmartRouter REFUSED %s %s (%s) — policy denial is terminal, no order placed",
                        side,
                        symbol,
                        sr_result.get("reason"),
                    )
                    return
                elif sr_result.get("status") == "rejected" and sr_result.get("reason") == "no_brokers_available":
                    logger.warning(
                        "SmartRouter found no venue (%s) — falling back to direct order",
                        sr_result.get("reason"),
                    )
                else:
                    logger.error("SmartRouter outcome unknown (%s) — reconcile before retry", sr_result)
                    return
            except Exception as _sr_exc:
                # An exception can be raised after the order was transmitted, so
                # the outcome is unknown. Sending another is the duplicate fill
                # ROUTER-TO exists to prevent; refuse until it is reconciled.
                logger.error(
                    "SmartRouter raised mid-route for %s %s (%s) — outcome UNKNOWN, no order placed. "
                    "Reconcile before retrying.",
                    side,
                    symbol,
                    _sr_exc,
                )
                self._smart_router = None
                return

            if not _used_smart_router:
                # F0-04G: the router's authorization check runs only on its routed
                # path, after its early no_brokers_available return, so a direct
                # order skipped it. Run the same check here; a refusal or an
                # unavailable check sends nothing, in any mode.
                try:
                    from invariants import enforcement as _enforcement

                    _auth = _enforcement.enforce_order_authorization(sr_request, consume=True)
                except Exception as _auth_exc:  # an unavailable control is not permission
                    logger.error(
                        "Direct order for %s refused: authorization check raised %s",
                        symbol,
                        type(_auth_exc).__name__,
                    )
                    return
                # The invariant facade deliberately permits monitor/off mode and
                # can report a checker error as allowed. Neither is an approval
                # for a direct live broker send. Require a clean enforce verdict.
                if (
                    _auth.allowed is not True
                    or _auth.mode != _enforcement.MODE_ENFORCE
                    or _auth.reason != "ok"
                    or _auth.violations
                ):
                    logger.critical("Direct order for %s BLOCKED: %s (mode=%s)", symbol, _auth.reason, _auth.mode)
                    return
                # Standing limits (owner decision 2026-12-13): with live-order approvals
                # on, a direct live order must fit the limits in force for this engine,
                # or nothing is sent. The routed path is checked by the SmartRouter.
                from core.live_order_gate import engine_order_refusal

                _limit_refusal = await engine_order_refusal(
                    source="root_engine",
                    brokers=broker,
                    symbol=symbol,
                    side=side,
                    quantity=quantity,
                    risk_manager=risk_manager,
                )
                if _limit_refusal is not None:
                    return
                _order_coro = broker.place_order(**order_kwargs)
                result = await _order_coro if _inspect.isawaitable(_order_coro) else _order_coro

            # Broker acceptance and transport errors are not fills. A missing
            # response may mean the order is still in flight; never invent a
            # fill or open a position from the requested price/quantity.
            if result is None:
                logger.error("Broker returned no order result for %s — reconcile before retry", symbol)
                return
            if isinstance(result, dict):
                result_status = str(result.get("status", "")).lower()
                raw_price = result.get("fill_price")
                # The EXECUTED size, never the requested one. SmartRouter
                # verifies and returns it as ``quantity``; adapters use
                # ``filled_quantity``. A fill that states neither is not booked.
                raw_quantity = result.get("filled_quantity")
                if raw_quantity is None:
                    raw_quantity = result.get("quantity")
            else:
                status = getattr(result, "status", None)
                result_status = str(getattr(status, "value", status)).lower()
                raw_price = getattr(result, "average_price", None)
                raw_quantity = getattr(result, "filled_quantity", None)
            if result_status not in ("filled", "partial") or raw_price is None or raw_quantity is None:
                logger.warning(
                    "Broker result not a confirmed fill for %s (%s) — reconcile before retry",
                    symbol,
                    result_status,
                )
                return
            import math

            fill_price = float(raw_price)
            filled_quantity = float(raw_quantity)
            if (
                not math.isfinite(fill_price)
                or not math.isfinite(filled_quantity)
                or fill_price <= 0
                or filled_quantity <= 0
                or filled_quantity > float(quantity)
            ):
                logger.error("Broker returned invalid fill details for %s — reconcile before retry", symbol)
                return

            trade_logger.log_fill(
                symbol=symbol,
                side=side,
                lots=filled_quantity,
                requested_price=exec_price,
                fill_price=fill_price,
                broker=self.broker_name,
                notes=getattr(decision, "reason", "brain"),
            )
            logger.info(
                "Order placed (fallback): %s %s %s %.4f @ %.5f  sl=%.5f tp=%.5f",
                order_type,
                side,
                symbol,
                filled_quantity,
                fill_price,
                stop_loss_price or 0.0,
                take_profit_price or 0.0,
            )
            risk_manager.notify_position_opened(symbol)

            # Register with PositionTracker even on fallback path
            if self._position_tracker is not None:
                from execution.position_tracker import Position
                import uuid as _uuid

                pos = Position(
                    id=str(_uuid.uuid4())[:16],
                    symbol=symbol,
                    side="long" if side == "BUY" else "short",
                    quantity=filled_quantity,
                    entry_price=fill_price,
                    current_price=fill_price,
                    stop_loss=stop_loss_price,
                    take_profit=take_profit_price,
                )
                await self._position_tracker.add_position(pos)

            # Online learner feedback
            try:
                from core.signal_engine import notify_fill as _notify_fill

                _notify_fill(
                    pd.DataFrame(
                        [
                            {
                                "symbol": symbol,
                                "direction": side,
                                "fill_price": fill_price,
                                "confidence": getattr(decision, "confidence", 0.0),
                                "source": "hopefx_engine",
                            }
                        ]
                    ),
                    label=1,
                    primary_prob=getattr(decision, "confidence", None),
                )
            except Exception as _ol_exc:
                logger.debug("notify_fill skipped: %s", _ol_exc)

        except Exception as exc:
            logger.error("Order execution failed: %s", exc)

    @staticmethod
    def _acct_field(info: object, name: str, default: Any = 0.0) -> Any:
        """Read *name* off an AccountInfo or a plain dict connector response."""
        getter = getattr(info, "get", None)
        if callable(getter):
            try:
                value = getter(name, default)
                if value is not None:
                    return value
            except Exception as exc:
                logger.debug("_acct_field: .get(%s) failed (%s) — trying attribute", name, exc)
        value = getattr(info, name, default)
        return default if value is None else value

    async def _update_equity(self) -> None:
        broker = self._broker
        risk_manager = self._risk_manager
        trade_logger = self._trade_logger
        if broker is None or risk_manager is None or trade_logger is None:
            logger.warning("Equity update unavailable — broker, risk manager, or trade logger is missing")
            return
        try:
            equity = balance = 0.0
            open_pos = 0
            # `get_account_info` is `async def` on every broker. This used to
            # call it without awaiting, so `info` was a coroutine and
            # `info.get(...)` raised AttributeError — swallowed by the handler
            # below and logged once per cycle at WARNING. Equity therefore never
            # reached the risk manager, and since RiskManager.update_equity() is
            # what recomputes drawdown and auto-halts on a breach, the drawdown
            # circuit breaker could not trip however much the account lost.
            # Three sibling calls in this file were already guarded; this one
            # was not. See docs/HARDENING_BACKLOG.md S12-04b.
            from execution.broker_call import call_broker

            info = None
            if hasattr(broker, "get_account_info"):
                info = await call_broker(broker.get_account_info)
            elif hasattr(broker, "get_account"):
                info = await call_broker(broker.get_account)

            if info is not None:
                equity = float(self._acct_field(info, "equity", 0.0))
                balance = float(self._acct_field(info, "balance", equity))
                # AccountInfo calls it positions_count; dict connectors call it
                # open_positions. AccountInfo.get() is getattr-based, so asking
                # for the wrong name silently returns the default.
                open_pos = int(
                    self._acct_field(info, "open_positions", None) or self._acct_field(info, "positions_count", 0) or 0
                )
            if equity > 0:
                risk_manager.update_equity(equity)
                trade_logger.log_equity(
                    equity=equity,
                    balance=balance,
                    open_positions=open_pos,
                )
        except Exception as exc:
            logger.warning("Equity update failed: %s", exc)

    # ── status / snapshot helpers ─────────────────────────────────────────────

    def _brain_stats(self) -> dict:
        """The brain's stats mapping, or {} when the brain does not expose one.

        startup_factories injects the canonical brain.brain.HOPEFXBrain, which
        has no `stats`; the per-bar helper (brain.hopefx_brain) does. Status and
        stop must not raise on either.
        """
        brain = self._brain
        if brain is None:
            return {}
        value = getattr(brain, "stats", None)
        if callable(value):
            value = value()
        return dict(value) if isinstance(value, dict) else {}

    def _brain_counter(self, name: str) -> int | None:
        """One named count from the brain's stats, or None when it is absent.

        None means "this brain does not measure that" — it must never be
        coerced to 0, because a zero asserts a measurement that did not
        happen. A boolean is not a count: reporting `True` as 1 would be an
        invented number in a log operators read as trade volume.
        """
        value = self._brain_stats().get(name)
        if isinstance(value, bool) or not isinstance(value, int):
            return None
        return value

    def _brain_recent_decisions(self, n: int) -> list:
        brain = self._brain
        if brain is None:
            return []
        reader = getattr(brain, "recent_decisions", None)
        if callable(reader):
            return list(reader(n) or [])
        # The other HOPEFXBrain keeps only a decision history. The status
        # snapshot still reports its last decision — an absent reader is an
        # absent API, not an absent record.
        history = getattr(brain, "decision_history", None)
        if isinstance(history, list):
            return list(history[-n:])
        return []

    def _get_status(self) -> dict:
        tl_stats: dict[str, Any] = self._trade_logger.stats if self._trade_logger else {}
        brain_stats = self._brain_stats()
        last_decision = (self._brain_recent_decisions(1) or [{}])[0]
        return {
            "equity": tl_stats.get("equity", 0),
            "balance": tl_stats.get("balance", 0),
            "daily_pnl": tl_stats.get("daily_pnl", 0),
            "open_positions": tl_stats.get("open_positions", 0),
            "drawdown_pct": tl_stats.get("drawdown_pct", 0),
            "broker": self.broker_name,
            "mode": self.trading_mode,
            "last_signal": {
                "direction": last_decision.get("action", "hold"),
                "confidence": last_decision.get("confidence", 0),
            }
            if last_decision
            else None,
            "risk_alerts": [],
            # Absent when the brain does not measure a rate — 0 would read as
            # "measured, no signals", which is a different operational state.
            "brain_signal_rate": brain_stats.get("signal_rate"),
        }

    def _get_equity_for_snapshot(self) -> dict:
        tl = self._trade_logger
        if tl:
            s = tl.stats
            return {
                "equity": s.get("equity", 0),
                "balance": s.get("balance", 0),
                "daily_pnl": s.get("daily_pnl", 0),
                "open_positions": s.get("open_positions", 0),
            }
        return {}

    # ── shutdown ──────────────────────────────────────────────────────────────

    async def stop(self) -> None:
        self._running = False
        if self._heartbeat:
            self._heartbeat.stop()
        # Stop NuclearStreamer gracefully.
        if self._streamer:
            try:
                await self._streamer.stop()
            except Exception as _exc:
                logger.debug("NuclearStreamer stop error: %s", _exc)
        # Close OANDA execution broker session if open.
        if self._broker and hasattr(self._broker, "__aexit__"):
            try:
                await self._broker.__aexit__(None, None, None)
            except Exception as _exc:
                logger.debug("Broker close error: %s", _exc)
        # Stop data layer orchestrator last — all components that consume it
        # must be stopped first so no in-flight tick callbacks fire after stop.
        if self._dl_orchestrator:
            try:
                await self._dl_orchestrator.stop()
                logger.info("Data layer orchestrator stopped")
            except Exception as _exc:
                logger.debug("Data layer orchestrator stop error: %s", _exc)
        signal_count = self._brain_counter("signal_count")
        if signal_count is None:
            logger.info(
                "HOPEFX Engine stopped — bars=%d signals=not measured (the injected brain exposes no counters)",
                self._bar_count,
            )
        else:
            logger.info("HOPEFX Engine stopped — bars=%d signals=%d", self._bar_count, signal_count)


# ── main ──────────────────────────────────────────────────────────────────────


async def _main() -> None:
    engine = HopeFXEngine()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, lambda: asyncio.create_task(engine.stop()))
    try:
        await engine.start()
    except (KeyboardInterrupt, asyncio.CancelledError):
        await engine.stop()
    except SystemExit:
        raise
    except Exception as exc:
        logger.critical("Engine fatal error: %s", exc, exc_info=True)
        await engine.stop()
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(_main())
