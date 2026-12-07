# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Lane 1 item 8 (brain): a failed position read is not a flat book.

``HOPEFXBrain._update_state`` set ``active_positions = {}`` and
``open_trades_count = 0`` when the broker's ``get_positions`` timed out or
raised. ``_reduce_exposure`` then found nothing to close under high margin, and
the state reported zero open trades for an account it could not see. It also
counted any truthy ``close_position`` answer (OANDA's ``{"status": "rejected"}``)
as "Reduced exposure".

Now a failed read keeps the last positions it did read, marks the view as not
current (``positions_known = False``), and ``_reduce_exposure`` reads the close
answer with ``interpret_broker_ack``.
"""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


def _brain(broker):
    from brain.brain import BrainState, HOPEFXBrain, SystemState

    brain = HOPEFXBrain.__new__(HOPEFXBrain)
    brain.broker = broker
    brain.state = BrainState(timestamp=time.time(), system_state=SystemState.RUNNING)
    brain._state_lock = asyncio.Lock()
    return brain


def _pos(pid="p1", pnl=-5.0):
    return SimpleNamespace(
        id=pid,
        symbol="XAUUSD",
        side="LONG",
        quantity=1.0,
        entry_price=3300.0,
        current_price=3295.0,
        unrealized_pnl=pnl,
    )


class _Broker:
    def __init__(self, positions=None, error=None, close_answer=True):
        self.positions = positions or []
        self.error = error
        self.close_answer = close_answer
        self.closed = []

    def get_positions(self):
        if self.error:
            raise self.error
        return self.positions

    async def close_position(self, pid):
        self.closed.append(pid)
        return self.close_answer


def _read_positions(brain):
    asyncio.run(brain._refresh_positions())


def test_a_good_read_is_known():
    brain = _brain(_Broker(positions=[_pos()]))
    _read_positions(brain)
    assert brain.state.positions_known is True
    assert brain.state.open_trades_count == 1


@pytest.mark.parametrize("error", [RuntimeError("broker down"), TimeoutError()])
def test_a_failed_read_keeps_the_last_known_book_and_says_it_is_stale(error):
    broker = _Broker(positions=[_pos()])
    brain = _brain(broker)
    _read_positions(brain)
    broker.error = error
    _read_positions(brain)
    assert brain.state.positions_known is False
    assert "p1" in brain.state.active_positions, "a failed read emptied the book"
    assert brain.state.open_trades_count == 1


def test_reduce_exposure_still_acts_on_the_last_known_book():
    broker = _Broker(positions=[_pos("a", -10.0), _pos("b", 5.0)])
    brain = _brain(broker)
    _read_positions(brain)
    broker.error = RuntimeError("down")
    _read_positions(brain)
    asyncio.run(brain._reduce_exposure())
    assert broker.closed == ["a"]


@pytest.mark.parametrize("answer", [{"status": "rejected"}, {"success": False}, None, False])
def test_reduce_exposure_does_not_count_an_unconfirmed_close(answer, caplog):
    broker = _Broker(positions=[_pos("a")], close_answer=answer)
    brain = _brain(broker)
    _read_positions(brain)
    with caplog.at_level("INFO"):
        asyncio.run(brain._reduce_exposure())
    assert "Reduced exposure: closed position a" not in caplog.text
