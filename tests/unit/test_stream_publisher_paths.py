"""data_layer/stream/publisher.py TickConsumer: reclaim, dead-letter and run-state paths.

A scripted async Redis records every command so assertions check the exact stream
commands issued. Pins the fixes: delivery counts come from XPENDING ``times_delivered``
(the old code read a ``_delivery_count`` field the publisher never writes); the Redis<7
fallback reprocesses messages under the limit and dead-letters the rest; ``_running``
is not set when there are no streams to read.
"""

from __future__ import annotations

import pytest

from data_layer.stream.publisher import StreamConfig, TickConsumer

MAX = 3  # StreamConfig.max_delivery_attempts for these tests


class _FakeRedis:
    def __init__(
        self,
        *,
        autoclaim=None,
        autoclaim_error=None,
        pending=None,
        pending_error=None,
        claimed=None,
        dlq_fail=False,
        ack_fail=False,
        read_results=None,
    ):
        self.autoclaim_result = autoclaim
        self.autoclaim_error = autoclaim_error
        self.pending = pending if pending is not None else {}
        self.pending_error = pending_error
        self.claimed = claimed if claimed is not None else {}
        self.dlq_fail = dlq_fail
        self.ack_fail = ack_fail
        self.read_results = list(read_results or [])
        self.calls: list[tuple[str, tuple, dict]] = []
        self.acked: list[str] = []
        self.dlq: list[tuple[str, dict]] = []

    async def xreadgroup(self, **kw):
        self.calls.append(("xreadgroup", (), kw))
        return self.read_results.pop(0) if self.read_results else []

    async def xautoclaim(self, stream, group, consumer, min_idle_time, start_id, count):
        self.calls.append(("xautoclaim", (stream,), {"min_idle_time": min_idle_time}))
        if self.autoclaim_error is not None:
            raise self.autoclaim_error
        return self.autoclaim_result

    async def xpending_range(self, stream, group, min, max, count, idle=None, consumername=None):
        self.calls.append(("xpending_range", (stream,), {"min": min, "max": max, "idle": idle}))
        if self.pending_error is not None:
            raise self.pending_error
        if min == "-":
            return [{"message_id": mid, "times_delivered": n} for mid, n in self.pending.items()]
        if min in self.pending:
            return [{"message_id": min, "times_delivered": self.pending[min]}]
        return []

    async def xclaim(self, stream, group, consumer, min_idle_time, message_ids):
        self.calls.append(("xclaim", (stream,), {"ids": list(message_ids)}))
        return [(mid, self.claimed[mid]) for mid in message_ids if mid in self.claimed]

    async def xack(self, stream, group, msg_id):
        self.calls.append(("xack", (stream,), {"id": msg_id}))
        if self.ack_fail:
            raise ConnectionError("xack down")
        self.acked.append(msg_id)
        return 1

    async def xadd(self, stream, fields, maxlen=None, approximate=None):
        self.calls.append(("xadd", (stream,), {}))
        if self.dlq_fail:
            raise ConnectionError("dlq down")
        self.dlq.append((stream, dict(fields)))
        return b"9-0"


def _consumer(redis, *, symbols=("XAUUSD",), **cfg):
    config = StreamConfig(max_delivery_attempts=MAX, reclaim_idle_ms=1000, batch_size=10, **cfg)
    c = TickConsumer(config=config, symbols=list(symbols))
    c._redis = redis
    return c


def _fields(symbol="XAUUSD", price="2000.5"):
    return {"symbol": symbol, "price": price, "bid": "1999.9", "ask": "2000.1", "ts": "1700000000000"}


def _stream(symbol="XAUUSD"):
    return f"{StreamConfig().stream_prefix}{symbol}"


# ── run() state ──────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_run_with_no_streams_returns_without_claiming_to_run() -> None:
    redis = _FakeRedis()
    c = _consumer(redis, symbols=())
    await c.run()
    assert c._running is False
    assert not [call for call in redis.calls if call[0] == "xreadgroup"]


@pytest.mark.asyncio
async def test_run_stops_when_stop_is_called_from_a_read() -> None:
    redis = _FakeRedis()
    c = _consumer(redis)
    orig = redis.xreadgroup

    async def _read_then_stop(**kw):
        result = await orig(**kw)
        c._running = False
        return result

    redis.__dict__["xreadgroup"] = _read_then_stop
    await c.run()
    assert c._running is False
    assert redis.calls[0][0] == "xreadgroup"


