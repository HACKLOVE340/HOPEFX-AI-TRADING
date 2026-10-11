#!/usr/bin/env python3
from __future__ import annotations

"""Manage local durable experiment records.

Examples:
  python scripts/experiment_lineage.py create --id run-001 --dataset data/XAUUSD_50Y.csv \
      --model ml/saved_models/advanced_oos.pkl --model-version xgb_horizon5_v3 --seed 7
  python scripts/experiment_lineage.py transition --id run-001 --state validated --reason 'offline checks passed'
  python scripts/experiment_lineage.py check
"""

import argparse
import json
import shlex
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from ml.experiment_lineage import ExperimentStore, LineageError, check_store, create_record


def _path(value: str) -> Path:
    candidate = Path(value)
    return candidate if candidate.is_absolute() else REPO / candidate


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=REPO / "ml" / "experiments", help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="action", required=True)

    create = sub.add_parser("create", help="write one immutable experiment record")
    create.add_argument("--id", required=True, dest="experiment_id")
    create.add_argument("--dataset", action="append", default=[])
    create.add_argument("--model")
    create.add_argument("--model-version")
    create.add_argument("--artifact", action="append", default=[])
    create.add_argument("--seed", type=int)
    create.add_argument("--config-json", default="{}")
    create.add_argument("--command", default="")
    create.add_argument("--notes", default="")
    create.add_argument(
        "--status",
        choices=("created", "running", "validated", "approved", "active", "retired", "quarantined", "failed"),
        default="created",
    )

    transition = sub.add_parser("transition", help="append one validated state transition")
    transition.add_argument("--id", required=True, dest="experiment_id")
    transition.add_argument("--state", required=True)
    transition.add_argument("--reason", required=True)

    check = sub.add_parser("check", help="validate every record and every current hash")
    check.add_argument("--require-clean", action="store_true", help="also require a clean source tree")

    args = parser.parse_args()
    store = ExperimentStore(args.root, repo=REPO)
    try:
        if args.action == "create":
            try:
                config = json.loads(args.config_json)
            except json.JSONDecodeError as exc:
                raise LineageError(f"--config-json is not JSON: {exc}") from exc
            if not isinstance(config, dict):
                raise LineageError("--config-json must be an object")
            command = shlex.split(args.command) if args.command else []
            record = create_record(
                args.experiment_id,
                datasets=[_path(value) for value in args.dataset],
                model=_path(args.model) if args.model else None,
                model_version=args.model_version,
                artifacts=[_path(value) for value in args.artifact],
                command=command,
                seed=args.seed,
                config=config,
                repo=REPO,
                status=args.status,
                notes=args.notes,
            )
            print(store.save(record))
            return 0
        if args.action == "transition":
            record = store.transition(args.experiment_id, args.state, reason=args.reason)
            store.save(record)
            print(json.dumps({"experiment_id": args.experiment_id, "state": record["state"]}))
            return 0
        failures = check_store(store, require_clean=args.require_clean)
        if failures:
            for failure in failures:
                print(f"lineage: {failure}", file=sys.stderr)
            return 1
        print(f"lineage: {len(list(store.root.glob('*.json')))} record(s) valid")
        return 0
    except (LineageError, OSError, ValueError) as exc:
        print(f"lineage: REFUSED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
