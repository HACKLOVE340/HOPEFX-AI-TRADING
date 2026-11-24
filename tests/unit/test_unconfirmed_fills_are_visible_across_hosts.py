# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""An unconfirmed fill is visible to reconciliation on any host, not only the one that traced it.

The trace of a fill the venue executed and the ledger refused was a JSONL file on
the local disk of the process that saw the failure. Reconciliation running in
another pod, or after the pod was replaced (k8s `emptyDir`), read its own empty
file and reported nothing unresolved.

The trace now ALSO goes to the `unconfirmed_fill_traces` table, best effort and
in its own session (the fill's transaction has just rolled back). The JSONL is
still written first and is still the one trace that survives a database that
cannot be written at all. Readers that are given a session factory read both
sources and de-duplicate by trace id; a resolution written to either clears it.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

pytestmark = pytest.mark.unit

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture()
def sf(tmp_path, monkeypatch):
    monkeypatch.setenv("HOPEFX_UNCONFIRMED_FILLS_PATH", str(tmp_path / "host-a.jsonl"))
    url = f"sqlite:///{tmp_path / 'traces.db'}"
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=REPO,
        env=dict(os.environ, DATABASE_URL=url),
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0, result.stderr[-800:]
    return sessionmaker(bind=create_engine(url))


def _trace(sf, order_ref="ord-1"):
    from finance.fill_posting import _record_unconfirmed_fill

    assert _record_unconfirmed_fill(
        order_ref=order_ref,
        account_id="ACC-1",
        symbol="XAUUSD",
        side="BUY",
        quantity=1.0,
        price=2000.0,
        reason="ledger down",
        session_factory=sf,
    )


def test_a_trace_written_on_one_host_is_read_on_another(sf, tmp_path, monkeypatch):
    from finance.fill_posting import read_unconfirmed_fills

    _trace(sf)
    (local,) = read_unconfirmed_fills("ACC-1", session_factory=sf)
    # Another host: its own (empty) trace file, the same database.
    monkeypatch.setenv("HOPEFX_UNCONFIRMED_FILLS_PATH", str(tmp_path / "host-b.jsonl"))
    assert read_unconfirmed_fills("ACC-1") == [], "without the database a host sees only its own file"
    (remote,) = read_unconfirmed_fills("ACC-1", session_factory=sf)
    assert remote["trace_id"] == local["trace_id"] and remote["order_ref"] == "ord-1"


def test_both_sources_are_one_list_and_a_resolution_on_either_clears_it(sf, tmp_path, monkeypatch):
    from finance.fill_posting import read_unconfirmed_fills, resolve_unconfirmed_fill

    _trace(sf, "ord-1")
    _trace(sf, "ord-2")
    assert sorted(t["order_ref"] for t in read_unconfirmed_fills("ACC-1", session_factory=sf)) == ["ord-1", "ord-2"]
    # Resolved from another host: its file has no line for these traces.
    monkeypatch.setenv("HOPEFX_UNCONFIRMED_FILLS_PATH", str(tmp_path / "host-b.jsonl"))
    assert resolve_unconfirmed_fill(
        order_ref="ord-1", account_id="ACC-1", resolved_by="ops", source="statement", session_factory=sf
    )
    monkeypatch.setenv("HOPEFX_UNCONFIRMED_FILLS_PATH", str(tmp_path / "host-a.jsonl"))
    assert [t["order_ref"] for t in read_unconfirmed_fills("ACC-1", session_factory=sf)] == ["ord-2"]


def test_a_database_that_cannot_be_written_still_leaves_the_file_trace(tmp_path):
    from finance.fill_posting import _record_unconfirmed_fill, read_unconfirmed_fills

    def broken():
        raise RuntimeError("database down")

    assert _record_unconfirmed_fill(
        order_ref="ord-9",
        account_id="ACC-1",
        symbol="XAUUSD",
        side="BUY",
        quantity=1.0,
        price=2000.0,
        reason="ledger down",
        session_factory=broken,
    ), "the file trace is the one that must survive; the database copy is best effort"
    assert [t["order_ref"] for t in read_unconfirmed_fills("ACC-1")] == ["ord-9"]


def test_a_failed_fill_post_writes_the_database_trace(sf, monkeypatch):
    """End to end: the writer's own failure path reaches the table."""
    from finance.fill_posting import read_unconfirmed_fills, record_fill_in_one_transaction

    state, _ = record_fill_in_one_transaction(
        order_ref="never-opened",
        account_id="ACC-1",
        symbol="XAUUSD",
        side="SELL",
        quantity=1.0,
        price=2000.0,
        realized_pnl=1.0,
        entry_type="trade_close",
        entry_price=1999.0,
        session_factory=sf,
    )
    assert state == "unconfirmed"
    monkeypatch.setenv("HOPEFX_UNCONFIRMED_FILLS_PATH", "/nonexistent-dir-for-host-b/none.jsonl")
    assert [t["order_ref"] for t in read_unconfirmed_fills("ACC-1", session_factory=sf)] == ["never-opened"]
