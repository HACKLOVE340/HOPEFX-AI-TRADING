"""Regression coverage for durable AI/risk state added in the remediation."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.mark.unit
@pytest.mark.asyncio
async def test_position_reconciler_clears_unknown_state_from_empty_broker_snapshot():
    from core.position_reconciler import PositionReconciler
    from risk.manager import RiskManager

    rm = RiskManager(initial_balance=100_000.0)
    rm.mark_position_state_unknown("previous broker outage")

    broker = MagicMock()
    broker.get_positions.return_value = []
    db_session = MagicMock()
    db_session.__enter__.return_value.query.return_value.filter_by.return_value.all.return_value = []

    reconciler = PositionReconciler(
        session_factory=lambda: db_session,
        broker=broker,
        risk_manager=rm,
    )
    await reconciler._reconcile_once()

    assert rm.position_state_unknown() == (False, "")


@pytest.mark.unit
@pytest.mark.asyncio
async def test_position_reconciler_keeps_unknown_state_when_broker_snapshot_fails():
    from core.position_reconciler import PositionReconciler
    from risk.manager import RiskManager

    rm = RiskManager(initial_balance=100_000.0)
    broker = MagicMock()
    broker.get_positions.side_effect = RuntimeError("broker unavailable")
    db_session = MagicMock()
    db_session.__enter__.return_value.query.return_value.filter_by.return_value.all.return_value = []

    reconciler = PositionReconciler(
        session_factory=lambda: db_session,
        broker=broker,
        risk_manager=rm,
    )
    await reconciler._reconcile_once()

    unknown, reason = rm.position_state_unknown()
    assert unknown is True
    assert "unavailable" in reason


def test_calibration_observations_are_shared_and_idempotent(tmp_path):
    from ai.core import calibration
    from database.models import Base

    engine = create_engine(f"sqlite:///{tmp_path / 'calibration.db'}")
    Base.metadata.create_all(engine, tables=[Base.metadata.tables["calibration_observations"]])
    factory = sessionmaker(bind=engine)
    calibration.reset_for_testing()
    calibration.configure_storage(factory)
    try:
        assert calibration.record("agent", key="k1", stated=0.8) is True
        assert calibration.record("agent", key="k1", stated=0.8) is False
        calibration.reset_for_testing()
        assert calibration.resolve("agent", key="k1", correct=True) is True
        report = calibration.assess("agent", stated=0.8)
        assert report.resolved == 1
        assert report.meta["storage"]["scope"] == "shared_database"
    finally:
        calibration.configure_storage(None)
        calibration.reset_for_testing()
        engine.dispose()


def test_trading_pause_store_failure_blocks_order():
    """A durable state that cannot be read is a halt.

    The gate used to read through `ConfigStore.get`, which swallows store
    failures — so an outage returned `"0"` and this branch was unreachable. It
    reads `get_with_status` now, and one that raises is one more way of not
    answering. The full matrix (unreadable, paused, absent, and the endpoints
    that set the flag) is in `tests/unit/test_pause_gate_is_fail_closed.py`.
    """
    from fastapi import HTTPException
    from api import trading
    from core.config_store import config_store

    original = config_store.get_with_status
    config_store.get_with_status = lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("redis down"))
    try:
        with pytest.raises(HTTPException) as exc:
            trading._check_trading_paused()
        assert exc.value.status_code == 503
        assert "pause state unavailable" in str(exc.value.detail)
    finally:
        config_store.get_with_status = original
