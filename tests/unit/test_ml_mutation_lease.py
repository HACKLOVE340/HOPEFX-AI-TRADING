# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The distributed ML mutation lease (ml.continuous_learning._MLMutationLease).

Only one worker may mutate continuous-learning state at a time. These tests run
the lease against an in-memory Redis double that implements the operations the
lease uses: SET NX EX, GET, and the owner-checked renew/delete scripts.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import ml.continuous_learning as cl


class _FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.fail_renew = False

    async def set(self, key, value, nx=False, ex=None):
        if nx and key in self.store:
            return False
        self.store[key] = value
        return True

    async def get(self, key):
        return self.store.get(key)

    async def eval(self, script, numkeys, key, token, *args):
        if script == cl._MLMutationLease._RENEW_SCRIPT:
            if self.fail_renew:
                raise OSError("redis unreachable")
            return 1 if self.store.get(key) == token else 0
        if script == cl._MLMutationLease._DELETE_SCRIPT:
            if self.store.get(key) == token:
                del self.store[key]
                return 1
            return 0
        raise AssertionError("unexpected script")


@pytest.fixture
def distributed(monkeypatch):
    """Simulate a multi-worker production deployment."""
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("WEB_CONCURRENCY", raising=False)
    redis = _FakeRedis()
    bus = SimpleNamespace(_degraded=False, _redis=redis)
    return redis, bus


