# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Hyperopt endpoints were advertised in the schema and unreachable at runtime.

`core/startup_factories.py::init_hyperopt` called

    app.include_router(create_hyperopt_router())

which mounts the router's own `/hyperopt` prefix at the application root. That
runs during startup, after `core/page_routes.py` has installed its
`/{full_path:path}` SPA catch-all. Starlette matches the first route that fits,
so the catch-all handled the request, saw the path in the route table, and
answered:

    GET /hyperopt/strategies  ->  404 {"detail": "No route for GET /hyperopt/strategies"}

while `GET /api/hyperopt/strategies` reached the router and returned 403 from
its `professional` role gate — and while the OpenAPI schema still listed
`/hyperopt/run`, `/hyperopt/status/{job_id}`, `/hyperopt/strategies` and
`/hyperopt/metrics` as live paths. Both halves measured on a running dev server.

The mechanism is FastAPI's, not HOPEFX's: include a router after a catch-all and
the catch-all wins, while the route still appears in the schema. `test_a_router_
mounted_after_the_catchall_is_shadowed` reproduces it in five lines so the next
reader does not have to take this docstring's word for it.

The fix is to stop mounting from startup: `app.py` already includes the same
router at `/api/hyperopt` while the module is imported, before the catch-all.
The factory now verifies that mount and reports a failure when it is absent,
instead of adding a second copy nobody can reach.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from core.startup_factories import init_hyperopt

pytestmark = pytest.mark.unit


def _app_with_hyperopt_at_api() -> FastAPI:
    """The reachable arrangement: mounted under /api, before any catch-all."""
    from backtesting.hyperopt import create_hyperopt_router

    app = FastAPI()
    app.include_router(create_hyperopt_router(), prefix="/api")
    return app


@pytest.mark.asyncio
async def test_the_factory_does_not_mount_a_second_copy() -> None:
    """The defect was a duplicate mount, so count the routes before and after."""
    app = _app_with_hyperopt_at_api()
    before = len(app.routes)
    assert await init_hyperopt(MagicMock(), app) is True
    assert len(app.routes) == before, "init_hyperopt mounted a router that startup cannot reach"


@pytest.mark.asyncio
async def test_the_factory_reports_a_missing_mount_instead_of_hiding_it() -> None:
    """No mount at /api means the endpoints are gone. Say so; do not fake it."""
    app = FastAPI()
    assert await init_hyperopt(MagicMock(), app) is False
    assert not [r for r in app.routes if getattr(r, "path", "").startswith("/hyperopt")]


@pytest.mark.asyncio
async def test_the_factory_survives_an_app_without_a_route_table() -> None:
    """A MagicMock app is not a route table; that must be a refusal, not a crash."""
    assert await init_hyperopt(MagicMock(), MagicMock()) is False


def test_the_api_prefixed_path_still_dispatches() -> None:
    """The surface the fix keeps — and the one the frontend and docs name."""
    client = TestClient(_app_with_hyperopt_at_api())
    response = client.get("/api/hyperopt/strategies")
    # Reaches the router's own gate rather than the SPA catch-all: 403 and 401
    # both prove dispatch; 404 would mean the route is not there.
    assert response.status_code != 404, response.text


def test_a_router_mounted_after_the_catchall_is_shadowed() -> None:
    """Negative control for the whole finding.

    If this ever stops being true — because Starlette changes dispatch order,
    or because the catch-all is registered last — then the reason
    `init_hyperopt` refuses to mount is gone and this test says so.
    """
    app = FastAPI()

    @app.get("/{full_path:path}")
    async def catchall(full_path: str) -> dict[str, str]:
        return {"caught": full_path}

    late = APIRouter(prefix="/hyperopt")

    @late.get("/strategies")
    async def strategies() -> dict[str, bool]:
        return {"ok": True}

    app.include_router(late)  # after the catch-all, as a startup factory would

    client = TestClient(app)
    assert client.get("/hyperopt/strategies").json() == {"caught": "hyperopt/strategies"}
    assert "/hyperopt/strategies" in client.get("/openapi.json").json()["paths"], (
        "the shadowed route must still be advertised, which is what made this invisible"
    )
