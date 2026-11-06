"""The authorised scan runner must be reachable on the production app.

Production runs ``python app.py``, which registers routers through
``core/router_registry.py``. ``api/server.py::create_api_app`` is not called on
that path, so a router mounted only there has no endpoints. Measured
2026-10-21: the production app had 1,359 routes and none under ``scans``,
while CLAUDE.md documents ``/api/superadmin/scans`` behind 2FA.
"""

import pytest


@pytest.fixture(scope="module")
def production_app():
    import app as production

    return production.app


def test_scan_routes_exist_on_the_production_app(production_app):
    """Behaviour, not the route table: an unauthenticated request must be
    refused (401/403), not answered 404. A 404 means the route is absent.
    The route table cannot be used here because /api/* routes are dispatched
    through a mounted sub-application."""
    from fastapi.testclient import TestClient

    response = TestClient(production_app).get("/api/superadmin/scans/targets")
    assert response.status_code in (401, 403), (
        f"/api/superadmin/scans/targets answered {response.status_code}; expected 401/403 (route present, auth required)"
    )


def test_every_scan_route_depends_on_superadmin_2fa():
    from api.superadmin._shared import require_superadmin_2fa
    from security.authorized_scan.api import router as scan_router

    assert scan_router.routes, "scan router has no routes to check"
    for route in scan_router.routes:
        calls = [d.call for d in route.dependant.dependencies]
        assert require_superadmin_2fa in calls, f"{route.path} is not behind superadmin 2FA"


def test_tick_provider_is_wired_on_the_production_app(production_app):
    from security.authorized_scan import anomalies

    assert anomalies._default_tick_provider is not None, (
        "scan anomaly checks have no tick provider on the production app"
    )
