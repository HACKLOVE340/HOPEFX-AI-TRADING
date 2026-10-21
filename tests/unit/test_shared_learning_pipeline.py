from __future__ import annotations

import importlib
from pathlib import Path

import numpy as np
import pandas as pd
import pytest


def _pipeline():
    try:
        return importlib.import_module("ml.shared_learning")
    except ImportError as exc:  # keep RED as an assertion about the missing feature
        pytest.fail(f"shared ML/RL training pipeline is not implemented yet: {exc}")


class ConstantProbabilityClassifier:
    """Small deterministic estimator used to exercise the real fold orchestration."""

    def fit(self, X, y):
        self.classes_ = np.array([0, 1])
        self.max_fit_timestamp_ = X.index.max()
        self.probability_ = 0.75
        return self

    def predict_proba(self, X):
        p = np.full(len(X), self.probability_, dtype=float)
        return np.column_stack([1.0 - p, p])


def _frame(rows: int = 200):
    index = pd.date_range("2024-01-01", periods=rows, freq="h", tz="UTC")
    X = pd.DataFrame(
        {
            "return_1": np.arange(rows, dtype=float) / rows,
            "volatility_5": np.sin(np.arange(rows, dtype=float) / 9.0),
        },
        index=index,
    )
    X.attrs["feature_set_version"] = "feature-set-test-v1"
    y = pd.Series(np.arange(rows, dtype=int) % 2, index=index, name="target")
    return X, y


def test_walk_forward_plan_purges_future_maturing_labels_and_keeps_final_holdout_untrained():
    pipeline = _pipeline()
    X, _ = _frame()

    plan = pipeline.build_walk_forward_plan(X.index, horizon_bars=2)

    assert len(plan.folds) == 5
    assert plan.warmup_indices == tuple(range(80))
    assert plan.folds[0].test_indices == tuple(range(80, 96))
    assert plan.folds[0].train_indices[-1] == 77
    assert plan.folds[0].purged_indices == (78, 79)
    assert plan.folds[-1].test_indices == tuple(range(144, 160))
    assert plan.final_train_indices[-1] == 157
    assert plan.final_oos_indices == tuple(range(160, 200))


def test_walk_forward_purges_by_label_maturity_time_when_filtered_samples_are_not_adjacent():
    pipeline = _pipeline()
    timestamps = pd.date_range("2024-01-01", periods=20, freq="h", tz="UTC")
    label_end_at = [timestamps[min(i + 1, 19)] for i in range(20)]
    # Sample 7 is not adjacent to the first validation row in the filtered view:
    # its target still consumes bar 10 and must therefore be purged at boundary 8.
    label_end_at[7] = timestamps[10]

    plan = pipeline.build_walk_forward_plan(
        timestamps,
        horizon_bars=1,
        n_folds=2,
        initial_train_fraction=0.4,
        final_oos_fraction=0.2,
        label_end_at=label_end_at,
    )

    assert plan.folds[0].test_indices == (8, 9, 10, 11)
    assert 7 not in plan.folds[0].train_indices
    assert 7 in plan.folds[0].purged_indices


def test_oof_bundle_contains_only_fold_predictions_for_training_rows_and_separate_holdout(tmp_path: Path):
    pipeline = _pipeline()
    X, y = _frame()
    label_end_at = pd.Series(X.index, index=X.index).shift(-2)

    bundle = pipeline.build_shared_learning_bundle(
        X,
        y,
        tenant_id="tenant-alpha",
        symbol="XAU_USD",
        timeframe="H1",
        horizon_bars=2,
        label_end_at=label_end_at,
        feature_set_version="feature-set-test-v1",
        target_definition={
            "entry": "open[t+1]",
            "exit": "close[t+horizon]",
            "direction": "positive_return_is_1",
            "filter": "move_at_least_0.25_atr14",
        },
        code_revision="a" * 40,
        artifact_dir=tmp_path,
        estimator_factory=ConstantProbabilityClassifier,
    )

    assert len(bundle.oof_predictions) == 80
    assert bundle.oof_predictions[0].timestamp == X.index[80]
    assert bundle.oof_predictions[-1].timestamp == X.index[159]
    assert len(bundle.holdout_predictions) == 40
    assert bundle.holdout_predictions[0].timestamp == X.index[160]
    assert {item.role for item in bundle.oof_predictions} == {"oof"}
    assert {item.role for item in bundle.holdout_predictions} == {"final_oos"}
    assert all(item.available_at <= item.timestamp for item in bundle.oof_predictions)
    assert all(len(item.model_sha256) == 64 for item in (*bundle.oof_predictions, *bundle.holdout_predictions))
    assert all(item.probability == pytest.approx(0.75) for item in bundle.oof_predictions)
    assert all(item.uncertainty == pytest.approx(0.8112781244591328) for item in bundle.oof_predictions)
    training_signals = bundle.to_rl_signal_map("oof")
    evaluation_signals = bundle.to_rl_signal_map("final_oos", include_oof_context=True)
    holdout_start = X.index[160].isoformat()
    assert min(pd.Timestamp(key) for key in training_signals) == X.index[81]
    assert max(pd.Timestamp(value["reward_end_at"]) for value in training_signals.values()) < X.index[160]
    assert evaluation_signals[holdout_start]["role"] == "oof_context"
    assert evaluation_signals[holdout_start]["source_timestamp"] == X.index[159].isoformat()
    assert evaluation_signals[X.index[161].isoformat()]["role"] == "final_oos"
    assert bundle.manifest["split_policy"] == {
        "name": "expanding_purged_walk_forward_v1",
        "n_oof_folds": 5,
        "initial_train_fraction": 0.4,
        "final_oos_fraction": 0.2,
        "purge_rule": "label_available_at < first_test_timestamp",
    }
    assert bundle.manifest["rl_state"]["version"] == 2
    assert bundle.manifest["rl_state"]["features"][-3:] == [
        "ml_probability_up",
        "ml_normalized_entropy",
        "ml_signal_available",
    ]
    assert len(bundle.manifest_id) == 64
    assert (tmp_path / "fold-01.joblib").is_file()
    assert (tmp_path / "final-oos.joblib").is_file()


def test_uncertainty_is_normalized_binary_entropy_and_rejects_invalid_probability():
    pipeline = _pipeline()

    assert pipeline.normalized_binary_entropy(0.5) == pytest.approx(1.0)
    assert pipeline.normalized_binary_entropy(0.0) == pytest.approx(0.0)
    assert pipeline.normalized_binary_entropy(1.0) == pytest.approx(0.0)
    with pytest.raises(ValueError):
        pipeline.normalized_binary_entropy(float("nan"))
    with pytest.raises(ValueError):
        pipeline.normalized_binary_entropy(1.01)


def test_bundle_rejects_unordered_or_misaligned_supervised_rows(tmp_path: Path):
    pipeline = _pipeline()
    X, y = _frame(80)
    with pytest.raises(ValueError, match="increasing"):
        pipeline.build_shared_learning_bundle(
            X.iloc[::-1],
            y.iloc[::-1],
            tenant_id="tenant-alpha",
            symbol="XAU_USD",
            timeframe="H1",
            horizon_bars=1,
            label_end_at=None,
            feature_set_version="feature-set-test-v1",
            target_definition={"name": "direction"},
            code_revision="a" * 40,
            artifact_dir=tmp_path,
            estimator_factory=ConstantProbabilityClassifier,
        )
