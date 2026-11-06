"""api/security/fixes.py: the live approval route, when there is no pull request to show for it.

api/security/fixes.py is the route that actually serves /api/security/fixes/approve
(core/router_registry.py registers it before security.global_fortress, which keeps
only a refusing copy). These tests pin what the owner chose for a quorum that
completes while the PR publish fails:

- the fix stays in fixes:queue as pending, with both approvals and the error on it,
  so a quorum approver can retry without a third approval,
- nothing is written to fixes:approved, and the response is approval_failed,
- an approve with no matching pending record is a 404, not an approval,
- the publish is retried by the next approve, and a success archives the record.

Redis and the PR publisher are fakes. A fake Redis that is asked for a command it
does not implement raises, so an unexpected write cannot pass silently.
"""

from __future__ import annotations

import json

import pytest
from fastapi import HTTPException

from api.security import fixes


class _Redis:
    def __init__(self):
        self.lists: dict[str, list[str]] = {}

    async def lrange(self, key, start, stop):
        items = self.lists.get(key, [])
        return list(items[start : stop + 1]) if stop >= 0 else list(items[start:])

    async def lrem(self, key, count, value):
        items = self.lists.get(key, [])
        if value in items:
            items.remove(value)
            return 1
        return 0

    async def rpush(self, key, *values):
        self.lists.setdefault(key, []).extend(values)
        return len(self.lists[key])

    async def ltrim(self, key, start, stop):
        items = self.lists.get(key, [])
        self.lists[key] = items[start:] if start < 0 else items[start : stop + 1]
        return True


class _Publisher:
    def __init__(self, results):
        self.results = list(results)
        self.calls = 0

    async def publish(self, **kwargs):
        self.calls += 1
        outcome = self.results.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _payload(sub, role):
    return {"sub": sub, "role": role}


async def _async(value):
    return value


def _seed(redis, **extra):
    record = {
        "endpoint": "/api/x",
        "fix": "x = 1\n",
        "original": "x = 0\n",
        "status": "pending",
        "origin": "ai",
        **extra,
    }
    redis.lists.setdefault("fixes:queue", []).append(json.dumps(record))
    return record


def _approve(endpoint="/api/x", proposal_id=None):
    return fixes.approve_fix(
        fixes.ApproveFixRequest(endpoint=endpoint, proposal_id=proposal_id),
        request=object(),
        user=None,
    )


def _queued(redis):
    return [json.loads(r) for r in redis.lists.get("fixes:queue", [])]


@pytest.fixture
def redis(monkeypatch):
    fake = _Redis()
    monkeypatch.setattr(fixes, "_get_redis", lambda: _async(fake))
    return fake


def _as(monkeypatch, sub, role):
    monkeypatch.setattr(fixes, "_require_admin", lambda _r: _payload(sub, role))


def _publisher(monkeypatch, publisher):
    monkeypatch.setattr("security.github_pr_publisher.get_pr_publisher", lambda: publisher)


@pytest.mark.asyncio
async def test_no_pending_record_is_a_404_not_an_approval(monkeypatch, redis):
    _as(monkeypatch, "sue", "superadmin")
    publisher = _Publisher([])
    _publisher(monkeypatch, publisher)
    with pytest.raises(HTTPException) as info:
        await _approve(endpoint="/api/nothing-here")
    assert info.value.status_code == 404
    assert publisher.calls == 0
    assert "fixes:approved" not in redis.lists


@pytest.mark.asyncio
async def test_a_completed_quorum_with_a_failed_publish_stays_pending_with_both_approvals(monkeypatch, redis):
    _seed(redis)
    publisher = _Publisher([RuntimeError("github 500 with internal detail")])
    _publisher(monkeypatch, publisher)

    _as(monkeypatch, "ann", "admin")
    await _approve()
    _as(monkeypatch, "sue", "superadmin")
    result = await _approve()

    assert result["status"] == "approval_failed"
    assert result["pr_status"] == "error"
    assert "internal detail" not in json.dumps(result)
    assert "fixes:approved" not in redis.lists
    [kept] = _queued(redis)
    assert kept["status"] == "pending"
    assert kept["pr_status"] == "error"
    assert sorted(a["approver"] for a in kept["approvals"]) == ["ann", "sue"]


@pytest.mark.asyncio
async def test_a_publish_that_returns_error_is_treated_the_same_as_one_that_raises(monkeypatch, redis):
    _seed(redis)
    _publisher(monkeypatch, _Publisher([{"status": "error", "error": "repository not configured"}]))
    _as(monkeypatch, "ann", "admin")
    await _approve()
    _as(monkeypatch, "sue", "superadmin")
    result = await _approve()
    assert result["status"] == "approval_failed"
    assert _queued(redis)[0]["status"] == "pending"


@pytest.mark.asyncio
async def test_the_next_approve_retries_publication_without_a_third_approval(monkeypatch, redis):
    _seed(redis)
    publisher = _Publisher(
        [
            {"status": "error", "error": "transient"},
            {"status": "created", "pr_url": "https://github.example/pr/9", "pr_number": 9},
        ]
    )
    _publisher(monkeypatch, publisher)
    _as(monkeypatch, "ann", "admin")
    await _approve()
    _as(monkeypatch, "sue", "superadmin")
    await _approve()
    assert _queued(redis)[0]["status"] == "pending"

    # Sue approves again: the quorum is already complete, so the retry publishes.
    result = await _approve()

    assert publisher.calls == 2
    assert result["status"] == "approved"
    assert _queued(redis) == []
    [archived] = [json.loads(r) for r in redis.lists["fixes:approved"]]
    assert archived["status"] == "approved"