@pytest.mark.asyncio
async def test_run_processes_a_batch_and_acks_it() -> None:
    stream = _stream()
    redis = _FakeRedis(read_results=[[(stream, [("1-0", _fields())])]])
    c = _consumer(redis)
    seen = []

    async def handler(symbol, tick, msg_id):
        seen.append((symbol, msg_id))
        c._running = False

    c.register_handler(handler)
    await c.run()
    assert seen == [("XAUUSD", "1-0")]
    assert redis.acked == ["1-0"]
    assert c.ack_count == 1


@pytest.mark.asyncio
async def test_run_counts_read_errors_and_keeps_going(monkeypatch) -> None:
    import data_layer.stream.publisher as pub

    monkeypatch.setattr(pub.asyncio, "sleep", _no_sleep)
    redis = _FakeRedis()
    c = _consumer(redis)
    calls = {"n": 0}

    async def _flaky(**kw):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ConnectionError("read down")
        c._running = False
        return []

    redis.__dict__["xreadgroup"] = _flaky
    await c.run()
    assert c.error_count == 1
    assert calls["n"] == 2


@pytest.mark.asyncio
async def test_run_exits_on_cancellation() -> None:
    import asyncio

    redis = _FakeRedis()
    c = _consumer(redis)

    async def _cancel(**kw):
        raise asyncio.CancelledError()

    redis.__dict__["xreadgroup"] = _cancel
    await c.run()  # returns instead of propagating


async def _no_sleep(*a, **k):
    return None


# ── Process results ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_handler_failure_is_counted_and_the_message_still_acked() -> None:
    redis = _FakeRedis()
    c = _consumer(redis)

    async def bad(symbol, tick, msg_id):
        raise ValueError("handler bug")

    c.register_handler(bad)
    await c._process_results([(_stream(), [("5-0", _fields())])])
    assert c.error_count == 1
    assert redis.acked == ["5-0"]


@pytest.mark.asyncio
async def test_a_failed_ack_is_logged_and_not_counted() -> None:
    redis = _FakeRedis(ack_fail=True)
    c = _consumer(redis)
    await c._process_results([(_stream(), [("6-0", _fields())])])
    assert c.ack_count == 0


# ── Reclaim via XAUTOCLAIM (Redis 7+) ────────────────────────────────────────


@pytest.mark.asyncio
async def test_autoclaim_reprocesses_a_message_under_the_limit() -> None:
    stream = _stream()
    redis = _FakeRedis(
        autoclaim=("0-0", [("7-0", _fields())], []),
        pending={"7-0": 2},
    )
    c = _consumer(redis)
    seen = []

    async def handler(symbol, tick, msg_id):
        seen.append(msg_id)

    c.register_handler(handler)
    await c._reclaim_idle([stream])
    assert seen == ["7-0"]
    assert redis.acked == ["7-0"]
    assert redis.dlq == []


@pytest.mark.asyncio
async def test_autoclaim_dead_letters_a_message_at_the_limit() -> None:
    stream = _stream()
    redis = _FakeRedis(autoclaim=("0-0", [("8-0", _fields())], []), pending={"8-0": MAX})
    c = _consumer(redis)
    seen = []

    async def handler(symbol, tick, msg_id):  # pragma: no cover - must not run
        seen.append(msg_id)

    c.register_handler(handler)
    await c._reclaim_idle([stream])
    assert seen == [], "a poison message must not be reprocessed"
    assert len(redis.dlq) == 1
    dest, fields = redis.dlq[0]
    assert dest == StreamConfig().dlq_stream
    assert fields["_original_id"] == "8-0" and fields["_source_stream"] == stream
    assert c.dlq_count == 1


@pytest.mark.asyncio
async def test_autoclaim_with_nothing_idle_does_nothing() -> None:
    redis = _FakeRedis(autoclaim=("0-0", [], []))
    c = _consumer(redis)
    await c._reclaim_idle([_stream()])
    assert redis.acked == [] and redis.dlq == []


