"""Ratchet: fire-and-forget tasks must be held by a strong reference.

asyncio keeps only weak references to tasks. The pattern

    _t = loop.create_task(coro)
    _t.add_done_callback(lambda _: None)

does not hold the task: the lambda references nothing, so a task that waits on
a future nobody else holds can be garbage-collected while it runs. Python's own
documentation says to keep a reference. The fix is to add the task to a module
set and discard it on completion (see ``charting/websocket_server.py:_spawn``).

Measured on 2026-10-26: 47 source sites used the unsafe form. 36 were converted to a
module-level ``_HELD_TASKS`` set (27 modules). Converted since, one module at a time:
``data/market_ingest.py`` (1 site; its tests in tests/unit/test_market_ingest_loops.py) and
``connect_to_life.py`` (1 site; tests/unit/test_connect_to_life_supervisor.py);
``execution/async_engine.py`` (1 site, held in the engine's ``self._tasks``; tests in
tests/unit/test_async_engine_delayed_fill.py); ``brain/brain.py`` (2 sites, held in the module-level ``_HELD_TASKS``; tests in
tests/unit/test_brain_control_loop.py and tests/unit/test_brain_decisions_and_regimes.py);
``core/acceleration/__init__.py`` (1 site, held in ``_HELD_TASKS``; tests in
tests/unit/test_core_acceleration_engines.py). The streamer's module-docstring example
now holds its task. Closed 2026-11-07 (inherited-debt closure before the overhaul
audit): the last 11 sites — app x2 (sharpe circuit breaker, nuclear chart engine),
trader_full telegram send, global_fortress 24/7 monitor, self_healer runtime spawn,
and the six docstring examples in core/outbox, data/scheduler, security/self_healer
and security/global_fortress (module + start_brain), which taught the unsafe pattern
to every reader — all hold the task in a module ``_HELD_TASKS`` set with
``add_done_callback(_HELD_TASKS.discard)``. The baseline is 0: every
``create_task`` without a strong reference is a defect on sight, not a backlog.
It may only fall.
When a site is converted, lower ``BASELINE`` in the same commit.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

BASELINE = 0

_UNSAFE = re.compile(r"add_done_callback\(lambda _: None\)")
_SKIP_DIRS = {".claude", "node_modules", "tests", ".git", "frontend", "build", "dist", "venv", ".venv"}


def _unsafe_sites() -> list[str]:
    hits: list[str] = []
    for path in ROOT.rglob("*.py"):
        rel = path.relative_to(ROOT)
        if any(part in _SKIP_DIRS for part in rel.parts):
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if _UNSAFE.search(line):
                hits.append(f"{rel}:{lineno}")
    return hits


def test_unreferenced_background_tasks_do_not_grow():
    sites = _unsafe_sites()
    assert len(sites) <= BASELINE, (
        f"{len(sites)} tasks are fire-and-forget without a strong reference "
        f"(baseline {BASELINE}). Hold the task in a module set, as _spawn does. "
        f"New sites: {sites[:10]}"
    )


def test_the_baseline_is_not_stale():
    # If sites were converted, the baseline must come down with them, or the
    # ratchet stops measuring anything.
    assert len(_unsafe_sites()) == BASELINE, "the count of unsafe sites changed; lower BASELINE to the new count"
