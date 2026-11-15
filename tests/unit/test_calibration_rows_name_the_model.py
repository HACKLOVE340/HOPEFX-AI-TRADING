"""A calibration rate has to say which model it is a rate about.

`calibration_observations` stored the agent, the key, the stated confidence and
the outcome. It did not store what the claim was *about*, so one agent's record
pooled the predictions of every model it had ever run and `assess()` reported a
single rate over all of them. Two models with opposite biases cancel into a
number that describes neither.

The contract that governs this (`docs/ai/CAUSAL_ENSEMBLE_CONTRACT.md`) names
`model_version` and `feature_hash` as required fields of a component record. This
is that record, on the calibration row, with absence stored as NULL rather than
as a placeholder — an empty string compares equal to the next empty string and
would pool two unknown models as if they were one.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from ai.core import calibration
from database.models import CalibrationObservation

pytestmark = pytest.mark.unit

MODEL_A = "xgb_horizon5_v3"
MODEL_B = "stacking_ensemble_v2"


@pytest.fixture()
def shared_store(monkeypatch):
    engine = create_engine("sqlite:///:memory:", future=True)
    CalibrationObservation.__table__.create(engine)
    factory = sessionmaker(bind=engine, future=True)

    calibration._HISTORY.clear()
    monkeypatch.setattr(calibration, "_SESSION_FACTORY", factory, raising=False)
    monkeypatch.setattr(calibration, "_STORAGE_STATUS", "configured", raising=False)
    monkeypatch.setattr(calibration, "_STORAGE_ERROR", "", raising=False)
    yield factory
    calibration._HISTORY.clear()
    calibration.configure_storage(None)


def _rows(factory) -> list[CalibrationObservation]:
    with factory() as session:
        return session.query(CalibrationObservation).order_by(CalibrationObservation.id).all()


def test_the_row_records_the_model_and_the_feature_digest(shared_store):
    assert calibration.record("analyst", key="k1", stated=0.7, model_version=MODEL_A, feature_hash="a" * 64)

    (row,) = _rows(shared_store)
    assert row.model_version == MODEL_A
    assert row.feature_hash == "a" * 64


def test_an_absent_identity_is_stored_as_null_not_a_placeholder(shared_store):
    """Blank is not an identity. Storing "" would pool every unknown model."""
    assert calibration.record("analyst", key="k2", stated=0.6)
    assert calibration.record("analyst", key="k3", stated=0.6, model_version="   ", feature_hash="")

    rows = _rows(shared_store)
    assert [row.model_version for row in rows] == [None, None]
    assert [row.feature_hash for row in rows] == [None, None]


def test_the_identity_survives_a_restart(shared_store):
    """The point of the column: a rate restored from the table still knows its model."""
    assert calibration.record("analyst", key="k4", stated=0.8, model_version=MODEL_A)
    calibration._HISTORY.clear()  # the process ends

    calibration._hydrate("analyst")
    restored = calibration._HISTORY["analyst"]["k4"]
    assert restored.model_version == MODEL_A


def test_a_reading_names_the_models_it_covers(shared_store):
    assert calibration.record("analyst", key="k5", stated=0.7, model_version=MODEL_A)
    calibration.resolve("analyst", key="k5", correct=True)

    report = calibration.assess("analyst", stated=0.7)
    assert report.meta["models"] == [MODEL_A]
    assert report.meta["mixed_models"] is False
    assert MODEL_A not in report.note, "an attributable reading should not be told it is mixed"


def test_a_rate_pooled_across_models_says_so(shared_store):
    """Two models' records in one band cancel into a number about neither."""
    for index, model in ((1, MODEL_A), (2, MODEL_B)):
        key = f"p{index}"
        assert calibration.record("analyst", key=key, stated=0.7, model_version=model)
        calibration.resolve("analyst", key=key, correct=index == 1)

    report = calibration.assess("analyst", stated=0.7)
    assert report.meta["models"] == sorted([MODEL_A, MODEL_B])
    assert report.meta["mixed_models"] is True
    assert "pooled across models is not a calibration reading" in report.note


def test_the_stored_identity_is_what_the_report_restores(shared_store):
    """Read from the table rather than from memory, so a restart cannot launder it."""
    for index, model in ((1, MODEL_A), (2, MODEL_B)):
        calibration.record("analyst", key=f"r{index}", stated=0.7, model_version=model)
        calibration.resolve("analyst", key=f"r{index}", correct=True)
    calibration._HISTORY.clear()

    report = calibration.assess("analyst", stated=0.7)
    assert report.meta["models"] == sorted([MODEL_A, MODEL_B])
    assert report.meta["mixed_models"] is True
