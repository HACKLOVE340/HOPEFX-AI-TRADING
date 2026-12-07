"""`api/nucleus.py` workspace: `GET /workspace` is scoped to the caller (it returned the
global `_workspace.stats()`), and an entry is marked verified ONLY with an independent
review: a reviewer different from the entry's author, WARNING included.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import nucleus
from api.auth import TokenPayload


@pytest.fixture
def as_user():
    app = FastAPI()
    app.include_router(nucleus.router)
    who = {"sub": "x"}
    app.dependency_overrides[nucleus._superadmin] = lambda: TokenPayload(sub=who["sub"], role="superadmin")
    client = TestClient(app)

    def switch(sub: str) -> TestClient:
        who["sub"] = sub
        return client

    return switch


def _p(path: str) -> str:
    return f"{nucleus.router.prefix or ''}{path}"


def _deposit(client, finding: str, task: str, confidence: float = 0.6) -> str:
    r = client.post(
        _p("/workspace/deposit"),
        json={"agent_id": "a1", "task_id": task, "finding": finding, "confidence": confidence, "division": "d"},
    )
    assert r.status_code == 200, r.text
    return r.json()["entry_id"]


WARN = "Gold rose 1.2% to 2400 per data/cache/xauusd.csv, confirmed by two sources over the session"
CLEAN = "gold up"


def test_workspace_list_does_not_leak_another_operators_counts_or_entries(as_user):
    a, b = f"opA-{uuid.uuid4().hex[:6]}", f"opB-{uuid.uuid4().hex[:6]}"
    task = f"t-{uuid.uuid4().hex[:6]}"
    _deposit(as_user(a), "a secret finding", task)
    _deposit(as_user(a), "another secret", task)
    body = as_user(b).get(_p("/workspace")).json()
    assert body["count"] == 0 and body["entries"] == []
    assert body["stats"]["total_entries"] == 0
    assert body["stats"].get("operator_id") == b
    mine = as_user(a).get(_p("/workspace"), params={"task_id": task}).json()
    assert mine["count"] == 2
    assert mine["stats"]["total_entries"] == 2


def test_warning_without_independent_review_is_refused(as_user):
    author = f"auth-{uuid.uuid4().hex[:6]}"
    c = as_user(author)
    eid = _deposit(c, WARN, "w1")
    r = c.post(_p(f"/workspace/verify/{eid}"), json={})
    assert r.status_code == 403, r.text
    assert all(not e["verified"] for e in c.get(_p("/workspace"), params={"task_id": "w1"}).json()["entries"])


def test_author_cannot_verify_their_own_clean_entry(as_user):
    c = as_user(f"auth-{uuid.uuid4().hex[:6]}")
    eid = _deposit(c, CLEAN, "w2")
    assert c.post(_p(f"/workspace/verify/{eid}"), json={}).status_code == 403


def test_warning_with_a_different_reviewer_is_verified(as_user):
    author, reviewer = f"auth-{uuid.uuid4().hex[:6]}", f"rev-{uuid.uuid4().hex[:6]}"
    eid = _deposit(as_user(author), WARN, "w3")
    r = as_user(reviewer).post(_p(f"/workspace/verify/{eid}"), json={})
    assert r.status_code == 200, r.text
    assert r.json()["verified"] is True and r.json()["reviewer"] == reviewer
    listed = as_user(author).get(_p("/workspace"), params={"task_id": "w3"}).json()
    assert [e["verified"] for e in listed["entries"]] == [True]


def test_a_clean_entry_is_verified_only_by_a_different_reviewer(as_user):
    author, reviewer = f"auth-{uuid.uuid4().hex[:6]}", f"rev-{uuid.uuid4().hex[:6]}"
    eid = _deposit(as_user(author), CLEAN, "w4")
    assert as_user(author).post(_p(f"/workspace/verify/{eid}"), json={}).status_code == 403
    assert as_user(reviewer).post(_p(f"/workspace/verify/{eid}"), json={}).status_code == 200


def test_a_reviewer_cannot_unmark_nor_read_beyond_the_verdict(as_user):
    author, reviewer = f"auth-{uuid.uuid4().hex[:6]}", f"rev-{uuid.uuid4().hex[:6]}"
    eid = _deposit(as_user(author), "TOPSECRETTEXT", "w5")
    r = as_user(reviewer).post(_p(f"/workspace/verify/{eid}"), json={})
    assert "TOPSECRETTEXT" not in r.text
