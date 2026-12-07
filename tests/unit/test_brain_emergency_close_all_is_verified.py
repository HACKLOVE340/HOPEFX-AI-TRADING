# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Lane 1 item 8 (brain): an emergency close-all is done only when a read-back is flat.

``HOPEFXBrain._execute_emergency_stop`` broke out of its retry loop on any
answer that did not raise and logged it as "Closed N positions": an empty list,
``0``, ``False`` or a close-all that swallowed per-position errors all read as
done, while positions stayed open. Now each attempt is followed by a position
read; only a successful read showing no positions ends the loop, and a stop that
could not be verified flat is logged CRITICAL and says so in the notification.
"""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

pytestmark = pytest.mark.unit


def _pos(pid="p1"):
    return SimpleNamespace(
        id=pid,
        symbol="XAUUSD",
        side="LONG",
        quantity=1.0,
        entry_price=3300.0,
        current_price=3295.0,
        unrealized_pnl=-5.0,
    )


class _Broker:
    def __init__(self, positions, closes_after=None, read_error=None, answer=None):
        self.positions = list(positions)
        self.closes_after = closes_after  # attempt number at which close really works
        self.read_error = read_error
        self.answer = answer
        self.close_calls = 0

    def get_positions(self):
        if self.read_error:
            raise self.read_error
        return list(self.positions)

    async def close_all_positions(self):
        self.close_calls += 1
        if self.closes_after is not None and self.close_calls >= self.closes_after:
            self.positions = []
        return self.answer if self.answer is not None else []

    def cancel_all_orders(self):
        return []


def _brain(broker, monkeypatch):
    from brain import brain as brain_mod
    from brain.brain import BrainState, HOPEFXBrain, SystemState

    monkeypatch.setattr(brain_mod.asyncio, "sleep", AsyncMock())
    brain = HOPEFXBrain.__new__(HOPEFXBrain)
    brain.broker = broker
    brain.state = BrainState(timestamp=time.time(), system_state=SystemState.RUNNING)
    brain._state_lock = asyncio.Lock()
    brain._emergency_stop = False
    brain._running = True
    brain._shutdown_event = asyncio.Event()
    brain._safe_notify = AsyncMock()
    return brain


def _notified(brain):
    return brain._safe_notify.await_args.args[2]


def test_a_close_all_that_leaves_positions_is_retried_until_flat(monkeypatch):
    broker = _Broker([_pos()], closes_after=2)
    brain = _brain(broker, monkeypatch)
    asyncio.run(brain._execute_emergency_stop())
    assert broker.close_calls == 2, "an empty answer with positions still open was taken as done"
    assert _notified(brain)["positions_verified_flat"] is True


@pytest.mark.parametrize("answer", [[], 0, False])
def test_a_close_all_that_never_closes_is_reported_not_flat(monkeypatch, caplog, answer):
    broker = _Broker([_pos()], closes_after=None, answer=answer)
    brain = _brain(broker, monkeypatch)
    with caplog.at_level("INFO"):
        asyncio.run(brain._execute_emergency_stop())
    assert broker.close_calls == 3
    data = _notified(brain)
    assert data["positions_verified_flat"] is False
    assert data["open_positions"] == 1
    assert any(r.levelname == "CRITICAL" and "NOT verified flat" in r.getMessage() for r in caplog.records)


def test_an_unreadable_book_is_not_flat(monkeypatch):
    broker = _Broker([_pos()], closes_after=1, read_error=RuntimeError("broker down"))
    brain = _brain(broker, monkeypatch)
    asyncio.run(brain._execute_emergency_stop())
    assert broker.close_calls == 3, "close-all was taken as done without a readable book"
    assert _notified(brain)["positions_verified_flat"] is False


def test_a_verified_flat_stop_closes_once(monkeypatch):
    broker = _Broker([_pos()], closes_after=1)
    brain = _brain(broker, monkeypatch)
    asyncio.run(brain._execute_emergency_stop())
    assert broker.close_calls == 1
    assert _notified(brain)["positions_verified_flat"] is True
    assert brain._shutdown_event.is_set()
