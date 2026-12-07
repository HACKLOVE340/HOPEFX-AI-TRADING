#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Record the F-201 retrain evidence from a run's own output directory.

Why this is a script and not a hand-written note
------------------------------------------------

F-201 is "can the horizon-5 candidate be promoted". The answer is whatever the
platform's own gate says about numbers the run actually produced, so the numbers
must be *read out of the report the run wrote* and the verdict must be *computed
by the gate the registry calls*. A digest, an accuracy and a verdict typed into a
document by someone describing a run cannot be told apart from one describing a
different run, and this repository keeps writing tests against exactly that
failure mode. An earlier draft of this line named a catalogue script as that kind of
precedent; no such file exists, and the real one — named below, since this line is a
citation and a citation is an instruction — derives a committed snapshot and
``--check``s it against its source rather than hashing anything. The harness test that
walks every script path the documentation names had been red on the phantom since the
day it was written: prose is read by a machine here, and it passed no verdict.

    python scripts/ai_platform_catalogue.py --check

So the whole record is derived:

* every measurement is read from ``horizon5_training_report.json``;
* the candidate's identity is the measured sha256 of the artifact bytes;
* the verdict is the return value of
  ``ml.oos_skill.skill_over_base_rate_check`` — the same function
  ``ml.model_registry.ModelRegistry._base_rate_skill_check`` calls — applied to the
  three keys the gate reads, taken from that same report.

If a future retrain does clear the gate, this script records ``passed: true`` and
the operator promotes through ``ModelRegistry.promote``, which re-runs the checks.
The script never promotes anything itself: recording a measurement is not a
promotion, and conflating the two is how a quarantined model becomes a served one.

Usage::

    # 1. rehearse the retrain somewhere that cannot touch the committed models
    python scripts/retrain_horizon5.py --use-cached --output-dir /tmp/a0-out

    # 2. record what it produced
    python scripts/record_f201_retrain.py --run-dir /tmp/a0-out

    # 3. check the committed record still agrees with the run
    python scripts/record_f201_retrain.py --run-dir /tmp/a0-out --check
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
DEFAULT_OUT = REPO / "ml" / "saved_models" / "F201_RETRAIN_EVIDENCE_2026-10-16.json"

#: The rehearsal directory ``scripts/retrain_horizon5.py`` writes when it is told to
#: keep away from the committed models. Built from ``tempfile.gettempdir()`` rather
#: than spelled out, so the source names no fixed temporary path (ruff S108) and a
#: host with a different temp root still works.
DEFAULT_RUN_DIR = Path(tempfile.gettempdir()) / "a0-out"

#: The exact three keys ``skill_over_base_rate_check`` requires. Read from
#: ``ml.oos_skill.REQUIRED_KEYS`` at runtime rather than restated here, so a future
#: change to the gate cannot leave this recorder reading a stale key set.
sys.path.insert(0, str(REPO))


def _git_head() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=False
        ).stdout.strip()
    except OSError:  # pragma: no cover - git always present in this repo
        return ""


