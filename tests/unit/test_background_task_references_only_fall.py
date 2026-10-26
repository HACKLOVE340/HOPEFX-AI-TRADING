"""Ratchet: fire-and-forget tasks must be held by a strong reference.

asyncio keeps only weak references to tasks. The pattern

    _t = loop.create_task(coro)
    _t.add_done_callback(lambda _: None)

does not hold the task: the lambda references nothing, so a task that waits on
a future nobody else holds can be garbage-collected while it runs. Python's own
documentation says to keep a reference. The fix is to add the task to a module
set and discard it on completion (see ``charting/websocket_server.py:_spawn``).

Measured on 2026-10-26: 47 source sites still use the unsafe form. Fixing them is open
work (see docs/ai/COVERAGE_ANALYSIS_2026-10-25.md, Follow-up 6). This ratchet
keeps the count from growing while that work is scheduled. It may only fall.
When a site is converted, lower ``BASELINE`` in the same commit.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

BASELINE = 47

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
