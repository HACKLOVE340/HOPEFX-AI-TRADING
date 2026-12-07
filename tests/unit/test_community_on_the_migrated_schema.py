# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Community chat on the schema Alembic builds, with the production wiring.

The other community tests use `create_all` and a fake user directory. This one
runs `default_store()` (the production session factory, `expire_on_commit`
left at its default) and the real `UserDirectory` against a `users` table, on a
SQLite file migrated by the real chain — the hand-edited primary keys in
migration `cm1a2b3c4d5e` included. A login's JWT `sub` is `users.id`
(`auth/service.py::_create_access_token`), so that is what the tokens carry.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from tests.unit import _community as K
from tests.unit._migrated_database import copy_migrated_database

pytestmark = pytest.mark.unit


@pytest.fixture
def wired(monkeypatch, tmp_path):
    import database.connection as dbc
    from api import community_chat as cc
    from database.user_models import User

    url = f"sqlite:///{tmp_path / 'community.db'}"
    copy_migrated_database(url)
    engine = create_engine(url)
    factory = sessionmaker(bind=engine)  # expire_on_commit=True, as in production
    monkeypatch.setattr(dbc, "SessionLocal", factory)
    monkeypatch.setenv("SECURITY_JWT_SECRET", K.SECRET)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setattr(cc, "_STORE", None)
    monkeypatch.setattr(cc, "_USERS", cc.UserDirectory())
    monkeypatch.setattr(cc, "_redis", lambda: None)
    monkeypatch.setattr(cc, "_notify", lambda *a: None)
    ids = {}
    with factory() as s:
        for name, role in (("alice", "trader"), ("bob", "trader"), ("root", "admin"), ("boss", "superadmin")):
            uid = str(uuid.uuid4())
            s.add(User(id=uid, email=f"{name}@example.test", username=name, hashed_password="x", role=role))
            ids[name] = uid
        s.commit()
    yield {"engine": engine, "ids": ids, "client": K.client()}
    engine.dispose()


def test_the_migration_keys_rooms_by_tenant(wired):
    insp = inspect(wired["engine"])
    assert insp.get_pk_constraint("community_rooms")["constrained_columns"] == ["tenant_id", "id"]
    assert insp.get_pk_constraint("community_room_members")["constrained_columns"] == [
        "tenant_id",
        "room_id",
        "user_sub",
    ]
    # Moderator and support are separate explicit grants (owner decision 2026-12-07).
    assert insp.get_pk_constraint("community_moderators")["constrained_columns"] == ["tenant_id", "user_sub", "kind"]


def test_the_production_wiring_posts_pages_dms_and_moderates(wired):
    c, ids = wired["client"], wired["ids"]
    alice, bob, root = ids["alice"], ids["bob"], ids["root"]
    sent = c.post("/api/chat/rooms/general/messages", json={"content": "hello @bob"}, headers=K.h(alice, "trader"))
    assert sent.status_code == 200, sent.text
    page = c.get("/api/chat/rooms/general/messages", headers=K.h(bob, "trader")).json()
    assert [m["id"] for m in page["messages"]] == [sent.json()["id"]]
    dm = c.post(f"/api/chat/dm/{bob}", json={"content": "psst"}, headers=K.h(alice, "trader"))
    assert dm.status_code == 200, dm.text
    assert c.post("/api/chat/dm/@bob", json={"content": "by handle"}, headers=K.h(alice, "trader")).status_code == 200
    assert c.post("/api/chat/dm/nobody", json={"content": "x"}, headers=K.h(alice, "trader")).status_code == 404
    online = c.get("/api/chat/online", headers=K.h(alice, "trader")).json()
    assert online["online_users"] == [{"username": "alice"}]
    ban = {"kind": "ban", "target_user_id": bob, "room_id": "general", "reason": "migrated schema check"}
    assert c.post("/api/chat/moderation/sanctions", json=ban, headers=K.h(root, "admin")).status_code == 403
    boss = ids["boss"]
    for path in ("moderators", "support-staff"):
        granted = c.post(
            f"/api/chat/moderation/{path}/{root}", json={"reason": "rota"}, headers=K.h(boss, "superadmin")
        )
        assert granted.status_code == 200, granted.text
    grants = c.get("/api/chat/moderation/grants", headers=K.h(boss, "superadmin")).json()["grants"]
    assert {(g["user_id"], g["kind"]) for g in grants} == {(root, "moderator"), (root, "support")}
    assert c.post("/api/chat/moderation/sanctions", json=ban, headers=K.h(root, "admin")).status_code == 200
    assert c.get("/api/chat/rooms/general/messages", headers=K.h(bob, "trader")).status_code == 404
    log = c.get("/api/chat/moderation/actions", headers=K.h(root, "admin")).json()["actions"]
    assert log[0]["action"] == "ban" and log[0]["target_id"] == bob
    assert {a["action"] for a in log} >= {"grant_moderator", "grant_support"}