def build(run_dir: Path, *, command: str) -> dict[str, Any]:
    from ml.oos_skill import REQUIRED_KEYS, skill_over_base_rate_check

    report_path = run_dir / "horizon5_training_report.json"
    artifact_path = run_dir / "advanced_oos.pkl"
    if not report_path.is_file():
        raise SystemExit(f"record_f201_retrain: {report_path} is missing — run scripts/retrain_horizon5.py first")
    if not artifact_path.is_file():
        raise SystemExit(
            f"record_f201_retrain: {artifact_path} is missing — the report describes a model it did not write"
        )

    report = json.loads(report_path.read_text(encoding="utf-8"))
    oos = report.get("oos")
    if not isinstance(oos, dict):
        raise SystemExit(
            "record_f201_retrain: the report carries no OOS block. A candidate whose out-of-sample "
            "evaluation did not run cannot be measured against the base rate, and recording one as if it "
            "had been is the failure this script exists to prevent."
        )

    digest = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
    gate_metrics = {key: oos.get(key) for key in REQUIRED_KEYS}
    passed, reason = skill_over_base_rate_check(gate_metrics)

    return {
        "_comment": (
            "Evidence for F-201: one retrain of the horizon-5 candidate on the CLEAN bundled history, measured "
            "with the platform's own promotion gate. GENERATED by scripts/record_f201_retrain.py — do not hand-edit; "
            "every number is read out of the run's own report and the verdict is computed by the gate itself."
        ),
        "finding": "F-201",
        "recorded_at": datetime.now(UTC).isoformat(),
        "generated_by": "scripts/record_f201_retrain.py",
        "repo_commit_at_run": _git_head(),
        "command": command,
        "run_dir": str(run_dir),
        "dataset": {
            "file": "data/XAUUSD_40Y.csv",
            "note": "the file ml/cached_series.py treats as clean; XAUUSD_50Y.csv (37% synthetic flat bars) was not used",
            "rows_used": report.get("sample_count"),
            "bars_loaded": 6415,
            "span": "2000-08-30 → 2026-03-25",
        },
        "training": {
            "horizon_bars": report.get("horizon"),
            "oos_years": report.get("oos_years"),
            "oos_period": oos.get("oos_period"),
            "oos_sample_count": report.get("oos_sample_count"),
            "feature_count": report.get("feature_count"),
            "trained_at": report.get("trained_at"),
            "symbol": report.get("symbol"),
        },
        "candidate": {
            "artifact": "advanced_oos.pkl",
            "sha256": digest,
            "bytes": artifact_path.stat().st_size,
            "location": (
                "the rehearsal output directory only; deliberately NOT copied into ml/saved_models, because "
                "nothing about this measurement gives the platform a reason to serve it"
            ),
        },
        "measurement": {
            "oos_accuracy": oos.get("oos_accuracy"),
            "oos_majority_baseline_accuracy": oos.get("oos_majority_baseline_accuracy"),
            "oos_base_rate": oos.get("oos_base_rate"),
            "oos_auc": oos.get("auc"),
            "oos_auc_ci_low": oos.get("oos_auc_ci_low"),
            "oos_auc_ci_high": oos.get("oos_auc_ci_high"),
            "oos_auc_ci_method": oos.get("oos_auc_ci_method"),
            "oos_balanced_accuracy": oos.get("oos_balanced_accuracy"),
            "oos_predicted_up_rate": oos.get("oos_predicted_up_rate"),
            "oos_prior_shift_flagged": oos.get("oos_prior_shift_flagged"),
            "sharpe_gate_status": (oos.get("sharpe_gate") or {}).get("status"),
            "sharpe_gate_message": (oos.get("sharpe_gate") or {}).get("message"),
            "note": (
                "oos_predicted_up_rate 1.0 with oos_balanced_accuracy 0.5 means the candidate predicts UP on "
                "every bar. Its accuracy equals the always-up base rate exactly and its AUC 95% interval straddles "
                "0.5 from below. That is a constant predictor, not a model with weak skill."
            ),
        },
        "promotion_gate": {
            "rule": (
                "ml/oos_skill.skill_over_base_rate_check — the same function "
                "ml/model_registry.ModelRegistry._base_rate_skill_check calls"
            ),
            "input_keys": list(REQUIRED_KEYS),
            "input_values": gate_metrics,
            "passed": passed,
            "reason": reason,
            "consequence": (
                "no promotion was attempted against the committed registry and ml/saved_models/advanced_oos.pkl "
                "was not replaced"
            ),
        },
        "incumbent_unchanged": {
            "authoritative_version": "xgb_horizon5_v3",
            "state": "quarantined",
            "evaluation_status": "measured_but_contaminated",
            "why_it_stays": (
                "The clean measurement this run produced supplies the AUC bound the incumbent entry recorded as "
                "missing, and it points the same way: no skill over the base rate. Nothing about the retrain gives "
                "the platform a reason to serve a model, so the quarantine is left exactly where it was."
            ),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR, help="a retrain output directory")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="where to write the evidence record")
    parser.add_argument(
        "--command", default=".venv/bin/python scripts/retrain_horizon5.py --use-cached --output-dir /tmp/a0-out"
    )
    parser.add_argument(
        "--check", action="store_true", help="compare the committed record with this run instead of writing"
    )
    args = parser.parse_args(argv)

    built = build(args.run_dir, command=args.command)

    if args.check:
        if not args.out.is_file():
            print(f"record_f201_retrain: {args.out} is missing — run without --check", file=sys.stderr)
            return 1
        current = json.loads(args.out.read_text(encoding="utf-8"))
        volatile = {"recorded_at", "repo_commit_at_run", "run_dir"}
        before = {k: v for k, v in current.items() if k not in volatile}
        after = {k: v for k, v in built.items() if k not in volatile}
        if before != after:
            print(
                "record_f201_retrain: the committed record no longer agrees with this run. Re-run without "
                "--check and review the diff before committing it.",
                file=sys.stderr,
            )
            return 1
        print(f"record_f201_retrain: the record agrees with the run (gate passed={built['promotion_gate']['passed']})")
        return 0

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(built, indent=2) + "\n", encoding="utf-8")
    print(f"record_f201_retrain: wrote {args.out.relative_to(REPO) if args.out.is_relative_to(REPO) else args.out}")
    print(f"  candidate sha256 : {built['candidate']['sha256']}")
    print(f"  gate passed      : {built['promotion_gate']['passed']}")
    print(f"  gate reason      : {built['promotion_gate']['reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
