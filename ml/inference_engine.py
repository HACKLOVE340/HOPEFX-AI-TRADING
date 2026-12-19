# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
ml/inference_engine.py
======================
Enhanced live inference engine — production-grade signal generation.

Pipeline (in order)
-------------------
1. MacroStore alignment  — daily macro features forward-filled to H1 bars
2. MTF fusion            — daily/H4 regime context appended to feature matrix
3. Extended features     — 200+ feature builder (features_extended.py)
4. Online learner update — SGD adapter updates on confirmed fills (Phase 3 gate)
5. Ensemble prediction   — advanced_oos.pkl stacking ensemble
6. Confidence calibration— isotonic-calibrated probability → confidence score
7. Signal thresholding   — long/short/neutral with asymmetric thresholds

All steps degrade gracefully: if any component is unavailable the engine
falls back to the next available layer, never raising to the caller.

Usage
-----
    from ml.inference_engine import get_inference_engine

    engine = get_inference_engine()
    signal = engine.predict(ohlcv_df, symbol="XAU_USD")
    # signal = {"direction": "long", "confidence": 0.72, "probability": 0.86, ...}
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import math
import logging
import os
import time
from collections import deque
from datetime import datetime, timezone

UTC = timezone.utc
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

from ml.feature_set import FeatureSetMismatchError

#: A scorer that does not expose `last_scored_features` at all (a legacy or
#: stub predictor) is distinguished from one that reports None ("did not score").
_NOT_REPORTED = object()
from ml.model_paths import model_dir as _model_dir
from ml.model_paths import packaged_model_dir as _packaged_model_dir
from ml.artifact_provenance import recorded_digest_fields as _recorded_digest_fields
from ml.artifact_provenance import sidecar_digest as _sidecar_digest
from ml.prediction_contract import PredictionContract
from ml.prediction_contract import attach as _attach_contract

# This used to be the packaged path computed from __file__, which ignored
# ML_MODEL_DIR — so retrained artifacts were never the ones served.
_SAVED = _model_dir()


# The directory the environment named at import, so a deliberate reassignment
# of _SAVED can be told apart from the configured default.
_ENV_RESOLVED = _model_dir()
_PACKAGED = _packaged_model_dir()


def _saved(name: str) -> Path:
    """Resolve artifact *name* under `_SAVED` only.

    `_SAVED` is a seam callers reassign to isolate a directory; the fallback
    from a packaged directory could silently substitute different artifact
    bytes when the selected path is absent, so it is deliberately not used.
    """
    return _SAVED / name


_MIN_BARS = 100
_THRESHOLD_LONG = float(os.getenv("SIGNAL_THRESHOLD_LONG", "0.58"))
_THRESHOLD_SHORT = float(os.getenv("SIGNAL_THRESHOLD_SHORT", "0.42"))
_ONLINE_LEARNING_ENABLED = os.getenv("FEATURE_ONLINE_LEARNING", "false").lower() == "true"
_MTF_FUSION_ENABLED = os.getenv("FEATURE_MTF_FUSION", "true").lower() == "true"

# Rolling window size for non-neutral rate tracking
_SIGNAL_WINDOW = int(os.getenv("SIGNAL_QUALITY_WINDOW", "100"))

# ── Stale model detection ─────────────────────────────────────────────────────
# Block inference when the model file is older than MODEL_MAX_AGE_DAYS.
# Default: 30 days.  Set to 0 to disable the check.
_MODEL_MAX_AGE_DAYS = float(os.getenv("MODEL_MAX_AGE_DAYS", "30"))

# STALE_MODEL_BLOCK controls what happens when the model is stale:
#   true  (default in production) — raise RuntimeError, block all inference.
#         The pre-trade gate catches this and blocks the trade.
#   false — degrade to neutral signal (warn-only, legacy behaviour).
#
# In production a stale model is a known-bad state: the operator must retrain
# or explicitly set STALE_MODEL_BLOCK=false to acknowledge the risk.
_STALE_MODEL_BLOCK: bool = os.getenv("STALE_MODEL_BLOCK", "true").lower() == "true"

# ── Feature drift guard ───────────────────────────────────────────────────────
# Block when live feature means deviate from training means by more than
# DRIFT_Z_THRESHOLD standard deviations.
#
# Default: blocking, at 3.0 — ADR 0019, accepted 2026-11-04. Four of the five
# surfaces that deploy this system already set `DRIFT_BLOCK=true`, and the chart
# ArgoCD syncs already sets the threshold to 3.0; the code default was the
# outlier, and a guard that is off where it is developed is a guard nobody
# watches. `DRIFT_BLOCK=false` remains available and is now a deliberate
# statement rather than the default nobody chose.
#
# What made blocking safe was separating absence from drift, and that is in
# `_check_feature_drift`: a feature whose live value is exactly zero while the
# training mean is not is *imputed*, recorded separately, and excluded from the
# z-score. Measured before the separation (scripts/drift_guard_report.py): 103 of
# 176 features were zero-filled and 12 of the 14 over the threshold were among
# them, so blocking then would have halted trading for a dead feed and reported
# `feature_drift`. A dead feed is now an absence ERROR and a degraded
# data-quality reading, and distribution change is what the drift gate acts on.
_DRIFT_Z_THRESHOLD = float(os.getenv("DRIFT_Z_THRESHOLD", "3.0"))
_DRIFT_BLOCK = os.getenv("DRIFT_BLOCK", "true").lower() == "true"

# ── Model quality gate ────────────────────────────────────────────────────────
# `ml/model_quality_gate.py` is consulted on every predict(). It was built
# fail-closed, tested, and called by nothing — while predict() made the same
# three judgements inline, as strings in the evidence blob, against a bare
# 0.3 literal. These are that literal and its siblings, named once so the
# boundary has a single definition rather than one per read site.
#
# The floor below is the value predict() already used to call data quality
# "valid" rather than "degraded"; the drift ceiling is _DRIFT_Z_THRESHOLD, the
# constant the drift guard already enforces. Neither is a new number.
_MIN_DATA_QUALITY = float(os.getenv("MIN_DATA_QUALITY", "0.3"))
# 1.0 requires a fitted isotonic calibrator; 0.0 tolerates a raw probability,
# which is the current deployment's actual state — isotonic_calibrator.pkl is
# absent, so every prediction today is served uncalibrated. Defaulting to 0.0
# keeps that tolerated and *recorded* rather than silently unnoticed.
_MIN_CALIBRATION = float(os.getenv("MIN_CALIBRATION", "0.0"))
# Fails closed by default, everywhere — ADR 0019 rider 1. It used to depend on
# `APP_ENV`, so the same build blocked in production and warned in development,
# and nothing said which one a given run had taken. The escape hatch is the flag
# itself: `MODEL_QUALITY_BLOCK=false` is a statement an operator makes on the
# record, not an implicit consequence of the environment name. The underlying
# reason the rider exists is the drift gate: this gate reads the same z-score, so
# leaving one on and the other off made the two disagree about one prediction.
_MODEL_QUALITY_BLOCK = os.getenv("MODEL_QUALITY_BLOCK", "true").lower() == "true"
# Rolling window of recent feature vectors for drift detection
_DRIFT_WINDOW = int(os.getenv("DRIFT_WINDOW", "50"))
# Fraction of the live feature vector that must be present in the training
# stats before the guard counts as running. `_check_feature_drift` skips any
# live feature it has no training stats for; if that skips most of them, the
# guard produces a clean result from measuring almost nothing while still
# reporting itself active — the S4-05 mistake one level down. Coverage below
# this floor is treated as "guard off", not "no drift".
_DRIFT_MIN_COVERAGE = float(os.getenv("DRIFT_MIN_COVERAGE", "0.5"))

# ── Prometheus metrics (optional — degrades gracefully if not installed) ──────


def _prefix_counts(names: list[str]) -> dict[str, int]:
    """Group feature names by their leading token, most common first.

    Feature names in this codebase are prefixed by origin (``dl_`` for
    data-layer injections, ``cot_`` for positioning, ``im_`` for intermarket…),
    so the prefix is what tells an operator whether a coverage gap is one block
    of features from a single source or scattered noise.
    """
    from collections import Counter

    counts = Counter(name.split("_")[0] for name in names)
    return dict(counts.most_common())


def _init_prometheus() -> Any:
    """
    Initialise Prometheus counters/gauges/histograms with dedup guard.

    Returns a metrics namespace, or a no-op stub when prometheus_client
    is not installed or metrics are already registered (hot-reload safe).
    """

    class _Noop:
        class _C:
            def labels(self, **_kw: Any) -> Any:
                return self

            def inc(self, *a: Any, **kw: Any) -> Any:
                pass

            def observe(self, *a: Any, **kw: Any) -> Any:
                pass

            def set(self, *a: Any, **kw: Any) -> Any:
                pass

        def __getattr__(self, _name: str) -> Any:
            return self._C()

    try:
        from prometheus_client import REGISTRY, Counter, Gauge, Histogram

        def _counter(name: str, doc: str, labels: Any = None) -> Any:
            try:
                return Counter(name, doc, labels or [])
            except ValueError:
                return REGISTRY._names_to_collectors.get(name)

        def _histogram(name: str, doc: str, labels: Any = None, buckets: Any = None) -> Any:
            kw = {"labelnames": labels or []}
            if buckets:
                kw["buckets"] = buckets
            try:
                return Histogram(name, doc, **kw)  # type: ignore[arg-type]
            except ValueError:
                return REGISTRY._names_to_collectors.get(name)

        def _gauge(name: str, doc: str, labels: Any = None) -> Any:
            try:
                return Gauge(name, doc, labels or [])
            except ValueError:
                return REGISTRY._names_to_collectors.get(name)

        class _Metrics:
            predict_total = _counter(
                "hopefx_inference_predict_total",
                "Total inference predictions",
                ["symbol", "direction"],
            )
            predict_latency = _histogram(
                "hopefx_inference_predict_latency_seconds",
                "Inference prediction latency in seconds",
                ["symbol"],
                buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0],
            )
            fallback_total = _counter(
                "hopefx_inference_fallback_total",
                "Fallback (non-model) predictions",
                ["symbol", "reason"],
            )
            confidence_gauge = _gauge(
                "hopefx_inference_last_confidence",
                "Last prediction confidence score",
                ["symbol"],
            )
            data_quality_gauge = _gauge(
                "hopefx_inference_data_quality",
                "Last orchestrator data quality score",
                ["symbol"],
            )
            model_version_info = _gauge(
                "hopefx_inference_model_version_info",
                "Active model version (label only)",
                ["model_id"],
            )
            rollback_total = _counter(
                "hopefx_inference_rollback_total",
                "Model rollback count",
                ["reason"],
            )

        return _Metrics()

    except ImportError:
        logger.debug(
            "prometheus_client not installed — inference metrics disabled. Install with: pip install prometheus-client"
        )
        return _Noop()
    except Exception as exc:
        logger.debug("Prometheus init error (inference_engine): %s", exc)
        return _Noop()


_PROM = _init_prometheus()


# ── Model provenance: how old is this model, really? ──────────────────────────
#
# This was `model_path.stat().st_mtime`. Reproduced on a disposable file before
# the fix:
#
#     90-day-old artifact           -> stale=True   age=90.0
#     same bytes, timestamp touched -> stale=False  age=0.0
#
# No retraining occurred. Every ordinary operational act writes that timestamp —
# `git checkout`, `docker build`, `cp -r`, `rsync` without `-t`, restoring a
# backup — so the gate that exists to stop the platform trading on an
# out-of-date model was cleared by the act of deploying the out-of-date model.
# It failed in the unsafe direction and said nothing.
#
# Age is now read from a timestamp bound to the artifact's SHA-256 in
# `registry.json`, which makes it a property of the BYTES: nothing that copies
# or rewrites the file can change it, and the only thing that can is training a
# new model and registering it.

# A future date beyond this is a broken clock or a forged record, not a model
# trained tomorrow. Without the check the subtraction yields a negative age and
# the model is fresh forever — the same unsafe direction as the mtime.
_PROVENANCE_FUTURE_TOLERANCE_S = 300.0


def _contract_refusal_reason(ohlcv: pd.DataFrame) -> str:
    """Why `ensure_daily` refused: too few bars, or an unproven timeframe.

    `ensure_daily` returns None for both. Probing it with `min_bars=0` separates
    them: if the timeframe contract passes, the only failing check is the bar
    count, so the reason is `insufficient_bars`. Otherwise the contract itself is
    unproven (intraday cadence, no timestamps, invalid cadence).
    """
    try:
        from ml.daily_aggregator import ensure_daily

        if ensure_daily(ohlcv, min_bars=0) is not None:
            return "insufficient_bars"
    except Exception as exc:
        logger.debug("contract probe failed: %s", exc)
    return "timeframe_contract_unproven"


