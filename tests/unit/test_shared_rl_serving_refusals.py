"""Refusal paths of the shared-RL serving boundary.

Each test names one check that must refuse. A check that stopped refusing would
let a tampered, mis-scoped or unmeasured policy reach a live decision.
"""

from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from ml import shared_serving as ss

# ── manifest identity ───────────────────────────────────────────────────────


class _Store:
    tenant_id = "tenant-a"

    def __init__(self, record):
        self._record = record

    def get_manifest(self, manifest_id):
        return self._record


def _manifest_body(**overrides):
    body = {"manifest_type": "shared_rl_candidate", "tenant_id": "tenant-a", "symbol": "XAUUSD"}
    body.update(overrides)
    return body


def _record_for(body: dict, *, manifest_type="shared_rl_candidate", tenant="tenant-a") -> dict:
    manifest_id = ss._sha256_json(body)
    manifest = dict(body, manifest_id=manifest_id)
    return {
        "manifest_type": manifest_type,
        "tenant_id": tenant,
        "manifest": manifest,
        "manifest_sha256": manifest_id,
    }


def test_manifest_of_another_type_is_refused():
    record = _record_for(_manifest_body(), manifest_type="shared_ml_rl_dataset")
    with pytest.raises(ValueError, match="manifest not found"):
        ss._manifest_record(_Store(record), "anything", "shared_rl_candidate")


def test_manifest_without_a_dict_body_is_refused():
    record = {"manifest_type": "shared_rl_candidate", "tenant_id": "tenant-a", "manifest": "oops"}
    with pytest.raises(ValueError, match="identity is invalid"):
        ss._manifest_record(_Store(record), "anything", "shared_rl_candidate")


def test_manifest_from_another_tenant_is_refused():
    record = _record_for(_manifest_body(), tenant="tenant-b")
    with pytest.raises(ValueError, match="outside the active tenant"):
        ss._manifest_record(_Store(record), record["manifest"]["manifest_id"], "shared_rl_candidate")


def test_manifest_whose_checksum_no_longer_matches_is_refused():
    record = _record_for(_manifest_body())
    record["manifest"]["symbol"] = "EURUSD"  # body changed after its id was minted
    with pytest.raises(ValueError, match="checksum is invalid"):
        ss._manifest_record(_Store(record), record["manifest"]["manifest_id"], "shared_rl_candidate")


def test_a_valid_manifest_is_returned():
    record = _record_for(_manifest_body())
    got_record, manifest = ss._manifest_record(_Store(record), record["manifest"]["manifest_id"], "shared_rl_candidate")
    assert manifest["symbol"] == "XAUUSD"
    assert got_record is record


# ── artifact paths ──────────────────────────────────────────────────────────


def _manifest_with_paths(ppo_rel: str, signal_rel: str) -> dict:
    return {"artifact": {"relative_path": ppo_rel}, "signal_model": {"relative_path": signal_rel}}


def test_absolute_artifact_path_is_refused(tmp_path):
    with pytest.raises(ValueError, match="must be relative"):
        ss._candidate_paths(tmp_path, _manifest_with_paths("/etc/passwd", "s.joblib"))


def test_parent_traversal_is_refused(tmp_path):
    with pytest.raises(ValueError, match="escapes"):
        ss._candidate_paths(tmp_path, _manifest_with_paths("../ppo.zip", "s.joblib"))


def test_missing_artifact_metadata_is_refused(tmp_path):
    with pytest.raises(ValueError, match="missing its PPO or ML"):
        ss._candidate_paths(tmp_path, {"artifact": {}})


def test_artifacts_outside_one_directory_are_refused(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "a" / "ppo.zip").write_bytes(b"x")
    (tmp_path / "b" / "signal.joblib").write_bytes(b"y")
    with pytest.raises(ValueError, match="share one immutable candidate directory"):
        ss._candidate_paths(tmp_path, _manifest_with_paths("a/ppo.zip", "b/signal.joblib"))


def test_absent_artifact_file_is_refused(tmp_path):
    with pytest.raises(FileNotFoundError):
        ss._candidate_paths(tmp_path, _manifest_with_paths("ppo.zip", "signal.joblib"))


