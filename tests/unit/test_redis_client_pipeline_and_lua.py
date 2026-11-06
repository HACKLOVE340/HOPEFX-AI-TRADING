"""cache/redis_client.py: RedisPipelineBatch, pipeline_batch and eval_script.

These are the bulk-write and atomic-script entry points. Each one must degrade to
a harmless result when Redis is unavailable, and must not raise into the trading
path. The tests use a fake async client, so no Redis is needed. They pin:

- a pipeline batch sends its commands once, on a clean exit only,
- an exception inside the batch block discards the pending commands,
- eval_script uses EVALSHA after the first EVAL, and recovers from NOSCRIPT by
  falling back to EVAL,
- unknown script names are rejected loudly, while transport errors return None.
"""

from __future__ import annotations

import asyncio

import pytest

import cache.redis_client as rc


class _FakePipe:
    def __init__(self, fail_execute=False):
        self.ops: list[tuple] = []
        self.fail_execute = fail_execute
        self.executed = 0

    def set(self, *a):
        self.ops.append(("set", *a))

    def expire(self, *a):
        self.ops.append(("expire", *a))

    async def execute(self):
        self.executed += 1
        if self.fail_execute:
            raise ConnectionError("pipe down")
        return [True for _ in self.ops]


class _FakeClient:
    def __init__(self, pipe=None, pipeline_error=False, fail_execute=False):
        self._pipe = pipe if pipe is not None else _FakePipe(fail_execute=fail_execute)
        self._pipeline_error = pipeline_error
        self.evalsha_calls: list = []
        self.eval_calls: list = []
        self.loaded: list[str] = []
        self.evalsha_error: Exception | None = None
        self.eval_error: Exception | None = None
        self.script_load_error: Exception | None = None
        self.eval_result = 1

    def pipeline(self, transaction=True):
        if self._pipeline_error:
            raise RuntimeError("no pipeline")
        return self._pipe

    async def evalsha(self, sha, numkeys, *params):
        self.evalsha_calls.append((sha, numkeys, params))
        if self.evalsha_error is not None:
            raise self.evalsha_error
        return self.eval_result

    async def eval(self, body, numkeys, *params):
        self.eval_calls.append((numkeys, params))
        if self.eval_error is not None:
            raise self.eval_error
        return self.eval_result

    async def script_load(self, body):
        if self.script_load_error is not None:
            raise self.script_load_error
        self.loaded.append(body)
        return "sha-" + str(len(self.loaded))


def _use(monkeypatch, client):
    async def fake_get_redis():
        return client

    monkeypatch.setattr(rc, "get_redis", fake_get_redis)


@pytest.fixture(autouse=True)
def _fresh_script_cache(monkeypatch):
    monkeypatch.setattr(rc, "_script_shas", {})


# ── RedisPipelineBatch ────────────────────────────────────────────────────


def test_a_batch_sends_its_commands_once_on_a_clean_exit():
    pipe = _FakePipe()

    async def scenario():
        async with rc.RedisPipelineBatch(_FakeClient(pipe)) as batch:
            batch.set("k1", "v1")
            batch.expire("k1", 60)

    asyncio.run(scenario())
    assert pipe.ops == [("set", "k1", "v1"), ("expire", "k1", 60)]
    assert pipe.executed == 1


def test_an_exception_inside_the_batch_discards_the_pending_commands():
    pipe = _FakePipe()

    async def scenario():
        async with rc.RedisPipelineBatch(_FakeClient(pipe)) as batch:
            batch.set("k", "v")
            raise ValueError("bad input")

    with pytest.raises(ValueError):
        asyncio.run(scenario())
    assert pipe.executed == 0


def test_a_failing_execute_is_logged_and_does_not_escape_the_block():
    async def scenario():
        async with rc.RedisPipelineBatch(_FakeClient(fail_execute=True)) as batch:
            batch.set("k", "v")

    asyncio.run(scenario())  # must not raise


def test_a_batch_with_no_client_is_a_silent_no_op():
    async def scenario():
        async with rc.RedisPipelineBatch(None) as batch:
            batch.set("k", "v")
            batch.anything_at_all(1, 2)
        return batch

    batch = asyncio.run(scenario())
    assert batch._pipe is None


