"""Provenance-backed supervised OOF data for the RL observation pipeline.

The builder creates an expanding, purged walk-forward prediction stream and a
separate final chronological holdout.  Fold models only see labels that were
fully observable before their test window.  Predictions are made available at
the source bar close and are aligned to the next decision bar before they enter
an RL observation.

This module creates candidate data and models only.  It does not update an
active model, promote a policy, or place trades.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import pairwise
from pathlib import Path
from typing import Any, Callable, Sequence

import joblib  # type: ignore[import-untyped]
import numpy as np
import pandas as pd

UTC = timezone.utc
CODE_REVISION_RE = re.compile(r"^[0-9a-fA-F]{7,64}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
RL_STATE_FEATURES_V2 = [
    "technical_features_32",
    "position",
    "unrealized_pnl",
    "steps_held",
    "ml_probability_up",
    "ml_normalized_entropy",
    "ml_signal_available",
]


@dataclass(frozen=True)
class WalkForwardFold:
    number: int
    train_indices: tuple[int, ...]
    test_indices: tuple[int, ...]
    purged_indices: tuple[int, ...]
    test_start: pd.Timestamp
    test_end: pd.Timestamp


@dataclass(frozen=True)
class WalkForwardPlan:
    timestamps: tuple[pd.Timestamp, ...]
    label_end_at: tuple[pd.Timestamp | None, ...]
    warmup_indices: tuple[int, ...]
    folds: tuple[WalkForwardFold, ...]
    final_train_indices: tuple[int, ...]
    final_oos_indices: tuple[int, ...]
    final_oos_start: pd.Timestamp
    horizon_bars: int
    split_policy: dict[str, Any]


@dataclass(frozen=True)
class MLPrediction:
    sample_id: str
    timestamp: pd.Timestamp
    decision_timestamp: pd.Timestamp | None
    reward_end_timestamp: pd.Timestamp | None
    available_at: pd.Timestamp
    probability: float
    uncertainty: float
    role: str
    model_sha256: str
    fold_id: int | None
    training_end: pd.Timestamp


@dataclass
class SharedLearningBundle:
    tenant_id: str
    symbol: str
    timeframe: str
    feature_set_version: str
    target_definition: dict[str, Any]
    source_data_sha256: str
    plan: WalkForwardPlan
    manifest_id: str
    manifest: dict[str, Any]
    X: pd.DataFrame
    y: pd.Series
    predictions: list[MLPrediction]
    artifact_dir: Path

    @property
    def oof_predictions(self) -> list[MLPrediction]:
        return [item for item in self.predictions if item.role == "oof"]

    @property
    def holdout_predictions(self) -> list[MLPrediction]:
        return [item for item in self.predictions if item.role == "final_oos"]

    def to_rl_signal_map(
        self,
        role: str,
        *,
        include_oof_context: bool = False,
    ) -> dict[str, dict[str, Any]]:
        """Return ML signals keyed by the later RL decision-bar timestamp.

        An OOF probability for bar ``t`` is only available after that bar closes.
        It is therefore supplied to the RL state for the next bar, whose feature
        window also ends at ``t``.  Training transitions whose next reward mark
        would enter the final holdout are excluded.  For final-OOS evaluation,
        the last pre-boundary OOF prediction may initialize the first holdout
        decision state, but its transition is never used for RL fitting.
        """
        if role not in {"oof", "final_oos"}:
            raise ValueError("role must be 'oof' or 'final_oos'")

        selected: list[tuple[MLPrediction, str]] = []
        if role == "oof":
            for item in self.oof_predictions:
                if item.decision_timestamp is None or item.reward_end_timestamp is None:
                    continue
                if item.reward_end_timestamp < self.plan.final_oos_start:
                    selected.append((item, "oof"))
        else:
            if include_oof_context:
                context = next(
                    (item for item in self.oof_predictions if item.decision_timestamp == self.plan.final_oos_start),
                    None,
                )
                if context is not None:
                    selected.append((context, "oof_context"))
            selected.extend(
                (item, "final_oos")
                for item in self.holdout_predictions
                if item.decision_timestamp is not None and item.reward_end_timestamp is not None
            )

        result: dict[str, dict[str, Any]] = {}
        for item, signal_role in selected:
            decision_at = item.decision_timestamp
            if decision_at is None:
                continue
            key = _iso(decision_at)
            if key in result:
                raise ValueError("multiple supervised signals map to the same RL decision bar")
            result[key] = {
                "timestamp": key,
                "source_timestamp": _iso(item.timestamp),
                "available_at": _iso(item.available_at),
                "reward_end_at": _iso(item.reward_end_timestamp) if item.reward_end_timestamp else None,
                "role": signal_role,
                "source_role": item.role,
                "probability": item.probability,
                "uncertainty": item.uncertainty,
                "model_sha256": item.model_sha256,
                "manifest_id": self.manifest_id,
                "fold_id": item.fold_id,
                "sample_id": item.sample_id,
            }
        return result

    def to_learning_events(self) -> list[dict[str, Any]]:
        """Materialize immutable feature, matured-label and prediction events."""
        events: list[dict[str, Any]] = []
        feature_names = [str(name) for name in self.X.columns]
        for position, timestamp in enumerate(self.plan.timestamps):
            sample_id = _sample_id(self.source_data_sha256, timestamp)
            values = {
                name: float(value) for name, value in zip(feature_names, self.X.iloc[position].to_numpy(), strict=True)
            }
            events.append(
                {
                    "event_type": "market_observation",
                    "idempotency_key": f"observation:{self.manifest_id}:{sample_id}",
                    "occurred_at": timestamp,
                    "available_at": timestamp,
                    "dataset_id": self.manifest_id,
                    "sample_id": sample_id,
                    "symbol": self.symbol,
                    "timeframe": self.timeframe,
                    "payload": {
                        "feature_set_version": self.feature_set_version,
                        "features": values,
                    },
                }
            )
            label = self.y.iloc[position]
            maturity = self.plan.label_end_at[position]
            if pd.notna(label) and maturity is not None:
                events.append(
                    {
                        "event_type": "supervised_label",
                        "idempotency_key": f"label:{self.manifest_id}:{sample_id}",
                        "occurred_at": timestamp,
                        "available_at": maturity,
                        "dataset_id": self.manifest_id,
                        "sample_id": sample_id,
                        "symbol": self.symbol,
                        "timeframe": self.timeframe,
                        "payload": {
                            "target": int(label),
                            "target_definition_sha256": _sha256_json(self.target_definition),
                        },
                    }
                )
        for item in self.predictions:
            events.append(
                {
                    "event_type": "ml_prediction",
                    "idempotency_key": (
                        f"prediction:{self.manifest_id}:{item.role}:{item.sample_id}:{item.fold_id or 0}"
                    ),
                    "occurred_at": item.timestamp,
                    "available_at": item.available_at,
                    "dataset_id": self.manifest_id,
                    "sample_id": item.sample_id,
                    "symbol": self.symbol,
                    "timeframe": self.timeframe,
                    "model_sha256": item.model_sha256,
                    "fold_id": item.fold_id,
                    "payload": {
                        "role": item.role,
                        "probability": item.probability,
                        "normalized_entropy": item.uncertainty,
                        "training_end": _iso(item.training_end),
                        "decision_timestamp": _iso(item.decision_timestamp) if item.decision_timestamp else None,
                        "reward_end_timestamp": _iso(item.reward_end_timestamp) if item.reward_end_timestamp else None,
                    },
                }
            )
        return events


def _utc(value: Any) -> pd.Timestamp | None:
    if value is None or pd.isna(value):
        return None
    stamp = pd.Timestamp(value)
    if stamp.tzinfo is None:
        raise ValueError("all training timestamps must be timezone-aware")
    return stamp.tz_convert("UTC")


def _iso(value: Any) -> str:
    stamp = _utc(value)
    if stamp is None:
        raise ValueError("timestamp is required")
    return stamp.isoformat()


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _sha256_json(value: Any) -> str:
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def normalized_binary_entropy(probability: float) -> float:
    """Binary entropy normalized to [0, 1]; 1 means maximally uncertain."""
    p = float(probability)
    if not math.isfinite(p) or not 0.0 <= p <= 1.0:
        raise ValueError("probability must be finite and within [0, 1]")
    if p in (0.0, 1.0):
        return 0.0
    return float(-(p * math.log2(p) + (1.0 - p) * math.log2(1.0 - p)))


def build_walk_forward_plan(
    timestamps: Sequence[Any] | pd.Index,
    *,
    horizon_bars: int,
    n_folds: int = 5,
    initial_train_fraction: float = 0.4,
    final_oos_fraction: float = 0.2,
    label_end_at: Sequence[Any] | pd.Series | None = None,
) -> WalkForwardPlan:
    """Build expanding folds and a final OOS suffix, purging by label maturity.

    Boundaries are selected by sample position.  A training label is admitted
    only when its observed maturity timestamp is strictly before the first test
    timestamp.  This is stronger than assuming adjacent rows imply adjacent
    label windows, and continues to work after filtered samples have been
    removed.
    """
    if horizon_bars < 1 or n_folds < 1:
        raise ValueError("horizon_bars and n_folds must be positive")
    if not 0.0 < initial_train_fraction < 1.0:
        raise ValueError("initial_train_fraction must be between 0 and 1")
    if not 0.0 < final_oos_fraction < 1.0:
        raise ValueError("final_oos_fraction must be between 0 and 1")

    utc_times = tuple(_utc(item) for item in timestamps)
    if not utc_times or any(item is None for item in utc_times):
        raise ValueError("timestamps must be non-empty and timezone-aware")
    times = tuple(item for item in utc_times if item is not None)
    if any(right <= left for left, right in pairwise(times)):
        raise ValueError("timestamps must be strictly increasing and unique")
    n_rows = len(times)
    holdout_start = int(n_rows * (1.0 - final_oos_fraction))
    warmup_end = int(n_rows * initial_train_fraction)
    if warmup_end < 2 or holdout_start - warmup_end < n_folds:
        raise ValueError("not enough rows for the requested warmup, folds and final holdout")

    if label_end_at is None:
        maturities = tuple(times[i + horizon_bars] if i + horizon_bars < n_rows else None for i in range(n_rows))
    else:
        values = list(label_end_at)
        if len(values) != n_rows:
            raise ValueError("label_end_at must have one value per feature row")
        maturities = tuple(_utc(item) for item in values)
        for sample_time, maturity in zip(times, maturities, strict=True):
            if maturity is not None and maturity < sample_time:
                raise ValueError("label maturity cannot precede its feature timestamp")

    test_blocks = np.array_split(np.arange(warmup_end, holdout_start), n_folds)
    folds: list[WalkForwardFold] = []
    for fold_number, block in enumerate(test_blocks, start=1):
        if len(block) == 0:
            raise ValueError("walk-forward fold is empty")
        test_start_index = int(block[0])
        test_end_index = int(block[-1])
        first_test_time = times[test_start_index]
        candidates = range(0, test_start_index)
        train = tuple(i for i in candidates if maturities[i] is not None and maturities[i] < first_test_time)  # type: ignore[operator]
        purged = tuple(i for i in candidates if i not in set(train))
        if len(train) < 2:
            raise ValueError(f"fold {fold_number} has fewer than two mature training rows")
        folds.append(
            WalkForwardFold(
                number=fold_number,
                train_indices=train,
                test_indices=tuple(int(i) for i in block),
                purged_indices=purged,
                test_start=times[test_start_index],
                test_end=times[test_end_index],
            )
        )

    final_start = times[holdout_start]
    final_train = tuple(i for i in range(holdout_start) if maturities[i] is not None and maturities[i] < final_start)  # type: ignore[operator]
    if len(final_train) < 2:
        raise ValueError("final holdout leaves fewer than two mature training rows")
    policy = {
        "name": "expanding_purged_walk_forward_v1",
        "n_oof_folds": n_folds,
        "initial_train_fraction": initial_train_fraction,
        "final_oos_fraction": final_oos_fraction,
        "purge_rule": "label_available_at < first_test_timestamp",
    }
    return WalkForwardPlan(
        timestamps=times,
        label_end_at=maturities,
        warmup_indices=tuple(range(warmup_end)),
        folds=tuple(folds),
        final_train_indices=final_train,
        final_oos_indices=tuple(range(holdout_start, n_rows)),
        final_oos_start=final_start,
        horizon_bars=horizon_bars,
        split_policy=policy,
    )


def _sample_id(source_sha256: str, timestamp: pd.Timestamp) -> str:
    return hashlib.sha256(f"{source_sha256}:{_iso(timestamp)}".encode()).hexdigest()


def _default_estimator_factory() -> Any:
    """Match the fast XGBoost pipeline used by the repository's walk-forward CV."""
    import xgboost as xgb
    from sklearn.pipeline import Pipeline  # type: ignore[import-untyped]
    from sklearn.preprocessing import StandardScaler  # type: ignore[import-untyped]

    ci = str(__import__("os").getenv("APP_ENV", "development")).lower() in {"ci", "test", "testing"}
    model = xgb.XGBClassifier(
        n_estimators=20 if ci else 300,
        max_depth=3 if ci else 5,
        learning_rate=0.1 if ci else 0.05,
        subsample=0.75,
        colsample_bytree=0.75,
        min_child_weight=3,
        eval_metric="logloss",
        random_state=42,
        n_jobs=1,
    )
    return Pipeline([("scaler", StandardScaler()), ("model", model)])


