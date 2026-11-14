# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""An unreadable book and an empty book are different answers, and a missing mark is not zero.

`GET /api/portfolio/positions` returned `{"positions": [], "total": 0}` for three different
situations: the account could not be isolated, the broker client had no position read, and the
account genuinely held nothing. The first two are failures and the third is a measurement, and a
portfolio page cannot tell an operator which one it is looking at (F-225's rule, on this surface).

The same handler also coerced every figure with `float(getattr(p, "current_price", 0.0))`, so a
broker that did not report a mark produced a `0.00` price — which then divides a P&L and a
portfolio weight into numbers nobody measured.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

pytestmark = pytest.mark.unit


def _call(monkeypatch: pytest.MonkeyPatch, broker: Any) -> dict[str, Any]:
    import asyncio

    from api import portfolio

    async def _broker(_user: Any) -> Any:
        return broker

    monkeypatch.setattr(portfolio, "_user_broker", _broker)

    user = SimpleNamespace(sub="user-1", role="trader")
    return asyncio.run(portfolio.portfolio_positions(user))


def test_an_unreadable_account_is_not_an_empty_one(monkeypatch: pytest.MonkeyPatch) -> None:
    body = _call(monkeypatch, None)
    assert body["positions"] == []
    assert body["total"] is None, "a total of 0 claims the book was read"
    assert "positions" in body["unmeasured"]
    assert "isolated" in body["unmeasured"]["positions"]


def test_a_broker_without_a_position_read_is_named_as_such(monkeypatch: pytest.MonkeyPatch) -> None:
    body = _call(monkeypatch, SimpleNamespace())
    assert body["total"] is None
    assert "exposes no position read" in body["unmeasured"]["positions"]


def test_a_missing_mark_is_absent_rather_than_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    held = SimpleNamespace(
        symbol="XAUUSD",
        side="long",
        quantity=0.5,
        entry_price=2000.0,
        current_price=None,
        unrealised_pnl=None,
        market_value=None,
    )

    class _Broker:
        async def get_positions(self):
            return [held]

    body = _call(monkeypatch, _Broker())
    assert body["total"] == 1
    row = body["positions"][0]
    assert row["current_price"] is None
    assert row["unrealised_pnl"] is None
    assert row["market_value"] is None
    assert row["entry_price"] == 2000.0


def test_a_real_zero_from_the_broker_survives(monkeypatch: pytest.MonkeyPatch) -> None:
    """The control: a broker that says 0.0 is reporting a measurement, not an absence."""
    flat = SimpleNamespace(
        symbol="EURUSD",
        side="short",
        quantity=1.0,
        entry_price=1.1,
        current_price=1.1,
        unrealised_pnl=0.0,
        market_value=1.1,
    )

    class _Broker:
        async def get_positions(self):
            return [flat]

    body = _call(monkeypatch, _Broker())
    assert body["positions"][0]["unrealised_pnl"] == 0.0
    assert body["positions"][0]["market_value"] == 1.1
    assert "positions" not in body["unmeasured"]
