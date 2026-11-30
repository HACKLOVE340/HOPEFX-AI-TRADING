# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
brokers/oanda.py
================
OANDA v20 REST broker — ORDER EXECUTION ONLY.

This module handles ONLY:
  - Account info queries
  - Order placement (market, limit, stop)
  - Order cancellation
  - Position queries
  - Fill confirmation

This module NEVER:
  - Returns price data, ticks, bid/ask, or spreads
  - Streams market data
  - Fetches OHLCV candles
  - Provides any market data to the execution pipeline

ALL market data flows exclusively through data_layer.orchestrator.
Any attempt to call get_market_data() or stream_prices() raises
MarketDataForbiddenError to enforce the architectural boundary at runtime.

Region routing
--------------
  practice → api-fxpractice.oanda.com
  live     → api-fxtrade.oanda.com

Credential resolution
---------------------
  OANDA_ACCOUNT_ID  — account number (e.g. 101-123-4567890-001)
  OANDA_API_TOKEN   — personal access token
  OANDA_ENVIRONMENT — "practice" | "live" (default: practice)
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
import uuid
from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal, InvalidOperation
from datetime import datetime, timezone

UTC = timezone.utc
from typing import TYPE_CHECKING, Any

import re

import aiohttp

if TYPE_CHECKING:  # pragma: no cover - typing only
    from brokers.base import MarketOrderResult
import requests

# AccountInfo is imported, never redefined. This module must NOT declare its own
# variant: one previously existed here with `nav` instead of `equity` and without
# the dict accessors, which made every live-OANDA pre-trade risk check raise
# AttributeError — swallowed by the decision engine and reported as a risk-limit
# block, so live OANDA silently refused to trade. See docs/HARDENING_BACKLOG.md
# S1-01 and tests/unit/test_account_info_contract.py.
from brokers.base import AccountInfo, BrokerUnavailableError, OrderSide, Position

logger = logging.getLogger(__name__)

_PRACTICE_BASE = "https://api-fxpractice.oanda.com"
_LIVE_BASE = "https://api-fxtrade.oanda.com"
_DEFAULT_TIMEOUT = float(os.getenv("OANDA_TIMEOUT_S", "10"))
_MAX_RETRIES = int(os.getenv("OANDA_MAX_RETRIES", "3"))
_RETRY_BACKOFF = float(os.getenv("OANDA_RETRY_BACKOFF_S", "0.5"))

# OANDA v20 account ID format: 101-XXX-XXXXXXXX-XXX
# e.g. 101-001-12345678-001  (practice) or 001-001-12345678-001 (live)
_ACCOUNT_ID_RE = re.compile(r"^\d{3}-\d{3}-\d{6,10}-\d{3}$")


def validate_oanda_account_id(account_id: str) -> bool:
    """
    Return True when *account_id* matches the OANDA v20 format.

    Valid format: ``101-XXX-XXXXXXXX-XXX``
    Examples:
      101-001-12345678-001  ✓
      001-001-123456789-001 ✓
      ACC123                ✗  (test fixture — not a real account)
      PENDING               ✗  (placeholder — broker not yet connected)

    Called by OANDABroker.connect() and OANDAConnector.__init__() to
    reject placeholder values before they reach the API.
    """
    return bool(_ACCOUNT_ID_RE.match(account_id or ""))


# ── Architectural boundary enforcement ───────────────────────────────────────


class MarketDataForbiddenError(RuntimeError):
    """
    Raised when code attempts to fetch market data through a broker connector.

    All market data must flow through data_layer.orchestrator exclusively.
    """

    def __init__(self, method: str) -> None:
        super().__init__(
            f"ARCHITECTURAL VIOLATION: {method}() called on OANDABroker. "
            "Market data is forbidden in broker connectors. "
            "Use data_layer.orchestrator.get_latest_tick() and "
            "orchestrator.get_ml_features() instead."
        )


# ── Data classes ──────────────────────────────────────────────────────────────


@dataclass
class OrderResult:
    order_id: str
    client_ref: str
    status: str  # "filled" | "pending" | "rejected" | "cancelled"
    fill_price: float
    quantity: float
    direction: str
    symbol: str
    broker: str = "oanda"
    latency_ms: float = 0.0
    reject_reason: str = ""
    raw: dict[str, Any] | None = None


# ── Helpers ───────────────────────────────────────────────────────────────────


def _resolve_env(value: Any) -> str:
    if not isinstance(value, str):
        return str(value) if value is not None else ""
    if value.startswith("${") and value.endswith("}"):
        inner = value[2:-1]
        var, _, default = inner.partition(":")
        return os.environ.get(var, default)
    return value


#: The adapter's unit precision: whole units. OANDA v20 takes ``units`` as a
#: signed integer string and this adapter has always sent whole units. This is
#: the adapter's convention, not a precision read from the venue — no instrument
#: specification (``tradeUnitsPrecision``) is fetched anywhere in this module.
_UNIT_STEP = Decimal("1")


#: Both adapters keep the first 32 characters of a client id in
#: ``clientExtensions.id``; a minted one fits.
_CLIENT_ID_MAX = 32


def _mint_client_order_id() -> str:
    """A client order id for an order whose caller supplied none (31 characters)."""
    return f"hopefx-{uuid.uuid4().hex[:24]}"


def _units(direction: str, quantity: float) -> int:
    """Return signed integer units for the OANDA v20 API.

    OANDA requires units as a signed integer string: positive = buy,
    negative = sell. A fractional quantity is rounded TOWARD ZERO to whole
    units — never up. This used to round to the nearest unit, so a size
    reduced to fit the pre-trade gate's cap (1.51) was sent as 2 units, past
    the cap the gate approved. The arithmetic is ``Decimal`` from
    ``str(quantity)``, so a float a hair under an integer is not nudged over it.

    Raises ValueError when the quantity is not a finite number, or when
    truncation produces 0 units (e.g. 0.4): a minimum is never sent in place of
    a size that does not fit. Callers catch ValueError and reject upstream.
    """
    if isinstance(quantity, bool) or not isinstance(quantity, int | float | Decimal):
        raise ValueError(f"Quantity {quantity!r} is not a number; refusing to size an OANDA order from it")
    try:
        requested = abs(Decimal(str(quantity)))
    except InvalidOperation as exc:
        raise ValueError(f"Quantity {quantity!r} is not a number") from exc
    if not requested.is_finite():
        raise ValueError(f"Quantity {quantity!r} is not finite; refusing to send it")
    whole = int(requested.quantize(_UNIT_STEP, rounding=ROUND_DOWN))
    if whole == 0:
        raise ValueError(
            f"Quantity {quantity} rounds to 0 units (rounded toward zero, never up) — OANDA requires at "
            "least 1 unit. The order is refused rather than sent at a minimum it was not sized for."
        )
    if Decimal(whole) != requested:
        logger.warning(
            "Quantity rounded DOWN from %s to %d units (%s not sent) for %s order",
            requested,
            whole,
            requested - Decimal(whole),
            direction,
        )
    return whole if direction.lower() in ("long", "buy") else -whole