@pytest.mark.asyncio
async def test_non_redis_autoclaim_errors_are_logged_not_fallen_back() -> None:
    redis = _FakeRedis(autoclaim_error=ValueError("bad start id"))
    c = _consumer(redis)
    await c._reclaim_idle([_stream()])
    assert not [call for call in redis.calls if call[0] == "xclaim"]


# ── Reclaim fallback via XPENDING + XCLAIM (Redis < 7) ───────────────────────


@pytest.mark.asyncio
async def test_fallback_reprocesses_idle_messages_under_the_limit() -> None:
    stream = _stream()
    redis = _FakeRedis(
        autoclaim_error=Exception("ERR unknown command 'XAUTOCLAIM'"),
        pending={"10-0": 1, "11-0": 2},
        claimed={"10-0": _fields(price="1"), "11-0": _fields(price="2")},
    )
    c = _consumer(redis)
    seen = []

    async def handler(symbol, tick, msg_id):
        seen.append(msg_id)

    c.register_handler(handler)
    await c._reclaim_idle([stream])
    assert seen == ["10-0", "11-0"]
    assert redis.acked == ["10-0", "11-0"]
    assert redis.dlq == []


@pytest.mark.asyncio
async def test_fallback_dead_letters_over_limit_messages_and_reprocesses_the_rest() -> None:
    stream = _stream()
    redis = _FakeRedis(
        autoclaim_error=Exception("ERR unknown command"),
        pending={"12-0": MAX, "13-0": 1},
        claimed={"12-0": _fields(), "13-0": _fields(price="3")},
    )
    c = _consumer(redis)
    seen = []

    async def handler(symbol, tick, msg_id):
        seen.append(msg_id)

    c.register_handler(handler)
    await c._reclaim_idle([stream])
    assert seen == ["13-0"]
    assert [f["_original_id"] for _, f in redis.dlq] == ["12-0"]
    assert sorted(redis.acked) == ["12-0", "13-0"]


@pytest.mark.asyncio
async def test_fallback_with_no_pending_messages_returns_quietly() -> None:
    redis = _FakeRedis(autoclaim_error=Exception("ERR unknown command"), pending={})
    c = _consumer(redis)
    await c._reclaim_idle([_stream()])
    assert not [call for call in redis.calls if call[0] == "xclaim"]


@pytest.mark.asyncio
async def test_fallback_claims_nothing_when_entries_were_deleted() -> None:
    redis = _FakeRedis(autoclaim_error=Exception("ERR unknown command"), pending={"14-0": 1}, claimed={})
    c = _consumer(redis)
    await c._reclaim_idle([_stream()])
    assert redis.acked == [] and redis.dlq == []


@pytest.mark.asyncio
async def test_fallback_errors_are_logged_and_do_not_raise() -> None:
    redis = _FakeRedis(autoclaim_error=Exception("ERR unknown command"), pending_error=ConnectionError("gone"))
    c = _consumer(redis)
    await c._reclaim_idle([_stream()])  # must not raise


# ── Delivery counts and DLQ ──────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_delivery_counts_are_read_from_the_pending_list() -> None:
    redis = _FakeRedis(pending={"20-0": 4})
    c = _consumer(redis)
    counts = await c._delivery_counts(_stream(), ["20-0", "21-0"])
    assert counts == {"20-0": 4}, "ids absent from the PEL are omitted"


@pytest.mark.asyncio
async def test_delivery_count_lookup_errors_are_skipped() -> None:
    redis = _FakeRedis(pending_error=ConnectionError("down"))
    c = _consumer(redis)
    assert await c._delivery_counts(_stream(), ["22-0"]) == {}


@pytest.mark.asyncio
async def test_a_message_without_a_count_is_treated_as_a_first_delivery() -> None:
    redis = _FakeRedis()
    c = _consumer(redis)
    seen = []

    async def handler(symbol, tick, msg_id):
        seen.append(msg_id)

    c.register_handler(handler)
    await c._handle_reclaimed(_stream(), [("23-0", _fields())], None)
    assert seen == ["23-0"]


@pytest.mark.asyncio
async def test_a_failed_dlq_write_keeps_the_message_pending_and_is_not_counted() -> None:
    redis = _FakeRedis(dlq_fail=True)
    c = _consumer(redis)
    await c._send_to_dlq(_stream(), "24-0", _fields())
    assert c.dlq_count == 0
    assert redis.acked == [], "an un-copied message must not be acknowledged away"


