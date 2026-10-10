# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A failed tick flush must not silently destroy the ticks it was given.

`_flush_ticks` drains the buffer *before* it writes. That ordering is what
makes the batch atomic — the ticks are out of the buffer, so nothing else can
write them twice — but it also means the drain is unconditional and the write
is not. When the write raised, the original code logged "N ticks lost" and
returned, and the ticks were genuinely gone: popped from a buffer, handed to a
failed insert, dropped on the floor.

The loss is not visible downstream. A gap in the tick table is
indistinguishable from a market that did not trade, and every backfill,
spread metric and OHLCV rollup built on that table silently inherits it.

So the batch goes back at the *head* of the buffer when the write fails. A
failed insert is usually transient — a locked table, a reconnect in progress,
a full disk that clears — and a retry one interval later succeeds. The
alternative treats every blip as permanent.
"""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest

from data.real_time_price_engine import RealTimePriceEngine, Tick

pytestmark = pytest.mark.asyncio


def _tick(i: int = 0) -> Tick:
    return Tick(
        symbol="BTC-USD",
        timestamp=1_700_000_000 + i,
        bid=100.0 + i,
        ask=101.0 + i,
        mid=100.5 + i,
        volume=2.0,
        source="websocket",
    )


def _engine(session_factory=None) -> RealTimePriceEngine:
    return RealTimePriceEngine({}, session_factory=session_factory)


def _session_factory(session: MagicMock):
    @contextmanager
    def _cm():
        yield session

    return MagicMock(side_effect=_cm)


def _buffered_symbols(session: MagicMock) -> list[str]:
    """Every row handed to bulk_save_objects across all calls, in order."""
    return [row.symbol for call in session.bulk_save_objects.call_args_list for row in call.args[0]]


async def test_a_failed_write_puts_the_batch_back_at_the_head():
    """The ticks survive the failure, in their original order."""
    session = MagicMock()
    session.commit.side_effect = RuntimeError("disk full")
    eng = _engine(_session_factory(session))
    eng._tick_batch_size = 3

    for i in range(5):
        eng._tick_buffer.append(_tick(i))

    await eng._flush_ticks()

    # The three that were drained come back, oldest first, ahead of the two
    # that were never attempted.
    assert [t.timestamp for t in eng._tick_buffer] == [1_700_000_000 + i for i in (0, 1, 2, 3, 4)]


async def test_the_requeued_ticks_are_written_by_the_next_successful_flush():
    """The point of putting them back: the retry actually persists them."""
    session = MagicMock()
    session.commit.side_effect = [RuntimeError("transient"), None]
    eng = _engine(_session_factory(session))
    eng._tick_batch_size = 2

    eng._tick_buffer.append(_tick(0))
    eng._tick_buffer.append(_tick(1))

    await eng._flush_ticks()  # fails
    assert len(eng._tick_buffer) == 2

    await eng._flush_ticks()  # succeeds
    assert len(eng._tick_buffer) == 0
    # The first attempt inserted and then failed to commit, so count the
    # *committed* batch, not every insert that was ever attempted.
    committed = session.bulk_save_objects.call_args_list[-1].args[0]
    assert [r.timestamp.timestamp() for r in committed] == [1_700_000_000 + i for i in (0, 1)]
    assert session.commit.call_count == 2


async def test_none_are_lost_when_the_retry_succeeds():
    """Control: the retry path is not a second, slower way to drop data.

    Both flushes must attempt a write. The first fails *after* inserting, so
    counting rows alone would pass even when the tick was thrown away — it is
    the second attempt that proves the batch came back.
    """
    session = MagicMock()
    session.commit.side_effect = RuntimeError("transient")
    eng = _engine(_session_factory(session))
    eng._tick_batch_size = 2

    eng._tick_buffer.append(_tick(0))

    await eng._flush_ticks()
    session.commit.side_effect = None
    await eng._flush_ticks()

    assert session.bulk_save_objects.call_count == 2, "the tick was retried"
    assert session.commit.call_count == 2, "and the retry committed"
    assert len(eng._tick_buffer) == 0


async def test_a_failed_flush_still_does_not_raise():
    """The flush loop must survive a failure; that much was already right."""
    session = MagicMock()
    session.commit.side_effect = RuntimeError("disk full")
    eng = _engine(_session_factory(session))
    eng._tick_buffer.append(_tick())

    await eng._flush_ticks()  # must not raise


async def test_a_successful_flush_leaves_the_buffer_alone():
    """Control: nothing is requeued when the write worked.

    Without this, a repair that put *every* batch back would pass the tests
    above and duplicate every tick in the table.
    """
    session = MagicMock()
    eng = _engine(_session_factory(session))
    eng._tick_batch_size = 2
    for i in range(3):
        eng._tick_buffer.append(_tick(i))

    await eng._flush_ticks()

    assert len(eng._tick_buffer) == 1
    assert session.bulk_save_objects.call_count == 1

    await eng._flush_ticks()

    assert len(eng._tick_buffer) == 0
    assert len(_buffered_symbols(session)) == 3  # 2 then 1, no duplicates


async def test_the_buffer_stays_bounded_when_a_failure_never_clears():
    """The oldest ticks are sacrificed, and counted, not the newest.

    A permanently failing database must not grow the buffer without bound.
    Keeping the recent window and dropping the old tail is the honest
    trade-off: of two ticks that cannot both be stored, the recent one is
    worth more.
    """
    session = MagicMock()
    eng = _engine(_session_factory(session))
    eng._tick_batch_size = 2
    eng._tick_buffer = type(eng._tick_buffer)(maxlen=3)

    for i in range(3):
        eng._tick_buffer.append(_tick(i))

    def _write_then_fail(_rows):
        # The market does not stop while the database is down: two more ticks
        # arrive during the write, which is what makes the batch no longer fit.
        eng._tick_buffer.append(_tick(3))
        eng._tick_buffer.append(_tick(4))
        raise RuntimeError("disk full")

    session.bulk_save_objects.side_effect = _write_then_fail

    await eng._flush_ticks()

    assert len(eng._tick_buffer) == 3, "the buffer never exceeds its bound"
    # The newest survived; the two oldest of the failed batch did not.
    assert [t.timestamp for t in eng._tick_buffer] == [1_700_000_000 + i for i in (2, 3, 4)]


async def test_the_refusal_comes_from_the_repair():
    """Rule 1: remove the repair and the ticks are lost again.

    This is the defect, restated as a test — the batch is drained, the write
    fails, and nothing puts it back.
    """
    session = MagicMock()
    session.commit.side_effect = RuntimeError("disk full")
    eng = _engine(_session_factory(session))
    eng._tick_batch_size = 2

    async def _drop_on_failure():
        """The pre-repair shape: drain, try, and on failure only log."""
        if not eng._tick_buffer:
            return
        async with eng._tick_buffer_lock:
            batch = []
            for _ in range(min(eng._tick_batch_size, len(eng._tick_buffer))):
                if eng._tick_buffer:
                    batch.append(eng._tick_buffer.popleft())
        if not batch:
            return
        loop = asyncio.get_running_loop()
        try:
            await loop.run_in_executor(None, eng._persist_tick_batch, batch)
        except Exception:
            pass  # "logged as lost"

    for i in range(4):
        eng._tick_buffer.append(_tick(i))

    await _drop_on_failure()

    assert len(eng._tick_buffer) == 2, "the drained batch is gone for good"
    assert [t.timestamp for t in eng._tick_buffer] == [1_700_000_000 + i for i in (2, 3)]