def _normalise_side_value(side: Any, buy_sides: frozenset[str], sell_sides: frozenset[str]) -> str:
    """Return "buy" or "sell", or raise for anything ambiguous.

    ``trade_executor`` passes an ``OrderSide`` enum, whose ``str()`` is
    ``"OrderSide.SELL"`` — which ``_units()`` does not recognise as a buy and
    would therefore treat as a sell by default. Unwrap it explicitly. Shared by
    the async and synchronous connectors: the refusal table is a rule about
    OANDA, not about a class, and two copies of it can drift.
    """
    raw = getattr(side, "value", side)
    text = str(raw).strip().lower() if raw is not None else ""
    # An enum that stringifies as "orderside.buy" rather than exposing .value
    if "." in text:
        text = text.rsplit(".", 1)[-1]
    if text in buy_sides:
        return "buy"
    if text in sell_sides:
        return "sell"
    raise ValueError(
        f"Unrecognised order side {side!r}. Refusing rather than defaulting: "
        "_units() treats any unrecognised direction as a SELL, so guessing "
        "here would place the opposite of the intended trade."
    )


# ── OANDABroker (async) ───────────────────────────────────────────────────────


class OANDABroker:
    """
    Async OANDA v20 REST broker — order execution only.

    Parameters
    ----------
    config : dict
        Keys: login (account ID), password (API token),
              server ("practice" | "live"), timeout_seconds (optional).
    """

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        *,
        api_key: str | None = None,
        account_id: str | None = None,
        server: str | None = None,
        **_kwargs: Any,
    ) -> None:
        # Accept both dict-style config and keyword-argument style.
        cfg = config or {}
        from config.settings import resolve_oanda_account, resolve_oanda_token

        self._account_id = _resolve_env(account_id or cfg.get("login", resolve_oanda_account()))
        self._token = _resolve_env(api_key or cfg.get("password", resolve_oanda_token()))
        _server = _resolve_env(server or cfg.get("server", os.getenv("OANDA_ENVIRONMENT", "practice")))
        self._base_url = _LIVE_BASE if _server == "live" else _PRACTICE_BASE
        self._timeout = float(cfg.get("timeout_seconds", _DEFAULT_TIMEOUT))
        self._session: aiohttp.ClientSession | None = None
        self.connected: bool = False
        self._total_orders: int = 0
        self._total_fills: int = 0
        # Optional injected API object (used by tests to bypass HTTP calls)
        self.api = None
        # Optional injected risk manager (used by tests)
        self.risk_manager = None

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def connect(self) -> bool:
        if self.connected:
            return True
        # When a test injects self.api, skip the real HTTP handshake.
        if self.api is not None:
            self.connected = True
            logger.debug("OANDABroker: using injected api object — skipping HTTP connect")
            return True
        if not self._account_id or not self._token:
            logger.error("OANDABroker: missing OANDA_ACCOUNT_ID or OANDA_API_TOKEN")  # nosec B105 - logs absence, not value
            return False
        if not validate_oanda_account_id(self._account_id):
            logger.error(
                "OANDABroker: account_id %r does not match OANDA v20 format "
                "(expected 101-XXX-XXXXXXXX-XXX). "
                "Set OANDA_ACCOUNT_ID to your real practice account ID.",
                self._account_id[:12] if self._account_id else "",
            )
            return False
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
            "Accept-Datetime-Format": "RFC3339",
        }
        timeout = aiohttp.ClientTimeout(total=self._timeout)
        self._session = aiohttp.ClientSession(headers=headers, timeout=timeout)
        try:
            async with self._session.get(f"{self._base_url}/v3/accounts/{self._account_id}") as resp:
                resp.raise_for_status()
            self.connected = True
            logger.info("OANDABroker: connected to %s", self._base_url)
            return True
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.error("OANDABroker: connect failed: %s", exc)
            await self._session.close()
            self._session = None
            return False

    async def disconnect(self) -> bool:
        if self._session:
            await self._session.close()
            self._session = None
        self.connected = False
        logger.info("OANDABroker: disconnected")
        return True

    # ── Account info ──────────────────────────────────────────────────────────

    async def get_account_info(self) -> AccountInfo | None:
        """Query account balance, NAV, margin. Does NOT return price data."""
        if not self.connected or not self._session:
            return None
        try:
            async with self._session.get(f"{self._base_url}/v3/accounts/{self._account_id}/summary") as resp:
                resp.raise_for_status()
                data = await resp.json()
            a = data.get("account", {})
            # balance = closed cash; NAV = balance + unrealized P&L (higher when winning, lower when losing)
            balance = float(a.get("balance", 0))
            nav = float(a.get("NAV", balance))  # fallback to balance when NAV absent (not to 0)
            # NAV maps to `equity`: the mark-to-market value the risk gates must
            # size and measure drawdown against. Reporting `balance` as equity
            # would leave those gates blind to floating losses on open positions.
            return AccountInfo(
                balance=balance,
                equity=nav,
                margin_used=float(a.get("marginUsed", 0)),
                margin_available=float(a.get("marginAvailable", 0)),
                positions_count=int(a.get("openPositionCount", a.get("openTradeCount", 0))),
                timestamp=datetime.now(UTC),
                account_id=self._account_id,
                currency=a.get("currency", "USD"),
                unrealized_pnl=float(a.get("unrealizedPL", 0)),
            )
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.error("OANDABroker get_account_info: %s", exc)
            return None

    # ── Order placement ───────────────────────────────────────────────────────

    async def place_order(self, order_request: dict[str, Any]) -> dict[str, Any]:
        """
        Place a market or limit order.

        order_request keys (from SmartRouter / HopeFXEngine):
          symbol, direction, quantity, order_type, mid_price (for limit),
          order_id (client ref), signal_id

        Returns dict with: status, fill_price, quantity, broker, latency_ms
        """
        # Risk manager gate — checked before any broker call.
        if self.risk_manager is not None:
            try:
                risk_result = self.risk_manager.check_order(order_request)
                if not risk_result.passed:
                    raise RuntimeError(
                        f"Position limit exceeded: {risk_result.message}"
                        if "limit" in str(risk_result.message).lower()
                        else f"Risk check failed: {risk_result.message}"
                    )
            except RuntimeError:
                raise
            except Exception as exc:  # pylint: disable=broad-exception-caught
                raise RuntimeError(f"Risk check error: {exc}") from exc

        if not self.connected or not self._session:
            return {"status": "rejected", "reason": "not_connected", "broker": "oanda"}

        t0 = time.monotonic()
        symbol = order_request.get("symbol", "XAU_USD")
        # WP-J: the OMS sends `side`/`client_order_id`, SmartRouter `direction`/
        # `order_id`. Both are read; a missing or unknown side is refused (it
        # defaulted to "long", so an OMS SELL went out as a BUY).
        from core.side import UnknownSideError, normalise_side

        try:
            direction = (
                "long"
                if normalise_side(
                    order_request.get("direction") or order_request.get("side") or order_request.get("action")
                )
                == "BUY"
                else "short"
            )
        except UnknownSideError:
            return {"status": "rejected", "reason": "unknown_side", "broker": "oanda"}
        quantity = float(order_request.get("quantity", 0))
        order_type = str(order_request.get("order_type") or "MARKET").upper()
        # Cut to what goes on the wire, so the client_ref an "unknown" result
        # reports is the id the venue holds (a bare uuid4 is 36 characters).
        client_ref = str(
            order_request.get("order_id") or order_request.get("client_order_id") or _mint_client_order_id()
        )[:_CLIENT_ID_MAX]

        if quantity <= 0:
            return {"status": "rejected", "reason": "zero_quantity", "broker": "oanda"}

        try:
            units = _units(direction, quantity)
        except ValueError as exc:
            logger.error("OANDABroker.place_order: %s", exc)
            return {"status": "rejected", "reason": "quantity_rounds_to_zero", "broker": "oanda"}

        # Build OANDA order body
        order_body: dict[str, Any] = {
            "type": order_type,
            "instrument": symbol,
            "units": str(units),
            "timeInForce": "FOK" if order_type == "MARKET" else "GTC",
            "clientExtensions": {
                "id": client_ref[:32],
                "comment": f"hopefx:{order_request.get('signal_id', '')[:16]}",
            },
        }

        if order_type == "LIMIT":
            price = order_request.get("mid_price")
            if price:
                order_body["price"] = f"{float(price):.5f}"

        # Attach stop-loss and take-profit if provided — these become OCO orders
        # on OANDA's side and are guaranteed to execute even if connection drops.
        sl_price = order_request.get("stop_loss") or order_request.get("sl_price")
        tp_price = order_request.get("take_profit") or order_request.get("tp_price")
        if sl_price is not None:
            order_body["stopLossOnFill"] = {
                "price": f"{float(sl_price):.5f}",
                "timeInForce": "GTC",
            }
        if tp_price is not None:
            order_body["takeProfitOnFill"] = {
                "price": f"{float(tp_price):.5f}",
                "timeInForce": "GTC",
            }

        payload = {"order": order_body}

        self._total_orders += 1
        result = await self._post_order_with_retry(payload, client_ref)
        result["latency_ms"] = round((time.monotonic() - t0) * 1000, 2)
        # The size actually posted (signed), which can be below the size asked for:
        # `_units` truncates toward zero. A fill's own `quantity` comes from the
        # venue's transaction; this is what was sent.
        result["units_sent"] = units

        if result.get("status") == "filled":
            self._total_fills += 1

        return result

    #: Side values that mean "buy". Everything else is refused rather than
    #: assumed, because ``_units()`` returns a NEGATIVE size for any direction it
    #: does not recognise — so an empty string, a typo, or an un-unwrapped enum
    #: would silently place the opposite of the intended trade.
    #: Single letters are deliberately NOT accepted. "b"/"s" is a real
    #: convention elsewhere, but on a path where an unrecognised value becomes a
    #: sell, a one-character side is an ambiguity worth refusing.
    _BUY_SIDES = frozenset({"buy", "long"})
    _SELL_SIDES = frozenset({"sell", "short"})

    @classmethod
    def _normalise_side(cls, side: Any) -> str:
        """Return "buy" or "sell", or raise for anything ambiguous.

        Delegates to the module function so the synchronous ``OANDAConnector``
        shares the exact same rule — one refusal table, not two that can drift.
        """
        return _normalise_side_value(side, cls._BUY_SIDES, cls._SELL_SIDES)

    async def place_market_order(
        self,
        symbol: str,
        side: Any,
        quantity: float,
        client_order_id: str | None = None,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        **_ignored: Any,
    ) -> MarketOrderResult:
        """Place a market order using the interface the executor calls.

        ``execution/trade_executor.py:409`` calls this and expects a
        ``MarketOrderResult``. This class only had ``place_order(dict)``, so
        ``BROKER_TYPE=oanda`` raised AttributeError before an order was built
        (F61/F107). This adapts the two.

        **Not venue-verified.** Every test for this runs against a stubbed
        ``place_order``; nothing here has spoken to OANDA. Exercise it on a
        practice account before setting ``OANDA_PRACTICE=false``.
        """
        from brokers.base import MarketOrderResult

        direction = self._normalise_side(side)

        try:
            qty = float(quantity)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Unreadable order quantity {quantity!r}") from exc
        if not qty > 0:
            raise ValueError(f"Order quantity must be positive, got {quantity!r}")

        request: dict[str, Any] = {
            "symbol": symbol,
            "direction": direction,
            "quantity": qty,
            "order_type": "MARKET",
            "order_id": client_order_id or str(uuid.uuid4()),
        }
        # Only forward brackets that were actually asked for: place_order turns
        # these into stopLossOnFill / takeProfitOnFill, and passing None would
        # not attach them anyway.
        if stop_loss is not None:
            request["stop_loss"] = float(stop_loss)
        if take_profit is not None:
            request["take_profit"] = float(take_profit)

        result = await self.place_order(request)

        status = str(result.get("status", "rejected"))
        if status == "unknown":
            # The MarketOrderResult word for "the venue may hold this order":
            # brokers.base.MarketOrderResult.from_order uses it, and
            # TradeExecutor's OrderStatus, the order route's _record_fill and
            # the executor's unresolved-intent check all read it as
            # "reconcile before any replacement". "unknown" is not in
            # TradeExecutor's OrderStatus enum, so passing it through would
            # turn an ambiguous outcome into a ValueError there.
            status = "uncertain"
        filled = status == "filled"
        return MarketOrderResult(
            order_id=str(result.get("order_id", "") or ""),
            average_fill_price=float(result.get("fill_price", 0.0) or 0.0) if filled else 0.0,
            filled_quantity=float(result.get("quantity", 0) or 0) if filled else 0.0,
            status=status,
            raw=result,
            # place_order attaches stopLossOnFill/takeProfitOnFill server-side
            # when they are present in the request, so a bracket that was asked
            # for was placed. Never claim otherwise (F151).
            brackets_applied=True,
        )

    async def _post_order_with_retry(self, payload: dict[str, Any], client_ref: str) -> dict[str, Any]:
        if self._session is None:
            return {"status": "rejected", "reason": "not_connected", "broker": "oanda"}
        last_error = "unknown"
        # True once any attempt failed in a way that does not prove the venue
        # did not accept the order (a timeout, a reset, an unreadable answer).
        ambiguous = False
        for attempt in range(1, _MAX_RETRIES + 1):
            try:
                async with self._session.post(
                    f"{self._base_url}/v3/accounts/{self._account_id}/orders",
                    json=payload,
                ) as resp:
                    http_status = resp.status
                    # A 4xx (other than 429) is the venue telling us the
                    # request was wrong: the same request sent again cannot
                    # get a different answer, so it is sent exactly once.
                    # Only 5xx, 429 and transport failures are retried.
                    client_error = 400 <= http_status < 500 and http_status != 429
                    try:
                        data = await resp.json()
                    except Exception:  # pylint: disable=broad-exception-caught
                        if not client_error:
                            raise
                        logger.warning(
                            "OANDABroker: order refused with HTTP %d and an unreadable body — not resent",
                            http_status,
                        )
                        return self._client_error_outcome(f"HTTP_{http_status}:unreadable_body", client_ref, ambiguous)

                    if http_status in (200, 201):
                        return self._parse_fill(data, client_ref)
                    if not isinstance(data, dict):
                        data = {"errorMessage": str(data)}

                    # OANDA error response
                    error_code = data.get("errorCode", "")
                    error_msg = data.get("errorMessage", str(data))
                    logger.warning(
                        "OANDABroker: order rejected (attempt %d/%d) code=%s msg=%s",
                        attempt,
                        _MAX_RETRIES,
                        error_code,
                        error_msg,
                    )
                    last_error = f"{error_code}:{error_msg}"

                    # Non-retryable rejections
                    if error_code in (
                        "INSUFFICIENT_MARGIN",
                        "ACCOUNT_NOT_TRADEABLE",
                        "INSTRUMENT_NOT_TRADEABLE",
                        "UNITS_LIMIT_EXCEEDED",
                    ):
                        return {
                            "status": "rejected",
                            "reason": last_error,
                            "broker": "oanda",
                        }

                    # Idempotency: duplicate submission means our first attempt
                    # was already accepted. Return pending so the caller can
                    # query for the actual fill rather than submitting again.
                    if error_code == "DUPLICATE_CLIENT_ORDER_ID":
                        logger.info(
                            "OANDABroker: duplicate client_ref=%s — order already exists",
                            client_ref,
                        )
                        return {
                            "status": "pending",
                            "reason": "duplicate_client_ref",
                            "order_id": client_ref,
                            "broker": "oanda",
                        }

                    # Checked after the duplicate-id branch on purpose: that
                    # 400 means the order EXISTS, and reporting it "rejected"
                    # would free the caller's idempotency key.
                    if client_error:
                        return self._client_error_outcome(last_error, client_ref, ambiguous)

            except TimeoutError:
                last_error = "timeout"
                ambiguous = True
                logger.warning("OANDABroker: order timeout (attempt %d/%d)", attempt, _MAX_RETRIES)
            except Exception:  # pylint: disable=broad-exception-caught
                last_error = "order_error"
                ambiguous = True
                logger.exception(
                    "OANDABroker: order error (attempt %d/%d)",
                    attempt,
                    _MAX_RETRIES,
                )

            if attempt < _MAX_RETRIES:
                await asyncio.sleep(_RETRY_BACKOFF * attempt)

        if ambiguous:
            # At least one POST may have been accepted by the venue. "rejected"
            # would tell every caller nothing was placed: SmartRouter would fail
            # over to another venue and the order route would free the
            # Idempotency-Key (HFX-EXEC-005). "unknown" is what
            # brokers.cancel_outcome.interpret_broker_ack and SmartRouter read as
            # "outcome unknown: do not resubmit, reconcile by client_ref".
            logger.error(
                "OANDABroker: order outcome UNKNOWN for client_ref=%s after %d attempts (%s) — "
                "reconcile against the venue before any resubmission",
                client_ref,
                _MAX_RETRIES,
                last_error,
            )
            return {
                "status": "unknown",
                "reason": f"max_retries:{last_error}",
                "client_ref": client_ref,
                "broker": "oanda",
            }
        return {
            "status": "rejected",
            "reason": f"max_retries:{last_error}",
            "broker": "oanda",
        }

    @staticmethod
    def _client_error_outcome(reason: str, client_ref: str, ambiguous: bool) -> dict[str, Any]:
        """The answer to a 4xx (not 429): never resent, but not always "rejected".

        A 4xx refuses THIS attempt. When an earlier attempt of the same order
        timed out or reset, that one may already have been accepted, so the
        order's outcome is still unknown — "rejected" would free the caller's
        idempotency key and let SmartRouter fail over to another venue.
        """
        if ambiguous:
            logger.error(
                "OANDABroker: order outcome UNKNOWN for client_ref=%s — a later attempt was refused (%s) "
                "but an earlier one may have been accepted; reconcile before any resubmission",
                client_ref,
                reason,
            )
            return {"status": "unknown", "reason": reason, "client_ref": client_ref, "broker": "oanda"}
        return {"status": "rejected", "reason": reason, "broker": "oanda"}

    @staticmethod
    def _parse_fill(data: dict[str, Any], client_ref: str) -> dict[str, Any]:
        """Parse OANDA order response into canonical fill dict."""
        # Market order fill
        fill = data.get("orderFillTransaction", {})
        if fill:
            raw_price_str = fill.get("price") or fill.get("tradeOpened", {}).get("price")
            raw_units_str = fill.get("units")
            if not raw_price_str or not raw_units_str:
                logger.warning(
                    "_parse_fill: orderFillTransaction present but missing price=%r units=%r — treating as rejected",
                    raw_price_str,
                    raw_units_str,
                )
                return {"status": "rejected", "reason": "missing_fill_fields", "broker": "oanda", "raw": data}
            price = float(raw_price_str)
            raw_units = int(raw_units_str)
            units = abs(raw_units)
            direction = "long" if raw_units > 0 else "short"
            if price <= 0.0 or units == 0:
                logger.warning(
                    "_parse_fill: degenerate fill price=%.5f units=%d for client_ref=%s — treating as rejected",
                    price,
                    units,
                    client_ref,
                )
                return {"status": "rejected", "reason": "degenerate_fill", "broker": "oanda", "raw": data}
            return {
                "status": "filled",
                "fill_price": price,
                "quantity": units,
                "direction": direction,
                "order_id": fill.get("orderID", ""),
                "trade_id": fill.get("tradeOpened", {}).get("tradeID", ""),
                # OANDA-002: the fill transaction's own id and the account's
                # transaction cursor, so reconciliation can find this fill.
                "transaction_id": str(fill.get("id") or ""),
                "last_transaction_id": str(data.get("lastTransactionID") or ""),
                "client_ref": client_ref,
                "broker": "oanda",
                "raw": data,
            }

        # Limit order created (pending)
        created = data.get("orderCreateTransaction", {})
        if created:
            return {
                "status": "pending",
                "order_id": created.get("orderID", ""),
                "broker": "oanda",
                "raw": data,
            }

        # Cancelled / rejected
        cancel = data.get("orderCancelTransaction", {})
        reason = cancel.get("reason", "unknown")
        return {"status": "rejected", "reason": reason, "broker": "oanda", "raw": data}

    # ── Order cancellation ────────────────────────────────────────────────────

    async def cancel_order(self, order_id: str) -> bool:
        if not self.connected or not self._session:
            return False
        try:
            async with self._session.put(
                f"{self._base_url}/v3/accounts/{self._account_id}/orders/{order_id}/cancel"
            ) as resp:
                return resp.status in (200, 201)
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.error("OANDABroker cancel_order %s: %s", order_id, exc)
            return False

    # ── Position queries ──────────────────────────────────────────────────────

    async def get_open_positions(self) -> list[dict[str, Any]]:
        """Return open positions. Does NOT return price data.

        P0-A: Returns ``[]`` ONLY when the broker genuinely holds zero
        open positions. A disconnected broker or a failed request raises
        ``BrokerUnavailableError`` — the caller must never confuse "the
        account is flat" with "the broker is unreachable." An empty list
        on a broker error caused the position manager to drop every
        persisted position as "closed while the process was down,"
        destroying the local view of real exposure.
        """
        if not self.connected or not self._session:
            raise BrokerUnavailableError("OANDA broker is not connected")
        try:
            async with self._session.get(f"{self._base_url}/v3/accounts/{self._account_id}/openPositions") as resp:
                resp.raise_for_status()
                data = await resp.json()
            positions = []
            for p in data.get("positions", []):
                long_units = int(p.get("long", {}).get("units", 0))
                short_units = int(p.get("short", {}).get("units", 0))
                if long_units != 0 or short_units != 0:
                    positions.append(
                        {
                            "symbol": p.get("instrument"),
                            "long_units": long_units,
                            "short_units": short_units,
                            "unrealized_pnl": float(p.get("unrealizedPL", 0)),
                        }
                    )
            return positions
        except BrokerUnavailableError:
            raise
        except Exception as exc:  # pylint: disable=broad-exception-caught
            raise BrokerUnavailableError(f"OANDA get_open_positions failed: {exc}") from exc

    async def get_positions(self) -> list[Position]:
        """Open positions in the shared :class:`brokers.base.Position` contract.

        G-01. ``PositionManager._reconcile_with_broker`` awaits *this* method;
        this class only had :meth:`get_open_positions`, which returns raw
        mappings. The call raised ``AttributeError``, the handler caught it, and
        every restart kept an unreconciled Redis snapshot while logging that the
        restored state was UNVERIFIED. The sync ``OANDAConnector`` further down
        this module does have a ``get_positions`` — which is presumably why it
        went unnoticed — but it is neither the class production wires nor async.

        Normalisation decisions, stated because they are not obvious:

        * **Quantity is a magnitude, direction lives in ``side``.** OANDA reports
          short units negative; leaking that sign into ``quantity`` gives
          downstream sizing a negative position.
        * **Hedged accounts are netted.** OANDA permits a long and a short leg on
          one instrument simultaneously; the reconciler's model is one position
          per symbol, so the two legs are summed and the sign of the net decides
          the side.
        * **A net-flat hedge is not a position** and is omitted rather than
          reported as a zero-quantity holding.
        * A malformed record is skipped, not fatal: losing one position from the
          view is bad, losing the whole restore is worse.
        """
        out: list[Position] = []
        for rec in await self.get_open_positions():
            try:
                symbol = rec.get("symbol")
                if not symbol:
                    continue
                net = int(rec.get("long_units", 0) or 0) + int(rec.get("short_units", 0) or 0)
                if net == 0:
                    continue
                out.append(
                    Position(
                        symbol=str(symbol),
                        side=OrderSide.BUY if net > 0 else OrderSide.SELL,
                        quantity=abs(net),
                        entry_price=float(rec.get("average_price", 0.0) or 0.0),
                        current_price=float(rec.get("current_price", 0.0) or 0.0),
                        unrealized_pnl=float(rec.get("unrealized_pnl", 0.0) or 0.0),
                        id=str(symbol),
                    )
                )
            except Exception as exc:  # pylint: disable=broad-exception-caught
                logger.error("OANDABroker.get_positions: skipping malformed record %r: %s", rec, exc)
        return out

    async def close_position(self, symbol: str, direction: str = "all") -> dict[str, Any]:
        """Close an open position by symbol."""
        if not self.connected or not self._session:
            return {"status": "rejected", "reason": "not_connected"}
        body = {}
        if direction == "long":
            body = {"longUnits": "ALL"}
        elif direction == "short":
            body = {"shortUnits": "ALL"}
        else:
            body = {"longUnits": "ALL", "shortUnits": "ALL"}
        try:
            async with self._session.put(
                f"{self._base_url}/v3/accounts/{self._account_id}/positions/{symbol}/close",
                json=body,
            ) as resp:
                data = await resp.json()
                if resp.status in (200, 201):
                    return {"status": "closed", "symbol": symbol, "raw": data}
                return {"status": "rejected", "reason": str(data), "symbol": symbol}
        except Exception:  # pylint: disable=broad-exception-caught
            logger.exception("OANDABroker close_position %s", symbol)
            return {"status": "rejected", "reason": "Close failed — check server logs"}

    # ── Ping ──────────────────────────────────────────────────────────────────

    async def ping(self) -> float:
        """Measure round-trip latency to OANDA API. Returns ms."""
        if not self.connected or not self._session:
            return 9999.0
        t0 = time.monotonic()
        try:
            async with self._session.get(f"{self._base_url}/v3/accounts/{self._account_id}/summary") as resp:
                await resp.read()
            return (time.monotonic() - t0) * 1000
        except Exception:  # pylint: disable=broad-exception-caught
            return 9999.0

    # ── FORBIDDEN: market data methods ───────────────────────────────────────

    def get_market_data(self, *args: Any, **kwargs: Any) -> None:
        raise MarketDataForbiddenError("get_market_data")

    async def stream_prices(self, *args: Any, **kwargs: Any) -> None:
        raise MarketDataForbiddenError("stream_prices")

    async def get_candles(self, *args: Any, **kwargs: Any) -> None:
        raise MarketDataForbiddenError("get_candles")

    async def get_ohlcv(self, *args: Any, **kwargs: Any) -> None:
        raise MarketDataForbiddenError("get_ohlcv")

    async def get_bid_ask(self, *args: Any, **kwargs: Any) -> None:
        raise MarketDataForbiddenError("get_bid_ask")

    async def get_current_price(self, *args: Any, **kwargs: Any) -> None:
        raise MarketDataForbiddenError("get_current_price")

    async def get_pricing(self, *args: Any, **kwargs: Any) -> None:
        raise MarketDataForbiddenError("get_pricing")

    # ── Diagnostics ───────────────────────────────────────────────────────────

    def metrics(self) -> dict[str, Any]:
        return {
            "broker": "oanda",
            "connected": self.connected,
            "total_orders": self._total_orders,
            "total_fills": self._total_fills,
            "fill_rate": self._total_fills / max(self._total_orders, 1),
        }


