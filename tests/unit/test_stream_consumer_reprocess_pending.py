"""cache/redis_manager.py: StreamConsumerGroup.reprocess_pending and stream_info.

reprocess_pending is the recovery path for messages a consumer took but never
acknowledged. Its rules are the ones these tests pin:

- a message idle for less than idle_ms is left alone,
- a message delivered more than max_retries times is copied to the dead-letter
  stream with provenance fields, and is acknowledged even if that copy fails
  (otherwise it would sit in the pending list forever),
- a message within the retry budget is claimed by this consumer and decoded,
- an error from Redis is logged and returns what was gathered so far, not a crash.

A scripted client records every call, so the assertions check the exact
Redis commands issued, not just the return value.
"""

from __future__ import annotations

from cache.redis_manager import StreamConsumerGroup


class _ScriptedClient:
    def __init__(self, pending=(), raw=None, claimed=None, fail=()):
        self.pending = list(pending)
        self.raw = raw or {}
        self.claimed = claimed or {}
        self.fail = set(fail)
        self.calls: list[tuple[str, tuple, dict]] = []
        self.dead_writes: list[tuple[str, dict]] = []
        self.acked: list[tuple] = []

    def _maybe_fail(self, name):
        if name in self.fail:
            raise ConnectionError(f"{name} failed")

    def xgroup_create(self, *a, **kw):
        self.calls.append(("xgroup_create", a, kw))

    def xpending_range(self, stream, group, **kw):
        self._maybe_fail("xpending_range")
        return self.pending

    def xrange(self, stream, min, max):
        self._maybe_fail("xrange")
        return self.raw.get(min, [])

    def xadd(self, stream, fields, **kw):
        self._maybe_fail("xadd")
        self.dead_writes.append((stream, fields))
        return b"1-0"

    def xack(self, stream, group, *ids):
        self._maybe_fail("xack")
        self.acked.append(ids)
        return len(ids)

    def xclaim(self, stream, group, consumer, min_idle_time, message_ids):
        self._maybe_fail("xclaim")
        self.calls.append(("xclaim", (consumer,), {"min_idle_time": min_idle_time}))
        return self.claimed.get(message_ids[0], [])

    def xlen(self, stream):
        self._maybe_fail("xlen")
        return 7

    def xinfo_groups(self, stream):
        self._maybe_fail("xinfo_groups")
        return [
            {"name": b"other", "pending": 99},
            {"name": b"workers", "pending": 2, "last-delivered-id": b"5-0"},
        ]


def _entry(msg_id, delivered, idle):
    return {"message_id": msg_id, "times_delivered": delivered, "time_since_delivered": idle}


def _group(client, max_retries=3):
    return StreamConsumerGroup(client, "signals", "workers", "c1", max_retries=max_retries)


def test_a_message_that_is_still_fresh_is_left_alone():
    client = _ScriptedClient(pending=[_entry("1-0", 1, idle=10)])
    assert _group(client).reprocess_pending(idle_ms=60_000) == []
    assert client.acked == []
    assert not any(name == "xclaim" for name, _, _ in client.calls)


def test_an_idle_message_within_the_retry_budget_is_claimed_and_decoded():
    client = _ScriptedClient(
        pending=[_entry(b"2-0", 2, idle=90_000)],
        claimed={"2-0": [(b"2-0", {b"symbol": b"XAU_USD", b"meta": b'{"n": 1}'})]},
    )
    out = _group(client).reprocess_pending(idle_ms=60_000)
    assert out == [("2-0", {"symbol": "XAU_USD", "meta": {"n": 1}})]
    assert ("xclaim", ("c1",), {"min_idle_time": 60_000}) in client.calls
    assert client.dead_writes == []


def test_a_poison_message_is_dead_lettered_with_provenance_and_acked():
    raw = {"3-0": [(b"3-0", {b"symbol": b"EUR_USD"})]}
    client = _ScriptedClient(pending=[_entry("3-0", 4, idle=120_000)], raw=raw)
    out = _group(client, max_retries=3).reprocess_pending(idle_ms=60_000)

    assert out == []
    assert len(client.dead_writes) == 1
    stream, fields = client.dead_writes[0]
    assert stream == "signals:dead"
    assert fields[b"symbol"] == b"EUR_USD"
    assert fields[b"_original_id"] == b"3-0"
    assert fields[b"_delivery_count"] == b"4"
    assert b"_dead_lettered_at" in fields
    assert client.acked == [("3-0",)]
    assert not any(name == "xclaim" for name, _, _ in client.calls)


def test_a_poison_message_is_still_acked_when_the_dead_letter_write_fails():
    raw = {"4-0": [(b"4-0", {b"symbol": b"X"})]}
    client = _ScriptedClient(pending=[_entry("4-0", 9, idle=120_000)], raw=raw, fail={"xadd"})
    out = _group(client).reprocess_pending(idle_ms=60_000)

    assert out == []
    assert client.dead_writes == []
    # The unconditional XACK is what stops the infinite PEL loop.
    assert client.acked == [("4-0",)]


def test_a_poison_message_missing_from_the_stream_is_acked_without_a_dead_letter():
    client = _ScriptedClient(pending=[_entry("5-0", 9, idle=120_000)], raw={})
    _group(client).reprocess_pending(idle_ms=60_000)
    assert client.dead_writes == []
    assert client.acked == [("5-0",)]


def test_bytes_message_ids_are_decoded_before_use():
    client = _ScriptedClient(pending=[_entry(b"6-0", 1, idle=120_000)], claimed={"6-0": [(b"6-0", {b"a": b"1"})]})
    out = _group(client).reprocess_pending(idle_ms=60_000)
    assert out == [("6-0", {"a": 1})]


def test_a_claim_failure_skips_that_message_and_keeps_the_rest():
    client = _ScriptedClient(
        pending=[_entry("7-0", 1, idle=120_000), _entry("8-0", 1, idle=120_000)],
        claimed={"8-0": [("8-0", {"ok": "yes"})]},
    )
    original_xclaim = client.xclaim

    def flaky_xclaim(stream, group, consumer, min_idle_time, message_ids):
        if message_ids[0] == "7-0":
            raise ConnectionError("claim failed")
        return original_xclaim(stream, group, consumer, min_idle_time, message_ids)

    client.xclaim = flaky_xclaim
    assert _group(client).reprocess_pending(idle_ms=60_000) == [("8-0", {"ok": "yes"})]


def test_a_pending_list_error_returns_empty_instead_of_raising():
    client = _ScriptedClient(fail={"xpending_range"})
    assert _group(client).reprocess_pending() == []


def test_stream_info_reports_this_groups_pending_count_and_position():
    info = _group(_ScriptedClient()).stream_info()
    assert info == {
        "stream": "signals",
        "length": 7,
        "group": "workers",
        "pending": 2,
        "last_delivered_id": "5-0",
    }


def test_stream_info_reports_the_error_rather_than_raising():
    info = _group(_ScriptedClient(fail={"xlen"})).stream_info()
    assert info["stream"] == "signals"
    assert "xlen failed" in info["error"]


def test_ack_with_no_ids_is_a_no_op():
    client = _ScriptedClient()
    assert _group(client).ack() == 0
    assert client.acked == []