# ── artifact checksums and feature ordering ─────────────────────────────────


def _candidate_on_disk(tmp_path, *, ppo=b"ppo-bytes", signal=b"signal-bytes", names=("f1", "f2")):
    candidate_dir = tmp_path / "cand"
    candidate_dir.mkdir()
    (candidate_dir / "ppo.zip").write_bytes(ppo)
    (candidate_dir / "signal.joblib").write_bytes(signal)
    names = list(names)
    manifest = {
        "manifest_type": "shared_rl_candidate",
        "artifact": {
            "relative_path": "cand/ppo.zip",
            "sha256": hashlib.sha256(ppo).hexdigest(),
        },
        "signal_model": {
            "relative_path": "cand/signal.joblib",
            "sha256": hashlib.sha256(signal).hexdigest(),
            "feature_names": names,
            "feature_names_sha256": ss._sha256_json(names),
        },
    }
    manifest["manifest_id"] = "cid"
    (candidate_dir / "candidate_manifest.json").write_text(json.dumps(manifest))
    checksums = {
        "ppo.zip": hashlib.sha256(ppo).hexdigest(),
        "signal.joblib": hashlib.sha256(signal).hexdigest(),
    }
    (candidate_dir / "model_checksums.json").write_text(json.dumps(checksums))
    return tmp_path, manifest


def test_a_consistent_candidate_verifies(tmp_path):
    root, manifest = _candidate_on_disk(tmp_path)
    candidate_dir, ppo_path, signal_path = ss._verify_candidate_artifacts(root, "cid", manifest)
    assert ppo_path.name == "ppo.zip" and signal_path.name == "signal.joblib"


def test_missing_sidecar_manifest_is_refused(tmp_path):
    root, manifest = _candidate_on_disk(tmp_path)
    (root / "cand" / "candidate_manifest.json").unlink()
    with pytest.raises(ValueError, match="sidecar manifest is absent"):
        ss._verify_candidate_artifacts(root, "cid", manifest)


def test_sidecar_that_differs_from_the_tenant_manifest_is_refused(tmp_path):
    root, manifest = _candidate_on_disk(tmp_path)
    tampered = dict(manifest, manifest_id="cid", note="edited")
    (root / "cand" / "candidate_manifest.json").write_text(json.dumps(tampered))
    with pytest.raises(ValueError, match="does not match its immutable"):
        ss._verify_candidate_artifacts(root, "cid", manifest)


def test_missing_checksum_baseline_is_refused(tmp_path):
    root, manifest = _candidate_on_disk(tmp_path)
    (root / "cand" / "model_checksums.json").unlink()
    with pytest.raises(ValueError, match="checksum file is absent"):
        ss._verify_candidate_artifacts(root, "cid", manifest)


def test_artifact_bytes_that_differ_from_the_manifest_are_refused(tmp_path):
    root, manifest = _candidate_on_disk(tmp_path)
    (root / "cand" / "ppo.zip").write_bytes(b"swapped")
    with pytest.raises(ValueError, match="checksum mismatch: ppo.zip"):
        ss._verify_candidate_artifacts(root, "cid", manifest)


def test_artifact_missing_from_the_baseline_is_refused(tmp_path):
    root, manifest = _candidate_on_disk(tmp_path)
    (root / "cand" / "model_checksums.json").write_text(json.dumps({"ppo.zip": "x" * 64}))
    with pytest.raises(ValueError, match="absent from the checksum baseline"):
        ss._verify_candidate_artifacts(root, "cid", manifest)


def test_duplicate_feature_names_are_refused(tmp_path):
    root, manifest = _candidate_on_disk(tmp_path, names=("f1", "f1"))
    with pytest.raises(ValueError, match="feature ordering is invalid"):
        ss._verify_candidate_artifacts(root, "cid", manifest)


# ── timeframe, timestamps and bar availability ──────────────────────────────


@pytest.mark.parametrize(
    ("timeframe", "minutes"),
    [("H1", 60), ("1H", 60), ("M15", 15), ("15M", 15), ("D1", 1440)],
)
def test_supported_timeframes_map_to_their_duration(timeframe, minutes):
    assert ss._timeframe_duration(timeframe) == pd.Timedelta(minutes=minutes)