def test_a_pipeline_that_cannot_be_created_degrades_to_no_op():
    async def scenario():
        async with rc.RedisPipelineBatch(_FakeClient(pipeline_error=True)) as batch:
            return batch.set("k", "v")

    assert asyncio.run(scenario()) is None


# ── pipeline_batch ────────────────────────────────────────────────────────


def test_pipeline_batch_returns_one_result_per_command(monkeypatch):
    pipe = _FakePipe()
    _use(monkeypatch, _FakeClient(pipe))
    results = asyncio.run(rc.pipeline_batch([("set", "a", "1"), ("expire", "a", 30)]))
    assert results == [True, True]
    assert pipe.ops == [("set", "a", "1"), ("expire", "a", 30)]


def test_pipeline_batch_returns_empty_without_a_client(monkeypatch):
    _use(monkeypatch, None)
    assert asyncio.run(rc.pipeline_batch([("set", "a", "1")])) == []


def test_pipeline_batch_returns_empty_on_failure(monkeypatch):
    _use(monkeypatch, _FakeClient(pipe=_FakePipe(fail_execute=True)))
    assert asyncio.run(rc.pipeline_batch([("set", "a", "1")])) == []


# ── eval_script ───────────────────────────────────────────────────────────


def test_an_unknown_script_name_is_rejected(monkeypatch):
    _use(monkeypatch, _FakeClient())
    with pytest.raises(ValueError, match="Unknown Lua script"):
        asyncio.run(rc.eval_script("no_such_script", [], []))


def test_eval_script_returns_none_without_a_client(monkeypatch):
    _use(monkeypatch, None)
    assert asyncio.run(rc.eval_script("cas", ["k"], ["a", "b", "0"])) is None


def test_the_first_call_uses_eval_and_caches_the_sha(monkeypatch):
    client = _FakeClient()
    _use(monkeypatch, client)
    result = asyncio.run(rc.eval_script("cas", ["k"], ["old", "new", "0"]))
    assert result == 1
    assert len(client.eval_calls) == 1
    assert client.loaded and rc._script_shas["cas"] == "sha-1"


def test_later_calls_use_evalsha_with_the_cached_sha(monkeypatch):
    client = _FakeClient()
    _use(monkeypatch, client)
    rc._script_shas["cas"] = "cached-sha"
    asyncio.run(rc.eval_script("cas", ["k"], ["old", "new", "0"]))
    assert client.evalsha_calls == [("cached-sha", 1, ("k", "old", "new", "0"))]
    assert client.eval_calls == []


def test_a_flushed_script_cache_falls_back_to_eval(monkeypatch):
    client = _FakeClient()
    client.evalsha_error = RuntimeError("NOSCRIPT No matching script")
    _use(monkeypatch, client)
    rc._script_shas["cas"] = "stale-sha"
    assert asyncio.run(rc.eval_script("cas", ["k"], ["a", "b", "0"])) == 1
    assert len(client.eval_calls) == 1
    assert "cas" in rc._script_shas and rc._script_shas["cas"] != "stale-sha"


def test_an_evalsha_failure_other_than_noscript_returns_none_without_eval(monkeypatch):
    client = _FakeClient()
    client.evalsha_error = RuntimeError("connection reset")
    _use(monkeypatch, client)
    rc._script_shas["cas"] = "sha"
    assert asyncio.run(rc.eval_script("cas", ["k"], ["a", "b", "0"])) is None
    assert client.eval_calls == []


def test_an_eval_failure_returns_none(monkeypatch):
    client = _FakeClient()
    client.eval_error = RuntimeError("syntax error")
    _use(monkeypatch, client)
    assert asyncio.run(rc.eval_script("cas", ["k"], ["a", "b", "0"])) is None


def test_a_failed_script_load_still_returns_the_eval_result(monkeypatch):
    client = _FakeClient()
    client.script_load_error = RuntimeError("SCRIPT LOAD denied")
    _use(monkeypatch, client)
    assert asyncio.run(rc.eval_script("cas", ["k"], ["a", "b", "0"])) == 1
    assert "cas" not in rc._script_shas
