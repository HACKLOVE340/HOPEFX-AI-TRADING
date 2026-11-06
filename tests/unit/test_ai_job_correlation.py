"""A queued AI job retains its own request ID across worker boundaries."""

from threading import Event
import json

import pytest

from ai.gateway import audit
from ai.jobs.runner import JobRunner
from ai.jobs.store import InMemoryJobStore, JobRecord, RedisJobStore, build_from_env, interrupted
from core.request_correlation import request_id

pytestmark = pytest.mark.unit


def _audit():
    return audit.record_call(
        operator="alice",
        role="reasoning",
        prompt="research",
        attempts=[],
        served_by=None,
        model=None,
        latency_ms=0,
        cost_usd=0,
        tokens_in=0,
        tokens_out=0,
    )["correlation_id"]


@pytest.mark.asyncio
async def test_queued_jobs_keep_their_request_ids_and_recover_them():
    gate = Event()
    entered = Event()
    store = InMemoryJobStore()
    runner = JobRunner(max_concurrent=1, store=store)

    def first(_report):
        entered.set()
        assert gate.wait(5)
        return _audit()

    token = request_id.set("req-first")
    try:
        first_id = runner.submit(prompt="first", work=first, operator="alice")
    finally:
        request_id.reset(token)
    assert entered.wait(5)
    token = request_id.set("req-second")
    try:
        second_id = runner.submit(prompt="second", work=lambda _report: _audit(), operator="alice")
    finally:
        request_id.reset(token)
    gate.set()
    try:
        await runner.wait_for([first_id, second_id], timeout=5)
        assert runner.get(first_id).result == "req-first"
        assert runner.get(second_id).result == "req-second"
        assert runner.get(second_id).as_dict()["correlation_id"] == "req-second"
    finally:
        runner.shutdown()

    recovered = JobRunner(store=store)
    try:
        assert {r.id: r.correlation_id for r in recovered.recover("alice")} == {
            first_id: "req-first",
            second_id: "req-second",
        }
        assert recovered.recover("bob") == []
    finally:
        recovered.shutdown()


def test_older_job_record_without_correlation_key_remains_readable():
    record = JobRecord.from_dict({"id": "old", "operator": "alice", "prompt": "p", "state": "succeeded"})
    assert record.correlation_id == ""


def test_redis_store_keeps_correlation_private_and_skips_bad_records():
    class FakeRedis:
        def __init__(self):
            self.rows = {}
            self.ttls = {}
            self.values = {}

        def pipeline(self):
            return FakePipeline(self)

        def hset(self, key, name, value):
            self.rows.setdefault(key, {})[name] = value

        def hget(self, key, name):
            return self.rows.get(key, {}).get(name)

        def hgetall(self, key):
            return self.rows.get(key, {})

        def exists(self, key):
            return key in self.values

        def set(self, key, value, **_kwargs):
            self.values[key] = value
            return True

        def expire(self, key, seconds):
            self.ttls[key] = seconds

    class FakePipeline:
        """Small synchronous pipeline fake for the store's WATCH/MULTI path."""

        def __init__(self, client):
            self.client = client

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def watch(self, *_keys):
            pass

        def exists(self, key):
            return self.client.exists(key)

        def hget(self, key, name):
            return self.client.hget(key, name)

        def multi(self):
            pass

        def hset(self, key, name, value):
            return self.client.hset(key, name, value)

        def expire(self, key, seconds):
            return self.client.expire(key, seconds)

        def set(self, key, value, **kwargs):
            return self.client.set(key, value, **kwargs)

        def execute(self):
            return []

    client = FakeRedis()
    store = RedisJobStore(client)
    record = JobRecord(id="j1", operator="alice", prompt="p", state="running", correlation_id="req-alice")
    store.write(record)
    key = "hopefx:ai:jobs:alice"
    assert json.loads(client.rows[key]["j1"])["correlation_id"] == "req-alice"
    assert client.ttls[key] > 0
    client.rows[key]["bad"] = "{broken"
    assert store.read_for("alice") == [record]
    assert store.read_for("bob") == []
    assert interrupted(record).correlation_id == "req-alice"


def test_job_store_declines_to_claim_durability_without_reachable_redis(monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False)
    assert build_from_env() is None
    monkeypatch.setenv("REDIS_URL", "invalid://unreachable")
    assert build_from_env() is None