@pytest.mark.asyncio
async def test_reclaim_ack_failure_is_logged_and_not_counted() -> None:
    redis = _FakeRedis(ack_fail=True)
    c = _consumer(redis)
    await c._handle_reclaimed(_stream(), [("25-0", _fields())], {"25-0": 1})
    assert c.ack_count == 0


@pytest.mark.asyncio
async def test_reclaim_handler_failure_still_acknowledges() -> None:
    redis = _FakeRedis()
    c = _consumer(redis)

    async def bad(symbol, tick, msg_id):
        raise RuntimeError("handler")

    c.register_handler(bad)
    await c._handle_reclaimed(_stream(), [("26-0", _fields())], {"26-0": 1})
    assert redis.acked == ["26-0"]


def test_stats_reports_running_state_as_false_before_start() -> None:
    c = _consumer(_FakeRedis())
    assert c._running is False


# ── TickPublisher ────────────────────────────────────────────────────────────

import types

import data_layer.stream.publisher as pub
from data_layer.stream.publisher import TickPublisher


class _Pipe:
    def __init__(self, owner, *, fail=False, results=None):
        self.owner = owner
        self.fail = fail
        self.results = results
        self.queued: list[tuple[str, tuple, dict]] = []

    def xadd(self, stream, fields, **kw):
        self.queued.append((stream, fields, kw))

    async def execute(self):
        if self.fail:
            raise ConnectionError("pipeline down")
        self.owner.executed.append(self.queued)
        if self.results is not None:
            return self.results
        return [f"{i}-0" for i, _ in enumerate(self.queued, start=1)]


class _PubRedis:
    def __init__(self, *, pipe_fail=False, group_error=None, info=None, info_error=None, results=None):
        self.pipe_fail = pipe_fail
        self.group_error = group_error
        self.info = info
        self.info_error = info_error
        self.results = results
        self.executed: list = []
        self.closed = False
        self.groups: list[tuple] = []

    def pipeline(self, transaction=False):
        return _Pipe(self, fail=self.pipe_fail, results=self.results)

    async def xgroup_create(self, stream, group, id, mkstream):
        self.groups.append((stream, group, id, mkstream))
        if self.group_error is not None:
            raise self.group_error

    async def xinfo_stream(self, stream):
        if self.info_error is not None:
            raise self.info_error
        return self.info

    async def aclose(self):
        self.closed = True


def _aio(monkeypatch, client):
    async def _from_url(url, **kw):
        _aio.urls.append(url)
        return client

    _aio.urls = []
    stub = types.SimpleNamespace(from_url=_from_url)
    monkeypatch.setattr(pub, "aioredis", stub)
    monkeypatch.setattr(pub, "_REDIS_AVAILABLE", True)
    return _aio


@pytest.mark.asyncio
async def test_publisher_connect_requires_the_redis_package(monkeypatch) -> None:
    monkeypatch.setattr(pub, "_REDIS_AVAILABLE", False)
    with pytest.raises(RuntimeError, match="redis"):
        await TickPublisher().connect()


@pytest.mark.asyncio
async def test_publisher_connect_and_close(monkeypatch) -> None:
    client = _PubRedis()
    aio = _aio(monkeypatch, client)
    p = TickPublisher(StreamConfig(redis_url="redis://:pw@h:6379/0"))
    await p.connect()
    assert p._connected is True
    assert aio.urls == ["redis://:pw@h:6379/0"]
    await p.close()
    assert client.closed is True and p._connected is False


@pytest.mark.asyncio
async def test_publisher_context_manager_connects_and_closes(monkeypatch) -> None:
    client = _PubRedis()
    _aio(monkeypatch, client)
    async with TickPublisher() as p:
        assert p._connected
    assert client.closed


@pytest.mark.asyncio
async def test_publish_refuses_before_connect() -> None:
    with pytest.raises(RuntimeError, match="not connected"):
        await TickPublisher().publish("XAUUSD", {"price": 1.0})


