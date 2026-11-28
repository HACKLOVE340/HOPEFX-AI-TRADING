#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
scripts/retrain_horizon5.py
============================
Train a horizon-5 research candidate without assuming a tradeable edge.

Purpose
-------
Train with --horizon 5 so the target label is:
  y = 1 if close[t+5] > close[t] else 0

The label covers the configured hold period. Classification accuracy over bars
does not measure execution costs, realised trade P&L or a tradeable edge.

Evidence needed
---------------
- Measure OOS classification performance on a chronological holdout.
- Realised trading P&L and Sharpe remain unmeasured until a model-bound,
  cost-adjusted trade ledger passes the separate promotion and live gates.

Usage
-----
    # Production run (50 years, 8-year OOS, full stacking ensemble)
    python scripts/retrain_horizon5.py

    # Quick validation run (8 years, 3-year OOS)
    python scripts/retrain_horizon5.py --years 8 --oos-years 3

    # Dry run — validate data pipeline without training
    python scripts/retrain_horizon5.py --dry-run

    # Smoke test (CI)
    python scripts/retrain_horizon5.py --smoke

    # Custom horizon (e.g. 3-bar hold period)
    python scripts/retrain_horizon5.py --horizon 3

    # Rehearsal that cannot touch the committed artifacts
    python scripts/retrain_horizon5.py --use-cached --output-dir /tmp/a0-out

Data source
-----------
Always the cached CSV named by ``--cached-csv`` (default: the FROZEN cleaned
artifact ``data/frozen/XAUUSD_40Y_frozen.csv``, which ``ml/cached_series.py``
prefers for XAUUSD; ``data/XAUUSD_40Y.csv`` is only a fallback for checkouts
without the frozen tree), and ONLY
that file. ``--no-download`` is always passed to ``ml/train_advanced.py``, so
the Yahoo Finance fallback — ``GC=F``, COMEX futures rather than XAUUSD spot —
cannot be reached from here. ``--symbol`` is instrument provenance carried into
the model sidecar and registry. The bundled history defaults to ``GC=F``; a
verified spot dataset must explicitly use ``--symbol XAUUSD``.

``XAUUSD_40Y.csv`` carries 441 malformed OHLC bars, all before
``ml.cached_series.CLEAN_SINCE`` (2020-01-01); a ``--years`` window reaching
before that date is logged as a warning.

Output
------
Everything below is written to ``--output-dir`` (env ``RETRAIN_OUTPUT_DIR``),
default ``ml/saved_models``. ``ML_MODEL_DIR`` is deliberately not read: it is
already set by deployments for other purposes (docs/HARDENING_BACKLOG.md).

    ml/saved_models/advanced_oos.pkl          (replaces existing model)
    ml/saved_models/advanced_oos_meta.json    (updated with horizon=5)
    ml/saved_models/horizon5_training_report.json  (full metrics)
    ml/saved_models/horizon5_meta.json        (horizon-specific metadata)

Environment variables
---------------------
    RETRAIN_HORIZON        — override default horizon (default: 5)
    RETRAIN_YEARS          — override default years (default: 50)
    RETRAIN_OOS_YEARS      — override default OOS years (default: 8)
    RETRAIN_STACKING       — "true" to use full stacking ensemble
    RETRAIN_NO_MACRO       — "true" to skip macro features
    RETRAIN_OUTPUT_DIR     — output directory (default: ml/saved_models)
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import logging
import os
import subprocess  # nosec B404 - list-form call with sys.executable; no shell=True, no user input
import sys
from datetime import datetime, timezone

UTC = timezone.utc
from pathlib import Path

# Ensure project root is on sys.path regardless of invocation directory
_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger(__name__)

#: The packaged model directory: the default output, and the one a rehearsal
#: must never write to. Every writer below takes ``args.output_dir`` instead.
_MODEL_DIR = _ROOT / "ml" / "saved_models"
_TRAIN_SCRIPT = _ROOT / "ml" / "train_advanced.py"

# Default horizon — matches the execution engine's hold period
_DEFAULT_HORIZON = int(os.getenv("RETRAIN_HORIZON", "5"))
_DEFAULT_YEARS = int(os.getenv("RETRAIN_YEARS", "50"))
_DEFAULT_OOS_YEARS = float(os.getenv("RETRAIN_OOS_YEARS", "8"))
_DEFAULT_STACKING = os.getenv("RETRAIN_STACKING", "false").lower() == "true"
_DEFAULT_NO_MACRO = os.getenv("RETRAIN_NO_MACRO", "false").lower() == "true"


