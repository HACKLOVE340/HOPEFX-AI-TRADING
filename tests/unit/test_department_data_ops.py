"""Data Ops reads the engine the feeds actually write to.

The council reported `not measured: no data quality engine is constructed in
this process` on a platform whose gold feed manager and data orchestrator both
validate every tick against the process-level quality engine. The handler looked
only at `app_state`, found nothing there, and declared the process blind while
the singleton beside it held per-source health.

The singleton is reached through `data_layer.orchestrator.get_data_quality_engine()`
— the public surface — because `data_layer.quality` is an internal and gate G
refuses importing it from `core/`.

These tests pin the resolution order and — more importantly — that an empty
answer is not a healthy one.
"""

from __future__ import annotations

import sys

import data_layer.orchestrator  # noqa: F401 - registers the module in sys.modules

from ai.departments import data_ops


def _patch_engine(monkeypatch, engine) -> None:
    """Point the public accessor at `engine`.

    Patched on the module object in `sys.modules`, not by the dotted string
    `data_layer.orchestrator.get_data_quality_engine`: `data_layer/__init__.py`
    binds the NAME `orchestrator` to the singleton instance, so the package
    attribute `data_layer.orchestrator` is the instance and a string-based patch
    resolves to it and fails. `from data_layer.orchestrator import ...` works
    because the import system reads `sys.modules`, which is what this mirrors.
    """
    monkeypatch.setattr(sys.modules["data_layer.orchestrator"], "get_data_quality_engine", lambda: engine)


class _Engine:
    def __init__(self, health):
        self._health = health

    def get_source_health(self):
        return self._health


def test_an_injected_engine_is_used_as_given():
    result = data_ops.feed_health(engine=lambda: _Engine({"yfinance": {"is_alive": True}}))
    assert result["available"] is True
    assert result["sources"] == {"yfinance": {"is_alive": True}}


def test_the_process_singleton_is_the_fallback(monkeypatch):
    """`app_state` is empty in a worker; the feeds still validate into `dqe`."""
    from core.app_state import app_state

    monkeypatch.setattr(app_state, "data_quality_engine", None, raising=False)
    # Patched at the sanctioned seam, not at `data_layer.quality.engine.dqe`:
    # `data_layer.quality` is an internal (gate G refuses a direct import from
    # outside `data_layer/`), and `data_layer.orchestrator.get_data_quality_engine`
    # is the public accessor `core/app_state.py` calls. Rebinding the internal
    # module attribute would prove nothing about the path production takes.
    _patch_engine(monkeypatch, _Engine({"twelvedata": {"is_alive": False}}))
    result = data_ops.feed_health()
    assert result["available"] is True
    assert "twelvedata" in result["sources"]


def test_app_state_wins_when_something_installed_an_engine(monkeypatch):
    from core.app_state import app_state

    monkeypatch.setattr(app_state, "data_quality_engine", _Engine({"alpha": {"is_alive": True}}), raising=False)
    assert "alpha" in data_ops.feed_health()["sources"]


def test_an_engine_that_raises_is_unavailable_with_its_reason():
    def broken():
        raise RuntimeError("quality engine exploded")

    result = data_ops.feed_health(engine=broken)
    assert result["available"] is False
    assert "quality engine exploded" in result["reason"]
    assert "sources" not in result


def test_no_sources_is_an_empty_map_not_an_invented_one():
    result = data_ops.feed_health(engine=lambda: _Engine({}))
    assert result == {"available": True, "sources": {}}


def test_stale_sources_keeps_checked_apart_from_stale(monkeypatch):
    health = {"a": {"is_alive": True}, "b": {"is_alive": False}}
    _patch_engine(monkeypatch, _Engine(health))
    from core.app_state import app_state

    monkeypatch.setattr(app_state, "data_quality_engine", None, raising=False)
    result = data_ops.stale_sources()
    assert result["stale"] == ["b"]
    assert result["checked"] == ["a", "b"]