# ── Backward-compat aliases ───────────────────────────────────────────────────
OandaBroker = OANDABroker
AsyncOANDAConnector = OANDABroker
OandaAPI = OANDABroker


# ── Synchronous OANDAConnector ────────────────────────────────────────────────
# Used by tests, BrokerFactory, and any synchronous execution path.
# Wraps the OANDA v20 REST API with requests.Session (no async).

from brokers.base import (
    BrokerConnector as _BrokerConnector,
)
from brokers.base import (
    MarketOrderResult as _MarketOrderResult,
)
from brokers.base import (
    Order as _Order,
)
from brokers.base import (
    OrderSide as _OrderSide,
)
from brokers.base import (
    OrderStatus as _OrderStatus,
)
from brokers.base import (
    OrderType as _OrderType,
)
from brokers.base import (
    Position as _Position,
)


class OANDAConnector(_BrokerConnector):
    """Synchronous OANDA v20 REST connector.

    This is the class ``BrokerFactory`` hands out for ``BROKER_TYPE=oanda``,
    so it carries the same ``place_market_order`` adapter the async broker
    has (F61/F107): the startup interface check refuses a connector that
    cannot place an order, and until 2026-11-06 this class was the one
    broker in the factory that failed it — the adapter had been written on
    the async class only, which is what the loud-failure test pinned.

    Base ``BrokerConnector`` is not decoration: it puts this class in the
    concrete-connector sweep (``test_trade_executor_against_real_connectors``
    collects BrokerConnector subclasses), so its surface can never again be
    the one unmeasured name in the factory.

    Config keys
    -----------
    api_key      : personal access token (required)
    account_id   : OANDA account number (required)
    environment  : "practice" | "live"  (default: "practice")
    timeout      : request timeout in seconds (default: 10)
    """

    PRACTICE_URL = _PRACTICE_BASE
    LIVE_URL = _LIVE_BASE

    def __init__(self, config: dict[str, Any]) -> None:
        from config.settings import resolve_oanda_account, resolve_oanda_token

        api_key = config.get("api_key") or resolve_oanda_token()
        account_id = config.get("account_id") or resolve_oanda_account()
        if not api_key or not account_id:
            raise ValueError(
                "OANDAConnector requires 'api_key' and 'account_id' in config "
                "or OANDA_API_KEY env var (canonical). "
                "Aliases accepted: OANDA_ACCESS_TOKEN, OANDA_API_TOKEN, BROKER_OANDA_TOKEN."
            )
        if not validate_oanda_account_id(account_id):
            raise ValueError(
                f"OANDAConnector: account_id {account_id!r} does not match "
                "OANDA v20 format (expected 101-XXX-XXXXXXXX-XXX). "
                "Obtain your account ID from the OANDA portal."
            )
        super().__init__(config)
        env = config.get("environment", "practice")
        self.environment = env
        self.base_url = self.LIVE_URL if env == "live" else self.PRACTICE_URL
        self._account_id = account_id
        self._api_key = api_key
        self._timeout = float(config.get("timeout", 10))
        self.connected = False
        self.session: requests.Session | None = None

    # ── Connection ────────────────────────────────────────────────────────────

    def connect(self) -> bool:  # type: ignore[override]
        """Open a requests.Session and verify credentials against the account endpoint."""
        try:
            sess = requests.Session()
            sess.headers.update(
                {
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                }
            )
            url = f"{self.base_url}/v3/accounts/{self._account_id}"
            resp = sess.get(url, timeout=self._timeout)
            resp.raise_for_status()
            self.session = sess
            self.connected = True
            logger.info(
                "OANDAConnector: connected (%s) account=%s",
                self.environment,
                self._account_id,
            )
            return True
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.error("OANDAConnector.connect failed: %s", exc)
            self.connected = False
            return False

    def disconnect(self) -> bool:  # type: ignore[override]
        """Close the session."""
        try:
            if self.session:
                self.session.close()
            self.connected = False
            self.session = None
            return True
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.error("OANDAConnector.disconnect failed: %s", exc)
            return False

    # ── Orders ────────────────────────────────────────────────────────────────

    def place_order(  # type: ignore[override]
        self,
        symbol: str,
        side: _OrderSide,
        quantity: float,
        order_type: _OrderType = _OrderType.MARKET,
        price: float | None = None,
        stop_price: float | None = None,  # pylint: disable=unused-argument
        *,
        client_reference: str | None = None,
        stop_loss: float | None = None,
        take_profit: float | None = None,
    ) -> _Order | None:
        """Place a market or limit order. Returns None when not connected.

        ``client_reference`` becomes ``clientExtensions.id`` and ``stop_loss``/
        ``take_profit`` become ``stopLossOnFill``/``takeProfitOnFill`` — the
        same wire fields the async broker sends, so both paths place the same
        order (F61/F107). Keyword-only, so existing positional callers are
        untouched. Without one a client id is minted, so every order on the
        wire carries an id it can be looked up by.
        """
        client_reference = client_reference or _mint_client_order_id()
        order, _outcome = self._submit_order(
            symbol,
            side,
            quantity,
            order_type,
            price,
            client_reference=client_reference,
            stop_loss=stop_loss,
            take_profit=take_profit,
        )
        return order

    def _submit_order(
        self,
        symbol: str,
        side: _OrderSide,
        quantity: float,
        order_type: _OrderType,
        price: float | None,
        *,
        client_reference: str | None,
        stop_loss: float | None,
        take_profit: float | None,
    ) -> tuple[_Order | None, str]:
        """POST one order; return ``(order, outcome)``.

        ``outcome`` says why ``order`` is None, because "nothing came back" is
        two different facts: ``"not_connected"``, ``"no_fill_transaction"`` and
        ``"http_<code>"`` mean the venue was not asked or answered without an
        order; ``"outcome_unknown"`` means the POST may have reached OANDA and
        been accepted (a timeout, a reset, an unreadable 2xx body).
        """
        if not self.connected or not self.session:
            return None, "not_connected"
        try:
            # Use _units() for one conversion rule: truncate toward zero (never
            # up past the size the gate approved), refuse a size that truncates to
            # zero, sign from the side. The fallback quantities below are the
            # units SENT, not the float requested.
            raw_units = _units(side.value if hasattr(side, "value") else str(side), quantity)
        except ValueError as exc:
            logger.error("OANDAConnector.place_order: %s", exc)
            return None, "no_fill_transaction"
        units = str(raw_units)
        units_sent = float(abs(raw_units))
        body: dict[str, Any] = {"order": {"units": units, "instrument": symbol, "timeInForce": "FOK"}}
        if order_type == _OrderType.MARKET:
            body["order"]["type"] = "MARKET"
        else:
            body["order"]["type"] = "LIMIT"
            body["order"]["price"] = str(price or 0)
            body["order"]["timeInForce"] = "GTC"
        # Always on the wire: an order sent without a client id cannot be looked
        # up by one after an ambiguous outcome (``get_order_by_client_id``).
        body["order"]["clientExtensions"] = {"id": (client_reference or _mint_client_order_id())[:32]}
        if stop_loss is not None:
            body["order"]["stopLossOnFill"] = {"price": f"{float(stop_loss):.5f}", "timeInForce": "GTC"}
        if take_profit is not None:
            body["order"]["takeProfitOnFill"] = {"price": f"{float(take_profit):.5f}", "timeInForce": "GTC"}
        try:
            url = f"{self.base_url}/v3/accounts/{self._account_id}/orders"
            resp = self.session.post(url, json=body, timeout=self._timeout)
            try:
                resp.raise_for_status()
            except requests.exceptions.HTTPError as exc:
                # The venue answered with an error status: a refusal, not an
                # ambiguity.
                code = getattr(getattr(exc, "response", None), "status_code", None) or getattr(resp, "status_code", "?")
                logger.error("OANDAConnector.place_order refused: HTTP %s", code)
                return None, f"http_{code}"
            data = resp.json()
            if "orderFillTransaction" in data:
                txn = data["orderFillTransaction"]
                return _Order(
                    id=txn.get("id", str(uuid.uuid4())),
                    symbol=symbol,
                    side=side,
                    type=order_type,
                    quantity=abs(float(txn.get("units", units_sent))),
                    price=float(txn.get("price", price or 0)),
                    status=_OrderStatus.FILLED,
                    average_price=float(txn.get("price", price or 0)),
                    timestamp=datetime.now(UTC),
                ), "filled"
            if "orderCreateTransaction" in data:
                txn = data["orderCreateTransaction"]
                return _Order(
                    id=txn.get("id", str(uuid.uuid4())),
                    symbol=symbol,
                    side=side,
                    type=order_type,
                    quantity=abs(float(txn.get("units", units_sent))),
                    price=float(txn.get("price", price or 0)),
                    status=_OrderStatus.OPEN,
                    timestamp=datetime.now(UTC),
                ), "pending"
            return None, "no_fill_transaction"
        except Exception as exc:  # pylint: disable=broad-exception-caught
            # Raised after the POST was issued (timeout, reset, unreadable or
            # malformed 2xx body): OANDA may have accepted the order. Not a
            # refusal — the caller must reconcile by client reference.
            logger.error(
                "OANDAConnector.place_order outcome UNKNOWN (client_ref=%s): %s — reconcile before resubmitting",
                client_reference,
                exc,
            )
            return None, "outcome_unknown"

    #: Same refusal table as the async broker — the module function, so the
    #: two connectors cannot drift.
    _BUY_SIDES = frozenset({"buy", "long"})
    _SELL_SIDES = frozenset({"sell", "short"})

    @classmethod
    def _normalise_side(cls, side: Any) -> str:
        return _normalise_side_value(side, cls._BUY_SIDES, cls._SELL_SIDES)

    async def get_order(self, order_id: str) -> _Order | None:
        """Fetch one order by ID (v20 ``GET /orders/{id}``). None when absent."""
        if not self.connected or not self.session:
            raise BrokerUnavailableError("OANDAConnector.get_order: broker is not connected")
        try:
            url = f"{self.base_url}/v3/accounts/{self._account_id}/orders/{order_id}"
            resp = self.session.get(url, timeout=self._timeout)
            resp.raise_for_status()
            txn = resp.json().get("order", {})
            if not txn:
                return None
            return _Order(
                id=str(txn.get("id", order_id)),
                symbol=txn.get("instrument", ""),
                side=_OrderSide.BUY if int(txn.get("units", 0) or 0) > 0 else _OrderSide.SELL,
                type=_OrderType.MARKET if txn.get("type") == "MARKET" else _OrderType.LIMIT,
                quantity=abs(float(txn.get("units", 0) or 0)),
                price=float(txn.get("price", 0) or 0) or None,
                status=_OrderStatus.FILLED if txn.get("state") == "FILLED" else _OrderStatus.PENDING,
                timestamp=datetime.now(UTC),
            )
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.error("OANDAConnector.get_order failed: %s", exc)
            raise BrokerUnavailableError(f"OANDAConnector.get_order failed: {exc}") from exc

    async def get_order_by_client_id(self, client_order_id: str) -> _Order | None:
        """Fetch the order sent with *client_order_id* (v20 ``GET /orders/@{clientID}``).

        The reconciliation half of an ambiguous outcome: the order route and
        ``place_market_order`` report the client id they sent, and this asks
        the venue for it. **No production caller yet and not venue-verified**:
        tested against a stubbed session only.
        """
        cid = str(client_order_id or "").strip()
        if not cid or not cid.replace("-", "").replace("_", "").isalnum():
            raise ValueError(f"Unusable client order id {client_order_id!r}")
        return await self.get_order(f"@{cid[:32]}")

    async def place_market_order(  # type: ignore[override]
        self,
        symbol: str,
        side: Any,
        quantity: float,
        client_order_id: str | None = None,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        **_ignored: Any,
    ) -> _MarketOrderResult:
        """Place a market order using the interface the executor calls.

        The synchronous twin of ``OANDABroker.place_market_order``: same side
        refusal, same quantity validation, same ``MarketOrderResult``. F61/F107
        closed on the async class in 2026-11-04's pass while ``BrokerFactory``
        hands out THIS class — so ``BROKER_TYPE=oanda`` still refused at
        startup. This is the half that makes the factory's product placeable.

        **Not venue-verified**, exactly like the async adapter: every test runs
        against a stubbed transport. Exercise it on a practice account (via
        ``scripts/record_venue_evidence.py oanda``) before
        ``OANDA_PRACTICE=false``.
        """
        direction = self._normalise_side(side)

        try:
            qty = float(quantity)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Unreadable order quantity {quantity!r}") from exc
        if not qty > 0:
            raise ValueError(f"Order quantity must be positive, got {quantity!r}")

        # Minted here, not inside _submit_order, so an uncertain result below
        # can name the id that went on the wire.
        client_order_id = (client_order_id or _mint_client_order_id())[:_CLIENT_ID_MAX]
        order, outcome = self._submit_order(
            symbol,
            _OrderSide.BUY if direction == "buy" else _OrderSide.SELL,
            qty,
            _OrderType.MARKET,
            None,
            client_reference=client_order_id,
            stop_loss=stop_loss,
            take_profit=take_profit,
        )

        if order is None and outcome == "outcome_unknown":
            # "uncertain" is the MarketOrderResult word for "the venue may hold
            # this order" (brokers.base.MarketOrderResult.from_order, and a
            # member of TradeExecutor's OrderStatus); the raw dict carries the
            # "unknown" status interpret_broker_ack reads as UNKNOWN.
            return _MarketOrderResult(
                order_id="",
                average_fill_price=0.0,
                filled_quantity=0.0,
                status="uncertain",
                raw={
                    "status": "unknown",
                    "reason": "outcome_unknown",
                    "client_ref": client_order_id,
                    "broker": "oanda",
                },
                brackets_applied=False,
            )
        if order is None:
            return _MarketOrderResult(
                order_id="",
                average_fill_price=0.0,
                filled_quantity=0.0,
                status="rejected",
                raw={"reason": outcome, "broker": "oanda"},
                brackets_applied=False,
            )

        filled = order.status == _OrderStatus.FILLED
        return _MarketOrderResult(
            order_id=str(order.id or ""),
            average_fill_price=float(order.average_price or order.price or 0.0) if filled else 0.0,
            filled_quantity=float(order.quantity or 0.0) if filled else 0.0,
            status="filled" if filled else "pending",
            raw={"symbol": order.symbol, "quantity": order.quantity, "average_price": order.average_price},
            # place_order attaches stopLossOnFill/takeProfitOnFill server-side
            # when they are present in the request, so a bracket that was asked
            # for was placed. Never claim otherwise (F151).
            brackets_applied=True,
        )

    def cancel_order(self, order_id: str) -> bool:  # type: ignore[override]
        """Cancel a pending order by ID."""
        if not self.connected or not self.session:
            return False
        try:
            url = f"{self.base_url}/v3/accounts/{self._account_id}/orders/{order_id}/cancel"
            resp = self.session.put(url, timeout=self._timeout)
            resp.raise_for_status()
            return True
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.error("OANDAConnector.cancel_order failed: %s", exc)
            return False

    # ── Positions ─────────────────────────────────────────────────────────────

    def get_positions(self) -> list[_Position]:  # type: ignore[override]
        """Return all open positions.

        P0-A: Raises ``BrokerUnavailableError`` when the broker is
        disconnected or the request fails. Returns ``[]`` ONLY when the
        broker genuinely holds zero open positions.
        """
        if not self.connected or not self.session:
            raise BrokerUnavailableError("OANDAConnector is not connected")
        try:
            url = f"{self.base_url}/v3/accounts/{self._account_id}/openPositions"
            resp = self.session.get(url, timeout=self._timeout)
            resp.raise_for_status()
            positions: list[_Position] = []
            for p in resp.json().get("positions", []):
                instrument = p.get("instrument", "").replace("_", "/")
                long_units = float(p.get("long", {}).get("units", 0))
                short_units = abs(float(p.get("short", {}).get("units", 0)))
                if long_units > 0:
                    side_str = "LONG"
                    qty = long_units
                    avg_px = float(p["long"].get("averagePrice", 0))
                    upnl = float(p["long"].get("unrealizedPL", 0))
                    rpnl = float(p["long"].get("realizedPL", 0))
                elif short_units > 0:
                    side_str = "SHORT"
                    qty = short_units
                    avg_px = float(p["short"].get("averagePrice", 0))
                    upnl = float(p["short"].get("unrealizedPL", 0))
                    rpnl = float(p["short"].get("realizedPL", 0))
                else:
                    continue
                positions.append(
                    _Position(
                        symbol=instrument,
                        side=side_str,
                        quantity=qty,
                        entry_price=avg_px,
                        current_price=avg_px,
                        unrealized_pnl=upnl,
                        realized_pnl=rpnl,
                        timestamp=datetime.now(UTC),
                    )
                )
            return positions
        except BrokerUnavailableError:
            raise
        except Exception as exc:  # pylint: disable=broad-exception-caught
            raise BrokerUnavailableError(f"OANDAConnector.get_positions failed: {exc}") from exc

    def close_position(self, symbol: str) -> bool:  # type: ignore[override]
        """Close all units of a position by instrument name."""
        if not self.connected or not self.session:
            return False
        try:
            url = f"{self.base_url}/v3/accounts/{self._account_id}/positions/{symbol}/close"
            resp = self.session.put(
                url,
                json={"longUnits": "ALL", "shortUnits": "ALL"},
                timeout=self._timeout,
            )
            resp.raise_for_status()
            return True
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.error("OANDAConnector.close_position failed: %s", exc)
            return False

    # ── Account ───────────────────────────────────────────────────────────────

    def get_account_info(self) -> AccountInfo | None:  # type: ignore[override]
        """Return account balance and margin info."""
        if not self.connected or not self.session:
            return None
        try:
            url = f"{self.base_url}/v3/accounts/{self._account_id}"
            resp = self.session.get(url, timeout=self._timeout)
            resp.raise_for_status()
            acct = resp.json().get("account", {})
            return AccountInfo(
                balance=float(acct.get("balance", 0)),
                equity=float(acct.get("NAV", acct.get("balance", 0))),
                margin_used=float(acct.get("marginUsed", 0)),
                margin_available=float(acct.get("marginAvailable", 0)),
                positions_count=int(acct.get("openPositionCount", 0)),
                timestamp=datetime.now(UTC),
            )
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.error("OANDAConnector.get_account_info failed: %s", exc)
            return None

    # ── Market data (candles) ─────────────────────────────────────────────────

    def get_market_data(  # type: ignore[override]
        self,
        symbol: str,
        granularity: str = "M1",
        count: int = 100,
    ) -> list[dict[str, Any]] | None:
        """Fetch OHLCV candles. Returns None on error."""
        if not self.connected or not self.session:
            return None
        try:
            url = f"{self.base_url}/v3/instruments/{symbol}/candles"
            params: dict[str, str | int] = {"granularity": granularity, "count": count, "price": "M"}
            resp = self.session.get(url, params=params, timeout=self._timeout)
            resp.raise_for_status()
            candles = []
            for c in resp.json().get("candles", []):
                mid = c.get("mid", {})
                candles.append(
                    {
                        "time": c.get("time"),
                        "open": float(mid.get("o", 0)),
                        "high": float(mid.get("h", 0)),
                        "low": float(mid.get("l", 0)),
                        "close": float(mid.get("c", 0)),
                        "volume": int(c.get("volume", 0)),
                    }
                )
            return candles
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.error("OANDAConnector.get_market_data failed: %s", exc)
            return None

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _parse_order_status(self, raw: str) -> _OrderStatus:
        mapping = {
            "FILLED": _OrderStatus.FILLED,
            "CANCELLED": _OrderStatus.CANCELLED,
            "PENDING": _OrderStatus.PENDING,
            "OPEN": _OrderStatus.OPEN,
            "REJECTED": _OrderStatus.REJECTED,
        }
        return mapping.get(raw.upper(), _OrderStatus.PENDING)
