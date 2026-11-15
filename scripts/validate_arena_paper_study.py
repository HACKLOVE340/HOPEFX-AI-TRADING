#!/usr/bin/env python3
"""Validate the Arena paper-study evidence boundary.

This validator deliberately does not infer, synthesize, or default missing
execution costs, future targets, vendor evidence, or staging authorization.
It is a readiness gate only; a non-zero result is expected until all evidence
has been supplied through the approved secure workflow.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MIN_POST_OCTOBER_30 = datetime(2026, 10, 31, tzinfo=timezone.utc)
REQUIRED_TARGET_FORMULA = "forward_return = (close[t+h] - open[t+1]) / open[t+1]"

REQUIRED_JSON = {
    "execution costs": "execution-costs.json",
    "vendor evidence": "vendor-evidence.json",
    "session-calendar evidence": "session-calendar-evidence.json",
    "staging evidence": "staging-evidence.json",
}


def load_json(path: Path, label: str, errors: list[str]) -> dict[str, Any] | None:
    if not path.is_file():
        errors.append(f"{label}: missing {path.name}")
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"{label}: invalid JSON ({exc})")
        return None
    if not isinstance(value, dict):
        errors.append(f"{label}: top-level value must be an object")
        return None
    return value


def nonempty(obj: dict[str, Any], keys: tuple[str, ...], label: str, errors: list[str]) -> None:
    missing = [key for key in keys if not obj.get(key)]
    if missing:
        errors.append(f"{label}: missing non-empty fields: {', '.join(missing)}")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_costs(root: Path, errors: list[str]) -> None:
    obj = load_json(root / "execution-costs.json", "execution costs", errors)
    if obj is None:
        return
    if obj.get("simulation_only") is True:
        errors.append("execution costs: simulation-only placeholder cannot satisfy readiness")
    if obj.get("account_specific") is not True:
        errors.append("execution costs: account_specific must be true")
    if obj.get("calibration_status") != "complete":
        errors.append("execution costs: calibration_status must be complete")
    venues = obj.get("venues")
    if not isinstance(venues, list) or not {"Coinbase Exchange", "Dukascopy"}.issubset(venues):
        errors.append("execution costs: calibrated venue coverage must include Coinbase Exchange and Dukascopy")
    nonempty(
        obj,
        ("venue", "account_type", "account_currency", "effective_date", "fee_schedule_source"),
        "execution costs",
        errors,
    )
    fills = obj.get("quote_fill_observations")
    if not isinstance(fills, list) or not fills:
        errors.append("execution costs: quote_fill_observations must be a non-empty list")
    calibration = obj.get("calibration")
    if not isinstance(calibration, dict):
        errors.append("execution costs: calibration object is required")
    elif any(calibration.get(key) is None for key in ("mean_slippage_bps", "p95_slippage_bps", "p99_slippage_bps")):
        errors.append("execution costs: mean/p95/p99 slippage calibration is required")
    observations_by_venue = obj.get("observations_by_venue")
    if not isinstance(observations_by_venue, dict) or any(
        observations_by_venue.get(venue, 0) < 30 for venue in ("Coinbase Exchange", "Dukascopy")
    ):
        errors.append("execution costs: at least 30 quote/fill observations are required for each venue")


def validate_holdout(root: Path, errors: list[str]) -> None:
    path = root / "holdout.csv"
    if not path.is_file():
        errors.append("fresh holdout: missing holdout.csv")
        return
    try:
        with path.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except OSError as exc:
        errors.append(f"fresh holdout: cannot read holdout.csv ({exc})")
        return
    if not rows:
        errors.append("fresh holdout: holdout.csv has no rows")
        return
    fields = set(rows[0])
    required = {"timestamp_utc", "symbol", "source", "timeframe", "target_1_bar", "target_5_bar"}
    missing = required - fields
    if missing:
        errors.append(f"fresh holdout: missing columns: {', '.join(sorted(missing))}")
    metadata = load_json(root / "holdout-metadata.json", "fresh holdout metadata", errors)
    if metadata is not None:
        if metadata.get("selection_status") != "approved":
            errors.append("fresh holdout: selection_status must be approved")
        if metadata.get("base_timeframe") != "D1":
            errors.append("fresh holdout: base_timeframe must be D1")
        if metadata.get("target_horizons_bars") != [1, 5]:
            errors.append("fresh holdout: target_horizons_bars must be [1, 5]")
        nonempty(
            metadata,
            (
                "training_cutoff_utc",
                "holdout_start_utc",
                "holdout_end_utc",
                "previous_oos_end_utc",
                "observation_available_utc",
                "source",
                "raw_sha256",
                "target_formula",
            ),
            "fresh holdout metadata",
            errors,
        )
        if metadata.get("target_formula") != REQUIRED_TARGET_FORMULA:
            errors.append("fresh holdout: target_formula does not match the committed forward-return definition")
        if metadata.get("model_frozen") is not True:
            errors.append("fresh holdout: model_frozen must be true")
        for field in ("training_cutoff_utc", "holdout_start_utc", "previous_oos_end_utc"):
            try:
                timestamp = datetime.fromisoformat(str(metadata[field]).replace("Z", "+00:00"))
                if field in {"training_cutoff_utc", "previous_oos_end_utc"} and timestamp < MIN_POST_OCTOBER_30:
                    errors.append(f"fresh holdout: {field} must be on or after 2026-10-31T00:00:00Z")
                if field == "holdout_start_utc" and timestamp < MIN_POST_OCTOBER_30:
                    errors.append("fresh holdout: holdout_start_utc must be after the October 30 cutoff")
            except (TypeError, ValueError):
                errors.append(f"fresh holdout: invalid {field}")
        try:
            prior_end = datetime.fromisoformat(str(metadata["previous_oos_end_utc"]).replace("Z", "+00:00"))
            first_row = min(datetime.fromisoformat(str(row["timestamp_utc"]).replace("Z", "+00:00")) for row in rows)
            if first_row <= prior_end:
                errors.append("fresh holdout: rows overlap the previous OOS window")
        except (KeyError, TypeError, ValueError):
            errors.append("fresh holdout: overlap check could not be evaluated")
        if metadata.get("h5_target_rows", 0) <= 0:
            errors.append("fresh holdout: h5_target_rows must be positive")
        if metadata.get("leakage_check") is not True:
            errors.append("fresh holdout: leakage_check must be true")


def validate_sources(root: Path, errors: list[str]) -> None:
    manifest_path = root.parents[2] / "approved_sources" / "manifest.json"
    if not manifest_path.is_file():
        errors.append("source validation: committed approved_sources/manifest.json is missing")
    else:
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if not manifest.get("exports"):
                errors.append("source validation: approved source manifest has no exports")
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"source validation: invalid approved source manifest ({exc})")
    for label, filename in (
        ("vendor evidence", "vendor-evidence.json"),
        ("session-calendar evidence", "session-calendar-evidence.json"),
    ):
        obj = load_json(root / filename, label, errors)
        if obj is not None:
            if obj.get("simulation_only") is True:
                errors.append(f"{label}: simulation-only review cannot satisfy readiness")
            nonempty(obj, ("source", "retrieved_at_utc", "evidence_url_or_hash", "verification_method"), label, errors)
            if obj.get("independent_verification") is not True:
                errors.append(f"{label}: independent_verification must be true")
            if not obj.get("independent_reviewer"):
                errors.append(f"{label}: independent_reviewer is required")


def validate_staging(root: Path, errors: list[str]) -> None:
    obj = load_json(root / "staging-evidence.json", "staging evidence", errors)
    if obj is None:
        return
    if obj.get("simulation_only") is True:
        errors.append("staging evidence: simulation-only placeholder cannot satisfy readiness")
    nonempty(
        obj,
        (
            "environment",
            "endpoint",
            "test_identity_reference",
            "authorization_owner",
            "tested_at_utc",
            "test_performed",
        ),
        "staging evidence",
        errors,
    )
    if obj.get("authorization_confirmed") is not True:
        errors.append("staging evidence: authorization_confirmed must be true")
    if obj.get("endpoint_kind") != "authorized-non-production" or obj.get("not_mock") is not True:
        errors.append("staging evidence: an authorized non-production endpoint, not a mock, is required")
    if not obj.get("authorization_source"):
        errors.append("staging evidence: authorization_source is required")
    if str(obj.get("environment", "")).lower() in {"production", "live"}:
        errors.append("staging evidence: production/live environment is not permitted")
    if any(host in str(obj.get("endpoint", "")).lower() for host in ("localhost", "127.0.0.1", "0.0.0.0")):
        errors.append("staging evidence: loopback endpoints are not staging validation")
    if any(secret in json.dumps(obj).lower() for secret in ("api_key", "token", "password", "secret")):
        errors.append("staging evidence: secret-like fields are not permitted")
    if obj.get("live_orders") is True or obj.get("model_promotion") is True:
        errors.append("staging evidence: live orders and model promotion must be false")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("data/dukascopy_cache/arena_paper_study/results-final"))
    args = parser.parse_args()
    root = args.root.resolve()
    errors: list[str] = []
    if not root.is_dir():
        errors.append(f"study result directory is missing: {root}")
    else:
        validate_costs(root, errors)
        validate_holdout(root, errors)
        validate_sources(root, errors)
        validate_staging(root, errors)
    if errors:
        print("ARENA PAPER STUDY: NOT READY")
        for error in errors:
            print(f"- {error}")
        return 1
    print("ARENA PAPER STUDY: READY FOR REVIEW ONLY")
    print("No live orders, production deployment, or model promotion is authorized by this validator.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
