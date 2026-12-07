# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""`TickBarCollector.attach()` with no argument must reach the real orchestrator.

`app.py` calls `get_tick_bar_collector().attach()` with no argument. The default
path imported `get_market_data_orchestrator` from `data_layer.orchestrator`, a name
that module has never defined; the ImportError was caught and logged at DEBUG, and
`attach()` returned False. So in production no tick ever reached the bar builder and
minute candles never moved, while startup logged only "(no feed to aggregate)".
`scripts/ci/gate_broken_imports.py` found it; this pins the behaviour.
"""

from __future__ import annotations

import importlib
import sys

from data_layer.tick_bars import TickBarCollector

importlib.import_module("data_layer.orchestrator")
# `data_layer/__init__` re-exports the `orchestrator` OBJECT under the same name as the submodule,
# so `import data_layer.orchestrator as m` binds the object, not the module. Take the module itself.
orch_module = sys.modules["data_layer.orchestrator"]


class _FakeOrchestrator:
    def __init__(self) -> None:
        self.subscribed: list[str] = []

    def subscribe_ticks(self, name, callback) -> None:
        self.subscribed.append(name)


def test_attach_without_argument_subscribes_to_the_module_singleton(monkeypatch):
    fake = _FakeOrchestrator()
    monkeypatch.setattr(orch_module, "orchestrator", fake)
    collector = TickBarCollector()
    assert collector.attach() is True
    assert fake.subscribed == ["ohlcv_tick_bars"]


def test_attach_is_still_false_when_there_is_no_orchestrator(monkeypatch):
    """The degradation path survives: no singleton means False, not a crash."""
    monkeypatch.setattr(orch_module, "orchestrator", None)
    assert TickBarCollector().attach() is False
