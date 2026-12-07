# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Shared harness for the community chat tests: a private SQLite store, a fake
user directory, and real JWTs. Nothing here touches Redis or the app database."""

from __future__ import annotations

import time

import jwt as pyjwt
from fastapi import FastAPI
from fastapi.testclient import TestClient

SECRET = "community-chat-private-tests-secret-min-32-chars"  # pragma: allowlist secret

ALICE = "alice-0001"
BOB = "bob-0002"
CAROL = "carol-0003"
MOD = "mod-0009"
ADMIN = "admin-0010"
#: Two superadmins: grants are never self-granted, so one grants the other.
SUPER = "super-0011"
SUPER2 = "super-0012"

#: sub -> (username, role)
DIRECTORY = {
    ALICE: ("alice", "trader"),
    BOB: ("bob", "trader"),
    CAROL: ("carol", "trader"),
    MOD: ("mia", "trader"),
    ADMIN: ("root", "admin"),
    SUPER: ("boss", "superadmin"),
    SUPER2: ("ops", "superadmin"),
}


def make_store():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    import database.community_models as cm
    from api.community_store import CommunityStore

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    tables = [
        cm.CommunityRoom.__table__,
        cm.CommunityRoomMember.__table__,
        cm.CommunityModerator.__table__,
        cm.CommunityMessage.__table__,
        cm.CommunityReaction.__table__,
        cm.CommunityDirectMessage.__table__,
        cm.CommunityReport.__table__,
        cm.CommunitySanction.__table__,
        cm.CommunityModerationAction.__table__,
    ]
    cm.CommunityRoom.metadata.create_all(engine, tables=tables)
    return CommunityStore(sessionmaker(bind=engine, expire_on_commit=False), tenant="test-tenant"), engine


class FakeDirectory:
    def __init__(self, entries=None):
        self.entries = dict(DIRECTORY if entries is None else entries)
        self.fail = False

    def _info(self, sub):
        from api.community_chat import UserInfo

        name, role = self.entries[sub]
        return UserInfo(sub, name, role)

    def by_id(self, sub):
        if self.fail:
            raise RuntimeError("directory down")
        return self._info(sub) if sub in self.entries else None

    def by_handle(self, handle):
        if self.fail:
            raise RuntimeError("directory down")
        for sub, (name, _role) in self.entries.items():
            if name.lower() == handle.lower():
                return self._info(sub)
        return None


def install(monkeypatch):
    """Point the router at a fresh store and directory; return (store, directory, notifications)."""
    from api import community_chat as cc

    monkeypatch.setenv("SECURITY_JWT_SECRET", SECRET)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("WS_AUTH_REQUIRED", "true")
    store, _engine = make_store()
    directory = FakeDirectory()
    sent: list[tuple] = []
    # raising=False: the fail-first proof runs these tests against the pre-store
    # router, which has none of these names; there they must FAIL, not error.
    monkeypatch.setattr(cc, "_STORE", store, raising=False)
    monkeypatch.setattr(cc, "_USERS", directory, raising=False)
    monkeypatch.setattr(cc, "_redis", lambda: None)
    monkeypatch.setattr(cc, "_notify", lambda *a: sent.append(a), raising=False)
    for name in (
        "_CHAT_CONNECTIONS",
        "_SOCKET_OWNER",
        "_MEM_ONLINE",
        "_MEM_ROOMS",
        "_MEM_MSGS",
        "_MEM_DMS",
        "_MEM_REACTIONS",
        "_MEM_READ",
    ):
        getattr(cc, name, {}).clear()
    return store, directory, sent


def token(sub: str, role: str | None = None, email: str | None = None, two_factor: bool = False) -> str:
    from auth.jwt import ALGORITHM, _get_secret

    role = role or DIRECTORY.get(sub, ("", "trader"))[1]
    claims = {"sub": sub, "type": "access", "role": role, "exp": int(time.time()) + 600}
    if two_factor:
        claims["two_factor_verified"] = True
    if email:
        claims["email"] = email
    return pyjwt.encode(claims, _get_secret(), algorithm=ALGORITHM)


def h(sub: str, role: str | None = None, email: str | None = None, two_factor: bool = False) -> dict[str, str]:
    return {"Authorization": "Bearer " + token(sub, role, email, two_factor)}


def grant(c, who: str, kind: str = "moderator", by: str = SUPER) -> None:
    """Explicit, audited grant (owner decision 2026-12-07: no power by role alone)."""
    path = "moderators" if kind == "moderator" else "support-staff"
    r = c.post(f"/api/chat/moderation/{path}/{who}", json={"reason": f"granting {kind}"}, headers=h(by))
    assert r.status_code == 200, r.text


def client() -> TestClient:
    from api.community_chat import router, ws_router

    app = FastAPI()
    app.include_router(router)
    app.include_router(ws_router)
    return TestClient(app, raise_server_exceptions=False)