@pytest.mark.asyncio
async def test_a_single_process_needs_no_shared_lease(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("WEB_CONCURRENCY", "1")
    lease = cl._MLMutationLease(None)
    assert await lease.acquire() is True
    assert lease.owned is True
    await lease.ensure_owned()  # no-op outside distributed mode
    await lease.release()
    assert lease.owned is False


@pytest.mark.asyncio
async def test_distributed_mode_refuses_without_shared_redis(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(cl.ContinuousLearningCoordinationError, match="shared Redis"):
        await cl._MLMutationLease(None).acquire()

    degraded = SimpleNamespace(_degraded=True, _redis=_FakeRedis())
    with pytest.raises(cl.ContinuousLearningCoordinationError):
        await cl._MLMutationLease(degraded).acquire()

    no_client = SimpleNamespace(_degraded=False, _redis=None)
    with pytest.raises(cl.ContinuousLearningCoordinationError, match="connected shared Redis"):
        await cl._MLMutationLease(no_client).acquire()


def test_worker_count_above_one_also_requires_coordination(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("WEB_CONCURRENCY", "4")
    assert cl._distributed_coordination_required() is True
    monkeypatch.setenv("WEB_CONCURRENCY", "not-a-number")
    assert cl._distributed_coordination_required() is True


@pytest.mark.asyncio
async def test_only_one_holder_at_a_time_and_release_frees_the_key(distributed):
    redis, bus = distributed
    first = cl._MLMutationLease(bus, key="k", ttl_s=30, label="t1")
    second = cl._MLMutationLease(bus, key="k", ttl_s=30, label="t2")
    try:
        assert await first.acquire() is True
        assert await second.acquire() is False
        assert second.owned is False
        await first.ensure_owned()  # still ours

        await first.release()
        assert "k" not in redis.store
        assert await second.acquire() is True
    finally:
        await first.release()
        await second.release()


@pytest.mark.asyncio
async def test_ensure_owned_detects_that_another_worker_took_the_key(distributed):
    redis, bus = distributed
    lease = cl._MLMutationLease(bus, key="k", ttl_s=30, label="t")
    try:
        assert await lease.acquire() is True
        redis.store["k"] = "someone-else"  # the lease expired and was taken
        with pytest.raises(cl.ContinuousLearningCoordinationError, match="ownership changed"):
            await lease.ensure_owned()
        assert lease.owned is False  # marked lost
    finally:
        await lease.release()


@pytest.mark.asyncio
async def test_ensure_owned_fails_closed_when_redis_cannot_verify(distributed, monkeypatch):
    redis, bus = distributed
    lease = cl._MLMutationLease(bus, key="k", ttl_s=30, label="t")
    try:
        assert await lease.acquire() is True

        async def _down(key):
            raise OSError("timeout")

        monkeypatch.setattr(redis, "get", _down)
        with pytest.raises(cl.ContinuousLearningCoordinationError, match="cannot be verified"):
            await lease.ensure_owned()
        assert lease.owned is False
    finally:
        monkeypatch.undo()
        await lease.release()


@pytest.mark.asyncio
async def test_acquire_failure_from_redis_is_a_coordination_error(distributed, monkeypatch):
    redis, bus = distributed

    async def _down(*a, **k):
        raise OSError("connection refused")

    monkeypatch.setattr(redis, "set", _down)
    with pytest.raises(cl.ContinuousLearningCoordinationError, match="acquisition failed"):
        await cl._MLMutationLease(bus, key="k").acquire()


@pytest.mark.asyncio
async def test_the_renew_loop_marks_the_lease_lost_when_the_key_moves(distributed, monkeypatch):
    redis, bus = distributed
    lease = cl._MLMutationLease(bus, key="k", ttl_s=30, label="t")
    fast = AsyncMock(return_value=None)
    monkeypatch.setattr(cl.asyncio, "sleep", fast)
    try:
        assert await lease.acquire() is True
        redis.store["k"] = "other"  # renewal will now return 0
        await asyncio.wait_for(lease._renew_loop(), timeout=2)
        assert lease._lost is True
        assert lease.owned is False
    finally:
        monkeypatch.undo()
        await lease.release()


@pytest.mark.asyncio
async def test_the_renew_loop_treats_a_redis_error_as_lost(distributed, monkeypatch):
    redis, bus = distributed
    lease = cl._MLMutationLease(bus, key="k", ttl_s=30, label="t")
    fast = AsyncMock(return_value=None)
    monkeypatch.setattr(cl.asyncio, "sleep", fast)
    try:
        assert await lease.acquire() is True
        redis.fail_renew = True
        await asyncio.wait_for(lease._renew_loop(), timeout=2)
        assert lease._lost is True
    finally:
        monkeypatch.undo()
        await lease.release()


@pytest.mark.asyncio
async def test_a_healthy_renewal_keeps_the_lease(distributed, monkeypatch):
    redis, bus = distributed
    lease = cl._MLMutationLease(bus, key="k", ttl_s=30, label="t")
    calls = {"n": 0}

    async def _sleep_then_stop(_interval):
        calls["n"] += 1
        if calls["n"] >= 2:
            lease._owned = False  # end the loop after two healthy renewals

    monkeypatch.setattr(cl.asyncio, "sleep", _sleep_then_stop)
    try:
        assert await lease.acquire() is True
        await asyncio.wait_for(lease._renew_loop(), timeout=2)
        assert lease._lost is False
        assert redis.store["k"] == lease.token
    finally:
        monkeypatch.undo()
        await lease.release()


@pytest.mark.asyncio
async def test_release_cancels_the_renew_task_and_deletes_only_our_key(distributed):
    redis, bus = distributed
    lease = cl._MLMutationLease(bus, key="k", ttl_s=30, label="t")
    assert await lease.acquire() is True
    task = lease._renew_task
    assert task is not None and not task.done()
    redis.store["k"] = "not-ours"  # someone else's key must survive our release
    await lease.release()
    assert task.done()
    assert redis.store["k"] == "not-ours"
    assert lease.owned is False


@pytest.mark.asyncio
async def test_reacquire_while_holding_revalidates_instead_of_double_taking(distributed):
    redis, bus = distributed
    lease = cl._MLMutationLease(bus, key="k", ttl_s=30, label="t")
    try:
        assert await lease.acquire() is True
        assert await lease.acquire() is True  # still ours: verified, not re-set
        assert redis.store["k"] == lease.token
    finally:
        await lease.release()