def _predict_probability(model: Any, X: pd.DataFrame) -> np.ndarray:
    values = np.asarray(model.predict_proba(X), dtype=float)
    classes = list(getattr(model, "classes_", [0, 1]))
    if values.ndim != 2 or values.shape[0] != len(X):
        raise ValueError("estimator returned an invalid probability matrix")
    probability = np.zeros(len(X), dtype=float) if 1 not in classes else values[:, classes.index(1)]
    if not np.isfinite(probability).all() or np.any((probability < 0.0) | (probability > 1.0)):
        raise ValueError("estimator returned probabilities outside [0, 1]")
    return probability


def _metrics(probability: np.ndarray, labels: np.ndarray) -> dict[str, Any]:
    if len(probability) == 0:
        return {"sample_count": 0, "accuracy": None, "brier_score": None}
    predicted = (probability >= 0.5).astype(int)
    return {
        "sample_count": int(len(probability)),
        "accuracy": float(np.mean(predicted == labels)),
        "brier_score": float(np.mean((probability - labels) ** 2)),
    }


def _source_digest(
    X: pd.DataFrame,
    y: pd.Series,
    maturities: Sequence[pd.Timestamp | None],
    target_definition: dict[str, Any],
) -> str:
    digest = hashlib.sha256()
    digest.update(_json({"columns": [str(column) for column in X.columns], "target": target_definition}).encode())
    for position, timestamp in enumerate(X.index):
        label = y.iloc[position]
        record = {
            "timestamp": _iso(timestamp),
            "features": [float(value) for value in X.iloc[position].to_numpy(dtype=float)],
            "target": None if pd.isna(label) else int(label),
            "label_end_at": _iso(maturities[position]) if maturities[position] else None,
        }
        digest.update(_json(record).encode())
        digest.update(b"\n")
    return digest.hexdigest()


