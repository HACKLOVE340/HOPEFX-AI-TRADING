"""DSR over the trials the experiment tracker actually recorded.

The number of trials is what deflates a Sharpe ratio, and a hand-typed N is how
the deflation gets quietly undone. These tests pin that N comes from the ledger.
"""

from __future__ import annotations

import random
from pathlib import Path

from ml.experiment_tracker import DatasetRef, ExperimentStore
from ml.validation.selection_bias import Unmeasured, moments
from ml.validation.trials import trial_deflated_sharpe

SHA = "a" * 64


def _store(tmp_path: Path) -> ExperimentStore:
    return ExperimentStore(tmp_path / "exp.jsonl")


def _run(store: ExperimentStore, entrypoint: str, seed: int, mu: float) -> str:
    rng = random.Random(seed)
    r = [rng.gauss(mu, 0.01) for _ in range(500)]
    m = moments(r)
    rid = store.start_run(
        author="alice",
        git_commit="abcdef1",
        entrypoint=entrypoint,
        datasets=[DatasetRef("xau_d1", SHA)],
        feature_set_id="fs1",
        hyperparameters={"seed": seed},
        seed=seed,
    )
    store.finish_run(
        rid,
        metrics={"sharpe": m.mean / m.std, "n_obs": m.n, "skew": m.skew, "kurtosis": m.kurtosis},
    )
    return rid


def test_n_trials_is_every_finished_run_of_the_entrypoint(tmp_path: Path) -> None:
    store = _store(tmp_path)
    ids = [_run(store, "train_a", s, 0.0) for s in range(12)]
    _run(store, "train_other", 99, 0.01)  # a different experiment is not a trial
    out = trial_deflated_sharpe(store, entrypoint="train_a")
    assert out.n_trials == 12
    assert out.best_run_id in ids
    assert out.dsr < 0.95


def test_more_recorded_trials_deflate_more(tmp_path: Path) -> None:
    few, many = _store(tmp_path / "f"), _store(tmp_path / "m")
    for s in range(3):
        _run(few, "e", s, 0.0)
    for s in range(30):
        _run(many, "e", s, 0.0)
    # identical best candidate in both ledgers
    best_few = _run(few, "e", 1000, 0.0012)
    best_many = _run(many, "e", 1000, 0.0012)
    a = trial_deflated_sharpe(few, entrypoint="e")
    b = trial_deflated_sharpe(many, entrypoint="e")
    assert a.best_run_id == best_few and b.best_run_id == best_many
    assert b.dsr < a.dsr


def test_one_trial_or_missing_moments_is_unmeasured(tmp_path: Path) -> None:
    store = _store(tmp_path)
    _run(store, "solo", 1, 0.001)
    assert isinstance(trial_deflated_sharpe(store, entrypoint="solo"), Unmeasured)
    rid = store.start_run(
        author="a",
        git_commit="abcdef1",
        entrypoint="solo",
        datasets=[DatasetRef("d", SHA)],
        feature_set_id="f",
        hyperparameters={},
        seed=0,
    )
    store.finish_run(rid, metrics={"sharpe": 9.0})  # no n_obs/skew/kurtosis
    out = trial_deflated_sharpe(store, entrypoint="solo")
    assert isinstance(out, Unmeasured)
    assert "n_obs" in out.reason
