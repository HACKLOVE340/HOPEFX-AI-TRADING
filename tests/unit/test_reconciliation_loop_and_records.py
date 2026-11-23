# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The reconciliation loop, the intent-journal signal and the discrepancy records.

`finance/reconciliation.py` measured 65% under the coverage gate: the background
loop `run_forever`, the injected order-intent signal and the resolve/get record
paths had no test at all. Writing them found a real defect:

* A broker that answers with no account identity made `run_forever` `continue`
  WITHOUT waiting, so the loop spun at full speed for as long as the broker kept
  answering that way — and with a synchronous broker it never yielded to the
  event loop again, so not even the stop event could end it.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import finance.reconciliation as rec

pytestmark = pytest.mark.unit

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ── the background loop ────────────────────────────────────────────────────


class _Broker:
    def __init__(self, info=None, *, raises=None):
        self._info = info
        self._raises = raises
        self.reads = 0

    async def get_account_info(self):
        self.reads += 1
        await asyncio.sleep(0)
        if self._raises:
            raise self._raises
        return self._info


def _info(**kw):
    base = {"account_id": "ACC-1", "balance": 1000.0, "equity": 1000.0, "margin_used": 0.0, "margin_available": 1000.0}
    base.update(kw)
    return SimpleNamespace(**base)


def _run(broker, risk=None, *, timeout=5.0):
    stop = asyncio.Event()

    async def go():
        stop.set()
        await asyncio.wait_for(
            rec.run_forever(
                interval_seconds=0.01, broker=broker, risk_manager=risk or SimpleNamespace(), stop_event=stop
            ),
            timeout=timeout,
        )

    asyncio.run(go())


@pytest.fixture()
def service(monkeypatch):
    calls = {"snapshots": [], "reconciles": []}

    def snapshot(**kw):
        calls["snapshots"].append(kw)
        return {"snapshot_id": "snap-1"}

    def reconcile(**kw):
        calls["reconciles"].append(kw)
        return dict(calls.get("result", {"status": "matched", "reconciliation_id": "r-1"}))

    monkeypatch.setattr(rec.reconciliation_service, "record_broker_snapshot", snapshot)
    monkeypatch.setattr(rec.reconciliation_service, "reconcile", reconcile)
    return calls


def test_a_broker_with_no_account_identity_does_not_spin_the_loop(service):
    broker = _Broker(_info(account_id=None))
    _run(broker, timeout=3.0)
    assert broker.reads == 1, "one cycle, then the loop waits; it must not re-read in a tight loop"
    assert service["snapshots"] == []


def test_a_clean_cycle_reconciles_against_the_ledger(service, monkeypatch):
    monkeypatch.setattr(
        rec,
        "ledger_account_figures",
        lambda account, service=None: {"equity": Decimal("1000"), "balance": Decimal("1000")},
    )
    _run(_Broker(_info()))
    (call,) = service["reconciles"]
    assert call["account_id"] == "ACC-1" and call["internal_equity"] == Decimal("1000")


def test_a_memory_fallback_match_is_not_reported_as_a_ledger_match(service, monkeypatch, caplog):
    def broken(*_a, **_k):
        raise RuntimeError("ledger down")

    monkeypatch.setattr(rec, "ledger_account_figures", broken)
    risk = SimpleNamespace(account_equity=1000.0, current_balance=1000.0)
    with caplog.at_level("WARNING"):
        _run(_Broker(_info()), risk)
    (call,) = service["reconciles"]
    assert call["internal_equity"] == 1000.0
    assert any("NOT the durable ledger" in r.getMessage() for r in caplog.records)


def test_a_memory_fallback_with_no_figure_is_skipped_not_zero(service, monkeypatch):
    monkeypatch.setattr(rec, "ledger_account_figures", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("x")))
    _run(_Broker(_info()), SimpleNamespace())
    assert service["snapshots"] == [] and service["reconciles"] == []


