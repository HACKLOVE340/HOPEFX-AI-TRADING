"""F-19: the reconciler must compare presence and quantity against the broker
even when no live price is available, and must flag broker-open positions that
have no open DB row. Uses in-memory SQLite and a fake broker."""

import asyncio
import logging
import types

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import database.models as m
from core.position_reconciler import PositionReconciler


@pytest.fixture()
def sf():
    eng = create_engine("sqlite://")
    m.Base.metadata.create_all(eng)
    return sessionmaker(bind=eng)


class _Broker:
    def __init__(self, positions):
        self.positions = positions

    async def get_positions(self):
        return self.positions


def _db_row(symbol="XAUUSD", qty=0.5):
    return m.Position(
        symbol=symbol, side="buy", quantity=qty, size=qty, entry_price=3300.0, status="open", broker="paper"
    )


def _broker_pos(symbol="XAUUSD", qty=0.5):
    return types.SimpleNamespace(symbol=symbol, quantity=qty, side="buy", entry_price=3300.0)


def _run(sf, broker_positions, db_rows, price=None, cycles=1):
    with sf() as s:
        s.query(m.Position).delete()
        s.commit()
        for r in db_rows:
            s.add(r)
        s.commit()
    rec = PositionReconciler(session_factory=sf, broker=_Broker(broker_positions), interval_seconds=30)

    async def _price(_symbol):
        return price

    rec._get_price = _price
    for _ in range(cycles):
        asyncio.run(rec._reconcile_once())
    return rec


def test_broker_open_position_without_db_row_is_flagged(sf, caplog):
    caplog.set_level(logging.WARNING, logger="core.position_reconciler")
    rec = _run(sf, [_broker_pos()], [])
    assert rec._mismatches == 1
    assert any("no open DB position" in r.getMessage() for r in caplog.records)


def test_broker_orphan_escalates_after_threshold(sf, caplog):
    caplog.set_level(logging.WARNING, logger="core.position_reconciler")
    rec = _run(sf, [_broker_pos()], [], cycles=3)
    assert rec._mismatches == 3
    assert any(r.levelno == logging.ERROR and "RECONCILE_GAP" in r.getMessage() for r in caplog.records)


def test_db_open_but_broker_flat_is_flagged_without_a_price(sf):
    rec = _run(sf, [], [_db_row()], price=None)
    assert rec._mismatches == 1


def test_agreement_without_a_price_is_clean(sf):
    rec = _run(sf, [_broker_pos()], [_db_row()], price=None)
    assert rec._mismatches == 0


def test_db_open_but_broker_flat_is_flagged_with_a_price(sf):
    rec = _run(sf, [], [_db_row()], price=3310.0)
    assert rec._mismatches == 1


def test_orphan_check_runs_even_when_db_has_no_open_rows(sf):
    rec = _run(sf, [_broker_pos("EURUSD", 1.0)], [])
    assert rec._mismatches == 1