@pytest.mark.parametrize("timeframe", ["", "hourly", "H", "5X"])
def test_unsupported_timeframe_is_refused(timeframe):
    with pytest.raises(ValueError, match="unsupported shared PPO timeframe"):
        ss._timeframe_duration(timeframe)


def test_naive_timestamp_is_refused():
    with pytest.raises(ValueError, match="must be timezone-aware"):
        ss._timestamp("2026-10-22 10:00:00", "decision_at")


def test_aware_timestamp_is_converted_to_utc():
    stamp = ss._timestamp("2026-10-22T11:00:00+01:00", "decision_at")
    assert stamp == pd.Timestamp("2026-10-22T10:00:00", tz="UTC")


def test_explicit_close_timestamp_is_used():
    bar = {"timestamp": "2026-10-22T09:00:00Z", "close_time": "2026-10-22T09:59:59Z"}
    assert ss._bar_available_at(bar, "H1") == pd.Timestamp("2026-10-22T09:59:59Z")


def test_bar_without_close_becomes_available_after_its_timeframe():
    bar = {"timestamp": "2026-10-22T09:00:00Z", "close_time": None}
    assert ss._bar_available_at(bar, "H1") == pd.Timestamp("2026-10-22T10:00:00Z")


# ── feature and confidence refusals ─────────────────────────────────────────


