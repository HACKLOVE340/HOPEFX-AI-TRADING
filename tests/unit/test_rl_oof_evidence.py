"""Candidate RL OOF generator and fail-closed evidence validator (owner plan, 2026-10-25).

The generator is pure over events; the validator reads the generator's files.
Each leakage check is exercised by an injected defect, so a check that cannot fail
is caught here.
"""

from __future__ import annotations

import importlib.util
import json
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


def _load(name: str, relpath: str):
    spec = importlib.util.spec_from_file_location(name, REPO / relpath)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


gen = _load("gen_rl_oof", "scripts/generate_rl_oof_predictions.py")
val = _load("val_rl_oof", "scripts/validate_rl_oof_evidence.py")

START = datetime(2026, 1, 1, tzinfo=timezone.utc)
FINAL_OOS = datetime(2026, 6, 1, tzinfo=timezone.utc)
MODEL = "a" * 64


def _entropy(p: float) -> float:
    return -(p * math.log2(p) + (1 - p) * math.log2(1 - p))


def _event(i: int, *, fold: int | None = None, p: float = 0.6, reward_hours: int = 1) -> dict:
    decision = START + timedelta(hours=i + 1)
    return {
        "sample_id": f"s{i:05d}",
        "occurred_at": (decision - timedelta(hours=1)).isoformat(),
        "available_at": (decision - timedelta(hours=1)).isoformat(),
        "model_sha256": MODEL,
        "evidence_kind": "realized_trades",
        "fold_id": fold if fold is not None else (i % 5) + 1,
        "payload": {
            "role": "oof",
            "probability": p,
            "normalized_entropy": _entropy(p),
            "training_end": (decision - timedelta(hours=2)).isoformat(),
            "decision_timestamp": decision.isoformat(),
            "reward_end_timestamp": (decision + timedelta(hours=reward_hours)).isoformat(),
        },
    }


MANIFEST = {
    "manifest_id": "m-test",
    "source_data_sha256": "b" * 64,
    "split_boundaries": {"final_oos_start": FINAL_OOS.isoformat()},
}


def _write_run(
    tmp: Path, events: list[dict], *, feature_names=("technical_rsi", "ml_probability_up")
) -> tuple[Path, Path]:
    records, summary = gen.build_oof_records(events, manifest=MANIFEST, symbol="XAU_USD", timeframe="H1")
    gen.write_outputs(
        records,
        summary,
        out_dir=tmp,
        manifest=MANIFEST,
        feature_names=list(feature_names),
        model_sha256s=[MODEL],
        symbol="XAU_USD",
        timeframe="H1",
    )
    return tmp / "rl_oof_predictions.jsonl", tmp / "rl_oof_manifest.json"


CONFIG = {"min_folds": 5, "min_records": 20}


def test_clean_run_passes_the_validator(tmp_path: Path) -> None:
    records, manifest = _write_run(tmp_path, [_event(i) for i in range(40)])
    report = val.validate(records, manifest, CONFIG)
    # The fixture mirrors the persisted source stamps (bar open), so the honest
    # result is pass_with_warnings: no hard failure, and the warning is reported.
    assert report["status"] == "pass_with_warnings", report["failures"]
    assert report["failures"] == []
    assert any("stamped available before their bar closed" in w for w in report["warnings"])
    assert report["records"] == 40
    assert len(report["folds"]) == 5


def test_missing_source_timestamps_remain_unknown() -> None:
    event = _event(0)
    event["occurred_at"] = None
    event["available_at"] = "not-a-timestamp"

    records, _ = gen.build_oof_records([event], manifest=MANIFEST, symbol="XAU_USD", timeframe="H1")

    assert records[0]["source_timestamp"] is None
    assert records[0]["source_available_at"] is None


def test_reward_entering_final_oos_is_excluded_by_the_generator() -> None:
    late = [_event(i) for i in range(10)] + [_event(i) for i in range(10, 12)]
    late[-1]["payload"]["reward_end_timestamp"] = (FINAL_OOS + timedelta(hours=1)).isoformat()
    records, summary = gen.build_oof_records(late, manifest=MANIFEST, symbol="XAU_USD", timeframe="H1")
    assert summary["skipped"]["reward_enters_holdout"] == 1
    assert all(datetime.fromisoformat(r["reward_end_timestamp"]) < FINAL_OOS for r in records)


def test_generator_refuses_without_final_oos_boundary() -> None:
    with pytest.raises(gen.GenerationError, match="final_oos_start"):
        gen.build_oof_records([_event(0)], manifest={}, symbol="XAU_USD", timeframe="H1")


