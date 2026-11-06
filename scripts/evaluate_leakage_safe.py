#!/usr/bin/env python3
from __future__ import annotations

"""Run the leakage-safe evaluation contract on a local synthetic fixture."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ml.leakage_safe_evaluation import EvaluationRefusal, evaluate_splits, load_fixture


def _required_positive_int(value: object, *, field: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise EvaluationRefusal(f"{field} must be a positive integer")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--split", choices=("held_out", "hidden"), default="held_out")
    args = parser.parse_args(argv)
    try:
        fixture = load_fixture(args.fixture)
        splits = fixture["splits"]
        if args.split == "hidden":
            if "hidden" not in splits:
                raise EvaluationRefusal("hidden fixture is required and is never inferred from held_out")
            splits = {name: rows for name, rows in splits.items() if name != "hidden"}
            splits["held_out"] = fixture["splits"]["hidden"]
        result = evaluate_splits(
            args.fixture,
            dataset_id=str(fixture.get("dataset_id") or ""),
            splits=splits,
            feature_columns=fixture.get("feature_columns", ()),
            label_column=str(fixture.get("label_column") or ""),
            timestamp_column=str(fixture.get("timestamp_column") or ""),
            bar_interval_seconds=_required_positive_int(
                fixture.get("bar_interval_seconds"), field="bar_interval_seconds"
            ),
            target_horizon_bars=_required_positive_int(fixture.get("target_horizon_bars"), field="target_horizon_bars"),
            calibration_probabilities=fixture.get("calibration_probabilities", ()),
            candidate_probabilities=fixture.get("candidate_probabilities", ()),
            champion_probabilities=fixture.get("champion_probabilities", ()),
            candidate_state=str(fixture.get("candidate_state") or ""),
        )
    except (EvaluationRefusal, KeyError, TypeError, ValueError) as exc:
        print(json.dumps({"status": "refused", "promotion_decision": "not_promoted", "reasons": [str(exc)]}, indent=2))
        return 2
    print(json.dumps(result.to_dict(), indent=2, sort_keys=True))
    return 0 if result.status == "passed" else 2


if __name__ == "__main__":
    sys.exit(main())
