"""Every /api/security route refuses a non-admin, read routes included.

Page audit 2026-12 (S-01), measured: with a starter-plan trader's token,
GET /api/security/heal/{status,drift,patches,code-analysis/issues,
log-analysis/issues,claude-queue,diagnostics/report,diagnostics/remediation-log,
full-status} and /api/security/av/{status,threats} all answered 200, including
file paths and YARA matches. The pages (/security, /auto-heal) are admin-only
in the UI; the read routes only checked that the token decoded.

The route list is read from the routers themselves, so a route added later
without a gate fails here.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user


def _routers() -> dict[str, object]:
    from api.security.fixes import router as fixes_router
    from api.security_dashboard import router as dashboard_router
    from security.antivirus import av_router
    from security.global_fortress import security_router
    from security.self_healer import heal_router

    return {
        "heal": heal_router,
        "av": av_router,
        "dashboard": dashboard_router,
        "fortress": security_router,
        "fixes": fixes_router,
    }


def _cases() -> list[tuple[str, str, str]]:
    out = []
    for name, router in _routers().items():
        for route in router.routes:
            if isinstance(route, APIRoute):
                for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
                    out.append((name, method, route.path))
    return out


CASES = _cases()


@pytest.fixture(autouse=True)
def _tokens_carry_the_role(monkeypatch):
    """The heal/av modules also decode the bearer token themselves; the test
    token is its role, so both checks see the same caller."""
    import auth.jwt

    monkeypatch.setattr(auth.jwt, "decode_access_token", lambda token: {"sub": f"{token}-user", "role": token})


def _client(router_name: str, role: str) -> TestClient:
    app = FastAPI()
    app.include_router(_routers()[router_name])
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub=f"{role}-user", role=role)
    return TestClient(app, raise_server_exceptions=False, headers={"Authorization": f"Bearer {role}"})


def _path(path: str) -> str:
    return path.replace("{", "").replace("}", "")


def test_the_route_list_is_not_empty():
    names = {name for name, _m, _p in CASES}
    assert names == {"heal", "av", "dashboard", "fortress", "fixes"}
    assert ("heal", "GET", "/api/security/heal/status") in CASES
    assert ("av", "GET", "/api/security/av/threats") in CASES


@pytest.mark.parametrize(("router_name", "method", "path"), CASES)
@pytest.mark.parametrize("role", ["starter", "professional"])
def test_a_trader_is_refused_every_security_route(router_name, method, path, role):
    response = _client(router_name, role).request(method, _path(path), json={})
    assert response.status_code == 403, f"{method} {path} answered {response.status_code} to a {role}"


@pytest.mark.parametrize(
    "path",
    [p for name, m, p in CASES if m == "GET" and name in ("heal", "av") and "{" not in p],
)
def test_an_admin_still_reads_them(path):
    name = "heal" if "/heal/" in path else "av"
    response = _client(name, "admin").get(path)
    assert response.status_code == 200, f"GET {path} answered {response.status_code} to an admin"
