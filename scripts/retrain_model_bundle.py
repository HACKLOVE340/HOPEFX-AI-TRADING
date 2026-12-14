#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Train isolated per-symbol candidates from the approved daily source manifest."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Callable, Sequence

from scripts.ci.model_bundle import (
    INITIAL_SYMBOLS,
    ApprovedSource,
    approved_daily_sources,
    validate_candidate_bundle,
)
from ml.experiment_tracker import DatasetRef, ExperimentStore

_ROOT = Path(__file__).resolve().parents[1]
_SERVING_MODEL_DIR = _ROOT / "ml" / "saved_models"
_RETRAINER = _ROOT / "scripts" / "retrain_horizon5.py"
Runner = Callable[..., subprocess.CompletedProcess]


def _candidate_directory_name(symbol: str) -> str:
    return symbol.replace("/", "-")


def train_candidates(
    *,
    manifest_path: Path,
    output_dir: Path,
    years: int = 6,
    oos_years: float = 2,
    stacking: bool = True,
    expected_symbols: Sequence[str] = INITIAL_SYMBOLS,
    max_age_days: int = 30,
    minimum_history_years: int = 6,
    runner: Runner = subprocess.run,
    tracker: ExperimentStore | None = None,
    git_commit: str | None = None,
) -> dict[str, Path]:
    """Train and validate one candidate per approved symbol without promoting."""
    if years <= 0 or oos_years <= 0 or oos_years >= years:
        raise ValueError("training years and OOS years must be positive, with OOS shorter than training")
    output_dir = Path(output_dir).resolve()
    serving_dir = _SERVING_MODEL_DIR.resolve()
    if output_dir == serving_dir or output_dir.is_relative_to(serving_dir):
        raise ValueError(f"candidate output must not be inside the serving model directory: {output_dir}")

    sources: dict[str, ApprovedSource] = approved_daily_sources(
        manifest_path,
        max_age_days=max_age_days,
        minimum_history_years=minimum_history_years,
        expected_symbols=expected_symbols,
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    candidate_dirs: dict[str, Path] = {}
    for symbol in expected_symbols:
        source = sources[symbol]
        candidate_dir = output_dir / _candidate_directory_name(symbol)
        command = [
            sys.executable,
            str(_RETRAINER),
            "--years",
            str(years),
            "--oos-years",
            str(oos_years),
            "--symbol",
            symbol,
            "--cached-csv",
            str(source.path),
            "--source-sha256",
            source.sha256,
            "--require-fresh-data",
            "--output-dir",
            str(candidate_dir),
        ]
        if stacking:
            command.append("--stacking")
        completed = runner(command, check=False)
        if completed.returncode != 0:
            raise subprocess.CalledProcessError(completed.returncode, command)
        candidate_dirs[symbol] = candidate_dir

    expected_hashes = {symbol: source.sha256 for symbol, source in sources.items()}
    valid, reason = validate_candidate_bundle(output_dir, expected_symbols, expected_hashes)
    if not valid:
        raise RuntimeError(f"trained candidate bundle is invalid: {reason}")
    _record_candidates(
        candidate_dirs,
        sources,
        years=years,
        oos_years=oos_years,
        stacking=stacking,
        tracker=tracker,
        git_commit=git_commit,
    )
    return candidate_dirs


def _record_candidates(
    candidate_dirs: dict[str, Path],
    sources: dict[str, ApprovedSource],
    *,
    years: int,
    oos_years: float,
    stacking: bool,
    tracker: ExperimentStore | None,
    git_commit: str | None,
) -> None:
    """Append-only: record each trained, provenance-verified candidate in the
    experiment tracker. Never registers, promotes or activates anything -- a
    candidate here has already been validated by ``validate_candidate_bundle``
    above, but still needs a human approver and ``PromotionDesk`` before any
    activation. Recording failures are logged and swallowed, never raised: a
    tracker outage must not fail a successful, already-validated retrain.
    """
    store = tracker if tracker is not None else ExperimentStore()
    revision = git_commit
    if revision is None:
        import subprocess as _subprocess

        try:
            revision = _subprocess.run(  # nosec B603 B607 - fixed argv, no shell
                ["git", "rev-parse", "HEAD"], cwd=_ROOT, capture_output=True, text=True, check=True, timeout=10
            ).stdout.strip()
        except Exception:
            revision = "0000000"
    for symbol, candidate_dir in candidate_dirs.items():
        try:
            meta_path = candidate_dir / "advanced_oos_meta.json"
            json.loads(meta_path.read_text(encoding="utf-8"))  # validate it parses before recording
            source = sources[symbol]
            run_id = store.start_run(
                author="retrain_model_bundle",
                git_commit=revision,
                entrypoint="scripts.retrain_model_bundle:train_candidates",
                datasets=[DatasetRef(f"{symbol}_candidate_source", source.sha256)],
                feature_set_id="retrain_horizon5:v1",
                hyperparameters={"years": years, "oos_years": oos_years, "stacking": stacking, "symbol": symbol},
                seed=0,
            )
            artifact = candidate_dir / "advanced_oos.pkl"
            store.finish_run(
                run_id,
                metrics={},
                artifact_paths=[artifact] if artifact.is_file() else [],
            )
        except Exception as exc:  # recording must never fail a validated retrain
            print(f"experiment-tracker recording skipped for {symbol}: {exc}", file=sys.stderr)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manifest",
        type=Path,
        default=_ROOT / "data/approved_sources/manifest.json",
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--years", type=int, default=6)
    parser.add_argument("--oos-years", type=float, default=2)
    parser.add_argument("--max-age-days", type=int, default=30)
    parser.add_argument("--minimum-history-years", type=int, default=6)
    parser.add_argument("--symbols", default=",".join(INITIAL_SYMBOLS))
    stacking = parser.add_mutually_exclusive_group()
    # Stacking is the default. ``--stacking`` states it explicitly, as both retrain
    # workflows do; without this option argparse refused their command line and the
    # scheduled full retrain could never reach training.
    stacking.add_argument(
        "--stacking", dest="no_stacking", action="store_false", help="train the stacking ensemble (default)"
    )
    stacking.add_argument("--no-stacking", dest="no_stacking", action="store_true", help="skip the stacking ensemble")
    # Two actions share one dest; argparse would take the default from the first
    # (store_false -> True) and silently turn stacking off. Fix it explicitly.
    parser.set_defaults(no_stacking=False)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    symbols = tuple(symbol.strip() for symbol in args.symbols.split(",") if symbol.strip())
    if not symbols or len(set(symbols)) != len(symbols):
        parser.error("--symbols must contain unique canonical symbols")
    try:
        candidates = train_candidates(
            manifest_path=args.manifest,
            output_dir=args.output_dir,
            years=args.years,
            oos_years=args.oos_years,
            stacking=not args.no_stacking,
            expected_symbols=symbols,
            max_age_days=args.max_age_days,
            minimum_history_years=args.minimum_history_years,
        )
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"Multi-symbol candidate training BLOCKED: {exc}", file=sys.stderr)
        return 1
    print(f"Trained isolated candidates for {len(candidates)} symbols: {', '.join(candidates)}")
    print("No registry state was changed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