def test_a_discrepancy_is_logged_as_an_error(service, monkeypatch, caplog):
    monkeypatch.setattr(
        rec, "ledger_account_figures", lambda *_a, **_k: {"equity": Decimal("900"), "balance": Decimal("900")}
    )
    service["result"] = {"status": "discrepancy", "reconciliation_id": "r-2"}
    with caplog.at_level("ERROR"):
        _run(_Broker(_info()))
    assert any("DISCREPANCY" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize(
    "broker",
    [
        _Broker(raises=RuntimeError("venue down")),
        _Broker(None),
        _Broker(_info(balance=None)),
    ],
    ids=["read-fails", "no-info", "no-balance"],
)
def test_an_unmeasured_broker_cycle_is_skipped(service, broker):
    _run(broker)
    assert service["snapshots"] == [] and service["reconciles"] == []


def test_a_failed_snapshot_skips_the_comparison(monkeypatch):
    monkeypatch.setattr(
        rec, "ledger_account_figures", lambda *_a, **_k: {"equity": Decimal("1"), "balance": Decimal("1")}
    )

    def boom(**_kw):
        raise RuntimeError("db down")

    reconciled = []
    monkeypatch.setattr(rec.reconciliation_service, "record_broker_snapshot", boom)
    monkeypatch.setattr(rec.reconciliation_service, "reconcile", lambda **kw: reconciled.append(kw))
    _run(_Broker(_info()))
    assert reconciled == []


def test_no_broker_means_no_cycle(monkeypatch):
    monkeypatch.setitem(
        sys.modules,
        "core.app_state",
        SimpleNamespace(get_app_state=lambda: SimpleNamespace(broker=None, risk_manager=None)),
    )
    stop = asyncio.Event()

    async def go():
        stop.set()
        await asyncio.wait_for(rec.run_forever(interval_seconds=0.01, stop_event=stop), timeout=3)

    asyncio.run(go())


# ── the injected order-intent signal ──────────────────────────────────────


@pytest.fixture()
def no_traces(monkeypatch, tmp_path):
    monkeypatch.setenv("HOPEFX_UNCONFIRMED_FILLS_PATH", str(tmp_path / "none.jsonl"))


def _scan(reader, db):
    db._intent_reader = reader
    return db.find_unresolved_fills(account_id="ACC-1")


def test_a_pending_intent_is_reported_and_a_terminal_one_is_not(no_traces, db):
    report = _scan(
        lambda: [
            {"client_order_id": "o-1", "status": "INTENT", "symbol": "XAUUSD", "side": "buy", "quantity": 1},
            {"id": "o-2", "status": "filled"},
        ],
        db,
    )
    assert report["signals"]["pending_order_intent"] == "measured"
    pending = [u for u in report["unresolved"] if u["signal"] == "pending_order_intent"]
    assert [u["order_ref"] for u in pending] == ["o-1"]


def test_a_failing_intent_reader_is_not_measured_not_clean(no_traces, db):
    def broken():
        raise OSError("journal unreadable")

    report = _scan(broken, db)
    assert report["signals"]["pending_order_intent"].startswith("NOT MEASURED")
    assert report["complete"] is False


def test_no_reader_is_not_measured(no_traces, db):
    report = _scan(None, db)
    assert report["signals"]["pending_order_intent"].startswith("NOT MEASURED")


# ── discrepancy records ────────────────────────────────────────────────────


@pytest.fixture()
def db(tmp_path):
    url = f"sqlite:///{tmp_path / 'rec.db'}"
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=REPO,
        env=dict(os.environ, DATABASE_URL=url),
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0, result.stderr[-800:]
    return rec.ReconciliationService(session_factory=sessionmaker(bind=create_engine(url)))


def _discrepancy(svc):
    snap = svc.record_broker_snapshot(
        account_id="ACC-1",
        broker_name="Paper",
        reported_equity=Decimal("1000"),
        reported_balance=Decimal("1000"),
    )
    return svc.reconcile(
        account_id="ACC-1",
        broker_name="Paper",
        snapshot_id=snap["snapshot_id"],
        internal_equity=Decimal("900"),
        internal_balance=Decimal("900"),
    )


def test_a_discrepancy_is_resolved_with_attribution_and_read_back(db):
    result = _discrepancy(db)
    assert result["status"] == "discrepancy"
    rid = result["reconciliation_id"]
    record = db.get_reconciliation(rid)
    assert record["status"] == "discrepancy" and record["equity_difference"] is not None

    out = db.resolve_discrepancy(reconciliation_id=rid, resolution_note="broker fee", resolved_by="ops@example.test")
    assert out["status"] == "resolved"
    record = db.get_reconciliation(rid)
    assert record["resolved_by"] == "ops@example.test" and record["completed_at"]

    with pytest.raises(rec.ReconciliationError, match="Cannot resolve"):
        db.resolve_discrepancy(reconciliation_id=rid, resolution_note="again", resolved_by="ops@example.test")


def test_an_unknown_reconciliation_is_none_and_cannot_be_resolved(db):
    assert db.get_reconciliation("nope") is None
    with pytest.raises(rec.ReconciliationError, match="not found"):
        db.resolve_discrepancy(reconciliation_id="nope", resolution_note="x", resolved_by="y")


def test_an_unconfirmed_fill_is_reported_with_its_trace_id(db, tmp_path, monkeypatch):
    """The trace id is the only handle a fill with no order reference has."""
    from finance.fill_posting import _record_unconfirmed_fill, read_unconfirmed_fills

    monkeypatch.setenv("HOPEFX_UNCONFIRMED_FILLS_PATH", str(tmp_path / "traces.jsonl"))
    assert _record_unconfirmed_fill(
        order_ref="",
        account_id="ACC-1",
        symbol="XAUUSD",
        side="BUY",
        quantity=1.0,
        price=2000.0,
        reason="ledger down",
    )
    (trace,) = read_unconfirmed_fills("ACC-1")
    report = db.find_unresolved_fills(account_id="ACC-1")
    (entry,) = [u for u in report["unresolved"] if u["signal"] == "unconfirmed_fill_posting"]
    assert entry["trace_id"] == trace["trace_id"]