def test_market_features_refuse_too_few_bars():
    candles = [{"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1.0}] * 3
    with pytest.raises(ValueError, match="requires at least"):
        ss._market_features(candles)


def test_signal_features_refuse_too_few_bars():
    candles = [{"timestamp": "2026-10-22T09:00:00Z", "close": 1.0}] * 10
    with pytest.raises(ValueError, match="at least 100 closed"):
        ss._build_latest_signal_features(candles, {"feature_names": ["f"]})


def test_policy_confidence_is_absent_when_the_model_cannot_be_read():
    broken = SimpleNamespace()  # no policy attribute at all
    assert ss._policy_confidence(broken, np.zeros(38, dtype=np.float32), 1) is None


def test_decision_confidence_is_nullable_in_the_contract():
    decision_fields = {f for f in ss.SharedRLDecision.__dataclass_fields__}
    assert "confidence" in decision_fields
    hint = ss.SharedRLDecision.__annotations__["confidence"]
    assert "None" in str(hint)


# ── activation and deactivation refuse before any write ─────────────────────


def _review(
    *,
    expected_active_manifest_id: str | None = None,
    idempotency_key: str = "act-001",
    approval_note: str = "Reviewed leakage, final OOS, costs and live feed for this candidate.",
    reviewed_leakage: bool = True,
    reviewed_oos: bool = True,
    reviewed_costs_and_risk: bool = True,
    reviewed_live_feed: bool = True,
) -> ss.ActivationReview:
    return ss.ActivationReview(
        expected_active_manifest_id=expected_active_manifest_id,
        idempotency_key=idempotency_key,
        approval_note=approval_note,
        reviewed_leakage=reviewed_leakage,
        reviewed_oos=reviewed_oos,
        reviewed_costs_and_risk=reviewed_costs_and_risk,
        reviewed_live_feed=reviewed_live_feed,
    )


@pytest.mark.parametrize(
    "field",
    ["reviewed_leakage", "reviewed_oos", "reviewed_costs_and_risk", "reviewed_live_feed"],
)
def test_every_review_item_must_be_explicitly_accepted(field):
    with pytest.raises(ValueError, match="activation requires explicit"):
        ss._validate_review(_review(**{field: False}))


def test_review_without_an_idempotency_key_is_refused():
    with pytest.raises(ValueError, match="idempotency key is required"):
        ss._validate_review(_review(idempotency_key="   "))


def test_review_note_must_say_something():
    with pytest.raises(ValueError, match="at least 20 characters"):
        ss._validate_review(_review(approval_note="ok"))


def test_activation_without_an_approving_actor_is_refused():
    with pytest.raises(ValueError, match="approving superadmin identity"):
        ss.activate_shared_candidate(_Store(None), "cid", actor_id=" ", review=_review())


def test_candidate_already_serving_is_refused_before_any_write():
    body = _manifest_body(
        promotion_state="candidate_requires_review",
        serving_state="serving",
        rl_state={"version": 2, "dimensions": 38},
    )
    record = _record_for(body)
    with pytest.raises(ValueError, match="review-only pre-activation"):
        ss.activate_shared_candidate(
            _Store(record), record["manifest"]["manifest_id"], actor_id="admin-1", review=_review()
        )


def test_candidate_on_the_wrong_observation_contract_is_refused():
    body = _manifest_body(
        promotion_state="candidate_requires_review",
        serving_state="not_serving",
        rl_state={"version": 1, "dimensions": 12},
    )
    record = _record_for(body)
    with pytest.raises(ValueError, match="observation contract"):
        ss.activate_shared_candidate(
            _Store(record), record["manifest"]["manifest_id"], actor_id="admin-1", review=_review()
        )


def test_candidate_without_final_oos_evidence_is_refused():
    body = _manifest_body(
        promotion_state="candidate_requires_review",
        serving_state="not_serving",
        rl_state={"version": 2, "dimensions": 38},
        training={"training_role": "oof", "oof_transitions_persisted": 10},
        evaluation={"role": "in_sample", "evaluation_passes": 1, "metrics": {"sharpe": 1.0}},
    )
    record = _record_for(body)
    with pytest.raises(ValueError, match="training/OOS evidence is incomplete"):
        ss.activate_shared_candidate(
            _Store(record), record["manifest"]["manifest_id"], actor_id="admin-1", review=_review()
        )


def test_deactivation_without_an_approving_actor_is_refused():
    with pytest.raises(ValueError, match="approving superadmin identity"):
        ss.deactivate_shared_policy(
            _Store(None),
            "XAUUSD",
            "H1",
            expected_active_manifest_id="cid",
            actor_id="",
            idempotency_key="deact-1",
            approval_note="Turning the policy off after the review ended.",
        )


def _bars(count: int) -> list[dict]:
    rng = np.random.default_rng(7)
    close = 2000 + np.cumsum(rng.normal(0, 1.0, count))
    start = pd.Timestamp("2026-10-01T00:00:00Z")
    return [
        {
            "timestamp": (start + pd.Timedelta(hours=i)).isoformat(),
            "open": float(c - 0.2),
            "high": float(c + 1.0),
            "low": float(c - 1.0),
            "close": float(c),
            "volume": float(1000 + i),
        }
        for i, c in enumerate(close)
    ]


def test_market_state_is_32_finite_dimensions_over_a_full_window():
    from research.vector_store import _WINDOW

    vector = ss._market_features(_bars(_WINDOW + 40))
    assert vector.shape == (32,)
    assert np.isfinite(vector).all()


def _ohlcv_rows(count: int, **overrides) -> list[dict]:
    rows = _bars(count)
    for row in rows:
        row.update(overrides)
    return rows


_SIGNAL_META = {"horizon_bars": 5, "min_move_atr": 0.5, "feature_names": ["x"]}


def test_signal_features_refuse_a_bar_without_a_timestamp():
    rows = _bars(120)
    rows[10]["timestamp"] = None
    with pytest.raises(ValueError, match="explicit timestamp per bar"):
        ss._build_latest_signal_features(rows, _SIGNAL_META)


def test_signal_features_refuse_duplicate_bar_timestamps():
    rows = _bars(120)
    rows[11]["timestamp"] = rows[10]["timestamp"]
    with pytest.raises(ValueError, match="unique and increasing"):
        ss._build_latest_signal_features(rows, _SIGNAL_META)


def test_signal_features_refuse_a_missing_ohlcv_column():
    rows = [{k: v for k, v in row.items() if k != "volume"} for row in _bars(120)]
    with pytest.raises(ValueError, match="must include open, high, low, close and volume"):
        ss._build_latest_signal_features(rows, _SIGNAL_META)


def test_signal_features_refuse_non_numeric_values():
    rows = _bars(120)
    rows[5]["close"] = "not-a-number"
    with pytest.raises(ValueError, match="finite and numeric"):
        ss._build_latest_signal_features(rows, _SIGNAL_META)
