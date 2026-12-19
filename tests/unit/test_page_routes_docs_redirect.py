"""Documentation aliases must terminate and never enable disabled docs."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.page_routes import register_page_routes


@pytest.mark.parametrize("path", ["/docs", "/docs/", "/redoc", "/redoc/"])
def test_aliases_follow_configured_documentation_paths(path, tmp_path):
    app = FastAPI(docs_url="/api/docs", redoc_url="/api/redoc")
    register_page_routes(app, root=tmp_path)
    response = TestClient(app).get(path)
    assert response.status_code == 200
    assert response.url.path == ("/api/redoc" if path.startswith("/redoc") else "/api/docs")
    assert "text/html" in response.headers["content-type"]


@pytest.mark.parametrize("path", ["/docs", "/docs/", "/redoc", "/redoc/"])
def test_aliases_do_not_enable_disabled_documentation(path, tmp_path):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    register_page_routes(app, root=tmp_path)
    response = TestClient(app).get(path, follow_redirects=False)
    assert response.status_code == 404


@pytest.mark.parametrize("path", ["/docs/", "/redoc/"])
def test_aliases_preserve_default_documentation_paths(path, tmp_path):
    app = FastAPI()
    register_page_routes(app, root=tmp_path)
    response = TestClient(app).get(path)
    assert response.status_code == 200
    assert response.url.path == path.rstrip("/")


@pytest.mark.parametrize("path", ["/docs", "/docs/", "/redoc", "/redoc/"])
def test_openapi_disabled_also_disables_default_aliases(path, tmp_path):
    app = FastAPI(openapi_url=None)
    register_page_routes(app, root=tmp_path)
    response = TestClient(app).get(path, follow_redirects=False)
    assert response.status_code == 404