@pytest.mark.asyncio
async def test_publish_writes_both_streams_and_returns_the_first_id(monkeypatch) -> None:
    client = _PubRedis()
    _aio(monkeypatch, client)
    p = TickPublisher()
    await p.connect()
    msg_id = await p.publish("XAUUSD", {"price": 1905.5, "source": "finnhub"})
    assert msg_id == "1-0"
    assert p.published_count == 1
    streams = [q[0] for q in client.executed[0]]
    assert streams == [StreamConfig().stream_prefix + "XAUUSD", StreamConfig().fanout_stream]


@pytest.mark.asyncio
async def test_publish_failure_is_counted_and_returns_none(monkeypatch) -> None:
    client = _PubRedis(pipe_fail=True)
    _aio(monkeypatch, client)
    p = TickPublisher()
    await p.connect()
    assert await p.publish("XAUUSD", {"price": 1.0}) is None
    assert p.error_count == 1 and "pipeline down" in p.stats()["last_error"]


@pytest.mark.asyncio
async def test_publish_with_no_results_returns_none(monkeypatch) -> None:
    client = _PubRedis(results=[])
    _aio(monkeypatch, client)
    p = TickPublisher()
    await p.connect()
    assert await p.publish("XAUUSD", {"price": 1.0}) is None
    assert p.published_count == 1


@pytest.mark.asyncio
async def test_publish_skips_streams_that_are_switched_off(monkeypatch) -> None:
    client = _PubRedis()
    _aio(monkeypatch, client)
    p = TickPublisher(StreamConfig(publish_per_symbol=False, publish_fanout=True))
    await p.connect()
    await p.publish("XAUUSD", {"price": 1.0})
    assert [q[0] for q in client.executed[0]] == [StreamConfig().fanout_stream]


def test_tick_fields_are_strings_with_json_for_nested_values() -> None:
    p = TickPublisher()
    fields = p._tick_to_fields("XAUUSD", {"price": 2.5, "book": {"bid": 1}, "levels": [1, 2], "note": None})
    assert fields["symbol"] == "XAUUSD"
    assert fields["price"] == "2.5"
    assert fields["book"] == '{"bid": 1}'
    assert fields["levels"] == "[1, 2]"
    assert fields["note"] == ""
    assert "received_at" in fields


def test_tick_fields_keep_a_caller_supplied_receive_time() -> None:
    fields = TickPublisher()._tick_to_fields("XAUUSD", {"received_at": "123.0"})
    assert fields["received_at"] == "123.0"


@pytest.mark.asyncio
async def test_publish_batch_refuses_before_connect() -> None:
    with pytest.raises(RuntimeError, match="not connected"):
        await TickPublisher().publish_batch([("XAUUSD", {"price": 1.0})])


@pytest.mark.asyncio
async def test_publish_batch_counts_every_tick_in_one_pipeline(monkeypatch) -> None:
    client = _PubRedis()
    _aio(monkeypatch, client)
    p = TickPublisher()
    await p.connect()
    assert await p.publish_batch([("XAUUSD", {"price": 1.0}), ("EURUSD", {"price": 2.0})]) == 2
    assert p.published_count == 2
    assert len(client.executed) == 1 and len(client.executed[0]) == 4  # 2 symbols x 2 streams


@pytest.mark.asyncio
async def test_publish_batch_empty_is_a_no_op(monkeypatch) -> None:
    client = _PubRedis()
    _aio(monkeypatch, client)
    p = TickPublisher()
    await p.connect()
    assert await p.publish_batch([]) == 0
    assert client.executed == []


@pytest.mark.asyncio
async def test_publish_batch_failure_returns_zero_and_counts_the_error(monkeypatch) -> None:
    client = _PubRedis(pipe_fail=True)
    _aio(monkeypatch, client)
    p = TickPublisher()
    await p.connect()
    assert await p.publish_batch([("XAUUSD", {"price": 1.0})]) == 0
    assert p.error_count == 1


@pytest.mark.asyncio
async def test_ensure_consumer_group_creates_and_tolerates_busygroup(monkeypatch) -> None:
    client = _PubRedis()
    _aio(monkeypatch, client)
    p = TickPublisher()
    await p.connect()
    await p.ensure_consumer_group("XAUUSD")
    assert client.groups == [(StreamConfig().stream_prefix + "XAUUSD", StreamConfig().group_name, "0", True)]

    client.group_error = Exception("BUSYGROUP Consumer Group name already exists")
    await p.ensure_consumer_group("XAUUSD")  # no raise


