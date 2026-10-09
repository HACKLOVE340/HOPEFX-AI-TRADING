# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
tests/unit/test_tutorials_api.py
================================
Unit tests for api/tutorials.py (Video Academy catalogue + per-episode gating).

Covers:
  - GET /api/tutorials            — catalogue with per-episode `locked` flag
  - GET /api/tutorials/{episode}  — detail, video_url gated by plan
  - free episodes (1–3) are never locked
  - plan-gated episodes are locked for a free user and return 403 on detail
  - admin/superadmin bypass the gate
  - unknown episode → 404
"""

from __future__ import annotations

import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("SECURITY_JWT_SECRET", "unit-test-tutorials-secret-key-32chars!!")

from api.auth import TokenPayload, get_current_user
from api.tutorials import router as tutorials_router


def _client(role: str = "user") -> TestClient:
    app = FastAPI()
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="u-tut", role=role)
    app.include_router(tutorials_router)
    return TestClient(app)


def test_catalogue_lists_all_episodes() -> None:
    r = _client().get("/api/tutorials")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 15
    assert len(body["episodes"]) == 15
    # Catalogue never leaks the playable URL.
    assert all("video_url" not in ep for ep in body["episodes"])


def test_free_episodes_never_locked_for_free_user() -> None:
    eps = {e["episode"]: e for e in _client().get("/api/tutorials").json()["episodes"]}
    for n in (1, 2, 3):
        assert eps[n]["plan"] == "free"
        assert eps[n]["locked"] is False


def test_gated_episode_locked_for_free_user() -> None:
    eps = {e["episode"]: e for e in _client().get("/api/tutorials").json()["episodes"]}
    # Episode 8 is professional-gated in the spec.
    assert eps[8]["plan"] == "professional"
    assert eps[8]["locked"] is True


def test_detail_free_episode_returns_video_url_key() -> None:
    r = _client().get("/api/tutorials/1")
    assert r.status_code == 200
    body = r.json()
    assert body["episode"] == 1
    # Key is present (value may be None until the episode is filmed).
    assert "video_url" in body


def test_detail_gated_episode_403_for_free_user() -> None:
    r = _client().get("/api/tutorials/8")
    assert r.status_code == 403
    detail = r.json()["detail"]
    assert detail["error"] == "PLAN_LIMIT_EXCEEDED"
    assert detail["required_plan"] == "professional"


@pytest.mark.parametrize("role", ["admin", "superadmin"])
def test_admin_bypasses_gate(role: str) -> None:
    # Catalogue shows nothing locked …
    eps = _client(role).get("/api/tutorials").json()["episodes"]
    assert all(ep["locked"] is False for ep in eps)
    # … and the gated detail is accessible.
    assert _client(role).get("/api/tutorials/8").status_code == 200


def test_unknown_episode_404() -> None:
    assert _client().get("/api/tutorials/999").status_code == 404


def test_generated_video_url_surfaces_from_registry(monkeypatch) -> None:
    """A rendered video in the generation registry must surface in the catalogue
    (published=true) and the detail endpoint, with no code change to _EPISODES."""
    import tutorials.generator as gen

    monkeypatch.setattr(
        gen,
        "load_registry",
        lambda: {"1": {"status": "rendered", "video_url": "https://cdn.example/ep1.mp4"}},
    )

    client = _client()
    cat = {e["episode"]: e for e in client.get("/api/tutorials").json()["episodes"]}
    assert cat[1]["published"] is True  # free episode now has a generated video
    assert cat[2]["published"] is False  # no registry entry → still not published

    detail = client.get("/api/tutorials/1").json()
    assert detail["video_url"] == "https://cdn.example/ep1.mp4"


# ── the written lesson ───────────────────────────────────────────────────────
# The catalogue and the gate worked; the page still showed "Coming soon" for
# every episode while the script sat in docs/VIDEO_TUTORIALS.md. The lesson is
# now served on the detail endpoint, behind the same gate as the video.


def test_detail_carries_the_written_lesson() -> None:
    body = _client().get("/api/tutorials/1").json()
    lesson = body["lesson"]
    assert isinstance(lesson, list) and lesson, "episode 1 has no lesson blocks"
    assert all(b["kind"] in {"heading", "paragraph", "bullets", "code"} for b in lesson)
    assert any(b["kind"] == "code" for b in lesson), "the demo commands were lost"


def test_catalogue_advertises_lessons_without_shipping_them() -> None:
    body = _client().get("/api/tutorials").json()
    assert all(ep["has_lesson"] is True for ep in body["episodes"])
    # The text itself belongs on the detail endpoint, not in a 15-episode list.
    assert all("lesson" not in ep for ep in body["episodes"])


def test_a_gated_episode_does_not_leak_its_lesson() -> None:
    r = _client().get("/api/tutorials/8")
    assert r.status_code == 403
    assert "lesson" not in r.text.lower()
    assert "Script Outline" not in r.text


def test_the_lesson_is_readable_by_the_plan_that_may_watch_it() -> None:
    """An admin bypasses the gate — and gets the same lesson the page renders."""
    body = _client(role="admin").get("/api/tutorials/8").json()
    assert body["locked"] is False
    assert body["lesson"], "a permitted reader got no lesson"
