# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The chat assistant's READ-ONLY lookups and bounded internal research.

Every handler reaches the platform the way the user's own browser does —
``GET`` on the route the UI itself reads, carrying the user's token, through
``ai.assistant.caller`` — so the answer the model sees is the answer the user
would see, refusals included (a free plan's 403 on the balance route reaches
the assistant as the same 403). None of them reads ``app_state`` directly; none
of them can change anything.

Each returns a dict, never raises for an endpoint's answer, and says plainly
when it could not measure: ``available: false`` with a ``reason``. A tool that
turns "I could not read it" into numbers is the defect this repository keeps
finding in money paths, and a model would repeat the numbers as fact.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

#: Timeframes the chart tool accepts — the ones `/api/trading/ohlcv` maps.
CHART_TIMEFRAMES = ("15m", "1h", "4h", "1d", "1w")
_SYMBOL = re.compile(r"^[A-Za-z]{3,6}[/_]?[A-Za-z]{3,6}$")

#: An HTTP status at or above this is the endpoint refusing, not answering.
_HTTP_ERROR = 400
#: A timestamp larger than this is in milliseconds, not seconds (year 2286 in s).
_MS_THRESHOLD = 10_000_000_000
# Allow small upstream clock skew without calling a recent close future-dated.
_FUTURE_TIMESTAMP_TOLERANCE_S = 60
#: A change needs two closes.
_MIN_CLOSES_FOR_CHANGE = 2

#: Bars older than this are reported as stale, per timeframe (seconds).
_STALE_AFTER_S = {"15m": 3 * 3600, "1h": 6 * 3600, "4h": 24 * 3600, "1d": 4 * 86400, "1w": 14 * 86400}


def _caller(operator: str) -> tuple[Any, dict[str, Any] | None]:
    from ai.assistant.caller import current

    caller = current()
    if caller is None:
        return None, {"available": False, "reason": "no signed-in user is attached to this call"}
    if caller.subject != operator:
        # The bus passes the authenticated operator; the caller was bound by
        # the route. They must be the same person, or this is a cross-user read.
        return None, {"available": False, "reason": "refused: the bound caller is another user"}
    return caller, None


