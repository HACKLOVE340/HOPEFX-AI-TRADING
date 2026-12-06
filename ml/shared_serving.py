"""Human-approved activation and live inference for shared-signal PPO candidates.

Activation is an explicit superadmin operation. Training only creates review-only
candidates; this module never auto-promotes or executes broker orders. The serving
adapter accepts closed OHLCV bars plus the caller's verified position state, builds
the identical 38-value observation contract, and writes its live ML/RL lineage to
the tenant-scoped append-only experience store.
"""

from __future__ import annotations

import hashlib
import io
import itertools
import json
import logging
import math
import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)
_SHA256_LEN = 64


class NoActiveSharedPolicy(RuntimeError):
    """No explicitly activated shared PPO policy exists for this tenant/scope."""


class ActivationConflict(RuntimeError):
    """A compare-and-swap activation did not match the current serving state."""


class ServingPointerConflict(RuntimeError):
    """A shared policy activation lost its compare-and-swap race."""


@dataclass(frozen=True)
class ActivationReview:
    expected_active_manifest_id: str | None
    idempotency_key: str
    approval_note: str
    reviewed_leakage: bool
    reviewed_oos: bool
    reviewed_costs_and_risk: bool
    reviewed_live_feed: bool


@dataclass(frozen=True)
class ActivationResult:
    active_manifest_id: str
    source_manifest_id: str
    symbol: str
    timeframe: str
    revision: int
    activation_event_id: str | None


@dataclass(frozen=True)
class DeactivationResult:
    symbol: str
    timeframe: str
    revision: int
    deactivation_event_id: str | None
    active_manifest_id: str | None


@dataclass(frozen=True)
class SharedRLDecision:
    action: int
    action_name: str
    #: Policy probability of the chosen action; None when it cannot be measured (never a 1/3 prior).
    confidence: float | None
    observation: np.ndarray
    probability_up: float
    uncertainty: float
    source_timestamp: pd.Timestamp
    source_available_at: pd.Timestamp
    decision_timestamp: pd.Timestamp
    candidate_manifest_id: str
    source_manifest_id: str
    prediction_event_id: str
    decision_event_id: str
    activation_revision: int


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_json(value: Any) -> str:
    return _sha256_bytes(_canonical(value).encode("utf-8"))


def _now_utc() -> datetime:
    return datetime.now(UTC)


def _candidate_root() -> Path:
    from ml.rl_agent import _MODEL_DIR

    return Path(os.getenv("HOPEFX_RL_CANDIDATE_ROOT") or (Path(_MODEL_DIR) / "candidates")).resolve()


def _manifest_record(store: Any, manifest_id: str, expected_type: str) -> tuple[dict[str, Any], dict[str, Any]]:
    record = store.get_manifest(manifest_id)
    if record is None or record.get("manifest_type") != expected_type:
        raise ValueError(f"{expected_type} manifest not found for this tenant")
    manifest = record.get("manifest")
    if not isinstance(manifest, dict) or manifest.get("manifest_id") != manifest_id:
        raise ValueError("persisted manifest identity is invalid")
    if record.get("tenant_id") != store.tenant_id or manifest.get("tenant_id") != store.tenant_id:
        raise ValueError("manifest is outside the active tenant scope")
    digest = _sha256_json({key: value for key, value in manifest.items() if key != "manifest_id"})
    if digest != manifest_id or record.get("manifest_sha256") != manifest_id:
        raise ValueError("persisted manifest checksum is invalid")
    return record, manifest