def test_generator_refuses_a_corrupt_probability() -> None:
    bad = [_event(0)]
    bad[0]["payload"]["probability"] = 1.5
    with pytest.raises(gen.GenerationError, match="probability"):
        gen.build_oof_records(bad, manifest=MANIFEST, symbol="XAU_USD", timeframe="H1")


def _mutate(tmp_path: Path, mutate) -> dict:
    records_path, manifest_path = _write_run(tmp_path, [_event(i) for i in range(40)])
    lines = records_path.read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines]
    mutate(rows)
    records_path.write_text("\n".join(json.dumps(r, sort_keys=True) for r in rows) + "\n", encoding="utf-8")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    # Keep the checksum honest so only the injected defect is being tested.
    manifest["records_sha256"] = val._file_sha256(records_path)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return val.validate(records_path, manifest_path, CONFIG)


def test_available_after_decision_fails(tmp_path: Path) -> None:
    def mutate(rows):
        rows[5]["available_at"] = (
            datetime.fromisoformat(rows[5]["decision_timestamp"]) + timedelta(minutes=5)
        ).isoformat()

    report = _mutate(tmp_path, mutate)
    assert report["status"] == "fail"
    assert any("available_at" in f and "after decision_time" in f for f in report["failures"])


def test_naive_timestamp_fails(tmp_path: Path) -> None:
    def mutate(rows):
        rows[3]["decision_timestamp"] = rows[3]["decision_timestamp"].replace("+00:00", "")

    report = _mutate(tmp_path, mutate)
    assert report["status"] == "fail"
    assert any("naive" in f for f in report["failures"])


def test_out_of_order_decisions_fail(tmp_path: Path) -> None:
    def mutate(rows):
        rows[10], rows[11] = rows[11], rows[10]

    report = _mutate(tmp_path, mutate)
    assert report["status"] == "fail"
    assert any("not strictly after" in f for f in report["failures"])


def test_probability_out_of_range_fails(tmp_path: Path) -> None:
    def mutate(rows):
        rows[2]["probability"] = 1.2

    report = _mutate(tmp_path, mutate)
    assert report["status"] == "fail"


def test_unknown_model_hash_fails(tmp_path: Path) -> None:
    def mutate(rows):
        rows[4]["model_sha256"] = "c" * 64

    report = _mutate(tmp_path, mutate)
    assert report["status"] == "fail"
    assert any("model_sha256" in f for f in report["failures"])


def test_missing_fold_provenance_fails(tmp_path: Path) -> None:
    def mutate(rows):
        rows[6]["fold_id"] = None

    report = _mutate(tmp_path, mutate)
    assert report["status"] == "fail"
    assert any("fold provenance" in f for f in report["failures"])


def test_too_few_folds_fail(tmp_path: Path) -> None:
    records_path, manifest_path = _write_run(tmp_path, [_event(i, fold=1) for i in range(40)])
    report = val.validate(records_path, manifest_path, CONFIG)
    assert report["status"] == "fail"
    assert any("chronological folds" in f for f in report["failures"])


def test_future_feature_name_fails(tmp_path: Path) -> None:
    records_path, manifest_path = _write_run(
        tmp_path, [_event(i) for i in range(40)], feature_names=("technical_rsi", "future_return_1h")
    )
    report = val.validate(records_path, manifest_path, CONFIG)
    assert report["status"] == "fail"
    assert any("future_return_1h" in f for f in report["failures"])


def test_no_feature_names_fails_closed(tmp_path: Path) -> None:
    records_path, manifest_path = _write_run(tmp_path, [_event(i) for i in range(40)], feature_names=())
    report = val.validate(records_path, manifest_path, CONFIG)
    assert report["status"] == "fail"
    assert any("fail closed" in f for f in report["failures"])


def test_checksum_mismatch_is_blocked_not_passed(tmp_path: Path) -> None:
    records_path, manifest_path = _write_run(tmp_path, [_event(i) for i in range(40)])
    records_path.write_text(records_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(val.Blocked, match="checksum"):
        val.validate(records_path, manifest_path, CONFIG)


def test_missing_report_inputs_are_blocked(tmp_path: Path) -> None:
    code = val.main(["--records", str(tmp_path / "nope.jsonl"), "--manifest", str(tmp_path / "nope.json")])
    assert code == 2


def test_cli_writes_a_machine_readable_report(tmp_path: Path) -> None:
    records_path, manifest_path = _write_run(tmp_path, [_event(i) for i in range(120)])
    out = tmp_path / "report.json"
    code = val.main(["--records", str(records_path), "--manifest", str(manifest_path), "--out", str(out)])
    assert code == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["status"] in ("pass", "pass_with_warnings")
    assert report["validator"] == "rl-oof-evidence-v1"
