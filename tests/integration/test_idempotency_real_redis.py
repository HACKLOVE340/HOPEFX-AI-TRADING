"""Explicit real-Redis tests for idempotency CAS; no flush or shared-key cleanup.

Set HOPEFX_TEST_IDEMPOTENCY_REDIS_URL to an isolated Redis instance. An absent
URL skips these tests; a configured but unreachable instance is a failure.
This does not test persistence, replication, eviction or failover.
"""

from __future__ import annotations

import multiprocessing
import os
import uuid

import pytest
import redis

from core import idempotency as idem

pytestmark = pytest.mark.integration
BODY = {"symbol": "XAUUSD", "side": "BUY"}


@pytest.fixture
def real_store(monkeypatch):
    url = os.getenv("HOPEFX_TEST_IDEMPOTENCY_REDIS_URL")
    if not url:
        pytest.skip("set HOPEFX_TEST_IDEMPOTENCY_REDIS_URL to run against isolated Redis")
    client = redis.Redis.from_url(url, decode_responses=True, socket_timeout=3)
    client.ping()  # configured but unreachable must fail, not silently skip
    user, key = "integration-" + uuid.uuid4().hex, "claim"
    monkeypatch.setattr(idem, "_redis", lambda: client)
    try:
        yield client, user, key, url
    finally:
        client.delete(idem._full_key(user, key))
        client.close()


def _claim_worker(url, user, key, owner, barrier, queue):
    client = redis.Redis.from_url(url, decode_responses=True, socket_timeout=3)
    idem._redis = lambda: client
    try:
        barrier.wait(timeout=10)
        try:
            idem.begin(user, key, BODY, owner)
        except idem.IdempotencyConflict:
            queue.put("conflict")
        else:
            queue.put("claimed")
    except Exception as exc:
        queue.put(f"error:{type(exc).__name__}")
    finally:
        client.close()


def test_real_redis_multi_process_claim_has_one_winner(real_store):
    _, user, key, url = real_store
    if "fork" not in multiprocessing.get_all_start_methods():
        pytest.skip("requires POSIX fork")
    ctx = multiprocessing.get_context("fork")
    barrier, queue = ctx.Barrier(8), ctx.Queue()
    workers = [ctx.Process(target=_claim_worker, args=(url, user, key, str(i), barrier, queue)) for i in range(8)]
    for worker in workers:
        worker.start()
    results = [queue.get(timeout=20) for _ in workers]
    for worker in workers:
        worker.join(timeout=20)
        assert worker.exitcode == 0
    assert results.count("claimed") == 1, results
    assert results.count("conflict") == 7, results


def test_real_redis_stale_owner_cannot_modify_new_claim(real_store):
    client, user, key, _ = real_store
    assert idem.begin(user, key, BODY, "old") is None
    full = idem._full_key(user, key)
    assert client.ttl(full) == -1
    client.delete(full)  # model an externally lost or deleted reservation
    assert idem.begin(user, key, BODY, "new") is None
    for transition in (
        lambda: idem.release(user, key, "old"),
        lambda: idem.mark_unknown(user, key, BODY, "old"),
        lambda: idem.complete(user, key, BODY, {"order_id": "old"}, "old"),
        lambda: idem.release(user, key),
    ):
        with pytest.raises(idem.IdempotencyUnavailable):
            transition()
    idem.complete(user, key, BODY, {"order_id": "new"}, "new")
    assert idem.begin(user, key, BODY) == {"order_id": "new"}
    assert client.ttl(full) > 0


def test_real_redis_lost_transition_reply_remains_non_replayable(real_store, monkeypatch):
    client, user, key, _ = real_store
    assert idem.begin(user, key, BODY, "owner") is None

    class LostEvalReply:
        def get(self, name):
            return client.get(name)

        def eval(self, *args):
            client.eval(*args)
            raise TimeoutError("simulated lost reply after committed transition")

    monkeypatch.setattr(idem, "_redis", lambda: LostEvalReply())
    with pytest.raises(idem.IdempotencyUnavailable):
        idem.mark_unknown(user, key, BODY, "owner")
    monkeypatch.setattr(idem, "_redis", lambda: client)
    with pytest.raises(idem.IdempotencyConflict, match="UNKNOWN"):
        idem.begin(user, key, BODY)
    assert client.ttl(idem._full_key(user, key)) == -1
