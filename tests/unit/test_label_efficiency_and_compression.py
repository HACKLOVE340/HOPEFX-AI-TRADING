"""Active/semi-supervised/curriculum/preference learning and compression (crosswalk 3.2, 3.7)."""

from __future__ import annotations

import ast
from pathlib import Path

import numpy as np
import pytest
from sklearn.linear_model import LogisticRegression

from ml.compression.distill import distill, fidelity
from ml.compression.merge import merge_weights
from ml.compression.prune import magnitude_prune, sparsity_of
from ml.compression.quantize import quantize_tensor
from ml.compression.report import compress
from ml.label_efficiency.active import select_queries, uncertainty
from ml.label_efficiency.curriculum import curriculum_order, stages
from ml.label_efficiency.preference import fit_reward_model
from ml.label_efficiency.self_training import self_train

ROOT = Path(__file__).resolve().parents[2]
RNG = np.random.default_rng(7)


def test_active_learning_picks_the_most_uncertain_rows():
    p = np.array([[0.99, 0.01], [0.5, 0.5], [0.8, 0.2], [0.55, 0.45]])
    for s in ("least_confidence", "margin", "entropy"):
        assert select_queries(p, 2, strategy=s) == [1, 3]
    assert select_queries(p, 1, exclude={1}) == [3]
    with pytest.raises(ValueError):
        uncertainty(np.array([[0.7, 0.7]]))


def _blobs(n):
    X = np.vstack([RNG.normal(-2, 1, (n, 2)), RNG.normal(2, 1, (n, 2))])
    y = np.array([0] * n + [1] * n)
    return X, y


def test_self_training_keeps_pseudo_labels_separate_and_accurate():
    X, y = _blobs(200)
    lab = np.r_[0:3, 200:203]
    unl = np.setdiff1d(np.arange(len(X)), lab)
    res = self_train(LogisticRegression, X[lab], y[lab], X[unl], threshold=0.95)
    assert res.rounds >= 1 and len(res.pseudo_index) > 0
    assert set(res.pseudo_round) <= set(range(1, res.rounds + 1))
    # pseudo labels checked against held-back truth
    assert np.mean(res.pseudo_label == y[unl][res.pseudo_index]) > 0.95
    with pytest.raises(ValueError):
        self_train(LogisticRegression, X[lab], y[lab], X[unl], threshold=0.3)


def test_curriculum_orders_easy_first_and_stages_grow():
    d = np.array([3.0, 1.0, 2.0, 1.0])
    assert curriculum_order(d).tolist() == [1, 3, 2, 0]
    st = stages(d, 2)
    assert st[0].tolist() == [1, 3] and len(st[-1]) == 4


def test_reward_model_recovers_preference_direction():
    true_w = np.array([2.0, -1.0, 0.0])
    a, b = RNG.normal(size=(400, 3)), RNG.normal(size=(400, 3))
    a_wins = (a - b) @ true_w + RNG.logistic(size=400) > 0
    win = np.where(a_wins[:, None], a, b)
    lose = np.where(a_wins[:, None], b, a)
    rm = fit_reward_model(win, lose)
    cos = rm.weights @ true_w / (np.linalg.norm(rm.weights) * np.linalg.norm(true_w))
    assert cos > 0.95 and rm.kind == "estimate"
    assert rm.prob_preferred(np.array([1.0, 0, 0]), np.array([0.0, 0, 0])) > 0.5


def test_quantization_round_trip_is_bounded_by_half_a_step():
    w = RNG.normal(size=(8, 16)).astype(np.float32)
    for pc in (False, True):
        q = quantize_tensor(w, per_channel=pc)
        assert q.values.dtype == np.int8
        step = q.scale.reshape(-1, 1) if pc else q.scale
        assert np.all(np.abs(q.dequantize() - w) <= step / 2 + 1e-6)
        assert q.nbytes < w.nbytes
    with pytest.raises(ValueError):
        quantize_tensor(np.array([np.nan]))


def test_pruning_hits_target_sparsity_and_removes_smallest():
    w = {"a": np.array([0.1, -5.0, 0.2, 3.0]), "b": np.array([[0.05, 4.0]])}
    pruned, masks = magnitude_prune(w, 0.5)
    assert sparsity_of(pruned) == 0.5
    assert pruned["a"][1] == -5.0 and pruned["b"][0, 0] == 0.0
    per, _ = magnitude_prune(w, 0.5, scope="per_tensor")
    assert (per["b"] == 0).sum() == 1


def test_distilled_student_matches_teacher_on_held_out_rows():
    X, y = _blobs(300)
    idx = RNG.permutation(len(X))
    tr, te = idx[:400], idx[400:]
    teacher = LogisticRegression().fit(X[tr], y[tr])
    st = distill(X[tr], teacher.predict_proba(X[tr]), temperature=2.0)
    assert fidelity(st, teacher.predict_proba(X[te]), X[te]) > 0.97


def test_merge_averages_and_refuses_mismatch():
    m1, m2 = {"w": np.array([1.0, 3.0])}, {"w": np.array([3.0, 5.0])}
    assert merge_weights([m1, m2])["w"].tolist() == [2.0, 4.0]
    assert merge_weights([m1, m2], [0.75, 0.25])["w"].tolist() == [1.5, 3.5]
    with pytest.raises(ValueError):
        merge_weights([m1, {"w": np.zeros(3)}])
    with pytest.raises(ValueError):
        merge_weights([m1, m2], [0.9, 0.9])


def test_compression_report_is_measured():
    w = {"l1": RNG.normal(size=(32, 32)), "l2": RNG.normal(size=(32, 4))}
    _, rep = compress(w, sparsity=0.5)
    assert rep.ratio > 3.0 and rep.sparsity >= 0.5
    assert 0 < rep.rel_l2_error < 1


def test_packages_do_not_import_trading():
    banned = ("risk", "execution", "brokers", "backtesting", "strategies", "core.decision")
    for pkg in ("ml/label_efficiency", "ml/compression"):
        for f in (ROOT / pkg).glob("*.py"):
            for node in ast.walk(ast.parse(f.read_text())):
                if isinstance(node, ast.ImportFrom) and (node.module or "").startswith(banned):
                    raise AssertionError(f"{f} imports {node.module}")
                if isinstance(node, ast.Import):
                    assert not any(a.name.startswith(banned) for a in node.names)


def test_softening_refuses_a_non_positive_temperature():
    from ml.compression.distill import soften

    p = np.array([[0.7, 0.3]])
    for bad in (0.0, -1.0, float("nan")):
        with pytest.raises(ValueError, match="temperature"):
            soften(p, bad)


def test_preference_probability_does_not_overflow_on_a_huge_reward_gap():
    from ml.label_efficiency.preference import RewardModel

    m = RewardModel(weights=np.array([1.0]), train_accuracy=1.0, n_comparisons=1)
    with np.errstate(over="raise", invalid="raise"):
        p = m.prob_preferred(np.array([[1e4]]), np.array([[-1e4]]))
        q = m.prob_preferred(np.array([[-1e4]]), np.array([[1e4]]))
    assert p[0] == pytest.approx(1.0) and q[0] == pytest.approx(0.0, abs=1e-12)
