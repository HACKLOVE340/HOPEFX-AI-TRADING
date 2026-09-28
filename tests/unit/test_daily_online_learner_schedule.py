"""The daily learner must continue across calendar boundaries."""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timezone
from types import ModuleType, SimpleNamespace

import pytest

from core import startup_factories as factories
from core.startup_factories import _seconds_until_next_ewc_run


@pytest.mark.unit
@pytest.mark.parametrize(
    ("now", "seconds"),
    [
        (datetime(2026, 9, 30, 23, 59, tzinfo=timezone.utc), 360),
        (datetime(2026, 12, 31, 23, 59, tzinfo=timezone.utc), 360),
        (datetime(2026, 9, 30, 0, 4, tzinfo=timezone.utc), 60),
        (datetime(2026, 9, 30, 0, 6, tzinfo=timezone.utc), 86340),
    ],
)
def test_next_ewc_tick_crosses_month_and_year_boundaries(now, seconds):
    assert _seconds_until_next_ewc_run(now) == seconds


@pytest.mark.unit
@pytest.mark.asyncio
async def test_daily_learner_preloads_each_symbol_and_cancels_schedule_cleanly(monkeypatch):
    module = ModuleType("ml.online_learner")
    calls = []
    learners = {}

    def get_learner(symbol, persist_path=None):
        calls.append((symbol, persist_path))
        return learners.setdefault(symbol, SimpleNamespace(_fitted=False, _update_count=0))

    module.get_online_learner = get_learner
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setenv("ML_HOURLY_ENABLED", "true")
    monkeypatch.setenv("ML_SYMBOLS", "XAU_USD, ,EUR_USD")
    monkeypatch.setenv("ONLINE_LEARNER_PERSIST", "false")
    state = SimpleNamespace(background_tasks=[])
    result = await factories.init_daily_online_learner(state)
    assert set(result) == {"XAU_USD", "EUR_USD"}
    assert calls == [
        ("XAU_USD", None),
        ("EUR_USD", None),
        ("XAU_USD", None),
        ("EUR_USD", None),
    ]
    assert len(state.background_tasks) == 1
    state.background_tasks[0].cancel()
    try:
        await state.background_tasks[0]
    except asyncio.CancelledError:
        pass
