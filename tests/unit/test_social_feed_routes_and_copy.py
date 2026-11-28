"""`api/social_feed.py` route behaviour on the in-process fallback stores (no Redis).

Properties pinned: a reaction toggles and never counts twice; comments and reactions on
an unknown signal are 404; opt-in state belongs to the caller; copying is per user,
idempotent per trader, refuses a non-positive allocation, and stopping keeps the record.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import social_feed as sf
from api.auth import TokenPayload, get_current_user


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(sf, "_get_sync_redis", lambda: None)
    monkeypatch.setattr(sf, "_feed_items", {})
    monkeypatch.setattr(sf, "_reactions", {})
    monkeypatch.setattr(sf, "_comments", {})
    monkeypatch.setattr(sf, "_opted_in", set())
    monkeypatch.setattr(sf, "_copy_relationships", {})
    saved: dict = {}
    monkeypatch.setattr(sf, "db_get", lambda key, default=None: saved.get(key, default))
    monkeypatch.setattr(sf, "db_set", lambda key, value, **_k: saved.__setitem__(key, value) or True)

    app = FastAPI()
    for r in (sf.router, sf._copy_router, sf._copy_alias_router):
        app.include_router(r)
    user = {"u": TokenPayload(sub="alice", role="trader")}
    app.dependency_overrides[get_current_user] = lambda: user["u"]
    # Copy routes are plan-gated; the gate is tested by the plan module's own tests.
    from monetization import subscription

    monkeypatch.setattr(subscription, "_resolve_plan_and_raise", lambda *_a, **_k: None)
    c = TestClient(app)
    c.user = user
    c.saved = saved
    return c


def _seed(sid="s1", public=True, symbol="XAUUSD"):
    sf._feed_items[sid] = {
        "signal_id": sid,
        "symbol": symbol,
        "is_public": public,
        "created_at": "2026-11-23T10:00:00+00:00",
        "thumbs_up": 0,
        "thumbs_down": 0,
        "comment_count": 0,
    }


def test_feed_lists_only_public_items_and_filters_by_symbol(client):
    _seed("s1")
    _seed("s2", public=False)
    _seed("s3", symbol="EURUSD")
    body = client.get("/api/feed").json()
    assert body["total"] == 2
    assert client.get("/api/feed", params={"symbol": "EURUSD"}).json()["total"] == 1


def test_a_reaction_toggles_and_switches_without_double_counting(client):
    _seed()
    r = client.post("/api/feed/s1/react", json={"reaction": "up"}).json()
    assert (r["thumbs_up"], r["your_reaction"]) == (1, "up")
    r = client.post("/api/feed/s1/react", json={"reaction": "down"}).json()
    assert (r["thumbs_up"], r["thumbs_down"], r["your_reaction"]) == (0, 1, "down")
    r = client.post("/api/feed/s1/react", json={"reaction": "down"}).json()
    assert (r["thumbs_down"], r["your_reaction"]) == (0, None)


def test_an_invalid_reaction_is_rejected(client):
    _seed()
    assert client.post("/api/feed/s1/react", json={"reaction": "love"}).status_code == 422


def test_unknown_signals_are_404_everywhere(client):
    assert client.post("/api/feed/nope/react", json={"reaction": "up"}).status_code == 404
    assert client.post("/api/feed/nope/comment", json={"text": "hi"}).status_code == 404
    assert client.get("/api/feed/nope/comments").status_code == 404


def test_comments_are_attributed_to_the_caller_and_counted(client):
    _seed()
    c = client.post("/api/feed/s1/comment", json={"text": "nice"}).json()
    assert c["user_id"] == "alice"
    assert client.get("/api/feed/s1/comments").json()["comments"][0]["text"] == "nice"
    assert sf._feed_items["s1"]["comment_count"] == 1


def test_opt_in_and_out_are_per_caller_and_persisted(client):
    assert client.post("/api/feed/opt-in").json()["opted_in"] is True
    assert client.get("/api/feed/status/me").json() == {"opted_in": True}
    assert "alice" in client.saved["social_feed:opted_in"]
    client.user["u"] = TokenPayload(sub="bob", role="trader")
    assert client.get("/api/feed/status/me").json() == {"opted_in": False}
    client.user["u"] = TokenPayload(sub="alice", role="trader")
    assert client.post("/api/feed/opt-out").json()["opted_in"] is False


def test_copying_is_idempotent_per_trader_and_stoppable(client):
    _seed()
    first = client.post("/api/social/copy/trader-1", json={"allocation_amount": 100, "signal_id": "s1"})
    assert first.status_code == 201
    again = client.post("/api/social/copy/trader-1", json={"allocation_amount": 999})
    assert again.json()["id"] == first.json()["id"]
    assert again.json()["allocation_amount"] == 100
    assert sf._feed_items["s1"]["copies"] == 1
    active = client.get("/api/social/copy/active").json()
    assert [c["trader_id"] for c in active] == ["trader-1"]
    stop = client.delete(f"/api/social/copy/{first.json()['id']}")
    assert stop.json()["status"] == "stopped"
    assert client.get("/api/social/copy/active").json() == []
    assert client.saved["copy_trading:alice"][0]["status"] == "stopped", "history is kept, not deleted"


@pytest.mark.parametrize("amount", [0, -5])
def test_a_non_positive_allocation_is_refused(client, amount):
    r = client.post("/api/social/copy/trader-1", json={"allocation_amount": amount})
    assert r.status_code == 422


def test_stopping_someone_elses_copy_is_404(client):
    first = client.post("/api/social/copy/trader-1", json={"allocation_amount": 10}).json()
    client.user["u"] = TokenPayload(sub="mallory", role="trader")
    assert client.delete(f"/api/social/copy/{first['id']}").status_code == 404
