"""T0-02 (owner decision 2026-11-27, option B): anonymous routes decided by category.

* Market-data and analysis routes require a token (``/api/dom``, ``/api/timesales``,
  ``/api/orderflow``, ``/api/news``, ``/api/macro``, ``/api/dashboard``,
  ``/api/sentiment``, ``/api/stream``, ``/ws/live/stats``, ``/stream``), and their
  ``/api/v1`` mirrors follow them.
* The diagnostic health routes ``/health/detailed`` and ``/health/ledger`` require
  an admin token.
* The public ``/api/health`` summaries stay public.

Routes a real caller needs unauthenticated stay as they are and are recorded as
needing an owner decision: ``/metrics`` (Prometheus scrapes it, ``prometheus.yml``),
``/health/invariants`` (``scripts/invariant_soak.py`` polls it with no token)
and the API docs (``/api/docs``, ``/api/docs/oauth2-redirect``, ``/openapi.json``,
``/api/redoc``), which ``app.py`` already disables when ``APP_ENV=production``. They
moved from ``/docs`` on 2026-12-15, so the React ``DocsPage`` owns ``/docs``.

The requirement is MEASURED by running each route's own dependency tree as each
persona (``scripts/route_auth_matrix.py::measure``), not read from the matrix file,
so this test fails on a tree where the dependency is missing.
"""

from __future__ import annotations

import pytest

from scripts import route_auth_matrix as matrix_tool

TOKEN_PREFIXES = (
    "/api/dom",
    "/api/timesales",
    "/api/orderflow",
    "/api/news",
    "/api/macro",
    "/api/dashboard",
    "/api/sentiment",
    "/api/stream",
)
TOKEN_EXACT = ("/ws/live/stats", "/stream")
ADMIN_EXACT = ("/health/detailed", "/health/ledger")
PUBLIC_EXACT = ("/api/health", "/api/health/", "/api/health/components", "/api/health/deep", "/api/health/metrics")


def _mirror(path: str) -> str:
    return "/api/v1" + path[len("/api") :]


@pytest.fixture(scope="module")
def measured():
    app = matrix_tool.load_app()
    routes = matrix_tool.mounted_routes(app)
    return matrix_tool.measure_all(app, routes)


def _keys(measured, pred):
    return sorted(k for k in measured if k.startswith("GET ") and pred(k.split(" ", 1)[1]))


def test_market_data_and_analysis_routes_require_a_token(measured):
    def is_target(path: str) -> bool:
        bare = path.replace("/api/v1/", "/api/", 1)
        return bare.startswith(TOKEN_PREFIXES) or path in TOKEN_EXACT

    keys = _keys(measured, is_target)
    assert len(keys) >= 80, f"expected the market-data routes and their mirrors, found {len(keys)}"
    open_ = [k for k in keys if measured[k].get("auth") != "token"]
    assert not open_, f"served without a token: {open_}"


def test_every_market_data_mirror_has_its_twin(measured):
    for key in _keys(
        measured, lambda p: p.startswith("/api/v1/") and p.replace("/api/v1/", "/api/", 1).startswith(TOKEN_PREFIXES)
    ):
        twin = "GET " + key.split(" ", 1)[1].replace("/api/v1/", "/api/", 1)
        assert measured.get(twin, {}).get("auth") == measured[key].get("auth"), f"{key} does not follow {twin}"


def test_diagnostic_health_routes_require_an_admin(measured):
    for path in ADMIN_EXACT:
        m = measured[f"GET {path}"]
        assert m.get("auth") == "token" and m.get("min_role") in ("admin", "superadmin"), f"{path}: {m}"


def test_the_public_health_summaries_stay_public(measured):
    for path in PUBLIC_EXACT:
        for p in (path, _mirror(path)):
            assert measured[f"GET {p}"].get("auth") == "anonymous", f"{p} should stay public"
