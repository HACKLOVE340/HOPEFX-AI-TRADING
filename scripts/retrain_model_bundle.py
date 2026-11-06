#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Train isolated per-symbol candidates from the approved daily source manifest."""

from __future__ import annotations

import argparse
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
) -> dict[str, Path]:
    """Train and validate one candidate per approved symbol without promoting."""
    if years <= 0 or oos_years <= 0 or oos_years >= years:
        raise ValueError(
            "training years and OOS years must be positive, with OOS shorter than training"
        )
    output_dir = Path(output_dir).resolve()
    serving_dir = _SERVING_MODEL_DIR.resolve()
    if output_dir == serving_dir or output_dir.is_relative_to(serving_dir):
        raise ValueError(
            "candidate output must not be inside the serving model directory: "
            f"{output_dir}"
        )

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
    return candidate_dirs


def main(argv: list[str] | None = None) -> int:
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
    parser.add_argument("--no-stacking", action="store_true")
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
