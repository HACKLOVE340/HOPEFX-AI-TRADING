# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_scan_approval_consume_is_atomic.py
==================================================
``approvals.consume()`` read the approval, checked it was usable, then wrote
the whole approval list back. Two consumers racing on one approval both saw
``approved`` and both succeeded, so a single-use two-person approval could
authorise two scan runs. The database path rewrote the full table with no
``WHERE state='approved'`` and no row lock; the JSON path had no lock at all.

The repaired contract, for BOTH backends: N concurrent consumers of one
approval -> exactly one succeeds, the record names that winner's actor and
run id, and exactly one ``scan_approval_consumed`` audit event exists.

The database test runs on SQLite (no PostgreSQL is available in this
sandbox); the transition is a single conditional UPDATE checked by rowcount,
which is atomic on both engines.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from security.authorized_scan import approvals
from security.authorized_scan.store import ScanStore

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
N = 8


def _slow(monkeypatch, cls, name):
    """Widen the read-check-write window so a race, if possible, happens."""
    original = getattr(cls, name)

    def slowed(self, *args, **kwargs):
        result = original(self, *args, **kwargs)
        time.sleep(0.05)
        return result

    monkeypatch.setattr(cls, name, slowed)


def _race(store: ScanStore, approval_id: str) -> tuple[list[str], list[str]]:
    barrier = threading.Barrier(N)
    winners: list[str] = []
    losers: list[str] = []
    lock = threading.Lock()

    def consumer(index: int) -> None:
        barrier.wait()
        try:
            approvals.consume(store, approval_id, f"actor-{index}", f"run-{index}")
        except approvals.ApprovalError as exc:
            with lock:
                losers.append(str(exc))
        else:
            with lock:
                winners.append(f"run-{index}")

    threads = [threading.Thread(target=consumer, args=(i,)) for i in range(N)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    return winners, losers


def _assert_single_use(store: ScanStore, approval_id: str, winners: list[str], losers: list[str]) -> None:
    assert len(winners) == 1, f"exactly one consumer may win a single-use approval, got {winners}"
    assert len(losers) == N - 1, losers
    record = approvals.get_approval(store, approval_id)
    assert record is not None and record["state"] == "consumed"
    assert record["run_id"] == winners[0]
    assert record["used_by"] == winners[0].replace("run-", "actor-")
    consumed_events = [e for e in store.audit_entries() if e.get("action") == "scan_approval_consumed"]
    assert len(consumed_events) == 1, consumed_events
    assert consumed_events[0]["detail"] == {"id": approval_id, "run_id": winners[0]}


def test_json_backend_concurrent_consumers_exactly_one_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    store = ScanStore(root=tmp_path)
    request = approvals.request_approval(store, host="staging.example.com", checks=["tls"], requester="alice")
    approvals.approve(store, request["id"], "bob")
    _slow(monkeypatch, ScanStore, "_read_list")

    winners, losers = _race(store, request["id"])
    _assert_single_use(store, request["id"], winners, losers)


def _db_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import sqlalchemy as sa
    from alembic import command
    from alembic.config import Config
    from sqlalchemy.orm import sessionmaker

    monkeypatch.setenv("APP_ENV", "test")
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'approvals.db'}", connect_args={"timeout": 30})
    monkeypatch.setenv("DATABASE_URL", str(engine.url))
    config = Config(str(REPO / "alembic.ini"))
    config.set_main_option("script_location", str(REPO / "alembic"))
    config.set_main_option("sqlalchemy.url", str(engine.url).replace("%", "%%"))
    command.upgrade(config, "head")
    return ScanStore(root=tmp_path / "json-state", session_factory=sessionmaker(bind=engine)), engine


def test_database_backend_concurrent_consumers_exactly_one_wins(tmp_path, monkeypatch):
    from security.authorized_scan.approval_db import ApprovalDatabase

    store, engine = _db_store(tmp_path, monkeypatch)
    try:
        request = approvals.request_approval(store, host="staging.example.com", checks=["tls"], requester="alice")
        approvals.approve(store, request["id"], "bob")
        _slow(monkeypatch, ApprovalDatabase, "approvals")

        winners, losers = _race(store, request["id"])
        _assert_single_use(store, request["id"], winners, losers)
    finally:
        engine.dispose()
