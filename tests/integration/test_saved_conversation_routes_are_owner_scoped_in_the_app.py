"""The saved-conversation routes, as the real app mounts them, at both prefixes.

#425 added five routes under ``/api/chat/conversations``. ``core/router_registry.py``
re-registers every ``/api/*`` route under ``/api/v1``, so the app serves ten. None of
them was in ``docs/ROUTE_AUTH_MATRIX.json``. This file is the evidence for the auth
recorded there, measured through the full app with signed tokens, not through the
router alone with an overridden dependency:

* Every one of the ten refuses a caller with no token.
* A token of any role reaches the handler. The lowest role is ``starter``, and there
  is no plan, KYC or 2FA gate.
* Ownership is the token's subject. Each store call takes ``user.sub`` and filters on
  ``owner_sub``. So user B gets the same 404 for user A's conversation as for a
  missing one, at either prefix, for read, rename and delete. B's list does not show
  A's conversation, and A's conversation is unchanged afterwards.
"""

from __future__ import annotations

import os
import time
import uuid

import jwt
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

pytestmark = pytest.mark.integration

JWT_SECRET = os.getenv("SECURITY_JWT_SECRET", "test-only-jwt-secret-key-minimum-32-chars!!")
JWT_ALG = os.getenv("JWT_ALGORITHM", "HS256")
PREFIXES = ("/api/chat", "/api/v1/chat")


def _headers(sub: str, role: str = "starter") -> dict[str, str]:
    now = int(time.time())
    tok = jwt.encode(
        {"sub": sub, "role": role, "type": "access", "iat": now, "exp": now + 3600},
        JWT_SECRET,
        algorithm=JWT_ALG,
    )
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    from api import chat
    from app import app
    from database.assistant_models import AssistantConversation, AssistantMessage

    engine = sa.create_engine(f"sqlite:///{tmp_path / 'conversations.db'}")
    AssistantConversation.__table__.create(engine)
    AssistantMessage.__table__.create(engine)

    def store():
        from ai.assistant.conversations import ConversationStore

        return ConversationStore(sessionmaker(bind=engine))

    monkeypatch.setattr(chat, "_conversations", store)
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def _routes(prefix: str) -> list[tuple[str, str]]:
    cid = "00000000-0000-0000-0000-000000000000"
    return [
        ("GET", f"{prefix}/conversations"),
        ("POST", f"{prefix}/conversations"),
        ("GET", f"{prefix}/conversations/{cid}"),
        ("PATCH", f"{prefix}/conversations/{cid}"),
        ("DELETE", f"{prefix}/conversations/{cid}"),
    ]


@pytest.mark.parametrize("prefix", PREFIXES)
def test_every_conversation_route_refuses_a_caller_without_a_token(client, prefix, monkeypatch):
    # With CSRF protection on, an anonymous write is refused 403 by the double-submit check before
    # the route runs, and whether it is on depends on which module set it first. The claim is the
    # route's own auth dependency, so the check is off for these requests (read per request) and
    # every route, read or write, must answer that dependency's 401.
    monkeypatch.setenv("CSRF_PROTECTION", "false")
    for method, path in _routes(prefix):
        r = client.request(method, path, json={"title": "t"})
        assert r.status_code == 401, (method, path, r.status_code, r.text[:200])


@pytest.mark.parametrize("prefix", PREFIXES)
def test_one_user_cannot_read_rename_or_delete_anothers_conversation(client, prefix):
    alice, bob = f"alice-{uuid.uuid4().hex[:8]}", f"bob-{uuid.uuid4().hex[:8]}"
    made = client.post(f"{prefix}/conversations", json={"title": "alice's plan"}, headers=_headers(alice))
    # 201 at /api; the /api/v1 alias answers 200 because core/router_registry.py re-registers
    # routes without their status_code (measured 2026-12-07; not an auth property).
    assert made.status_code in (200, 201), made.text[:200]
    cid = made.json()["conversation_id"]
    own = f"{prefix}/conversations/{cid}"

    missing = client.get(f"{prefix}/conversations/{uuid.uuid4()}", headers=_headers(bob))
    for method, kwargs in (("GET", {}), ("PATCH", {"json": {"title": "bob was here"}}), ("DELETE", {})):
        r = client.request(method, own, headers=_headers(bob), **kwargs)
        assert r.status_code == 404, (method, r.status_code, r.text[:200])
        assert r.json() == missing.json(), "a foreign conversation must answer exactly like a missing one"

    listed = client.get(f"{prefix}/conversations", headers=_headers(bob)).json()["conversations"]
    assert listed == []
    still = client.get(own, headers=_headers(alice))
    assert still.status_code == 200 and still.json()["title"] == "alice's plan"


def test_the_owner_can_use_every_route_at_the_v1_alias(client):
    alice = f"alice-{uuid.uuid4().hex[:8]}"
    h = _headers(alice)
    made = client.post("/api/v1/chat/conversations", json={"title": "a"}, headers=h).json()
    cid = made["conversation_id"]
    assert client.patch(f"/api/v1/chat/conversations/{cid}", json={"title": "b"}, headers=h).json()["title"] == "b"
    assert [
        c["conversation_id"] for c in client.get("/api/v1/chat/conversations", headers=h).json()["conversations"]
    ] == [cid]
    assert client.delete(f"/api/v1/chat/conversations/{cid}", headers=h).json()["deleted"] is True
    assert client.get(f"/api/chat/conversations/{cid}", headers=h).status_code == 404
