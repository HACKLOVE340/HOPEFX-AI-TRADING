# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Two real runners, shared records, live owners, and cancellation delivery."""

from __future__ import annotations

import importlib
import os
import threading
import time
import uuid

import fakeredis
import pytest
from ai.jobs.runner import JobRunner
from ai.jobs.store import RedisJobStore


def test_shared_job_requirement_cannot_silently_fall_back_to_memory(monkeypatch):
    from ai.jobs import runner as module
    from ai.jobs import store as stores

    monkeypatch.setenv("HOPEFX_AI_REQUIRE_SHARED_JOBS", "true")
    monkeypatch.setattr(stores, "build_from_env", lambda: None)
    monkeypatch.setattr(module, "_RUNNER", None)
    with pytest.raises(module.JobPersistenceUnavailable):
        module.get_runner()


@pytest.fixture(params=["fakeredis", "redis"])
def runners(request):
    if request.param == "redis":
        redis_module = importlib.import_module("redis")
        socket = os.getenv("HOPEFX_TEST_REDIS_SOCKET")
        url = os.getenv("HOPEFX_TEST_REDIS_URL")
        if not socket and not url:
            pytest.skip("an isolated Redis test service is not configured")
        client = (
            redis_module.Redis(unix_socket_path=socket, decode_responses=True)
            if socket
            else redis_module.Redis.from_url(url, decode_responses=True)
        )
    else:
        client = fakeredis.FakeRedis(decode_responses=True)
    store = RedisJobStore(client)
    initial_keys = set(client.scan_iter(match="hopefx:ai:*"))
    if "hopefx:ai:jobs:alice" in initial_keys:
        pytest.fail("Use a dedicated Redis test service without existing Alice records")
    owner = JobRunner(max_concurrent=1, store=store)
    reader = JobRunner(max_concurrent=1, store=RedisJobStore(client))
    yield owner, reader, store, client
    owner.shutdown()
    reader.shutdown()
    # Remove only keys created by this test, never FLUSHDB or shared state.
    created = set(client.scan_iter(match="hopefx:ai:*")) - initial_keys
    if created:
        client.delete(*created)


def _wait(predicate, seconds=5):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("the required job transition did not arrive")


def _held_job(owner, release, prompt="private research"):
    entered = threading.Event()

    def work(report):
        report("working")
        entered.set()
        assert release.wait(5)
        return "must be discarded after cancellation"

    job_id = owner.submit(prompt=prompt, operator="alice", work=work)
    assert entered.wait(5)
    return job_id


def test_another_worker_sees_running_work_and_its_revision(runners):
    """Break caught: absence from reader memory falsely implies a dead owner."""
    owner, reader, _, _ = runners
    release = threading.Event()
    try:
        job_id = _held_job(owner, release)
        snapshot = reader.snapshot(operator="alice")
        job = next(job for job in snapshot["jobs"] if job["id"] == job_id)
        assert job["state"] == "running"
        assert job["rev"] == owner.get(job_id).rev
        assert snapshot["running"] == 1
        assert reader.recover("alice")[0].state == "running"
        assert reader.snapshot(operator="bob")["jobs"] == []
    finally:
        release.set()


def test_cancellation_on_another_worker_reaches_the_owner(runners):
    owner, reader, _, _ = runners
    release = threading.Event()
    try:
        job_id = _held_job(owner, release)
        assert reader.cancel(job_id, operator="bob") is False
        assert reader.cancel(job_id, operator="alice") is True
        release.set()
        _wait(lambda: owner.get(job_id).state == "cancelled")
        assert owner.get(job_id).result is None
        _wait(lambda: reader.recover("alice")[0].state == "cancelled")
        assert reader.cancel(job_id, operator="alice") is False
    finally:
        release.set()


def test_a_remote_cancelled_queued_job_never_executes(runners):
    owner, reader, _, _ = runners
    release = threading.Event()
    executed = threading.Event()
    try:
        _held_job(owner, release)
        queued = owner.submit(prompt="queued", operator="alice", work=lambda _: executed.set())
        assert reader.cancel(queued, operator="alice") is True
        release.set()
        _wait(lambda: owner.get(queued).state == "cancelled")
        assert not executed.is_set()
    finally:
        release.set()


def test_cancellation_between_result_check_and_commit_wins(runners, monkeypatch):
    """Inject after WATCH, before EXEC; the accepted result must stay absent."""
    from ai.jobs import store as module

    owner, reader, _, _ = runners
    release = threading.Event()
    original_dumps = module.json.dumps
    injected = threading.Event()
    prompt = "commit race " + uuid.uuid4().hex
    try:
        job_id = _held_job(owner, release, prompt=prompt)

        def inject(payload, *args, **kwargs):
            if (
                isinstance(payload, dict)
                and payload.get("id") == job_id
                and payload.get("state") == "succeeded"
                and not injected.is_set()
            ):
                injected.set()
                assert reader.cancel(job_id, operator="alice")
            return original_dumps(payload, *args, **kwargs)

        monkeypatch.setattr(module.json, "dumps", inject)
        release.set()
        _wait(lambda: owner.get(job_id).state == "cancelled")
        assert injected.is_set(), "the cancellation race injection did not apply"
        assert owner.get(job_id).result is None
        assert reader.recover("alice")[0].state == "cancelled"
        from ai.core import context

        assert f"{prompt} — cancelled" in context.describe("alice")
    finally:
        release.set()


def test_a_dead_owner_is_interrupted_and_cannot_publish_a_late_result(runners):
    owner, reader, store, client = runners
    release = threading.Event()
    try:
        job_id = _held_job(owner, release)
        record = next(record for record in store.read_for("alice") if record.id == job_id)
        assert record.owner_id
        # Inject server-side lease expiry while the physical thread is alive.
        assert client.delete(f"hopefx:ai:job-owner:{record.owner_id}") == 1
        assert reader.recover("alice")[0].state == "interrupted"
        release.set()
        _wait(lambda: owner.get(job_id).state == "interrupted")
        assert owner.get(job_id).result is None
        assert reader.recover("alice")[0].state == "interrupted"
    finally:
        release.set()


def test_liveness_store_failure_is_reported_as_unknown_not_interrupted(runners, monkeypatch):
    from ai.jobs.runner import JobPersistenceUnavailable

    owner, reader, _, client = runners
    release = threading.Event()
    try:
        _held_job(owner, release)

        def unavailable(*args, **kwargs):
            raise ConnectionError("shared state offline")

        monkeypatch.setattr(client, "exists", unavailable)
        with pytest.raises(JobPersistenceUnavailable):
            reader.snapshot(operator="alice")
    finally:
        release.set()
