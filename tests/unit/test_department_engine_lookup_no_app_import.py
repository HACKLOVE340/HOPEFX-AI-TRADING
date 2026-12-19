"""Looking up a running engine must not import and initialize the app."""

import builtins
import sys
from types import SimpleNamespace

from ai.departments.markets_execution import _resolve_engine
from execution.engine import ExecutionEngine


def test_absent_app_is_not_imported_by_engine_lookup(monkeypatch):
    monkeypatch.delitem(sys.modules, "app", raising=False)
    monkeypatch.setattr(ExecutionEngine, "_instance", None, raising=False)
    original_import = builtins.__import__
    attempts = []

    def track_import(name, *args, **kwargs):
        if name == "app":
            attempts.append(name)
            raise AssertionError("engine lookup must not import app")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", track_import)
    assert _resolve_engine() is None
    assert attempts == []
    assert "app" not in sys.modules


def test_already_loaded_app_accessor_is_used(monkeypatch):
    expected = object()
    monkeypatch.setattr(ExecutionEngine, "_instance", None, raising=False)
    monkeypatch.setitem(sys.modules, "app", SimpleNamespace(get_execution_engine=lambda: expected))
    assert _resolve_engine() is expected


def test_registered_engine_takes_precedence(monkeypatch):
    expected = object()
    monkeypatch.setattr(ExecutionEngine, "_instance", expected, raising=False)
    monkeypatch.setitem(sys.modules, "app", SimpleNamespace(get_execution_engine=lambda: object()))
    assert _resolve_engine() is expected


def test_unreadable_loaded_accessor_fails_closed(monkeypatch):
    def fail():
        raise RuntimeError("not ready")

    monkeypatch.setattr(ExecutionEngine, "_instance", None, raising=False)
    monkeypatch.setitem(sys.modules, "app", SimpleNamespace(get_execution_engine=fail))
    assert _resolve_engine() is None
