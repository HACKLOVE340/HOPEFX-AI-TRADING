#!/usr/bin/env python3
"""Fail-closed validator for candidate RL OOF evidence.

Checks a records file (JSONL, written by generate_rl_oof_predictions.py) and its
manifest. It emits a machine-readable report and a list of human-readable reasons.

Status is one of:
  pass                  every check passed
  pass_with_warnings    every hard check passed; warnings are listed
  fail                  at least one hard check failed (candidate is blocked)
  blocked               the inputs could not be read or verified (no evidence)

Exit codes: 0 pass / pass_with_warnings, 1 fail, 2 blocked. A missing report is
"blocked", never "probably okay": the caller must treat a non-zero exit or a
missing output file as a refusal.

Thresholds come from a JSON config (--config), not from this file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

REQUIRED_KEYS = (
    "schema",
    "candidate_only",
    "symbol",
    "timeframe",
    "sample_id",
    "source_timestamp",
    "decision_timestamp",
    "available_at",
    "reward_end_timestamp",
    "probability",
    "normalized_entropy",
    "fold_id",
    "model_sha256",
    "dataset_id",
)
BAR_LENGTH_SECONDS = {"M1": 60, "M5": 300, "M15": 900, "H1": 3600, "H4": 14400, "D1": 86400}
FORBIDDEN_FEATURE_TOKENS = (
    "label",
    "target",
    "future",
    "forward",
    "fwd_",
    "reward",
    "pnl",
    "exit_price",
    "lookahead",
    "y_true",
)

DEFAULT_CONFIG: dict[str, Any] = {
    "min_folds": 5,
    "min_records": 100,
    "max_records_without_folds": 0,
    "allowed_status_values": ["pass", "pass_with_warnings", "fail", "blocked"],
}


class Blocked(RuntimeError):
    """Inputs cannot be verified. The report becomes status 'blocked'."""


def _parse(value: Any, name: str, sample: str, failures: list[str]) -> datetime | None:
    if not isinstance(value, str):
        failures.append(f"{sample}: {name} missing or not a string")
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        failures.append(f"{sample}: {name} is not an ISO timestamp: {value!r}")
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        failures.append(f"{sample}: {name} is a naive timestamp: {value}")
        return None
    return parsed


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate(records_path: Path, manifest_path: Path, config: dict[str, Any]) -> dict[str, Any]:
    if not records_path.is_file() or not manifest_path.is_file():
        raise Blocked(f"missing input: {records_path if not records_path.is_file() else manifest_path}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise Blocked(f"manifest unreadable: {exc}") from exc
    if manifest.get("records_file") and manifest["records_file"] != records_path.name:
        raise Blocked(f"manifest names {manifest['records_file']!r}, got {records_path.name!r}")
    if manifest.get("records_sha256") and manifest["records_sha256"] != _file_sha256(records_path):
        raise Blocked("records file checksum does not match the manifest")

    failures: list[str] = []
    warnings: list[str] = []
    records: list[dict[str, Any]] = []
    for lineno, line in enumerate(records_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError as exc:
            failures.append(f"line {lineno}: not valid JSON ({exc})")

    if manifest.get("candidate_only") is not True:
        failures.append("manifest is not candidate_only")
    if manifest.get("promotion_state") != "candidate_requires_review":
        failures.append(
            f"manifest promotion_state is {manifest.get('promotion_state')!r}, expected candidate_requires_review"
        )

    final_oos = _parse(manifest.get("final_oos_start"), "final_oos_start", "manifest", failures)
    if final_oos is None:
        raise Blocked("manifest has no usable final_oos_start; cannot check holdout leakage")
    timeframe = manifest.get("timeframe")
    bar_seconds = BAR_LENGTH_SECONDS.get(timeframe)
    if bar_seconds is None:
        failures.append(f"unknown timeframe {timeframe!r}; cannot check bar-close availability")

    feature_names = manifest.get("feature_names") or []
    if not feature_names:
        failures.append("no feature names in manifest: feature leakage cannot be checked (fail closed)")
    for name in feature_names:
        lowered = str(name).lower()
        if any(token in lowered for token in FORBIDDEN_FEATURE_TOKENS):
            failures.append(f"feature {name!r} looks like a future or label quantity")

    known_models = set(manifest.get("model_sha256s") or [])
    seen_samples: set[str] = set()
    seen_decisions: set[str] = set()
    prior_decision: datetime | None = None
    folds: set[Any] = set()
    source_before_close = 0
    for record in records:
        sample = str(record.get("sample_id", "?"))
        for key in REQUIRED_KEYS:
            if record.get(key) in (None, ""):
                failures.append(f"{sample}: required field {key} is missing")
        if record.get("candidate_only") is not True:
            failures.append(f"{sample}: record is not candidate_only")
        probability = record.get("probability")
        if not isinstance(probability, (int, float)) or not math.isfinite(probability) or not 0.0 <= probability <= 1.0:
            failures.append(f"{sample}: probability outside [0, 1] or not finite: {probability!r}")
        entropy = record.get("normalized_entropy")
        if isinstance(probability, (int, float)) and 0.0 < probability < 1.0 and isinstance(entropy, (int, float)):
            expected = -(probability * math.log2(probability) + (1 - probability) * math.log2(1 - probability))
            if abs(expected - entropy) > 1e-9:
                failures.append(f"{sample}: normalized_entropy does not match probability")
        if record.get("model_sha256") and known_models and record["model_sha256"] not in known_models:
            failures.append(f"{sample}: model_sha256 is not in the manifest's model list")
        if record.get("fold_id") is None:
            failures.append(f"{sample}: fold provenance (fold_id) is missing")
        else:
            folds.add(record["fold_id"])

        as_of = _parse(record.get("source_timestamp"), "source_timestamp", sample, failures)
        decision = _parse(record.get("decision_timestamp"), "decision_timestamp", sample, failures)
        available = _parse(record.get("available_at"), "available_at", sample, failures)
        reward_end = _parse(record.get("reward_end_timestamp"), "reward_end_timestamp", sample, failures)
        if as_of is None or decision is None or available is None or reward_end is None:
            continue
        if as_of > decision:
            failures.append(f"{sample}: as_of {as_of} is after decision_time {decision}")
        if available > decision:
            failures.append(f"{sample}: available_at {available} is after decision_time {decision}")
        if reward_end <= decision:
            failures.append(f"{sample}: horizon_end {reward_end} is not after decision_time {decision}")
        if reward_end >= final_oos:
            failures.append(f"{sample}: reward window {reward_end} enters the final OOS suffix starting {final_oos}")
        if prior_decision is not None and decision <= prior_decision:
            failures.append(f"{sample}: decision_time {decision} is not strictly after the previous record")
        prior_decision = decision
        key = decision.isoformat()
        if key in seen_decisions:
            failures.append(f"{sample}: duplicate (symbol, timeframe, decision_time) at {key}")
        seen_decisions.add(key)
        if sample in seen_samples:
            failures.append(f"{sample}: duplicate sample_id")
        seen_samples.add(sample)

        source_available = record.get("source_available_at")
        if source_available and bar_seconds:
            sa = _parse(source_available, "source_available_at", sample, failures)
            if sa is not None and (sa - as_of).total_seconds() < bar_seconds:
                source_before_close += 1

    count = len(records)
    if count < int(config["min_records"]):
        failures.append(f"only {count} records; config requires at least {config['min_records']}")
    if len(folds) < int(config["min_folds"]):
        failures.append(f"only {len(folds)} chronological folds; config requires at least {config['min_folds']}")
    if manifest.get("records") is not None and int(manifest["records"]) != count:
        failures.append(f"manifest counts {manifest['records']} records, file has {count}")
    if source_before_close:
        warnings.append(
            f"{source_before_close} source events are stamped available before their bar closed; "
            "the record-level available_at uses the decision time and is not affected, but the source stamp needs fixing"
        )

    status = "fail" if failures else ("pass_with_warnings" if warnings else "pass")
    return {
        "validator": "rl-oof-evidence-v1",
        "status": status,
        "records": count,
        "folds": sorted(folds, key=str),
        "failures": failures,
        "warnings": warnings,
        "config": config,
        "inputs": {"records": records_path.name, "records_sha256": _file_sha256(records_path)},
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--records", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--out", type=Path, help="write the JSON report here")
    args = parser.parse_args(argv)
    config = dict(DEFAULT_CONFIG)
    if args.config:
        try:
            config.update(json.loads(args.config.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError) as exc:
            report = {"validator": "rl-oof-evidence-v1", "status": "blocked", "failures": [f"config unreadable: {exc}"]}
            print(json.dumps(report, indent=2))
            return 2
    try:
        report = validate(args.records, args.manifest, config)
    except Blocked as exc:
        report = {"validator": "rl-oof-evidence-v1", "status": "blocked", "failures": [str(exc)], "warnings": []}
    text = json.dumps(report, indent=2, sort_keys=True, default=str)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    status = report.get("status")
    if status in {"pass", "pass_with_warnings"}:
        return 0
    if status == "fail":
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