@functools.lru_cache(maxsize=32)
def _model_sha256(path_str: str, size: int, mtime_ns: int) -> str:
    """The artifact's digest, cached.

    `size` and `mtime_ns` are cache-invalidation inputs ONLY — never an answer.
    A touch changes mtime, so the digest is recomputed, and the recomputation
    returns the same digest and therefore the same age. That is the point.
    """
    h = hashlib.sha256()
    with open(path_str, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _parse_provenance_time(raw: object) -> float | None:
    """An ISO-8601 instant as epoch seconds, or None if it is not one."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except (ValueError, TypeError):
        return None
    if parsed.tzinfo is None:
        # A naive stamp is ambiguous; read it as UTC rather than as local time,
        # which would shift a model's age by the deployment's offset.
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def _model_training_time(model_path: Path) -> tuple[float | None, str]:
    """When the model in `model_path` was trained, and why if that is unknown.

    Returns `(epoch_seconds, "")` when a registry entry's `sha256` matches the
    artifact's actual digest and carries a usable timestamp; otherwise
    `(None, reason)`. Every caller treats a reason as STALE — see the fail-closed
    note in `_check_model_staleness`.

    `trained_at` is preferred and `registered_at` is the fallback.  Only the
    manifest's selected active/authoritative entry is eligible: looking across
    every matching historical entry allowed a contradictory future timestamp
    or stale metric record to become serving evidence.  Duplicate records are
    checked for conflicting evaluation fields and refuse freshness when they
    disagree, unless explicitly marked historical (``authoritative: false``).
    """
    registry_path = _saved("registry.json")
    if not registry_path.exists():
        return None, f"no provenance registry at {registry_path}"

    try:
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        versions = registry["versions"]
        if not isinstance(versions, dict):
            raise TypeError("versions is not an object")
    except Exception as exc:
        return None, f"provenance registry is unreadable ({exc})"

    try:
        stat = model_path.stat()
        digest = _model_sha256(str(model_path), stat.st_size, stat.st_mtime_ns)
    except OSError as exc:
        return None, f"the model artifact could not be read ({exc})"

    selected_name = registry.get("authoritative_version") or registry.get("active_version")
    if not isinstance(selected_name, str) or not selected_name.strip():
        return None, "provenance registry has no selected active/authoritative version"
    entry = versions.get(selected_name)
    if not isinstance(entry, dict) or entry.get("sha256") != digest:
        return None, f"no registry entry matches this artifact's sha256 {digest[:12]}…"
    if registry.get("authoritative_version") and entry.get("authoritative") is not True:
        return None, "selected registry entry is not marked authoritative"

    # Historical duplicate rows are retained for auditability, but cannot
    # override the selected row.  If one repeats a metric with a different
    # value and is not explicitly historical, provenance is ambiguous.
    for other_name, other in versions.items():
        if other_name == selected_name or not isinstance(other, dict) or other.get("sha256") != digest:
            continue
        if other.get("authoritative") is False:
            continue
        for field_name in ("oos_accuracy", "oos_auc", "oos_p_value", "n_trades", "feature_count"):
            if (
                entry.get(field_name) is not None
                and other.get(field_name) is not None
                and entry[field_name] != other[field_name]
            ):
                return None, f"contradictory {field_name} in registry entries {selected_name!r} and {other_name!r}"

    sidecar = model_path.with_name(f"{model_path.stem}_meta.json")
    if sidecar.exists():
        try:
            metadata = json.loads(sidecar.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return None, f"authoritative model metadata is unreadable ({exc})"
        recorded_digest, digest_why = _sidecar_digest(metadata)
        if recorded_digest is not None and recorded_digest != digest:
            return None, "authoritative model metadata sha256 does not match the artifact"
        if recorded_digest is None and _recorded_digest_fields(metadata):
            # Two known fields that disagree are not an absence. A sidecar that
            # contradicts itself about which artifact these metrics belong to cannot
            # be used to date that artifact.
            return None, f"authoritative model metadata contradicts itself about the artifact's digest: {digest_why}"
        if recorded_digest is None:
            # The check is skipped, because the freshness evidence in play is the
            # *registry* entry, and that is already bound to the artifact's digest
            # above (`entry["sha256"] != digest` refuses). The sidecar digest only
            # guards against a sidecar contradicting that entry, so its absence does
            # not grant unbound freshness. What changes here is that the absence is
            # reported: before 2026-10-13 this reader asked only for
            # `artifact_sha256`, so a sidecar carrying the canonical `model_sha256`
            # was skipped silently — even when it contradicted the artifact.
            logger.warning("Model sidecar records no artifact digest: %s", digest_why)
        for field_name in ("oos_accuracy", "oos_auc", "oos_p_value", "n_trades", "feature_count", "horizon"):
            registry_field = "target_horizon_bars" if field_name == "horizon" else field_name
            if (
                metadata.get(field_name) is not None
                and entry.get(registry_field) is not None
                and metadata[field_name] != entry[registry_field]
            ):
                return None, f"contradictory {field_name} between registry and hash-bound metadata"

    stamp = None
    for field_name in ("trained_at", "registered_at"):
        stamp = _parse_provenance_time(entry.get(field_name))
        if stamp is not None:
            break
    if stamp is None:
        return None, "the selected registry entry records no usable trained_at/registered_at"

    if stamp > time.time() + _PROVENANCE_FUTURE_TOLERANCE_S:
        return None, "the recorded training time is in the future"
    return stamp, ""


class InferenceEngine:
    """
    Full-stack live inference engine.

    Combines MacroStore, MTF fusion, 200+ features, online learner,
    and calibrated ensemble into a single predict() call.
    """

    def __init__(self) -> None:
        self._predictor = None  # AdvancedModelPredictor (advanced_oos.pkl)
        self._online_learner = None  # SGD online adapter
        self._calibrator = None  # isotonic calibrator (fitted on OOS proba)
        self._last_predict_ms: float = 0.0
        self._predict_count: int = 0
        self._fallback_count: int = 0
        # Whether feature-drift detection has usable training stats.
        # False means the guard is DISABLED, which _check_feature_drift
        # otherwise reports indistinguishably from 'no drift' (S4-05).
        self._drift_stats_available: bool = False
        self._drift_stats_warned: bool = False
        self._quality_unmeasured_warned: bool = False
        # The typed record for the most recent prediction. `predict()` returns
        # a dict for its existing consumers; this is the same prediction as an
        # object that says where it came from. None until the first call.
        self._last_contract: PredictionContract | None = None
        # How much of the live feature vector the training stats actually cover.
        # A stats file whose feature names do not match what the model produces
        # leaves the guard measuring nothing while looking healthy, so coverage
        # is part of "active" rather than a separate diagnostic.
        self._drift_covered: int = 0
        self._drift_total: int = 0
        # Until the guard actually runs there is no diagnosis to report. This
        # used to start at "no_training_stats", which is the reason for a
        # MISSING artifact — so a freshly built engine with a perfectly good
        # feature_stats.json reported that the file was absent, and an
        # operator was sent to retrain a model that was fine. The buffer
        # needs _DRIFT_WINDOW predictions before any z exists, and that
        # interval is the normal state after every restart.
        self._drift_reason: str = "not_measured"
        self._drift_coverage_warned: bool = False
        # Names of the live features with no training stats, so an operator can
        # see *which* are unwatched rather than only how many.
        self._drift_uncovered: list[str] = []
        self._drift_uncovered_logged: bool = False
        # Uptime tracking — set on first predict call
        self._first_predict_at: float | None = None
        # Rolling window of signal directions for non-neutral rate
        self._signal_window: deque[str] = deque(maxlen=_SIGNAL_WINDOW)
        # Cached model metadata from advanced_oos_meta.json
        self._meta_cache: dict[str, Any] | None = None
        self._meta_mtime: float = 0.0
        # Data layer nudge tracking
        self._last_sentiment_score: float = 0.0
        self._last_macro_impact: float = 0.0
        # Rollback support — stores path to previous model for emergency revert
        self._active_model_path: Path | None = None
        self._previous_model_path: Path | None = None
        self._rollback_count: int = 0
        self._reload_failure_reason: str | None = None

        # ── Stale model detection ──────────────────────────────────────────
        # Cached result of the last staleness check (re-evaluated each call).
        self._model_stale: bool = False
        self._model_age_days: float | None = None
        #: The sha256-bound timestamp the last staleness check read, and — when
        #: there was none — why. Declared here rather than relied on via getattr,
        #: so `health()` on an engine that has never run the check reports
        #: "not measured yet" instead of raising or inventing a value.
        self._model_provenance_at: str | None = None
        self._model_provenance_reason: str = "the freshness check has not run yet"

        # ── Live accuracy monitoring (rolling 50-prediction window) ────────
        # Tracks (predicted_direction, actual_outcome) pairs; compared against
        # training OOS accuracy to detect silent model degradation.
        self._live_pred_window: deque[tuple[int, int]] = deque(maxlen=50)
        self._live_accuracy_alert_sent: bool = False

        # ── Feature drift guard ────────────────────────────────────────────
        # Rolling buffer of recent feature vectors (last _DRIFT_WINDOW rows).
        # Used to compute live feature means for KS-test drift detection.
        self._drift_buffer: deque[np.ndarray] = deque(maxlen=_DRIFT_WINDOW)
        # Warn once if drift has to fall back to the engine's own vector (S4-01).
        self._drift_scope_warned: bool = False
        # Training feature stats loaded from saved_models/feature_stats.json
        # Format: {feature_name: {"mean": float, "std": float}}
        self._train_stats: dict[str, dict] | None = None
        self._drift_detected: bool = False
        self._drift_z_max: float = 0.0  # max z-score across MEASURED features (last check)
        # Absent (zero-filled) vs genuinely drifted, kept apart so a dead feed is
        # never reported as a distribution change. See _check_feature_drift.
        self._drift_absent_count: int = 0
        self._drift_drifted_count: int = 0

    # ── Lazy loaders ──────────────────────────────────────────────────────────

    def _get_predictor(self, symbol: str | None = None) -> Any:
        if self._reload_failure_reason:
            return None
        try:
            from ml.live_inference import get_advanced_predictor

            candidate = get_advanced_predictor(symbol=symbol)
            if symbol is not None:
                return candidate
            if candidate is not self._predictor:
                previous = self._predictor
                if previous is not None:
                    previous_path = getattr(previous, "model_path", None)
                    if previous_path is not None:
                        self._previous_model_path = Path(previous_path)
                self._predictor = candidate  # type: ignore[assignment]
                self._active_model_path = Path(candidate.model_path)
                self._meta_cache = None
                logger.info(
                    "InferenceEngine serving predictor is now %s (%s)",
                    candidate.version,
                    candidate.model_path,
                )
        except Exception as exc:
            logger.debug("InferenceEngine: predictor unavailable: %s", exc)
            if symbol is not None:
                return None
        return self._predictor

    def _get_macro_df(self, ohlcv: pd.DataFrame) -> pd.DataFrame | None:
        """Align MacroStore to the OHLCV index, deduplicating the result index.

        MacroStore is now auto-populated by data_layer.feeds.macro.store_bridge
        (MacroStoreBridge) which loads FRED series on startup and refreshes daily.
        load_defaults() is kept as a CSV fallback for offline environments.
        """
        try:
            from ml.macro_store import macro_store

            if len(macro_store) == 0:
                # Check bridge via orchestrator (single entry point — never import
                # data_layer sub-modules directly from outside data_layer/).
                try:
                    from data_layer.orchestrator import orchestrator

                    if not orchestrator._macro_bridge.is_loaded:
                        logger.debug("MacroStoreBridge not yet loaded — using CSV defaults")
                except Exception as _exc:
                    logger.debug("Suppressed exception: %s", _exc)
                macro_store.load_defaults()
            macro_df = macro_store.align_to_hourly(ohlcv)
            if macro_df is None or macro_df.empty:
                return None
            # Drop duplicate index entries that cause reindex failures downstream
            if macro_df.index.duplicated().any():
                macro_df = macro_df[~macro_df.index.duplicated(keep="last")]
            return macro_df
        except Exception as exc:
            logger.debug("MacroStore alignment failed: %s", exc)
            return None

    def _get_mtf_df(self, ohlcv: pd.DataFrame, symbol: str) -> pd.DataFrame | None:
        """Get MTF regime features from MTFFusionStore."""
        if not _MTF_FUSION_ENABLED:
            return None
        try:
            from research.pipeline.mtf_fusion import _MTF_STORE_SINGLETON

            if _MTF_STORE_SINGLETON is None:
                return None
            return _MTF_STORE_SINGLETON.align_to_h1(ohlcv)
        except Exception as exc:
            logger.debug("MTF fusion unavailable: %s", exc)
            return None

    def _get_online_learner(self) -> Any:
        """
        Return the SklearnOnlineLearner singleton if online learning is enabled.

        Phase gate: when FEATURE_ONLINE_LEARNING=true the learner is always
        returned (no paper-trading gate required — the gate is enforced by the
        caller deciding whether to call update_online()).

        Falls back gracefully to None when ml.online_learner is unavailable.
        """
        if not _ONLINE_LEARNING_ENABLED:
            return None
        if self._online_learner is not None:
            return self._online_learner
        try:
            from ml.online_learner import get_online_learner

            self._online_learner = get_online_learner()  # type: ignore[assignment]
            return self._online_learner
        except Exception as exc:
            logger.debug("Online learner unavailable: %s", exc)
            return None

    def _load_calibrator(self) -> Any:
        """Load isotonic calibrator from saved_models if available."""
        if self._calibrator is not None:
            return self._calibrator
        cal_path = _saved("isotonic_calibrator.pkl")
        if not cal_path.exists():
            return None
        from ml import _verify_checksum

        if not _verify_checksum(cal_path):
            # _verify_checksum has already logged CRITICAL with the specifics.
            # `cal_path.exists()` was checked above, so False here means REFUSED
            # rather than absent — logged at ERROR because an uncalibrated engine
            # and a tampered calibrator are not the same event.
            logger.error(
                "REFUSING the isotonic calibrator at %s: it failed its integrity check. "
                "Predictions stay uncalibrated rather than being shaped by an artifact "
                "whose bytes do not match their recorded sha256.",
                cal_path,
            )
            return None

        try:
            import joblib  # type: ignore[import-untyped]

            self._calibrator = joblib.load(cal_path)  # nosec B301 - integrity-checked immediately above
            logger.debug("InferenceEngine: isotonic calibrator loaded")
            return self._calibrator
        except Exception as exc:
            logger.debug("Calibrator load failed: %s", exc)
            return None

    #: Where training writes the measured calibration of the deployed model.
    CALIBRATION_REPORT_FILE = "calibration_report.json"

    def _recorded_calibration_score(self) -> float | None:
        """The calibration score training measured, or ``None`` if it did not.

        `ml/calibration_metrics.py` computes 1 - ECE on held-out predictions and
        training writes it to ``saved_models/calibration_report.json``. This
        reads it back.

        ``None`` means nobody measured — which is NOT a pass. This used to be
        ``1.0 if self._calibrator is not None else 0.0``, i.e. whether a pickle
        had loaded: a badly-fitted calibrator scored a perfect 1.0 and cleared
        any threshold, and a well-calibrated raw model scored 0.0 and failed
        every threshold above zero. `ModelQualityGate.evaluate` already fails
        closed on a missing score, so absence stays absent.

        A report flagged `single_class` is treated as absent too: Brier is
        computable on one-class held-out data, but it says nothing about
        whether a 70% forecast happens 70% of the time.
        """
        path = _saved(self.CALIBRATION_REPORT_FILE)
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            # ERROR, not debug: this is a safety-gate input failing to load, and
            # the caller cannot tell a broken file from an unmeasured model
            # unless someone says so.
            logger.error("InferenceEngine: calibration report unreadable at %s: %s", path, exc)
            return None

        if payload.get("single_class"):
            logger.warning("InferenceEngine: calibration report is single-class — treating as unmeasured")
            return None

        score = payload.get("calibration_score")
        if not isinstance(score, (int, float)) or not math.isfinite(float(score)):
            logger.error("InferenceEngine: calibration_score missing or non-finite in %s", path)
            return None
        return float(score)

    # ── Feature building ──────────────────────────────────────────────────────

    def _build_features(
        self,
        ohlcv: pd.DataFrame,
        macro_df: pd.DataFrame | None,
        mtf_df: pd.DataFrame | None,
        symbol: str,
    ) -> pd.DataFrame | None:
        """
        Build 200+ feature matrix with real-time data layer injection.

        Uses build_extended_features_with_data_layer() which injects
        microstructure, sentiment, and macro calendar features from the
        orchestrator at the last bar's timestamp (causal, no look-ahead).

        Falls back to build_extended_features() if the data layer is
        unavailable (e.g. during backtesting without a live orchestrator).

        Validation gates applied after building:
          1. Empty / None result → return None with WARNING.
          2. NaN/Inf in any feature → abstain (return None) with WARNING.
          3. Feature count mismatch vs expected → log WARNING.
        """
        try:
            # Deduplicate OHLCV index before feature building — duplicate
            # timestamps cause reindex failures inside advanced_features.py
            if ohlcv.index.duplicated().any():
                ohlcv = ohlcv[~ohlcv.index.duplicated(keep="last")]

            # Prefer the data-layer-aware builder (live inference path)
            try:
                from ml.features_extended import build_extended_features_with_data_layer

                X, _ = build_extended_features_with_data_layer(
                    ohlcv=ohlcv,
                    macro_df=macro_df,
                    horizon=1,
                    use_filtered_target=False,
                    drop_unlabelled=False,  # A0 D1: keep the newest bar, whose label is unknowable
                    compute_target=False,  # inference does not build future labels
                    min_move_atr=0.0,
                )
                logger.debug(
                    "InferenceEngine: built %d features via data_layer path for %s",
                    len(X.columns) if X is not None and not X.empty else 0,
                    symbol,
                )
            except Exception as dl_exc:
                # WARNING, not debug: this switches to a REDUCED feature set
                # (no microstructure/sentiment/macro injection). If the model
                # was trained with those families, scoring without them is
                # train/serve skew — and at debug level a permanent switch was
                # invisible at production log level.
                # See docs/HARDENING_BACKLOG.md S4-06.
                logger.warning(
                    "InferenceEngine: data-layer feature builder unavailable (%s) — falling back to "
                    "build_extended_features WITHOUT microstructure/sentiment/macro features. "
                    "Predictions are being made on a reduced feature set.",
                    dl_exc,
                )
                with contextlib.suppress(Exception):
                    _PROM.fallback_total.labels(symbol=symbol, reason="reduced_feature_set").inc()
                from ml.features_extended import build_extended_features

                X, _ = build_extended_features(
                    ohlcv,
                    macro_df=macro_df,
                    horizon=1,
                    use_filtered_target=False,
                    drop_unlabelled=False,  # A0 D1: keep the newest bar, whose label is unknowable
                    compute_target=False,  # inference does not build future labels
                    min_move_atr=0.0,
                )

            if X is None or X.empty:
                logger.warning(
                    "InferenceEngine._build_features: feature builder returned empty/None for %s — "
                    "falling back to neutral signal",
                    symbol,
                )
                return None

            # Append MTF regime columns — shift by 1 bar to enforce causal alignment
            # (prevents the current in-progress D1/H4 bar from leaking into H1 features)
            mtf_added: list[str] = []
            if mtf_df is not None and not mtf_df.empty:
                try:
                    mtf_causal = mtf_df.shift(1)  # use prior completed bar only
                    # No fill: an unmeasured regime column stays NaN and Gate 1 abstains.
                    mtf_aligned = mtf_causal.reindex(X.index).ffill()
                    new_cols = [c for c in mtf_aligned.columns if c not in X.columns]
                    if new_cols:
                        X = pd.concat([X, mtf_aligned[new_cols]], axis=1)
                        mtf_added = list(new_cols)
                        logger.debug("MTF: appended %d causal columns for %s", len(new_cols), symbol)
                except Exception as mtf_exc:
                    logger.debug("MTF append failed: %s", mtf_exc)

            X = X.iloc[[-1]]  # last bar only

            # The optional add-on columns (data-layer dl_* and MTF regime) that
            # nothing measured for this bar are dropped, not zero-filled. X is
            # a validation frame only: the predictor rebuilds its own features
            # from the OHLCV, and training never sees dl_* (A13). Gate 1 below
            # still refuses a NaN in any column built from the bars themselves.
            # Until 2026-12-13 these columns were filled with 0.0 or a neutral
            # placeholder and passed the gate as readings.
            optional = [c for c in X.columns if str(c).startswith("dl_") or c in mtf_added]
            if optional:
                last = X[optional].iloc[-1]
                unmeasured = [c for c in optional if not np.isfinite(float(last[c]))]
                if unmeasured:
                    X = X.drop(columns=unmeasured)
                    logger.debug(
                        "InferenceEngine: %d optional feature(s) unmeasured for %s, left out: %s",
                        len(unmeasured),
                        symbol,
                        unmeasured[:10],
                    )

            # ── Feature validation ────────────────────────────────────────────
            # Gate 1: NaN / Inf check — garbage features → garbage predictions.
            # Gates 1 and 2 now ABSTAIN rather than impute-and-trade.
            #
            # Imputing NaN with 0.0 is not neutral in this feature space: a
            # z-score of 0 means "exactly average", an RSI-derived feature at 0
            # means "maximally oversold". Filling a broken feed with zeros does
            # not produce an uncertain prediction — it produces a *confident*
            # one, drawn from a region the model was trained to read as a strong
            # signal. A feed outage therefore yielded high-confidence trades
            # rather than abstention. Likewise the >95%-zero check diagnosed a
            # "possible silent upstream data failure" and then returned the
            # vector for trading. See docs/HARDENING_BACKLOG.md S4-02/S4-03.
            if self._features_are_unusable(X, symbol=symbol):
                return None

            return X

        except Exception as exc:
            logger.warning(
                "InferenceEngine._build_features: failed for %s: %s — returning neutral",
                symbol,
                exc,
            )
            return None

    def _features_are_unusable(self, X: pd.DataFrame, symbol: str = "?") -> bool:
        """True when the feature vector must not be scored.

        Two conditions, both previously logged and then ignored:

        * any NaN/Inf value — see the note in ``_build_features`` on why
          imputing zero produces confident wrong predictions rather than
          uncertain ones;
        * a vector that is >95% zeros, which the code itself describes as a
          "possible silent upstream data failure".

        Returning True routes the caller to its existing neutral/abstain path.
        """
        try:
            if X is None or X.empty:
                return True

            numeric = X.select_dtypes(include=[np.number])
            if numeric.empty:
                logger.warning("InferenceEngine: no numeric features for %s — abstaining", symbol)
                return True

            nan_cols = numeric.columns[numeric.isnull().any()].tolist()
            inf_cols = numeric.columns[np.isinf(numeric).any()].tolist()  # type: ignore[call-overload]
            bad_cols = sorted(set(nan_cols + inf_cols))
            if bad_cols:
                logger.warning(
                    "InferenceEngine: %d features contain NaN/Inf for %s: %s — ABSTAINING. "
                    "Zero-imputing these would produce a confident prediction from corrupt input.",
                    len(bad_cols),
                    symbol,
                    bad_cols[:10],
                )
                self._fallback_count += 1
                with contextlib.suppress(Exception):
                    _PROM.fallback_total.labels(symbol=symbol, reason="nan_features").inc()
                return True

            non_zero_pct = float((numeric != 0).values.mean())
            if non_zero_pct < 0.05:
                logger.warning(
                    "InferenceEngine: feature vector for %s is >95%% zeros (non_zero_pct=%.3f) — "
                    "ABSTAINING. Probable silent upstream data failure; check gold feed and macro pipeline.",
                    symbol,
                    non_zero_pct,
                )
                self._fallback_count += 1
                with contextlib.suppress(Exception):
                    _PROM.fallback_total.labels(symbol=symbol, reason="all_zero_features").inc()
                return True

            return False
        except Exception as exc:
            # Fail closed: if usability cannot be established, do not score.
            logger.warning("InferenceEngine: feature usability check failed for %s: %s — abstaining", symbol, exc)
            return True

    def drift_guard_active(self) -> bool:
        """Whether feature-drift detection is actually running.

        ``_check_feature_drift`` returns ``False`` ("no drift") when the
        training-stats file is absent, which is indistinguishable from a clean
        result. Exposing this lets health checks and operators see that the
        guard is disabled rather than passing. See S4-05.

        "Running" requires both halves: stats that loaded, *and* stats that
        cover enough of the live feature vector to be measuring the model. A
        file describing a stale feature schema satisfies the first and not the
        second, and would otherwise report a clean result from comparing
        nothing.
        """
        return bool(getattr(self, "_drift_stats_available", False))

    def drift_status(self) -> dict[str, Any]:
        """Why the drift guard is or is not running.

        ``drift_guard_active()`` answers yes/no; the fixes for the two "no"
        cases are different. ``no_training_stats`` means the artifact is absent
        — regenerate it by retraining. ``insufficient_coverage`` means the
        artifact is present but describes features the model no longer
        produces — the schema moved and the stats were not regenerated with it.
        ``not_measured`` means the artifact is present and the guard has simply
        not seen ``_DRIFT_WINDOW`` predictions yet — the normal state after every
        restart. It used to be reported as ``no_training_stats``, which named
        the wrong remedy.
        """
        reason = self._drift_reason
        if reason == "not_measured":
            # "not measured" is not a diagnosis until we know whether the input
            # actually exists. Resolve it here rather than guessing at
            # construction time, so the answer describes the tree that is
            # running rather than the one the object was built beside.
            reason = "no_training_stats" if self._load_train_stats() is None else "not_measured"
            self._drift_reason = reason
        return {
            "active": self.drift_guard_active(),
            "reason": reason,
            "buffer": len(getattr(self, "_drift_buffer", ())),
            "window": _DRIFT_WINDOW,
            "covered": self._drift_covered,
            "total": self._drift_total,
            "min_coverage": _DRIFT_MIN_COVERAGE,
            "drift_detected": bool(getattr(self, "_drift_detected", False)),
            "z_max": float(getattr(self, "_drift_z_max", 0.0) or 0.0),
            # Absent and drifted, side by side, so an operator can tell a dead
            # feed from a distribution change without reading logs. `z_max` is
            # over MEASURED features only; a high absent count means the number
            # beside it describes a shrinking slice of the vector.
            "absent_features": int(getattr(self, "_drift_absent_count", 0)),
            "drifted_features": int(getattr(self, "_drift_drifted_count", 0)),
            # Which features are unwatched. "170 of 229 covered" does not tell
            # an operator whether the gap is one stale block or scattered
            # across the vector, and the two have different remedies.
            "uncovered": sorted(getattr(self, "_drift_uncovered", [])),
            "uncovered_by_prefix": _prefix_counts(getattr(self, "_drift_uncovered", [])),
        }

    # ── Calibration ───────────────────────────────────────────────────────────

    def _calibrate(self, raw_prob: float) -> float:
        """Apply isotonic calibration if available, else return raw probability."""
        cal = self._load_calibrator()
        if cal is None:
            return raw_prob
        try:
            calibrated = cal.predict([[raw_prob]])[0]
            return float(np.clip(calibrated, 0.0, 1.0))
        except Exception:
            return raw_prob

    # ── Online learner update ─────────────────────────────────────────────────

    def update_online(
        self,
        ohlcv: pd.DataFrame,
        label: int,
        predicted_direction: int | None = None,
    ) -> None:
        """
        Record a confirmed fill outcome for live-accuracy monitoring.

        Called by the broker callback when a paper/live trade closes.
        A profitability label is not the learner's one-bar market-direction
        target, and this callback does not carry a timestamped realized next
        bar. It must not be converted into synthetic price data for training.

        Parameters
        ----------
        ohlcv               : OHLCV DataFrame for the bars that produced the signal
        label               : 1 = profitable outcome, 0 = loss
        predicted_direction : The model's predicted direction (1/0) at signal time.
                              When provided, recorded in the live accuracy window.
        """
        # Record prediction vs outcome for live accuracy monitoring
        if predicted_direction is not None:
            self._live_pred_window.append((predicted_direction, label))
            self._check_live_accuracy_degradation()

        logger.debug(
            "InferenceEngine: recorded fill outcome label=%d; skipping online fit because no realized next-bar target was supplied",
            label,
        )

    def _check_live_accuracy_degradation(self) -> None:
        """Compare rolling live accuracy against training OOS baseline; warn if degraded."""
        if len(self._live_pred_window) < 20:
            return
        correct = sum(1 for pred, actual in self._live_pred_window if pred == actual)
        live_acc = correct / len(self._live_pred_window)

        meta = self._load_meta()
        oos_acc_raw = meta.get("oos_accuracy") or meta.get("accuracy") if meta else None
        if oos_acc_raw is None:
            return
        try:
            oos_acc = float(oos_acc_raw)
        except (TypeError, ValueError):
            return

        degradation = oos_acc - live_acc
        if degradation > 0.05:  # live accuracy dropped >5pp below training OOS
            if not self._live_accuracy_alert_sent:
                logger.warning(
                    "InferenceEngine: live accuracy degradation detected — "
                    "live=%.1f%% vs OOS=%.1f%% (delta=%.1f%%) over last %d predictions",
                    live_acc * 100,
                    oos_acc * 100,
                    degradation * 100,
                    len(self._live_pred_window),
                )
                self._live_accuracy_alert_sent = True
        else:
            self._live_accuracy_alert_sent = False  # reset when accuracy recovers

    # ── Stale model detection ─────────────────────────────────────────────────

    def _check_model_staleness(self, model_path: Path | None = None) -> bool:
        """
        Return True when the active model was TRAINED more than
        MODEL_MAX_AGE_DAYS ago.

        Age comes from `_model_training_time()`, which reads a timestamp bound to
        the artifact's sha256 in registry.json. It used to come from the file's
        mtime, which meant copying or touching the artifact reset its age without
        retraining anything — see the note above that function.
        When MODEL_MAX_AGE_DAYS=0 the check is disabled and always returns False.

        When STALE_MODEL_BLOCK=true (default) the caller raises RuntimeError
        so the pre-trade gate blocks the trade.  When false, the caller
        degrades to a neutral signal (warn-only legacy mode).

        Side-effects: updates self._model_stale and self._model_age_days.
        """
        if _MODEL_MAX_AGE_DAYS <= 0:
            self._model_stale = False
            self._model_age_days = None
            self._model_provenance_at = None
            self._model_provenance_reason = "the freshness check is disabled (MODEL_MAX_AGE_DAYS=0)"
            return False

        model_path = model_path or self._active_model_path or (_saved("advanced_oos.pkl"))
        if not model_path.exists():
            # No model file — not stale (just unavailable; handled elsewhere)
            self._model_stale = False
            self._model_age_days = None
            self._model_provenance_at = None
            self._model_provenance_reason = "no model artifact on disk"
            return False

        try:
            trained_at, reason = _model_training_time(model_path)
            # Kept so `health()` can say WHERE the age came from. `health` also
            # reports `last_trained_at` from advanced_oos_meta.json, and the two
            # disagree by 86 days on the committed artifact (meta 2026-06-26,
            # earliest registry version carrying this sha256 2026-04-01). That
            # disagreement is real and predates this gate — the mtime it used to
            # read, 0.69 days, agreed with neither, which is why nobody saw it.
            # Reconciling them is an ML-side decision; what this owes an operator
            # is that the number it BLOCKS on is attributable rather than a third
            # unexplained figure on the same screen.
            self._model_provenance_at = (
                datetime.fromtimestamp(trained_at, timezone.utc).isoformat() if trained_at is not None else None
            )
            self._model_provenance_reason = reason
            if trained_at is None:
                # Fail CLOSED. "I cannot tell you how old this model is" and
                # "this model is current" are different answers, and only one of
                # them is safe to trade on. Logged at ERROR, not DEBUG: a gate
                # refusing for a reason nobody reads is the shape this
                # repository calls a dead control.
                logger.error(
                    "STALE MODEL (provenance): %s — %s. Treating as stale; "
                    "register the artifact in registry.json with its sha256 and a "
                    "trained_at, or set MODEL_MAX_AGE_DAYS=0 to disable the check deliberately.",
                    model_path.name,
                    reason,
                )
                self._model_age_days = None
                self._model_stale = True
                return True

            age_days = (time.time() - trained_at) / 86_400.0
            self._model_age_days = round(age_days, 2)
            self._model_stale = age_days > _MODEL_MAX_AGE_DAYS
            if self._model_stale:
                logger.warning(
                    "STALE MODEL: %s was trained %.1f days ago (max=%s days). Retrain or set MODEL_MAX_AGE_DAYS=0 to suppress.",
                    model_path.name,
                    age_days,
                    _MODEL_MAX_AGE_DAYS,
                )
            return self._model_stale
        except Exception as exc:
            # Fail CLOSED here too: an unexpected failure in the freshness check
            # is not evidence of freshness.
            logger.error("Staleness check failed; treating model as STALE: %s", exc, exc_info=True)
            self._model_age_days = None
            self._model_provenance_at = None
            self._model_provenance_reason = f"the freshness check itself failed ({exc})"
            self._model_stale = True
            return True

    # ── Feature drift guard ───────────────────────────────────────────────────

    def _load_train_stats(self) -> dict[str, dict] | None:
        """
        Load training feature statistics from saved_models/feature_stats.json.

        Format expected:
            {
              "feature_name": {"mean": 0.123, "std": 0.045},
              ...
            }

        Generated by the training pipeline (train_advanced.py) after fitting.
        Returns None when the file does not exist (drift guard disabled).
        """
        if self._train_stats is not None:
            return self._train_stats
        stats_path = _saved("feature_stats.json")
        if not stats_path.exists():
            return None
        try:
            self._train_stats = json.loads(stats_path.read_text())
            logger.info(
                "InferenceEngine: loaded feature stats for %d features from %s",
                len(self._train_stats),
                stats_path,
            )
            return self._train_stats
        except Exception as exc:
            logger.warning("feature_stats.json load failed: %s", exc)
            return None

    def _features_for_drift_check(
        self,
        scored: pd.DataFrame | None,
        fallback: pd.DataFrame | None,
    ) -> pd.DataFrame | None:
        """Choose which feature vector the drift guard should watch (S4-01).

        ``predict()`` builds its own feature matrix and the predictor builds a
        second one internally; only the predictor's reaches the model. Watching
        the engine's copy meant the guard reported on a distribution nothing
        scored — internally consistent, and blind to drift in the features that
        actually drive predictions.

        Prefer what the model saw. Fall back to the engine's own vector only
        when the predictor exposes nothing (older predictor, or a call that
        returned neutral without scoring), and say so, because that is degraded
        coverage rather than clean coverage.
        """
        if scored is not None and not scored.empty:
            return scored

        if not self._drift_scope_warned:
            logger.warning(
                "InferenceEngine: predictor did not expose the features it scored — "
                "drift is being measured on the engine's own feature vector, which "
                "the model never sees. Treat drift telemetry as indicative only "
                "(docs/HARDENING_BACKLOG.md S4-01)."
            )
            self._drift_scope_warned = True
        return fallback

    @staticmethod
    def _infer_timeframe_seconds(ohlcv: pd.DataFrame) -> int | None:
        """Return the measured bar interval, or None when it cannot be proven."""
        if not isinstance(ohlcv.index, pd.DatetimeIndex) or len(ohlcv) < 2:
            return None
        try:
            diffs = ohlcv.index.to_series().diff().dropna()
            seconds = float(diffs.median().total_seconds())
            if not np.isfinite(seconds) or seconds <= 0:
                return None
            return max(1, int(round(seconds)))
        except Exception:
            return None

    def _publish_prediction_observation(
        self,
        *,
        predictor: Any,
        ohlcv: pd.DataFrame,
        symbol: str,
        probability: float,
        direction: str,
        model_version: str,
        decision_id: str,
    ) -> bool:
        """Publish one bounded shadow-learning observation after a real score.

        Fallbacks, abstentions, unnamed feature vectors, and bars whose
        timestamp or timeframe cannot be measured emit no learning evidence.
        """
        if not model_version or model_version == "fallback":
            return False
        scored = getattr(predictor, "last_scored_features", None)
        if not isinstance(scored, pd.DataFrame) or scored.empty:
            return False
        if not isinstance(ohlcv.index, pd.DatetimeIndex) or ohlcv.empty or "close" not in ohlcv.columns:
            return False

        timeframe_s = self._infer_timeframe_seconds(ohlcv)
        if timeframe_s is None:
            return False
        target_horizon_bars = getattr(predictor, "target_horizon_bars", None)
        if target_horizon_bars is None:
            local = os.getenv("APP_ENV", "development").strip().lower()
            if local in {"development", "dev", "test", "testing", "local"}:
                target_horizon_bars = 1
        if (
            isinstance(target_horizon_bars, bool)
            or not isinstance(target_horizon_bars, int)
            or target_horizon_bars <= 0
        ):
            logger.warning(
                "InferenceEngine: scored prediction %s has no proven target horizon; "
                "continuous-learning evidence will not be emitted",
                model_version,
            )
            return False
        try:
            bar_ts = pd.Timestamp(ohlcv.index[-1])
            bar_ts = bar_ts.tz_localize("UTC") if bar_ts.tzinfo is None else bar_ts.tz_convert("UTC")
            bar_close = float(ohlcv["close"].iloc[-1])
        except Exception:
            return False
        if not np.isfinite(bar_close):
            return False

        feature_event = {
            str(name): float(value)
            for name, value in scored.iloc[-1].items()
            if isinstance(value, (int, float, np.integer, np.floating)) and np.isfinite(float(value))
        }
        if not feature_event:
            return False

        try:
            from core.task_handles import spawn
            from core.event_bus import bus as _event_bus

            spawn(
                _event_bus.publish(
                    "ml:prediction",
                    {
                        "type": "prediction",
                        "scored": True,
                        "decision_id": decision_id,
                        "symbol": symbol,
                        "probability": float(probability),
                        "direction": direction,
                        "features": feature_event,
                        "model_version": model_version,
                        "bar_timestamp": bar_ts.isoformat(),
                        "bar_close": bar_close,
                        "timeframe_s": timeframe_s,
                        "target_horizon_bars": target_horizon_bars,
                    },
                ),
                name="ml_prediction_event",
            )
            return True
        except RuntimeError:
            logger.debug("InferenceEngine: no running event loop; ml:prediction event not emitted")
        except Exception as event_exc:
            logger.debug("InferenceEngine: ml:prediction publish setup failed: %s", event_exc)
        return False

    def _model_quality_gate(self) -> Any:
        """The gate, configured from the constants this file already enforced.

        Built per call rather than cached: the thresholds are module-level and
        a test that monkeypatches one must not be defeated by an instance that
        captured the old value at construction time.
        """
        from ml.model_quality_gate import ModelQualityGate

        return ModelQualityGate(
            minimum_calibration=_MIN_CALIBRATION,
            maximum_drift=_DRIFT_Z_THRESHOLD,
            minimum_data_quality=_MIN_DATA_QUALITY,
        )

    def _evaluate_model_quality(self, *, drift_z: float | None, data_quality: float | None) -> Any:
        """Score this prediction's calibration, drift and data quality.

        Returns the snapshot, or ``None`` if the gate could not be evaluated at
        all — which is NOT the same as a pass, and `_enforce_model_quality`
        treats it accordingly.

        `drift_z` is passed through as ``None`` when drift was never measured.
        Substituting 0.0 there would report "no drift" for a guard that did not
        run, which is Rule 2's unmeasured-is-absent-never-zero, and the gate
        already fails closed on a missing score.

        Calibration is now the number training measured — 1 - ECE on held-out
        predictions, via `ml/calibration_metrics.py`, read from
        ``saved_models/calibration_report.json``.

        It used to be a *presence* signal: 1.0 if an isotonic calibrator object
        had loaded, 0.0 otherwise. That measured whether a file existed, so a
        badly-fitted calibrator passed any threshold and a well-calibrated raw
        model failed every threshold above zero.

        When no report exists, the score is ``None`` — unmeasured, not passed.
        The gate fails closed on a missing score, which is the behaviour this
        depends on rather than working around.
        """
        try:
            calibration_score = self._recorded_calibration_score()
            return self._model_quality_gate().evaluate(
                calibration_score=calibration_score,
                drift_score=drift_z,
                data_quality_score=data_quality,
            )
        except Exception:
            # Logged at ERROR, not debug: this is a safety control failing to
            # evaluate, and a handler that whispers is how the last one stayed
            # invisible. The caller decides what an unevaluable gate means.
            logger.error("InferenceEngine: model quality gate could not be evaluated", exc_info=True)
            return None

    def _enforce_model_quality(self, snapshot: Any) -> None:
        """Refuse the prediction when the gate says so and blocking is enabled.

        Raises ``RuntimeError`` specifically: `HOPEFXDecisionEngine._phase2_ml`
        treats that type as a hard ML filter and declines the trade, where any
        other exception falls back to the brain's non-ML confidence. A quality
        refusal must not degrade into "trade on less information".
        """
        if not _MODEL_QUALITY_BLOCK:
            return
        if snapshot is None:
            raise RuntimeError(
                "model quality gate could not be evaluated and MODEL_QUALITY_BLOCK=true — "
                "an unmeasured gate is not a passed gate"
            )
        # A *measured* failure blocks. An unmeasured signal is reported and does
        # not, because on this platform the calibrator is absent and the data
        # layer has no tick on most calls: refusing those would turn one absence
        # into a total inference outage, which is the same mistake the drift gate
        # made by scoring zero-filled features. The two states were one code
        # (`..._UNAVAILABLE_OR_BELOW_THRESHOLD`) until the gate separated them.
        if snapshot.blocking_reasons:
            raise RuntimeError("model quality gate failed: " + ", ".join(snapshot.blocking_reasons))
        if snapshot.unmeasured and not getattr(self, "_quality_unmeasured_warned", False):
            logger.warning(
                "InferenceEngine: model quality UNMEASURED (%s). Not counted as a pass — the "
                "gate reports it on every prediction and the evidence payload carries "
                "`model_quality_unmeasured`. Blocking acts on measured signals only; measured "
                "degradation still refuses.",
                ", ".join(snapshot.unmeasured),
            )
            self._quality_unmeasured_warned = True

    def _check_feature_drift(self, X_row: pd.DataFrame | None) -> bool:
        """
        Detect feature distribution drift using z-score comparison.

        Appends the current feature vector to the rolling drift buffer.
        When the buffer is full, computes the mean of each feature over the
        last _DRIFT_WINDOW predictions and compares it to the training mean
        using a z-score: z = |live_mean - train_mean| / max(train_std, 1e-9).

        Returns True when any feature's z-score exceeds _DRIFT_Z_THRESHOLD.

        Side-effects: updates self._drift_detected and self._drift_z_max.
        """
        if X_row is None or X_row.empty:
            # Nothing was scored, so there is nothing to measure. Reporting
            # "no drift" here would be the S4-05 mistake again.
            return False

        train_stats = self._load_train_stats()
        if train_stats is None:
            # No training stats → the guard is DISABLED, not "no drift".
            # Returning False here is indistinguishable from a clean result, so
            # a missing or unreadable stats file silently switched drift
            # detection off. Record it and say so once, loudly, so the condition
            # is visible in logs and via drift_guard_active().
            # See docs/HARDENING_BACKLOG.md S4-05.
            if self._drift_stats_available or not self._drift_stats_warned:
                logger.warning(
                    "InferenceEngine: feature-drift guard DISABLED — no training stats available. "
                    "Drift will not be detected until the stats file is restored."
                )
                self._drift_stats_warned = True
            self._drift_stats_available = False
            self._drift_reason = "no_training_stats"
            self._drift_covered = 0
            self._drift_total = len(X_row.columns)
            return False

        # Coverage check, before anything else. `_check_feature_drift` skips
        # every live feature it has no training stats for. If that skips most of
        # them the loop below still completes, max_z stays 0.0 and the result is
        # "no drift" — computed from almost nothing. Stats that describe a
        # different feature schema (an older artifact, a renamed block) are not
        # a working guard, and reporting one as active is the same error as
        # reporting a missing file as "no drift".
        col_names = list(X_row.columns)
        self._drift_total = len(col_names)
        uncovered = [name for name in col_names if name not in train_stats]
        self._drift_covered = self._drift_total - len(uncovered)
        self._drift_uncovered = uncovered
        coverage = self._drift_covered / self._drift_total if self._drift_total else 0.0

        # Which features are unwatched, not just how many. Measured on the
        # shipped stats: 59 of 229 are uncovered, from two different causes with
        # two different remedies —
        #
        #   36 dl_*  data-layer injections (microstructure, macro, sentiment)
        #            added after this model was fitted, so the training
        #            distribution genuinely has no entry for them. Only a
        #            retrain can cover these.
        #   23 others (im_, cot_, oi_, of_, ri_, inst_, amihud) which ARE in the
        #            scaler but were dropped as zero-variance: constant across
        #            the whole training set, so a z-score against them is either
        #            0 or 1e9 and never a signal.
        #
        # Reporting the count alone made those look like one problem.
        if uncovered and not self._drift_uncovered_logged:
            from collections import Counter

            groups = Counter(name.split("_")[0] for name in uncovered)
            logger.info(
                "InferenceEngine: %d/%d features are not drift-monitored (no training stats). "
                "By prefix: %s. Features added since the last retrain cannot be covered until "
                "the next one.",
                len(uncovered),
                self._drift_total,
                dict(groups.most_common(8)),
            )
            self._drift_uncovered_logged = True

        if coverage < _DRIFT_MIN_COVERAGE:
            if not self._drift_coverage_warned:
                logger.warning(
                    "InferenceEngine: feature-drift guard DISABLED — training stats cover only "
                    "%d of %d live features (%.0f%%, floor %.0f%%). The stats file describes a "
                    "different feature schema than the model produces; retrain to regenerate "
                    "ml/saved_models/feature_stats.json.",
                    self._drift_covered,
                    self._drift_total,
                    coverage * 100,
                    _DRIFT_MIN_COVERAGE * 100,
                )
                self._drift_coverage_warned = True
            self._drift_stats_available = False
            self._drift_reason = "insufficient_coverage"
            return False

        self._drift_stats_available = True
        self._drift_reason = "ok"
        self._drift_coverage_warned = False

        try:
            row_values = X_row.values[0].astype(float)
            self._drift_buffer.append(row_values)

            if len(self._drift_buffer) < _DRIFT_WINDOW:
                # Not enough data yet — skip check
                return False

            buffer_arr = np.array(self._drift_buffer)  # shape: (window, n_features)
            live_means = buffer_arr.mean(axis=0)

            max_z = 0.0
            drifted_features: list[str] = []
            absent_features: list[str] = []

            for i, feat_name in enumerate(col_names):
                if feat_name not in train_stats:
                    continue
                train_mean = float(train_stats[feat_name].get("mean", 0.0))
                train_std = float(train_stats[feat_name].get("std", 1.0))

                # A feature the pipeline could not supply is zero-filled before
                # the guard sees it. Scored as drift, `|0 - train_mean| / std` is
                # large whenever the training mean is far from zero — so a DEAD
                # FEED reads as feature drift, and with DRIFT_BLOCK=true it halts
                # the desk and the log blames the model.
                #
                # Measured on the shipped stats (scripts/drift_guard_report.py):
                # 103 of 176 features zero-filled, and 12 of the 14 that exceed
                # z=4.0 are zero-filled rather than drifted.
                #
                # Same rule the report uses: live exactly zero while the training
                # mean is not. The second half matters — a binary feature whose
                # training mean IS ~0 is legitimately zero and must stay in scope,
                # or this becomes a hole in the guard instead of a fix to it.
                if live_means[i] == 0.0 and train_mean != 0.0:
                    absent_features.append(feat_name)
                    continue

                z = abs(live_means[i] - train_mean) / max(train_std, 1e-9)
                max_z = max(max_z, z)
                if z > _DRIFT_Z_THRESHOLD:
                    drifted_features.append(f"{feat_name}(z={z:.1f})")

            # z_max over MEASURED features only. It feeds _evaluate_model_quality,
            # so letting absence inflate it draws a second wrong conclusion — a
            # degraded model score — from the same missing data.
            self._drift_z_max = round(max_z, 3)
            self._drift_absent_count = len(absent_features)
            self._drift_drifted_count = len(drifted_features)
            self._drift_detected = len(drifted_features) > 0

            if absent_features:
                # ERROR, not DEBUG: absence no longer blocks, so this log is the
                # only thing that says the feed is degraded. Whether absence
                # SHOULD halt inference is a separate gate with its own blast
                # radius and is the owner's call — tracked as DRIFT-ABSENCE.
                logger.error(
                    "FEATURES ABSENT: %d of %d compared features arrived zero-filled "
                    "(e.g. %s). These are NOT scored as drift — a feed outage is not a "
                    "distribution change. Inference continues on the remaining %d. "
                    "Check the feature pipeline before reading the drift number below.",
                    len(absent_features),
                    len(absent_features) + len(drifted_features) + self._drift_covered,
                    ", ".join(absent_features[:5]),
                    max(self._drift_covered - len(absent_features), 0),
                )

            if self._drift_detected:
                logger.warning(
                    "FEATURE DRIFT detected: %d features exceed z=%.1f threshold. Top drifted: %s. max_z=%.2f. %s",
                    len(drifted_features),
                    _DRIFT_Z_THRESHOLD,
                    ", ".join(drifted_features[:5]),
                    max_z,
                    "BLOCKING inference (DRIFT_BLOCK=true)."
                    if _DRIFT_BLOCK
                    else "Continuing (set DRIFT_BLOCK=true to block).",
                )
            return self._drift_detected

        except Exception as exc:
            # Fail CLOSED: if drift cannot be computed, flag drift so the
            # DRIFT_BLOCK gate (when enabled) abstains rather than trading on an
            # unverified live feature distribution.
            logger.warning("Feature drift check failed; flagging drift: %s", exc)
            self._drift_detected = True
            return True

    # ── Main predict ──────────────────────────────────────────────────────────

    # ── Prediction contract ───────────────────────────────────────────────────

    @property
    def last_contract(self) -> PredictionContract | None:
        """The typed record for the most recent prediction, served or refused."""
        return getattr(self, "_last_contract", None)

    def _artifact_digest(self, symbol: str | None = None) -> str:
        """Digest of the artefact that scored *symbol*, or "".

        This read `self._predictor` unconditionally, the engine's shared
        instance. With one global model that was correct. With the per-symbol
        models it is not: the engine can hold `xau_global` while a `USD_JPY`
        prediction was produced by `USD_JPY/xgb.pkl`, and the contract then
        stamped the wrong bytes beside the probability. A decision record whose
        provenance is another model's is worse than one with no digest at all,
        so an unknown symbol yields "" rather than a plausible lie.
        """
        if symbol:
            key = str(symbol).strip().upper()
            predictor = getattr(self, "_symbol_predictors", {}).get(key)
            if predictor is None:
                return ""
        else:
            predictor = getattr(self, "_predictor", None)
        digest = getattr(predictor, "artifact_digest", "") if predictor is not None else ""
        return digest if isinstance(digest, str) else ""

    def _contract(
        self,
        *,
        decision_id: str,
        symbol: str,
        model_version: str,
        feature_schema_digest: str,
        probability: float | None,
        confidence: float | None,
        direction: str,
        provider_chain: tuple[str, ...] = (),
        refused: bool = False,
        refusal_reason: str = "",
        quality: Any | None = None,
        extra: dict[str, Any] | None = None,
    ) -> PredictionContract:
        """Build the frozen record for one prediction.

        Every value is read from the engine at the moment of the prediction, not
        from a module constant: the calibrator may have been loaded since the
        last call and the predictor may have been reloaded onto a different
        artefact, so both are read here.
        """
        return PredictionContract(
            decision_id=decision_id,
            symbol=symbol,
            event_time=datetime.now(UTC),
            model_version=model_version,
            artifact_digest=self._artifact_digest(symbol),
            provider_chain=tuple(provider_chain),
            calibrator="isotonic" if getattr(self, "_calibrator", None) is not None else "raw",
            feature_schema_digest=feature_schema_digest,
            probability=None if probability is None else float(probability),
            confidence=None if confidence is None else float(confidence),
            direction=direction,
            refused=refused,
            refusal_reason=refusal_reason,
            quality_blocking=tuple(quality.blocking_reasons) if quality is not None else (),
            quality_unmeasured=tuple(quality.unmeasured)
            if quality is not None
            else (
                "calibration",
                "drift",
                "data_quality",
            ),
            extra=dict(extra or {}),
        )

    def predict_with_contract(
        self,
        ohlcv: pd.DataFrame,
        symbol: str = "XAU_USD",
        threshold_long: float = _THRESHOLD_LONG,
        threshold_short: float = _THRESHOLD_SHORT,
    ) -> tuple[dict[str, Any], PredictionContract]:
        """`predict()` plus the record it attached, as a typed object.

        The record is the same one embedded in the returned dict — this is a
        convenience for callers that would rather hold an object than parse a
        payload, not a second source of truth.
        """
        result = self.predict(
            ohlcv,
            symbol=symbol,
            threshold_long=threshold_long,
            threshold_short=threshold_short,
        )
        contract = self.last_contract
        if contract is None:  # pragma: no cover - predict always records one
            raise RuntimeError("predict() returned without recording a contract")
        return result, contract

    def predict(
        self,
        ohlcv: pd.DataFrame,
        symbol: str = "XAU_USD",
        threshold_long: float = _THRESHOLD_LONG,
        threshold_short: float = _THRESHOLD_SHORT,
    ) -> dict[str, Any]:
        """
        Generate a calibrated trading signal for the given OHLCV window.

        Parameters
        ----------
        ohlcv           : H1 OHLCV DataFrame (at least 100 bars)
        symbol          : Instrument symbol (for logging and MTF lookup)
        threshold_long  : Minimum calibrated probability for a long signal
        threshold_short : Maximum calibrated probability for a short signal

        Returns
        -------
        dict with keys:
          direction    : "long" | "short" | "neutral"
          probability  : raw model probability (0–1)
          confidence   : calibrated confidence (0–1)
          model_version: model identifier
          bars_used    : number of OHLCV bars consumed
          last_close   : last close price
          latency_ms   : feature + inference latency in milliseconds
          fallback     : True if deterministic fallback was used
          macro_active : True if MacroStore features were used
          mtf_active   : True if MTF fusion features were used
          online_active: True if online learner was applied
        """
        t0 = time.perf_counter()
        self._predict_count += 1
        # `symbol or "unknown"` raises `ValueError: The truth value of a DataFrame
        # is ambiguous` when the caller passes arguments in the other order —
        # `predict("XAUUSD", df)` is a plausible mistake given the signature is
        # `(ohlcv, symbol)`, and the error names pandas rather than the swap. A
        # wrong-order call is a programming error worth reporting as one.
        if not isinstance(symbol, str) or not symbol.strip():
            raise TypeError(
                f"predict(ohlcv, symbol) received symbol={type(symbol).__name__}; the signature is "
                "predict(ohlcv, symbol), so check the argument order"
            )
        sym_label = symbol.strip()

        def _abstain(result: dict, reason: str, detail: str = "") -> dict:
            """Record an abstention once, where every consumer can see it.

            Each of these paths used to do three separate things: increment the
            Prometheus counter with a `reason` label, log at DEBUG (off in
            production), and return a result carrying no reason at all. So the
            cause was recorded in a metric label and nowhere the caller could
            read it — HOPEFXDecisionEngine, core/signal_engine.py and the
            dashboards all saw a flat neutral with no explanation, and the only
            way to find out why was to read it back out of the metrics registry.

            A neutral signal is the system declining to trade. An operator who
            cannot tell a short data window from a drifting model from a stale
            artifact cannot act on it.
            """
            result["reason"] = reason
            result["latency_ms"] = (time.perf_counter() - t0) * 1000
            # A refusal is a prediction too. Without a record, a caller holding
            # `probability: None` cannot tell a short window from a drift block
            # from a missing artefact except by matching on a free-text string.
            decision = f"{sym_label}:{self._predict_count}:{reason}:{time.time_ns()}"
            contract = self._contract(
                decision_id=decision,
                symbol=sym_label,
                model_version=str(result.get("model_version") or "fallback"),
                feature_schema_digest="",
                probability=None,
                confidence=float(result.get("confidence") or 0.0),
                direction=str(result.get("direction") or "neutral"),
                refused=True,
                refusal_reason=reason,
            )
            self._last_contract = contract
            _attach_contract(result, contract)
            _PROM.fallback_total.labels(symbol=sym_label, reason=reason).inc()
            logger.info(
                "InferenceEngine: abstaining for %s — %s%s",
                sym_label,
                reason,
                f" ({detail})" if detail else "",
            )
            return result

        last_close = float(ohlcv["close"].iloc[-1]) if "close" in ohlcv.columns else 0.0
        base_result = {
            "direction": "neutral",
            "probability": None,  # refused: absent, never 0.5
            "confidence": 0.0,
            "model_version": "fallback",
            "bars_used": len(ohlcv),
            "last_close": last_close,
            "latency_ms": 0.0,
            "fallback": True,
            "macro_active": False,
            "mtf_active": False,
            "online_active": False,
        }

        if self._reload_failure_reason:
            base_result["model_version"] = "reload_failed"
            return _abstain(base_result, "model_reload_failed", self._reload_failure_reason)

        if len(ohlcv) < _MIN_BARS:
            return _abstain(base_result, "insufficient_bars", f"{len(ohlcv)} < {_MIN_BARS}")

        from ml.model_eligibility import active_model_eligibility

        # Step 0: Timeframe alignment — prove the serving frame before model eligibility.
        # the model was trained on daily data (INFERENCE_TIMEFRAME=daily, default).
        # This prevents the regime mismatch where rolling windows span minutes
        # instead of months and volatility features are scaled to intraday noise.
        try:
            from ml.daily_aggregator import ensure_daily

            aligned_ohlcv = ensure_daily(ohlcv, min_bars=_MIN_BARS)
        except Exception as _resample_exc:
            logger.error(
                "InferenceEngine: serving timeframe alignment failed for %s: %s",
                sym_label,
                _resample_exc,
            )
            return _abstain(base_result, "timeframe_alignment_failed", str(_resample_exc)[:120])

        if aligned_ohlcv is None:
            reason = _contract_refusal_reason(ohlcv)
            logger.warning(
                "InferenceEngine: serving timeframe for %s refused (%s); abstaining",
                sym_label,
                reason,
            )
            return _abstain(base_result, reason)
        if aligned_ohlcv is not ohlcv or len(aligned_ohlcv) != len(ohlcv):
            logger.debug(
                "InferenceEngine: aligned %d input bars → %d serving bars for %s",
                len(ohlcv),
                len(aligned_ohlcv),
                sym_label,
            )
        ohlcv = aligned_ohlcv
        base_result["bars_used"] = len(ohlcv)

        measured_timeframe_s = self._infer_timeframe_seconds(ohlcv)
        eligibility = active_model_eligibility(
            symbol,
            expected_timeframe_s=measured_timeframe_s,
        )
        if not eligibility.allowed:
            base_result["model_version"] = eligibility.model or "ineligible"
            base_result["eligibility_code"] = eligibility.code
            return _abstain(base_result, "model_ineligible", eligibility.reason)

        # Step 1: MacroStore (now auto-populated from FRED via MacroStoreBridge)
        macro_df = self._get_macro_df(ohlcv)
        macro_active = macro_df is not None and not macro_df.empty

        # Step 2: MTF fusion
        mtf_df = self._get_mtf_df(ohlcv, symbol)
        mtf_active = mtf_df is not None and not mtf_df.empty

        # Step 3: Build features
        X = self._build_features(ohlcv, macro_df, mtf_df, symbol)
        if X is None:
            self._fallback_count += 1
            return _abstain(base_result, "feature_build_failed")

        # Step 3-validation: Block NaN/Inf/label-leakage in feature matrix
        # before it reaches the model. A NaN in features causes silent
        # prediction errors that are harder to detect than an explicit failure.
        try:
            from data_layer.orchestrator import validate_features as _vf

            X = _vf(X, strict=True, label_col="y")  # type: ignore[assignment]
        except Exception as _val_exc:
            logger.warning(
                "InferenceEngine: feature validation failed for %s: %s — returning neutral",
                sym_label,
                _val_exc,
            )
            base_result["fallback"] = True
            base_result["validation_error"] = str(_val_exc)
            self._fallback_count += 1
            return _abstain(base_result, "feature_validation_failed", str(_val_exc)[:120])

        # Step 3a: Stale model detection
        # Check whether the model file is older than MODEL_MAX_AGE_DAYS.
        # STALE_MODEL_BLOCK=true (default): raise RuntimeError — the pre-trade
        # gate catches this and blocks the trade.  This is the correct
        # production behaviour: a stale model is a known-bad state.
        # STALE_MODEL_BLOCK=false: degrade to neutral (legacy warn-only mode).
        predictor = self._get_predictor(symbol=symbol)
        # A predictor may not carry a usable artifact path (duck-typed fakes in
        # tests, or a predictor whose loader resolved no file). Path(None)
        # raises; _check_model_staleness(None) is the defined "nothing to
        # measure" answer, so route every empty case there instead.
        _raw_model_path = getattr(predictor, "model_path", None)
        stale = self._check_model_staleness(model_path=Path(_raw_model_path) if _raw_model_path else None)
        if stale:
            base_result["latency_ms"] = (time.perf_counter() - t0) * 1000
            base_result["model_version"] = "stale"
            base_result["stale_model"] = True
            base_result["model_age_days"] = self._model_age_days
            self._fallback_count += 1
            base_result["reason"] = "stale_model"
            _PROM.fallback_total.labels(symbol=sym_label, reason="stale_model").inc()
            logger.warning(
                "InferenceEngine: model for %s is %.1f days old (max %.0f) — %s",
                sym_label,
                self._model_age_days,
                _MODEL_MAX_AGE_DAYS,
                "blocking" if _STALE_MODEL_BLOCK else "abstaining",
            )
            if _STALE_MODEL_BLOCK:
                raise RuntimeError(
                    f"STALE MODEL BLOCKED: {sym_label} model is {self._model_age_days:.1f} days old "
                    f"(max={_MODEL_MAX_AGE_DAYS:.0f} days). "
                    "Retrain the model, or set STALE_MODEL_BLOCK=false to allow stale inference "
                    "(not recommended in production)."
                )
            logger.warning(
                "STALE MODEL: returning neutral for %s (age=%.1f days > max=%.0f). "
                "Set STALE_MODEL_BLOCK=true to block inference on stale models.",
                sym_label,
                self._model_age_days or 0,
                _MODEL_MAX_AGE_DAYS,
            )
            return base_result

        # Step 3b: Feature drift guard — deferred until after scoring.
        # The guard used to run here, on `X`. But `X` is never given to the
        # model: the predictor rebuilds its own features from the raw OHLCV
        # frame, so the guard measured a distribution nothing scored while
        # drift in the features that actually drive predictions went unseen
        # (docs/HARDENING_BACKLOG.md S4-01). It now runs below, on the matrix
        # the predictor reports it handed to the model. The cost is one
        # already-computed prediction discarded when drift blocks, which is
        # nothing next to gating on the wrong vector.

        # Step 3c: Look-ahead bias guard — validate that the latest feature
        # timestamp is not in the future relative to the decision timestamp.
        # This catches data pipeline bugs where future bars leak into features.
        try:
            from risk.lookahead_guard import feature_guard as _fg

            if hasattr(ohlcv.index, "max") and len(ohlcv) > 0:
                latest_feature_ts = ohlcv.index.max()
                decision_ts = pd.Timestamp.now(tz="UTC")
                _fg.validate(
                    features_ts=latest_feature_ts,
                    decision_ts=decision_ts,
                    context=f"inference:{sym_label}",
                )
        except Exception as _lag_exc:
            # Re-raise LookAheadBiasError — critical data integrity violation.
            # Swallow other guard failures (e.g. timezone mismatch) gracefully.
            try:
                from risk.lookahead_guard import LookAheadBiasError as _LABCheck

                if isinstance(_lag_exc, _LABCheck):
                    raise
            except ImportError:  # nosec B110 — lookahead guard is optional; skip check
                pass
            logger.debug("InferenceEngine: look-ahead guard check skipped: %s", _lag_exc)

        # Step 4: Model prediction
        # None until the predictor measures one. Without a measurement the engine
        # abstains below; it never blends or calibrates a neutral 0.5 it did not measure.
        raw_prob: float | None = None
        model_version = "fallback"

        if predictor is not None and predictor.is_available:
            try:
                # predict_proba is synchronous — call directly.
                # Circuit breaker state is updated via the sync record_* helpers
                # so this path is safe in both async and sync contexts.
                try:
                    raw_prob = predictor.predict_proba(ohlcv, macro_df=macro_df, symbol=symbol)
                except FeatureSetMismatchError as fs_exc:
                    # A0 fix #5: the model was trained on feature definitions
                    # that have changed. This is a refusal, not a transient
                    # predictor failure: falling through would leave raw_prob at
                    # 0.5 for the online learner and data-layer nudge to push
                    # over a threshold. Independent of the staleness gate.
                    logger.error("InferenceEngine: REFUSING %s — %s", sym_label, fs_exc)
                    base_result["model_version"] = "feature_set_mismatch"
                    base_result["feature_set_error"] = str(fs_exc)
                    self._fallback_count += 1
                    return _abstain(base_result, "feature_set_mismatch", str(fs_exc)[:160])
                # The scorer returns 0.5 WITHOUT scoring on too few bars, a
                # failed feature build or a failing model, and says so by
                # leaving `last_scored_features` None. That 0.5 used to be
                # served as a prediction under the model's version, and the
                # online-learner blend below turned it into a LONG
                # (prediction-component audit). A non-prediction abstains.
                if getattr(predictor, "last_scored_features", _NOT_REPORTED) is None:
                    base_result["model_version"] = "not_scored"
                    self._fallback_count += 1
                    return _abstain(
                        base_result,
                        "predictor_did_not_score",
                        "the scorer returned without scoring (too few bars, feature build or model failure)",
                    )
                model_version = predictor.version
                # Record success in ML circuit breaker (sync-safe)
                try:
                    from resilience.service_circuit_breakers import ml_breaker as _ml_cb

                    _ml_cb.record_success()
                except Exception:  # nosec B110 — circuit breaker is non-fatal  # noqa: S110
                    pass
            except Exception as exc:
                logger.warning("Predictor failed: %s", exc)
                self._fallback_count += 1
                # Record failure in ML circuit breaker (sync-safe)
                try:
                    from resilience.service_circuit_breakers import ml_breaker as _ml_cb

                    _ml_cb.record_failure(exc)
                except Exception:  # nosec B110 — circuit breaker is non-fatal  # noqa: S110
                    pass
                return _abstain(base_result, "predictor_failed", str(exc)[:120])

        if raw_prob is None:
            # No predictor, or it was unavailable: nothing was measured, so refuse.
            return _abstain(base_result, "predictor_unavailable", "no measured probability")

        # Step 4b: Feature drift guard (deferred from step 3b — see S4-01).
        # Measure drift on the matrix the predictor actually scored, falling
        # back to the engine's own vector only when it exposes none.
        drift = self._check_feature_drift(
            self._features_for_drift_check(
                getattr(predictor, "last_scored_features", None),
                fallback=X,
            )
        )
        if drift and _DRIFT_BLOCK:
            base_result["model_version"] = "drift_blocked"
            base_result["feature_drift"] = True
            base_result["drift_z_max"] = self._drift_z_max
            self._fallback_count += 1
            return _abstain(base_result, "feature_drift", f"z_max={self._drift_z_max}")

        # Step 5: Online learner blend
        # SklearnOnlineLearner.predict_proba() accepts the raw OHLCV DataFrame
        # (it extracts its own features internally).  Returns float P(up) or None.
        online_active = False
        online_reported: float | None = None
        # Skill-weighted, not a fixed 30%: the learner's influence is its
        # measured out-of-sample skill over the base rate (ml.component_skill),
        # 0 until it has passed. It still runs and its view is reported
        # (`online_probability`, `online_weight`), so it is measured, never
        # silently dropped.
        from ml.component_skill import component_weight

        online_skill = component_weight("SklearnOnlineLearner")
        online_share = min(0.30, 2.0 * online_skill.weight) if online_skill.weight > 0 else 0.0
        learner = self._get_online_learner()
        if learner is not None:
            try:
                online_prob = learner.predict_proba(ohlcv)
                if online_prob is not None and np.isfinite(online_prob) and 0.0 <= online_prob <= 1.0:
                    online_reported = float(online_prob)
                if online_reported is not None and online_share <= 0.0:
                    logger.debug(
                        "Online learner view %.3f not blended — %s",
                        online_reported,
                        online_skill.reason,
                    )
                elif online_reported is not None:
                    base_before = raw_prob
                    # Blend by measured skill, capped at the old 30% share
                    raw_prob = (1.0 - online_share) * raw_prob + online_share * online_prob
                    online_active = True
                    logger.debug(
                        "Online learner blended: base=%.3f online=%.3f blend=%.3f",
                        base_before,
                        online_prob,
                        raw_prob,
                    )
                elif online_prob is not None:
                    # Out-of-range / NaN probability would corrupt the signal —
                    # skip the blend rather than poison raw_prob.
                    logger.warning(
                        "Online learner returned invalid probability %r; skipping blend.",
                        online_prob,
                    )
            except Exception as exc:
                logger.debug("Online learner blend failed: %s", exc)

        # Step 6: Calibration
        cal_prob = self._calibrate(raw_prob)

        # Step 6b: Data-layer sentiment + macro adjustment
        # Inject news sentiment and macro calendar signals as a soft prior.
        # This does NOT override the model — it nudges cal_prob by ±2% max.
        #
        # The nudge is a directional vote from three components (news sentiment,
        # order-flow imbalance, trade pressure) at fixed coefficients — up to
        # ±0.022, enough to carry a 0.54 across a 0.55 threshold — and none has
        # an out-of-sample record. It is computed and reported every time, and
        # applied only once "DataLayerNudge" has measured skill over the base
        # rate (ml.component_skill; prediction-component audit 2026-09-25).
        dl_nudge_view = self._get_data_layer_nudge()
        try:
            from ml.component_skill import component_weight

            dl_skill = component_weight("DataLayerNudge")
            dl_skill_reason = dl_skill.reason
            dl_nudge = dl_nudge_view if dl_skill.weight > 0.0 else 0.0
        except Exception as _dl_exc:
            dl_skill_reason = f"skill unreadable: {_dl_exc}"
            dl_nudge = 0.0
        cal_prob = max(0.01, min(0.99, cal_prob + dl_nudge))

        # Step 7: Thresholding
        if cal_prob >= threshold_long:
            direction = "long"
            confidence = (cal_prob - 0.5) * 2.0
        elif cal_prob <= threshold_short:
            direction = "short"
            confidence = (0.5 - cal_prob) * 2.0
        else:
            direction = "neutral"
            confidence = 0.0

        latency_ms = (time.perf_counter() - t0) * 1000
        self._last_predict_ms = latency_ms

        # Track uptime from first predict call
        if self._first_predict_at is None:
            self._first_predict_at = time.time()

        # Track signal direction for non-neutral rate
        self._signal_window.append(direction)

        # Record signal to lineage store (with features hash for audit trail)
        self._record_signal_lineage(
            direction=direction,
            confidence=float(confidence),
            probability=float(cal_prob),
            symbol=symbol,
            model_version=model_version,
            features_df=X,
        )

        # Data quality from orchestrator (for downstream gating)
        #
        # `data_quality` stays None when the orchestrator has no tick to speak
        # for. It used to default to 1.0 — a perfect score for a measurement
        # that never happened, handed straight to the gauge and, once this gate
        # was wired, to the gate. Rule 2: unmeasured is absent, never best case.
        data_quality: float | None = None
        try:
            from data_layer.orchestrator import orchestrator

            tick = orchestrator.get_latest_tick()
            if tick is not None:
                data_quality = tick.confidence
        except Exception as _exc:
            logger.debug("Suppressed exception: %s", _exc)

        # ── Model quality gate ────────────────────────────────────────────────
        # Consulted here rather than at registry promotion: the gate's own
        # docstring scopes it to "before a candidate reaches paper or live
        # execution", and this is that point. Advisory unless
        # MODEL_QUALITY_BLOCK=true, in which case it raises RuntimeError, which
        # HOPEFXDecisionEngine._phase2_ml treats as a hard ML filter.
        quality = self._evaluate_model_quality(
            drift_z=getattr(self, "_drift_z_max", None),
            data_quality=data_quality,
        )
        self._enforce_model_quality(quality)

        # ── Prometheus instrumentation ────────────────────────────────────────
        _PROM.predict_total.labels(symbol=sym_label, direction=direction).inc()
        _PROM.predict_latency.labels(symbol=sym_label).observe(latency_ms / 1000.0)
        _PROM.confidence_gauge.labels(symbol=sym_label).set(float(confidence))
        # Only reported when actually measured. A gauge that reads 1.0 because
        # nothing was measured is the dashboard telling you the feed is perfect
        # while it is silent.
        if data_quality is not None:
            _PROM.data_quality_gauge.labels(symbol=sym_label).set(data_quality)
        if model_version and model_version != "fallback":
            _PROM.model_version_info.labels(model_id=model_version).set(1)
        served_reason = ""
        if model_version == "fallback":
            served_reason = "model_fallback"
            _PROM.fallback_total.labels(symbol=sym_label, reason="model_fallback").inc()
            logger.info("InferenceEngine: abstaining for %s — model_fallback", sym_label)

        decision_id = f"{sym_label}:{self._predict_count}:{time.time_ns()}"
        feature_schema_hash = hashlib.sha256(json.dumps(list(X.columns), separators=(",", ":")).encode()).hexdigest()
        evidence_payload = {
            "decision_id": decision_id,
            "model_version": model_version,
            # SHA-256 of the artefact bytes. This used to be
            # sha256(model_version) — a digest of the *string*, identical for
            # every artefact that ever carried that version name, so it looked
            # like an integrity control and was a constant. Empty when the
            # fallback path scored the bar, which is itself the signal.
            "model_checksum": self._artifact_digest(),
            "artifact_digest": self._artifact_digest(),
            "feature_schema_hash": feature_schema_hash,
            "data_snapshot_at": datetime.now(UTC).isoformat(),
            "regime": "unknown",
            # These three used to be judged inline here, against a bare 0.3.
            # They are now the model quality gate's verdict, so the evidence
            # blob and the gate cannot disagree about the same prediction.
            # `unmeasured` is a third state the string form could not express:
            # it previously read "valid" for a data quality nobody measured.
            "calibration_state": "isotonic" if self._calibrator is not None else "raw",
            "drift_state": ("clear" if quality.drift_ok else "detected") if quality else "unmeasured",
            "data_quality_state": ("valid" if quality.data_quality_ok else "degraded") if quality else "unmeasured",
            "model_quality_passed": bool(quality.passed) if quality else None,
            "model_quality_reasons": list(quality.reason_codes) if quality else [],
            # Signals that were never measured, separated from the ones that
            # were measured and failed. Without this a consumer reading
            # `model_quality_passed: false` cannot tell a drifting model from an
            # absent calibrator, and those call for opposite responses.
            "model_quality_unmeasured": list(quality.unmeasured) if quality else [],
        }
        evidence_hash = hashlib.sha256(
            json.dumps(evidence_payload, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()

        # Shadow/drift learning sees only a real model score and the exact
        # named matrix the predictor actually scored.
        self._publish_prediction_observation(
            predictor=predictor,
            ohlcv=ohlcv,
            symbol=sym_label,
            probability=float(cal_prob),
            direction=direction,
            model_version=model_version,
            decision_id=decision_id,
        )
        result: dict[str, Any] = {
            "direction": direction,
            "probability": round(raw_prob, 4),
            "confidence": round(float(confidence), 4),
            "model_version": model_version,
            "bars_used": len(ohlcv),
            "last_close": last_close,
            "latency_ms": round(latency_ms, 2),
            "fallback": model_version == "fallback",
            # Empty on a served prediction; the abstention cause otherwise. It
            # used to exist only as a Prometheus label, so a caller saw a flat
            # neutral and could not tell a short window from a drifting model.
            "reason": served_reason,
            "macro_active": macro_active,
            "mtf_active": mtf_active,
            "online_active": online_active,
            # The learner's own view and the weight it earned (0 until it has
            # measured skill over the base rate) — reported whether or not it
            # was blended, so it is visible rather than dropped.
            "online_probability": None if online_reported is None else round(online_reported, 4),
            "online_weight": round(online_share, 6),
            "online_weight_reason": online_skill.reason,
            "dl_nudge": round(dl_nudge, 4),
            "dl_nudge_view": round(dl_nudge_view, 4),
            "dl_nudge_weight_reason": dl_skill_reason,
            "sentiment_score": self._last_sentiment_score,
            "macro_impact": self._last_macro_impact,
            # None when the orchestrator had no tick — reported as unmeasured
            # rather than as a perfect 1.0 nobody measured.
            "data_quality": round(data_quality, 4) if data_quality is not None else None,
            "is_safe": self.is_safe_to_trade(),
            "decision_id": decision_id,
            "evidence_hash": evidence_hash,
            "evidence": evidence_payload,
        }

        # The record that makes the number answerable: which artefact, which
        # schema, which stages contributed, and — when it refused — why. Built
        # from the same locals as the dict above, so the two cannot disagree.
        chain: list[str] = ["model"]
        if self._calibrator is not None:
            chain.append("calibrator")
        if online_active and online_share > 0.0:
            chain.append("online_learner")
        if dl_nudge:
            chain.append("dl_nudge")
        if macro_active:
            chain.append("macro")
        if mtf_active:
            chain.append("mtf")
        contract = self._contract(
            decision_id=decision_id,
            symbol=sym_label,
            model_version=model_version,
            feature_schema_digest=feature_schema_hash,
            probability=raw_prob,
            confidence=float(confidence),
            direction=direction,
            provider_chain=tuple(chain),
            refused=bool(served_reason),
            refusal_reason=served_reason,
            quality=quality,
            extra={
                "calibrated_probability": round(float(cal_prob), 6),
                "bars_used": len(ohlcv),
                "fallback": model_version == "fallback",
            },
        )
        self._last_contract = contract
        _attach_contract(result, contract)
        return result

    def _get_data_layer_nudge(self) -> float:
        """
        Compute a soft probability nudge from the data layer.

        Combines three signals from the orchestrator:
          1. News sentiment EMA       → ±0.010 max
          2. Order flow imbalance     → ±0.008 max (microstructure direction)
          3. Trade pressure           → ±0.004 max

        Total nudge range: [-0.022, +0.022].
        Intentionally small — does not override the trained model.

        Positive nudge = bullish for gold (long bias).
        Negative nudge = bearish for gold (short bias).

        Suppressed entirely during macro blackout windows.
        """
        self._last_sentiment_score = 0.0
        self._last_macro_impact = 0.0
        try:
            from data_layer.orchestrator import orchestrator

            # Data quality gate — refuse to nudge on bad data
            tick = orchestrator.get_latest_tick()
            if tick is not None and tick.confidence < 0.30:
                logger.debug(
                    "InferenceEngine: data quality %.3f too low — suppressing nudge",
                    tick.confidence,
                )
                return 0.0

            features = orchestrator.get_ml_features()

            sentiment = float(features.get("news_sentiment_score", 0.0))
            impact = float(features.get("macro_impact_score_now", 0.0))
            blackout = float(features.get("macro_is_blackout", 0.0))
            ofi = float(features.get("micro_ofi", 0.0))
            trade_pressure = float(features.get("micro_trade_pressure", 0.0))

            self._last_sentiment_score = sentiment
            self._last_macro_impact = impact

            # Hard suppress during blackout windows
            if blackout > 0.5:
                return 0.0

            # Dampen all nudges proportional to macro impact uncertainty
            # High impact = we don't know direction → reduce nudge magnitude
            impact_dampen = max(0.0, 1.0 - impact * 1.5)

            # 1. Sentiment nudge: ±0.010
            sent_nudge = sentiment * 0.010

            # 2. OFI nudge: ±0.008 (OFI is already normalised to [-1, +1])
            ofi_nudge = ofi * 0.008

            # 3. Trade pressure nudge: ±0.004
            pressure_nudge = trade_pressure * 0.004

            total = (sent_nudge + ofi_nudge + pressure_nudge) * impact_dampen
            return float(max(-0.022, min(0.022, total)))

        except Exception:
            return 0.0

    def get_data_layer_tick(self) -> Any:
        """
        Return the latest validated GoldTick from the orchestrator.

        Used by callers that need the current price alongside the signal.
        Returns None if orchestrator is unavailable or no tick exists.
        """
        try:
            from data_layer.orchestrator import orchestrator

            return orchestrator.get_latest_tick()
        except Exception:
            return None

    def get_data_layer_features(self) -> dict[str, float]:
        """
        Return the full orchestrator ML feature set.

        Includes microstructure, sentiment, macro calendar, and FRED features.
        Returns empty dict if orchestrator is unavailable.
        """
        try:
            from data_layer.orchestrator import orchestrator

            return orchestrator.get_ml_features()
        except Exception:
            return {}

    def is_safe_to_trade(self) -> bool:
        """
        Delegate to orchestrator.is_safe_to_trade().

        Returns True if:
          - At least one gold feed is alive
          - Not in a macro event blackout window
          - Data quality confidence > 0.3
        """
        try:
            from data_layer.orchestrator import orchestrator

            return orchestrator.is_safe_to_trade()
        except Exception:
            # fail-closed: block trading when the safety state cannot be determined
            logger.warning(
                "is_safe_to_trade: orchestrator unavailable; failing CLOSED (not safe).",
                exc_info=True,
            )
            return False

    def _record_signal_lineage(
        self,
        direction: str,
        confidence: float,
        probability: float,
        symbol: str,
        model_version: str,
        features_df: pd.DataFrame | None = None,
    ) -> None:
        """
        Write signal to immutable lineage store (non-blocking).

        features_hash: SHA-256 of the feature vector for deduplication
        and audit trail. Computed from the last-bar feature values.
        """
        try:
            import hashlib
            import uuid

            # Access lineage store via orchestrator — single entry point rule.
            # Never import data_layer.lineage.store directly from outside data_layer/.
            from data_layer.orchestrator import orchestrator

            lineage_store = orchestrator._lineage

            # Compute features hash for audit trail
            features_hash = ""
            if features_df is not None and not features_df.empty:
                try:
                    feat_dict = features_df.iloc[-1].replace([float("inf"), float("-inf")], 0.0).fillna(0.0).to_dict()
                    # Round to 4dp to avoid float noise in hash
                    feat_dict = {k: round(float(v), 4) for k, v in feat_dict.items()}
                    blob = json.dumps(feat_dict, sort_keys=True, separators=(",", ":"))
                    features_hash = hashlib.sha256(blob.encode()).hexdigest()[:16]
                except Exception as _exc:
                    logger.debug("Suppressed exception: %s", _exc)

            lineage_store.record_signal(
                direction=direction,
                confidence=confidence,
                probability=probability,
                features_hash=features_hash,
                model_version=model_version,
                lineage_id=str(uuid.uuid4()),
                symbol=symbol,
            )
        except Exception as _exc:
            logger.debug("Suppressed exception: %s", _exc)

    # ── Metadata cache ────────────────────────────────────────────────────────

    def _load_meta(self) -> dict[str, Any]:
        """
        Load and cache advanced_oos_meta.json.

        Re-reads from disk when the file mtime changes so a retrain
        automatically refreshes health() without a restart.
        """
        meta_path = _saved("advanced_oos_meta.json")
        try:
            mtime = meta_path.stat().st_mtime if meta_path.exists() else 0.0
            if self._meta_cache is None or mtime != self._meta_mtime:
                if meta_path.exists():
                    self._meta_cache = json.loads(meta_path.read_text())
                    self._meta_mtime = mtime
                else:
                    self._meta_cache = {}
        except Exception as exc:
            logger.debug("InferenceEngine: meta load failed: %s", exc)
            self._meta_cache = self._meta_cache or {}
        return self._meta_cache or {}

    def health(self) -> dict[str, Any]:
        """
        Return engine health metrics for /api/ml/health and /api/ml/engine-health.

        Fields
        ------
        status               : "ok" | "degraded" | "unavailable"
        model_available      : bool — predictor loaded and ready
        model_version        : str  — model identifier from predictor
        feature_count        : int  — number of features the model expects
        oos_accuracy         : float | None — from advanced_oos_meta.json
        last_trained_at      : str | None   — ISO timestamp from meta file
        pipeline             : dict — per-step availability flags
        calibrator_available : bool
        online_learning_enabled : bool
        mtf_fusion_enabled   : bool
        predict_count        : int  — total predict() calls since startup
        fallback_count       : int  — calls that used the fallback path
        fallback_rate        : float — fallback_count / predict_count
        non_neutral_rate     : float — fraction of last N signals that were
                               long or short (signal quality indicator)
        last_latency_ms      : float — most recent predict() wall-clock time
        uptime_seconds       : float | None — seconds since first predict call
        threshold_long       : float
        threshold_short      : float
        signal_filter        : dict — EV gate stats from SignalFilter
        checked_at           : str  — ISO timestamp of this health call
        """
        predictor = None if self._reload_failure_reason else self._get_predictor()
        model_available = predictor is not None and getattr(predictor, "is_available", False)

        # ── Fallback rate ─────────────────────────────────────────────────────
        fallback_rate = round(self._fallback_count / self._predict_count, 4) if self._predict_count > 0 else 0.0

        # ── Non-neutral rate (signal quality) ─────────────────────────────────
        window = list(self._signal_window)
        if window:
            non_neutral = sum(1 for d in window if d != "neutral")
            non_neutral_rate = round(non_neutral / len(window), 4)
        else:
            non_neutral_rate = 0.0

        # ── Pipeline step availability ────────────────────────────────────────
        calibrator_ok = self._load_calibrator() is not None

        macro_ok = False
        macro_series = 0
        try:
            from ml.macro_store import macro_store

            macro_series = len(macro_store)
            macro_ok = macro_series > 0
        except Exception as _exc:
            logger.debug("Suppressed exception: %s", _exc)

        mtf_ok = False
        if _MTF_FUSION_ENABLED:
            try:
                from research.pipeline.mtf_fusion import (
                    _MTF_STORE_SINGLETON,
                )

                mtf_ok = _MTF_STORE_SINGLETON is not None
            except Exception as _exc:
                logger.debug("Suppressed exception: %s", _exc)

        online_ok = False
        if _ONLINE_LEARNING_ENABLED:
            try:
                from research.pipeline.paper_trading_gate import (
                    get_gate,
                )

                gate = get_gate()
                p3_ok, _ = gate.phase3_ready()
                online_ok = p3_ok
            except Exception as _exc:
                logger.debug("Suppressed exception: %s", _exc)

        # ── Feature count ─────────────────────────────────────────────────────
        feature_count = 0
        try:
            if predictor is not None and hasattr(predictor, "_model"):
                n = getattr(predictor._model, "n_features_in_", 0)
                feature_count = int(n) if n else 0
        except Exception as _exc:
            logger.debug("Suppressed exception: %s", _exc)

        # ── Metadata (oos_accuracy, last_trained_at) ──────────────────────────
        meta = self._load_meta()
        oos_accuracy: float | None = None
        last_trained_at: str | None = None
        if meta:
            raw_acc = meta.get("oos_accuracy") or meta.get("accuracy")
            oos_accuracy = float(raw_acc) if raw_acc is not None else None
            if feature_count == 0:
                fc = meta.get("feature_count", 0)
                feature_count = int(fc) if fc else 0
            last_trained_at = meta.get("validated_at") or meta.get("trained_at")

        # ── SignalFilter EV stats ─────────────────────────────────────────────
        signal_filter_stats: dict[str, Any] = {}
        try:
            from ml.signal_filter import get_signal_filter

            sf = get_signal_filter()
            if hasattr(sf, "get_stats"):
                signal_filter_stats = sf.get_stats()
        except Exception as _exc:
            logger.debug("Suppressed exception: %s", _exc)

        # ── Uptime ────────────────────────────────────────────────────────────
        uptime_seconds: float | None = None
        if self._first_predict_at is not None:
            uptime_seconds = round(time.time() - self._first_predict_at, 1)

        # ── Overall status ────────────────────────────────────────────────────
        if model_available:
            status = "ok"
        elif self._predict_count > 0 and fallback_rate < 1.0:
            status = "degraded"
        else:
            status = "unavailable"

        # ── Stale model ───────────────────────────────────────────────────────
        # Re-run the staleness check so health() always reflects current state.
        self._check_model_staleness()

        # ── Feature drift ─────────────────────────────────────────────────────
        train_stats_available = self._load_train_stats() is not None

        # Degrade status when model is stale or drift is blocking
        if self._model_stale or (self._drift_detected and _DRIFT_BLOCK):
            status = "degraded"

        return {
            "status": status,
            "model_available": model_available,
            "model_version": predictor.version if predictor else "none",
            "feature_count": feature_count,
            "oos_accuracy": oos_accuracy,
            "last_trained_at": last_trained_at,
            "pipeline": {
                "macro_store": macro_ok,
                "macro_series_count": macro_series,
                "mtf_fusion": mtf_ok,
                "calibrator": calibrator_ok,
                "online_learner": online_ok,
            },
            "calibrator_available": calibrator_ok,
            "online_learning_enabled": _ONLINE_LEARNING_ENABLED,
            "mtf_fusion_enabled": _MTF_FUSION_ENABLED,
            "predict_count": self._predict_count,
            "fallback_count": self._fallback_count,
            "fallback_rate": fallback_rate,
            "non_neutral_rate": non_neutral_rate,
            "signal_window_size": len(window),
            "last_latency_ms": self._last_predict_ms,
            "uptime_seconds": uptime_seconds,
            "threshold_long": _THRESHOLD_LONG,
            "threshold_short": _THRESHOLD_SHORT,
            "signal_filter": signal_filter_stats,
            "rollback_count": self._rollback_count,
            "active_model_path": str(self._active_model_path) if self._active_model_path else None,
            "model_reload_failure": self._reload_failure_reason,
            # ── Stale model ────────────────────────────────────────────────
            "stale_model": self._model_stale,
            "model_age_days": self._model_age_days,
            # Where `model_age_days` came from — the sha256-bound timestamp this
            # gate read. Reported next to the age so the two are arithmetic on
            # each other rather than two unattributed numbers, and so an operator
            # can see why it differs from `last_trained_at` (the meta file's).
            "model_provenance_at": self._model_provenance_at,
            "model_provenance_reason": self._model_provenance_reason,
            "model_max_age_days": _MODEL_MAX_AGE_DAYS if _MODEL_MAX_AGE_DAYS > 0 else None,
            "stale_model_block": _STALE_MODEL_BLOCK,
            # ── Feature drift ──────────────────────────────────────────────
            "feature_drift_detected": self._drift_detected,
            "feature_drift_z_max": self._drift_z_max,
            "feature_drift_threshold": _DRIFT_Z_THRESHOLD,
            "feature_drift_blocking": _DRIFT_BLOCK,
            "feature_drift_buffer_size": len(self._drift_buffer),
            "feature_drift_window": _DRIFT_WINDOW,
            "train_stats_available": train_stats_available,
            "checked_at": datetime.now(UTC).isoformat(),
        }

    # ── Model reload / rollback ───────────────────────────────────────────────

    def _refuse_after_reload_failure(self, reason: str) -> None:
        """Invalidate cached serving state after an explicit reload refusal."""
        self._reload_failure_reason = reason
        self._predictor = None
        self._active_model_path = None
        self._meta_cache = None
        try:
            from ml.live_inference import _install_advanced_predictor

            _install_advanced_predictor(None)
        except Exception as exc:
            logger.error("Could not clear cached live predictor after reload refusal: %s", exc)

    def reload_model(self, model_path: Path | None = None) -> bool:
        """Hot-reload the registry-active model or an explicit local test path.

        With no path, both artifact and version are resolved from ModelRegistry.
        Production refuses an explicit path that is not the active registry
        artifact. Integrity checks are forced before this method can succeed.
        """
        try:
            from ml.live_inference import AdvancedModelPredictor, _install_advanced_predictor

            new_predictor = (
                AdvancedModelPredictor() if model_path is None else AdvancedModelPredictor(model_path=Path(model_path))
            )
            target = Path(new_predictor.model_path)
            if not new_predictor.is_available:
                logger.error("reload_model: serving artifact does not exist: %s", target)
                self._refuse_after_reload_failure(f"serving artifact is absent: {target}")
                return False

            if not new_predictor._load():
                logger.error(
                    "reload_model: refused registry serving model %s (%s)",
                    new_predictor.version,
                    target,
                )
                self._refuse_after_reload_failure(f"serving artifact failed verification or load: {target}")
                return False

            if self._predictor is not None:
                previous_path = getattr(self._predictor, "model_path", None)
                if previous_path is not None:
                    self._previous_model_path = Path(previous_path)

            _install_advanced_predictor(new_predictor)
            self._predictor = new_predictor  # type: ignore[assignment]
            self._active_model_path = target
            self._meta_cache = None
            self._reload_failure_reason = None
            logger.info(
                "reload_model: loaded registry version %s from %s",
                new_predictor.version,
                target,
            )
            _PROM.model_version_info.labels(model_id=new_predictor.version).set(1)
            return True
        except Exception as exc:
            logger.error("reload_model: failed: %s", exc)
            self._refuse_after_reload_failure(f"model reload failed: {exc}")
            return False

    def rollback_model(self) -> bool:
        """
        Revert to the previously loaded model.

        Used when a newly deployed model degrades signal quality or accuracy.
        Returns True on success, False when no previous model is available.
        """
        if self._previous_model_path is None:
            logger.warning("rollback_model: no previous model to roll back to")
            return False

        logger.warning(
            "rollback_model: reverting from %s to %s",
            self._active_model_path,
            self._previous_model_path,
        )
        success = self.reload_model(self._previous_model_path)
        if success:
            self._rollback_count += 1
            _PROM.rollback_total.labels(reason="manual_rollback").inc()
            logger.warning("rollback_model: rollback complete (count=%d)", self._rollback_count)
        return success


# ── Module-level singleton ────────────────────────────────────────────────────

_engine: InferenceEngine | None = None


def get_inference_engine() -> InferenceEngine:
    """Return the module-level InferenceEngine singleton."""
    global _engine
    if _engine is None:
        _engine = InferenceEngine()
    return _engine
