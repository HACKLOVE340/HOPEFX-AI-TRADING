"""Second, independent boundary tests for gates that had exactly one test.

* auto-trade score threshold (``AUTOTRADE_MIN_SIGNAL_SCORE``): exactly equal passes,
  one tick under refuses with ``refused:signal_grade_gate``.
* reconciliation tolerance: a difference of exactly the tolerance is ``matched``,
  one cent over is a ``discrepancy`` that names the tolerance.
* drift check exception path (audit mutant M11): when computing drift raises, the
  check must report drift (fail CLOSED), not "no drift".
"""

from __future__ import annotations

import math
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pandas as pd
import pytest

from core import signal_engine as se

pytestmark = pytest.mark.unit


# --- auto-trade score threshold -------------------------------------------------


def _arm(monkeypatch, threshold="0.60"):
    monkeypatch.setenv("ENGINE_AUTOSTART", "true")
    monkeypatch.setenv("AUTOTRADE_MIN_SIGNAL_SCORE", threshold)
    monkeypatch.setattr(se, "_AUTO_TRADE", True)
    monkeypatch.setattr(se, "_check_live_trading_gate", lambda: True)
    risk = AsyncMock(return_value=1)
    execute = AsyncMock()
    monkeypatch.setattr(se, "_assess_risk_and_size", risk)
    monkeypatch.setattr(se, "_place_order_and_notify", execute)
    return risk, execute


async def _run(score, grade="GOOD"):
    return await se._execute_if_approved(
        SimpleNamespace(broker=object(), risk_manager=object()),
        "XAUUSD",
        {
            "direction": "BUY",
            "signal_grade": grade,
            "signal_strength_score": score,
            "prediction_measured": True,
        },
    )


@pytest.mark.asyncio
async def test_score_exactly_equal_to_threshold_executes(monkeypatch):
    risk, execute = _arm(monkeypatch)
    await _run(0.60)
    execute.assert_awaited_once()
    risk.assert_awaited_once()


@pytest.mark.asyncio
async def test_score_one_tick_under_threshold_is_refused_with_reason(monkeypatch):
    risk, execute = _arm(monkeypatch)
    result = await _run(math.nextafter(0.60, 0.0))
    assert result == "refused:signal_grade_gate"
    risk.assert_not_awaited()
    execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_score_one_tick_over_threshold_executes(monkeypatch):
    _, execute = _arm(monkeypatch)
    await _run(math.nextafter(0.60, 1.0))
    execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_threshold_is_read_per_call_so_tightening_it_refuses(monkeypatch):
    risk, execute = _arm(monkeypatch, threshold="0.85")
    result = await _run(0.80)
    assert result == "refused:signal_grade_gate"
    execute.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("grade", ["FAIR", "WEAK", "UNKNOWN"])
async def test_a_high_score_cannot_rescue_a_low_grade(monkeypatch, grade):
    _, execute = _arm(monkeypatch)
    assert await _run(1.0, grade=grade) == "refused:signal_grade_gate"
    execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_score_exactly_one_and_zero_are_inside_the_valid_range(monkeypatch):
    # 1.0 is a valid score (executes); 0.0 is valid but below any sane threshold.
    _, execute = _arm(monkeypatch)
    await _run(1.0, grade="STRONG")
    execute.assert_awaited_once()
    assert await _run(0.0) == "refused:signal_grade_gate"


# --- reconciliation tolerance ------------------------------------------------------


def _service(snapshot_equity: str, snapshot_balance: str):
    from finance.reconciliation import ReconciliationService

    snap = SimpleNamespace(reported_equity=Decimal(snapshot_equity), reported_balance=Decimal(snapshot_balance))

    class _Q:
        def filter(self, *_a, **_k):
            return self

        def first(self):
            return snap

    class _Session:
        def query(self, _m):
            return _Q()

        def add(self, _o):
            pass

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    return ReconciliationService(session_factory=lambda: _Session())


