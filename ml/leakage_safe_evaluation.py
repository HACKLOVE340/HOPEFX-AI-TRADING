from __future__ import annotations

"""Leakage-safe, reproducible model evaluation primitives.

This module deliberately has no registry-writing or model-promotion side effects.
It evaluates synthetic/paper fixtures only and refuses incomplete or contaminated
provenance.  The constants below are safety floors; callers cannot relax them.
"""

import csv
import hashlib
import json
import math
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

SCHEMA_VERSION = 1
CALIBRATION_MIN_SAMPLES = 100
CALIBRATION_MAX_ECE = 0.05
CALIBRATION_MAX_BRIER = 0.20
MIN_CANDIDATE_LIFT = 0.0


class EvaluationRefusal(ValueError):
    """Raised when evaluation evidence is absent, contradictory, or unsafe."""


def sha256_file(path: Path) -> str:
    """Hash file bytes in a streaming, reproducible way."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _finite_probability(value: Any, *, field: str) -> float:
    if isinstance(value, bool):
        raise EvaluationRefusal(f"{field} must be a finite probability")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise EvaluationRefusal(f"{field} must be a finite probability") from exc
    if not math.isfinite(result) or not 0.0 <= result <= 1.0:
        raise EvaluationRefusal(f"{field} must be a finite probability in [0, 1]")
    return result


def _parse_timestamp(value: Any) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        parsed = datetime.fromtimestamp(float(value), tz=timezone.utc)
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            raise EvaluationRefusal("timestamp is empty")
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as exc:
            raise EvaluationRefusal(f"timestamp is not ISO-8601: {value!r}") from exc
    else:
        raise EvaluationRefusal("timestamp must be ISO-8601 or epoch seconds")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _rows(rows: Iterable[Mapping[str, Any]], split: str) -> list[dict[str, Any]]:
    result = [dict(row) for row in rows]
    if not result:
        raise EvaluationRefusal(f"{split} split is empty")
    if any(not row for row in result):
        raise EvaluationRefusal(f"{split} split contains an empty row")
    return result


@dataclass(frozen=True)
class DatasetManifest:
    dataset_id: str
    source: str
    sha256: str
    rows: int
    feature_columns: tuple[str, ...]
    label_column: str
    timestamp_column: str
    bar_interval_seconds: int
    target_horizon_bars: int


@dataclass(frozen=True)
class ContaminationReport:
    passed: bool
    issues: tuple[str, ...]
    split_rows: dict[str, int]


@dataclass(frozen=True)
class CalibrationReport:
    passed: bool
    samples: int
    expected_calibration_error: float | None
    brier_score: float | None
    reason: str


@dataclass(frozen=True)
class ModelComparison:
    passed: bool
    candidate_accuracy: float | None
    champion_accuracy: float | None
    majority_accuracy: float | None
    candidate_lift_over_champion: float | None
    candidate_lift_over_majority: float | None
    reason: str


@dataclass(frozen=True)
class EvaluationResult:
    status: str
    dataset: DatasetManifest
    contamination: ContaminationReport
    calibration: CalibrationReport
    comparison: ModelComparison
    authoritative_baselines: dict[str, float]
    promotion_decision: str
    reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def dataset_manifest(
    path: Path,
    *,
    dataset_id: str,
    rows: int,
    feature_columns: Sequence[str],
    label_column: str,
    timestamp_column: str,
    bar_interval_seconds: int,
    target_horizon_bars: int,
) -> DatasetManifest:
    if not dataset_id or not path.is_file():
        raise EvaluationRefusal("dataset identity and an existing dataset file are required")
    if not isinstance(bar_interval_seconds, int) or isinstance(bar_interval_seconds, bool) or bar_interval_seconds <= 0:
        raise EvaluationRefusal("bar_interval_seconds must be a positive integer")
    if not isinstance(target_horizon_bars, int) or isinstance(target_horizon_bars, bool) or target_horizon_bars <= 0:
        raise EvaluationRefusal("target_horizon_bars must be a positive integer")
    if rows <= 0 or not feature_columns or not label_column or not timestamp_column:
        raise EvaluationRefusal("dataset row count, feature, label, and timestamp provenance are required")
    return DatasetManifest(
        dataset_id=dataset_id,
        source=str(path),
        sha256=sha256_file(path),
        rows=rows,
        feature_columns=tuple(feature_columns),
        label_column=label_column,
        timestamp_column=timestamp_column,
        bar_interval_seconds=bar_interval_seconds,
        target_horizon_bars=target_horizon_bars,
    )


def detect_contamination(
    splits: Mapping[str, Sequence[Mapping[str, Any]]],
    manifest: DatasetManifest,
    *,
    row_id_column: str = "row_id",
) -> ContaminationReport:
    """Check split boundaries, duplicate identities, and future-label features."""
    issues: list[str] = []
    normalized = {name: _rows(rows, name) for name, rows in splits.items()}
    required = ("train", "calibration", "held_out")
    for name in required:
        if name not in normalized:
            issues.append(f"missing required split: {name}")
    if "hidden" in normalized and not normalized["hidden"]:
        issues.append("hidden split is empty")

    future_tokens = ("label", "target", "future", "outcome", "return", "close_t+")
    for feature in manifest.feature_columns:
        lowered = feature.lower()
        if any(token in lowered for token in future_tokens):
            issues.append(f"feature appears to contain future/label information: {feature}")

    seen_ids: dict[Any, str] = {}
    seen_timestamps: dict[datetime, str] = {}
    split_times: dict[str, list[datetime]] = {}
    for split_name, rows in normalized.items():
        times: list[datetime] = []
        for row in rows:
            if manifest.label_column not in row:
                issues.append(f"{split_name} row lacks label column {manifest.label_column}")
            if manifest.timestamp_column not in row:
                issues.append(f"{split_name} row lacks timestamp column {manifest.timestamp_column}")
                continue
            try:
                timestamp = _parse_timestamp(row[manifest.timestamp_column])
            except EvaluationRefusal as exc:
                issues.append(f"{split_name}: {exc}")
                continue
            times.append(timestamp)
            prior_split = seen_timestamps.get(timestamp)
            if prior_split is not None:
                issues.append(f"timestamp overlap across {prior_split} and {split_name}: {timestamp.isoformat()}")
            seen_timestamps[timestamp] = split_name
            if row_id_column in row:
                row_id = row[row_id_column]
                prior_id_split = seen_ids.get(row_id)
                if prior_id_split is not None:
                    issues.append(f"row_id overlap across {prior_id_split} and {split_name}: {row_id!r}")
                seen_ids[row_id] = split_name
        if times != sorted(times):
            issues.append(f"{split_name} timestamps are not sorted")
        split_times[split_name] = times

    for left, right in (("train", "calibration"), ("calibration", "held_out"), ("held_out", "hidden")):
        if left in split_times and right in split_times and split_times[left] and split_times[right]:
            boundary = split_times[left][-1] + timedelta(
                seconds=manifest.bar_interval_seconds * manifest.target_horizon_bars
            )
            if boundary >= split_times[right][0]:
                issues.append(
                    f"purge gap missing between {left} and {right} for horizon {manifest.target_horizon_bars}"
                )

    return ContaminationReport(
        passed=not issues,
        issues=tuple(dict.fromkeys(issues)),
        split_rows={name: len(rows) for name, rows in normalized.items()},
    )


def authoritative_baselines(labels: Sequence[Any]) -> dict[str, float]:
    if not labels:
        raise EvaluationRefusal("cannot compute baselines for an empty label window")
    binary: list[int] = []
    for value in labels:
        if value not in (0, 1, False, True):
            raise EvaluationRefusal("labels must be binary 0/1")
        binary.append(int(value))
    positives = sum(binary)
    n = len(binary)
    return {
        "always_positive_accuracy": positives / n,
        "always_negative_accuracy": (n - positives) / n,
        "majority_accuracy": max(positives, n - positives) / n,
    }


def _accuracy(labels: Sequence[Any], probabilities: Sequence[Any]) -> float:
    if len(labels) != len(probabilities) or not labels:
        raise EvaluationRefusal("labels and probabilities must be non-empty and equal length")
    hits = 0
    for label, probability in zip(labels, probabilities, strict=False):
        if label not in (0, 1, False, True):
            raise EvaluationRefusal("labels must be binary 0/1")
        hits += int((int(_finite_probability(probability, field="probability") >= 0.5)) == int(label))
    return hits / len(labels)


def calibration_report(labels: Sequence[Any], probabilities: Sequence[Any], *, bins: int = 10) -> CalibrationReport:
    if len(labels) != len(probabilities) or len(labels) < CALIBRATION_MIN_SAMPLES:
        return CalibrationReport(
            False, len(labels), None, None, f"at least {CALIBRATION_MIN_SAMPLES} calibration samples are required"
        )
    if bins < 2 or bins > 20:
        raise EvaluationRefusal("calibration bins must be between 2 and 20")
    probs = [_finite_probability(value, field="calibration probability") for value in probabilities]
    binary = [int(value) for value in labels]
    bucket_values: list[list[tuple[float, int]]] = [[] for _ in range(bins)]
    for probability, label in zip(probs, binary, strict=False):
        bucket_index = min(int(probability * bins), bins - 1)
        bucket_values[bucket_index].append((probability, label))
    ece = 0.0
    for bucket_items in bucket_values:
        if bucket_items:
            ece += (
                len(bucket_items)
                / len(binary)
                * abs(
                    sum(p for p, _ in bucket_items) / len(bucket_items)
                    - sum(y for _, y in bucket_items) / len(bucket_items)
                )
            )
    brier = sum((probability - label) ** 2 for probability, label in zip(probs, binary, strict=False)) / len(binary)
    passed = ece <= CALIBRATION_MAX_ECE and brier <= CALIBRATION_MAX_BRIER
    reason = (
        "calibration floors passed"
        if passed
        else f"calibration floor failed (ECE <= {CALIBRATION_MAX_ECE}, Brier <= {CALIBRATION_MAX_BRIER})"
    )
    return CalibrationReport(passed, len(binary), ece, brier, reason)


def compare_candidate_champion(
    labels: Sequence[Any],
    candidate_probabilities: Sequence[Any],
    champion_probabilities: Sequence[Any],
    *,
    candidate_state: str,
) -> ModelComparison:
    baselines = authoritative_baselines(labels)
    if candidate_state.lower() != "candidate":
        return ModelComparison(
            False,
            None,
            None,
            baselines["majority_accuracy"],
            None,
            None,
            f"candidate state {candidate_state!r} cannot be evaluated for promotion",
        )
    candidate_accuracy = _accuracy(labels, candidate_probabilities)
    champion_accuracy = _accuracy(labels, champion_probabilities)
    lift_champion = candidate_accuracy - champion_accuracy
    lift_majority = candidate_accuracy - baselines["majority_accuracy"]
    passed = lift_champion > MIN_CANDIDATE_LIFT and lift_majority > MIN_CANDIDATE_LIFT
    reason = (
        "candidate strictly beats champion and majority baseline"
        if passed
        else "candidate does not strictly beat champion and majority baseline"
    )
    return ModelComparison(
        passed,
        candidate_accuracy,
        champion_accuracy,
        baselines["majority_accuracy"],
        lift_champion,
        lift_majority,
        reason,
    )


def evaluate_splits(
    path: Path,
    *,
    dataset_id: str,
    splits: Mapping[str, Sequence[Mapping[str, Any]]],
    feature_columns: Sequence[str],
    label_column: str,
    timestamp_column: str,
    bar_interval_seconds: int,
    target_horizon_bars: int,
    calibration_probabilities: Sequence[Any],
    candidate_probabilities: Sequence[Any],
    champion_probabilities: Sequence[Any],
    candidate_state: str = "candidate",
) -> EvaluationResult:
    row_count = sum(len(rows) for rows in splits.values())
    manifest = dataset_manifest(
        path,
        dataset_id=dataset_id,
        rows=row_count,
        feature_columns=feature_columns,
        label_column=label_column,
        timestamp_column=timestamp_column,
        bar_interval_seconds=bar_interval_seconds,
        target_horizon_bars=target_horizon_bars,
    )
    contamination = detect_contamination(splits, manifest)
    calibration_rows = _rows(splits.get("calibration", ()), "calibration")
    held_out = _rows(splits.get("held_out", ()), "held_out")
    calibration_labels = [row[label_column] for row in calibration_rows]
    labels = [row[label_column] for row in held_out]
    baselines = authoritative_baselines(labels)
    calibration = calibration_report(calibration_labels, calibration_probabilities)
    comparison = compare_candidate_champion(
        labels, candidate_probabilities, champion_probabilities, candidate_state=candidate_state
    )
    reasons = list(contamination.issues)
    if not calibration.passed:
        reasons.append(calibration.reason)
    if not comparison.passed:
        reasons.append(comparison.reason)
    status = "passed" if not reasons else "refused"
    return EvaluationResult(
        status,
        manifest,
        contamination,
        calibration,
        comparison,
        baselines,
        "not_promoted",
        tuple(dict.fromkeys(reasons)),
    )


def load_fixture(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EvaluationRefusal(f"fixture cannot be read: {path}") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") != SCHEMA_VERSION:
        raise EvaluationRefusal("fixture schema_version is unsupported")
    if not isinstance(payload.get("splits"), dict):
        raise EvaluationRefusal("fixture must contain split rows")
    return payload


def load_rows(path: Path) -> list[dict[str, Any]]:
    """Load CSV or JSON rows for callers that need a hash-bound source."""
    if path.suffix.lower() == ".json":
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, list) or not all(isinstance(item, dict) for item in payload):
            raise EvaluationRefusal("JSON dataset must be a list of objects")
        return [dict(item) for item in payload]
    with path.open(newline="", encoding="utf-8") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


__all__ = [
    "CALIBRATION_MAX_BRIER",
    "CALIBRATION_MAX_ECE",
    "CALIBRATION_MIN_SAMPLES",
    "ContaminationReport",
    "DatasetManifest",
    "EvaluationRefusal",
    "EvaluationResult",
    "ModelComparison",
    "authoritative_baselines",
    "calibration_report",
    "compare_candidate_champion",
    "detect_contamination",
    "evaluate_splits",
    "load_fixture",
    "load_rows",
    "sha256_file",
]
