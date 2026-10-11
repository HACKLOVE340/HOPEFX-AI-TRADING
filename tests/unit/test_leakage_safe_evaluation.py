from __future__ import annotations

import json
from pathlib import Path

import pytest

from ml.leakage_safe_evaluation import (
    CALIBRATION_MAX_ECE,
    CALIBRATION_MIN_SAMPLES,
    EvaluationRefusal,
    authoritative_baselines,
    calibration_report,
    detect_contamination,
    evaluate_splits,
    load_fixture,
    sha256_file,
)

pytestmark = pytest.mark.unit

FIXTURE = Path(__file__).parents[1] / "fixtures" / "leakage_safe" / "synthetic_fixture.json"


def _evaluate(tmp_path: Path, payload: dict) -> object:
    path = tmp_path / "fixture.json"
    path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
    return evaluate_splits(
        path,
        dataset_id=payload["dataset_id"],
        splits=payload["splits"],
        feature_columns=payload["feature_columns"],
        label_column=payload["label_column"],
        timestamp_column=payload["timestamp_column"],
        bar_interval_seconds=payload["bar_interval_seconds"],
        target_horizon_bars=payload["target_horizon_bars"],
        calibration_probabilities=payload["calibration_probabilities"],
        candidate_probabilities=payload["candidate_probabilities"],
        champion_probabilities=payload["champion_probabilities"],
        candidate_state=payload["candidate_state"],
    )


def test_fixture_passes_without_promotion_and_records_hash() -> None:
    payload = load_fixture(FIXTURE)
    result = evaluate_splits(
        FIXTURE,
        dataset_id=payload["dataset_id"],
        splits=payload["splits"],
        feature_columns=payload["feature_columns"],
        label_column=payload["label_column"],
        timestamp_column=payload["timestamp_column"],
        bar_interval_seconds=payload["bar_interval_seconds"],
        target_horizon_bars=payload["target_horizon_bars"],
        calibration_probabilities=payload["calibration_probabilities"],
        candidate_probabilities=payload["candidate_probabilities"],
        champion_probabilities=payload["champion_probabilities"],
        candidate_state=payload["candidate_state"],
    )
    assert result.status == "passed"
    assert result.contamination.passed
    assert result.calibration.passed
    assert result.comparison.passed
    assert result.comparison.candidate_accuracy == 1.0
    assert result.authoritative_baselines["majority_accuracy"] == 0.75
    assert result.dataset.sha256 == sha256_file(FIXTURE)
    assert result.promotion_decision == "not_promoted"


def test_hidden_split_can_be_used_only_as_explicit_held_out_evidence(tmp_path: Path) -> None:
    payload = load_fixture(FIXTURE)
    hidden = payload["splits"]["hidden"]
    splits = {name: rows for name, rows in payload["splits"].items() if name != "hidden"}
    splits["held_out"] = hidden
    result = _evaluate(tmp_path, {**payload, "splits": splits})
    assert result.status == "passed"
    assert result.dataset.rows == 300


def test_hash_changes_when_fixture_bytes_change(tmp_path: Path) -> None:
    copied = tmp_path / "fixture.json"
    copied.write_bytes(FIXTURE.read_bytes())
    before = sha256_file(copied)
    copied.write_bytes(copied.read_bytes() + b"\n")
    assert sha256_file(copied) != before


def test_contamination_defect_injection_rejects_overlap_and_missing_purge_gap() -> None:
    payload = load_fixture(FIXTURE)
    manifest_result = _evaluate(Path("/tmp"), payload)
    manifest = manifest_result.dataset
    splits = {name: [dict(row) for row in rows] for name, rows in payload["splits"].items()}
    splits["calibration"][0]["row_id"] = splits["train"][0]["row_id"]
    splits["calibration"][0]["timestamp"] = splits["train"][-1]["timestamp"]
    report = detect_contamination(splits, manifest)
    assert not report.passed
    assert any("overlap" in issue or "purge gap" in issue for issue in report.issues)


def test_contamination_defect_injection_rejects_future_feature() -> None:
    payload = load_fixture(FIXTURE)
    result = _evaluate(Path("/tmp"), payload)
    manifest = result.dataset
    report = detect_contamination(
        payload["splits"],
        manifest.__class__(
            dataset_id=manifest.dataset_id,
            source=manifest.source,
            sha256=manifest.sha256,
            rows=manifest.rows,
            feature_columns=("future_return",),
            label_column=manifest.label_column,
            timestamp_column=manifest.timestamp_column,
            bar_interval_seconds=manifest.bar_interval_seconds,
            target_horizon_bars=manifest.target_horizon_bars,
        ),
    )
    assert not report.passed
    assert any("future/label" in issue for issue in report.issues)


def test_calibration_floor_refuses_small_or_overconfident_evidence() -> None:
    assert not calibration_report([0] * (CALIBRATION_MIN_SAMPLES - 1), [0.1] * (CALIBRATION_MIN_SAMPLES - 1)).passed
    report = calibration_report([0] * CALIBRATION_MIN_SAMPLES, [0.9] * CALIBRATION_MIN_SAMPLES)
    assert not report.passed
    assert report.expected_calibration_error > CALIBRATION_MAX_ECE


def test_quarantined_candidate_is_never_comparable_for_promotion(tmp_path: Path) -> None:
    payload = load_fixture(FIXTURE)
    result = _evaluate(tmp_path, {**payload, "candidate_state": "quarantined"})
    assert result.status == "refused"
    assert "quarantined" in result.comparison.reason
    assert result.promotion_decision == "not_promoted"


def test_candidate_that_does_not_beat_champion_is_refused(tmp_path: Path) -> None:
    payload = load_fixture(FIXTURE)
    result = _evaluate(tmp_path, {**payload, "candidate_probabilities": payload["champion_probabilities"]})
    assert result.status == "refused"
    assert "strictly beat" in result.comparison.reason


def test_baselines_are_authoritative_and_empty_windows_fail_closed() -> None:
    assert authoritative_baselines([1, 1, 0, 1]) == {
        "always_positive_accuracy": 0.75,
        "always_negative_accuracy": 0.25,
        "majority_accuracy": 0.75,
    }
    with pytest.raises(EvaluationRefusal):
        authoritative_baselines([])
