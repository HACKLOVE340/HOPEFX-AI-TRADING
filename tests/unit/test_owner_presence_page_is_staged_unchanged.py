"""The owner's presence world page is served to PRESENCE_ROLE only, byte for byte.

Owner instruction 2026-12-01: the page the owner built and approved appears in
AI Core as the Stage layout exactly as built. It is stored as gzip-tar parts
(the repository refuses files over 500 KB); the route reassembles them in
memory and serves the HTML only when its sha256 equals the pin. three@0.186.1,
which the page's import map names on unpkg, is answered from the local
``frontend/node_modules/three`` copy by a service worker scoped to this route,
so no byte of the page is edited.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user

ROOT = Path(__file__).resolve().parents[2]
PIN = "e8a5b38680b464216c85b4fe4cffd2bd94789a6602e0472bf188477e03857b91"  # pragma: allowlist secret


def _client(role: str | None) -> TestClient:
    from api import presence_world_page

    app = FastAPI()
    app.include_router(presence_world_page.router)
    if role is not None:
        app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="sa", role=role)  # type: ignore[call-arg]
    return TestClient(app)


@pytest.mark.parametrize(
    "path", ["/api/presence/world/page", "/api/presence/world/sw.js", "/api/presence/world/three/build/three.module.js"]
)
def test_refused_to_admin_and_trader(path: str) -> None:
    for role in ("admin", "trader", "starter"):
        assert _client(role).get(path).status_code == 403


def test_refused_without_a_token() -> None:
    assert _client(None).get("/api/presence/world/page").status_code == 401


def test_page_bytes_are_the_pinned_owner_page() -> None:
    from api import presence_world_page

    assert presence_world_page.PAGE_SHA256 == PIN
    r = _client("superadmin").get("/api/presence/world/page")
    assert r.status_code == 200
    assert hashlib.sha256(r.content).hexdigest() == PIN
    assert r.headers["x-page-sha256"] == PIN
    assert r.headers["content-type"].startswith("text/html")
    assert "no-store" in r.headers["cache-control"]


def test_page_carries_its_own_narrow_policy() -> None:
    r = _client("superadmin").get("/api/presence/world/page")
    csp = r.headers["content-security-policy"]
    assert "frame-ancestors 'self'" in csp
    assert "'unsafe-inline'" not in csp.split("style-src")[0]  # scripts: hashes only
    assert "https://unpkg.com/three@0.186.1/" in csp
    assert "'sha256-" in csp
    assert "connect-src 'self' data: blob:" in csp


def test_wrong_bytes_are_refused(monkeypatch, tmp_path) -> None:
    from api import presence_world_page

    monkeypatch.setattr(presence_world_page, "PAGE_SHA256", "0" * 64)
    presence_world_page._load_page.cache_clear()
    try:
        r = _client("superadmin").get("/api/presence/world/page")
        assert r.status_code == 409
    finally:
        presence_world_page._load_page.cache_clear()


def test_three_is_served_from_node_modules_unchanged() -> None:
    local = ROOT / "frontend" / "node_modules" / "three" / "examples" / "jsm" / "loaders" / "GLTFLoader.js"
    if not local.exists():
        pytest.skip("frontend/node_modules is not installed")
    r = _client("superadmin").get("/api/presence/world/three/examples/jsm/loaders/GLTFLoader.js")
    assert r.status_code == 200
    assert r.content == local.read_bytes()
    assert r.headers["content-type"].startswith("text/javascript")


@pytest.mark.parametrize("path", ["../package.json", "build/three.cjs", "examples/jsm/libs/stats.module.js"])
def test_only_the_pages_three_closure_is_served(path: str) -> None:
    assert _client("superadmin").get(f"/api/presence/world/three/{path}").status_code == 404


def test_worker_is_scoped_to_the_page_and_never_passes_through() -> None:
    r = _client("superadmin").get("/api/presence/world/sw.js")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/javascript")
    body = r.text
    assert "https://unpkg.com/three@0.186.1/" in body
    assert "new Response(" in body
    assert "status: 404" in body  # an unpkg URL outside the closure is refused, not fetched


def test_middleware_lets_only_the_served_page_bring_its_own_policy() -> None:
    from core.middleware import setup_security_headers

    from api import presence_world_page

    app = FastAPI()
    app.include_router(presence_world_page.router)
    setup_security_headers(app)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="sa", role="superadmin")  # type: ignore[call-arg]
    ok = TestClient(app).get("/api/presence/world/page")
    assert "frame-ancestors 'self'" in ok.headers["content-security-policy"]
    assert "x-frame-options" not in ok.headers

    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="a", role="admin")  # type: ignore[call-arg]
    denied = TestClient(app).get("/api/presence/world/page")
    assert denied.status_code == 403
    assert denied.headers.get("x-frame-options") == "DENY"
    assert "frame-ancestors 'self'" not in denied.headers["content-security-policy"]


def test_app_policy_frames_only_its_own_origin() -> None:
    from core.middleware import _build_csp

    assert "frame-src 'self';" in _build_csp([])


# ── Versions (owner decision 2026-12-01): the owner's page stays the default and the fallback ──
V2 = "2026-12-01-real-data"
V2_PIN = "3a36efdc2f7920ff3c3322d8378da999460b022385c428a83de7773994554429"  # pragma: allowlist secret


def test_no_version_is_still_the_owners_page() -> None:
    r = _client("superadmin").get("/api/presence/world/page")
    assert hashlib.sha256(r.content).hexdigest() == PIN


def test_a_listed_version_is_served_by_its_own_pin() -> None:
    from api import presence_world_page

    assert presence_world_page.VERSIONS[V2]["sha256"] == V2_PIN
    assert presence_world_page.VERSIONS[presence_world_page.ORIGINAL]["sha256"] == PIN
    r = _client("superadmin").get(f"/api/presence/world/page?v={V2}")
    assert r.status_code == 200
    assert hashlib.sha256(r.content).hexdigest() == V2_PIN
    assert r.headers["x-page-sha256"] == V2_PIN
    assert "frame-ancestors 'self'" in r.headers["content-security-policy"]


@pytest.mark.parametrize("v", ["latest", "../x", "2026-12-02"])
def test_an_unlisted_version_is_refused(v: str) -> None:
    assert _client("superadmin").get(f"/api/presence/world/page?v={v}").status_code == 404


def test_versions_are_superadmin_only() -> None:
    assert _client("admin").get(f"/api/presence/world/page?v={V2}").status_code == 403


V3 = "2026-12-01-globe-land"
V3_PIN = "6103da015c614bb144da9bd28b105d0d3e37d805c1692f0d3a8b714a9d8ab8c9"  # pragma: allowlist secret


def test_v3_is_served_by_its_own_pin() -> None:
    r = _client("superadmin").get(f"/api/presence/world/page?v={V3}")
    assert r.status_code == 200
    assert hashlib.sha256(r.content).hexdigest() == V3_PIN
