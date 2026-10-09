"""Media hardware policy must permit only this origin, never silently disable AI Hub controls."""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FILES = (
    "core/middleware.py",
    "api/server.py",
    "nginx/nginx.conf",
    "nginx/nginx.conf.template",
    "k8s/ingress.yaml",
)


def test_media_permissions_are_same_origin_not_globally_disabled():
    for relative in FILES:
        body = (REPO / relative).read_text()
        assert "microphone=()" not in body, relative
        assert "camera=()" not in body, relative
        assert "microphone=(self)" in body, relative
        assert "camera=(self)" in body, relative


def test_display_capture_is_same_origin_where_the_policy_is_declared():
    body = (REPO / "core/middleware.py").read_text()
    assert "display-capture=()" not in body
    assert "display-capture=(self)" in body
