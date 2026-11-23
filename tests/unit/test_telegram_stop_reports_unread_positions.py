# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Telegram /stop must not report "Closed 0 position(s)" when it never read them.

Broker adapters raise ``BrokerUnavailableError`` when they cannot read
positions (97108ffcf). ``/stop`` caught that at DEBUG and replied with the same
text as an account that was genuinely flat, so an operator pulling the
emergency stop was told nothing was open while the exposure was unknown.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from brokers.base import BrokerUnavailableError
from notifications.telegram_bot import TelegramBot


class _Message:
    def __init__(self) -> None:
        self.replies: list[str] = []

    async def reply_text(self, text: str, **_kwargs: Any) -> None:
        self.replies.append(text)


class _UnreadableBroker:
    def __init__(self) -> None:
        self.closed: list[str] = []

    async def get_positions(self) -> list[Any]:
        raise BrokerUnavailableError("IBKR get_positions: broker is not connected")

    async def close_position(self, symbol: str) -> bool:
        self.closed.append(symbol)
        return True


class _FlatBroker(_UnreadableBroker):
    async def get_positions(self) -> list[Any]:
        return []


class _RefusingBroker(_UnreadableBroker):
    async def get_positions(self) -> list[Any]:
        return [SimpleNamespace(symbol="XAUUSD"), SimpleNamespace(symbol="EURUSD")]

    async def close_position(self, symbol: str) -> bool:
        if symbol == "EURUSD":
            raise RuntimeError("venue refused")
        self.closed.append(symbol)
        return True


async def _stop(broker: Any) -> tuple[str, TelegramBot]:
    bot = TelegramBot(token="token", app_state=SimpleNamespace(broker=broker))
    message = _Message()
    await bot._cmd_stop(SimpleNamespace(message=message), None)
    assert len(message.replies) == 1
    return message.replies[0], bot


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch):
    monkeypatch.setenv("SIGNAL_ENGINE_AUTO_TRADE", "true")


@pytest.mark.asyncio
async def test_an_unreadable_book_is_not_reported_as_zero_closed(caplog):
    reply, bot = await _stop(_UnreadableBroker())
    assert bot._paused is True
    assert "Closed 0 position(s)" not in reply
    assert "could not be read" in reply
    assert "not connected" in reply
    assert any(r.levelname in ("ERROR", "CRITICAL") for r in caplog.records)


@pytest.mark.asyncio
async def test_a_genuinely_flat_book_still_reports_zero_closed():
    reply, _ = await _stop(_FlatBroker())
    assert "Closed 0 position(s)" in reply
    assert "could not be read" not in reply


@pytest.mark.asyncio
async def test_a_failed_close_is_reported_not_suppressed(caplog):
    broker = _RefusingBroker()
    reply, _ = await _stop(broker)
    assert broker.closed == ["XAUUSD"]
    assert "Closed 1 position(s)" in reply
    assert "1 close(s) failed" in reply
    assert "EURUSD" in reply
    assert any(r.levelname in ("ERROR", "CRITICAL") for r in caplog.records)
