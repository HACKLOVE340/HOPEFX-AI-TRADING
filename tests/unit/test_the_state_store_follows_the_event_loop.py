# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The order-intent store must be usable from the loop that calls it.

`position_manager` is a process-global singleton and `init_position_manager`
wires its Redis store **during one loop's startup**. A `redis.asyncio` client's
connections belong to the loop that created them, so a store built at startup and
then entered from a different loop used to fail with

    RuntimeError: got Future <Future pending> attached to a different loop

which `TradeExecutor._refuse_if_unresolved_intent` turns into *"Cannot verify
prior order outcomes; replacement order refused"* — fail-closed, and correct for
a genuine journal failure, but this one never heals: every order from that loop is
refused afterwards. The mechanism is not hypothetical; it is in the full-suite log
(`/tmp/full_backend_suite.log`, 2026-10-13) as **11 failures in
`tests/unit/test_crash_recovery.py`**, all in
`TestFilledOrderIsNeverAbandoned`, passing when the file runs alone and failing
when any earlier file has wired the singleton.

The remedy is a factory: the store asks for a client **for the running loop**. The
tests below pin the contract, and the third one pins the *mechanism* as well —
that an injected client with no factory really cannot cross loops — so this file
fails for a real reason if redis-py ever changes that behaviour, rather than
quietly testing nothing.

Measured 2026-10-13: the Redis protocol here is served by `fakeredis`' TcpFakeServer
(`audit-2026-10/redis_protocol_standin.py`), which is an emulated server; the
cross-loop error is a property of the *client's* transports and reproduces against
it exactly as against a real server.
"""

from __future__ import annotations

import asyncio
import socket
import uuid
from typing import Any

import pytest

from execution.redis_state import AsyncRedisStateStore

REDIS_HOST, REDIS_PORT = "127.0.0.1", 6379


def _redis_reachable() -> bool:
    with socket.socket() as probe:
        probe.settimeout(0.25)
        return probe.connect_ex((REDIS_HOST, REDIS_PORT)) == 0


class _FakeAsyncRedis:
    """Enough of the async Redis surface for an order round-trip.

    Records the loop every call was made from, and keeps its data in a dict
    shared across instances — the stand-in for the server, so a second client on
    a second loop can still read what the first wrote.
    """

    def __init__(self, name: str, shared: dict[str, Any]) -> None:
        self.name = name
        self._shared = shared
        self.used_in: list[Any] = []

    def _record(self) -> None:
        self.used_in.append(asyncio.get_running_loop())

    async def set(self, key: str, value: Any, ex: Any = None) -> None:  # noqa: ARG002
        self._record()
        self._shared.setdefault("values", {})[key] = value

    async def sadd(self, key: str, member: Any) -> None:
        self._record()
        self._shared.setdefault("sets", {}).setdefault(key, set()).add(member)

    async def srem(self, key: str, member: Any) -> None:
        self._record()
        self._shared.setdefault("sets", {}).get(key, set()).discard(member)

    async def smembers(self, key: str) -> set[Any]:
        self._record()
        return set(self._shared.setdefault("sets", {}).get(key, set()))

    async def get(self, key: str) -> Any:
        self._record()
        return self._shared.setdefault("values", {}).get(key)

    async def delete(self, *keys: str) -> None:
        self._record()
        for key in keys:
            self._shared.setdefault("values", {}).pop(key, None)


def test_the_store_serves_the_loop_that_calls_it() -> None:
    """Wired once at startup, usable from a later loop — the defect, pinned."""
    shared: dict[str, Any] = {}
    built: list[_FakeAsyncRedis] = []

    def factory() -> _FakeAsyncRedis:
        client = _FakeAsyncRedis(f"client-{len(built)}", shared)
        built.append(client)
        return client

    store = AsyncRedisStateStore(None, client_factory=factory)

    async def write() -> None:
        await store.save_order({"id": "ord-1", "status": "filled"})

    async def read() -> list[dict[str, Any]]:
        return await store.load_orders()

    asyncio.run(write())
    orders = asyncio.run(read())

    assert [order["id"] for order in orders] == ["ord-1"], (
        "the order written in the first loop must be readable from the second"
    )
    assert len(built) == 2, (
        "the store kept the client it was born with; a second loop must get a client of its own"
    )
    assert built[0].used_in and built[1].used_in
    assert built[0].used_in[0] is not built[1].used_in[0], "each client served exactly one loop"

    async def read_twice() -> None:
        await store.load_orders()
        await store.load_orders()

    asyncio.run(read_twice())
    assert len(built) == 3, (
        "the client must be reused within a loop, not rebuilt per call — otherwise every "
        "order opens a new connection"
    )
    assert set(built[2].used_in) == {built[2].used_in[0]}, "the third client served one loop"


def test_an_injected_client_without_a_factory_is_used_unchanged() -> None:
    """The fallback is deliberate: an injected client is never second-guessed."""
    client = _FakeAsyncRedis("injected", {})
    store = AsyncRedisStateStore(client)

    async def write() -> None:
        await store.save_order({"id": "ord-2", "status": "intent"})

    asyncio.run(write())

    assert client.used_in, "the injected client must still be the one used"
    assert store._r is client


@pytest.mark.skipif(
    not _redis_reachable(),
    reason=(
        "no Redis protocol server on 127.0.0.1:6379 — start one, or the emulated stand-in at "
        "audit-2026-10/redis_protocol_standin.py"
    ),
)
def test_a_real_client_crosses_loops_with_the_factory_and_only_with_it() -> None:
    """The mechanism, on real transports: the factory is what makes the second loop work."""
    import redis.asyncio as aioredis

    namespace = f"loopcheck-{uuid.uuid4().hex[:8]}"

    def make_client() -> Any:
        return aioredis.from_url(f"redis://{REDIS_HOST}:{REDIS_PORT}/0", decode_responses=False)

    # (a) With the factory: the app's wiring. Both loops work.
    store = AsyncRedisStateStore(make_client(), namespace=namespace, client_factory=make_client)

    async def write() -> None:
        await store.save_order({"id": "ord-real", "status": "filled"})

    async def read() -> list[dict[str, Any]]:
        return await store.load_orders()

    asyncio.run(write())
    orders = asyncio.run(read())
    assert [order["id"] for order in orders] == ["ord-real"]

    # (b) Without it: an injected client cannot cross loops, which is the condition
    # the factory exists for. Asserted rather than described, so if redis-py ever
    # fixes this at the client level the test says so instead of the docstring.
    #
    # Two messages, one defect: redis-py reports "got Future ... attached to a
    # different loop" when the loop that owns the transport is still open (what the
    # full-suite log shows — pytest-asyncio keeps its loops alive) and "Event loop
    # is closed" once it has been shut down (`asyncio.run` here). Both mean the
    # client is still bound to the loop that opened its connections.
    injected = AsyncRedisStateStore(make_client(), namespace=namespace)

    async def write_in_first_loop() -> None:
        await injected.save_order({"id": "ord-frozen", "status": "filled"})

    asyncio.run(write_in_first_loop())
    with pytest.raises(Exception, match=r"different loop|Event loop is closed"):

        async def read_in_second_loop() -> None:
            await injected.load_orders()

        asyncio.run(read_in_second_loop())
