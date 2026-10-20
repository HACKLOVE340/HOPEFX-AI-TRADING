"""The catalogue's fallback app is registered once per process, not once per read.

`describe_app()` runs for every catalogue read. Registering all routers takes about
2 s, so rebuilding the app each time made each read cost seconds (12 reads in the
sweep tests took about 28 s). This pins that a second read reuses the first build.
"""

from __future__ import annotations

import sys

import pytest

pytestmark = pytest.mark.unit


def test_the_fallback_app_is_registered_once_and_reused(monkeypatch):
    import core.router_registry as registry
    from ai.hub import app_surface

    monkeypatch.setattr(app_surface, "_FRESH_APP", None)
    monkeypatch.delitem(sys.modules, "app", raising=False)

    real = registry.register_routers
    calls: list[object] = []

    def counting(app, flags):
        calls.append(app)
        return real(app, flags)

    monkeypatch.setattr(registry, "register_routers", counting)

    first = app_surface._build_app()
    second = app_surface._build_app()

    assert first is second
    assert len(calls) == 1, "a second catalogue read must not register every router again"