@pytest.mark.parametrize(
    "payload", [None, {"id": ""}, {"id": "j", "operator": "a", "prompt": "p", "state": "s", "progress": 42}]
)
def test_corrupt_or_legacy_records_are_handled_explicitly(payload):
    if payload is None or not payload.get("id"):
        with pytest.raises(ValueError):
            JobRecord.from_dict(payload)
    else:
        assert JobRecord.from_dict(payload).progress == []


@pytest.mark.asyncio
async def test_explicit_background_correlation_overrides_ambient_request():
    """Triggered/background work must retain the event chain, not scheduler context."""
    runner = JobRunner(max_concurrent=1)
    token = request_id.set("scheduler-loop")
    try:
        job_id = runner.submit(
            prompt="triggered",
            work=lambda _report: _audit(),
            operator="system",
            correlation_id_value="event-chain-42",
        )
    finally:
        request_id.reset(token)

    try:
        await runner.wait_for([job_id], timeout=5)
        job = runner.get(job_id)
        assert job.correlation_id == "event-chain-42"
        assert job.result == "event-chain-42"
    finally:
        runner.shutdown()


def test_trigger_dispatcher_passes_event_correlation_to_runner():
    from types import SimpleNamespace

    from ai.jobs.triggered import TriggeredTask, TriggeredTaskDispatcher

    class Queue:
        def __init__(self):
            self.item = SimpleNamespace(
                payload={
                    "task": "review",
                    "trigger": "health",
                    "message_id": "m1",
                    "task_id": "t1",
                    "correlation_id": "event-chain-99",
                    "trigger_depth": 1,
                },
                operator="system",
                priority="secondary",
            )

        def pop(self):
            item, self.item = self.item, None
            return item

    class Runner:
        def __init__(self):
            self.kwargs = None

        def submit(self, **kwargs):
            self.kwargs = kwargs
            return "job-1"

    fake_runner = Runner()
    dispatcher = TriggeredTaskDispatcher(
        queue=Queue(),
        runner=fake_runner,
        tasks={
            "review": TriggeredTask(
                name="review",
                prompt="Review event",
                build=lambda payload: lambda _report: payload["message_id"],
            )
        },
    )

    assert dispatcher.drain(max_items=1) == 1
    assert fake_runner.kwargs["correlation_id_value"] == "event-chain-99"


def test_trigger_dispatcher_requeues_on_runner_backpressure():
    """A transient full runner must not make event-triggered work disappear."""
    from ai.jobs.priority import AgeingPriorityQueue
    from ai.jobs.runner import QueueFull
    from ai.jobs.triggered import TriggeredTask, TriggeredTaskDispatcher

    queue = AgeingPriorityQueue(max_queued=4, ageing_s=30.0)
    original = queue.push(
        "health:m1",
        priority="secondary",
        operator="system",
        now=100.0,
        payload={
            "task": "review",
            "trigger": "health",
            "message_id": "m1",
            "task_id": "t1",
            "correlation_id": "event-chain",
            "trigger_depth": 1,
        },
    )

    class Runner:
        def __init__(self):
            self.full = True
            self.calls = 0

        def submit(self, **_kwargs):
            self.calls += 1
            if self.full:
                raise QueueFull("busy")
            return "job-1"

    fake_runner = Runner()
    dispatcher = TriggeredTaskDispatcher(
        queue=queue,
        runner=fake_runner,
        tasks={
            "review": TriggeredTask(
                name="review",
                prompt="Review event",
                build=lambda payload: lambda _report: payload["message_id"],
            )
        },
    )

    assert dispatcher.drain(max_items=32) == 0
    assert fake_runner.calls == 1, "the same drain pass retried a saturated runner"
    assert queue.waiting() == 1
    requeued = queue.pop(now=101.0)
    assert requeued is not None
    assert requeued.id == original.id
    assert requeued.enqueued_at == original.enqueued_at
    queue.push(
        requeued.id,
        priority=requeued.priority,
        operator=requeued.operator,
        payload=requeued.payload,
        now=requeued.enqueued_at,
    )

    fake_runner.full = False
    assert dispatcher.drain(max_items=1) == 1
    assert queue.waiting() == 0
