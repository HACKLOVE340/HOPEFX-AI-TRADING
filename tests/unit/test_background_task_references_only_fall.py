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
now holds its task. The scheduler's docstring example stays until that 924-line module
has tests (it measures 17%). So 4 remain: 3 runtime sites in 2 modules (app x2,
trader_full) and the scheduler docstring. Each waits for its module's tests, since those
modules are below the per-module coverage gate. The baseline is 4.
It may only fall.
When a site is converted, lower ``BASELINE`` in the same commit.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

BASELINE = 4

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
