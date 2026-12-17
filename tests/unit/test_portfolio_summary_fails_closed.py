# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A failed broker read is not an empty portfolio or a zero-valued account."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

pytestmark = pytest.mark.unit


def _call(monkeypatch: pytest.MonkeyPatch, broker: Any) -> dict[str, Any]:
    from api import portfolio

    async def _user_broker(_user: Any) -> Any:
        return broker

    monkeypatch.setattr(portfolio, "_user_broker", _user_broker)
    monkeypatch.setattr(portfolio, "_get_rebalancer", lambda: None)
    user = SimpleNamespace(sub="summary-test-user", role="trader")
    return asyncio.run(portfolio.portfolio_summary(user))


def test_unavailable_account_is_not_reported_as_a_zero_balance(monkeypatch: pytest.MonkeyPatch) -> None:
    body = _call(monkeypatch, None)

    assert body["equity"] is None
    assert body["balance"] is None
    assert body["open_positions"] is None
    assert "could not be isolated" in body["unmeasured"]["equity"]
    assert "could not be isolated" in body["unmeasured"]["open_positions"]


def test_failed_broker_reads_are_reported_separately_from_valid_empty_book(monkeypatch: pytest.MonkeyPatch) -> None:
    class FailedBroker:
        async def get_account(self):
            raise OSError("account service unavailable")

        async def get_positions(self):
            raise OSError("position service unavailable")

    body = _call(monkeypatch, FailedBroker())

    assert body["equity"] is None
    assert body["balance"] is None
    assert body["open_positions"] is None
    assert body["unmeasured"]["equity"] == "the broker account read failed"
    assert body["unmeasured"]["open_positions"] == "the broker position read failed"


def test_a_successful_zero_and_empty_book_remain_measured_zeros(monkeypatch: pytest.MonkeyPatch) -> None:
    class EmptyBroker:
        async def get_account(self):
            return {"equity": 0, "balance": 0, "unrealised_pnl": 0, "realised_pnl": 0}

        async def get_positions(self):
            return []

    body = _call(monkeypatch, EmptyBroker())

    assert body["equity"] == 0
    assert body["balance"] == 0
    assert body["open_positions"] == 0
    assert "equity" not in body["unmeasured"]
    assert "open_positions" not in body["unmeasured"]