def source_candles_digest(raw: pd.DataFrame) -> str:
    """Hash the ordered UTC OHLCV source bars used by both ML and RL."""
    columns = [name for name in ("open", "high", "low", "close", "volume") if name in raw.columns]
    if not all(name in columns for name in ("open", "high", "low", "close")):
        raise ValueError("source candles must include numeric OHLC columns")
    if raw.index.has_duplicates or not raw.index.is_monotonic_increasing:
        raise ValueError("source candle timestamps must be unique and increasing")
    digest = hashlib.sha256()
    for timestamp, row in raw[columns].iterrows():
        values = [float(row[name]) for name in columns]
        if not np.isfinite(values).all():
            raise ValueError("source OHLCV values must be finite")
        digest.update(_json({"timestamp": _iso(timestamp), "values": values}).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def _prediction_for(
    *,
    X: pd.DataFrame,
    position: int,
    probability: float,
    role: str,
    model_sha256: str,
    fold_id: int | None,
    training_end: pd.Timestamp,
    source_sha256: str,
    decision_at: Sequence[pd.Timestamp | None],
    reward_end_at: Sequence[pd.Timestamp | None],
) -> MLPrediction:
    timestamp = _utc(X.index[position])
    assert timestamp is not None
    return MLPrediction(
        sample_id=_sample_id(source_sha256, timestamp),
        timestamp=timestamp,
        decision_timestamp=decision_at[position],
        reward_end_timestamp=reward_end_at[position],
        available_at=timestamp,
        probability=float(probability),
        uncertainty=normalized_binary_entropy(float(probability)),
        role=role,
        model_sha256=model_sha256,
        fold_id=fold_id,
        training_end=training_end,
    )


def build_shared_learning_bundle(
    X: pd.DataFrame,
    y: pd.Series,
    *,
    tenant_id: str,
    symbol: str,
    timeframe: str,
    horizon_bars: int,
    label_end_at: Sequence[Any] | pd.Series | None,
    feature_set_version: str,
    target_definition: dict[str, Any],
    code_revision: str,
    artifact_dir: str | Path,
    estimator_factory: Callable[[], Any] | None = None,
    n_folds: int = 5,
    initial_train_fraction: float = 0.4,
    final_oos_fraction: float = 0.2,
    decision_at: Sequence[Any] | None = None,
    reward_end_at: Sequence[Any] | None = None,
    source_candles_sha256: str | None = None,
) -> SharedLearningBundle:
    """Fit fold-only models and emit OOF and final-OOS prediction records."""
    if not tenant_id or not tenant_id.strip():
        raise ValueError("tenant_id is required")
    if not symbol or not timeframe:
        raise ValueError("symbol and timeframe are required")
    if not CODE_REVISION_RE.fullmatch(code_revision):
        raise ValueError("code_revision must be a 7-64 character hexadecimal revision")
    if not isinstance(X, pd.DataFrame) or X.empty or X.shape[1] == 0:
        raise ValueError("X must be a non-empty feature DataFrame")
    if not X.index.is_monotonic_increasing or not X.index.is_unique:
        raise ValueError("feature index must be strictly increasing and unique")
    if not isinstance(y, pd.Series) or not y.index.isin(X.index).all():
        raise ValueError("y must be a Series indexed only by feature rows")
    if y.index.has_duplicates:
        raise ValueError("y index must be unique")
    if not target_definition:
        raise ValueError("target_definition is required")
    if source_candles_sha256 is not None and not SHA256_RE.fullmatch(source_candles_sha256):
        raise ValueError("source_candles_sha256 must be a lowercase SHA-256 digest")
    _json(target_definition)
    try:
        feature_values = X.to_numpy(dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError("all features must be numeric") from exc
    if not np.isfinite(feature_values).all():
        raise ValueError("feature values must be finite")

    feature_index = tuple(_utc(item) for item in X.index)
    if any(item is None for item in feature_index):
        raise ValueError("feature index timestamps must be timezone-aware")
    times = tuple(item for item in feature_index if item is not None)
    y_aligned = y.reindex(X.index)
    valid_labels = y_aligned.dropna()
    if not valid_labels.isin([0, 1]).all():
        raise ValueError("binary targets must be 0, 1 or missing")
    if valid_labels.nunique() < 2:
        raise ValueError("the dataset must contain both target classes")

    maturities_arg = list(label_end_at) if label_end_at is not None else None
    plan = build_walk_forward_plan(
        times,
        horizon_bars=horizon_bars,
        n_folds=n_folds,
        initial_train_fraction=initial_train_fraction,
        final_oos_fraction=final_oos_fraction,
        label_end_at=maturities_arg,
    )
    # Labels without a known maturity are not eligible for fitting, even if a
    # caller supplied a target value for them.
    for position, maturity in enumerate(plan.label_end_at):
        if maturity is None:
            y_aligned.iloc[position] = np.nan
    if y_aligned.dropna().nunique() < 2:
        raise ValueError("mature labels must contain both target classes")

    def _optional_timestamps(values: Sequence[Any] | None, offset: int) -> tuple[pd.Timestamp | None, ...]:
        if values is None:
            return tuple(times[i + offset] if i + offset < len(times) else None for i in range(len(times)))
        result = tuple(_utc(value) for value in values)
        if len(result) != len(times):
            raise ValueError("decision/reward timestamps must have one value per feature row")
        return result

    decisions = _optional_timestamps(decision_at, 1)
    reward_ends = _optional_timestamps(reward_end_at, 2)
    for _, (sample_time, decision_time, reward_time) in enumerate(zip(times, decisions, reward_ends, strict=True)):
        if decision_time is not None and decision_time <= sample_time:
            raise ValueError("RL decision timestamp must follow its source prediction timestamp")
        if reward_time is not None and decision_time is not None and reward_time <= decision_time:
            raise ValueError("RL reward-end timestamp must follow its decision timestamp")

    source_sha256 = _source_digest(X, y_aligned, plan.label_end_at, target_definition)
    output_dir = Path(artifact_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    factory = estimator_factory or _default_estimator_factory
    predictions: list[MLPrediction] = []
    fold_manifests: list[dict[str, Any]] = []

    for fold in plan.folds:
        train_indices = [
            index
            for index in fold.train_indices
            if pd.notna(y_aligned.iloc[index])
            and plan.label_end_at[index] is not None
            and plan.label_end_at[index] < fold.test_start  # type: ignore[operator]
        ]
        if len(train_indices) < 2 or y_aligned.iloc[train_indices].nunique() < 2:
            raise ValueError(f"fold {fold.number} has insufficient mature labeled classes")
        model = factory()
        model.fit(X.iloc[train_indices], y_aligned.iloc[train_indices].astype(int).to_numpy())
        probabilities = _predict_probability(model, X.iloc[list(fold.test_indices)])
        model_path = output_dir / f"fold-{fold.number:02d}.joblib"
        joblib.dump(model, model_path)
        model_sha256 = hashlib.sha256(model_path.read_bytes()).hexdigest()
        train_end = max(plan.label_end_at[index] for index in train_indices if plan.label_end_at[index] is not None)  # type: ignore[type-var]
        fold_manifests.append(
            {
                "fold_id": fold.number,
                "train_rows": len(train_indices),
                "test_rows": len(fold.test_indices),
                "train_first": _iso(times[min(train_indices)]),
                "train_last_feature_at": _iso(times[max(train_indices)]),
                "last_label_available_at": _iso(train_end),
                "test_start": _iso(fold.test_start),
                "test_end": _iso(fold.test_end),
                "purged_rows": list(fold.purged_indices),
                "model_artifact": model_path.name,
                "model_sha256": model_sha256,
            }
        )
        for position, probability in zip(fold.test_indices, probabilities, strict=True):
            predictions.append(
                _prediction_for(
                    X=X,
                    position=position,
                    probability=float(probability),
                    role="oof",
                    model_sha256=model_sha256,
                    fold_id=fold.number,
                    training_end=train_end,  # type: ignore[arg-type]
                    source_sha256=source_sha256,
                    decision_at=decisions,
                    reward_end_at=reward_ends,
                )
            )

    final_train_indices = [
        index
        for index in plan.final_train_indices
        if pd.notna(y_aligned.iloc[index])
        and plan.label_end_at[index] is not None
        and plan.label_end_at[index] < plan.final_oos_start  # type: ignore[operator]
    ]
    if len(final_train_indices) < 2 or y_aligned.iloc[final_train_indices].nunique() < 2:
        raise ValueError("final model has insufficient mature labeled classes")
    final_model = factory()
    final_model.fit(X.iloc[final_train_indices], y_aligned.iloc[final_train_indices].astype(int).to_numpy())
    final_probabilities = _predict_probability(final_model, X.iloc[list(plan.final_oos_indices)])
    final_path = output_dir / "final-oos.joblib"
    joblib.dump(final_model, final_path)
    final_sha256 = hashlib.sha256(final_path.read_bytes()).hexdigest()
    final_train_end = max(  # type: ignore[type-var]
        plan.label_end_at[index] for index in final_train_indices if plan.label_end_at[index] is not None
    )
    final_manifest = {
        "train_rows": len(final_train_indices),
        "train_first": _iso(times[min(final_train_indices)]),
        "train_last_feature_at": _iso(times[max(final_train_indices)]),
        "last_label_available_at": _iso(final_train_end),
        "oos_start": _iso(plan.final_oos_start),
        "oos_end": _iso(times[plan.final_oos_indices[-1]]),
        "model_artifact": final_path.name,
        "model_sha256": final_sha256,
    }
    for position, probability in zip(plan.final_oos_indices, final_probabilities, strict=True):
        predictions.append(
            _prediction_for(
                X=X,
                position=position,
                probability=float(probability),
                role="final_oos",
                model_sha256=final_sha256,
                fold_id=None,
                training_end=final_train_end,  # type: ignore[arg-type]
                source_sha256=source_sha256,
                decision_at=decisions,
                reward_end_at=reward_ends,
            )
        )

    by_sample = {item.sample_id: item for item in predictions}
    oof_positions = list(plan.folds[0].test_indices) + [i for fold in plan.folds[1:] for i in fold.test_indices]
    oof_probability = np.asarray([by_sample[_sample_id(source_sha256, times[i])].probability for i in oof_positions])
    oof_mask = np.asarray([pd.notna(y_aligned.iloc[i]) for i in oof_positions])
    oof_labels = y_aligned.iloc[oof_positions].fillna(0).astype(int).to_numpy()[oof_mask]
    final_mask = np.asarray([pd.notna(y_aligned.iloc[i]) for i in plan.final_oos_indices])
    final_labels = y_aligned.iloc[list(plan.final_oos_indices)].fillna(0).astype(int).to_numpy()[final_mask]

    feature_names = [str(name) for name in X.columns]
    manifest_core: dict[str, Any] = {
        "schema_version": "hopefx.shared_learning_manifest.v1",
        "tenant_id": tenant_id,
        "symbol": symbol,
        "timeframe": timeframe,
        "created_at": datetime.now(UTC).isoformat(),
        "code_revision": code_revision.lower(),
        "source_data_sha256": source_sha256,
        **({"source_candles_sha256": source_candles_sha256} if source_candles_sha256 else {}),
        "feature_set_version": feature_set_version,
        "feature_names_sha256": _sha256_json(feature_names),
        "feature_count": len(feature_names),
        "target_definition": target_definition,
        "target_definition_sha256": _sha256_json(target_definition),
        "target_class_counts": {
            "0": int((y_aligned == 0).sum()),  # noqa: nan_leak - counts comparison/NaN-mask booleans; no numeric NaN is aggregated
            "1": int((y_aligned == 1).sum()),  # noqa: nan_leak - counts comparison/NaN-mask booleans; no numeric NaN is aggregated
            "unlabelled": int(y_aligned.isna().sum()),  # noqa: nan_leak - counts comparison/NaN-mask booleans; no numeric NaN is aggregated
        },
        "horizon_bars": horizon_bars,
        "split_policy": plan.split_policy,
        "split_boundaries": {
            "warmup_rows": len(plan.warmup_indices),
            "oof_start": _iso(plan.folds[0].test_start),
            "final_oos_start": _iso(plan.final_oos_start),
            "final_oos_end": _iso(times[plan.final_oos_indices[-1]]),
            "folds": fold_manifests,
        },
        "fold_models": fold_manifests,
        "final_oos_model": final_manifest,
        "evaluation": {
            "oof_labeled": _metrics(oof_probability[oof_mask], oof_labels),
            "final_oos_labeled": _metrics(final_probabilities[final_mask], final_labels),
        },
        "uncertainty": {
            "name": "normalized_binary_entropy",
            "range": [0.0, 1.0],
            "formula": "-(p*log2(p)+(1-p)*log2(1-p))",
        },
        "rl_state": {
            "version": 2,
            "features": RL_STATE_FEATURES_V2,
            "legacy_v1_dimensions": 35,
            "dimensions": 38,
            "ml_signal_missing_policy": "fail_closed_when_enabled",
            "prediction_alignment": "source_bar_close_to_next_decision_bar",
        },
        "promotion_state": "candidate_requires_review",
        "training_recipe": {
            "estimator": getattr(factory, "__name__", factory.__class__.__name__),
            "training_data": "mature_labels_only",
            "fit_scaler_inside_fold": True,
            "random_state": 42,
        },
    }
    manifest_id = _sha256_json(manifest_core)
    manifest = {**manifest_core, "manifest_id": manifest_id}
    return SharedLearningBundle(
        tenant_id=tenant_id,
        symbol=symbol,
        timeframe=timeframe,
        feature_set_version=feature_set_version,
        target_definition=target_definition,
        source_data_sha256=source_sha256,
        plan=plan,
        manifest_id=manifest_id,
        manifest=manifest,
        X=X.copy(),
        y=y_aligned.copy(),
        predictions=predictions,
        artifact_dir=output_dir,
    )


def build_shared_learning_bundle_from_candles(
    candles: Sequence[dict[str, Any]],
    *,
    tenant_id: str,
    symbol: str,
    timeframe: str,
    code_revision: str,
    artifact_dir: str | Path,
    horizon_bars: int = 1,
    min_move_atr: float = 0.25,
    estimator_factory: Callable[[], Any] | None = None,
    n_folds: int = 5,
    initial_train_fraction: float = 0.4,
    final_oos_fraction: float = 0.2,
) -> SharedLearningBundle:
    """Build point-in-time features and labels from timestamped OHLCV candles."""
    if len(candles) < 100:
        raise ValueError("at least 100 timestamped candles are required")
    raw = pd.DataFrame(candles).copy()
    if "timestamp" not in raw.columns:
        raise ValueError("candles must contain timestamp")
    raw["timestamp"] = pd.to_datetime(raw["timestamp"], utc=True, errors="raise")
    raw = raw.sort_values("timestamp", kind="stable").set_index("timestamp")
    if raw.index.has_duplicates or not raw.index.is_monotonic_increasing:
        raise ValueError("candle timestamps must be unique and strictly increasing")
    for column in ("open", "high", "low", "close"):
        if column not in raw.columns:
            raise ValueError(f"candle data missing required column: {column}")
    source_times = tuple(_utc(item) for item in raw.index)
    positions = {_iso(timestamp): index for index, timestamp in enumerate(source_times) if timestamp is not None}

    from ml.features_extended import build_extended_features

    X, y = build_extended_features(
        raw,
        horizon=horizon_bars,
        use_filtered_target=True,
        min_move_atr=min_move_atr,
        drop_unlabelled=False,
    )
    feature_times = [_utc(item) for item in X.index]
    if any(item is None for item in feature_times):
        raise ValueError("feature builder returned a non-timezone-aware index")
    label_end: list[pd.Timestamp | None] = []
    decisions: list[pd.Timestamp | None] = []
    reward_ends: list[pd.Timestamp | None] = []
    for timestamp in feature_times:
        assert timestamp is not None
        source_position = positions.get(_iso(timestamp))
        if source_position is None:
            raise ValueError("feature builder returned a timestamp outside the candle source")
        label_position = source_position + horizon_bars
        decision_position = source_position + 1
        reward_position = source_position + 2
        label_end.append(source_times[label_position] if label_position < len(source_times) else None)
        decisions.append(source_times[decision_position] if decision_position < len(source_times) else None)
        reward_ends.append(source_times[reward_position] if reward_position < len(source_times) else None)

    target_definition = {
        "name": "filtered_binary_direction_v1",
        "entry_price": "open[t+1]",
        "exit_price": f"close[t+{horizon_bars}]",
        "direction": "positive_return_is_1",
        "filter": f"abs(exit-entry) >= {min_move_atr} * ATR14",
        "min_move_atr": float(min_move_atr),
        "low_move_policy": "unlabelled_not_down",
        "atr14": "exponential_true_range_span_14_adjust_false",
        "horizon_bars": horizon_bars,
    }
    feature_version = str(X.attrs.get("feature_set_version", "unknown"))
    return build_shared_learning_bundle(
        X,
        y,
        tenant_id=tenant_id,
        symbol=symbol,
        timeframe=timeframe,
        horizon_bars=horizon_bars,
        label_end_at=label_end,
        feature_set_version=feature_version,
        target_definition=target_definition,
        code_revision=code_revision,
        artifact_dir=artifact_dir,
        estimator_factory=estimator_factory,
        n_folds=n_folds,
        initial_train_fraction=initial_train_fraction,
        final_oos_fraction=final_oos_fraction,
        decision_at=decisions,
        reward_end_at=reward_ends,
        source_candles_sha256=source_candles_digest(raw),
    )