def _default_cached_csv() -> Path:
    """The XAUUSD file ``ml/cached_series.py`` prefers — never ``XAUUSD_50Y.csv``,
    which it excludes and ``_assert_price_history_is_plausible`` refuses."""
    from ml.cached_series import DEFAULT_FILES

    return _ROOT / "data" / DEFAULT_FILES["XAUUSD"][0]


def _output_dir(args: argparse.Namespace) -> Path:
    """``args.output_dir`` when it is a real path, else the packaged directory."""
    out = getattr(args, "output_dir", None)
    # str/Path only: a MagicMock is os.PathLike (it fakes __fspath__), and a
    # test double must not steer writes into a directory named after it.
    if isinstance(out, str | Path) and str(out):
        return Path(out)
    return _MODEL_DIR


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Train a horizon-5 candidate from the selected cached CSV.\n\n"
            "The label spans the configured hold period. Classification accuracy\n"
            "does not establish realised trade P&L or authorization to promote."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python scripts/retrain_horizon5.py --output-dir /tmp/model-candidate  # isolated candidate\n"
            "  python scripts/retrain_horizon5.py --years 8          # quick run\n"
            "  python scripts/retrain_horizon5.py --dry-run          # validate only\n"
            "  python scripts/retrain_horizon5.py --smoke --output-dir /tmp/model-smoke  # CI smoke test\n"
            "  python scripts/retrain_horizon5.py --horizon 3        # 3-bar hold\n"
        ),
    )
    parser.add_argument(
        "--horizon",
        type=int,
        default=_DEFAULT_HORIZON,
        help=(
            f"Prediction horizon in bars (default: {_DEFAULT_HORIZON}). "
            "Must match the execution engine's hold period. "
            "Set RETRAIN_HORIZON env var to change the default."
        ),
    )
    parser.add_argument(
        "--years",
        type=int,
        default=_DEFAULT_YEARS,
        help=f"Years of history to use (default: {_DEFAULT_YEARS})",
    )
    parser.add_argument(
        "--oos-years",
        type=float,
        default=_DEFAULT_OOS_YEARS,
        help=f"Held-out OOS period in years (default: {_DEFAULT_OOS_YEARS})",
    )
    parser.add_argument(
        "--stacking",
        action="store_true",
        default=_DEFAULT_STACKING,
        help="Use full stacking ensemble (slower; verify accuracy on holdout)",
    )
    parser.add_argument(
        "--no-macro",
        action="store_true",
        default=_DEFAULT_NO_MACRO,
        help="Skip macro features (DXY, VIX, yields, SPX)",
    )
    parser.add_argument(
        "--use-cached",
        action="store_true",
        help=(
            "Load OHLCV from --cached-csv. Accepted for compatibility: this script ALWAYS "
            "trains from the cached CSV and never downloads (GC=F is futures, not spot)."
        ),
    )
    parser.add_argument(
        "--cached-csv",
        default=None,
        help=(
            "OHLCV CSV to train on, and the only file tried "
            "(default: data/frozen/XAUUSD_40Y_frozen.csv, the cleaned artifact "
            "ml/cached_series.py prefers for XAUUSD; the raw 40Y file is only a fallback)"
        ),
    )
    parser.add_argument(
        "--output-dir",
        default=os.getenv("RETRAIN_OUTPUT_DIR") or None,
        help=(
            "Directory for every artifact this run writes (default: ml/saved_models; "
            "env RETRAIN_OUTPUT_DIR). Point it outside the checkout for a rehearsal."
        ),
    )
    parser.add_argument(
        "--min-move",
        type=float,
        default=0.25,
        help="Min ATR move for filtered target (default: 0.25)",
    )
    parser.add_argument(
        "--splits",
        type=int,
        default=8,
        help="Walk-forward CV splits (default: 8)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "Validate the data pipeline and feature builder without training. "
            "Prints the feature matrix shape and class balance, then exits."
        ),
    )
    parser.add_argument(
        "--smoke",
        action="store_true",
        help=(
            "Smoke-test mode: 2 years, 1-year OOS, no macro, 2 CV splits. "
            "Completes in ~30 s. For CI and quick sanity checks."
        ),
    )
    parser.add_argument(
        "--symbol",
        default="GC=F",
        help=(
            "Instrument provenance recorded in model metadata. The bundled history "
            "defaults to GC=F; pass XAUUSD only for a verified spot dataset."
        ),
    )
    parser.add_argument(
        "--require-fresh-data",
        action="store_true",
        help=(
            "Refuse training when the newest cached bar is older than MODEL_MAX_AGE_DAYS "
            "(default 30). Intended for scheduled/full candidates; smoke/research runs may omit it."
        ),
    )
    parser.add_argument(
        "--source-sha256",
        default=None,
        help="Expected SHA-256 from the approved-source manifest; mismatch refuses training.",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help=(
            "Skip training — only verify that the expected output artifacts "
            "exist and contain the correct horizon value. "
            "Exits 0 if all artifacts are present, 1 if any are missing. "
            "Use after a completed retrain to confirm the CI gate passes."
        ),
    )
    args = parser.parse_args()
    if not args.cached_csv:
        args.cached_csv = str(_default_cached_csv())
    if not args.output_dir:
        args.output_dir = str(_MODEL_DIR)
    return args


