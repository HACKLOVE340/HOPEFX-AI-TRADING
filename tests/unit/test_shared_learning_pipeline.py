from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest


def _pipeline():
    try:
        from ml import shared_learning

        return shared_learning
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

    events = bundle.to_learning_events()
    observations = [event for event in events if event["event_type"] == "market_observation"]
    labels = [event for event in events if event["event_type"] == "supervised_label"]
    predictions = [event for event in events if event["event_type"] == "ml_prediction"]
    assert len(observations) == len(X)
    assert len(labels) == len(X) - 2
    assert len(predictions) == len(bundle.predictions)
    assert all(event["dataset_id"] == bundle.manifest_id for event in events)
    with pytest.raises(ValueError, match="role"):
        bundle.to_rl_signal_map("unknown")

    from dataclasses import replace

    bundle.predictions.append(replace(bundle.oof_predictions[0], sample_id="duplicate-sample"))
    with pytest.raises(ValueError, match="multiple supervised signals"):
        bundle.to_rl_signal_map("oof")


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


def test_candle_adapter_builds_point_in_time_bundle_and_hashes_source_bars(tmp_path: Path, monkeypatch):
    from ml import features_extended

    pipeline = _pipeline()
    timestamps = pd.date_range("2024-01-01", periods=120, freq="h", tz="UTC")
    candles = [
        {
            "timestamp": timestamp.isoformat(),
            "open": 100.0 + index,
            "high": 102.0 + index,
            "low": 99.0 + index,
            "close": 101.0 + index,
            "volume": 10.0 + index,
        }
        for index, timestamp in enumerate(timestamps)
    ]
    X, y = _frame(110)
    X.attrs["feature_set_version"] = "candles-feature-v1"
    monkeypatch.setattr(features_extended, "build_extended_features", lambda *_args, **_kwargs: (X, y))
    kwargs = {
        "tenant_id": "tenant-alpha",
        "symbol": "XAU_USD",
        "timeframe": "H1",
        "code_revision": "a" * 40,
        "artifact_dir": tmp_path,
        "estimator_factory": ConstantProbabilityClassifier,
        "n_folds": 2,
        "initial_train_fraction": 0.4,
        "final_oos_fraction": 0.2,
    }
    bundle = pipeline.build_shared_learning_bundle_from_candles(candles, **kwargs)
    assert bundle.manifest["source_candles_sha256"] == pipeline.source_candles_digest(
        pd.DataFrame(candles)
        .assign(timestamp=pd.to_datetime(pd.DataFrame(candles)["timestamp"], utc=True))
        .set_index("timestamp")
        .sort_index()
    )
    assert bundle.feature_set_version == "candles-feature-v1"
    assert bundle.to_learning_events()

    with pytest.raises(ValueError, match="100"):
        pipeline.build_shared_learning_bundle_from_candles(candles[:99], **kwargs)
    without_timestamp = [{key: value for key, value in row.items() if key != "timestamp"} for row in candles]
    with pytest.raises(ValueError, match="timestamp"):
        pipeline.build_shared_learning_bundle_from_candles(without_timestamp, **kwargs)
    without_open = [{key: value for key, value in row.items() if key != "open"} for row in candles]
    with pytest.raises(ValueError, match="open"):
        pipeline.build_shared_learning_bundle_from_candles(without_open, **kwargs)
    duplicate = [*candles[:-1], {**candles[-1], "timestamp": candles[-2]["timestamp"]}]
    with pytest.raises(ValueError, match="unique"):
        pipeline.build_shared_learning_bundle_from_candles(duplicate, **kwargs)

    outside_X, outside_y = _frame(110)
    outside_X.index = pd.date_range("2030-01-01", periods=110, freq="h", tz="UTC")
    outside_y.index = outside_X.index
    monkeypatch.setattr(features_extended, "build_extended_features", lambda *_args, **_kwargs: (outside_X, outside_y))
    with pytest.raises(ValueError, match="outside the candle source"):
        pipeline.build_shared_learning_bundle_from_candles(candles, **{**kwargs, "artifact_dir": tmp_path / "outside"})


def test_oof_source_digest_probability_and_metric_helpers_reject_invalid_inputs():
    pipeline = _pipeline()
    candles = pd.DataFrame(
        {
            "open": [1.0, 2.0],
            "high": [2.0, 3.0],
            "low": [0.5, 1.5],
            "close": [1.5, 2.5],
            "volume": [10.0, 20.0],
        },
        index=pd.date_range("2024-01-01", periods=2, freq="h", tz="UTC"),
    )
    assert len(pipeline.source_candles_digest(candles)) == 64
    with pytest.raises(ValueError, match="OHLC"):
        pipeline.source_candles_digest(candles[["close"]])
    duplicated = candles.copy()
    duplicated.index = [candles.index[0], candles.index[0]]
    with pytest.raises(ValueError, match="unique"):
        pipeline.source_candles_digest(duplicated)
    unsorted = candles.iloc[::-1]
    with pytest.raises(ValueError, match="unique and increasing"):
        pipeline.source_candles_digest(unsorted)
    nonfinite = candles.copy()
    nonfinite.iloc[0, 0] = float("inf")
    with pytest.raises(ValueError, match="finite"):
        pipeline.source_candles_digest(nonfinite)

    class NoPositiveClass:
        classes_ = [0]

        def predict_proba(self, features):
            return np.ones((len(features), 1))

    class InvalidShape:
        classes_ = [0, 1]

        def predict_proba(self, features):
            return np.ones(len(features))

    class InvalidProbability:
        classes_ = [0, 1]

        def predict_proba(self, features):
            return np.tile([0.5, 1.5], (len(features), 1))

    features = pd.DataFrame({"x": [0.0, 1.0]})
    assert np.array_equal(pipeline._predict_probability(NoPositiveClass(), features), np.zeros(2))
    for model in (InvalidShape(), InvalidProbability()):
        with pytest.raises(ValueError):
            pipeline._predict_probability(model, features)
    assert pipeline._metrics(np.asarray([]), np.asarray([]))["sample_count"] == 0
    assert pipeline._metrics(np.asarray([0.2, 0.8]), np.asarray([0, 1]))["accuracy"] == 1.0
