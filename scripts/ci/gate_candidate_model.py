#!/usr/bin/env python3
"""Fail-closed promotion-readiness gate for the candidate produced by this run.

This is intentionally separate from Gate M. Gate M measures whether the general
ML pipeline still beats a simple rule baseline on a pinned dataset. This gate
answers the different question that matters before promotion: did *this exact
candidate* produce fresh, measured OOS skill and pass its trade-level Sharpe
gate?

It never promotes or mutates registry state.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import sys
from pathlib import Path
from typing import Any

# The retrain workflows invoke this gate with `PYTHONPATH: .`; a developer running
# every gate in `scripts/ci/` does not. Without the path the import below raised
# `ModuleNotFoundError: No module named 'ml'` and the gate never reached the
# question it exists to answer — an import error wearing the shape of a refusal.
# Same shape as `scripts/ci/gate_e_dead_files.py`.
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ml.oos_skill import skill_over_base_rate_check
from scripts.ci.model_bundle import (
    INITIAL_SYMBOLS,
    approved_daily_sources,
    validate_candidate_bundle,
)

_REQUIRED_NUMERIC = (
    "oos_accuracy",
    "oos_majority_baseline_accuracy",
    "oos_auc_ci_low",
    "oos_n",
    "feature_count",
)


def _finite_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def evaluate_candidate(candidate_dir: Path) -> tuple[bool, str]:
    candidate_dir = Path(candidate_dir)
    model_path = candidate_dir / "advanced_oos.pkl"
    meta_path = candidate_dir / "advanced_oos_meta.json"

    if not model_path.is_file() or model_path.stat().st_size == 0:
        return False, f"candidate artifact missing or empty: {model_path.name}"
    if not meta_path.is_file() or meta_path.stat().st_size == 0:
        return False, f"candidate metadata missing or empty: {meta_path.name}"

    try:
        meta = json.loads(meta_path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        return False, f"candidate metadata is unreadable: {exc}"
    if not isinstance(meta, dict):
        return False, "candidate metadata must be a JSON object"
    artifact_digest = meta.get("artifact_sha256")
    if not isinstance(artifact_digest, str) or len(artifact_digest) != 64:
        return False, "candidate metadata is missing artifact_sha256"
    try:
        int(artifact_digest, 16)
    except ValueError:
        return False, "candidate metadata artifact_sha256 is malformed"
    calculated_digest = hashlib.sha256()
    with model_path.open("rb") as artifact_file:
        for chunk in iter(lambda: artifact_file.read(1024 * 1024), b""):
            calculated_digest.update(chunk)
    if calculated_digest.hexdigest() != artifact_digest.lower():
        return False, "candidate artifact SHA-256 mismatch"

    missing = [key for key in _REQUIRED_NUMERIC if key not in meta]
    if missing:
        return False, f"candidate metadata missing required fields: {missing}"
    bad = [key for key in _REQUIRED_NUMERIC if not _finite_number(meta.get(key))]
    if bad:
        return False, f"candidate metadata has non-finite/non-numeric fields: {bad}"

    if int(meta["oos_n"]) <= 0:
        return False, "candidate OOS sample count must be positive"
    if int(meta["feature_count"]) <= 0:
        return False, "candidate feature_count must be positive"

    ok, reason = skill_over_base_rate_check(meta)
    if not ok:
        return False, f"base-rate skill gate refused candidate: {reason}"

    sharpe_gate = meta.get("sharpe_gate")
    if not isinstance(sharpe_gate, dict):
        return False, "candidate metadata missing Sharpe gate evidence"
    if sharpe_gate.get("gate_passed") is not True:
        return False, "Sharpe gate refused candidate"

    data_end = meta.get("data_end")
    if not isinstance(data_end, str) or not data_end.strip():
        return False, "candidate metadata missing data_end"
    try:
        data_end_date = dt.date.fromisoformat(data_end[:10])
    except ValueError:
        return False, f"candidate data_end is invalid: {data_end!r}"

    try:
        max_age_days = int(os.getenv("MODEL_MAX_AGE_DAYS", "30"))
    except ValueError:
        return False, "MODEL_MAX_AGE_DAYS must be an integer"
    if max_age_days <= 0:
        return False, f"MODEL_MAX_AGE_DAYS must be > 0; got {max_age_days}"

    age_days = (dt.date.today() - data_end_date).days
    if age_days < 0:
        return False, f"candidate data_end is in the future: {data_end_date}"
    if age_days > max_age_days:
        return (
            False,
            f"stale training data: data_end={data_end_date} age={age_days}d "
            f"> MODEL_MAX_AGE_DAYS={max_age_days}",
        )

    return (
        True,
        "candidate passed artifact, freshness, base-rate-skill and Sharpe gates",
    )


def evaluate_bundle(
    bundle_dir: Path,
    manifest_path: Path,
    *,
    expected_symbols: tuple[str, ...] = INITIAL_SYMBOLS,
) -> tuple[bool, str]:
    """Evaluate every candidate against its approved source and existing readiness gates."""
    try:
        sources = approved_daily_sources(manifest_path, expected_symbols=expected_symbols)
    except (OSError, ValueError) as exc:
        return False, f"approved source validation refused bundle: {exc}"
    source_hashes = {symbol: source.sha256 for symbol, source in sources.items()}
    complete, reason = validate_candidate_bundle(bundle_dir, expected_symbols, source_hashes)
    if not complete:
        return False, reason
    for symbol in expected_symbols:
        candidate_dir = Path(bundle_dir) / symbol.replace("/", "-")
        passed, candidate_reason = evaluate_candidate(candidate_dir)
        if not passed:
            return False, f"{symbol} candidate refused: {candidate_reason}"
    return True, f"all {len(expected_symbols)} candidates passed readiness gates"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--candidate-dir",
        help=(
            "Directory containing advanced_oos.pkl and advanced_oos_meta.json "
            "from this retrain run."
        ),
    )
    mode.add_argument(
        "--bundle-dir",
        help="Root directory containing one isolated candidate directory per symbol.",
    )
    parser.add_argument(
        "--manifest",
        default=str(_REPO_ROOT / "data/approved_sources/manifest.json"),
        help="Approved-source manifest used by multi-symbol bundle validation.",
    )
    args = parser.parse_args()

    if args.bundle_dir:
        ok, reason = evaluate_bundle(Path(args.bundle_dir), Path(args.manifest))
    else:
        ok, reason = evaluate_candidate(Path(args.candidate_dir))
    status = "PASSED" if ok else "BLOCKED"
    print(f"Candidate promotion-readiness gate {status} — {reason}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