def _candidate_paths(root: Path, manifest: Mapping[str, Any]) -> tuple[Path, Path, Path]:
    artifact = manifest.get("artifact")
    signal = manifest.get("signal_model")
    if not isinstance(artifact, Mapping) or not isinstance(signal, Mapping):
        raise ValueError("candidate is missing its PPO or ML serving artifact metadata")
    paths: list[Path] = []
    for item, label in ((artifact, "PPO"), (signal, "ML signal")):
        relative = item.get("relative_path")
        if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
            raise ValueError(f"{label} artifact path must be relative to the configured candidate root")
        rel = Path(relative)
        if ".." in rel.parts:
            raise ValueError(f"{label} artifact path escapes the configured candidate root")
        resolved = (root / rel).resolve(strict=True)
        if not resolved.is_relative_to(root) or not resolved.is_file():
            raise ValueError(f"{label} artifact is absent or outside the configured candidate root")
        paths.append(resolved)
    candidate_dir = paths[0].parent
    if paths[1].parent != candidate_dir:
        raise ValueError("PPO and ML signal artifacts must share one immutable candidate directory")
    return candidate_dir, paths[0], paths[1]


def _verify_integrity(path: Path, expected_sha256: str) -> bytes:
    """Read a model artifact once and refuse unless its bytes match the manifest digest.

    The loader deserialises these same bytes, so the file that was hashed is the
    file that runs. A bare ``joblib.load`` / ``PPO.load`` on a path would deserialise
    whatever is on disk at that moment.
    """
    data = path.read_bytes()
    if not isinstance(expected_sha256, str) or len(expected_sha256) != _SHA256_LEN:
        raise ValueError(f"model artifact has no usable digest: {path.name}")
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise ValueError(f"model artifact digest mismatch: {path.name}")
    return data