@pytest.mark.asyncio
async def test_ensure_consumer_group_logs_other_errors(monkeypatch, caplog) -> None:
    client = _PubRedis(group_error=ConnectionError("down"))
    _aio(monkeypatch, client)
    p = TickPublisher()
    await p.connect()
    with caplog.at_level("ERROR"):
        await p.ensure_consumer_group("XAUUSD")
    assert "ensure_consumer_group error" in caplog.text


@pytest.mark.asyncio
async def test_stream_info_returns_the_stream_fields(monkeypatch) -> None:
    client = _PubRedis(info={"length": 5})
    _aio(monkeypatch, client)
    p = TickPublisher()
    await p.connect()
    assert await p.stream_info("XAUUSD") == {"length": 5}


@pytest.mark.asyncio
async def test_stream_info_is_empty_for_a_missing_stream_or_error(monkeypatch) -> None:
    client = _PubRedis(info=None)
    _aio(monkeypatch, client)
    p = TickPublisher()
    await p.connect()
    assert await p.stream_info("XAUUSD") == {}
    client.info_error = ConnectionError("down")
    assert await p.stream_info("XAUUSD") == {}


@pytest.mark.asyncio
async def test_publisher_stats_report_counts(monkeypatch) -> None:
    client = _PubRedis()
    _aio(monkeypatch, client)
    p = TickPublisher()
    await p.connect()
    await p.publish("XAUUSD", {"price": 1.0})
    stats = p.stats()
    assert stats["published_count"] == 1 and stats["error_count"] == 0


# ── TickConsumer.connect ─────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_consumer_connect_creates_a_group_per_stream(monkeypatch) -> None:
    client = _PubRedis()
    _aio(monkeypatch, client)
    c = TickConsumer(config=StreamConfig(), symbols=["XAUUSD", "EURUSD"])
    await c.connect()
    assert [g[0] for g in client.groups] == [
        StreamConfig().stream_prefix + "XAUUSD",
        StreamConfig().stream_prefix + "EURUSD",
    ]
    assert all(g[3] is True for g in client.groups)
    await c.close()
    assert client.closed and c._running is False


@pytest.mark.asyncio
async def test_consumer_connect_requires_the_redis_package(monkeypatch) -> None:
    monkeypatch.setattr(pub, "_REDIS_AVAILABLE", False)
    with pytest.raises(RuntimeError, match="redis"):
        await TickConsumer(config=StreamConfig(), symbols=["XAUUSD"]).connect()


@pytest.mark.asyncio
async def test_consumer_group_errors_other_than_busygroup_are_logged(monkeypatch, caplog) -> None:
    client = _PubRedis(group_error=ConnectionError("down"))
    _aio(monkeypatch, client)
    c = TickConsumer(config=StreamConfig(), symbols=["XAUUSD"])
    with caplog.at_level("ERROR"):
        await c.connect()
    assert "_ensure_group error" in caplog.text


@pytest.mark.asyncio
async def test_consumer_context_manager(monkeypatch) -> None:
    client = _PubRedis()
    _aio(monkeypatch, client)
    async with TickConsumer(config=StreamConfig(), symbols=["XAUUSD"]) as c:
        assert c._redis is client
    assert client.closed


def test_consumer_stop_clears_running_and_register_handler_appends() -> None:
    c = TickConsumer(config=StreamConfig(), symbols=["XAUUSD"])
    c._running = True
    c.stop()
    assert c._running is False

    async def h(symbol, tick, msg_id):  # pragma: no cover
        return None

    c.register_handler(h)
    assert c._handlers == [h]


@pytest.mark.asyncio
async def test_publisher_and_consumer_inject_the_configured_redis_password(monkeypatch) -> None:
    monkeypatch.setenv("REDIS_PASSWORD", "s3cret")
    client = _PubRedis()
    aio = _aio(monkeypatch, client)
    cfg = StreamConfig(redis_url="redis://broker:6379/0")
    await TickPublisher(cfg).connect()
    await TickConsumer(config=cfg, symbols=["XAUUSD"]).connect()
    assert len(aio.urls) == 2
    assert all("s3cret" in url for url in aio.urls), aio.urls