def warn_if_window_precedes_clean_data(args: argparse.Namespace) -> None:
    """Say so when ``--years`` reaches before ``CLEAN_SINCE``.

    Not refused: choosing the window is the operator's call (A0 plan, Task 3).
    But the 441 malformed bars in XAUUSD_40Y.csv all predate it, and a run
    that trains on them should not look like one that did not.
    """
    from datetime import date, timedelta

    from ml.cached_series import CLEAN_SINCE

    clean_since = CLEAN_SINCE.get("XAUUSD")
    window_start = date.today() - timedelta(days=int(args.years) * 365)
    if clean_since and window_start < clean_since:
        logger.warning(
            "Training window starts %s, before CLEAN_SINCE[XAUUSD]=%s: %s carries malformed "
            "OHLC bars before that date (ml/cached_series.py). Use --years %d or fewer to stay clean.",
            window_start,
            clean_since,
            Path(args.cached_csv).name,
            max(1, (date.today() - clean_since).days // 365),
        )


def _require_cached_csv(args: argparse.Namespace) -> None:
    path = Path(args.cached_csv)
    if not path.is_file():
        logger.error(
            "Cached CSV %s does not exist. This script trains only from a cached file and never "
            "downloads (GC=F is futures, not XAUUSD spot). Pass --cached-csv PATH.",
            path,
        )
        sys.exit(1)
    expected_digest = getattr(args, "source_sha256", None)
    if expected_digest is not None:
        if not isinstance(expected_digest, str) or len(expected_digest) != 64:
            logger.error("Expected source SHA-256 must be 64 hexadecimal characters")
            sys.exit(1)
        try:
            int(expected_digest, 16)
        except ValueError:
            logger.error("Expected source SHA-256 must be hexadecimal")
            sys.exit(1)
        digest_builder = hashlib.sha256()
        with path.open("rb") as source_file:
            for chunk in iter(lambda: source_file.read(1024 * 1024), b""):
                digest_builder.update(chunk)
        digest = digest_builder.hexdigest()
        if digest.lower() != expected_digest.lower():
            logger.error("Approved source SHA-256 mismatch for %s", path)
            sys.exit(1)


def require_fresh_training_data(args: argparse.Namespace) -> None:
    """Fail closed when a full candidate would train on stale cached bars."""
    if not getattr(args, "require_fresh_data", False):
        return
    path = Path(args.cached_csv)
    if not path.is_file():
        logger.error("Training freshness gate: cached CSV does not exist: %s", path)
        sys.exit(1)
    try:
        import pandas as pd

        frame = pd.read_csv(path)
        date_col = next(
            (c for c in ("Date", "date", "timestamp_utc", "timestamp", "Timestamp") if c in frame.columns),
            None,
        )
        if date_col is None:
            raise ValueError("no Date/date/timestamp_utc/timestamp column")
        dates = pd.to_datetime(frame[date_col], utc=True, errors="coerce").dropna()
        if dates.empty:
            raise ValueError("no parseable timestamps")
        latest = dates.max().date()
    except Exception as exc:
        logger.error("Training freshness gate could not establish data age for %s: %s", path, exc)
        sys.exit(1)

    try:
        limit = int(os.getenv("MODEL_MAX_AGE_DAYS", "30"))
    except ValueError:
        logger.error("MODEL_MAX_AGE_DAYS must be an integer")
        sys.exit(1)
    if limit <= 0:
        logger.error("Full retrain freshness gate requires MODEL_MAX_AGE_DAYS > 0; got %s", limit)
        sys.exit(1)

    from datetime import date

    age_days = (date.today() - latest).days
    if age_days < 0:
        logger.error("Training freshness gate: newest bar %s is in the future", latest)
        sys.exit(1)
    if age_days > limit:
        logger.error(
            "Training freshness gate BLOCKED: newest bar is %s (%d days old), limit=%d. "
            "Refresh the licensed/authoritative XAUUSD dataset before a full retrain.",
            latest,
            age_days,
            limit,
        )
        sys.exit(1)
    logger.info("Training freshness gate passed: newest bar=%s age=%d days limit=%d", latest, age_days, limit)


def validate_horizon_alignment(horizon: int) -> None:
    """
    Warn when the requested horizon doesn't match the execution engine's
    hold period (read from SIGNAL_HOLD_BARS env var, default 5).
    """
    hold_bars = int(os.getenv("SIGNAL_HOLD_BARS", "5"))
    if horizon != hold_bars:
        logger.warning(
            "Horizon mismatch: training with --horizon %d but execution engine "
            "hold period is %d bars (SIGNAL_HOLD_BARS=%d). "
            "Set SIGNAL_HOLD_BARS=%d or use --horizon %d to align.",
            horizon,
            hold_bars,
            hold_bars,
            horizon,
            hold_bars,
        )
    else:
        logger.info(
            "Horizon aligned: training horizon=%d matches execution hold period=%d bars",
            horizon,
            hold_bars,
        )


def dry_run(args: argparse.Namespace) -> None:
    """
    Validate the data pipeline without training.

    Downloads/loads OHLCV, builds the feature matrix, and prints diagnostics.
    Exits with code 0 on success, 1 on failure.
    """
    logger.info("=== DRY RUN: validating data pipeline (no training) ===")
    logger.info(
        "Horizon: %d bars | Years: %d | Macro: %s",
        args.horizon,
        args.years,
        not args.no_macro,
    )

    try:
        from datetime import timedelta

        import ml.train_advanced as _ta

        fetch_gold_ohlcv = _ta.fetch_gold_ohlcv
        fetch_macro = _ta.fetch_macro

        logger.info("Fetching OHLCV data (%d years)...", args.years)
        ohlcv = fetch_gold_ohlcv(
            args.symbol,
            args.years,
            use_cached=True,
            cached_csv=args.cached_csv,
            allow_download=False,
        )
        logger.info(
            "OHLCV: %d bars (%s → %s)",
            len(ohlcv),
            ohlcv.index[0].date(),
            ohlcv.index[-1].date(),
        )

        macro_df = None
        if not args.no_macro:
            end_dt = datetime.now(UTC)
            start_dt = end_dt - timedelta(days=args.years * 365)
            logger.info("Fetching macro data...")
            macro_df = fetch_macro(start_dt, end_dt)
            if macro_df is not None:
                logger.info("Macro: %d bars × %d features", *macro_df.shape)

        logger.info("Building feature matrix (horizon=%d)...", args.horizon)
        try:
            from ml.features_extended import build_extended_features as build_fn

            logger.info("Using extended 230+ feature builder")
        except ImportError:
            from ml.advanced_features import build_advanced_features as build_fn

            logger.info("Using base 100-feature builder")

        X, y = build_fn(
            ohlcv,
            macro_df=macro_df,
            horizon=args.horizon,
            use_filtered_target=True,
            min_move_atr=args.min_move,
        )

        logger.info("Feature matrix: %d rows × %d columns", *X.shape)
        logger.info("Class balance: %s", y.value_counts().to_dict())
        import numpy as np

        nan_count = int(np.nan_to_num(X.isna().sum().sum(), nan=0))
        logger.info("NaN count: %d", nan_count)

        inf_count = int(np.nan_to_num(np.isinf(X.values).sum(), nan=0))
        logger.info("Inf count: %d", inf_count)

        if nan_count > 0 or inf_count > 0:
            logger.warning("Feature matrix has NaN/Inf values — check feature builder")
        else:
            logger.info("Feature matrix is clean (no NaN/Inf)")

        logger.info("\n" + "=" * 60)
        logger.info("DRY RUN PASSED")
        logger.info("  Horizon      : %s bars", args.horizon)
        logger.info("  OHLCV bars   : %s", len(ohlcv))
        logger.info("  Feature rows : %s", len(X))
        logger.info("  Feature cols : %s", X.shape[1])
        logger.info("  Class balance: %s", y.value_counts().to_dict())
        logger.info("=" * 60)
        sys.exit(0)

    except Exception:
        logger.exception("Dry run failed")
        sys.exit(1)


def write_horizon_meta(args: argparse.Namespace, report: dict) -> None:
    """
    Write horizon5_meta.json and horizon5_training_report.json alongside the
    model so the inference engine and monitoring tools can verify the training
    horizon at runtime.

    Files written
    -------------
    ml/saved_models/horizon5_meta.json
        Compact metadata: horizon, accuracy, feature count, trained_at.
        Read by InferenceEngine.health() and /api/ml/health.

    ml/saved_models/horizon5_training_report.json
        Full training report (copy of advanced_training_report.json with
        horizon field injected).  Used by reconcile_backtest.py and CI gates.

    ml/saved_models/advanced_oos_meta.json
        Updated in-place so the existing InferenceEngine picks up the new
        horizon and accuracy values without a restart.
    """
    out_dir = _output_dir(args)
    out_dir.mkdir(parents=True, exist_ok=True)
    now_iso = datetime.now(UTC).isoformat()

    meta = {
        "horizon": args.horizon,
        "hold_period_bars": args.horizon,
        "years": args.years,
        "oos_years": args.oos_years,
        "symbol": args.symbol,
        "source_sha256": getattr(args, "source_sha256", None),
        "macro_features": not args.no_macro,
        "stacking": args.stacking,
        "trained_at": now_iso,
        "note": (
            f"Candidate trained with horizon={args.horizon} to match the configured "
            "hold period. Trade P&L and Sharpe remain unmeasured."
        ),
        # Pull key metrics from the training report
        "oos_accuracy": report.get("oos", {}).get("accuracy"),
        "oos_f1": report.get("oos", {}).get("f1"),
        "oos_auc": report.get("oos", {}).get("auc"),
        "oos_p_value": report.get("oos", {}).get("p_value_binomial"),
        "oos_significant": report.get("oos", {}).get("significant"),
        # Skill against the base rate of the same OOS window: what
        # ModelRegistry.promote() gates on (A0 fix #1). None when not measured.
        "oos_majority_baseline_accuracy": report.get("oos", {}).get("oos_majority_baseline_accuracy"),
        "oos_auc_ci_low": report.get("oos", {}).get("oos_auc_ci_low"),
        "oos_balanced_accuracy": report.get("oos", {}).get("oos_balanced_accuracy"),
        "oos_base_rate": report.get("oos", {}).get("oos_base_rate"),
        "feature_count": report.get("feature_count"),
        "sample_count": report.get("sample_count"),
        "cv_accuracy": report.get("walkforward", {}).get("mean_accuracy"),
    }

    # ── horizon5_meta.json ────────────────────────────────────────────────────
    meta_path = out_dir / "horizon5_meta.json"
    meta_path.write_text(json.dumps(meta, indent=2))
    logger.info("Horizon meta written → %s", meta_path)

    # ── horizon5_training_report.json ─────────────────────────────────────────
    # Full report: copy of advanced_training_report.json with horizon injected.
    # This is the canonical artifact checked by CI and reconcile_backtest.py.
    full_report = dict(report)
    full_report["horizon"] = args.horizon
    full_report["trained_at"] = now_iso
    full_report["script"] = "scripts/retrain_horizon5.py"
    full_report["note"] = meta["note"]
    # The Sharpe-SE gate is the authoritative credibility check; train_advanced
    # writes it into advanced_oos_meta.json. Mirror it into the report so the
    # canonical artifact is self-contained (CI asserts report.sharpe_gate).
    if "sharpe_gate" not in full_report:
        try:
            _adv_meta = json.loads((out_dir / "advanced_oos_meta.json").read_text())
            if isinstance(_adv_meta.get("sharpe_gate"), dict):
                full_report["sharpe_gate"] = _adv_meta["sharpe_gate"]
        except (OSError, ValueError) as exc:
            logger.warning("Could not mirror sharpe_gate from advanced_oos_meta.json: %s", exc)

    h5_report_path = out_dir / "horizon5_training_report.json"
    h5_report_path.write_text(json.dumps(full_report, indent=2, default=str))
    logger.info("Horizon5 training report written → %s", h5_report_path)

    # ── advanced_oos_meta.json ────────────────────────────────────────────────
    # Update in-place so InferenceEngine.health() picks up the new horizon
    # and accuracy values without a restart.
    oos_meta_path = out_dir / "advanced_oos_meta.json"
    existing_meta: dict = {}
    if oos_meta_path.exists():
        try:
            existing_meta = json.loads(oos_meta_path.read_text())
        except Exception as _exc:
            logger.debug("Suppressed exception: %s", _exc)

    update: dict = {
        "horizon": args.horizon,
        "symbol": args.symbol,
        "feature_count": meta["feature_count"],
        "validated_at": now_iso,
        "note": meta["note"],
    }
    if meta["source_sha256"] is not None:
        update["source_sha256"] = meta["source_sha256"].lower()
    artifact_path = out_dir / "advanced_oos.pkl"
    if artifact_path.is_file():
        artifact_digest = hashlib.sha256()
        with artifact_path.open("rb") as artifact_file:
            for chunk in iter(lambda: artifact_file.read(1024 * 1024), b""):
                artifact_digest.update(chunk)
        update["artifact_sha256"] = artifact_digest.hexdigest()
    # Only overwrite OOS metrics when the new run actually produced them.
    # Smoke/CI runs with tiny datasets produce an empty OOS set (n=0), which
    # would otherwise clobber the real production values with null.
    if meta["oos_accuracy"] is not None:
        update["oos_accuracy"] = meta["oos_accuracy"]
    if meta["oos_f1"] is not None:
        update["oos_f1"] = meta["oos_f1"]
    if meta.get("oos_auc") is not None:
        update["oos_auc"] = meta["oos_auc"]

    existing_meta.update(update)
    oos_meta_path.write_text(json.dumps(existing_meta, indent=2))
    logger.info("advanced_oos_meta.json updated with horizon=%d", args.horizon)


def verify_output_artifacts(args: argparse.Namespace) -> bool:
    """
    CI gate: verify that all expected output artifacts were written.

    Called after training completes.  Returns True if all artifacts exist
    and are non-empty.  Logs a clear error for each missing file.

    Expected artifacts
    ------------------
    ml/saved_models/advanced_oos.pkl          — production model
    ml/saved_models/horizon5_meta.json        — horizon metadata
    ml/saved_models/horizon5_training_report.json — full training report
    ml/saved_models/advanced_oos_meta.json    — updated inference meta
    """
    out_dir = _output_dir(args)
    required = [
        out_dir / "advanced_oos.pkl",
        out_dir / "horizon5_meta.json",
        out_dir / "horizon5_training_report.json",
        out_dir / "advanced_oos_meta.json",
    ]

    all_ok = True
    for path in required:
        if not path.exists():
            logger.error("CI GATE FAILED: missing artifact %s", path)
            all_ok = False
        elif path.stat().st_size == 0:
            logger.error("CI GATE FAILED: empty artifact %s", path)
            all_ok = False
        else:
            logger.info("CI GATE OK: %s (%d bytes)", path.name, path.stat().st_size)

    # Verify horizon5_meta.json has the correct horizon value
    if all_ok:
        try:
            meta = json.loads((out_dir / "horizon5_meta.json").read_text())
            if meta.get("horizon") != args.horizon:
                logger.error(
                    "CI GATE FAILED: horizon5_meta.json has horizon=%s, expected %d",
                    meta.get("horizon"),
                    args.horizon,
                )
                all_ok = False
            else:
                logger.info(
                    "CI GATE OK: horizon5_meta.json horizon=%d (correct)",
                    meta["horizon"],
                )
        except Exception as exc:
            logger.error("CI GATE FAILED: could not parse horizon5_meta.json: %s", exc)
            all_ok = False

    # Verify horizon5_training_report.json has the correct horizon value
    if all_ok:
        try:
            rpt = json.loads((out_dir / "horizon5_training_report.json").read_text())
            if rpt.get("horizon") != args.horizon:
                logger.error(
                    "CI GATE FAILED: horizon5_training_report.json has horizon=%s, expected %d",
                    rpt.get("horizon"),
                    args.horizon,
                )
                all_ok = False
            else:
                logger.info(
                    "CI GATE OK: horizon5_training_report.json horizon=%d (correct)",
                    rpt["horizon"],
                )
        except Exception as exc:
            logger.error("CI GATE FAILED: could not parse horizon5_training_report.json: %s", exc)
            all_ok = False

    # Confirm THIS run's own OOS evaluation actually happened, and that the
    # model it produced can score. advanced_oos.pkl existing at `out_dir` is
    # not by itself evidence of anything: a caller that forgot --output-dir
    # defaults to the committed ml/saved_models, where advanced_oos.pkl
    # already exists from an earlier, unrelated run — every check above would
    # pass against that file without this run ever having touched it.
    # feature_set_version, oos_accuracy and oos_n are written only by
    # oos_eval_advanced(), so their absence here means that function never ran
    # for this run (see --id RETRAIN-SMOKE-NO-OOS). Loading the pickle and
    # scoring a few rows additionally proves the bytes at this path are a
    # working model, not merely non-empty.
    if all_ok:
        try:
            oos_meta = json.loads((out_dir / "advanced_oos_meta.json").read_text())
            missing = [k for k in ("feature_set_version", "oos_accuracy", "oos_n") if oos_meta.get(k) is None]
            if missing:
                logger.error(
                    "CI GATE FAILED: advanced_oos_meta.json in %s is missing %s — the OOS evaluation that "
                    "writes advanced_oos.pkl never ran for this run.",
                    out_dir,
                    missing,
                )
                all_ok = False
            elif not oos_meta["oos_n"]:
                logger.error(
                    "CI GATE FAILED: advanced_oos_meta.json reports oos_n=%s — no OOS samples were scored",
                    oos_meta["oos_n"],
                )
                all_ok = False
            else:
                logger.info(
                    "CI GATE OK: advanced_oos_meta.json feature_set_version=%s oos_n=%s oos_accuracy=%s",
                    oos_meta["feature_set_version"],
                    oos_meta["oos_n"],
                    oos_meta["oos_accuracy"],
                )
        except Exception as exc:
            logger.error("CI GATE FAILED: could not parse advanced_oos_meta.json in %s: %s", out_dir, exc)
            all_ok = False

    if all_ok:
        try:
            joblib = importlib.import_module("joblib")
            import pandas as pd

            model = joblib.load(out_dir / "advanced_oos.pkl")
            rpt = json.loads((out_dir / "horizon5_training_report.json").read_text())
            features = rpt.get("final", {}).get("features") or []
            if not features:
                logger.error(
                    "CI GATE FAILED: horizon5_training_report.json has no final.features list to score against"
                )
                all_ok = False
            else:
                sample = pd.DataFrame([[0.0] * len(features)] * 3, columns=features)
                proba = model.predict_proba(sample)
                if proba.shape != (3, 2):
                    logger.error(
                        "CI GATE FAILED: %s.predict_proba returned shape %s, expected (3, 2)",
                        out_dir / "advanced_oos.pkl",
                        proba.shape,
                    )
                    all_ok = False
                else:
                    logger.info(
                        "CI GATE OK: %s scores 3 rows x %d features",
                        out_dir / "advanced_oos.pkl",
                        len(features),
                    )
        except Exception as exc:
            logger.error("CI GATE FAILED: could not load/score %s: %s", out_dir / "advanced_oos.pkl", exc)
            all_ok = False

    if all_ok:
        logger.info("CI GATE PASSED: all artifacts present and valid")
    else:
        logger.error(
            "CI GATE FAILED: one or more artifacts missing or invalid. The retrain did not complete successfully."
        )

    return all_ok


def run_training(args: argparse.Namespace) -> dict:
    """
    Invoke train_advanced.py with the correct horizon and return the report dict.

    Uses subprocess so the training script runs in its own process with a clean
    import state — avoids any module-level side effects from the current process.

    Always cache-only: ``--cached-csv`` names the one file, ``--no-download``
    makes the Yahoo (``GC=F`` futures) fallback a refusal, and ``--model-dir``
    keeps every artifact in the chosen output directory.
    """
    _require_cached_csv(args)
    out_dir = _output_dir(args)
    cmd = [
        sys.executable,
        str(_TRAIN_SCRIPT),
        "--horizon",
        str(args.horizon),
        "--years",
        str(args.years),
        "--oos-years",
        str(args.oos_years),
        "--splits",
        str(args.splits),
        "--min-move",
        str(args.min_move),
        "--symbol",
        args.symbol,
        "--use-cached",
        "--cached-csv",
        str(args.cached_csv),
        "--no-download",
        "--model-dir",
        str(out_dir),
    ]

    if args.stacking:
        cmd.append("--stacking")
    if args.no_macro:
        cmd.append("--no-macro")
    if args.smoke:
        cmd.append("--smoke")

    logger.info("Running: %s", " ".join(cmd))
    logger.info(
        "Training with horizon=%d (hold period alignment fix). This may take 10–60 minutes depending on --years.",
        args.horizon,
    )

    result = subprocess.run(  # nosec B603 B607 - list-form call with sys.executable; no shell=True, no user input
        cmd, check=False
    )

    if result.returncode != 0:
        logger.error("train_advanced.py exited with code %d", result.returncode)
        sys.exit(result.returncode)

    # Load the report written by train_advanced.py
    report_path = out_dir / "advanced_training_report.json"
    if report_path.exists():
        try:
            return json.loads(report_path.read_text())
        except Exception as exc:
            logger.warning("Could not read training report: %s", exc)

    return {}


def print_horizon_summary(args: argparse.Namespace, report: dict) -> None:
    """Summarise classification evidence without claiming a trading edge."""
    oos = report.get("oos", {})
    wf = report.get("walkforward", {})

    logger.info("\n" + "=" * 65)
    logger.info("HORIZON-5 RETRAIN SUMMARY")
    logger.info("=" * 65)
    logger.info("  Training horizon : %s bars", args.horizon)
    logger.info("  Hold period      : %s bars  (execution engine)", args.horizon)
    logger.info("  Horizon aligned  : YES — labels cover the configured hold period")
    logger.info("  Trade P&L/Sharpe : UNMEASURED — requires verified model-bound trade rows")
    logger.info("")
    logger.info("  Years of data    : %s", args.years)
    logger.info("  OOS period       : %.1f years", args.oos_years)
    logger.info("  Features         : %s", report.get("feature_count", "?"))
    logger.info("  Samples          : %s", report.get("sample_count", "?"))
    logger.info("")
    if wf:
        logger.info("  Walk-forward acc : %.3f ± %.3f", wf.get("mean_accuracy", 0), wf.get("std_accuracy", 0))
        logger.info("  Walk-forward F1  : %.3f", wf.get("mean_f1", 0))
    if oos:
        sig = "✓ significant" if oos.get("significant") else "✗ not significant"
        logger.info("  OOS accuracy     : %.3f  %s", oos.get("accuracy", 0), sig)
        logger.info("  OOS F1           : %.3f", oos.get("f1", 0))
        logger.info("  OOS p-value      : %.4f", oos.get("p_value_binomial", 1))
    logger.info("")
    logger.info("  Model saved → %s", _output_dir(args) / "advanced_oos.pkl")
    logger.info("  Meta  saved → %s", _output_dir(args) / "horizon5_meta.json")
    logger.info("")
    if args.smoke:
        logger.info("  SMOKE ONLY: the isolated artifact is not promoted or live-ready")
        logger.info("  Next step: inspect this run's output and keep the active model unchanged")
    else:
        logger.info("  Next steps: verify the candidate and collect model-bound paper trades")
        logger.info("  Promotion remains blocked until all trade and operational gates pass")
    logger.info("=" * 65)


def main() -> None:
    args = parse_args()

    # Smoke-test overrides
    if args.smoke:
        # oos_years=0.0 was the original smoke default, which caused
        # horizon5_training_report.json to record oos_years=0.0 and
        # oos_sample_count=0 — making the report useless for validation.
        # Fix: smoke mode uses 1 year of OOS (≈20% of 2Y data) so the
        # report always contains real OOS metrics, even in CI.
        logger.info("Smoke-test mode: overriding years=2, oos_years=1, no_macro, splits=2")
        args.years = 2
        args.oos_years = 1.0  # was 0.0 — now enforces a real OOS split
        args.no_macro = True
        args.splits = 2
        args.use_cached = True

    logger.info(
        "=== HORIZON-5 CANDIDATE: aligning the label with the hold period ===\n"
        "  This run:       horizon=%d (matches %d-bar hold period)\n"
        "  Training objective: align labels with the execution hold period; trading edge remains unverified",
        args.horizon,
        args.horizon,
    )

    # Validate horizon alignment
    validate_horizon_alignment(args.horizon)

    logger.info("Training data: %s (cache only, no download)", args.cached_csv)
    logger.info("Output directory: %s", _output_dir(args))
    if not args.verify_only:
        _require_cached_csv(args)
        require_fresh_training_data(args)
        warn_if_window_precedes_clean_data(args)

    # Verify-only mode — check artifacts without retraining
    if args.verify_only:
        logger.info("=== VERIFY-ONLY: checking output artifacts (no training) ===")
        ok = verify_output_artifacts(args)
        sys.exit(0 if ok else 1)

    # Dry run — validate pipeline without training
    if args.dry_run:
        dry_run(args)
        return  # dry_run calls sys.exit()

    # Check training script exists
    if not _TRAIN_SCRIPT.exists():
        logger.error("Training script not found: %s", _TRAIN_SCRIPT)
        sys.exit(1)

    # Run training
    report = run_training(args)

    # Write horizon metadata and full training report
    write_horizon_meta(args, report)

    # CI gate: verify all expected artifacts were written
    artifacts_ok = verify_output_artifacts(args)
    if not artifacts_ok:
        logger.error("Retrain completed but artifact verification failed. Check the logs above for missing files.")
        sys.exit(1)

    # Print summary
    print_horizon_summary(args, report)


if __name__ == "__main__":
    main()
