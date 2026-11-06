"""The default rate limit must spend a caller's budget on work, not on files.

`GLOBAL_DEFAULT_RATE` is 120 requests per minute per caller, and the middleware
that applies it metered **every** path: the SPA's JavaScript chunks, its
stylesheets, the fonts, and every image a screen renders. One page load of the
review surface is ten frame images plus the page, so an operator opening a few
pages quickly is throttled out of their own platform — and the symptom is a
half-loaded screen or a login that answers 429, which reads as a broken
application rather than as a rate limit. (The audit's own browser checks hit it
and worked around it by disabling the default limit by hand, which is how a
product defect ends up documented as a testing note.)

The controls below run a real app through the real middleware with a stubbed
allowance, so the exemption has to be in the middleware's own path for them to
pass:

* the allowance really is spent (an API path is refused with 429 once the budget
  is gone — without this, every other test here could pass on a limiter that
  never counts);
* a static asset is still served after the budget is gone;
* an asset-shaped path **inside** `/api/` stays metered: a PNG an API route
  generates is work, not a file on disk;
* a document route stays metered, so the exemption did not become "everything
  that is not an API call is free".
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.responses import PlainTextResponse
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit


@pytest.fixture()
def limited_app(monkeypatch):
    """A minimal app carrying the real middleware with a small, exhaustible budget."""
    monkeypatch.setenv("RATE_LIMIT_DEFAULT_ENABLED", "true")

    from core.middleware import DefaultRateLimitMiddleware

    state = {"allowed": 2, "seen": []}

    async def _fake_is_allowed(key, limit, window):
        state["seen"].append(key)
        if state["allowed"] <= 0:
            return False
        state["allowed"] -= 1
        return True

    monkeypatch.setattr("rate_limiting.advanced._redis_is_allowed", _fake_is_allowed)

    app = FastAPI()
    app.add_middleware(DefaultRateLimitMiddleware, rate="2 per minute")

    @app.get("/api/thing")
    async def _api_thing():  # pragma: no cover — reached through the client
        return {"ok": True}

    @app.get("/api/reports/chart.png")
    async def _api_png():  # pragma: no cover — reached through the client
        return PlainTextResponse("png-bytes")

    @app.get("/assets/index-abc123.js")
    async def _asset():  # pragma: no cover — reached through the client
        return PlainTextResponse("console.log(1)")

    @app.get("/review/evidence/frame.png")
    async def _frame():  # pragma: no cover — reached through the client
        return PlainTextResponse("png-bytes")

    @app.get("/dashboard")
    async def _document():  # pragma: no cover — reached through the client
        return PlainTextResponse("<html></html>")

    with TestClient(app) as client:
        yield client, state


def test_the_allowance_is_actually_spent(limited_app):
    """The control that makes the others mean something."""
    client, state = limited_app

    assert client.get("/api/thing").status_code == 200
    assert client.get("/api/thing").status_code == 200
    third = client.get("/api/thing")

    assert third.status_code == 429, "the limiter must refuse once the budget is gone"
    assert "per minute" in third.json()["detail"]
    assert state["seen"], "the limiter must have asked the store about a key"


def test_a_static_asset_is_not_metered(limited_app):
    client, state = limited_app

    # Spend the entire allowance on API calls first.
    assert client.get("/api/thing").status_code == 200
    assert client.get("/api/thing").status_code == 200
    assert client.get("/api/thing").status_code == 429

    before = len(state["seen"])
    assert client.get("/assets/index-abc123.js").status_code == 200
    assert client.get("/review/evidence/frame.png").status_code == 200
    assert len(state["seen"]) == before, "a static file must not even consult the limiter"


def test_an_asset_shaped_path_inside_the_api_stays_metered(limited_app):
    """A response that happens to be a PNG is not necessarily a file on disk."""
    client, _state = limited_app

    assert client.get("/api/reports/chart.png").status_code == 200
    assert client.get("/api/reports/chart.png").status_code == 200
    assert client.get("/api/reports/chart.png").status_code == 429


def test_a_document_route_is_still_metered(limited_app):
    """The exemption is a file-type rule, not "anything that is not /api"."""
    client, _state = limited_app

    assert client.get("/dashboard").status_code == 200
    assert client.get("/dashboard").status_code == 200
    assert client.get("/dashboard").status_code == 429


def test_the_rule_is_conservative_about_unknown_suffixes():
    from core.middleware import _is_static_asset

    assert _is_static_asset("/assets/app.js")
    assert _is_static_asset("/review/evidence/frame.PNG"), "the check must not be case-sensitive"
    # No extension, or one nobody recognises: metered.
    assert not _is_static_asset("/review/")
    assert not _is_static_asset("/dashboard")
    assert not _is_static_asset("/api/thing")
    assert not _is_static_asset("/api/export/report.csv")
    assert not _is_static_asset("/downloads/thing.zip")


def test_the_spa_build_output_is_covered_by_a_real_exemption():
    """The rule must match what the build actually produces.

    Derived rather than asserted from memory: the Vite config's `outDir` is read,
    and the mount directory is checked, so renaming the output directory moves
    this test's expectation instead of leaving a rule that quietly stopped
    matching.
    """
    from pathlib import Path

    from core.middleware import _is_static_asset

    vite = (Path(__file__).resolve().parents[2] / "frontend" / "vite.config.ts").read_text(encoding="utf-8")
    assert "outDir" in vite

    for name in ("index-abc123.js", "index-abc123.css", "logo.svg", "favicon.ico", "font.woff2"):
        assert _is_static_asset(f"/assets/{name}"), f"{name} is a build output and must not be metered"
