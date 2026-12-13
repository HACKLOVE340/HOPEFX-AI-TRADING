"""The learning loop receives real signal-engine decisions (capture path).

Before this, ``StoredDecision`` had no production writer: the resolver,
datasets and promotion desk were fed only by hand-made JSONL.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

UTC = timezone.utc
T0 = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)


def _payload(direction="BUY", prob=0.7, score=0.8, grade="STRONG"):
    return {
        "symbol": "XAUUSD",
        "direction": direction,
        "confidence": 0.66,
        "probability": prob,
        "prediction_measured": True,
        "signal_strength_score": score,
        "signal_grade": grade,
        "entry_price": 2000.0,
    }


@pytest.fixture
def store(tmp_path: Path):
    from ai.learning.decision_capture import DecisionCaptureStore

    return DecisionCaptureStore(tmp_path / "cap.sqlite")


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path, monkeypatch):
    monkeypatch.setenv("LEARNING_CAPTURE_DB", str(tmp_path / "default.sqlite"))
    monkeypatch.setenv("LEARNING_CAPTURE_ENABLED", "true")
    monkeypatch.setenv("LEARNING_CAPTURE_HORIZON_S", "3600")


def _engine(monkeypatch):
    import core.signal_engine as se

    monkeypatch.setattr(se, "_AUTO_TRADE", True)
    monkeypatch.setenv("ENGINE_AUTOSTART", "true")
    monkeypatch.setattr(se, "_check_live_trading_gate", lambda: True)
    return se


class _State:
    broker = object()
    risk_manager = object()


def test_signal_engine_decision_is_captured_with_every_component(monkeypatch):
    se = _engine(monkeypatch)
    placed = []

    async def size(*a, **k):
        return 1.0

    async def place(*a, **k):
        # _place_order_and_notify returns True only for a broker-confirmed, measured fill;
        # a double that returns nothing reads as an unconfirmed order (failed:order_not_confirmed).
        placed.append(a)
        return True

    monkeypatch.setattr(se, "_assess_risk_and_size", size)
    monkeypatch.setattr(se, "_place_order_and_notify", place)
    out = asyncio.run(se._execute_and_capture(_State(), "XAUUSD", _payload(), data={"close": 2001.0}))
    assert out == "executed" and len(placed) == 1

    from ai.learning.decision_capture import get_capture_store

    st = get_capture_store()
    rows = st.decisions("platform")
    assert {r.component_name for r in rows} == {"strategy_brain", "ml_model", "signal_engine"}
    assert len({r.decided_at for r in rows}) == 1
    assert {r.p_up for r in rows if r.component_name == "ml_model"} == {0.7}
    assert st.actions("platform") == {"executed": 1}


def test_an_unconfirmed_fill_is_captured_as_not_executed(monkeypatch):
    se = _engine(monkeypatch)

    async def size(*a, **k):
        return 1.0

    async def place(*a, **k):
        return False

    monkeypatch.setattr(se, "_assess_risk_and_size", size)
    monkeypatch.setattr(se, "_place_order_and_notify", place)
    out = asyncio.run(se._execute_and_capture(_State(), "XAUUSD", _payload(), data={"close": 2001.0}))
    assert out == "failed:order_not_confirmed"
    from ai.learning.decision_capture import get_capture_store

    assert get_capture_store().actions("platform") == {"failed:order_not_confirmed": 1}


def test_refusals_are_captured_too(monkeypatch):
    se = _engine(monkeypatch)
    out = asyncio.run(se._execute_and_capture(_State(), "XAUUSD", _payload(score=0.3, grade="WEAK"), data={}))
    assert out == "refused:signal_grade_gate"
    from ai.learning.decision_capture import get_capture_store

    assert get_capture_store().actions("platform") == {"refused:signal_grade_gate": 1}


def test_capture_failure_cannot_change_trading(monkeypatch):
    se = _engine(monkeypatch)
    placed = []

    async def size(*a, **k):
        return 1.0

    async def place(*a, **k):
        # _place_order_and_notify returns True only for a broker-confirmed, measured fill;
        # a double that returns nothing reads as an unconfirmed order (failed:order_not_confirmed).
        placed.append(a)
        return True

    def boom(*a, **k):
        raise RuntimeError("disk full")

    import ai.learning.decision_capture as dc

    monkeypatch.setattr(se, "_assess_risk_and_size", size)
    monkeypatch.setattr(se, "_place_order_and_notify", place)
    monkeypatch.setattr(dc, "capture_signal_decision", boom)
    assert asyncio.run(se._execute_and_capture(_State(), "XAUUSD", _payload(), data={})) == "executed"
    assert len(placed) == 1
    # and a refusal stays a refusal
    out = asyncio.run(se._execute_and_capture(_State(), "XAUUSD", _payload(grade="FAIR"), data={}))
    assert out == "refused:signal_grade_gate" and len(placed) == 1


def test_no_look_ahead_outcome_only_after_horizon(store):
    from ai.learning.decision_capture import capture_signal_decision, run_resolve_cycle
    from ai.learning.outcomes import OutcomeLedger

    capture_signal_decision(_payload(), "executed", data={"close": 2000.0}, store=store, now=T0)
    # later marks: one inside the horizon, one at its end, one after
    for minutes, px in ((30, 2010.0), (60, 2020.0), (90, 1900.0)):
        capture_signal_decision(
            _payload(), "refused:x", data={"close": px}, store=store, now=T0 + timedelta(minutes=minutes)
        )
    ledger = OutcomeLedger()
    early = run_resolve_cycle(store, tenant_id="platform", ledger=ledger, clock=lambda: T0 + timedelta(minutes=59))
    assert early["resolved_now"] == 0 and early["pending"] > 0
    run_resolve_cycle(store, tenant_id="platform", ledger=ledger, clock=lambda: T0 + timedelta(minutes=61))
    first = [o for o in ledger.labelled("platform") if o.decided_at == T0]
    assert first, "the first decision must resolve after its horizon"
    for o in first:
        assert o.entry_ts > T0 and o.exit_ts <= T0 + timedelta(hours=1)
        assert o.exit_price == 2020.0 and o.label == "up"  # the 1900 mark after the horizon is never read


def test_tenant_isolation(store):
    from ai.learning.decision_capture import capture_signal_decision

    capture_signal_decision(_payload(), "executed", store=store, tenant_id="a", now=T0)
    capture_signal_decision(_payload(), "executed", store=store, tenant_id="b", now=T0)
    assert all(d.tenant_id == "a" for d in store.decisions("a"))
    assert len(store.decisions("a")) == 3 and len(store.decisions("b")) == 3
    with pytest.raises(ValueError):
        store.decisions("")


def test_presence_block_reports_real_counts(store, monkeypatch):
    import ai.learning.decision_capture as dc
    from api.ai_presence_signals import read_learning_loop

    monkeypatch.setattr(dc, "get_capture_store", lambda: store)
    assert read_learning_loop()["status"] == "absent"
    dc.capture_signal_decision(_payload(), "executed", data={"close": 2000.0}, store=store, now=T0)
    dc.capture_signal_decision(
        _payload(), "refused:y", data={"close": 2010.0}, store=store, now=T0 + timedelta(hours=2)
    )
    from ai.learning.outcomes import OutcomeLedger

    dc.run_resolve_cycle(store, tenant_id="platform", ledger=OutcomeLedger(), clock=lambda: T0 + timedelta(hours=3))
    block = read_learning_loop()
    assert block["status"] == "measured"
    v = block["value"]
    assert v["decisions_captured"] == 2
    assert v["actions"] == {"executed": 1, "refused:y": 1}
    assert v["last_cycle_at"] is not None and v["pending"] is not None
    assert block["at"] == v["last_cycle_at"]


def test_admin_job_runs_resolve_and_datasets_only():
    from api.admin_jobs import JOBS, build_argv

    argv = build_argv(JOBS["learning_resolve"], {})
    assert argv[1].endswith("scripts/learning_cycle.py")
    assert argv[2:] == ["--from-capture", "--stages", "resolve,datasets"]