def _verify_candidate_artifacts(root: Path, candidate_id: str, manifest: Mapping[str, Any]) -> tuple[Path, Path, Path]:
    candidate_dir, ppo_path, signal_path = _candidate_paths(root, manifest)
    sidecar = candidate_dir / "candidate_manifest.json"
    try:
        local_manifest = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("candidate sidecar manifest is absent or unreadable") from exc
    if local_manifest != dict(manifest) or local_manifest.get("manifest_id") != candidate_id:
        raise ValueError("candidate sidecar does not match its immutable tenant manifest")
    checksums_path = candidate_dir / "model_checksums.json"
    try:
        checksums = json.loads(checksums_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("candidate checksum file is absent or unreadable") from exc
    for path, metadata in ((ppo_path, manifest["artifact"]), (signal_path, manifest["signal_model"])):
        actual = _sha256_bytes(path.read_bytes())
        expected = metadata.get("sha256")
        if not isinstance(expected, str) or len(expected) != _SHA256_LEN or actual != expected:
            raise ValueError(f"candidate artifact checksum mismatch: {path.name}")
        if checksums.get(path.name) != actual:
            raise ValueError(f"candidate artifact is absent from the checksum baseline: {path.name}")
    signal_meta = manifest["signal_model"]
    names = signal_meta.get("feature_names")
    if (
        not isinstance(names, list)
        or not names
        or signal_meta.get("feature_names_sha256") != _sha256_json(names)
        or len(names) != len(set(names))
    ):
        raise ValueError("candidate live ML feature ordering is invalid")
    return candidate_dir, ppo_path, signal_path


def _validate_candidate_source(candidate: Mapping[str, Any], source: Mapping[str, Any]) -> None:
    signal = candidate.get("signal_model", {})
    source_model = source.get("final_oos_model", {})
    target = source.get("target_definition", {})
    source_feature_names_hash = source.get("feature_names_sha256")
    if (
        source.get("source_candles_sha256") != candidate.get("source_candles_sha256")
        or signal.get("source_model_sha256") != source_model.get("model_sha256")
        or signal.get("feature_set_version") != source.get("feature_set_version")
        or signal.get("feature_names_sha256") != source_feature_names_hash
        or signal.get("horizon_bars") != source.get("horizon_bars")
        or not math.isclose(float(signal.get("min_move_atr", -1)), float(target.get("min_move_atr", -2)))
    ):
        raise ValueError("candidate ML serving contract does not match its source dataset manifest")


def _validate_review(review: ActivationReview) -> None:
    required = {
        "leakage review": review.reviewed_leakage,
        "final-OOS review": review.reviewed_oos,
        "cost and risk review": review.reviewed_costs_and_risk,
        "live-feed compatibility review": review.reviewed_live_feed,
    }
    missing = [label for label, accepted in required.items() if accepted is not True]
    if missing:
        raise ValueError("activation requires explicit " + ", ".join(missing))
    if not isinstance(review.idempotency_key, str) or not review.idempotency_key.strip():
        raise ValueError("activation idempotency key is required")
    if not isinstance(review.approval_note, str) or len(review.approval_note.strip()) < 20:
        raise ValueError("activation requires a review note of at least 20 characters")


def activate_shared_candidate(
    store: Any,
    candidate_manifest_id: str,
    *,
    actor_id: str,
    review: ActivationReview,
) -> ActivationResult:
    """Explicitly activate one reviewed candidate with tenant/CAS/integrity checks."""
    _validate_review(review)
    if not isinstance(actor_id, str) or not actor_id.strip():
        raise ValueError("approving superadmin identity is required")
    record, candidate = _manifest_record(store, candidate_manifest_id, "shared_rl_candidate")
    if (
        candidate.get("promotion_state") != "candidate_requires_review"
        or candidate.get("serving_state") != "not_serving"
    ):
        raise ValueError("candidate is not in the review-only pre-activation state")
    if candidate.get("rl_state") != {"version": 2, "dimensions": 38}:
        raise ValueError("candidate observation contract is not the supported shared state v2/38 contract")
    training = candidate.get("training", {})
    evaluation = candidate.get("evaluation", {})
    metrics = evaluation.get("metrics", {}) if isinstance(evaluation, Mapping) else {}
    if (
        training.get("training_role") != "oof"
        or int(training.get("oof_transitions_persisted", 0)) < 1
        or evaluation.get("role") != "final_oos"
        or evaluation.get("evaluation_passes") != 1
        or not isinstance(metrics, Mapping)
        or not all(isinstance(value, (int, float)) and math.isfinite(float(value)) for value in metrics.values())
    ):
        raise ValueError("candidate training/OOS evidence is incomplete or non-finite")
    source_id = candidate.get("source_manifest_id")
    source_record, source = _manifest_record(store, str(source_id), "shared_ml_rl_dataset")
    if record.get("source_manifest_id") != source_id or source_record["manifest_id"] != source_id:
        raise ValueError("candidate/source manifest linkage is inconsistent")
    if (
        source.get("symbol") != candidate.get("symbol")
        or source.get("timeframe") != candidate.get("timeframe")
        or source.get("tenant_id") != candidate.get("tenant_id")
    ):
        raise ValueError("candidate and dataset provenance scope does not match")
    _validate_candidate_source(candidate, source)
    root = _candidate_root()
    _verify_candidate_artifacts(root, candidate_manifest_id, candidate)

    now = _now_utc()
    activation_key = (
        f"shared-rl-activation:{candidate.get('symbol')}:{candidate.get('timeframe')}:{review.idempotency_key.strip()}"
    )
    event = {
        "event_type": "rl_policy_activation",
        "idempotency_key": activation_key,
        "occurred_at": now,
        "available_at": now,
        "dataset_id": source_id,
        "symbol": candidate["symbol"],
        "timeframe": candidate["timeframe"],
        "model_sha256": candidate["artifact"]["sha256"],
        "payload": {
            "action": "activate",
            "serving_state": "production",
            "candidate_manifest_id": candidate_manifest_id,
            "source_manifest_id": source_id,
            "ppo_artifact_sha256": candidate["artifact"]["sha256"],
            "signal_model_sha256": candidate["signal_model"]["sha256"],
            "activation_revision_expected": review.expected_active_manifest_id,
            "approved_by": actor_id.strip(),
            "approval_note": review.approval_note.strip(),
            "review_checklist": {
                "leakage": review.reviewed_leakage,
                "final_oos": review.reviewed_oos,
                "costs_and_risk": review.reviewed_costs_and_risk,
                "live_feed": review.reviewed_live_feed,
            },
        },
    }
    try:
        pointer = store.activate_shared_rl_candidate(
            candidate_manifest_id=candidate_manifest_id,
            source_manifest_id=source_id,
            symbol=candidate["symbol"],
            timeframe=candidate["timeframe"],
            expected_active_manifest_id=review.expected_active_manifest_id,
            event=event,
        )
    except Exception as exc:
        if isinstance(exc, ServingPointerConflict):
            raise ActivationConflict(str(exc)) from exc
        raise
    if pointer.get("active_manifest_id") != candidate_manifest_id:
        raise ActivationConflict("activation request has been superseded by a later policy change")
    return ActivationResult(
        active_manifest_id=str(pointer["active_manifest_id"]),
        source_manifest_id=source_id,
        symbol=candidate["symbol"],
        timeframe=candidate["timeframe"],
        revision=int(pointer["revision"]),
        activation_event_id=pointer.get("activation_event_id"),
    )


def deactivate_shared_policy(
    store: Any,
    symbol: str,
    timeframe: str,
    *,
    expected_active_manifest_id: str,
    actor_id: str,
    idempotency_key: str,
    approval_note: str,
) -> DeactivationResult:
    """Explicitly turn off one active tenant/symbol/timeframe policy."""
    if not actor_id or not actor_id.strip():
        raise ValueError("approving superadmin identity is required")
    if not idempotency_key or len(idempotency_key.strip()) < 8:
        raise ValueError("deactivation idempotency key must contain at least 8 characters")
    if not approval_note or len(approval_note.strip()) < 20:
        raise ValueError("deactivation requires an audit note of at least 20 characters")
    normalized_symbol, normalized_timeframe = symbol.upper(), timeframe.upper()
    candidate_record, candidate = _manifest_record(store, expected_active_manifest_id, "shared_rl_candidate")
    if candidate.get("symbol") != normalized_symbol or candidate.get("timeframe") != normalized_timeframe:
        raise ValueError("deactivation scope does not match the candidate manifest")
    source_id = str(candidate.get("source_manifest_id") or "")
    _manifest_record(store, source_id, "shared_ml_rl_dataset")
    if candidate_record.get("source_manifest_id") != source_id:
        raise ValueError("candidate/source manifest linkage is inconsistent")
    now = _now_utc()
    event_key = f"shared-rl-deactivation:{normalized_symbol}:{normalized_timeframe}:{idempotency_key.strip()}"
    event = {
        "event_type": "rl_policy_activation",
        "idempotency_key": event_key,
        "occurred_at": now,
        "available_at": now,
        "dataset_id": source_id,
        "symbol": normalized_symbol,
        "timeframe": normalized_timeframe,
        "model_sha256": candidate["artifact"]["sha256"],
        "payload": {
            "action": "deactivate",
            "serving_state": "not_serving",
            "candidate_manifest_id": expected_active_manifest_id,
            "source_manifest_id": source_id,
            "activation_revision_expected": expected_active_manifest_id,
            "deactivated_by": actor_id.strip(),
            "approval_note": approval_note.strip(),
        },
    }
    try:
        pointer = store.deactivate_shared_rl_policy(
            candidate_manifest_id=expected_active_manifest_id,
            source_manifest_id=source_id,
            symbol=normalized_symbol,
            timeframe=normalized_timeframe,
            expected_active_manifest_id=expected_active_manifest_id,
            event=event,
        )
    except Exception as exc:
        if isinstance(exc, ServingPointerConflict):
            raise ActivationConflict(str(exc)) from exc
        raise
    return DeactivationResult(
        symbol=normalized_symbol,
        timeframe=normalized_timeframe,
        revision=int(pointer["revision"]),
        deactivation_event_id=pointer.get("activation_event_id"),
        active_manifest_id=pointer.get("active_manifest_id"),
    )


def _timestamp(value: Any, name: str) -> pd.Timestamp:
    stamp = pd.Timestamp(value)
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")
    return stamp.tz_convert("UTC")


def _timeframe_duration(timeframe: str) -> pd.Timedelta:
    value = str(timeframe).strip().upper()
    match = re.fullmatch(r"(?:(\d+)([MHDW])|([MHDW])(\d+))", value)
    if not match:
        raise ValueError(f"unsupported shared PPO timeframe: {timeframe}")
    amount = int(match.group(1) or match.group(4))
    unit = match.group(2) or match.group(3)
    duration = {"M": "minutes", "H": "hours", "D": "days", "W": "weeks"}[unit]
    return pd.Timedelta(**{duration: amount})  # type: ignore[arg-type]


def _bar_available_at(bar: Mapping[str, Any], timeframe: str) -> pd.Timestamp:
    normalized = {str(key).lower(): value for key, value in bar.items()}
    explicit_close = next(
        (
            normalized[key]
            for key in ("close_timestamp", "close_time", "bar_close_timestamp")
            if normalized.get(key) is not None and not pd.isna(normalized[key])
        ),
        None,
    )
    if explicit_close is not None:
        return _timestamp(explicit_close, "bar close timestamp")
    # Source feeds commonly label OHLCV rows with the candle's open time. In
    # the absence of an explicit close timestamp, require the full timeframe
    # to elapse before the row is usable; this fails closed on an in-progress bar.
    return _timestamp(normalized.get("timestamp"), "bar timestamp") + _timeframe_duration(timeframe)


def _build_latest_signal_features(
    candles: Sequence[Mapping[str, Any]],
    signal_meta: Mapping[str, Any],
) -> tuple[pd.DataFrame, pd.Timestamp]:
    if len(candles) < 100:
        raise ValueError("live shared PPO inference requires at least 100 closed OHLCV bars")
    frame = pd.DataFrame([dict(row) for row in candles])
    frame.columns = [str(column).lower() for column in frame.columns]
    if "timestamp" not in frame or frame["timestamp"].isna().any():
        raise ValueError("live OHLCV bars require an explicit timestamp per bar")
    frame["timestamp"] = pd.to_datetime(frame["timestamp"], utc=True, errors="raise")
    frame = frame.sort_values("timestamp", kind="stable")
    if frame["timestamp"].duplicated().any() or not frame["timestamp"].is_monotonic_increasing:
        raise ValueError("live OHLCV timestamps must be unique and increasing")
    frame = frame.set_index("timestamp")
    required = ("open", "high", "low", "close", "volume")
    if any(name not in frame.columns for name in required):
        raise ValueError("live OHLCV bars must include open, high, low, close and volume")
    frame = frame[list(required)].apply(pd.to_numeric, errors="coerce")
    if frame.isna().any().any() or not np.isfinite(frame.to_numpy(dtype=float)).all():
        raise ValueError("live OHLCV values must be finite and numeric")
    from ml.features_extended import build_extended_features

    matrix, _ = build_extended_features(
        frame,
        horizon=int(signal_meta["horizon_bars"]),
        use_filtered_target=True,
        min_move_atr=float(signal_meta["min_move_atr"]),
        drop_unlabelled=False,
    )
    if matrix.empty or pd.Timestamp(matrix.index[-1]).tzinfo is None:
        raise ValueError("live feature builder did not return a timezone-aware latest feature row")
    feature_time = pd.Timestamp(matrix.index[-1]).tz_convert("UTC")
    if feature_time != frame.index[-1]:
        raise ValueError("live feature row is not aligned with the latest closed source bar")
    expected_version = signal_meta.get("feature_set_version")
    observed_version = matrix.attrs.get("feature_set_version")
    if expected_version and observed_version != expected_version:
        raise ValueError("live feature-set version does not match the activated candidate")
    names = signal_meta["feature_names"]
    missing = [name for name in names if name not in matrix.columns]
    if missing:
        raise ValueError("live feature builder is missing trained columns: " + ", ".join(missing[:5]))
    latest = matrix.iloc[[-1]].reindex(columns=names)
    if latest.isna().any().any() or not np.isfinite(latest.to_numpy(dtype=float)).all():
        raise ValueError("live ML signal features contain missing or non-finite values")
    return latest, feature_time


def _market_features(candles: Sequence[Mapping[str, Any]]) -> np.ndarray:
    from research.vector_store import _WINDOW, _compute_features

    if len(candles) < _WINDOW:
        raise ValueError(f"shared PPO market state requires at least {_WINDOW} closed bars")
    frame = pd.DataFrame([dict(row) for row in candles])
    frame.columns = [str(column).lower() for column in frame.columns]
    vector = _compute_features(frame.iloc[-_WINDOW:])
    if vector is None:
        raise ValueError("32-dimensional market feature window is unavailable")
    vector = np.asarray(vector, dtype=np.float32)
    if vector.shape != (32,) or not np.isfinite(vector).all():
        raise ValueError("live market feature contract must be finite and exactly 32-dimensional")
    return vector


def _policy_confidence(model: Any, observation: np.ndarray, action: int) -> float | None:
    try:
        import torch  # type: ignore[import-not-found]

        tensor = model.policy.obs_to_tensor(observation[None])[0]
        with torch.no_grad():
            distribution = model.policy.get_distribution(tensor)
            probability = distribution.distribution.probs.detach().cpu().numpy()[0, action]
        value = float(probability)
        # Unmeasured is absent. The uniform 1/3 this used to return is a prior that
        # reads as a measured confidence, so a failed read reports None.
        return value if math.isfinite(value) and 0 <= value <= 1 else None
    except Exception:
        return None


class SharedRLServingAdapter:
    """Serve only the tenant's current, explicitly activated 38-dimensional PPO."""

    def __init__(
        self,
        store: Any,
        *,
        symbol: str,
        timeframe: str,
        ppo_loader: Callable[[Path, str], Any] | None = None,
        classifier_loader: Callable[[Path, str], Any] | None = None,
    ) -> None:
        if store is None or not getattr(store, "tenant_id", None):
            raise ValueError("serving requires an explicit tenant-scoped experience store")
        if not symbol or not timeframe:
            raise ValueError("serving symbol and timeframe are required")
        self.store = store
        self.symbol = symbol.upper()
        self.timeframe = timeframe.upper()
        self._ppo_loader = ppo_loader or self._load_ppo
        self._classifier_loader = classifier_loader or self._load_classifier
        self._loaded_candidate_id: str | None = None
        self._loaded_revision: int | None = None
        self._model: Any | None = None
        self._classifier: Any | None = None
        self._candidate: dict[str, Any] | None = None
        self._source_manifest_id: str | None = None

    @staticmethod
    def _load_ppo(path: Path, expected_sha256: str) -> Any:
        from stable_baselines3 import PPO  # type: ignore[import-not-found]

        return PPO.load(io.BytesIO(_verify_integrity(path, expected_sha256)))

    @staticmethod
    def _load_classifier(path: Path, expected_sha256: str) -> Any:
        import joblib  # type: ignore[import-untyped]

        return joblib.load(io.BytesIO(_verify_integrity(path, expected_sha256)))

    def _load_active(self) -> tuple[dict[str, Any], int]:
        pointer = self.store.get_serving_pointer(self.symbol, self.timeframe)
        if pointer is None or not pointer.get("active_manifest_id"):
            raise NoActiveSharedPolicy(f"no active shared PPO policy for {self.symbol}/{self.timeframe}")
        candidate_id = pointer["active_manifest_id"]
        revision = int(pointer["revision"])
        if candidate_id == self._loaded_candidate_id and revision == self._loaded_revision:
            assert self._candidate is not None
            return self._candidate, revision
        _, candidate = _manifest_record(self.store, candidate_id, "shared_rl_candidate")
        if (
            candidate.get("symbol") != self.symbol
            or candidate.get("timeframe") != self.timeframe
            or candidate.get("rl_state") != {"version": 2, "dimensions": 38}
        ):
            raise ValueError("active policy does not match this symbol/timeframe/38-dimensional adapter")
        _, ppo_path, signal_path = _verify_candidate_artifacts(_candidate_root(), candidate_id, candidate)
        source_id = candidate.get("source_manifest_id")
        _, source = _manifest_record(self.store, str(source_id), "shared_ml_rl_dataset")
        _validate_candidate_source(candidate, source)
        model = self._ppo_loader(ppo_path, str(candidate["artifact"]["sha256"]))
        observation_space = getattr(model, "observation_space", None)
        action_space = getattr(model, "action_space", None)
        if tuple(getattr(observation_space, "shape", ())) != (38,) or getattr(action_space, "n", None) != 3:
            raise ValueError("loaded PPO artifact is not a 38-observation/3-action policy")
        classifier = self._classifier_loader(signal_path, str(candidate["signal_model"]["sha256"]))
        self._model, self._classifier, self._candidate = model, classifier, candidate
        self._source_manifest_id = str(source_id)
        self._loaded_candidate_id, self._loaded_revision = candidate_id, revision
        return candidate, revision

    def predict(
        self,
        candles: Sequence[Mapping[str, Any]],
        *,
        decision_at: Any,
        position: int,
        unrealized_return: float,
        steps_held: int,
    ) -> SharedRLDecision:
        """Predict one advisory action from closed candles and all 38 state values.

        This returns a recommendation only. Callers remain responsible for their
        existing consensus, kill-switch, risk, sizing, and human approval gates.
        """
        candidate, revision = self._load_active()
        decision_time = _timestamp(decision_at, "decision_at")
        if not candles:
            raise ValueError("live shared PPO inference requires closed OHLCV bars")
        if len(candles) < 100:
            raise ValueError("live shared PPO inference requires at least 100 closed OHLCV bars")
        ordered_candles = sorted(candles, key=lambda row: _timestamp(row.get("timestamp"), "bar timestamp"))
        candle_times = [_timestamp(row.get("timestamp"), "bar timestamp") for row in ordered_candles]
        if any(left == right for left, right in itertools.pairwise(candle_times)):
            raise ValueError("live shared PPO bars contain duplicate timestamps")
        source_time = _timestamp(ordered_candles[-1].get("timestamp"), "closed bar timestamp")
        source_available_at = _bar_available_at(ordered_candles[-1], self.timeframe)
        if decision_time < source_available_at:
            raise ValueError("live decision time precedes the latest source candle's close availability")
        if isinstance(position, bool) or position not in {-1, 0, 1}:
            raise ValueError("position must be -1, 0 or 1")
        upnl = float(unrealized_return)
        if not math.isfinite(upnl):
            raise ValueError("unrealized_return must be finite")
        if isinstance(steps_held, bool) or not isinstance(steps_held, int) or steps_held < 0:
            raise ValueError("steps_held must be a non-negative integer")
        signal_meta = candidate["signal_model"]
        latest_features, feature_time = _build_latest_signal_features(ordered_candles, signal_meta)
        if feature_time != source_time:
            raise ValueError("ML signal is not aligned to the latest closed source candle")
        probabilities = np.asarray(self._classifier.predict_proba(latest_features), dtype=float)  # type: ignore[union-attr, type-var]
        classes = list(getattr(self._classifier, "classes_", [0, 1]))
        if probabilities.ndim != 2 or probabilities.shape[0] != 1 or 1 not in classes:
            raise ValueError("serving classifier did not return a valid positive-class probability")
        probability = float(probabilities[0, classes.index(1)])
        if not math.isfinite(probability) or not 0.0 <= probability <= 1.0:
            raise ValueError("serving ML probability is non-finite or outside [0,1]")
        from ml.shared_learning import normalized_binary_entropy

        uncertainty = normalized_binary_entropy(probability)
        market = _market_features(ordered_candles)
        position_state = np.asarray(
            [float(position), float(np.clip(upnl, -1.0, 1.0)), min(steps_held / 100.0, 1.0)],
            dtype=np.float32,
        )
        ml_state = np.asarray([probability, uncertainty, 1.0], dtype=np.float32)
        observation = np.concatenate([market, position_state, ml_state]).astype(np.float32)
        if observation.shape != (38,) or not np.isfinite(observation).all():
            raise ValueError("assembled shared PPO inference state is not finite 38-dimensional data")
        assert self._model is not None
        action_value, _ = self._model.predict(observation, deterministic=True)
        action = int(np.asarray(action_value).reshape(-1)[0])
        if action not in {0, 1, 2}:
            raise ValueError("PPO returned an action outside the discrete 3-action contract")
        confidence = _policy_confidence(self._model, observation, action)
        source_bar = ordered_candles[-1]
        normalized_source_bar = {str(key).lower(): value for key, value in source_bar.items()}
        source_values = {
            name: float(normalized_source_bar.get(name))
            for name in ("open", "high", "low", "close", "volume")  # type: ignore[arg-type]
        }
        if not np.isfinite(list(source_values.values())).all():
            raise ValueError("latest closed OHLCV source bar is incomplete or non-finite")
        source_bar_sha256 = _sha256_json({"timestamp": source_time.isoformat(), "ohlcv": source_values})
        sample_id = _sha256_bytes(f"{self._source_manifest_id}:{source_bar_sha256}".encode())
        decision_id = _sha256_bytes(
            f"{self.store.tenant_id}:{self.symbol}:{self.timeframe}:{candidate['manifest_id']}:{decision_time.isoformat()}".encode()
        )
        signal_event = self.store.append(
            event_type="live_ml_prediction",
            idempotency_key=f"shared-rl-live-ml:{candidate['manifest_id']}:{sample_id}",
            occurred_at=source_time.to_pydatetime(),
            available_at=source_available_at.to_pydatetime(),
            dataset_id=self._source_manifest_id,
            sample_id=sample_id,
            symbol=self.symbol,
            timeframe=self.timeframe,
            model_sha256=signal_meta["sha256"],
            payload={
                "role": "production_live",
                "source_timestamp": source_time.isoformat(),
                "source_available_at": source_available_at.isoformat(),
                "source_bar_sha256": source_bar_sha256,
                "probability_up": probability,
                "normalized_entropy": uncertainty,
                "candidate_manifest_id": candidate["manifest_id"],
            },
        )
        decision_event = self.store.append(
            event_type="rl_serving_decision",
            idempotency_key=f"shared-rl-live-decision:{decision_id}",
            occurred_at=decision_time.to_pydatetime(),
            available_at=decision_time.to_pydatetime(),
            decision_id=decision_id,
            parent_event_id=signal_event.event_id,
            dataset_id=self._source_manifest_id,
            sample_id=sample_id,
            symbol=self.symbol,
            timeframe=self.timeframe,
            model_sha256=candidate["artifact"]["sha256"],
            payload={
                "candidate_manifest_id": candidate["manifest_id"],
                "activation_revision": revision,
                "observation_dimensions": 38,
                "state": [float(value) for value in observation],
                "action": action,
                "action_name": ("HOLD", "BUY", "SELL")[action],
                "confidence": confidence,
                "recommendation_only": True,
                "source_timestamp": source_time.isoformat(),
                "source_available_at": source_available_at.isoformat(),
                "decision_timestamp": decision_time.isoformat(),
                "probability_up": probability,
                "uncertainty": uncertainty,
            },
        )
        return SharedRLDecision(
            action=action,
            action_name=("HOLD", "BUY", "SELL")[action],
            confidence=confidence,
            observation=observation,
            probability_up=probability,
            uncertainty=uncertainty,
            source_timestamp=source_time,
            source_available_at=source_available_at,
            decision_timestamp=decision_time,
            candidate_manifest_id=candidate["manifest_id"],
            source_manifest_id=str(self._source_manifest_id),
            prediction_event_id=signal_event.event_id,
            decision_event_id=decision_event.event_id,
            activation_revision=revision,
        )


__all__ = [
    "ActivationConflict",
    "ActivationResult",
    "ActivationReview",
    "NoActiveSharedPolicy",
    "SharedRLDecision",
    "SharedRLServingAdapter",
    "activate_shared_candidate",
]
