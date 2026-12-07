"""Experiment tracker: immutability, regression, baseline, approver, hashes."""

from __future__ import annotations

import pytest

from ml.experiment_tracker import (
    DEFAULT_STORE_PATH,
    INSUFFICIENT,
    PASS,
    REGRESSION,
    DatasetRef,
    ExperimentStore,
    Threshold,
    TrackerError,
    compare,
    promotion_eligible,
)

DS = (DatasetRef("xauusd-h1-v3", "a" * 64),)
TH = {"auc": Threshold(True, 0.01), "max_dd": Threshold(False, 0.0)}


def _start(store, author="alice", baseline=None, datasets=DS, **kw):
    return store.start_run(
        author=author,
        git_commit="abc1234",
        entrypoint="scripts/train.py",
        datasets=datasets,
        feature_set_id="fs-1",
        hyperparameters={"lr": 0.1},
        seed=7,
        parent_baseline_run_id=baseline,
        **kw,
    )


def _finish(store, rid, tmp_path, auc=0.60, dd=0.10, name="m.bin", data=b"model"):
    art = tmp_path / name
    art.write_bytes(data)
    return store.finish_run(rid, metrics={"auc": auc, "max_dd": dd}, artifact_paths=[art])


@pytest.fixture
def store(tmp_path):
    return ExperimentStore(tmp_path / "exp" / "runs.jsonl")


@pytest.fixture
def pair(store, tmp_path):
    b = _start(store, "bob")
    base = _finish(store, b, tmp_path, name="base.bin")
    r = _start(store, "alice", baseline=b)
    return base, _finish(store, r, tmp_path)


def test_records_are_append_only_and_run_finishes_once(store, tmp_path):
    rid = _start(store)
    before = store.path.read_bytes()
    _finish(store, rid, tmp_path)
    assert store.path.read_bytes().startswith(before)
    with pytest.raises(TrackerError, match="already finished"):
        _finish(store, rid, tmp_path)
    with pytest.raises(TrackerError, match="already exists"):
        _start(store, run_id=rid)


def test_tampering_with_a_past_line_fails_closed(store, tmp_path):
    rid = _start(store)
    _finish(store, rid, tmp_path)
    store.path.write_text(store.path.read_text().replace('"seed":7', '"seed":8', 1))
    with pytest.raises(TrackerError, match="verification"):
        store.get(rid)


def test_regression_detected(pair, store):
    base, run = pair
    assert compare(run, base, TH).verdict == PASS
    worse = _start(store, "alice", baseline=base.run_id)
    run2 = store.finish_run(worse, metrics={"auc": 0.55, "max_dd": 0.10})
    v = compare(run2, base, TH)
    assert v.verdict == REGRESSION and "auc" in v.reasons[0]
    dd = _start(store, "alice", baseline=base.run_id)
    assert compare(store.finish_run(dd, metrics={"auc": 0.6, "max_dd": 0.2}), base, TH).verdict == REGRESSION


def test_no_baseline_cannot_be_promoted(store, tmp_path):
    rid = _start(store)
    run = _finish(store, rid, tmp_path)
    store.approve(rid, "carol")
    assert compare(run, None, TH).verdict == INSUFFICIENT
    out = promotion_eligible(store.get(rid), store, TH)
    assert not out.eligible and any("no baseline" in r for r in out.reasons)


def test_different_datasets_or_missing_metric_is_insufficient(store, pair, tmp_path):
    base, _ = pair
    other = _start(store, "alice", baseline=base.run_id, datasets=(DatasetRef("xauusd-h1-v4", "b" * 64),))
    run = _finish(store, other, tmp_path, name="o.bin")
    assert compare(run, base, TH).verdict == INSUFFICIENT
    assert compare(run, base, {"sharpe": Threshold()}).verdict == INSUFFICIENT


def test_approver_must_be_distinct_human(pair, store):
    _, run = pair
    for bad in ("alice", " ALICE ", "", "claude-agent", "ci-bot"):
        with pytest.raises(TrackerError):
            store.approve(run.run_id, bad)
    out = promotion_eligible(store.get(run.run_id), store, TH)
    assert not out.eligible and any("approver" in r for r in out.reasons)
    store.approve(run.run_id, "carol")
    out = promotion_eligible(store.get(run.run_id), store, TH)
    assert out.eligible, out.reasons


def test_hash_mismatch_refuses(pair, store, tmp_path):
    _, run = pair
    store.approve(run.run_id, "carol")
    (tmp_path / "m.bin").write_bytes(b"tampered")
    out = promotion_eligible(store.get(run.run_id), store, TH)
    assert not out.eligible and any("hash mismatch" in r for r in out.reasons)
    (tmp_path / "m.bin").unlink()
    out = promotion_eligible(store.get(run.run_id), store, TH)
    assert any("missing" in r for r in out.reasons)


def test_unfinished_run_and_bad_inputs(store):
    rid = _start(store)
    out = promotion_eligible(store.get(rid), store, TH)
    assert not out.eligible and "run is not finished" in out.reasons
    with pytest.raises(TrackerError):
        _start(store, datasets=(DatasetRef("d", "nothex"),))
    with pytest.raises(TrackerError):
        store.start_run(
            author="a", git_commit="zz", entrypoint="e", datasets=DS, feature_set_id="f", hyperparameters={}, seed=1
        )


def test_default_store_path_is_not_saved_models():
    assert "saved_models" not in DEFAULT_STORE_PATH.parts
