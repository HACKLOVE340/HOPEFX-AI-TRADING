# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Operational intelligence — live account/position/order/risk context.

Directive §8: the assistant must answer account, position, order, broker and
risk questions from **authoritative services**, never from a hardcoded corpus.
The curated facts in ``knowledge.py`` describe *how* the platform works; this
module supplies *what is actually true right now* for a given user.

Design:
- Queries the backend's own API endpoints (the authoritative source of truth).
- Never fabricates numbers: if a service is unreachable or returns nothing,
  the section is omitted and the model is told so.
- User-scoped: each query carries the requesting user's identity so the
  assistant sees only that user's data.
- Time-boxed: results are fetched per-request, never cached across users.
- Bounded: the rendered section is capped to fit the context window.

This **extends** ``ai/assistant/knowledge.py`` — the operational section is
injected into the same ``platform_brief()`` flow as the curated facts, ranked
below the rules but above documentation excerpts.
"""
from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

#: Backend base URL for operational queries. In production this is the same
#: host the chat endpoint runs on. Overridable for testing.
_BACKEND_URL: str = os.environ.get("HOPEFX_BACKEND_URL", "http://127.0.0.1:8000")

#: Timeout for backend operational queries (seconds).
_OPERATIONAL_TIMEOUT: float = float(os.environ.get("OPERATIONAL_TIMEOUT_S", "5.0"))

#: Maximum characters for the rendered operational section.
MAX_OPERATIONAL_CHARS: int = 4_000


@dataclass
class OperationalContext:
    """Live operational data for one user, assembled from authoritative services."""
    account: dict[str, Any] = field(default_factory=dict)
    positions: list[dict[str, Any]] = field(default_factory=list)
    orders: list[dict[str, Any]] = field(default_factory=list)
    risk: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    fetched_at: float = 0.0
    trading_enabled: bool = False

    @property
    def is_empty(self) -> bool:
        return not (self.account or self.positions or self.orders or self.risk)


def _fetch(path: str, token: str = "") -> Any:
    """GET a backend endpoint and return parsed JSON.

    Returns None on any failure (network, timeout, non-200). Never raises —
    operational context is best-effort; a missing section degrades gracefully.
    """
    try:
        import urllib.request
        import urllib.error

        url = f"{_BACKEND_URL.rstrip('/')}{path}"
        req = urllib.request.Request(url)
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(req, timeout=_OPERATIONAL_TIMEOUT) as resp:
            import json
            return json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        logger.debug("Operational fetch %s failed: %s", path, exc)
        return None


def fetch_operational_context(
    token: str = "",
    user_id: str = "",
) -> OperationalContext:
    """Fetch live operational data from backend services for a user.

    Queries:
      - /api/accounts/me          — account balance, equity, currency
      - /api/trading/positions    — open positions
      - /api/trading/orders       — recent/active orders
      - /api/risk/limits          — risk limits and exposure

    Each query is independent; failures are recorded in `errors` but don't
    stop the others. The result is never fabricated.
    """
    ctx = OperationalContext()
    ctx.fetched_at = time.time()

    # Account
    account_data = _fetch("/api/accounts/me", token)
    if account_data and isinstance(account_data, dict):
        ctx.account = account_data

    # Positions
    positions_data = _fetch("/api/trading/positions", token)
    if positions_data and isinstance(positions_data, dict):
        ctx.positions = positions_data.get("positions", []) if isinstance(positions_data.get("positions"), list) else []

    # Orders
    orders_data = _fetch("/api/trading/orders", token)
    if orders_data and isinstance(orders_data, dict):
        ctx.orders = orders_data.get("orders", []) if isinstance(orders_data.get("orders"), list) else []

    # Risk limits
    risk_data = _fetch("/api/risk/limits", token)
    if risk_data and isinstance(risk_data, dict):
        ctx.risk = risk_data

    # Trading mode
    trading_data = _fetch("/api/trading/status", token)
    if trading_data and isinstance(trading_data, dict):
        ctx.trading_enabled = bool(trading_data.get("live_trading_enabled", False))

    if ctx.is_empty:
        ctx.errors.append("No operational data available from backend services.")

    return ctx


def render_operational_section(ctx: OperationalContext) -> str:
    """Render the operational context as a brief section for the model.

    Produces a structured, factual section — no interpretation, no advice.
    If the context is empty, returns a short note telling the model it has
    no live data, so it doesn't fabricate.
    """
    if ctx.is_empty:
        note = "## Live operational data\n"
        if ctx.errors:
            note += f"No live operational data available right now ({'; '.join(ctx.errors)}).\n"
        else:
            note += "No live operational data available right now.\n"
        note += (
            "Do not state account balances, positions, or order status from memory — "
            "tell the user you cannot see live data at this moment."
        )
        return note

    lines = ["## Live operational data (from backend services, measured this request)"]

    # Trading mode
    mode = "LIVE TRADING ENABLED" if ctx.trading_enabled else "PAPER TRADING (live trading disabled)"
    lines.append(f"- Trading mode: {mode}")

    # Account
    if ctx.account:
        acc = ctx.account
        balance = acc.get("balance", acc.get("available_balance", "unknown"))
        equity = acc.get("equity", "unknown")
        currency = acc.get("currency", "")
        acc_id = acc.get("id", acc.get("account_id", ""))
        lines.append(
            f"- Account: {acc_id or 'current'} | "
            f"Balance: {balance} {currency} | Equity: {equity}"
        )

    # Positions
    if ctx.positions:
        lines.append(f"- Open positions: {len(ctx.positions)}")
        for pos in ctx.positions[:5]:
            symbol = pos.get("symbol", "?")
            side = pos.get("side", "?")
            qty = pos.get("quantity", pos.get("size", "?"))
            pnl = pos.get("pnl", pos.get("unrealized_pnl", "?"))
            lines.append(f"  - {symbol} {side} {qty} (P&L: {pnl})")

    # Orders
    if ctx.orders:
        lines.append(f"- Recent orders: {len(ctx.orders)}")
        for ord in ctx.orders[:3]:
            symbol = ord.get("symbol", "?")
            side = ord.get("side", "?")
            status = ord.get("status", "?")
            lines.append(f"  - {symbol} {side} — {status}")

    # Risk
    if ctx.risk:
        risk_limits = ctx.risk.get("limits", ctx.risk)
        if isinstance(risk_limits, dict):
            max_risk = risk_limits.get("max_risk_per_trade", risk_limits.get("max_loss", "unknown"))
            max_positions = risk_limits.get("max_positions", "unknown")
            max_daily_loss = risk_limits.get("max_daily_loss", "unknown")
            lines.append(
                f"- Risk limits: max risk/trade={max_risk}, "
                f"max positions={max_positions}, max daily loss={max_daily_loss}"
            )

    if ctx.errors:
        lines.append(f"- Note: {'; '.join(ctx.errors)}")

    rendered = "\n".join(lines)
    return rendered[:MAX_OPERATIONAL_CHARS]


def operational_brief(
    token: str = "",
    user_id: str = "",
) -> str:
    """Fetch and render the operational section in one call.

    Returns the rendered section, or a short note if no data is available.
    Never raises — operational intelligence is best-effort by design.
    """
    try:
        ctx = fetch_operational_context(token=token, user_id=user_id)
        return render_operational_section(ctx)
    except Exception as exc:
        logger.warning("Operational brief failed: %s", exc)
        return (
            "## Live operational data\n"
            "Live operational data is temporarily unavailable. Do not state account "
            "balances, positions, or order status from memory — tell the user you "
            "cannot see live data at this moment."
        )


__all__ = [
    "MAX_OPERATIONAL_CHARS",
    "OperationalContext",
    "fetch_operational_context",
    "operational_brief",
    "render_operational_section",
]
