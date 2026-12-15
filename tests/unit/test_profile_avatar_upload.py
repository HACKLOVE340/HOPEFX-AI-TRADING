# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
tests/unit/test_profile_avatar_upload.py
========================================
Regression: POST /api/profiles/me/avatar must STORE the uploaded image and serve
it back (previously the file was ignored and a Gravatar URL returned).
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import profiles
from api.auth import TokenPayload, get_current_user


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(profiles, "_AVATAR_DIR", tmp_path / "avatars")
    app = FastAPI()
    app.include_router(profiles.router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="user-123", role="user")
    return TestClient(app, raise_server_exceptions=False)


def test_upload_stores_and_serves_image(client):
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 64  # minimal PNG-ish bytes
    r = client.post("/api/profiles/me/avatar", files={"file": ("a.png", png, "image/png")})
    assert r.status_code == 200, r.text
    url = r.json()["avatar_url"]
    assert url.startswith("/api/profiles/avatar/")

    # The stored avatar is served back with the same bytes.
    got = client.get(url)
    assert got.status_code == 200
    assert got.content == png


def test_non_image_rejected(client):
    r = client.post("/api/profiles/me/avatar", files={"file": ("x.txt", b"hello", "text/plain")})
    assert r.status_code == 415


def test_avatar_path_traversal_rejected(client):
    assert client.get("/api/profiles/avatar/..%2f..%2fetc%2fpasswd").status_code == 404
    assert client.get("/api/profiles/avatar/notahash.png").status_code == 404


class _UnreadableSession:
    """A session whose every read fails the way an unmigrated PostgreSQL database does."""

    def _fail(self, *args, **kwargs):
        from sqlalchemy.exc import ProgrammingError

        raise ProgrammingError("SELECT users", {}, Exception('relation "users" does not exist'))

    get = query = _fail

    def close(self):
        pass


def test_an_unreadable_account_table_links_the_avatar_to_the_session(client, monkeypatch):
    """The file is stored and the response says the link is not durable; it is not a bare 500.

    Before `social.profiles._storage_errors`, the account-row read in `ProfileStore.save` raised
    the SQLAlchemy error straight through the handler (hosted CI, 2026-12-13, on a database the
    job never migrated), so a stored avatar answered "Internal Server Error".
    """
    # The class api.profiles holds, so its errors are the ones the route catches: a fresh
    # `from social.profiles import` can return a re-imported module whose
    # ProfileStorageUnavailable the route does not know (seen on PR shards, 500 not 200).
    ProfileStore = profiles.ProfileStore

    monkeypatch.setattr(profiles, "_identity_store", ProfileStore(session_factory=_UnreadableSession))
    png = b"\x89PNG\r\n\x1a\n" + b"1" * 32
    r = client.post("/api/profiles/me/avatar", files={"file": ("a.png", png, "image/png")})
    assert r.status_code == 200, r.text
    assert r.json()["linked_in"] == "session"
    assert client.get(r.json()["avatar_url"]).content == png


def test_store_reads_report_a_database_error_as_storage_unavailable():
    from social.profiles import (
        FollowStorageUnavailable,
        FollowStore,
        ProfileStorageUnavailable,
        ProfileStore,
    )

    with pytest.raises(ProfileStorageUnavailable):
        ProfileStore(session_factory=_UnreadableSession).identity("user-123")
    with pytest.raises(FollowStorageUnavailable):
        FollowStore(session_factory=_UnreadableSession).counts("user-123")