def _reconcile(svc, equity, balance, **tol):
    return svc.reconcile(
        account_id="acc",
        broker_name="paper",
        snapshot_id="s1",
        internal_equity=equity,
        internal_balance=balance,
        **tol,
    )


def test_equity_difference_exactly_at_tolerance_is_matched():
    out = _reconcile(_service("1000.00", "1000.00"), Decimal("1000.01"), Decimal("1000.00"))
    assert out["status"] == "matched"
    assert out["discrepancy_reason"] is None
    assert out["equity_difference"] == "0.01"


def test_equity_difference_one_cent_over_tolerance_is_a_discrepancy():
    out = _reconcile(_service("1000.00", "1000.00"), Decimal("1000.02"), Decimal("1000.00"))
    assert out["status"] == "discrepancy"
    assert "equity_difference=0.02" in out["discrepancy_reason"]
    assert "exceeds tolerance" in out["discrepancy_reason"]
    assert "balance_difference" not in out["discrepancy_reason"]


def test_balance_difference_exactly_at_tolerance_is_matched_and_over_is_not():
    svc = _service("1000.00", "1000.00")
    assert _reconcile(svc, Decimal("1000"), Decimal("999.99"))["status"] == "matched"
    over = _reconcile(svc, Decimal("1000"), Decimal("999.98"))
    assert over["status"] == "discrepancy"
    assert "balance_difference=-0.02" in over["discrepancy_reason"]
    assert "equity_difference" not in over["discrepancy_reason"]


def test_negative_difference_at_tolerance_is_symmetric():
    out = _reconcile(_service("1000.00", "1000.00"), Decimal("999.99"), Decimal("1000.00"))
    assert out["status"] == "matched"


def test_a_custom_zero_tolerance_flags_any_difference():
    svc = _service("1000.00", "1000.00")
    assert (
        _reconcile(svc, Decimal("1000.00"), Decimal("1000.00"), equity_tolerance=0, balance_tolerance=0)["status"]
        == "matched"
    )
    flagged = _reconcile(svc, Decimal("1000.01"), Decimal("1000.00"), equity_tolerance=0, balance_tolerance=0)
    assert flagged["status"] == "discrepancy"


def test_both_figures_over_names_both_in_the_reason():
    out = _reconcile(_service("1000.00", "1000.00"), Decimal("1001"), Decimal("1001"))
    assert out["status"] == "discrepancy"
    assert "equity_difference" in out["discrepancy_reason"]
    assert "balance_difference" in out["discrepancy_reason"]


# --- drift check: the exception path fails CLOSED (audit mutant M11) -------------------


class _ExplodingBuffer:
    def append(self, _row):
        raise RuntimeError("drift buffer exploded")

    def __len__(self):
        return 0


def test_drift_computation_exception_flags_drift_instead_of_clearing_it():
    from ml.inference_engine import InferenceEngine

    names = [f"f{i}" for i in range(5)]
    eng = InferenceEngine()
    eng._train_stats = {n: {"mean": 0.0, "std": 1.0} for n in names}
    eng._drift_buffer = _ExplodingBuffer()
    eng._drift_detected = False  # start from a clean state: only the except path can set it

    result = eng._check_feature_drift(pd.DataFrame({n: [0.0] for n in names}))

    assert result is True, "a drift check that raised must report drift (fail closed)"
    assert eng._drift_detected is True


def test_drift_exception_path_does_not_clear_a_prior_drift_flag():
    from ml.inference_engine import InferenceEngine

    names = ["a", "b", "c"]
    eng = InferenceEngine()
    eng._train_stats = {n: {"mean": 0.0, "std": 1.0} for n in names}
    eng._drift_buffer = _ExplodingBuffer()
    eng._drift_detected = True
    assert eng._check_feature_drift(pd.DataFrame({n: [0.0] for n in names})) is True
    assert eng._drift_detected is True
