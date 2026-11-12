# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_scan_audit_chain_survives_concurrent_writers.py
===============================================================
``ScanStore.audit()`` read the whole log, took ``seq = len + 1`` and the last
hash, then appended — with no lock. Two processes (two API workers) appending
at once read the same tail, wrote the same ``seq`` and ``prev_hash``, and the
hash chain forked: ``verify_audit_chain()`` then reported the log as tampered
although nobody had touched it.

The repaired contract: N processes append concurrently, the chain verifies,
and the sequence numbers are exactly 1..total with no gap or duplicate.
"""

from __future__ import annotations

import multiprocessing
import os
import time
from pathlib import Path

import pytest

from security.authorized_scan.store import ScanStore

pytestmark = pytest.mark.unit

PROCESSES = 6
PER_PROCESS = 15


def _writer(root: str, index: int, start_at: float) -> None:
    os.environ["APP_ENV"] = "test"
    store = ScanStore(root=Path(root))
    # Real tail reads cost little; widen the window so an unlocked race shows.
    original = store.audit_entries

    def slow_entries():
        entries = original()
        time.sleep(0.002)
        return entries

    store.audit_entries = slow_entries  # type: ignore[method-assign]
    while time.time() < start_at:
        time.sleep(0.001)
    for n in range(PER_PROCESS):
        store.audit(f"worker-{index}", "scan_test_event", {"worker": index, "n": n})


def test_concurrent_processes_keep_one_gapless_verified_chain(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    context = multiprocessing.get_context("spawn")
    start_at = time.time() + 3.0
    procs = [context.Process(target=_writer, args=(str(tmp_path), i, start_at)) for i in range(PROCESSES)]
    for proc in procs:
        proc.start()
    for proc in procs:
        proc.join(timeout=120)
        assert proc.exitcode == 0

    store = ScanStore(root=tmp_path)
    entries = store.audit_entries()
    total = PROCESSES * PER_PROCESS
    assert len(entries) == total
    assert [e["seq"] for e in entries] == list(range(1, total + 1)), "sequence numbers must be gapless and unique"
    ok, reason = store.verify_audit_chain()
    assert ok, reason
