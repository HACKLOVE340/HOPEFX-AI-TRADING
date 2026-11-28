# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""

# ── Module constants ─────────────────────────────────────────────────────────
_HTTP_OK = 200
_DEFAULT_LEVERAGE = 5.0
_MAX_LEVERAGE = 10.0

All Proprietary Firm Broker Integrations
- FTMO
- The5ers
- MyForexFunds
- TopStep

Enterprise-grade implementations with:
- Real-time account metrics
- Risk limit enforcement
- Trade copying
- Performance tracking
- Payout management
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone

UTC = timezone.utc
from enum import Enum
from collections.abc import Callable
from typing import Any, Final

import aiohttp
from brokers.prop_firms.http_errors import require_side, venue_error

logger = logging.getLogger(__name__)


def _require_json_object(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise TypeError("Prop-firm API response must be a JSON object")
    result: dict[str, Any] = {}
    for key, value in data.items():
        if not isinstance(key, str):
            raise TypeError("Prop-firm API response object keys must be strings")
        result[key] = value
    return result


def _parse_dt(ts: str) -> datetime:
    """Parse ISO-8601 timestamp, handling 'Z' suffix on Python 3.10."""
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


# ============ ENUMS & DATA CLASSES ============


#: A wall-clock ceiling on every prop-firm HTTP call, set once on the session.
#:
#: Both clients built their `aiohttp.ClientSession()` with no timeout, and most of their
#: request sites passed no per-call `timeout=` either: measured by parsing the two files,
#: 24 HTTP call sites in total, 7 with their own timeout, 17 with none. Under aiohttp's
#: default `ClientTimeout(total=None)`, a prop
#: firm's API that accepts the TCP connection and then stops responding holds the
#: request open forever. That is not a slow page: an order POST that never returns
#: never reaches its own error handling, so the caller keeps no answer about whether the
#: venue took the trade, and in `all_brokers.py` the intent has already been journalled
#: with a client_order_id the reconciliation path will not resolve for a hung request.
#:
#: 30 s total, 10 s to connect — the same ceiling the 7 sites that did set a timeout
#: chose, so nothing that works today can start failing, and the ones that could hang
#: now fail into the `logger.error(...); raise` that already wraps them.
#: Override with PROP_FIRM_HTTP_TIMEOUT_S if a venue needs longer for a bulk endpoint.
_REQUEST_TIMEOUT_S = float(os.getenv("PROP_FIRM_HTTP_TIMEOUT_S", "30"))
_CONNECT_TIMEOUT_S = float(os.getenv("PROP_FIRM_HTTP_CONNECT_TIMEOUT_S", "10"))


#: One object for both the session and the per-request overrides, so a bulk endpoint
#: that needs its own ceiling says so at the call site and nothing else silently keeps
#: the 30 s literal this replaces.
_REQUEST_TIMEOUT: Final = aiohttp.ClientTimeout(total=_REQUEST_TIMEOUT_S, connect=_CONNECT_TIMEOUT_S)


def _client_session(**kwargs: Any) -> aiohttp.ClientSession:
    """An `aiohttp.ClientSession` that cannot hang; a caller may still pick its own ceiling.

    `timeout=` is passed as an explicit keyword — not injected into **kwargs — so the
    check in `tests/unit/test_prop_firm_http_timeout.py` can see it in the parse tree
    instead of having to trust a `setdefault` three lines up. A request that genuinely
    needs longer (a bulk export) passes its own `timeout=` and is respected.
    """
    timeout = kwargs.pop("timeout", None) or aiohttp.ClientTimeout(
        total=_REQUEST_TIMEOUT_S, connect=_CONNECT_TIMEOUT_S
    )
    return aiohttp.ClientSession(timeout=timeout, **kwargs)

class PropFirmType(Enum):
    """Prop firm type"""

    FTMO = "ftmo"
    THE5ERS = "the5ers"
    MYFOREXFUNDS = "myforexfunds"
    TOPSTEP = "topstep"


class TradingPhase(Enum):
    """Trading phases"""

    CHALLENGE = "challenge"
    VERIFICATION = "verification"
    FUNDED = "funded"
    PROFIT_SHARING = "profit_sharing"


class AccountStatus(Enum):
    """Account status"""

    ACTIVE = "active"
    SUSPENDED = "suspended"
    CLOSED = "closed"
    LIQUIDATED = "liquidated"
    PASSED = "passed"


@dataclass
class PropFirmMetrics:
    """Common metrics across all prop firms"""

    account_id: str
    firm_type: PropFirmType
    account_balance: float
    equity: float
    used_margin: float
    available_margin: float
    profit_loss: float
    profit_loss_percentage: float
    daily_drawdown: float
    daily_drawdown_percentage: float
    monthly_drawdown: float
    monthly_drawdown_percentage: float
    remaining_days: int
    trading_phase: TradingPhase
    trades_completed: int
    win_rate: float
    largest_win: float
    largest_loss: float
    consecutive_losses: int
    max_consecutive_losses: int
    account_status: AccountStatus
    daily_loss_limit: float
    remaining_daily_loss: float
    monthly_loss_limit: float
    remaining_monthly_loss: float
    leverage: int = 100
    last_update: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class PropFirmTrade:
    """Trade record from prop firm"""

    trade_id: str
    symbol: str
    side: str  # BUY/SELL
    entry_price: float
    exit_price: float | None = None
    quantity: float = 0.0
    pnl: float = 0.0
    pnl_percentage: float = 0.0
    entry_time: datetime = field(default_factory=lambda: datetime.now(UTC))
    exit_time: datetime | None = None
    duration_seconds: int = 0
    status: str = "open"  # open, closed, cancelled


@dataclass
class RiskLimits:
    """Risk limits for prop firm"""

    daily_loss_limit: float
    monthly_loss_limit: float
    max_drawdown_percentage: float
    max_consecutive_losses: int
    max_position_size: float
    min_days_required: int


# ============ BASE PROP FIRM BROKER ============


class BasePropFirmBroker(ABC):
    """
    Abstract base class for all prop firm broker integrations.

    Subclasses must implement all five abstract methods.  Using ABC +
    @abstractmethod means a subclass that omits any method raises TypeError
    at instantiation time rather than at the first runtime call.
    """

    def __init__(
        self,
        api_key: str,
        secret_key: str,
        account_id: str,
        firm_type: PropFirmType,
    ) -> None:
        self.api_key = api_key
        self.secret_key = secret_key
        self.account_id = account_id
        self.firm_type = firm_type
        self.session: aiohttp.ClientSession | None = None

    async def __aenter__(self) -> BasePropFirmBroker:
        self.session = _client_session()
        return self

    async def __aexit__(self, *args: Any) -> None:
        if self.session:
            await self.session.close()

    @abstractmethod
    async def get_metrics(self) -> PropFirmMetrics:
        """Return current account metrics from the prop firm API."""

    @abstractmethod
    async def place_order(
        self,
        symbol: str,
        side: str,
        quantity: float,
        order_type: str = "MARKET",
        price: float | None = None,
        stop_loss: float | None = None,
        take_profit: float | None = None,
    ) -> dict[str, Any]:
        """Place an order and return the broker's response dict."""

    @abstractmethod
    async def close_trade(self, trade_id: str) -> dict[str, Any]:
        """Close an open trade by ID and return the broker's response dict."""

    @abstractmethod
    async def get_open_trades(self) -> list[PropFirmTrade]:
        """Return all currently open trades."""

    @abstractmethod
    async def get_trade_history(self, limit: int = 100) -> list[PropFirmTrade]:
        """Return the most recent closed trades, newest first."""

    async def check_risk_violations(self) -> tuple[bool, str | None]:
        """Check for risk limit violations"""
        metrics = await self.get_metrics()

        if metrics.remaining_daily_loss <= 0:
            return True, "Daily loss limit exceeded"

        if metrics.remaining_monthly_loss <= 0:
            return True, "Monthly loss limit exceeded"

        if metrics.daily_drawdown_percentage >= 5.0:
            return True, "Maximum daily drawdown exceeded"

        if metrics.monthly_drawdown_percentage >= 10.0:
            return True, "Maximum monthly drawdown exceeded"

        return False, None


# ============ FTMO BROKER IMPLEMENTATION ============


class FTMOBroker(BasePropFirmBroker):
    """FTMO Proprietary Firm Integration"""

    BASE_URL = "https://api.ftmo.com/v1"
    SANDBOX_URL = "https://sandbox.ftmo.com/v1"

    def __init__(
        self,
        api_key: str,
        secret_key: str,
        account_id: str,
        sandbox: bool = False,
    ):
        super().__init__(api_key, secret_key, account_id, PropFirmType.FTMO)
        self.base_url = self.SANDBOX_URL if sandbox else self.BASE_URL
        self._nonce = 0
        self._rate_limit_remaining = 1000

    def _generate_signature(
        self,
        method: str,
        endpoint: str,
        data: dict[str, Any] | None = None,
    ) -> dict[str, str]:
        """Generate FTMO API signature"""
        timestamp = str(int(datetime.now(UTC).timestamp() * 1000))
        self._nonce += 1

        sig_string = f"{method.upper()}{endpoint}{timestamp}{self._nonce}"
        if data:
            sig_string += json.dumps(data, sort_keys=True)

        signature = hmac.new(
            self.secret_key.encode(),
            sig_string.encode(),
            hashlib.sha256,
        ).hexdigest()

        return {
            "Authorization": f"FTMO {self.api_key}:{signature}",
            "X-FTMO-TIMESTAMP": timestamp,
            "X-FTMO-NONCE": str(self._nonce),
            "Content-Type": "application/json",
        }

    async def get_metrics(self) -> PropFirmMetrics:
        """Get FTMO account metrics"""
        if not self.session:
            raise RuntimeError("Session not initialized. Use async context manager.")

        endpoint = f"/accounts/{self.account_id}/metrics"
        headers = self._generate_signature("GET", endpoint)

        try:
            async with self.session.get(
                f"{self.base_url}{endpoint}",
                headers=headers,
                timeout=_REQUEST_TIMEOUT,
            ) as resp:
                if resp.status != 200:
                    raise await venue_error(resp)

                data = await resp.json()

                # Update rate limit
                self._rate_limit_remaining = int(
                    resp.headers.get(
                        "X-RateLimit-Remaining",
                        self._rate_limit_remaining,
                    ),
                )

                return PropFirmMetrics(
                    account_id=self.account_id,
                    firm_type=PropFirmType.FTMO,
                    account_balance=float(data.get("accountBalance", 0)),
                    equity=float(data.get("equity", 0)),
                    used_margin=float(data.get("usedMargin", 0)),
                    available_margin=float(data.get("availableMargin", 0)),
                    profit_loss=float(data.get("profitLoss", 0)),
                    profit_loss_percentage=float(data.get("profitLossPercentage", 0)),
                    daily_drawdown=float(data.get("dailyDrawdown", 0)),
                    daily_drawdown_percentage=float(
                        data.get("dailyDrawdownPercentage", 0),
                    ),
                    monthly_drawdown=float(data.get("monthlyDrawdown", 0)),
                    monthly_drawdown_percentage=float(
                        data.get("monthlyDrawdownPercentage", 0),
                    ),
                    remaining_days=int(data.get("remainingDays", 0)),
                    trading_phase=TradingPhase(data.get("phase", "challenge")),
                    trades_completed=int(data.get("tradesCompleted", 0)),
                    win_rate=float(data.get("winRate", 0)),
                    largest_win=float(data.get("largestWin", 0)),
                    largest_loss=float(data.get("largestLoss", 0)),
                    consecutive_losses=int(data.get("consecutiveLosses", 0)),
                    max_consecutive_losses=int(data.get("maxConsecutiveLosses", 3)),
                    account_status=AccountStatus(data.get("status", "active")),
                    daily_loss_limit=float(data.get("dailyLossLimit", 0)),
                    remaining_daily_loss=float(data.get("remainingDailyLoss", 0)),
                    monthly_loss_limit=float(data.get("monthlyLossLimit", 0)),
                    remaining_monthly_loss=float(data.get("remainingMonthlyLoss", 0)),
                )

        except TimeoutError:
            logger.error("FTMO API timeout")
            raise RuntimeError("FTMO API request timed out") from None
        except Exception as e:
            logger.error("Failed to fetch FTMO metrics: %s", e)

            raise

    async def place_order(
        self,
        symbol: str,
        side: str,
        quantity: float,
        order_type: str = "MARKET",
        price: float | None = None,
        stop_loss: float | None = None,
        take_profit: float | None = None,
    ) -> dict[str, Any]:
        """Place order on FTMO with risk checks"""
        # The venue's own direction token, checked before the request exists.
        # See brokers/prop_firms/http_errors.require_side — an unrecognised direction
        # must be a refusal here, not a field the API decides what to do with.
        side = require_side(side, venue="FTMO")

        if not self.session:
            raise RuntimeError("Session not initialized")

        # Check risk limits first
        is_violated, reason = await self.check_risk_violations()
        if is_violated:
            raise ValueError(f"Risk violation: {reason}")

        # Validate risk
        metrics = await self.get_metrics()
        if stop_loss:
            potential_loss = quantity * abs(price - stop_loss) if price else 0
            if potential_loss > metrics.remaining_daily_loss:
                raise ValueError(
                    f"Order size exceeds daily loss limit. Max allowed: {metrics.remaining_daily_loss}",
                )

        endpoint = f"/accounts/{self.account_id}/orders"
        payload = {
            "symbol": symbol,
            "orderType": order_type,
            "side": side,
            "quantity": quantity,
            "price": price,
            "stopLoss": stop_loss,
            "takeProfit": take_profit,
        }

        headers = self._generate_signature("POST", endpoint, payload)

        try:
            async with self.session.post(
                f"{self.base_url}{endpoint}",
                headers=headers,
                json=payload,
                timeout=_REQUEST_TIMEOUT,
            ) as resp:
                if resp.status not in [200, 201]:
                    raise await venue_error(resp)

                return _require_json_object(await resp.json())

        except Exception as e:
            logger.error("Failed to place FTMO order: %s", e)

            raise

    async def get_open_trades(self) -> list[PropFirmTrade]:
        """Get open trades"""
        if not self.session:
            raise RuntimeError("Session not initialized")

        endpoint = f"/accounts/{self.account_id}/trades/open"
        headers = self._generate_signature("GET", endpoint)

        try:
            async with self.session.get(
                f"{self.base_url}{endpoint}",
                headers=headers,
            ) as resp:
                if resp.status != 200:
                    raise await venue_error(resp)

                data = await resp.json()
                trades = []

                for t in data.get("trades", []):
                    trade = PropFirmTrade(
                        trade_id=t["tradeId"],
                        symbol=t["symbol"],
                        side=t["side"],
                        entry_price=float(t["entryPrice"]),
                        quantity=float(t["quantity"]),
                        entry_time=_parse_dt(t["entryTime"]),
                        status="open",
                    )
                    trades.append(trade)

                return trades

        except Exception as e:
            logger.error("Failed to fetch FTMO open trades: %s", e)

            raise

    async def close_trade(self, trade_id: str) -> dict[str, Any]:
        """Close specific trade"""
        if not self.session:
            raise RuntimeError("Session not initialized")

        endpoint = f"/accounts/{self.account_id}/trades/{trade_id}/close"
        headers = self._generate_signature("POST", endpoint)

        try:
            async with self.session.post(
                f"{self.base_url}{endpoint}",
                headers=headers,
            ) as resp:
                if resp.status not in [200, 201]:
                    raise await venue_error(resp)

                return _require_json_object(await resp.json())

        except Exception as e:
            logger.error("Failed to close FTMO trade: %s", e)

            raise

    async def get_trade_history(self, limit: int = 100) -> list[PropFirmTrade]:
        """Get closed trades history"""
        if not self.session:
            raise RuntimeError("Session not initialized")

        endpoint = f"/accounts/{self.account_id}/trades/closed"
        headers = self._generate_signature("GET", endpoint)

        try:
            async with self.session.get(
                f"{self.base_url}{endpoint}",
                headers=headers,
                params={"limit": limit},
            ) as resp:
                if resp.status != 200:
                    raise await venue_error(resp)

                data = await resp.json()
                trades = []

                for t in data.get("trades", []):
                    trade = PropFirmTrade(
                        trade_id=t["tradeId"],
                        symbol=t["symbol"],
                        side=t["side"],
                        entry_price=float(t["entryPrice"]),
                        exit_price=float(t.get("exitPrice", 0)),
                        quantity=float(t["quantity"]),
                        pnl=float(t.get("pnl", 0)),
                        pnl_percentage=float(t.get("pnlPercentage", 0)),
                        entry_time=_parse_dt(t["entryTime"]),
                        exit_time=_parse_dt(t["exitTime"]) if t.get("exitTime") else None,
                        status="closed",
                    )
                    trades.append(trade)

                return trades

        except Exception as e:
            logger.error("Failed to fetch FTMO trade history: %s", e)

            raise


# ============ THE5ERS BROKER IMPLEMENTATION ============


class The5ersBroker(BasePropFirmBroker):
    """The5ers Proprietary Firm Integration"""

    BASE_URL = "https://api.the5ers.com/v1"
    SANDBOX_URL = "https://sandbox.the5ers.com/v1"

    def __init__(
        self,
        api_key: str,
        secret_key: str,
        account_id: str,
        sandbox: bool = False,
    ):
        super().__init__(api_key, secret_key, account_id, PropFirmType.THE5ERS)
        self.base_url = self.SANDBOX_URL if sandbox else self.BASE_URL

    async def get_metrics(self) -> PropFirmMetrics:
        """Get The5ers account metrics"""
        if not self.session:
            raise RuntimeError("Session not initialized")

        endpoint = f"/accounts/{self.account_id}"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        try:
            async with self.session.get(
                f"{self.base_url}{endpoint}",
                headers=headers,
                timeout=_REQUEST_TIMEOUT,
            ) as resp:
                if resp.status != 200:
                    raise RuntimeError(f"The5ers API error: {await resp.text()}")

                data = await resp.json()

                return PropFirmMetrics(
                    account_id=self.account_id,
                    firm_type=PropFirmType.THE5ERS,
                    account_balance=float(data.get("balance", 0)),
                    equity=float(data.get("equity", 0)),
                    used_margin=float(data.get("usedMargin", 0)),
                    available_margin=float(data.get("availableMargin", 0)),
                    profit_loss=float(data.get("profitLoss", 0)),
                    profit_loss_percentage=float(data.get("profitLossPercent", 0)),
                    daily_drawdown=float(data.get("dailyDD", 0)),
                    daily_drawdown_percentage=float(data.get("dailyDDPercent", 0)),
                    monthly_drawdown=float(data.get("monthlyDD", 0)),
                    monthly_drawdown_percentage=float(data.get("monthlyDDPercent", 0)),
                    remaining_days=int(data.get("daysRemaining", 0)),
                    trading_phase=TradingPhase(data.get("phase", "challenge")),
                    trades_completed=int(data.get("totalTrades", 0)),
                    win_rate=float(data.get("winRate", 0)) / 100,
                    largest_win=float(data.get("bestTrade", 0)),
                    largest_loss=float(data.get("worstTrade", 0)),
                    consecutive_losses=int(data.get("consecutiveLosses", 0)),
                    max_consecutive_losses=5,
                    account_status=AccountStatus(data.get("status", "active")),
                    daily_loss_limit=float(data.get("dailyLimit", 0)),
                    remaining_daily_loss=float(data.get("remainingDaily", 0)),
                    monthly_loss_limit=float(data.get("monthlyLimit", 0)),
                    remaining_monthly_loss=float(data.get("remainingMonthly", 0)),
                )

        except Exception as e:
            logger.error("Failed to fetch The5ers metrics: %s", e)

            raise

    async def place_order(
        self,
        symbol: str,
        side: str,
        quantity: float,
        order_type: str = "MARKET",
        price: float | None = None,
        stop_loss: float | None = None,
        take_profit: float | None = None,
    ) -> dict[str, Any]:
        """Place order on The5ers"""
        # The venue's own direction token, checked before the request exists.
        # See brokers/prop_firms/http_errors.require_side — an unrecognised direction
        # must be a refusal here, not a field the API decides what to do with.
        side = require_side(side, venue="The5ers")

        if not self.session:
            raise RuntimeError("Session not initialized")

        is_violated, reason = await self.check_risk_violations()
        if is_violated:
            raise ValueError(f"Risk violation: {reason}")

        endpoint = f"/accounts/{self.account_id}/orders"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        payload = {
            "instrument": symbol,
            "direction": side,
            "volume": quantity,
            "orderType": order_type,
            "price": price,
            "sl": stop_loss,
            "tp": take_profit,
        }

        try:
            async with self.session.post(
                f"{self.base_url}{endpoint}",
                headers=headers,
                json=payload,
            ) as resp:
                if resp.status not in [200, 201]:
                    raise await venue_error(resp)

                return _require_json_object(await resp.json())

        except Exception as e:
            logger.error("Failed to place The5ers order: %s", e)

            raise

    async def get_open_trades(self) -> list[PropFirmTrade]:
        """Get open trades on The5ers"""
        if not self.session:
            raise RuntimeError("Session not initialized")

        endpoint = f"/accounts/{self.account_id}/positions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        try:
            async with self.session.get(
                f"{self.base_url}{endpoint}",
                headers=headers,
            ) as resp:
                if resp.status != 200:
                    raise await venue_error(resp)

                data = await resp.json()
                trades = []

                for pos in data.get("positions", []):
                    trade = PropFirmTrade(
                        trade_id=pos["positionId"],
                        symbol=pos["instrument"],
                        side=pos["direction"],
                        entry_price=float(pos["openPrice"]),
                        quantity=float(pos["volume"]),
                        entry_time=_parse_dt(pos["openTime"]),
                        status="open",
                    )
                    trades.append(trade)

                return trades

        except Exception as e:
            logger.error("Failed to fetch The5ers positions: %s", e)

            raise

    async def close_trade(self, trade_id: str) -> dict[str, Any]:
        """Close position on The5ers"""
        if not self.session:
            raise RuntimeError("Session not initialized")

        endpoint = f"/accounts/{self.account_id}/positions/{trade_id}/close"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        try:
            async with self.session.post(
                f"{self.base_url}{endpoint}",
                headers=headers,
            ) as resp:
                if resp.status not in [200, 201]:
                    raise await venue_error(resp)

                return _require_json_object(await resp.json())

        except Exception as e:
            logger.error("Failed to close The5ers position: %s", e)

            raise

    async def get_trade_history(self, limit: int = 100) -> list[PropFirmTrade]:
        """Get trade history from The5ers"""
        if not self.session:
            raise RuntimeError("Session not initialized")

        endpoint = f"/accounts/{self.account_id}/history"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        try:
            async with self.session.get(
                f"{self.base_url}{endpoint}",
                headers=headers,
                params={"limit": limit},
            ) as resp:
                if resp.status != 200:
                    raise await venue_error(resp)

                data = await resp.json()
                trades = []

                for t in data.get("trades", []):
                    trade = PropFirmTrade(
                        trade_id=t["tradeId"],
                        symbol=t["instrument"],
                        side=t["direction"],
                        entry_price=float(t["openPrice"]),
                        exit_price=float(t.get("closePrice", 0)),
                        quantity=float(t["volume"]),
                        pnl=float(t.get("pnl", 0)),
                        entry_time=_parse_dt(t["openTime"]),
                        exit_time=_parse_dt(t["closeTime"]) if t.get("closeTime") else None,
                        status="closed",
                    )
                    trades.append(trade)

                return trades

        except Exception as e:
            logger.error("Failed to fetch The5ers history: %s", e)

            raise


# ============ MYFOREXFUNDS BROKER IMPLEMENTATION ============


class MyForexFundsBroker(BasePropFirmBroker):
    """MyForexFunds Proprietary Firm Integration"""

    BASE_URL = "https://api.myforexfunds.com/v1"
    SANDBOX_URL = "https://sandbox.myforexfunds.com/v1"

    def __init__(
        self,
        api_key: str,
        secret_key: str,
        account_id: str,
        sandbox: bool = False,
    ):
        super().__init__(api_key, secret_key, account_id, PropFirmType.MYFOREXFUNDS)
        self.base_url = self.SANDBOX_URL if sandbox else self.BASE_URL
        self.secret_key = secret_key

    def _get_headers(self) -> dict[str, str]:
        """Get authenticated headers"""
        return {
            "Authorization": f"ApiKey {self.api_key}",
            "X-Secret-Key": self.secret_key,
            "Content-Type": "application/json",
        }

    async def get_metrics(self) -> PropFirmMetrics:
        """Get MyForexFunds account metrics"""
        if not self.session:
            raise RuntimeError("Session not initialized")

        endpoint = f"/traders/{self.account_id}/account"
        headers = self._get_headers()

        try:
            async with self.session.get(
                f"{self.base_url}{endpoint}",
                headers=headers,
                timeout=_REQUEST_TIMEOUT,
            ) as resp:
                if resp.status != 200:
                    raise RuntimeError(f"MyForexFunds API error: {await resp.text()}")

                data = await resp.json()

                return PropFirmMetrics(
                    account_id=self.account_id,
                    firm_type=PropFirmType.MYFOREXFUNDS,
                    account_balance=float(data.get("balance", 0)),
                    equity=float(data.get("equity", 0)),
                    used_margin=float(data.get("marginUsed", 0)),
                    available_margin=float(data.get("marginAvailable", 0)),
                    profit_loss=float(data.get("profit", 0)),
                    profit_loss_percentage=float(data.get("profitPercent", 0)),
                    daily_drawdown=float(data.get("dailyLoss", 0)),
                    daily_drawdown_percentage=float(data.get("dailyLossPercent", 0)),
                    monthly_drawdown=float(data.get("monthlyLoss", 0)),
                    monthly_drawdown_percentage=float(
                        data.get("monthlyLossPercent", 0),
                    ),
                    remaining_days=int(data.get("daysLeft", 0)),
                    trading_phase=TradingPhase(data.get("level", "challenge")),
                    trades_completed=int(data.get("closedTrades", 0)),
                    win_rate=float(data.get("winPercent", 0)) / 100,
                    largest_win=float(data.get("maxProfit", 0)),
                    largest_loss=float(data.get("maxLoss", 0)),
                    consecutive_losses=int(data.get("losingStreak", 0)),
                    max_consecutive_losses=4,
                    account_status=AccountStatus(data.get("status", "active")),
                    daily_loss_limit=float(data.get("dailyLossLimit", 0)),
                    remaining_daily_loss=float(data.get("remainingDailyLoss", 0)),
                    monthly_loss_limit=float(data.get("monthlyLossLimit", 0)),
                    remaining_monthly_loss=float(data.get("remainingMonthlyLoss", 0)),
                )

        except Exception as e:
            logger.error("Failed to fetch MyForexFunds metrics: %s", e)

            raise

    async def place_order(
        self,
        symbol: str,
        side: str,
        quantity: float,
        order_type: str = "MARKET",
        price: float | None = None,
        stop_loss: float | None = None,
        take_profit: float | None = None,
    ) -> dict[str, Any]:
        """Place order on MyForexFunds"""
        # The venue's own direction token, checked before the request exists.
        # See brokers/prop_firms/http_errors.require_side — an unrecognised direction
        # must be a refusal here, not a field the API decides what to do with.
        side = require_side(side, venue="MyForexFunds")

        if not self.session:
            raise RuntimeError("Session not initialized")

        is_violated, reason = await self.check_risk_violations()
        if is_violated:
            raise ValueError(f"Risk violation: {reason}")

        endpoint = f"/traders/{self.account_id}/orders"
        headers = self._get_headers()

        payload = {
            "pair": symbol,
            "action": side,
            "lots": quantity,
            "type": order_type,
            "price": price,
            "sl": stop_loss,
            "tp": take_profit,
        }

        try:
            async with self.session.post(
                f"{self.base_url}{endpoint}",
                headers=headers,
                json=payload,
            ) as resp:
                if resp.status not in [200, 201]:
                    raise await venue_error(resp)

                return _require_json_object(await resp.json())

        except Exception as e:
            logger.error("Failed to place MyForexFunds order: %s", e)

            raise

    async def get_open_trades(self) -> list[PropFirmTrade]:
        """Get open trades on MyForexFunds"""
        if not self.session:
            raise RuntimeError("Session not initialized")

        endpoint = f"/traders/{self.account_id}/trades/open"
        headers = self._get_headers()

        try:
            async with self.session.get(
                f"{self.base_url}{endpoint}",
                headers=headers,
            ) as resp:
                if resp.status != 200:
                    raise await venue_error(resp)

                data = await resp.json()
                trades = []

                for t in data.get("openTrades", []):
                    trade = PropFirmTrade(
                        trade_id=str(t["id"]),
                        symbol=t["pair"],
                        side=t["action"],
                        entry_price=float(t["openPrice"]),
                        quantity=float(t["lots"]),
                        entry_time=_parse_dt(t["openTime"]),
                        status="open",
                    )
                    trades.append(trade)

                return trades

        except Exception as e:
            logger.error("Failed to fetch MyForexFunds trades: %s", e)

            raise

    async def close_trade(self, trade_id: str) -> dict[str, Any]:
        """Close trade on MyForexFunds"""
        if not self.session:
            raise RuntimeError("Session not initialized")

        endpoint = f"/traders/{self.account_id}/trades/{trade_id}/close"
        headers = self._get_headers()

        try:
            async with self.session.post(
                f"{self.base_url}{endpoint}",
                headers=headers,
            ) as resp:
                if resp.status not in [200, 201]:
                    raise await venue_error(resp)

                return _require_json_object(await resp.json())

        except Exception as e:
            logger.error("Failed to close MyForexFunds trade: %s", e)

            raise

    async def get_trade_history(self, limit: int = 100) -> list[PropFirmTrade]:
        """Get trade history from MyForexFunds"""
        if not self.session:
            raise RuntimeError("Session not initialized")

        endpoint = f"/traders/{self.account_id}/trades/closed"
        headers = self._get_headers()

        try:
            async with self.session.get(
                f"{self.base_url}{endpoint}",
                headers=headers,
                params={"limit": limit},
            ) as resp:
                if resp.status != 200:
                    raise await venue_error(resp)

                data = await resp.json()
                trades = []

                for t in data.get("closedTrades", []):
                    trade = PropFirmTrade(
                        trade_id=str(t["id"]),
                        symbol=t["pair"],
                        side=t["action"],
                        entry_price=float(t["openPrice"]),
                        exit_price=float(t.get("closePrice", 0)),
                        quantity=float(t["lots"]),
                        pnl=float(t.get("profit", 0)),
                        pnl_percentage=float(t.get("profitPercent", 0)),
                        entry_time=_parse_dt(t["openTime"]),
                        exit_time=_parse_dt(t["closeTime"]) if t.get("closeTime") else None,
                        status="closed",
                    )
                    trades.append(trade)

                return trades

        except Exception as e:
            logger.error("Failed to fetch MyForexFunds history: %s", e)

            raise


# ============ TOPSTEP BROKER IMPLEMENTATION ============


def _whole_contracts(quantity: float) -> int:
    """Whole contracts, rounded toward zero; refuse a size that truncates to zero.

    ``int(quantity)`` sent 0 contracts for 0.4. Same shape as
    ``brokers.oanda._units`` (ca7769831): Decimal from ``str()``, ROUND_DOWN,
    ValueError for zero, non-numbers and non-finite values.
    """
    from decimal import ROUND_DOWN, Decimal, InvalidOperation

    if isinstance(quantity, bool) or not isinstance(quantity, int | float | Decimal):
        raise ValueError(f"Quantity {quantity!r} is not a number; refusing to send it")
    try:
        requested = Decimal(str(quantity))
    except InvalidOperation as exc:
        raise ValueError(f"Quantity {quantity!r} is not a number") from exc
    if not requested.is_finite():
        raise ValueError(f"Quantity {quantity!r} is not finite; refusing to send it")
    if requested < 0:
        raise ValueError(f"Quantity {quantity!r} is negative; the side is the order's action, not its sign")
    whole = int(requested.quantize(Decimal(1), rounding=ROUND_DOWN))
    if whole == 0:
        raise ValueError(
            f"Quantity {quantity} rounds to 0 contracts (rounded toward zero, never up); "
            "the order is refused rather than sent at a size it was not sized for."
        )
    return whole


class TopStepBroker(BasePropFirmBroker):
    """TopStep Trader Proprietary Firm Integration"""

    BASE_URL = "https://api.topsteptrader.com/v2"
    SANDBOX_URL = "https://sandbox.topsteptrader.com/v2"

    def __init__(
        self,
        api_key: str,
        secret_key: str,
        account_id: str,
        sandbox: bool = False,
    ):
        super().__init__(api_key, secret_key, account_id, PropFirmType.TOPSTEP)
        self.base_url = self.SANDBOX_URL if sandbox else self.BASE_URL
        self.secret_key = secret_key

    def _get_headers(self) -> dict[str, str]:
        """Get authenticated headers"""
        # TopStep uses OAuth2 or API key
        return {
            "Authorization": f"Bearer {self.api_key}",
            "X-API-Key": self.secret_key,
            "Content-Type": "application/json",
        }

    async def get_metrics(self) -> PropFirmMetrics:
        """Get TopStep account metrics"""
        if not self.session:
            raise RuntimeError("Session not initialized")

        endpoint = f"/accounts/{self.account_id}/summary"
        headers = self._get_headers()

        try:
            async with self.session.get(
                f"{self.base_url}{endpoint}",
                headers=headers,
                timeout=_REQUEST_TIMEOUT,
            ) as resp:
                if resp.status != 200:
                    raise RuntimeError(f"TopStep API error: {await resp.text()}")

                data = await resp.json()

                return PropFirmMetrics(
                    account_id=self.account_id,
                    firm_type=PropFirmType.TOPSTEP,
                    account_balance=float(data.get("cash", 0)),
                    equity=float(data.get("totalValue", 0)),
                    used_margin=float(data.get("marginUsed", 0)),
                    available_margin=float(data.get("buyingPower", 0)),
                    profit_loss=float(data.get("netProfit", 0)),
                    profit_loss_percentage=float(data.get("returnPercent", 0)),
                    daily_drawdown=float(data.get("dailyDrawdown", 0)),
                    daily_drawdown_percentage=float(
                        data.get("dailyDrawdownPercent", 0),
                    ),
                    monthly_drawdown=float(data.get("monthDrawdown", 0)),
                    monthly_drawdown_percentage=float(
                        data.get("monthDrawdownPercent", 0),
                    ),
                    remaining_days=int(data.get("daysRemaining", 0)),
                    trading_phase=TradingPhase(data.get("phase", "challenge")),
                    trades_completed=int(data.get("totalTrades", 0)),
                    win_rate=float(data.get("winRate", 0)) / 100,
                    largest_win=float(data.get("largestWin", 0)),
                    largest_loss=float(data.get("largestLoss", 0)),
                    consecutive_losses=int(data.get("consecutiveLosses", 0)),
                    max_consecutive_losses=6,
                    account_status=AccountStatus(data.get("status", "active")),
                    daily_loss_limit=float(data.get("dailyLossLimit", 0)),
                    remaining_daily_loss=float(data.get("remainingDailyLimit", 0)),
                    monthly_loss_limit=float(data.get("monthLossLimit", 0)),
                    remaining_monthly_loss=float(data.get("remainingMonthLimit", 0)),
                )

        except Exception as e:
            logger.error("Failed to fetch TopStep metrics: %s", e)

            raise

    async def place_order(
        self,
        symbol: str,
        side: str,
        quantity: float,
        order_type: str = "MARKET",
        price: float | None = None,
        stop_loss: float | None = None,
        take_profit: float | None = None,
    ) -> dict[str, Any]:
        """Place order on TopStep"""
        # The venue's own direction token, checked before the request exists.
        # See brokers/prop_firms/http_errors.require_side — an unrecognised direction
        # must be a refusal here, not a field the API decides what to do with.
        side = require_side(side, venue="TopStep")

        if not self.session:
            raise RuntimeError("Session not initialized")

        is_violated, reason = await self.check_risk_violations()
        if is_violated:
            raise ValueError(f"Risk violation: {reason}")

        endpoint = f"/accounts/{self.account_id}/orders"
        headers = self._get_headers()

        payload = {
            "symbol": symbol,
            "action": side,
            "quantity": _whole_contracts(quantity),
            "orderType": order_type,
            "limitPrice": price,
            "stopPrice": stop_loss,
            "profitTarget": take_profit,
        }

        try:
            async with self.session.post(
                f"{self.base_url}{endpoint}",
                headers=headers,
                json=payload,
            ) as resp:
                if resp.status not in [200, 201]:
                    raise await venue_error(resp)

                return _require_json_object(await resp.json())

        except Exception as e:
            logger.error("Failed to place TopStep order: %s", e)

            raise

    async def get_open_trades(self) -> list[PropFirmTrade]:
        """Get open positions on TopStep"""
        if not self.session:
            raise RuntimeError("Session not initialized")

        endpoint = f"/accounts/{self.account_id}/positions"
        headers = self._get_headers()

        try:
            async with self.session.get(
                f"{self.base_url}{endpoint}",
                headers=headers,
            ) as resp:
                if resp.status != 200:
                    raise await venue_error(resp)

                data = await resp.json()
                trades = []

                for pos in data.get("positions", []):
                    trade = PropFirmTrade(
                        trade_id=str(pos["id"]),
                        symbol=pos["symbol"],
                        side=pos["action"],
                        entry_price=float(pos["averagePrice"]),
                        quantity=float(pos["quantity"]),
                        entry_time=_parse_dt(pos["openTime"]),
                        status="open",
                    )
                    trades.append(trade)

                return trades

        except Exception as e:
            logger.error("Failed to fetch TopStep positions: %s", e)

            raise

    async def close_trade(self, trade_id: str) -> dict[str, Any]:
        """Close position on TopStep"""
        if not self.session:
            raise RuntimeError("Session not initialized")

        endpoint = f"/accounts/{self.account_id}/positions/{trade_id}/close"
        headers = self._get_headers()

        try:
            async with self.session.post(
                f"{self.base_url}{endpoint}",
                headers=headers,
            ) as resp:
                if resp.status not in [200, 201]:
                    raise await venue_error(resp)

                return _require_json_object(await resp.json())

        except Exception as e:
            logger.error("Failed to close TopStep position: %s", e)

            raise

    async def get_trade_history(self, limit: int = 100) -> list[PropFirmTrade]:
        """Get trade history from TopStep"""
        if not self.session:
            raise RuntimeError("Session not initialized")

        endpoint = f"/accounts/{self.account_id}/trades"
        headers = self._get_headers()

        try:
            async with self.session.get(
                f"{self.base_url}{endpoint}",
                headers=headers,
                params={"limit": limit, "status": "closed"},
            ) as resp:
                if resp.status != 200:
                    raise await venue_error(resp)

                data = await resp.json()
                trades = []

                for t in data.get("trades", []):
                    trade = PropFirmTrade(
                        trade_id=str(t["id"]),
                        symbol=t["symbol"],
                        side=t["action"],
                        entry_price=float(t["entryPrice"]),
                        exit_price=float(t.get("exitPrice", 0)),
                        quantity=float(t["quantity"]),
                        pnl=float(t.get("profit", 0)),
                        pnl_percentage=float(t.get("profitPercent", 0)),
                        entry_time=_parse_dt(t["openTime"]),
                        exit_time=_parse_dt(t["closeTime"]) if t.get("closeTime") else None,
                        status="closed",
                    )
                    trades.append(trade)

                return trades

        except Exception as e:
            logger.error("Failed to fetch TopStep history: %s", e)

            raise


# ============ FACTORY CLASS ============


class PropFirmFactory:
    """Factory for creating prop firm broker instances"""

    _brokers: dict[PropFirmType, Callable[[str, str, str, bool], BasePropFirmBroker]] = {
        PropFirmType.FTMO: FTMOBroker,
        PropFirmType.THE5ERS: The5ersBroker,
        PropFirmType.MYFOREXFUNDS: MyForexFundsBroker,
        PropFirmType.TOPSTEP: TopStepBroker,
    }

    @staticmethod
    def create_broker(
        firm_type: PropFirmType,
        api_key: str,
        secret_key: str,
        account_id: str,
        sandbox: bool = False,
    ) -> BasePropFirmBroker:
        """
        Create prop firm broker instance

        Args:
            firm_type: Type of prop firm
            api_key: API key
            secret_key: Secret key
            account_id: Account ID
            sandbox: Use sandbox environment

        Returns:
            Broker instance
        """
        broker_class = PropFirmFactory._brokers.get(firm_type)

        if not broker_class:
            raise ValueError(f"Unknown prop firm type: {firm_type}")

        return broker_class(api_key, secret_key, account_id, sandbox)


# ============ USAGE EXAMPLE ============


async def example_usage() -> None:
    """Example usage of prop firm brokers"""

    # Create FTMO broker — credentials must come from environment variables.
    # Set FTMO_API_KEY, FTMO_SECRET_KEY, FTMO_ACCOUNT_ID before running.
    import os as _os

    ftmo_api_key = _os.environ.get("FTMO_API_KEY")
    ftmo_secret_key = _os.environ.get("FTMO_SECRET_KEY")
    ftmo_account_id = _os.environ.get("FTMO_ACCOUNT_ID")
    if ftmo_api_key is None or ftmo_secret_key is None or ftmo_account_id is None:
        raise ValueError("FTMO_API_KEY, FTMO_SECRET_KEY, and FTMO_ACCOUNT_ID environment variables must be set")

    async with PropFirmFactory.create_broker(
        PropFirmType.FTMO,
        api_key=ftmo_api_key,
        secret_key=ftmo_secret_key,
        account_id=ftmo_account_id,
        sandbox=True,
    ) as broker:
        # Get metrics
        metrics = await broker.get_metrics()
        logger.info("Balance: %s", metrics.account_balance)
        logger.info("Daily P&L: %s", metrics.profit_loss)

        # Check risk
        is_violated, _ = await broker.check_risk_violations()
        if not is_violated:
            # Place order
            result = await broker.place_order(
                symbol="EUR/USD",
                side="BUY",
                quantity=1.0,
                stop_loss=1.0950,
                take_profit=1.1050,
            )
            logger.info("Order placed: %s", result)

        # Get open trades
        trades = await broker.get_open_trades()
        logger.info("Open trades: %d", len(trades))
