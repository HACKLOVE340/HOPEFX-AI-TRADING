"""The calibration record has to outlive the process, and the table needs a bound.

Two halves, both of which were "installed" and neither of which worked:

* `configure_storage()` existed and nothing called it. `_SESSION_FACTORY` stayed
  `None`, `app_state.db_session_factory` was never assigned by anybody either, so
  every deployment kept stated confidences and their outcomes in process memory.
  A restart erased the record, and `/self/calibration` reported "not checked yet"
  forever — which reads exactly like an agent that has made no predictions.
* `MAX_HISTORY` bounded the in-memory copy per agent. Nothing bounded
  `calibration_observations`: `record()` inserted one row per prediction for the
  life of the deployment.

These tests use a real SQLite database, so the retention bound is measured
against rows rather than against a mock's memory of what it was asked to do.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from ai.core import calibration
from database.models import Base, CalibrationObservation

pytestmark = pytest.mark.unit


@pytest.fixture()
def shared_store(monkeypatch):
    """A real, empty `calibration_observations` table wired as the shared store."""
    engine = create_engine("sqlite:///:memory:", future=True)
    CalibrationObservation.__table__.create(engine)
    factory = sessionmaker(bind=engine, future=True)

    calibration._HISTORY.clear()
    monkeypatch.setattr(calibration, "_SESSION_FACTORY", factory, raising=False)
    monkeypatch.setattr(calibration, "_STORAGE_STATUS", "configured", raising=False)
    monkeypatch.setattr(calibration, "_STORAGE_ERROR", "", raising=False)
    return factory


@pytest.fixture(autouse=True)
def _isolate():
    history = calibration._HISTORY
    calibration._HISTORY.clear()
    yield
    calibration._HISTORY.clear()
    calibration.configure_storage(None)
    calibration._HISTORY = history


def _count(factory) -> int:
    with factory() as session:
        return session.query(CalibrationObservation).count()


def test_a_configured_store_is_not_a_verified_one():
    calibration.configure_storage(None)
    local = calibration.storage_status()
    assert local["scope"] == "process_local"
    assert local["verified"] is False

    calibration.configure_storage(lambda: None)
    configured = calibration.storage_status()
    # A factory installed at boot says nothing about whether a write ever landed.
    assert configured["scope"] == "shared_database"
    assert configured["verified"] is False
    assert configured["retention"]["per_agent_cap"] == calibration.MAX_PERSISTED_PER_AGENT


def test_a_successful_write_is_what_makes_the_scope_verified(shared_store):
    assert calibration.record("analyst", key="k1", stated=0.7) is True
    status = calibration.storage_status()
    assert status["status"] == "available"
    assert status["verified"] is True
    assert status["scope"] == "shared_database"
    assert _count(shared_store) == 1


def test_the_record_survives_the_process(shared_store):
    """A restart is a cleared `_HISTORY` over the same database."""
    assert calibration.record("analyst", key="k1", stated=0.8) is True
    calibration._HISTORY.clear()

    # Rehydration is what a restarted process does on its next read.
    calibration._hydrate("analyst")
    assert "k1" in calibration._HISTORY["analyst"]


def test_the_table_is_bounded_per_agent(shared_store, monkeypatch):
    monkeypatch.setattr(calibration, "MAX_PERSISTED_PER_AGENT", 5)
    for i in range(12):
        assert calibration.record("analyst", key=f"k{i}", stated=0.6) is True
    calibration.record("other", key="k0", stated=0.6)

    assert _count(shared_store) == 6, f"expected 5 newest for 'analyst' + 1 for 'other', got {_count(shared_store)}"
    with shared_store() as session:
        keys = [row.prediction_key for row in session.query(CalibrationObservation).filter_by(agent="analyst").all()]
    assert sorted(keys) == ["k10", "k11", "k7", "k8", "k9"], "retention must keep the newest rows"


def test_prune_is_explicit_and_only_touches_its_agent(shared_store):
    for i in range(4):
        calibration.record("analyst", key=f"a{i}", stated=0.5)
        calibration.record("other", key=f"o{i}", stated=0.5)

    assert calibration.prune("analyst", keep=2) == 2
    assert _count(shared_store) == 6, "pruning one agent must not touch another's rows"

    with shared_store() as session:
        keys = sorted(row.prediction_key for row in session.query(CalibrationObservation).filter_by(agent="analyst"))
    assert keys == ["a2", "a3"]


def test_prune_without_a_store_is_zero_not_an_error():
    calibration.configure_storage(None)
    assert calibration.prune("analyst", keep=1) == 0


def test_a_negative_cap_is_refused(shared_store):
    calibration.record("analyst", key="a0", stated=0.5)
    with shared_store() as session:
        with pytest.raises(ValueError):
            calibration._prune("analyst", session=session, model=CalibrationObservation, keep=-1)


def test_boot_wiring_installs_the_application_session_factory(monkeypatch):
    """The half that was missing: something has to call it."""
    calibration.configure_storage(None)
    sentinel = object()
    monkeypatch.setattr("database.connection.SessionLocal", sentinel, raising=False)

    assert calibration.configure_from_database() is True
    assert calibration._SESSION_FACTORY is sentinel
    assert calibration.storage_status()["scope"] == "shared_database"


def test_a_database_import_failure_does_not_claim_shared_storage(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def _no_database(name, *args, **kwargs):
        if name == "database.connection":
            raise ImportError("no database in this build")
        return real_import(name, *args, **kwargs)

    calibration.configure_storage(None)
    monkeypatch.setattr(builtins, "__import__", _no_database)
    assert calibration.configure_from_database() is False
    status = calibration.storage_status()
    assert status["scope"] == "process_local"
    assert status["verified"] is False
    assert "database import failed" in status["error"]
