# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest


class _Redis:
    def __init__(self) -> None:
        self.lists: dict[str, list[str]] = {}

    def lrange(self, key, start, end):
        values = self.lists.get(key, [])
        if end == -1:
            return list(values[start:])
        return list(values[start : end + 1])

    def rpush(self, key, value):
        self.lists.setdefault(key, []).append(value)
        return len(self.lists[key])

    def lrem(self, key, count, value):
        values = self.lists.get(key, [])
        removed = 0
        kept = []
        for item in values:
            if item == value and (count == 0 or removed < count):
                removed += 1
            else:
                kept.append(item)
        self.lists[key] = kept
        return removed


@pytest.mark.asyncio
async def test_legacy_superadmin_approval_cannot_write_the_apply_queue(monkeypatch):
    from api.superadmin import auto_healing

    redis = _Redis()
    legacy = {
        "endpoint": "ai/improve/walker.py",
        "fix": "x = 1\n",
        "status": "pending",
        "_sig": "previous-apply-signature",
    }
    redis.rpush("heal:pending_approval", json.dumps(legacy))

    monkeypatch.setattr("cache.redis_client.get_sync_redis_client", lambda: redis)
    monkeypatch.setattr(auto_healing, "_log_superadmin_action", lambda *a, **k: None)

    result = await auto_healing.approve_patch(
        0, user=SimpleNamespace(sub="sue", role="superadmin")
    )

    assert result["ok"] is True
    assert result["status"] == "awaiting_second_approval"
    assert redis.lists.get("fixes:approved", []) == []
    assert redis.lists["heal:pending_approval"] == []

    queued = json.loads(redis.lists["fixes:queue"][0])
    assert "_sig" not in queued
    assert queued["signed"] is False
    assert queued["status"] == "pending"
    assert queued["kind"] == "repair"
    assert queued["requires_quorum"] is True
    assert queued["approvals"][0]["approver"] == "sue"
    assert queued["approvals"][0]["approver_role"] == "superadmin"


@pytest.mark.asyncio
async def test_legacy_forward_is_write_first_so_failure_does_not_drop_patch(monkeypatch):
    from api.superadmin import auto_healing

    class _FailingRedis(_Redis):
        def rpush(self, key, value):
            if key == "fixes:queue":
                raise RuntimeError("redis write failed")
            return super().rpush(key, value)

    redis = _FailingRedis()
    raw = json.dumps({"endpoint": "ai/improve/walker.py", "fix": "x = 1\n", "status": "pending"})
    redis.lists["heal:pending_approval"] = [raw]
    monkeypatch.setattr("cache.redis_client.get_sync_redis_client", lambda: redis)
    monkeypatch.setattr(auto_healing, "_log_superadmin_action", lambda *a, **k: None)

    result = await auto_healing.approve_patch(
        0, user=SimpleNamespace(sub="sue", role="superadmin")
    )

    assert result["ok"] is False
    assert redis.lists["heal:pending_approval"] == [raw]
    assert redis.lists.get("fixes:queue", []) == []


@pytest.mark.asyncio
async def test_legacy_forward_refuses_invalid_json_without_losing_it(monkeypatch):
    from api.superadmin import auto_healing

    redis = _Redis()
    redis.lists["heal:pending_approval"] = ["not-json"]
    monkeypatch.setattr("cache.redis_client.get_sync_redis_client", lambda: redis)
    monkeypatch.setattr(auto_healing, "_log_superadmin_action", lambda *a, **k: None)

    result = await auto_healing.approve_patch(
        0, user=SimpleNamespace(sub="sue", role="superadmin")
    )

    assert result["ok"] is False
    assert redis.lists["heal:pending_approval"] == ["not-json"]
    assert redis.lists.get("fixes:queue", []) == []