def _fetch(operator: str, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    caller, refusal = _caller(operator)
    if refusal is not None:
        return refusal
    try:
        status, body = caller.get(path, params)
    except Exception as exc:
        return {"available": False, "endpoint": path, "reason": f"request failed ({type(exc).__name__})"}
    out: dict[str, Any] = {"endpoint": path, "status": status}
    if status >= _HTTP_ERROR:
        detail = body.get("detail", body) if isinstance(body, dict) else body
        out.update(available=False, reason=detail)
        return out
    out.update(available=True, result=body)
    return out


def platform_status(*, operator: str) -> dict[str, Any]:
    """Current platform health from GET /api/status."""

    return _fetch(operator, "/api/status")


def recent_incidents(*, operator: str, limit: int = 10) -> dict[str, Any]:
    """Recent platform incidents from GET /api/status/incidents."""

    try:
        limit = max(1, min(int(limit), 20))
    except (TypeError, ValueError):
        limit = 10
    return _fetch(operator, "/api/status/incidents", {"limit": limit})


def model_health(*, operator: str) -> dict[str, Any]:
    """The prediction model's health and serving state from GET /api/ml/health.

    The route also returns ``live_*`` figures computed over every user's closed
    trades. They are not this user's, so they are removed before the result
    reaches a card or a prompt.
    """
    out = _fetch(operator, "/api/ml/health")
    result = out.get("result")
    if isinstance(result, dict):
        out["result"] = {k: v for k, v in result.items() if not str(k).startswith("live_")}
    return out


def trade_history(*, operator: str, limit: int = 20) -> dict[str, Any]:
    """The signed-in user's own recent trades — ``GET /api/trading/history``."""
    try:
        limit = max(1, min(int(limit), 50))
    except (TypeError, ValueError):
        limit = 20
    return _fetch(operator, "/api/trading/history", {"limit": limit})


def equity_curve(*, operator: str) -> dict[str, Any]:
    """The signed-in user's own equity curve — ``GET /api/trading/equity-curve``."""
    return _fetch(operator, "/api/trading/equity-curve")


def risk_status(*, operator: str) -> dict[str, Any]:
    """The user's risk snapshot — ``GET /api/trading/risk``, what the UI shows."""
    out = _fetch(operator, "/api/trading/risk")
    result = out.get("result")
    if isinstance(result, dict) and result.get("available") is False:
        # The route answered, but with a placeholder, not a reading.
        out["available"] = False
        out["reason"] = result.get("reason") or "the risk snapshot is not available"
    return out


def internal_research(*, operator: str, query: str = "") -> dict[str, Any]:
    """Bounded repository research; the bus injects the signed-in operator."""
    from ai.assistant import caller as caller_mod
    from ai.assistant.internal_research import search_internal_research

    if not str(operator or "").strip():
        return {
            "available": False,
            "status": "unavailable",
            "reason": "signed_in_user_scope_required",
            "scope": "unavailable",
            "items": [],
            "sources": [],
        }
    bound = caller_mod.current()
    if bound is None:
        return {
            "available": False,
            "status": "unavailable",
            "reason": "signed_in_user_required",
            "scope": "unavailable",
            "items": [],
            "sources": [],
        }
    if bound.subject != operator:
        return {
            "available": False,
            "status": "unavailable",
            "reason": "user_scope_mismatch",
            "scope": "unavailable",
            "items": [],
            "sources": [],
        }

    from ai.departments.news_intelligence import fetch_headlines
    from ai.departments.research import fetch_market_news

    return search_internal_research(
        query,
        news_loader=fetch_headlines,
        calendar_loader=fetch_market_news,
    )


def account_balance(*, operator: str) -> dict[str, Any]:
    """The user's balance — ``GET /api/billing/balance``, with its source split.

    That route already reports which store the figure came from and whether the
    sources agree (`BALANCE-SOURCE-SPLIT`); it is passed through, not
    re-derived, so the assistant cannot contradict the page.
    """
    out = _fetch(operator, "/api/billing/balance")
    result = out.get("result")
    if isinstance(result, dict) and result.get("balance_known") is False:
        out["available"] = False
        out["reason"] = "the balance could not be read; it is not zero"
    return out


def market_chart(*, operator: str, symbol: str = "XAUUSD", timeframe: str = "1d", limit: int = 60) -> dict[str, Any]:
    """Recent candles — ``GET /api/trading/ohlcv/{symbol}`` — with their age.

    That route can serve committed history when no live feed is configured,
    and its bars carry no provenance flag. So the age is derived here from the
    last bar and stated (`as_of`, `stale`): a months-old close presented as
    "the current price" is the stale-value defect in its plainest form.
    """
    symbol = str(symbol or "XAUUSD").strip()
    if not _SYMBOL.match(symbol):
        return {"available": False, "reason": f"not a symbol: {symbol!r}"}
    timeframe = str(timeframe or "1d").strip().lower()
    if timeframe not in CHART_TIMEFRAMES:
        return {"available": False, "reason": f"timeframe must be one of {', '.join(CHART_TIMEFRAMES)}"}
    try:
        limit = max(10, min(int(limit), 200))
    except (TypeError, ValueError):
        limit = 60
    canonical = symbol.replace("/", "").replace("_", "").upper()
    out = _fetch(operator, f"/api/trading/ohlcv/{canonical}", {"timeframe": timeframe, "limit": limit})
    bars = out.pop("result", None)
    if not out.get("available"):
        return out
    if not isinstance(bars, list) or not bars:
        return {**out, "available": False, "reason": "the endpoint returned no bars"}
    # Provenance is carried through, not stripped. The route declares `source`
    # and `historical_only` on every bar; copying only the OHLC fields dropped
    # them, so a synthetic or months-old close reached the model indistinguishable
    # from a live one. `ai/live_provenance.py` classifies the set and says which.
    clean = [
        {k: bar.get(k) for k in ("timestamp", "open", "high", "low", "close", "source", "historical_only")}
        for bar in bars[-limit:]
        if isinstance(bar, dict)
    ]
    if not clean:
        return {**out, "available": False, "reason": "the endpoint returned no usable bars"}
    last_ts = _as_datetime(clean[-1]["timestamp"])
    closes = [float(close) for bar in clean if (close := bar.get("close")) is not None]
    highs = [float(high) for bar in clean if (high := bar.get("high")) is not None]
    lows = [float(low) for bar in clean if (low := bar.get("low")) is not None]
    age_s = (datetime.now(UTC) - last_ts).total_seconds() if last_ts else None
    summary = {
        "symbol": canonical,
        "timeframe": timeframe,
        "bars": len(clean),
        "first_close": closes[0] if closes else None,
        "last_close": closes[-1] if closes else None,
        "change_pct": round((closes[-1] / closes[0] - 1) * 100, 3)
        if len(closes) >= _MIN_CLOSES_FOR_CHANGE and closes[0]
        else None,
        "high": max(highs) if highs else None,
        "low": min(lows) if lows else None,
        "as_of": last_ts.isoformat() if last_ts else None,
        "stale": age_s is None or age_s < -_FUTURE_TIMESTAMP_TOLERANCE_S or age_s > _STALE_AFTER_S[timeframe],
    }
    # Say where it came from, in the answer itself, using the same vocabulary
    # the governed-task evidence uses. `counts_as_live_price` is the field a
    # reader (or a model) needs in order not to present history as the price.
    from ai.live_provenance import from_bars

    summary["provenance"] = from_bars(clean, as_of=summary.get("as_of"))
    return {**out, "summary": summary, "bars": clean}


def _as_datetime(value: Any) -> datetime | None:
    try:
        if isinstance(value, int | float):
            seconds = value / 1000 if value > _MS_THRESHOLD else value
            return datetime.fromtimestamp(seconds, tz=UTC)
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


__all__ = [
    "CHART_TIMEFRAMES",
    "account_balance",
    "internal_research",
    "market_chart",
    "model_health",
    "trade_history",
    "equity_curve",
    "platform_status",
    "recent_incidents",
    "risk_status",
]
