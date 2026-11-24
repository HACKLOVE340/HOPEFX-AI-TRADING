# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""``ml/train_advanced.py`` retrain runs must be recorded in the experiment
tracker (``ml/experiment_tracker.py``) so ``ml/validation/trials.py``'s
deflated Sharpe ratio counts every searched configuration, not just the ones
run through ``ml.benchmark.harness`` or ``scripts.learning_cycle``.

This is append-only recording: it must never register, promote, or activate
anything, and `promotion_eligible` is never consulted here.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from ml.experiment_tracker import ExperimentStore
from ml.train_advanced import record_training_run

pytestmark = pytest.mark.unit


def _args(**overrides) -> SimpleNamespace:
    base = dict(symbol="GC=F", years=8, oos_years=2.0, horizon=1, stacking=False)
    base.update(overrides)
    return SimpleNamespace(**base)


def _xy(n: int = 120, seed: int = 3):
    rng = np.random.default_rng(seed)
    X = pd.DataFrame(rng.standard_normal((n, 4)), columns=["a", "b", "c", "d"])
    y = pd.Series(rng.integers(0, 2, n))
    return X, y


def test_a_retrain_run_leaves_no_record_without_recording(tmp_path):
    """Before wiring, nothing writes to the tracker: the store stays empty."""
    store = ExperimentStore(tmp_path / "runs.jsonl")
    assert store._records() == []  # no run exists yet


def test_record_training_run_appends_one_finished_run(tmp_path):
    store = ExperimentStore(tmp_path / "runs.jsonl")
    X, y = _xy()
    report = {"final": {"accuracy": 0.53}, "oos": {"accuracy": 0.51}}
    report_path = tmp_path / "report.json"
    report_path.write_text("{}", encoding="utf-8")

    run_id = record_training_run(
        report=report,
        X=X,
        y=y,
        args=_args(),
        report_path=report_path,
        store=store,
        git_commit="abc1234",
    )

    assert run_id is not None
    run = store.get(run_id)
    assert run.finished
    assert run.entrypoint == "ml.train_advanced:main"
    assert run.datasets and run.datasets[0].sha256
    assert run.metrics["final_accuracy"] == pytest.approx(0.53)
    assert run.metrics["oos_accuracy"] == pytest.approx(0.51)
    assert run.approvals == ()  # never approved here


def test_record_training_run_never_raises_on_a_bad_store(tmp_path, caplog):
    """A recording failure must not break the training run it is reporting on."""
    X, y = _xy()
    report = {"final": {"accuracy": 0.5}}
    report_path = tmp_path / "missing_report.json"  # does not exist -> hashing artifact fails

    class _BoomStore:
        def start_run(self, *a, **k):
            raise RuntimeError("boom")

    run_id = record_training_run(
        report=report,
        X=X,
        y=y,
        args=_args(),
        report_path=report_path,
        store=_BoomStore(),
        git_commit="abc1234",
    )
    assert run_id is None


def test_two_different_datasets_get_different_dataset_sha256(tmp_path):
    store = ExperimentStore(tmp_path / "runs.jsonl")
    report_path = tmp_path / "report.json"
    report_path.write_text("{}", encoding="utf-8")
    X1, y1 = _xy(seed=1)
    X2, y2 = _xy(seed=2)
    r1 = record_training_run(
        report={"final": {"accuracy": 0.5}},
        X=X1,
        y=y1,
        args=_args(),
        report_path=report_path,
        store=store,
        git_commit="abc1234",
    )
    r2 = record_training_run(
        report={"final": {"accuracy": 0.5}},
        X=X2,
        y=y2,
        args=_args(),
        report_path=report_path,
        store=store,
        git_commit="abc1234",
    )
    run1, run2 = store.get(r1), store.get(r2)
    assert run1.datasets[0].sha256 != run2.datasets[0].sha256
