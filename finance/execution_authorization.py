"""Strict order intent representation for the experimental paper authorization path.

This is not a live broker credential or a replacement for venue authentication.
"""

from __future__ import annotations

import json
import math
from decimal import Decimal, InvalidOperation
from typing import Any


class InvalidExecutionIntent(ValueError):
    """The supplied order cannot be represented without losing its meaning."""


MAX_EXECUTION_TTL_MINUTES = 2.0

FIELDS = frozenset(
    {
        "account_id",
        "broker_account_scope",
        "order_id",
        "symbol",
        "side",
        "quantity",
        "order_type",
        "price",
        "stop_price",
        "stop_loss",
        "take_profit",
        "strategy_id",
        "metadata",
    }
)


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise InvalidExecutionIntent(f"invalid {name}")
    return value


def _number(value: Any, name: str, *, optional: bool = False) -> float | None:
    if value is None and optional:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise InvalidExecutionIntent(f"invalid {name}")
    try:
        decimal = Decimal(str(value))
        number = float(decimal)
        if not decimal.is_finite() or not math.isfinite(number) or number <= 0 or Decimal(str(number)) != decimal:
            raise ValueError(name)
    except (ValueError, TypeError, OverflowError, InvalidOperation) as exc:
        raise InvalidExecutionIntent(f"invalid {name}") from exc
    return number


def canonical_intent(intent: Any) -> dict[str, Any]:
    """Validate all execution-affecting fields; reject unknown or lossy input."""
    if not isinstance(intent, dict) or set(intent) != FIELDS:
        raise InvalidExecutionIntent("incomplete or unknown intent fields")
    result = {
        name: _text(intent[name], name)
        for name in ("account_id", "broker_account_scope", "order_id", "symbol", "side", "order_type", "strategy_id")
    }
    if result["side"] not in {"BUY", "SELL"} or result["order_type"] not in {"MARKET", "LIMIT", "STOP"}:
        raise InvalidExecutionIntent("invalid side or order type")
    if result["symbol"] != result["symbol"].upper():
        raise InvalidExecutionIntent("symbol must be canonical uppercase")
    result["quantity"] = _number(intent["quantity"], "quantity")
    for name in ("price", "stop_price", "stop_loss", "take_profit"):
        result[name] = _number(intent[name], name, optional=True)
    if result["order_type"] != "MARKET" and (result["stop_loss"] is not None or result["take_profit"] is not None):
        raise InvalidExecutionIntent("pending paper orders cannot retain protective brackets")
    if result["order_type"] == "LIMIT" and result["price"] is None:
        raise InvalidExecutionIntent("limit price required")
    if result["order_type"] == "STOP" and result["stop_price"] is None:
        raise InvalidExecutionIntent("stop price required")
    metadata = intent["metadata"]
    if not isinstance(metadata, dict) or set(metadata) - {"model_version", "fallback", "confidence", "source"}:
        raise InvalidExecutionIntent("unsupported execution metadata")
    for name in ("model_version", "source"):
        if name in metadata:
            _text(metadata[name], name)
    if "fallback" in metadata and type(metadata["fallback"]) is not bool:
        raise InvalidExecutionIntent("invalid fallback")
    if "confidence" in metadata:
        value = metadata["confidence"]
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or not 0 <= value <= 1
        ):
            raise InvalidExecutionIntent("invalid confidence")
    result["metadata"] = dict(metadata)
    return result


def encode_intent(intent: dict[str, Any]) -> str:
    return json.dumps(
        {"execution_intent_v1": canonical_intent(intent)}, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def intent_from_request(request: Any) -> dict[str, Any]:
    return canonical_intent(
        {
            "account_id": request.account_id,
            "broker_account_scope": request.broker_account_scope,
            "order_id": request.request_id,
            "symbol": request.symbol,
            "side": request.side,
            "quantity": request.quantity,
            "order_type": request.order_type,
            "price": request.price,
            "stop_price": request.stop_price,
            "stop_loss": request.stop_loss,
            "take_profit": request.take_profit,
            "strategy_id": request.strategy_id,
            "metadata": request.metadata,
        }
    )
