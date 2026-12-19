# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Paper Trading Broker

Simulated broker for testing strategies without real money.
"""

import asyncio
import inspect
import logging
import math
import os
import random
import threading
import time
import uuid
from functools import wraps
from types import SimpleNamespace
from collections import deque
from datetime import datetime, timezone
from typing import Any

from .base import (
    AccountInfo,
    BrokerConnector,
    Order,
    OrderSide,
    OrderStatus,
    OrderType,
    Position,
)
from redis_url import redis_url_with_password

UTC = timezone.utc

logger = logging.getLogger(__name__)


def _consistent_account(method):
    """Route direct synchronous paper operations through the shared account."""

    @wraps(method)
    def guarded(self, *args, **kwargs):
        if getattr(self, "_persistence_failed", False):
            raise RuntimeError("Paper account persistence is unavailable; refusing operation")
        if (self._redis_state is not None or self._api_workers() > 1) and not getattr(
            self._consistency_depth, "value", 0
        ):
            return self.invoke_consistent(method.__name__, *args, **kwargs)
        return method(self, *args, **kwargs)

    return guarded


def _normalise_symbol(symbol: object) -> str:
    """`XAU/USD`, `XAU_USD` and `xauusd` are one symbol."""
    return str(symbol or "").replace("/", "").replace("_", "").upper()


def _quote_age_seconds(tick: object) -> float | None:
    """Seconds since *tick*'s own timestamp, or None when it does not carry one.

    None is "unmeasurable", never 0: a quote with no timestamp must not be
    treated as though it were taken this instant.
    """
    stamp = getattr(tick, "timestamp", None)
    if isinstance(stamp, datetime):
        stamp = stamp.timestamp()
    if stamp is None or isinstance(stamp, bool):
        return None
    try:
        stamp = float(stamp)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(stamp):
        return None
    return time.time() - stamp


def raise_on_stale_enabled() -> bool:
    """Whether a stale or seeded price must refuse the fill. One reader, one default.

    **Default: True — refuse.** This used to be read in two places with two
    different defaults: here (`"false"`, warn-and-fill) and in
    `core/account_registry.py` (`"true"`, refuse). Which behaviour an order got
    therefore depended on which constructor built the broker, not on the
    environment: the process-wide broker from `brokers/factory.py` /
    `brokers/manager.py` / `core/startup_factories.py` filled at the seeded
    constant in `market_prices` while the same order through the per-user
    registry was refused with `StalePriceError`. The class docstring below
    documented the *other* default, so the code and its own documentation
    disagreed as well (audit F-132).

    Fail closed is the only direction that is defensible for a number that is
    about to become a fill price: a paper fill at a fixed seed produces P&L that
    no feed ever supported, and nothing downstream can tell it apart from a real
    one afterwards.

    ``PAPER_RAISE_ON_STALE=false`` is the explicit, opt-in offline/demo mode:
    static-price demos only, whose results cannot validate performance.
    """
    raw = os.getenv("PAPER_RAISE_ON_STALE")
    if raw is None:
        return True
    # Only an explicit opt-out turns the guard off. An empty string, a typo or a
    # value this reader does not recognise is not an opt-out, and treating it as
    # one would let a misconfigured deployment fill at a seeded price silently.
    return raw.strip().lower() not in {"0", "false", "no", "off"}


class StalePriceError(RuntimeError):
    """Raised when the paper broker has no current price to fill at.

    In live-adjacent paper trading (e.g. shadow mode alongside a live account)
    filling orders at a stale price produces misleading P&L, so a stale or
    seeded price blocks the fill by default.

    ``PAPER_RAISE_ON_STALE=false`` restores the legacy warn-and-fill behaviour
    for offline demo / backtesting scenarios. Feed the broker a real price with
    ``update_market_price()`` or ``set_price_feed()`` to fill without it.
    """


class ContractSpecMissing(StalePriceError):
    """An order refused: the contract spec has no row for the instrument.

    Raised before any fee, fill or state change. Without a row there is no lot,
    commission or margin basis, so nothing is assumed (Codex P2, PR #434: with
    ``commission_per_lot=0`` the spec was never read and XPTUSD filled). A
    ``StalePriceError`` so callers treat it as a designed, not-executed refusal.
    """


class MarginUnmeasured(StalePriceError):
    """An order that would add risk, refused while a held position's margin is unmeasured.

    A position the contract spec cannot price (no row, or a cross with no live
    USD rate) leaves free margin unknown. Only ``ExecutionEngine`` read the
    resulting ``margin_available = 0.0``; REST, mobile and the paper router
    filled new positions regardless (independent review of #439). Raised in
    ``place_order`` -- the one place every paper venue order passes -- before
    any fee or fill. Reduces and closes are not refused.
    """


class ConversionRateUnavailable(StalePriceError):
    """A cross-pair order refused: no live quote->USD rate (owner decision 2026-12-07).

    Raised before any fee, fill or state change, so the order was not executed.
    A ``StalePriceError`` so every caller that already treats a missing price as
    a designed, not-executed refusal does the same here.
    """


# ── Per-symbol spread table (bid-ask half-spread in price units) ──────────────
# Sources: typical retail broker spreads during liquid hours.
# Used as the base spread; actual slippage adds a random component on top.
_DEFAULT_SPREADS: dict[str, float] = {
    "XAUUSD": 0.30,  # Gold: ~$0.30 half-spread
    "XAGUSD": 0.02,
    "XPTUSD": 0.50,
    "EURUSD": 0.00010,  # 1 pip
    "GBPUSD": 0.00012,
    "USDJPY": 0.012,
    "USDCHF": 0.00012,
    "AUDUSD": 0.00012,
    "USDCAD": 0.00015,
    "NZDUSD": 0.00015,
    "EURGBP": 0.00012,
    "EURJPY": 0.015,
    "GBPJPY": 0.020,
    "BTC/USD": 5.0,
    "ETH/USD": 0.50,
    "SOL/USD": 0.05,
    "XRP/USD": 0.0005,
    "SPY": 0.01,
    "QQQ": 0.01,
    "AAPL": 0.01,
    "MSFT": 0.01,
    "TSLA": 0.02,
    "NVDA": 0.02,
    "US30": 2.0,
    "US500": 0.25,
    "NAS100": 1.0,
}
_FALLBACK_SPREAD_PCT = float(os.getenv("PAPER_FALLBACK_SPREAD_PCT", "0.0002"))  # 2 bps


class SlippageModel:
    """
    Realistic fill-price model for paper trading.

    Three components are applied on every fill:
      1. Half-spread  — always paid (bid-ask crossing cost).
      2. Market impact — proportional to order size relative to a notional
                         ADV (average daily volume); larger orders move price more.
      3. Random noise  — Gaussian jitter representing intra-bar price uncertainty.

    All three are directional: buys pay more, sells receive less.

    Models
    ------
    "gaussian"  — Gaussian noise (default, calibrated to retail FX/metals).
    "fixed"     — Fixed fractional slippage (PAPER_FIXED_SLIPPAGE_PCT env).
    "zero"      — No slippage (useful for unit tests only).

    Environment overrides
    ---------------------
    PAPER_SLIPPAGE_MODEL        — "gaussian" | "fixed" | "zero"
    PAPER_FIXED_SLIPPAGE_PCT    — fractional slippage for "fixed" model (default 0.0005)
    PAPER_IMPACT_FACTOR         — market-impact coefficient (default 0.1)
    PAPER_NOISE_SIGMA_PCT       — Gaussian noise std as fraction of price (default 0.0001)
    """

    def __init__(self, model: str = "gaussian", seed: int | None = None) -> None:
        self._model = os.getenv("PAPER_SLIPPAGE_MODEL", model).lower()
        self._fixed_pct = float(os.getenv("PAPER_FIXED_SLIPPAGE_PCT", "0.0005"))
        self._impact_factor = float(os.getenv("PAPER_IMPACT_FACTOR", "0.1"))
        self._noise_sigma_pct = float(os.getenv("PAPER_NOISE_SIGMA_PCT", "0.0001"))
        # Instance-level spread overrides (symbol → half-spread).
        # Populated via set_spread() to avoid mutating the module-level table.
        self._spread_overrides: dict[str, float] = {}
        # seed=None → random (appropriate for live paper trading).
        # Pass an integer seed for deterministic replay or test scenarios.
        self._rng = random.Random(seed)  # nosec B311 - paper trading simulation

    def fill_price(
        self,
        symbol: str,
        mid_price: float,
        side: "OrderSide",
        quantity: float,
        notional_adv: float = 1_000_000.0,
    ) -> float:
        """
        Return the simulated fill price for a market order.

        Parameters
        ----------
        symbol       : Instrument symbol (used for spread lookup).
        mid_price    : Current mid-market price.
        side         : OrderSide.BUY or OrderSide.SELL.
        quantity     : Order size in base units.
        notional_adv : Assumed average daily volume in base units (for impact).

        Returns
        -------
        Simulated fill price (always > 0).
        """
        if mid_price <= 0:
            return mid_price

        if self._model == "zero":
            return mid_price

        # Direction: +1 for buys (price goes up), -1 for sells (price goes down)
        direction = 1.0 if str(side).upper() in ("BUY", "ORDERSIDE.BUY", "LONG") else -1.0

        if self._model == "fixed":
            slippage = mid_price * self._fixed_pct * direction
            fill = mid_price + slippage
            logger.debug(
                "SlippageModel[fixed] %s %s qty=%.4f mid=%.5f fill=%.5f slip=%.5f",
                side,
                symbol,
                quantity,
                mid_price,
                fill,
                slippage,
            )
            return max(fill, 1e-8)

        # ── Gaussian model ────────────────────────────────────────────────────
        # 1. Half-spread (always paid): instance overrides take priority.
        half_spread = self._spread_overrides.get(symbol, _DEFAULT_SPREADS.get(symbol, mid_price * _FALLBACK_SPREAD_PCT))
        spread_cost = half_spread * direction

        # 2. Market impact: sqrt-law approximation
        #    impact = factor * mid * sqrt(qty / adv)
        impact = self._impact_factor * mid_price * math.sqrt(max(quantity, 0.0) / max(notional_adv, 1.0)) * direction

        # 3. Gaussian noise
        noise = self._rng.gauss(0.0, mid_price * self._noise_sigma_pct)

        slippage = spread_cost + impact + noise
        fill = mid_price + slippage

        logger.debug(
            "SlippageModel[gaussian] %s %s qty=%.4f mid=%.5f spread=%.5f impact=%.5f noise=%.5f fill=%.5f",
            side,
            symbol,
            quantity,
            mid_price,
            spread_cost,
            impact,
            noise,
            fill,
        )
        return max(fill, 1e-8)


# A datetime stamp holds microseconds, so a restored quote can differ from its exact
# float stamp by at most half a microsecond. Anything under 1 µs is the same tick.
_STAMP_MATCH_TOLERANCE = 1e-6


def _stamps_match(a: float | None, b: float | None) -> bool:
    return a is not None and b is not None and abs(a - b) <= _STAMP_MATCH_TOLERANCE


def _open_order_key(pos_dict) -> datetime:
    """Sort key putting persisted position dicts back in the order they opened.

    A missing or unreadable ``timestamp`` sorts first rather than raising here;
    the restore below judges the record itself.
    """
    raw = pos_dict.get("timestamp") if isinstance(pos_dict, dict) else None
    try:
        value = datetime.fromisoformat(raw) if isinstance(raw, str) and raw else None
    except ValueError:
        value = None
    if value is None:
        return datetime.min.replace(tzinfo=timezone.utc)
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _close_order_key(record) -> tuple[datetime, datetime]:
    """Sort key putting closed-trade records back in the order they closed.

    A naive timestamp (a record written before every stamp carried a zone) is
    read as UTC, so a mixed history sorts instead of raising.
    """

    def _aware(value) -> datetime:
        if not isinstance(value, datetime):
            return datetime.min.replace(tzinfo=timezone.utc)
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)

    return (_aware(getattr(record, "exit_time", None)), _aware(getattr(record, "entry_time", None)))


def _tick_stamp_seconds(tick) -> float | None:
    """A tick's timestamp as epoch seconds, whether stored as float or datetime."""
    stamp = getattr(tick, "timestamp", None)
    if isinstance(stamp, datetime):
        stamp = stamp.timestamp()
    if isinstance(stamp, bool) or not isinstance(stamp, (int, float)):
        return None
    return float(stamp)


class PaperTradingBroker(BrokerConnector):
    """
    Paper trading broker for testing.

    Simulates order execution and position management
    without connecting to real exchanges.
    """

    #: Every Redis namespace created during a test run carries this prefix, so a
    #: run's keys can be swept as a group instead of accumulating for ever.
    TEST_NAMESPACE_PREFIX = "pytest:"

    #: One token per process. Assigned lazily so importing this module outside a
    #: test run costs nothing.
    _TEST_RUN_TOKEN: str | None = None

    @staticmethod
    def _in_test_mode() -> bool:
        """True when this process is a test run.

        ``PYTEST_CURRENT_TEST`` is set by pytest for the duration of each test,
        and ``APP_ENV=test`` is what the integration modules set at import. Both
        are checked because a broker can be constructed at collection time,
        before the first test has started.
        """
        return bool(os.getenv("PYTEST_CURRENT_TEST")) or os.getenv("APP_ENV", "").lower() == "test"

    @classmethod
    def _test_run_token(cls) -> str:
        """The token scoping Redis keys for the current test.

        Rotated per test by ``tests/conftest.py``, not merely per process. A
        per-process token would keep two tests in the same run on one namespace:
        dropping the in-memory registry between tests does not help, because the
        next broker simply reloads the same keys from Redis. Stability *within*
        a test is what matters — two resolves of the same user must reach the
        same account.
        """
        if cls._TEST_RUN_TOKEN is None:
            cls._TEST_RUN_TOKEN = uuid.uuid4().hex[:12]
        return cls._TEST_RUN_TOKEN

    @classmethod
    def _new_test_run_token(cls) -> str:
        """Start a fresh namespace scope. Called between tests."""
        cls._TEST_RUN_TOKEN = uuid.uuid4().hex[:12]
        return cls._TEST_RUN_TOKEN

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        session_factory=None,
        user_id: str = "paper",
        initial_balance: float | None = None,
        commission_per_lot: float | None = None,
        slippage_model: str = "gaussian",
        seed: int | None = None,
        namespace: str | None = None,
    ):
        """
        Initialize paper trading broker.

        Accepts either a config dict or keyword arguments directly.

        Parameters
        ----------
        seed : int | None
            RNG seed for the slippage model.  None (default) uses a random
            seed — appropriate for live paper trading where realistic variance
            is desired.  Pass an integer for deterministic replay or tests.
        namespace : str | None
            Redis key namespace that scopes this broker's persisted state.

            When ``None`` (default), the effective namespace is determined
            automatically:

            * **Production** (``APP_ENV`` is not ``"test"``): derived from
              ``user_id`` (default ``"paper"``).  This is a stable, restart-safe
              value — Redis state (open positions, orders) survives process
              restarts automatically.
            * **Test / CI** (``APP_ENV=test``): a fresh UUID is generated per
              instance to prevent cross-test state pollution when multiple broker
              instances share the same Redis DB.

            Pass an explicit string to override this logic for both production
            and test environments::

                # Per-user production namespace (state persists across restarts)
                broker = PaperTradingBroker(user_id="user-42", namespace="user-42")

                # Explicit clean-slate instance regardless of APP_ENV
                import uuid
                broker = PaperTradingBroker(namespace=str(uuid.uuid4()))
        """
        if config is None:
            config = {}
        # Allow keyword args to override config dict
        if initial_balance is not None:
            config = dict(config)
            config["initial_balance"] = initial_balance
        if commission_per_lot is not None:
            config = dict(config)
            config["commission_per_lot"] = commission_per_lot
        super().__init__(config)

        self.initial_balance = config.get("initial_balance", 10000.0)
        self.balance = self.initial_balance
        self.equity = self.initial_balance
        self._session_factory = session_factory
        self._user_id = user_id
        self._slippage = SlippageModel(model=config.get("slippage_model", slippage_model), seed=seed)
        # Commission per standard lot (100 000 units).  Charged on open AND close.
        # Default 0.0 so existing callers that don't pass commission_per_lot are unaffected.
        self._commission_per_lot: float = float(config.get("commission_per_lot", 0.0))

        self.orders: dict[str, Order] = {}
        self.positions: dict[str, Position] = {}
        self._closed_trades: list[Any] = []
        # Pending closures remain until the engine acknowledges their trade IDs.
        # An account query may settle a bracket before the next engine tick.
        self._last_observed_closures: tuple[Any, ...] = ()
        # Actual slippage-adjusted fill price of the most recent close, keyed by
        # the reference passed to close_position (symbol and/or position id).
        # Consumed via get_last_close_fill_price() so callers book realised P&L
        # at the executed price rather than a stale mark.
        self._last_close_records: dict[str, dict] = {}
        self._last_close_fills: dict[str, float] = {}

        # ── Redis namespace ───────────────────────────────────────────────────
        # Resolve the Redis namespace used to scope this instance's keys.
        # Explicit value wins.  When None, derive a stable identifier from the
        # user so production state survives restarts.
        if namespace is not None:
            self._redis_namespace: str = namespace
        else:
            # Production default: derive from user_id ("paper" by default).
            # Stable across restarts so Redis persists open positions/orders.
            self._redis_namespace = user_id

        # Under a test run, scope whatever was resolved above to this process.
        #
        # This used to be an ``elif`` on the ``namespace is None`` branch, so an
        # explicit namespace opted out of test isolation entirely — and
        # ``core/account_registry.py`` always passes one
        # (``namespace=f"user:{user_id}"``), which is exactly the path the
        # isolation tests exercise. Two users therefore got two *permanent*
        # namespaces and every order they placed accumulated in the shared Redis
        # for ever.
        #
        # The damage was not theoretical. ``test_trading_endpoints_are_isolated``
        # failed with "alice's order is visible in bob's positions". It was not
        # alice's order: it was bob's own position, 13 lots accumulated across
        # earlier runs of the same test and reloaded from
        # ``hopefx:user:bob:positions:XAUUSD``. The registry and the endpoints
        # were both correct.
        #
        # Prefixing rather than replacing keeps per-user namespaces distinct
        # *within* a run, so the isolation tests still do real work, while
        # guaranteeing nothing survives *between* runs. The shared prefix also
        # makes a run's keys sweepable as a group — 424 orphaned key sets had
        # accumulated from the old auto-isolating UUID branch, which prevented
        # sharing but cleaned up nothing.
        if self._in_test_mode():
            self._redis_namespace = f"{self.TEST_NAMESPACE_PREFIX}{self._test_run_token()}:{self._redis_namespace}"

        # ── Redis state persistence ───────────────────────────────────────────
        # Orders and positions are persisted to Redis so they survive process
        # restarts.  Without this, a restart (deploy, crash, OOM) silently
        # loses all open paper positions, making P&L tracking unreliable.
        self._redis_state: Any | None = None
        # Two non-persistent brokers with the same user/namespace hold different
        # ledgers. A per-instance nonce scopes experimental authorizations to
        # this particular in-memory account, not to those labels alone.
        self._local_authorization_scope = uuid.uuid4().hex
        self._suspend_redis_writes = False
        self._persistence_failed = False
        self._consistency_depth = threading.local()
        self._init_redis_state()

        # Equity history: deque of (unix_timestamp, equity_value) tuples.
        # Bounded at 10 000 points (~2.7 hours at 1-second resolution or
        # ~7 months at 30-minute snapshots).  Seeded with the initial balance
        # so the equity curve always has at least one data point.
        self._equity_history: deque = deque(maxlen=10_000)
        self._equity_history.append((time.time(), self.initial_balance))

        # Tracks when each symbol's price was last updated by a LIVE feed.
        # Symbols absent from this dict are using hardcoded fallback prices.
        self._price_timestamps: dict[str, float] = {}
        # Symbols whose market_prices entry came from a feed rather than the
        # seed table below. See has_live_price().
        self._fed_symbols: set[str] = set()
        self._price_stale_secs = float(os.getenv("PAPER_PRICE_STALE_SECONDS", "120"))
        # When True, raise StalePriceError instead of filling at a stale/fallback price.
        # Reads `raise_on_stale_enabled()` — the same reader and the same
        # fail-closed default the per-user registry uses (F-132).
        self._raise_on_stale: bool = raise_on_stale_enabled()

        # Optional price feed / engine — set via set_price_feed().
        # Queried in place_order() to refresh prices before filling.
        self._price_feed: Any | None = None
        self._latest_ticks: dict[str, Any] = {}

        # Simulated market prices - Multi-asset support
        # Last updated: 2025-Q2. These are fallback prices used only when
        # no live feed is available. Update periodically or wire a live feed.
        self.market_prices = {
            # Precious Metals — both compact (MT4/MT5) and underscore (OANDA) formats
            "XAUUSD": 3300.0,  # Gold (~May 2026)
            "XAU_USD": 3300.0,  # Gold — OANDA format
            "XAGUSD": 33.50,  # Silver
            "XAG_USD": 33.50,  # Silver — OANDA format
            "XPTUSD": 980.0,  # Platinum
            "XPT_USD": 980.0,  # Platinum — OANDA format
            # Major Forex Pairs — compact and underscore formats
            "EURUSD": 1.0820,
            "EUR_USD": 1.0820,
            "GBPUSD": 1.2940,
            "GBP_USD": 1.2940,
            "USDJPY": 149.50,
            "USD_JPY": 149.50,
            "USDCHF": 0.8820,
            "USD_CHF": 0.8820,
            "AUDUSD": 0.6290,
            "AUD_USD": 0.6290,
            "USDCAD": 1.3850,
            "USD_CAD": 1.3850,
            "NZDUSD": 0.5720,
            "NZD_USD": 0.5720,
            # Cross Pairs
            "EURGBP": 0.8360,
            "EUR_GBP": 0.8360,
            "EURJPY": 161.80,
            "EUR_JPY": 161.80,
            "GBPJPY": 193.60,
            "GBP_JPY": 193.60,
            # Crypto
            "BTC/USD": 85000.0,
            "BTCUSD": 85000.0,
            "ETH/USD": 1900.0,
            "ETHUSD": 1900.0,
            "SOL/USD": 130.0,
            "XRP/USD": 2.10,
            # US Stocks/ETFs (for reference)
            "SPY": 555.0,
            "QQQ": 470.0,
            "AAPL": 210.0,
            "MSFT": 390.0,
            "TSLA": 250.0,
            "NVDA": 880.0,
            # Indices
            "US30": 41500.0,  # Dow Jones
            "US500": 5600.0,  # S&P 500
            "NAS100": 19500.0,  # Nasdaq 100
        }
        # Reference seeds are not market observations. Keep their original
        # values/time separate so display APIs cannot re-stamp them as live.
        self._paper_reference_prices = {
            _normalise_symbol(symbol): price for symbol, price in self.market_prices.items()
        }
        self._paper_reference_at = time.time()

    async def __aenter__(self):
        if not await self.connect():
            raise ConnectionError("paper broker connection refused: account restore incomplete")
        return self

    async def __aexit__(self, *args):
        await self.disconnect()

    def _init_redis_state(self) -> None:
        """Initialise Redis state persistence (best-effort, non-fatal on failure)."""
        try:
            import os as _os

            import redis as _redis_lib

            from execution.redis_state import RedisStateStore

            redis_url = _os.getenv("REDIS_URL", "").strip()
            # Track whether the operator explicitly configured Redis so we can
            # choose the right log level on failure.
            _explicitly_configured = bool(redis_url)

            if not redis_url:
                # No REDIS_URL set — use the dev default but don't warn;
                # Redis being absent in dev is expected and non-actionable.
                redis_url = "redis://localhost:6379/0"

            password = _os.getenv("REDIS_PASSWORD", "") or None

            # Inject REDIS_PASSWORD when not already embedded in the URL.
            # Shared helper: the inline version raised ValueError on an empty or
            # schemeless REDIS_URL instead of degrading.
            from cache.redis_client import inject_redis_password

            redis_url = inject_redis_password(redis_url, password)

            r = _redis_lib.from_url(  # type: ignore[attr-defined]
                redis_url_with_password(redis_url),
                decode_responses=False,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            r.ping()
            self._redis_state = RedisStateStore(r, namespace=self._redis_namespace, state_ttl=None)
            logger.info(
                "PaperTradingBroker: Redis state persistence connected (namespace=%s)",
                self._redis_namespace,
            )
        except Exception as exc:
            self._redis_state = None
            import os as _os

            _explicitly_configured = bool(_os.getenv("REDIS_URL", "").strip())
            if _explicitly_configured:
                # REDIS_URL was set but Redis is unreachable — operator needs to know.
                logger.warning(
                    "PaperTradingBroker: Redis unavailable (%s) — position/order state will NOT "
                    "survive process restarts. Check REDIS_URL and ensure Redis is running.",
                    exc,
                )
            else:
                # No REDIS_URL configured — in-memory only mode, expected in dev.
                logger.info(
                    "PaperTradingBroker: Redis not configured — position/order state is "
                    "in-memory only and will not survive restarts. Set REDIS_URL to enable persistence."
                )

    def _api_workers(self) -> int:
        try:
            return max(1, int(os.getenv("API_WORKERS", "1")))
        except (TypeError, ValueError):
            return 1

    def _snapshot_payload(self) -> dict[str, Any]:
        orders = []
        for order in self.orders.values():
            orders.append(
                {
                    "id": order.id,
                    "symbol": order.symbol,
                    "side": order.side.value if hasattr(order.side, "value") else str(order.side),
                    "type": order.type.value if hasattr(order.type, "value") else str(order.type),
                    "quantity": order.quantity,
                    "price": order.price,
                    "status": order.status.value if hasattr(order.status, "value") else str(order.status),
                    "filled_price": order.average_price,
                    "filled_quantity": order.filled_quantity,
                    "stop_price": order.stop_price,
                    # The client's idempotency id must round-trip through the SNAPSHOT
                    # as well as through save_order. `invoke_consistent` suspends
                    # save_order and publishes the account snapshot instead, and the
                    # restore rebuilds every order from that snapshot — so a field
                    # missing here is a field missing after every restart.
                    "metadata": getattr(order, "metadata", None),
                    # Whether the caller's stop/take-profit was asked for and applied.
                    # Every invoke_consistent() rebuilds orders from this snapshot, so
                    # without these two fields an order sent with a stop read back as
                    # brackets_requested=False after the next account operation.
                    "brackets_requested": bool(getattr(order, "brackets_requested", False)),
                    "brackets_applied": bool(getattr(order, "brackets_applied", False)),
                    "timestamp": order.timestamp.isoformat() if getattr(order, "timestamp", None) else None,  # type: ignore[union-attr]
                }
            )
        positions = []
        for pos in self.positions.values():
            positions.append(
                {
                    "id": getattr(pos, "id", None) or pos.symbol,
                    "symbol": pos.symbol,
                    "side": pos.side.value if hasattr(pos.side, "value") else str(pos.side),
                    "quantity": pos.quantity,
                    "entry_price": pos.entry_price,
                    "current_price": pos.current_price,
                    "unrealized_pnl": pos.unrealized_pnl,
                    "realized_pnl": getattr(pos, "realized_pnl", 0.0),
                    "stop_loss": getattr(pos, "stop_loss", None),
                    "take_profit": getattr(pos, "take_profit", None),
                    "timestamp": pos.timestamp.isoformat() if getattr(pos, "timestamp", None) else None,  # type: ignore[union-attr]
                    "entry_commission": getattr(pos, "entry_commission", 0.0),
                    "entry_mid": getattr(pos, "entry_mid", None),
                    "model_version": getattr(pos, "model_version", None),
                    "model_realized_pnl": getattr(pos, "model_realized_pnl", 0.0),
                }
            )
        trades = []
        for record in self._closed_trades:
            payload = dict(vars(record))
            for key in ("entry_time", "exit_time"):
                value = payload.get(key)
                if hasattr(value, "isoformat"):
                    payload[key] = value.isoformat()  # type: ignore[union-attr]
            trades.append(payload)
        market_state = []
        for symbol, stamp in self._price_timestamps.items():
            if symbol not in self._fed_symbols:
                continue
            quote = {"symbol": symbol, "mid": self.market_prices[symbol], "timestamp": stamp}
            tick = self._latest_ticks.get(symbol)
            if tick is not None:
                tick_stamp = tick.timestamp
                tick_stamp = tick_stamp.timestamp() if isinstance(tick_stamp, datetime) else tick_stamp
                if _stamps_match(tick_stamp, stamp):
                    quote.update(bid=tick.bid, ask=tick.ask)
            market_state.append(quote)
        return {
            "balance": self.balance,
            "orders": orders,
            "positions": positions,
            "trades": trades,
            "equity_history": list(self._equity_history),
            "market_state": market_state,
        }

    def invoke_consistent(self, method_name: Any, *args, **kwargs):
        """Run one account operation against the latest shared Redis snapshot.

        A bound callable retains the method selected before the thread hop;
        string names remain supported for existing callers.
        """
        depth = int(getattr(self._consistency_depth, "value", 0) or 0)
        if isinstance(method_name, str):
            method = getattr(self, method_name)
        elif callable(method_name) and getattr(method_name, "__self__", None) is self:
            method = method_name
        else:
            raise ValueError("paper operation must be a method bound to this broker")
        if depth:
            result = method(*args, **kwargs)
            return asyncio.run(result) if inspect.isawaitable(result) else result  # type: ignore[arg-type]

        if self._redis_state is None:
            if self._api_workers() > 1:
                raise RuntimeError("Redis is required for coherent per-user paper accounts when API_WORKERS>1")
            result = method(*args, **kwargs)
            return asyncio.run(result) if inspect.isawaitable(result) else result  # type: ignore[arg-type]

        with self._redis_state.account_lock():
            self._restore_state_from_redis(log_restored=False)
            if getattr(self, "_account_restore_failed", False):
                raise RuntimeError("Paper account restore incomplete; refusing snapshot write")
            if getattr(self, "_history_restore_failed", False):
                raise RuntimeError("Paper history requires reconciliation before snapshot writes")
            prior_trade_count = len(self._closed_trades)
            prior_pending_closures = self._last_observed_closures
            self._consistency_depth.value = 1
            self._suspend_redis_writes = True
            try:
                result = method(*args, **kwargs)
                if inspect.isawaitable(result):
                    result = asyncio.run(result)  # type: ignore[arg-type]
                self._redis_state.save_account_snapshot(**self._snapshot_payload())
                # SQL is a projection of committed account history. Publishing
                # inside _persist_trade would leave phantom closes on rollback.
                committed_trades = tuple(self._closed_trades[prior_trade_count:])
                self._sync_model_outcomes()
            except Exception:
                self._suspend_redis_writes = False
                self._last_observed_closures = prior_pending_closures
                self._restore_state_from_redis(log_restored=False)
                raise
            finally:
                self._suspend_redis_writes = False
                self._consistency_depth.value = 0
        # The account lock protects only the snapshot transaction. A slow SQL
        # projection must not outlive its Redis lease or turn a committed order
        # into an apparent failure that callers may retry.
        try:
            self._reconcile_sql_history(committed_trades)
        except Exception as exc:
            logger.error("Paper SQL projection unavailable after account commit: %s", type(exc).__name__)
        return result

    async def connect(self) -> bool:
        """Connect to paper trading broker and restore persisted state."""
        self.connected = False
        if self._redis_state is None and self._api_workers() > 1:
            logger.error("Paper broker connection refused: Redis required for multiple API workers")
            return False
        if self._redis_state is not None:
            try:
                # Other workers must not commit a different snapshot midway
                # through this broker's initial balance/book/history restore.
                with self._redis_state.account_lock():
                    self._restore_state_from_redis()
                    restore_complete = not (self._account_restore_failed or self._history_restore_failed)
            except Exception as exc:
                logger.error("Paper broker connection refused: account restore unavailable: %s", type(exc).__name__)
                return False
            # SQL is a projection; keep its potentially slow replay outside
            # the short Redis lease, as with invoke_consistent().
            self._reconcile_sql_history()
            if not restore_complete:
                logger.error("Paper broker connection refused: account restore incomplete")
                return False
        self.connected = True
        logger.info("Connected to %s (Paper Trading)", self.name)
        logger.info("Initial balance: $%.2f", self.initial_balance)
        return True

    def _save_balance_to_redis(self) -> None:
        """Persist the cash balance after it moves.

        Called from the only two places that move it — commission and realised
        P&L on close. A fill has already happened by the time this side effect
        runs, so a Redis outage must not raise into the execution caller (there
        is no safe way to un-fill it). Mark the broker unhealthy instead; the
        account-operation guard then refuses subsequent operations until the
        account can be restored. Coherent snapshot commits still remain
        fail-closed in ``invoke_consistent``.
        """
        if self._redis_state is None or self._suspend_redis_writes:
            return
        try:
            self._redis_state.save_balance(self.balance)
        except Exception as exc:
            self._persistence_failed = True
            logger.error(
                "PaperTradingBroker: Redis save_balance failed; refusing subsequent paper operations: %s",
                exc,
            )

    def _restore_state_from_redis(self, *, log_restored: bool = True) -> None:
        """Reload balance, open orders and positions from Redis after a restart.

        The balance restore is new. Positions were already durable and the
        balance was not, so every restart replayed the open book against
        starting capital: every closed trade the account had ever made was
        silently erased and equity jumped to ``initial_balance``. Nothing
        logged an error — a fresh account is an ordinary thing to be — so the
        number looked plausible and the P&L history did not survive a deploy.

        A restored balance always wins over ``initial_balance``, and the
        restore is logged with both figures so the substitution is visible. To
        genuinely reset an account, delete its ``hopefx:<ns>:balance`` key or
        give the broker a new namespace.
        """
        self._history_restore_failed = False
        self._account_restore_failed = False
        try:
            persisted_balance = self._redis_state.load_balance()  # type: ignore[union-attr]
            # None means "never saved" — a new namespace, which correctly keeps
            # initial_balance. It is not the same as a balance of 0.0, which is
            # an account that has been wiped out and must restore as zero.
            if persisted_balance is not None:
                previous = self.balance
                self.balance = persisted_balance
                self.equity = persisted_balance
                if log_restored and abs(previous - persisted_balance) > 1e-9:
                    logger.info(
                        "PaperTradingBroker: restored balance $%.2f from Redis (initial was $%.2f)",
                        persisted_balance,
                        previous,
                    )
        except Exception as exc:
            self._account_restore_failed = True
            logger.warning("PaperTradingBroker: balance restore from Redis failed: %s", exc)

        try:
            state = self._redis_state.load_state_on_boot()  # type: ignore[union-attr]
            self._restore_market_state(state.get("market_state", []))
            self.orders.clear()
            self.positions.clear()
            for raw in state.get("orders", []):
                self.orders[raw["id"]] = Order(
                    id=raw["id"],
                    symbol=raw["symbol"],
                    side=OrderSide(raw["side"]),
                    type=OrderType(raw["type"]),
                    quantity=float(raw["quantity"]),
                    price=raw.get("price"),
                    stop_price=raw.get("stop_price"),
                    status=OrderStatus(raw["status"]),
                    average_price=raw.get("filled_price"),
                    filled_quantity=float(raw.get("filled_quantity", 0)),
                    timestamp=(datetime.fromisoformat(raw["timestamp"]) if raw.get("timestamp") else datetime.now(UTC)),
                    metadata=raw.get("metadata"),
                    # A record written before these fields existed restores as
                    # "not recorded" (the dataclass default), never as protected.
                    brackets_requested=raw.get("brackets_requested") is True,
                    brackets_applied=raw.get("brackets_applied") is True,
                )
            load_history = getattr(self._redis_state, "load_paper_trades", None)
            if load_history is not None:
                self._closed_trades = []
                try:
                    for raw in load_history():
                        try:
                            restored = dict(raw)
                            if not isinstance(restored.get("trade_id"), str) or not restored["trade_id"].strip():
                                raise ValueError("Missing settlement identity")
                            restored["entry_time"] = datetime.fromisoformat(restored["entry_time"])
                            restored["exit_time"] = datetime.fromisoformat(restored["exit_time"])
                            self._closed_trades.append(SimpleNamespace(**restored))
                        except (KeyError, TypeError, ValueError):
                            self._history_restore_failed = True
                            logger.error("Paper history record refused: invalid identity/timestamps")
                except Exception as exc:
                    self._history_restore_failed = True
                    self._account_restore_failed = True
                    logger.error("Paper history restore unavailable: %s", type(exc).__name__)
                # The history is a Redis HASH, and a hash returns its values in no
                # defined order (a real Redis switches to an unordered encoding once
                # the JSON values pass 64 bytes, which every trade record does). In
                # memory the list is in close order, so restore it in close order:
                # without this a restore reshuffled the book's history.
                self._closed_trades.sort(key=_close_order_key)
            load_equity = getattr(self._redis_state, "load_equity_history", None)
            if load_equity is not None:
                try:
                    restored_equity = list(load_equity())
                    if restored_equity:
                        self._equity_history.clear()
                        self._equity_history.extend(restored_equity[-10000:])
                except Exception as exc:
                    self._account_restore_failed = True
                    logger.error("Paper equity history restore unavailable: %s", type(exc).__name__)

            restored_positions = 0
            # The open book is indexed by a Redis SET, which returns its members
            # in no defined order, and `close_all_positions` closes in the book's
            # order. In memory the book is in the order positions opened, so
            # restore it in that order.
            for pos_dict in sorted(state.get("positions", []), key=_open_order_key):
                sym = pos_dict.get("symbol")
                measurements = {
                    "entry_price": pos_dict.get("entry_price"),
                    "quantity": pos_dict.get("quantity"),
                    "current_price": pos_dict.get("current_price", 0),
                    "unrealized_pnl": pos_dict.get("unrealized_pnl", 0),
                    "realized_pnl": pos_dict.get("realized_pnl", 0),
                    "entry_commission": pos_dict.get("entry_commission", 0),
                    "model_realized_pnl": pos_dict.get("model_realized_pnl", 0),
                }
                if measurements["unrealized_pnl"] is None:
                    # An unknown mark (a cross with no live USD rate): recomputed
                    # on every read, so it is restored as unknown, not refused.
                    measurements.pop("unrealized_pnl")
                if any(
                    isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
                    for value in measurements.values()
                ):
                    self._account_restore_failed = True
                    logger.warning("PaperTradingBroker: invalid persisted position measurement")
                    continue
                entry = float(pos_dict.get("entry_price", 0))
                current = float(pos_dict.get("current_price", 0))
                qty = float(pos_dict.get("quantity", 0))
                _raw_side = pos_dict.get("side", "BUY")
                if isinstance(_raw_side, str):
                    _raw_side = _raw_side.upper()
                if (
                    not sym
                    or entry <= 0
                    or qty <= 0
                    or current < 0
                    or measurements["entry_commission"] < 0
                    or _raw_side not in ("LONG", "SHORT", "BUY", "SELL")
                ):
                    self._account_restore_failed = True
                    logger.warning(
                        "PaperTradingBroker: skipping invalid persisted position "
                        "symbol=%s entry_price=%s qty=%s — position would produce incorrect P&L",
                        sym,
                        entry,
                        qty,
                    )
                    continue
                # Normalise legacy "LONG"/"SHORT" stored values to enum values "BUY"/"SELL"
                _raw_side = "BUY" if _raw_side in ("LONG", "BUY") else "SELL"
                self.positions[sym] = Position(
                    id=pos_dict.get("id", str(uuid.uuid4())),
                    symbol=sym,
                    side=OrderSide(_raw_side),
                    quantity=qty,
                    entry_price=entry,
                    current_price=current if current > 0 else entry,
                    unrealized_pnl=(
                        None if pos_dict.get("unrealized_pnl", 0) is None else float(pos_dict.get("unrealized_pnl", 0))
                    ),
                    realized_pnl=float(pos_dict.get("realized_pnl", 0)),
                    stop_loss=pos_dict.get("stop_loss"),
                    take_profit=pos_dict.get("take_profit"),
                    timestamp=(datetime.fromisoformat(pos_dict["timestamp"]) if pos_dict.get("timestamp") else None),
                )
                self.positions[sym].entry_commission = float(pos_dict.get("entry_commission", 0))
                _em = pos_dict.get("entry_mid")
                self.positions[sym].entry_mid = float(_em) if _em is not None else None
                self.positions[sym].model_version = pos_dict.get("model_version")
                self.positions[sym].model_realized_pnl = pos_dict.get("model_realized_pnl", 0.0)
                restored_positions += 1
            if log_restored and restored_positions:
                logger.info(
                    "PaperTradingBroker: restored %d open position(s) from Redis",
                    restored_positions,
                )
            if not self._account_restore_failed and not self._history_restore_failed:
                self._sync_model_outcomes()
        except Exception as exc:
            self._account_restore_failed = True
            self._restore_market_state([])
            logger.warning("PaperTradingBroker: state restore from Redis failed: %s", exc)

    def _restore_market_state(self, rows: list[dict[str, Any]]) -> None:
        """Replace quote evidence without promoting its original source age."""
        self._price_timestamps = {}
        self._fed_symbols = set()
        self._latest_ticks = {}
        if not isinstance(rows, list):
            raise TypeError("Invalid persisted paper market state")
        prices, stamps, ticks = {}, {}, {}
        for row in rows:
            if not isinstance(row, dict):
                raise TypeError("Invalid persisted paper quote")
            symbol = row.get("symbol")
            mid, stamp = row.get("mid"), row.get("timestamp")
            values = [mid, stamp]
            has_quote = "bid" in row or "ask" in row
            if has_quote:
                values.extend((row.get("bid"), row.get("ask")))
            if (
                not isinstance(symbol, str)
                or not symbol.strip()
                or symbol in stamps
                or any(
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(value)
                    or value <= 0
                    for value in values
                )
                or stamp > time.time() + 5  # type: ignore[operator]
            ):
                raise ValueError("Invalid persisted paper quote evidence")
            if has_quote and not row["bid"] <= mid <= row["ask"]:
                raise ValueError("Invalid persisted paper spread")
            prices[symbol], stamps[symbol] = float(mid), float(stamp)  # type: ignore[arg-type]
            if has_quote:
                ticks[symbol] = SimpleNamespace(
                    symbol=symbol,
                    bid=float(row["bid"]),
                    ask=float(row["ask"]),
                    mid=float(mid),  # type: ignore[arg-type]
                    timestamp=datetime.fromtimestamp(stamp, UTC),  # type: ignore[arg-type]
                    source="paper_account_restore",
                )
        self.market_prices.update(prices)
        self._price_timestamps = stamps
        self._fed_symbols = set(stamps)
        self._latest_ticks = ticks

    async def disconnect(self) -> bool:
        """Disconnect from paper trading broker."""
        self.connected = False
        logger.info("Disconnected from %s", self.name)
        return True

    def set_spread(self, spread: float, symbol: str | None = None) -> None:
        """
        Update the current spread used by the slippage model.

        Parameters
        ----------
        spread : Full bid-ask spread in price units.
        symbol : If provided, update the spread for this symbol only.
                 If None, update the fallback ``_current_spread`` attribute
                 used when the symbol has no entry in the spread table.
        """
        if symbol is not None:
            # Store in instance-level dict to avoid mutating module-level state
            self._slippage._spread_overrides[symbol] = spread / 2.0  # table stores half-spread
            logger.debug("PaperTrading: spread updated for %s → %.5f", symbol, spread)
        else:
            self._current_spread = spread
            logger.debug("PaperTrading: default spread updated → %.5f", spread)

    def _order_for_client_id(self, client_order_id: str) -> Order | None:
        """The live order already submitted under *client_order_id*, if any.

        Scans `self.orders` rather than consulting a side index, because the index
        does not survive the persistence round trip: `_restore_state_from_redis`
        clears and rebuilds `self.orders` from Redis, so an index built at
        submission time is empty after a restart — and the retry that follows a
        restart is precisely the case this guard exists for.
        """
        for order in self.orders.values():
            meta = getattr(order, "metadata", None)
            if isinstance(meta, dict) and str(meta.get("client_order_id")) == client_order_id:
                return order
        return None

    @_consistent_account
    def place_order(
        self,
        symbol: str,
        side: OrderSide,
        order_type: OrderType,
        quantity: float,
        price: float | None = None,
        stop_price: float | None = None,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        model_version: str | None = None,
        **kwargs,
    ) -> Order:
        """
        Place a simulated order.

        Market orders are filled immediately at current market price.
        Limit orders are filled if price conditions are met.
        """
        if not self.connected:
            raise ConnectionError("Not connected to broker")
        if not math.isfinite(quantity) or quantity <= 0:
            raise ValueError("Order quantity must be finite and positive")
        for value in (price, stop_price, stop_loss, take_profit):
            if value is not None and (not math.isfinite(value) or value <= 0):
                raise ValueError("Order prices must be finite and positive")
        # Read the contract spec whatever the commission: an instrument with no
        # row has no lot or margin basis, so an order that OPENS or INCREASES
        # exposure in it is refused before anything fills. An order that only
        # reduces or closes an existing position is let through -- refusing it
        # would strand a restored position (and its stop) open forever. Its fee
        # cannot be measured without a lot size, so none is charged and the
        # order carries ``fee_unmeasured`` instead of a guessed one.
        from core.contract_spec import UnknownInstrumentError, contract_spec

        spec_missing = False
        try:
            contract_spec(symbol)
        except UnknownInstrumentError as exc:
            held = self.positions.get(symbol)
            if held is None or held.side == side or quantity > float(held.quantity) + 1e-12:
                raise ContractSpecMissing(
                    f"{exc.args[0] if exc.args else exc}; not filled (only a reduce or close of an existing "
                    "position is accepted for an instrument with no contract-spec row)"
                ) from None
            spec_missing = True

        # A RETRIED SUBMISSION MUST NOT EXECUTE TWICE.
        #
        # `client_order_id` arrived here through `**kwargs` and was silently
        # ignored, so a caller retrying after a timeout — the ordinary thing a
        # network layer does — got two fills for one intent. Measured before this
        # guard, posting three orders with the same `client_order_id="same-id"`:
        #
        #     first : OrderStatus.FILLED
        #     second: OrderStatus.FILLED
        #     third (new id): OrderStatus.FILLED
        #     positions: [('XAUUSD', 5.4)]
        #
        # Three intended orders' worth of position for four submissions, and no
        # error anywhere. The venue's own idempotency would have caught this; a
        # simulator has to implement it, because the executor under test is what
        # decides whether a strategy's results are real.
        client_order_id = kwargs.get("client_order_id")
        order_intent = {
            "symbol": symbol,
            "side": getattr(side, "value", side),
            "type": getattr(order_type, "value", order_type),
            "quantity": quantity,
            "price": price,
            "stop_price": stop_price,
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "model_version": model_version,
        }
        if client_order_id is not None:
            client_order_id = str(client_order_id)
            existing = self._order_for_client_id(client_order_id)
            if existing is not None:
                metadata = getattr(existing, "metadata", None)
                if not isinstance(metadata, dict) or metadata.get("paper_order_intent") != order_intent:
                    raise ValueError("Paper client order ID already exists with different or unverifiable intent")
                logger.warning(
                    "duplicate client_order_id %r: returning the existing order %s (%s) "
                    "instead of executing a second fill",
                    client_order_id,
                    existing.id,
                    existing.status,
                )
                return existing

        # New risk needs measurable free margin. A reduce or close of a held
        # position always passes: refusing it would strand the exposure.
        held = self.positions.get(symbol)
        adds_risk = held is None or held.side == side or quantity > float(held.quantity) + 1e-12
        if adds_risk and self.positions:
            unmeasured = self._margin_measurement(list(self.positions.values()), 0.0)[2]
            if unmeasured:
                raise MarginUnmeasured(
                    f"margin of held {', '.join(unmeasured)} is unmeasured, so free margin is unknown; "
                    f"{symbol} not filled (reduce or close those positions, or give them a price basis)"
                )

        # Generate order ID
        order_id = str(uuid.uuid4())

        # Get current market price — try price feed first for freshest data.
        # When the feed provides real bid/ask we store them so the fill can
        # use the correct side of the spread (buy at ask, sell at bid).
        _sym_upper = symbol.upper()
        current_price = (
            self.market_prices.get(symbol)
            or self.market_prices.get(_sym_upper)
            or self.market_prices.get(symbol.lower())
            or 0.0
        )
        # Real bid/ask from the live feed — None means use SlippageModel spread table.
        _live_bid: float | None = None
        _live_ask: float | None = None
        # Age of the quote read from the attached feed, when there is one.
        _quote_age: float | None = None

        if self._price_feed is not None or symbol in self._latest_ticks:
            try:
                tick = self._read_tick(symbol)
                if tick is not None:
                    _quote_age = _quote_age_seconds(tick)
                    self._refresh_mark(symbol)
                    current_price = self.market_prices.get(symbol, current_price)
                    # Only an accepted, age-checked quote may supply a fill side.
                    accepted = self._latest_ticks.get(symbol)
                    if accepted is not None and symbol in self._fed_symbols:
                        stamp = getattr(accepted, "timestamp", None)
                        stamp = stamp.timestamp() if isinstance(stamp, datetime) else stamp
                        if _stamps_match(stamp, self._price_timestamps.get(symbol)):
                            _live_bid = float(accepted.bid)
                            _live_ask = float(accepted.ask)
            except Exception as _exc:
                logger.debug("price_feed lookup failed for %s: %s", symbol, _exc)

        if not math.isfinite(current_price) or current_price <= 0:
            # No price available from feed or market_prices table — cannot fill.
            # Raise unconditionally: filling at an invented price produces
            # meaningless P&L regardless of PAPER_RAISE_ON_STALE setting.
            raise StalePriceError(
                f"No price available for {symbol}: live feed not connected and "
                "symbol not in market_prices table. Connect a price feed or add "
                "the symbol to the market_prices dict before placing orders."
            )

        # Staleness guard — judged from the quote actually in play. When a feed
        # is attached it is the source of record for this symbol, and a
        # locally-set price (`update_market_price`) is not evidence that the feed
        # is current: taking the age from the local timestamp let a 600 s-old
        # feed quote fill as though it had just arrived. A fresh feed quote also
        # stops being mislabelled as the hardcoded fallback.
        last_update = self._price_timestamps.get(symbol)
        if _quote_age is not None:
            age: float | None = _quote_age
        elif last_update is not None:
            age = time.time() - last_update
        else:
            age = None
        if age is not None:
            if self._price_stale_secs > 0 and age > self._price_stale_secs:
                msg = (
                    f"Price feed stale for {symbol}: last live update {age:.0f}s ago "
                    f"(threshold={self._price_stale_secs:.0f}s). "
                    f"Last known price={current_price:.5f}."
                )
                if self._raise_on_stale:
                    raise StalePriceError(msg + " Set PAPER_RAISE_ON_STALE=false to warn-and-fill instead.")
                logger.warning("%s Filling at stale price — reconnect feed for accurate fills.", msg)
        else:
            # No quote and no timestamp: the price in play came from the
            # hardcoded market_prices table, not a live feed.
            msg = (
                f"ORDER on {symbol} using hardcoded fallback price {current_price:.5f} "
                "— no live feed tick received for this symbol."
            )
            if self._raise_on_stale:
                raise StalePriceError(
                    msg + " Connect a live price feed or set PAPER_RAISE_ON_STALE=false "
                    "to allow fills at hardcoded prices (offline/demo mode only)."
                )
            logger.warning("%s Set PAPER_PRICE_STALE_SECONDS=0 to suppress in offline demo mode.", msg)

        # A cross pair's P&L needs a live quote->USD rate (owner decision
        # 2026-12-07, OWNER_DIRECTIVES 110). Without one, any order on it --
        # open, add, reverse or close -- is refused here, before the fee and the
        # fill, rather than booking yen or pounds as dollars. The rate read now
        # is the one the fill books with, so it cannot vanish between the two.
        usd_rate = self._frozen_usd_rate(symbol)

        # Create order
        order = Order(
            id=order_id,
            symbol=symbol,
            side=side,
            type=order_type,
            quantity=quantity,
            price=price,
            stop_price=stop_price,
            status=OrderStatus.PENDING,
            timestamp=datetime.now(UTC),
            # The client's own id lives ON the order rather than in a side map.
            # A side map is lost whenever orders are rebuilt from persistence, and
            # the rebuild path clears and repopulates `self.orders` — so a retry
            # after a restart would have executed a second fill. Carrying the id in
            # metadata means there is exactly one place to look and it survives the
            # round trip.
            metadata={"client_order_id": client_order_id, "paper_order_intent": order_intent}
            if client_order_id is not None
            else None,
        )

        # Process order
        if order_type == OrderType.MARKET:
            # Directional fill pricing:
            #   BUY  → start from ask (buyer crosses the spread)
            #   SELL → start from bid (seller crosses the spread)
            # When real bid/ask are available from the live feed, use them
            # directly as the reference price so the spread is not double-counted
            # (SlippageModel would otherwise add a synthetic spread on top of mid).
            # When only mid is available, fall back to SlippageModel which adds
            # the spread from its internal table.
            _is_buy = str(side).upper() in ("BUY", "ORDERSIDE.BUY", "LONG")
            if _live_bid is not None and _live_ask is not None:
                # Use real spread: buy fills at ask + impact + noise,
                # sell fills at bid - impact - noise.
                _ref_price = _live_ask if _is_buy else _live_bid
                fill_price = self._slippage.fill_price(
                    symbol=symbol,
                    mid_price=_ref_price,  # reference is already the correct side
                    side=side,
                    quantity=quantity,
                )
                # Override the spread component: SlippageModel will add its
                # table spread on top of _ref_price, which double-counts.
                # Suppress the spread by temporarily zeroing the override,
                # then restore it.  We achieve this by using the "zero" model
                # path only for the spread component — instead, compute impact
                # + noise directly without the spread term.
                # Simpler: use the slippage model with the real-side price as
                # mid and set the symbol's spread override to 0 for this call.
                _saved = self._slippage._spread_overrides.get(symbol)
                self._slippage._spread_overrides[symbol] = 0.0  # spread already in ref price
                fill_price = self._slippage.fill_price(
                    symbol=symbol,
                    mid_price=_ref_price,
                    side=side,
                    quantity=quantity,
                )
                # Restore spread override
                if _saved is None:
                    self._slippage._spread_overrides.pop(symbol, None)
                else:
                    self._slippage._spread_overrides[symbol] = _saved
            else:
                # No live bid/ask — use mid + SlippageModel spread table
                fill_price = self._slippage.fill_price(
                    symbol=symbol,
                    mid_price=current_price,
                    side=side,
                    quantity=quantity,
                )

            order.status = OrderStatus.FILLED
            order.filled_quantity = quantity
            order.average_price = fill_price

            # Deduct opening commission
            if spec_missing:
                # A reduce/close of a position with no contract-spec row: there is
                # no lot size, so the fee is UNKNOWN -- not charged, and marked.
                commission = 0.0
                if self._commission_per_lot > 0:
                    order.metadata = {**(order.metadata or {}), "fee_unmeasured": True}
                    logger.warning(
                        "Paper %s reduce of %s filled with fee UNMEASURED: no contract-spec row", symbol, quantity
                    )
            else:
                commission = self._deduct_commission(quantity, symbol)
            # The fill reports the fee it was charged, so the open can post it as
            # its own ledger line. Without this the REST route read `commission`
            # from an object that had none and posted no fee at all.
            order.commission = commission

            # Update position at the slippage-adjusted fill price
            self._update_position(
                symbol,
                side,
                quantity,
                fill_price,
                stop_loss=stop_loss,
                take_profit=take_profit,
                commission=commission,
                model_version=model_version,
                order_id=order_id,
                reference_mid=current_price,
                usd_rate=usd_rate,
            )
            order.brackets_requested = stop_loss is not None or take_profit is not None
            order.brackets_applied = True

            # Record equity snapshot after every fill
            self._snapshot_equity()

            _ref_price: float = (  # type: ignore[no-redef]
                (_live_ask if _live_ask is not None else current_price)
                if _is_buy
                else (_live_bid if _live_bid is not None else current_price)
            )
            logger.info(
                "Market order filled: %s %s %s mid=%.5f ref=%.5f fill=%.5f slip=%.5f commission=%.4f",
                side.value,
                quantity,
                symbol,
                current_price,
                _ref_price,
                fill_price,
                fill_price - current_price,
                commission,
            )
        else:
            # For limit/stop orders, just mark as open
            order.status = OrderStatus.OPEN
            logger.info("Limit order placed: %s %s %s @ $%s", side.value, quantity, symbol, price)

        self.orders[order_id] = order
        # Persist order to Redis for crash recovery.
        if self._redis_state is not None and not self._suspend_redis_writes:
            try:
                self._redis_state.save_order(
                    {
                        "id": order_id,
                        "symbol": symbol,
                        "side": str(side.value),
                        "type": str(order_type.value),
                        "quantity": order.quantity,
                        "price": order.price,
                        "status": str(order.status.value),
                        "filled_price": order.average_price,
                        "filled_quantity": order.filled_quantity,
                        "stop_price": order.stop_price,
                        # The client's idempotency id must survive a restart. Without
                        # it, the order comes back with no record of which client
                        # intent it answered, and a retry after a reboot executes a
                        # second fill — the exact case the guard exists for.
                        "metadata": getattr(order, "metadata", None),
                        "brackets_requested": bool(getattr(order, "brackets_requested", False)),
                        "brackets_applied": bool(getattr(order, "brackets_applied", False)),
                        "timestamp": (
                            order.timestamp.isoformat()  # type: ignore[union-attr]
                            if hasattr(order.timestamp, "isoformat")
                            else str(order.timestamp)
                        ),
                    }
                )
            except Exception as _rse:
                logger.warning("PaperTradingBroker: Redis save_order failed: %s", _rse)
        if not self._suspend_redis_writes:
            self._sync_model_outcomes()
        return order

    def _deduct_commission(self, quantity: float, symbol: str) -> float:
        """
        Deduct commission for a fill and return the commission amount charged.

        ``quantity`` is in instrument units (oz for XAUUSD); a lot is what the
        versioned contract spec says it is for ``symbol`` (core.contract_spec,
        D6/D7: XAUUSD 100 oz, FX 100,000). It used to be 100,000 for every
        instrument, so gold commission was 1/1000th of the rate. An instrument
        the spec does not list raises UnknownInstrumentError: no fee is guessed.

            commission = (quantity / units_per_lot(symbol)) * commission_per_lot
        """
        if self._commission_per_lot <= 0:
            return 0.0
        from core.contract_spec import units_to_lots

        lots = units_to_lots(symbol, quantity)
        commission = lots * self._commission_per_lot
        self.balance -= commission
        self.equity = self.balance
        self._save_balance_to_redis()
        logger.debug(
            "Commission charged: $%.4f (qty=%.0f lots=%.4f rate=%.2f/lot)",
            commission,
            quantity,
            lots,
            self._commission_per_lot,
        )
        return commission

    @_consistent_account
    def cancel_order(self, order_id: str) -> bool:
        """Cancel an order"""
        if order_id in self.orders:
            order = self.orders[order_id]
            if order.status in [OrderStatus.PENDING, OrderStatus.OPEN]:
                order.status = OrderStatus.CANCELLED
                logger.info("Order cancelled: %s", order_id)

                return True

        logger.warning("Cannot cancel order %s", order_id)

        return False

    @_consistent_account
    def get_order(self, order_id: str) -> Order | None:
        """Get order by ID"""
        return self.orders.get(order_id)

    @_consistent_account
    def get_orders(self) -> list[Order]:
        """Newest first, including executed and cancelled orders."""
        return sorted(
            self.orders.values(),
            key=lambda o: o.timestamp or datetime.min.replace(tzinfo=UTC),
            reverse=True,
        )

    @_consistent_account
    def get_closed_trades(self) -> list[Any]:
        """This account's realized outcomes; never the shared engine book."""
        return sorted(self._closed_trades, key=lambda t: t.exit_time, reverse=True)

    @_consistent_account
    def modify_position(self, position_id: str, *, stop_loss=None, take_profit=None, trailing_stop=None) -> dict:
        """Modify this account's brackets; unsupported trailing stops refuse.

        *position_id* is matched against the id **or** the symbol. The previous
        `(p.id or p.symbol) == position_id` preferred the id and never consulted
        the symbol once an id existed, so every caller that named the position
        the way the rest of this broker does — by symbol, as `close_position`
        and `positions[...]` do — got a `KeyError` that the HTTP layer turned
        into `404 Position not found in your account`.
        """
        if trailing_stop is not None:
            raise ValueError("Trailing stops are not supported by the paper broker")
        position = next((p for p in self.positions.values() if position_id in (p.id, p.symbol)), None)
        if position is None:
            raise KeyError(position_id)
        for value in (stop_loss, take_profit):
            if value is not None and (not math.isfinite(value) or value <= 0):
                raise ValueError("Bracket prices must be finite and positive")
        if stop_loss is not None:
            position.stop_loss = stop_loss
        if take_profit is not None:
            position.take_profit = take_profit
        self._save_position(position.symbol)
        return {"status": "ok", "position_id": position_id}

    @_consistent_account
    def partial_close_position(self, position_id: str, quantity: float) -> dict:
        """Close part of a position; *position_id* is an id or a symbol."""
        position = next((p for p in self.positions.values() if position_id in (p.id, p.symbol)), None)
        if position is None:
            raise KeyError(position_id)
        if not math.isfinite(quantity) or not 0 < quantity < position.quantity:
            raise ValueError("Partial quantity must be positive and below the open quantity")
        side = OrderSide.SELL if position.side == OrderSide.BUY else OrderSide.BUY
        entry_price = position.entry_price
        realized_before = float(getattr(position, "realized_pnl", 0.0) or 0.0)
        entry_fee_before = float(getattr(position, "entry_commission", 0.0) or 0.0)
        closed_before = len(self._closed_trades)
        self.place_order(position.symbol, side, OrderType.MARKET, quantity)

        # REPORT WHAT THE FILL MEASURED, not what was asked for.
        #
        # This used to return only `closed_quantity: quantity` — the REQUEST — and
        # no exit price and no realised P&L. The REST route then posted that
        # requested quantity as if it were filled and fell back to the position's
        # MARK as the exit price, so a partial close was booked at a price nobody
        # traded and a size nobody confirmed. `quantity` is bounded by the check
        # above and a market order fills in full here, so the size is right; the
        # price and the P&L are the figures that were previously invented, and
        # they exist only in the closed-trade record the fill just produced.
        filled = quantity
        exit_price: float | None = None
        realized_pnl: float | None = None
        new_records = self._closed_trades[closed_before:]
        fill_ref: str | None = None
        fees: dict = {"gross_pnl": None, "entry_fee": None, "exit_fee": None, "position_entry_fee": None}
        if new_records:
            last = new_records[-1]
            summary = self._close_summary(last, entry_fee_before)
            fees = {name: summary[name] for name in fees}
            exit_price = float(getattr(last, "exit_price", 0.0) or 0.0) or None
            filled = float(getattr(last, "exit_quantity", filled) or filled)
            realized_pnl = float(getattr(last, "realized_pnl", 0.0) or 0.0)
            # Each close produces its own Trade row with its own trade_id. That
            # id is the only thing that distinguishes two equal-sized partial
            # closes on the same position, whose order_ref and quantity are
            # identical — without it the second close deduplicates against the
            # first in the ledger and disappears.
            fill_ref = str(getattr(last, "trade_id", "") or "") or None
        elif position.symbol in self.positions:
            # No closed record means the order did not reduce the position at all.
            # Say so instead of returning a success-shaped dict.
            return {
                "status": "rejected",
                "position_id": position_id,
                "closed_quantity": 0.0,
                "reason": "market order did not reduce the position",
            }
        else:
            realized_pnl = float(getattr(position, "realized_pnl", 0.0) or 0.0) - realized_before
        return {
            "status": "ok",
            "position_id": position_id,
            "closed_quantity": filled,
            "exit_price": exit_price,
            "realized_pnl": realized_pnl,
            "entry_price": entry_price,
            "side": str(position.side),
            "fill_ref": fill_ref,
            # Gross P&L and each fee separately: `realized_pnl` above is NET of both
            # fees, and the books post gross plus one line per fee.
            **fees,
        }

    @_consistent_account
    def _check_brackets(self, symbol: str, tick=None) -> None:
        position = self.positions.get(symbol)
        if position is None:
            return
        is_buy = position.side == OrderSide.BUY
        if tick is None:
            tick = self._latest_ticks.get(symbol)
        if tick is not None:
            stamp = getattr(tick, "timestamp", None)
            stamp = stamp.timestamp() if isinstance(stamp, datetime) else stamp
            if stamp is None or (self._price_stale_secs > 0 and time.time() - float(stamp) > self._price_stale_secs):
                return
            # Long liquidation sells at bid; short liquidation buys at ask.
            price = float(tick.bid if is_buy else tick.ask)
        else:
            # Explicit scalar price updates retain their legacy demo behavior.
            price = self.market_prices.get(symbol, 0)
        sl, tp = position.stop_loss, position.take_profit
        stop_hit = sl is not None and (price <= sl if is_buy else price >= sl)
        profit_hit = tp is not None and (price >= tp if is_buy else price <= tp)
        if stop_hit or profit_hit:
            try:
                self.close_position(symbol)
            except ConversionRateUnavailable:
                # Refused before anything was booked; the position stays open
                # and the bracket is re-checked on the next mark.
                logger.error(
                    "Paper %s %s hit but not closed: no live USD rate for the cross",
                    symbol,
                    "stop-loss" if stop_hit else "take-profit",
                )

    def _read_tick(self, symbol: str):
        tick = self._latest_ticks.get(symbol)
        if self._price_feed is not None:
            fresh = self._price_feed.get_last_price(
                symbol.replace("/", "").replace("_", "")
            ) or self._price_feed.get_last_price(symbol)
            # Compare in one unit. A float stamp against a datetime raised TypeError
            # here, which silently dropped the live quote and filled at mid.
            fresh_stamp = _tick_stamp_seconds(fresh)
            held_stamp = _tick_stamp_seconds(tick)
            if fresh is not None and (
                tick is None or held_stamp is None or (fresh_stamp is not None and fresh_stamp >= held_stamp)
            ):
                tick = fresh
        return tick

    def _apply_tick(self, symbol: str, tick) -> None:
        bid, ask = float(getattr(tick, "bid", 0) or 0), float(getattr(tick, "ask", 0) or 0)
        mid = float(getattr(tick, "mid", 0) or (bid + ask) / 2)
        stamp = getattr(tick, "timestamp", None)
        stamp = stamp.timestamp() if isinstance(stamp, datetime) else stamp
        if stamp is None or not math.isfinite(mid) or mid <= 0:
            return
        stamp = float(stamp)
        if not math.isfinite(stamp) or stamp > time.time() + 5:
            return
        self.market_prices[symbol] = mid
        self._price_timestamps[symbol] = stamp
        self._fed_symbols.add(symbol)
        self._latest_ticks[symbol] = tick

    @_consistent_account
    def observe_tick(self, tick, symbol: str | None = None) -> bool:
        """Accept a fresh quote for opening fills, marks and existing brackets.

        *symbol* is the symbol the caller asked the quote for. A quote that
        names no symbol is usable when the caller said which symbol it asked
        about — a feed reached through ``get_last_price(symbol)`` is under no
        obligation to repeat it, and this method used to reject such a quote for
        a missing field. The rejection was silent: a refused quote and an absent
        one both leave the previous price in force, so marks, fill prices and the
        staleness guard went on reading a stale number.

        A quote that names a **different** symbol is still refused. That is a
        contradiction, not a redundancy: a feed answering an XAU/USD request with
        an XAGUSD quote must not price an XAU/USD fill.
        """
        if not self.connected:
            return False
        try:
            asked = _normalise_symbol(symbol)
            named = _normalise_symbol(getattr(tick, "symbol", ""))
            if asked and named and named != asked:
                return False
            symbol = str(symbol or getattr(tick, "symbol", "") or "")
            if any(isinstance(value, bool) for value in (tick.bid, tick.ask, tick.mid, tick.timestamp)):
                return False
            if isinstance(tick.timestamp, datetime) and tick.timestamp.tzinfo is None:
                return False
            bid, ask, mid = float(tick.bid), float(tick.ask), float(tick.mid)
            stamp = tick.timestamp
            stamp = stamp.timestamp() if isinstance(stamp, datetime) else float(stamp)
        except (TypeError, ValueError, AttributeError, OverflowError):
            return False
        if (
            not symbol
            or not all(math.isfinite(value) and value > 0 for value in (bid, ask, mid, stamp))
            or not bid <= mid <= ask
            or stamp > time.time() + 5
            or (self._price_stale_secs > 0 and time.time() - stamp > self._price_stale_secs)
        ):
            return False
        normalized = symbol.replace("/", "").replace("_", "").upper()
        if any(
            existing.replace("/", "").replace("_", "").upper() == normalized and stamp <= previous
            for existing, previous in self._price_timestamps.items()
            if existing in self._fed_symbols
        ):
            return False
        before_closes = len(self._closed_trades)
        self._apply_tick(symbol, tick)
        self._apply_tick_and_brackets(tick, symbol)
        self._last_observed_closures += tuple(self._closed_trades[before_closes:])
        return True

    @_consistent_account
    def acknowledge_observed_closures(self, trade_ids: set[str]) -> None:
        """Remove only broker closes already matched to tracker exposure."""
        self._last_observed_closures = tuple(
            closed for closed in self._last_observed_closures if closed.trade_id not in trade_ids
        )

    def _apply_tick_and_brackets(self, tick, symbol: str | None = None) -> None:
        """Apply one feed tick to exposure restored inside the account operation.

        *symbol* is optional so the existing caller that passes a tick alone
        (``account_registry``) keeps working.
        """
        normalized = str(symbol or getattr(tick, "symbol", "") or "").replace("/", "").replace("_", "").upper()
        if not normalized:
            return
        for position in list(self.positions.values()):
            symbol = position.symbol
            if symbol.replace("/", "").replace("_", "").upper() != normalized:
                continue
            self._apply_tick(symbol, tick)
            self._check_brackets(symbol, tick=tick)

    def _refresh_mark(self, symbol: str) -> None:
        """Refresh marks only through the same quote checks as tick execution.

        With no quote to hand, a bracket whose trigger has already been hit must
        still close: this is what ``_get_positions_sync`` is arranged around —
        it re-checks that the position survived the refresh — and it never
        happened, so a position sat open until a tick arrived that a
        disconnected feed was never going to send. Evaluated only when a price
        is actually on record: ``_check_brackets`` reads a missing one as 0,
        which would close every protected position on a mark-free read.
        """
        try:
            tick = self._read_tick(symbol)
            if tick is not None:
                self.observe_tick(tick, symbol=symbol)
                return
            if symbol in self.market_prices:
                self._check_brackets(symbol)
        except (TypeError, ValueError, AttributeError) as exc:
            logger.warning("Paper mark unavailable for %s: %s", symbol, type(exc).__name__)

    @_consistent_account
    def _get_positions_sync(self) -> list[Position]:
        """Sync helper used internally."""
        positions = []
        for position in list(self.positions.values()):
            self._refresh_mark(position.symbol)
            if position.symbol not in self.positions:
                continue
            current_price = self.market_prices.get(
                position.symbol,
                position.entry_price,
            )
            if str(position.side).upper() in ("LONG", "ORDERSIDE.BUY", "BUY"):
                unrealized_pnl = (current_price - position.entry_price) * position.quantity
            else:
                unrealized_pnl = (position.entry_price - current_price) * position.quantity
            try:
                unrealized_pnl = self._pnl_in_account_currency(position.symbol, unrealized_pnl, current_price)
            except ConversionRateUnavailable:
                unrealized_pnl = None  # unknown: never the quote amount, never 0
            position.current_price = current_price
            position.unrealized_pnl = unrealized_pnl
            if not hasattr(position, "id") or not position.id:
                position.id = position.symbol
            positions.append(position)
        return positions

    async def get_positions(self) -> list[Position]:
        """Get all open positions."""
        if (self._redis_state is not None or self._api_workers() > 1) and not getattr(
            self._consistency_depth, "value", 0
        ):
            return self.invoke_consistent("_get_positions_sync")
        return self._get_positions_sync()

    @_consistent_account
    def close_position(self, symbol: str) -> bool:  # pylint: disable=arguments-differ
        """Close a position by symbol or position id."""
        symbol_or_id = symbol
        if symbol_or_id not in self.positions:
            for sym, pos in self.positions.items():
                if getattr(pos, "id", sym) == symbol_or_id:
                    symbol = sym
                    break
            else:
                logger.warning("No open position for %s", symbol_or_id)

                return False
        if symbol not in self.positions:
            return False

        position = self.positions[symbol]
        side = OrderSide.SELL if position.side == OrderSide.BUY else OrderSide.BUY
        entry_fee_before = float(getattr(position, "entry_commission", 0.0) or 0.0)
        closed_before = len(self._closed_trades)
        order = self.place_order(symbol, side, OrderType.MARKET, position.quantity)
        self._last_close_fills[symbol_or_id] = order.average_price
        self._last_close_fills[symbol] = order.average_price
        new_records = self._closed_trades[closed_before:]
        if new_records:
            summary = self._close_summary(new_records[-1], entry_fee_before)
            self._last_close_records[symbol_or_id] = summary
            self._last_close_records[symbol] = summary
        return True

    def get_last_close_fill_price(self, position_ref: str) -> float | None:
        """Return the slippage-adjusted fill price of the most recent close for
        *position_ref* (symbol or position id), or None if not recorded."""
        return self._last_close_fills.get(position_ref)

    def get_last_close_record(self, position_ref: str) -> dict | None:
        """The most recent full close of *position_ref* (symbol or id), or None.

        `close_position` returns a bare bool — the `is False` -> 404 contract and
        the acknowledgement reader depend on it — so the measured figures of the
        close are read here: gross P&L, the entry fee share and the exit fee as
        separate values, the closed quantity, the exit price and the fill id.
        """
        record = self._last_close_records.get(position_ref)
        return dict(record) if record is not None else None

    def get_last_close_commission(self, position_ref: str) -> float | None:
        """The EXIT fee of the most recent close of *position_ref*, or None.

        Exit only, never entry + exit: the entry fee is posted when the position
        opens, so a close that reported the total would post it a second time.
        """
        record = self._last_close_records.get(position_ref)
        return None if record is None else record["exit_fee"]

    @staticmethod
    def _close_summary(record: Any, position_entry_fee: float) -> dict:
        """The measured figures of one close record, fees kept apart from P&L."""
        return {
            "closed_quantity": float(record.exit_quantity),
            "exit_price": float(record.exit_price),
            "gross_pnl": record.gross_pnl,
            "entry_fee": record.entry_commission,
            "exit_fee": record.exit_commission,
            # The whole position's outstanding entry fee before this close. A
            # position opened before entry fees were posted at open has no fee
            # line yet; the close posts this, once, if none exists.
            "position_entry_fee": position_entry_fee,
            # Net of both fees, exactly as this broker always reported it.
            "realized_pnl": record.realized_pnl,
            "fill_ref": str(getattr(record, "trade_id", "") or "") or None,
        }

    def _persist_trade(
        self,
        position: "Position",
        exit_price: float,
        realized_pnl: float,
        commission: float = 0.0,
        exit_mid: float | None = None,
        *,
        gross_pnl: float | None = None,
        entry_fee: float | None = None,
        exit_fee: float | None = None,
    ) -> None:
        """Stage closed history; defer SQL until a shared account commit succeeds.

        `realized_pnl` is NET of both fees and `commission` is their total, as they
        always were (persistence and the model-outcome feed read them). *gross_pnl*,
        *entry_fee* and *exit_fee* are the same close kept apart, which is what the
        books post: gross P&L, and each fee as its own line.

        *exit_mid* and the position's own `entry_mid` are recorded alongside the
        fill prices because the broker's trading costs live in the PRICES, not in
        the `commission` field: it crosses a per-symbol half-spread and applies a
        slippage model before the fill exists, while `commission_per_lot` defaults
        to 0.0. Without the mid there is no way for a downstream reader (or the
        paper-evidence recorder) to tell what execution actually cost, and reading
        the reported commission as "the cost" makes a strategy look cheaper than
        it traded.
        """
        from core.side import normalise_side

        record = SimpleNamespace(
            trade_id=str(uuid.uuid4()),
            position_id=position.id if position.id and position.id != position.symbol else None,
            user_id=self._user_id,
            symbol=position.symbol,
            side=normalise_side(position.side),
            entry_price=position.entry_price,
            entry_quantity=position.quantity,
            exit_price=exit_price,
            exit_quantity=position.quantity,
            realized_pnl=realized_pnl,
            total_pnl=realized_pnl,
            commission=commission,
            gross_pnl=gross_pnl,
            entry_commission=entry_fee,
            exit_commission=exit_fee,
            entry_mid=getattr(position, "entry_mid", None),
            exit_mid=exit_mid,
            status="closed",
            is_open=False,
            strategy=getattr(position, "strategy", "paper"),
            entry_time=position.timestamp or datetime.now(UTC),
            exit_time=datetime.now(UTC),
            execution_mode="paper",
            model_outcome=(
                {"model_version": getattr(position, "model_version", None), "net_pnl": position.model_outcome_pnl}
                if getattr(position, "model_outcome_pnl", None) is not None
                else None
            ),
        )
        self._closed_trades.append(record)
        if self._redis_state is not None and not self._suspend_redis_writes:
            try:
                payload = dict(vars(record))
                payload["entry_time"] = record.entry_time.isoformat()
                payload["exit_time"] = record.exit_time.isoformat()
                self._redis_state.save_paper_trade(payload)
            except Exception as exc:
                logger.error("Paper history not persisted: %s", type(exc).__name__)
        if not self._suspend_redis_writes:
            self._persist_trade_to_db(record)

    def _reconcile_sql_history(self, new_records=()) -> None:
        """Replay a bounded page of committed history, prioritizing new closes."""
        if not self._session_factory:
            return
        for record in new_records:
            if self._persist_trade_to_db(record) is False:
                return
        # Redis hashes are unordered. A deterministic page and process-local
        # cursor bound DB work while eventually covering unchanged history.
        # Restart begins at zero; SQL identity makes that replay idempotent.
        records = sorted(self._closed_trades, key=lambda r: str(getattr(r, "trade_id", "")))
        if not records:
            return
        start = getattr(self, "_sql_replay_cursor", 0) % len(records)
        for index in range(start, min(start + 100, len(records))):
            if self._persist_trade_to_db(records[index]) is False:
                self._sql_replay_cursor = index
                break
            self._sql_replay_cursor = (index + 1) % len(records)

    def _persist_trade_to_db(self, record: SimpleNamespace) -> bool | None:
        """Return True if projected, None if refused, False for a retryable failure."""
        if not self._session_factory:
            return False
        try:
            from core.side import normalise_side
            from database.models import Trade, TradeStatus

            if (
                getattr(record, "execution_mode", None) != "paper"
                or getattr(record, "status", None) != "closed"
                or getattr(record, "is_open", None) is not False
                or getattr(record, "user_id", None) != self._user_id
                or not isinstance(getattr(record, "trade_id", None), str)
                or not record.trade_id.strip()
                or len(record.trade_id) > 50
            ):
                raise ValueError("Invalid paper settlement identity or ownership")
            for name, limit, optional in (("symbol", 20, False), ("strategy", 50, True), ("user_id", 100, True)):
                value = getattr(record, name, None)
                if value is None and optional:
                    continue
                if not isinstance(value, str) or not value.strip() or len(value) > limit:
                    raise ValueError("Invalid paper settlement text field")
            positive = {"entry_price", "entry_quantity", "exit_price", "exit_quantity"}
            for name in (*positive, "realized_pnl", "total_pnl", "commission"):
                value = getattr(record, name, None)
                if (
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(value)
                    or (name in positive and value <= 0)
                    or (name == "commission" and value < 0)
                ):
                    raise ValueError("Invalid paper settlement measurement")
            for name in ("entry_time", "exit_time"):
                value = getattr(record, name, None)
                if not isinstance(value, datetime) or value.tzinfo is None:
                    raise ValueError("Invalid paper settlement timestamp")

            # 'BUY' / 'SELL' — the only values trades.side (the `orderside`
            # ENUM) accepts. This used to hand the column a raw
            # database.models.OrderSide member, which no driver can bind, so
            # every paper trade failed to persist; and anything that was not
            # recognisably a buy was recorded as a SELL. An unrecognised side
            # now raises and is logged below — never guessed.
            side = normalise_side(record.side)

            trade = Trade(
                trade_id=record.trade_id,
                user_id=record.user_id,
                symbol=record.symbol,
                side=side,
                entry_price=float(record.entry_price),
                entry_quantity=float(record.entry_quantity),
                exit_price=float(record.exit_price),
                exit_quantity=float(record.exit_quantity),
                realized_pnl=float(record.realized_pnl),
                total_pnl=float(record.total_pnl),
                commission=record.commission,
                status=TradeStatus.CLOSED,
                is_open=False,
                strategy=record.strategy,
                entry_time=record.entry_time.astimezone(UTC).replace(tzinfo=None),
                exit_time=record.exit_time.astimezone(UTC).replace(tzinfo=None),
            )
            with self._session_factory() as session:
                existing = session.query(Trade).filter(Trade.trade_id == record.trade_id).one_or_none()
                if existing is not None:
                    fields = (
                        "user_id",
                        "symbol",
                        "side",
                        "entry_price",
                        "entry_quantity",
                        "exit_price",
                        "exit_quantity",
                        "realized_pnl",
                        "total_pnl",
                        "commission",
                        "status",
                        "is_open",
                        "strategy",
                    )
                    if any(getattr(existing, name) != getattr(trade, name) for name in fields):
                        raise ValueError("Committed paper trade conflicts with SQL projection")
                    for name in ("entry_time", "exit_time"):
                        expected = getattr(trade, name)
                        actual = getattr(existing, name)
                        if expected.tzinfo is not None:
                            expected = expected.astimezone(UTC).replace(tzinfo=None)
                        if actual is not None and actual.tzinfo is not None:
                            actual = actual.astimezone(UTC).replace(tzinfo=None)
                        if expected != actual:
                            raise ValueError("Committed paper trade timestamp conflicts with SQL projection")
                    return True
                session.add(trade)
                session.commit()
            logger.debug(
                "Trade persisted: %s %s pnl=%.2f",
                record.symbol,
                record.side,
                record.realized_pnl,
            )
            return True
        except (ValueError, TypeError, AttributeError, OverflowError) as exc:
            logger.error("PAPER SQL PROJECTION REFUSED: %s", type(exc).__name__)
            return None
        except Exception as exc:
            # ERROR, not WARNING: the trade happened and the record of it did
            # not. At WARNING this was how every paper trade went unpersisted
            # without anyone being told.
            logger.error(
                "TRADE NOT PERSISTED: %s %s pnl=%s — %s",
                getattr(record, "symbol", "?"),
                getattr(record, "side", "?"),
                getattr(record, "realized_pnl", None),
                exc,
            )
            return False

    def _live_usd_rate(self, pair: str) -> float | None:
        """A conversion rate only from a source-backed, age-valid quote.

        The seeded ``market_prices`` table is not market data (see
        ``has_live_price``), so a pair without a live quote has no rate.
        """
        for alias in (pair, f"{pair[:3]}_{pair[3:]}"):
            if self.has_live_price(alias):
                return self.market_prices.get(alias)
        return None

    def _frozen_usd_rate(self, symbol: str):
        """The live quote->USD rate a fill on ``symbol`` books with, read once.

        ``None`` for a USD-quoted or USD-base row, which needs no other quote.
        For a cross, a ``usd_rate`` callable holding the two live readings taken
        now; :class:`ConversionRateUnavailable` when neither is usable.
        """
        from core.contract_spec import MarginConversionUnavailable, UnknownInstrumentError, usd_conversion_currency

        try:
            quote = usd_conversion_currency(symbol)
        except UnknownInstrumentError:
            return None  # no spec row: unchanged here; margin already reports no free margin
        if quote is None:
            return None
        readings = {pair: self._live_usd_rate(pair) for pair in (f"{quote}USD", f"USD{quote}")}

        def usd_rate(pair: str):
            return readings.get(pair)

        from core.contract_spec import pnl_to_usd

        try:
            pnl_to_usd(symbol, 1.0, 1.0, usd_rate=usd_rate)
        except MarginConversionUnavailable:
            raise ConversionRateUnavailable(
                f"no live {quote}USD rate (nor USD{quote}); cross-pair paper positions need one -- "
                f"{symbol} is not filled, so nothing is booked in {quote} as if it were USD"
            ) from None
        return usd_rate

    def _pnl_in_account_currency(self, symbol: str, amount_quote: float, price: float, usd_rate=None) -> float:
        """Quote-currency P&L in USD, by ``core.contract_spec.pnl_to_usd``.

        (price difference) x units is in the QUOTE currency; it was added to the
        USD balance and equity as if it were dollars (a 1.00 move on 100,000
        USDJPY showed +$100,000 instead of +$662). ``usd_rate`` is the reading a
        fill froze (``_frozen_usd_rate``); without it the live rate is read now.
        A cross with no live quote->USD rate raises
        :class:`ConversionRateUnavailable` -- never the quote amount as dollars
        (owner decision 2026-12-07): a fill is refused, a mark is unknown.
        """
        from core.contract_spec import MarginConversionUnavailable, UnknownInstrumentError, pnl_to_usd

        try:
            return pnl_to_usd(symbol, amount_quote, price, usd_rate=usd_rate or self._live_usd_rate)
        except UnknownInstrumentError:
            # No spec row, so no quote currency is known: the amount is left as
            # it was before this conversion existed. Such a position already
            # reports no free margin (``_margin_snapshot``).
            return amount_quote
        except MarginConversionUnavailable as exc:
            raise ConversionRateUnavailable(str(exc)) from None

    def _margin_snapshot(self, positions: list, equity: float) -> tuple[float, float]:
        """Margin the open positions use, from the contract spec (WP-H), in USD.

        It was ``margin_used=0.0, margin_available=equity`` whatever was open.
        A position the spec cannot price, or whose quote currency has no live
        USD rate, leaves no free margin (fail closed): new risk is refused
        until it is priced, rather than measured as free.
        """
        return self._margin_measurement(positions, equity)[:2]

    def _margin_measurement(self, positions: list, equity: float) -> tuple[float, float, tuple[str, ...]]:
        """``(used, available, unmeasured_symbols)``.

        ``used`` sums only the positions the spec can price; a position it cannot
        (no contract-spec row, no live USD rate) is named in
        ``unmeasured_symbols`` rather than given an invented margin figure (it
        used to report ``margin_used = equity``). While any is unmeasured,
        ``available`` is 0.0: free margin cannot be proven, so new risk stays
        refused (fail closed) -- that 0.0 is a refusal, not a measurement.
        """
        from core.contract_spec import UnknownInstrumentError, margin_required

        used = 0.0
        unmeasured: list[str] = []
        for p in positions:
            price = getattr(p, "current_price", None) or getattr(p, "entry_price", None)
            try:
                used += margin_required(p.symbol, float(p.quantity), float(price), usd_rate=self._live_usd_rate)
            except (UnknownInstrumentError, TypeError, ValueError):
                sym = str(getattr(p, "symbol", "?"))
                logger.error("Paper margin: cannot price %s -- margin UNMEASURED, no free margin", sym)
                unmeasured.append(sym)
        if unmeasured:
            return used, 0.0, tuple(unmeasured)
        return used, equity - used, ()

    @_consistent_account
    def _get_account_info_sync(self) -> AccountInfo:
        """Sync helper — returns AccountInfo dataclass."""
        positions = self._get_positions_sync()
        unmeasured = tuple(p.symbol for p in positions if p.unrealized_pnl is None)
        total_unrealized = sum(p.unrealized_pnl for p in positions if p.unrealized_pnl is not None)
        equity = self.balance + total_unrealized
        margin_used, margin_available, margin_unmeasured = self._margin_measurement(positions, equity)
        return AccountInfo(
            balance=self.balance,
            equity=equity,
            margin_used=margin_used,
            margin_available=margin_available,
            margin_unmeasured_symbols=margin_unmeasured,
            positions_count=len(self.positions),
            account_id=self._user_id,
            unrealized_pnl=total_unrealized,
            pnl_unmeasured_symbols=unmeasured,
            timestamp=datetime.now(UTC),
        )

    async def get_account_info(self) -> "AccountInfo":
        """Get account information."""
        if (self._redis_state is not None or self._api_workers() > 1) and not getattr(
            self._consistency_depth, "value", 0
        ):
            return self.invoke_consistent("_get_account_info_with_snapshot_sync")
        return self._get_account_info_with_snapshot_sync()

    def _get_account_info_with_snapshot_sync(self) -> "AccountInfo":
        """Read account and record its throttled equity point in one transaction."""
        info = self._get_account_info_sync()
        # Record a throttled equity snapshot (at most once per 60 seconds)
        # so the equity curve grows over time even without active trading.
        last_ts = self._equity_history[-1][0] if self._equity_history else 0.0
        if time.time() - last_ts >= 60.0:
            point = (time.time(), float(info.equity))
            self._equity_history.append(point)
            if self._redis_state is not None and not self._suspend_redis_writes:
                try:
                    self._redis_state.save_equity_point(*point)
                except Exception as exc:
                    self._persistence_failed = True
                    logger.error("PaperTradingBroker: Redis equity snapshot failed; refusing paper account: %s", exc)
                    raise RuntimeError("Paper account equity persistence failed") from exc
        return info

    async def get_account(self) -> "AccountInfo":
        """Alias for get_account_info — satisfies callers that use get_account()."""
        return await self.get_account_info()

    def set_price_feed(self, price_engine: Any) -> None:
        """Attach a price feed / engine for live price updates."""
        self._price_feed = price_engine

    def _snapshot_equity(self) -> None:
        """Append and durably record one equity point."""
        account = self._get_account_info_sync()
        point = (time.time(), float(account.equity))
        self._equity_history.append(point)
        if self._redis_state is not None and not self._suspend_redis_writes:
            try:
                self._redis_state.save_equity_point(*point)
            except Exception as exc:
                logger.warning("PaperTradingBroker: Redis equity snapshot failed: %s", exc)

    def get_equity_history(self) -> list[tuple[float, float]]:
        """
        Return the equity curve as a list of (unix_timestamp, equity) tuples.

        Called by api/performance.py _load_equity_curve() to build the
        /api/performance/equity-curve response.  Always returns at least
        the initial balance point recorded at broker startup.
        """
        if self._redis_state is None:
            if self._api_workers() > 1:
                raise RuntimeError("Redis is required for coherent per-user paper accounts when API_WORKERS>1")
            return list(self._equity_history)
        if getattr(self._consistency_depth, "value", 0):
            return list(self._equity_history)
        with self._redis_state.account_lock():
            self._restore_state_from_redis(log_restored=False)
            if self._account_restore_failed or self._history_restore_failed:
                raise RuntimeError("Paper account restore incomplete; refusing equity history")
            return list(self._equity_history)

    async def place_market_order(  # type: ignore[override]
        self,
        symbol: str,
        side: str,
        quantity: float,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        model_version: str | None = None,
        **kwargs,
    ):
        """Async market order — delegates to sync place_order."""
        from .base import OrderSide as _OS
        from .base import OrderType as _OT

        side_enum = _OS.BUY if str(side).lower() in ("buy", "long") else _OS.SELL
        return self.place_order(
            symbol=symbol,
            side=side_enum,
            order_type=_OT.MARKET,
            quantity=quantity,
            stop_loss=stop_loss,
            take_profit=take_profit,
            model_version=model_version,
            client_order_id=kwargs.get("client_order_id"),
        )

    async def close_all_positions(self) -> list[str]:
        """Close all open positions. Returns list of successfully closed position IDs."""
        if (self._redis_state is not None or self._api_workers() > 1) and not getattr(
            self._consistency_depth, "value", 0
        ):
            return self.invoke_consistent("_close_all_positions_sync")
        return self._close_all_positions_sync()

    def _close_all_positions_sync(self) -> list[str]:
        """Enumerate exposure only after the shared book has been restored."""
        closed: list[str] = []
        for symbol in list(self.positions.keys()):
            try:
                if self.close_position(symbol):
                    closed.append(symbol)
            except Exception as exc:
                logger.warning("Failed to close position %s: %s", symbol, exc)
        return closed

    def get_market_data(  # type: ignore[override]
        self,
        symbol: str,
        timeframe: str = "1h",
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """
        Get simulated market data for paper trading and testing.

        Returns synthetic OHLCV bars generated from a seed price.
        Raises RuntimeError in production (APP_ENV=production) because
        synthetic bars must never feed the ML predictor in live trading.
        """
        import os as _os

        if _os.getenv("APP_ENV", "development").lower() == "production":
            raise RuntimeError(
                "PaperTradingBroker.get_market_data() must not be called in production. "
                "Use a real market data source (price engine or CSV files)."
            )

        current_price = self.market_prices.get(symbol, 1000.0)

        # Timeframe → seconds mapping for realistic bar timestamps
        _tf_seconds = {
            "1m": 60,
            "5m": 300,
            "15m": 900,
            "30m": 1800,
            "1h": 3600,
            "4h": 14400,
            "1d": 86400,
        }
        bar_seconds = _tf_seconds.get(timeframe, 3600)
        now_ts = time.time()

        data = []
        for i in range(limit):
            bar_ts = now_ts - (limit - i) * bar_seconds
            price = current_price * (1 + (i % 10 - 5) / 1000)
            data.append(
                {
                    "timestamp": bar_ts,
                    "open": round(price, 5),
                    "high": round(price * 1.001, 5),
                    "low": round(price * 0.999, 5),
                    "close": round(price, 5),
                    "volume": 1000.0,
                },
            )

        return data

    def get_market_price(self, symbol: str) -> float:
        """
        Get current market price for a symbol.

        Args:
            symbol: Trading symbol

        Returns:
            Current market price
        """
        return self.market_prices.get(symbol, 0.0)

    @_consistent_account
    def update_market_price(self, symbol: str, price: float):
        """
        Update simulated market price.

        Args:
            symbol: Trading symbol
            price: New price
        """
        self.market_prices[symbol] = price
        self._price_timestamps[symbol] = time.time()
        self._fed_symbols.add(symbol)
        self._fed_symbols.add(symbol.upper())
        self._check_brackets(symbol)
        logger.debug("Updated %s price to $%s", symbol, price)

    def has_live_price(self, symbol: str) -> bool:
        """True when *symbol* has source-backed, age-valid price evidence.

        ``market_prices`` is seeded with a hardcoded table so offline demos and
        backtests can fill orders. Those seeds are not market data — the gold
        seed is 3300.0, commented "~May 2026", against a spot price nearer 4400
        — so anything presenting one as a quote shows a number that is both
        wrong and frozen.

        ``api/ws_live.py::_get_live_price`` did exactly that. It reads this dict
        at level 2 of a four-level chain, above the Redis tick cache (level 3)
        and the event bus (level 4). The seed is always present once the broker
        connects, so those two levels were unreachable and the chart header sat
        at "3,300.00  +0.00%" — beside a candle series drawn from real data
        around 4,400 — with the badge reading DISCONNECTED throughout.

        Restored quotes retain their source timestamps. Missing, expired, or
        unreadable quote evidence is unavailable to callers of this method.
        """
        for alias in dict.fromkeys((symbol, symbol.upper())):
            stamp = self._price_timestamps.get(alias)
            if alias not in self._fed_symbols or stamp is None:
                continue
            age = time.time() - stamp
            if math.isfinite(age) and age >= -5 and (self._price_stale_secs <= 0 or age <= self._price_stale_secs):
                return True
        return False

    def _update_position(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
        price: float,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        commission: float = 0.0,
        model_version: str | None = None,
        order_id: str | None = None,
        reference_mid: float | None = None,
        usd_rate=None,
    ):
        """Update or create position.

        *reference_mid* is the pre-slippage mid the fill was priced from. It is
        stored on the position (and on the closed record) so realised execution
        cost stays measurable instead of being inferred from a commission field
        that defaults to zero.
        """
        position_side = "LONG" if side == OrderSide.BUY else "SHORT"

        if symbol in self.positions and self.positions[symbol].side != side:
            position = self.positions[symbol]
            closed_qty = min(position.quantity, quantity)
            entry_fee = getattr(position, "entry_commission", 0.0) * closed_qty / position.quantity
            exit_fee = commission * closed_qty / quantity
            gross = (price - position.entry_price) * closed_qty * (1 if position.side == OrderSide.BUY else -1)
            gross = self._pnl_in_account_currency(symbol, gross, price, usd_rate=usd_rate)
            closed = Position(
                id=position.id,
                symbol=symbol,
                side=position.side,
                quantity=closed_qty,
                entry_price=position.entry_price,
                current_price=price,
                unrealized_pnl=0,
                timestamp=position.timestamp,
            )
            closed.model_version = getattr(position, "model_version", None)
            closed.entry_mid = getattr(position, "entry_mid", None)
            prior_pnl = getattr(position, "model_realized_pnl", 0.0)
            if isinstance(prior_pnl, bool) or not isinstance(prior_pnl, (int, float)):
                prior_pnl = float("nan")
            aggregate_net_pnl = prior_pnl + gross - entry_fee - exit_fee
            closed.model_outcome_pnl = aggregate_net_pnl if closed_qty == position.quantity else None
            self.balance += gross
            # `_deduct_commission` already set `self.equity = self.balance` when
            # the exit fee was charged, BEFORE this gross P&L was credited --
            # leaving the `self.equity` ATTRIBUTE short of `self.balance` by
            # exactly the gross just realised, for one step, until another fill
            # or `_deduct_commission` call touches it again. `get_account_info`
            # / `_snapshot_equity` are unaffected -- they recompute equity fresh
            # from `self.balance` plus live positions' unrealised P&L on every
            # call and never read this attribute. No caller in this repository
            # reads `broker.equity` directly instead (checked); this keeps the
            # attribute correct for anything that does, present or future.
            # `equity` mirrors `balance` in this broker (not a true
            # mark-to-market of other open positions' unrealised P&L -- that
            # convention is unchanged); keep the mirror correct here too.
            self.equity = self.balance
            self._save_balance_to_redis()
            self._persist_trade(
                closed,
                price,
                gross - entry_fee - exit_fee,
                commission=entry_fee + exit_fee,
                exit_mid=reference_mid,
                gross_pnl=gross,
                entry_fee=entry_fee,
                exit_fee=exit_fee,
            )
            if quantity < position.quantity:
                position.model_realized_pnl = aggregate_net_pnl
                position.entry_commission = getattr(position, "entry_commission", 0.0) - entry_fee
                position.quantity -= quantity
                self._save_position(symbol)
                return
            quantity -= position.quantity
            commission -= exit_fee
            del self.positions[symbol]
            if self._redis_state is not None and not self._suspend_redis_writes:
                try:
                    self._redis_state.remove_position(symbol)
                except Exception as exc:
                    self._persistence_failed = True
                    logger.error(
                        "Closed paper position not removed from persistence; refusing paper account: %s",
                        type(exc).__name__,
                    )
                    raise RuntimeError("Paper position persistence failed") from exc
            if quantity <= 0:
                return

        if symbol in self.positions:
            # Update existing position
            position = self.positions[symbol]
            # Multiple opening orders have no single tracker identity.
            position.id = ""

            total_quantity = position.quantity + quantity
            if total_quantity <= 0:
                return
            avg_price = (position.entry_price * position.quantity + price * quantity) / total_quantity

            position.quantity = total_quantity
            position.entry_price = avg_price
            position.entry_commission = getattr(position, "entry_commission", 0.0) + commission
            if reference_mid is not None and getattr(position, "entry_mid", None) is None:
                position.entry_mid = reference_mid
            if getattr(position, "model_version", None) != model_version:
                position.model_version = None  # mixed/unattributed entries stay unmeasured
            # Update SL/TP when explicitly provided
            if stop_loss is not None:
                position.stop_loss = stop_loss
            if take_profit is not None:
                position.take_profit = take_profit
        else:
            # Create new position
            self.positions[symbol] = Position(
                id=order_id or "",
                symbol=symbol,
                side=position_side,
                quantity=quantity,
                entry_price=price,
                current_price=price,
                unrealized_pnl=0.0,
                stop_loss=stop_loss,
                take_profit=take_profit,
                timestamp=datetime.now(UTC),
            )
            self.positions[symbol].entry_commission = commission
            self.positions[symbol].entry_mid = reference_mid
            self.positions[symbol].model_version = (
                model_version
                if isinstance(model_version, str)
                and model_version.strip()
                and model_version.lower() not in {"unknown", "none", "fallback"}
                else None
            )
            self.positions[symbol].model_realized_pnl = 0.0

        self._save_position(symbol)

    def _save_position(self, symbol: str) -> None:

        # Persist updated/new position to Redis for crash recovery.
        if self._redis_state is not None and not self._suspend_redis_writes:
            try:
                pos = self.positions[symbol]
                self._redis_state.save_position(
                    {
                        "symbol": symbol,
                        "side": pos.side.value,  # type: ignore[union-attr]
                        "quantity": pos.quantity,
                        "entry_price": pos.entry_price,
                        "current_price": pos.current_price,
                        "unrealized_pnl": pos.unrealized_pnl,
                        "realized_pnl": getattr(pos, "realized_pnl", 0.0),
                        "id": getattr(pos, "id", str(uuid.uuid4())),
                        "stop_loss": pos.stop_loss,
                        "take_profit": pos.take_profit,
                        "timestamp": pos.timestamp.isoformat() if pos.timestamp else None,
                        "entry_commission": getattr(pos, "entry_commission", 0.0),
                        "model_version": getattr(pos, "model_version", None),
                        "model_realized_pnl": getattr(pos, "model_realized_pnl", 0.0),
                    }
                )
            except Exception as _rse:
                self._persistence_failed = True
                logger.error("PaperTradingBroker: Redis save_position failed; refusing paper account: %s", _rse)
                raise RuntimeError("Paper position persistence failed") from _rse

    def _sync_model_outcomes(self) -> None:
        """Publish an isolated measured paper view; no live recovery mutation."""
        try:
            from ml.performance_monitor import get_monitor

            get_monitor().replace_paper_outcomes(self._redis_namespace, self._closed_trades)
        except Exception as exc:
            logger.warning("Paper model outcomes unavailable: %s", type(exc).__name__)


def verified_paper_market_entry(broker: Any) -> Any | None:
    """Inspect both order entry points; this does not call or authorize them.

    This cannot defend against arbitrary in-process class or broker mutation.
    """
    from core.live_order_gate import is_paper_broker

    if not is_paper_broker(broker):
        return None
    method = getattr(broker, "place_market_order", None)
    if (
        getattr(method, "__self__", None) is broker
        and getattr(method, "__func__", None) is PaperTradingBroker.place_market_order
    ):
        return method
    return None
