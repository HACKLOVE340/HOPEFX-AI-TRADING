"""Data Ops reads the engine the feeds actually write to.

The council reported `not measured: no data quality engine is constructed in
this process` on a platform whose gold feed manager and data orchestrator both
import `data_layer.quality.engine.dqe` and validate every tick against it. The
handler looked only at `app_state`, found nothing there, and declared the process
blind while the singleton beside it held per-source health.

These tests pin the resolution order and — more importantly — that an empty
answer is not a healthy one.
"""

from __future__ import annotations

from ai.departments import data_ops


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
    monkeypatch.setattr(
        "data_layer.quality.engine.dqe",
        _Engine({"twelvedata": {"is_alive": False}}),
    )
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
    monkeypatch.setattr("data_layer.quality.engine.dqe", _Engine(health))
    from core.app_state import app_state

    monkeypatch.setattr(app_state, "data_quality_engine", None, raising=False)
    result = data_ops.stale_sources()
    assert result["stale"] == ["b"]
    assert result["checked"] == ["a", "b"]
