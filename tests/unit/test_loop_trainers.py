"""WP-5: CPU trainers — leakage, purging, the loop protocol, and an RL that learns."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest


def _frame(n=700, seed=0):
    rng = np.random.default_rng(seed)
    close = 1500 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    idx = pd.date_range("2020-01-01", periods=n, freq="B", tz="UTC")
    o = np.r_[close[0], close[:-1]]
    return pd.DataFrame(
        {
            "open": o,
            "high": np.maximum(o, close) * 1.002,
            "low": np.minimum(o, close) * 0.998,
            "close": close,
            "volume": 1.0,
        },
        index=idx,
    )


@pytest.mark.unit
def test_features_do_not_see_the_future():
    from ml.trainers.direction import build_features

    f = _frame()
    base = build_features(f)
    g = f.copy()
    g.iloc[400:, :4] *= 3.0  # rewrite the future
    after = build_features(g)
    pd.testing.assert_frame_equal(base.iloc[:400], after.iloc[:400])


@pytest.mark.unit
def test_walk_forward_purges_label_overlap():
    from ml.trainers.direction import purged_walk_forward

    for train, test in purged_walk_forward(900, horizon=5, n_folds=4, min_train=400, embargo=3):
        assert train.max() + 5 + 3 <= test.min()  # label window (t, t+h] + embargo ends before test


@pytest.mark.unit
def test_walk_forward_reports_skill_against_the_base_rate():
    from ml.trainers.direction import DirectionDataset, DirectionTrainer

    ds = DirectionDataset.from_frame(_frame(), horizon=1)
    m = DirectionTrainer("logistic", min_train=300, n_folds=3).walk_forward(ds)
    for k in ("oos_accuracy", "oos_majority_baseline_accuracy", "oos_auc_ci_low", "oos_start", "dataset_sha256"):
        assert k in m
    # Random-walk data: honest metrics must not show skill.
    from ml.oos_skill import skill_over_base_rate_check

    assert skill_over_base_rate_check(m)[0] is False


@pytest.mark.unit
def test_hardware_is_optional():
    from ml.trainers import detect

    assert detect().device in ("cpu", "cuda")


@pytest.mark.unit
def test_a_broken_torch_install_falls_back_to_cpu(monkeypatch):
    """Measured on the 3.12 venv: a truncated torch raised OSError on import."""
    import importlib

    from ml.trainers import hardware

    real = importlib.import_module

    def fake(name, *a, **k):
        if name == "torch":
            raise OSError("libtorch_global_deps.so: cannot open shared object file")
        return real(name, *a, **k)

    monkeypatch.setattr(hardware.importlib, "import_module", fake)
    assert hardware.detect().device == "cpu"


def _loop_dataset(consumer, target):
    from ml.loop.datasets import Row, purged_split

    rng = np.random.default_rng(1)
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    rows = []
    for i in range(200):
        x = float(rng.normal())
        rows.append(
            Row(
                f"r{i}",
                t0 + timedelta(hours=i),
                t0 + timedelta(hours=i + 1),
                {"x": x, "n": float(rng.normal())},
                target(x),
            )
        )
    return purged_split(rows, consumer=consumer, tenant_id="t")


@pytest.mark.unit
def test_trainers_satisfy_the_loop_protocol_and_learn(tmp_path: Path):
    from ml.loop.interfaces import discover_trainers

    trainers = discover_trainers()
    assert {t.consumer for t in trainers} == {"ml_direction", "rl_policy"}
    for t in trainers:
        ds = _loop_dataset(
            t.consumer, (lambda x: 1.0 if x > 0 else 0.0) if t.consumer == "ml_direction" else (lambda x: 0.01 * x)
        )
        cand = t.fit(ds, workdir=tmp_path / t.name, seed=0)
        assert cand.artifact_path.exists()
        assert (tmp_path / t.name / f"{t.name}.manifest.json").exists()
        hi, lo = cand.predict([{"x": 2.0, "n": 0.0}, {"x": -2.0, "n": 0.0}])
        assert hi > lo


@pytest.mark.unit
def test_loop_trainer_never_reads_holdout(tmp_path: Path):
    from ml.trainers.loop import SklearnDirectionTrainer

    ds = _loop_dataset("ml_direction", lambda x: 1.0 if x > 0 else 0.0)

    class _Poison(tuple):
        def __iter__(self):
            raise AssertionError("holdout was read")

    object.__setattr__(ds, "holdout", _Poison(ds.holdout))
    SklearnDirectionTrainer("logistic").fit(ds, workdir=tmp_path, seed=0)


class _TrendEnv:
    """Tiny deterministic env with ForexTradingEnv's interface: price rises when feature>0."""

    initial_balance = 1.0

    def __init__(self, n=200, seed=0):
        rng = np.random.default_rng(seed)
        self._features = list(rng.normal(size=(n, 2)))
        self.n = n

    def reset(self, *, seed=None, options=None):
        self.i, self.eq = 0, 1.0
        return np.r_[self._features[0], 0, 0, 0], {}

    def step(self, a):
        move = 0.01 if self._features[self.i][0] > 0 else -0.01
        pos = {0: 0, 1: 1, 2: -1}[int(a)]
        r = pos * move
        self.eq *= 1 + r
        self.i += 1
        done = self.i >= self.n - 1
        return np.r_[self._features[self.i], 0, 0, 0], r, done, False, {"equity": self.eq}


@pytest.mark.unit
def test_numpy_ppo_learns_out_of_sample():
    from ml.trainers.rl_policy import PPOTrainer

    tr = PPOTrainer(iterations=30, lr=0.05, seed=0)
    pol = tr.fit(_TrendEnv(seed=0))
    m = tr.evaluate(pol, _TrendEnv(seed=1))  # unseen draws
    assert m["beats_flat"] and m["oos_policy_return"] > 0.2
