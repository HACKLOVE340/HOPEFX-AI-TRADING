"""Probe: wire the process-global PositionManager store the way the app does.

**Not a test of the product — a reproduction of a suite condition.** It exists to
recreate, in one pytest process, what the full suite creates and no single test
file does: a state store built in one event loop and used in another. Until
2026-10-13 the store kept the client the first loop made, so the second loop's
`await store.load_orders()` raised `got Future … attached to a different loop`
(F-58). Run it **before** the crash-recovery file, which is the order the suite
happens to impose:

    pytest audit-2026-10/loop_probe_first.py tests/unit/test_crash_recovery.py -q

Measured: that pair was 7 failed / 13 passed at `2c44b25` (store bound to one
loop) plus a stale order-intent journal, and is 20 passed after both fixes.

It lives here rather than in `tests/` on purpose: it would be collected by the
normal unit run and would wire the process-global singleton for every test that
follows it, changing the thing it is meant to observe. Passing it as an explicit
path collects it without making it part of the default suite.
"""

from __future__ import annotations

import asyncio


class _State:
    broker = None


def test_wire_the_position_manager_store_in_its_own_event_loop():
    from core.startup_factories import init_position_manager
    from execution.position_manager import position_manager as pm

    asyncio.run(init_position_manager(_State()))

    store = getattr(pm, "_redis_store", None)
    assert store is not None, "no state store was wired — the probe proves nothing"

    async def use_it() -> None:
        await store.load_orders()

    asyncio.run(use_it())  # a second loop, on the client the first loop created
