# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
ml/continuous_learning.py
==========================
MLOps Continuous Learning Pipeline — automated retraining, shadow deployment,
and champion/challenger model promotion.

Architecture
------------
- DriftTrigger: monitors feature/prediction drift and triggers retraining
  when statistical thresholds are breached.
- RetrainingOrchestrator: manages the full retraining lifecycle including
  data collection, feature engineering, training, and validation.
- ShadowDeployment: runs new models in shadow mode alongside production,
  comparing predictions without affecting live trading.
- ChampionChallenger: promotes challenger models to production only when
  they statistically outperform the champion over a configurable window.

Usage
-----
    from ml.continuous_learning import get_continuous_learning_pipeline

    pipeline = get_continuous_learning_pipeline()
    await pipeline.start(
        model_registry=registry,
        data_store=tick_store,
        event_bus=bus,
    )
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import logging
import os
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

UTC = timezone.utc
logger = logging.getLogger(__name__)

# ── Configuration ─────────────────────────────────────────────────────────────

_DRIFT_CHECK_INTERVAL_S = int(os.getenv("ML_DRIFT_CHECK_INTERVAL_S", "3600"))
_DRIFT_PSI_THRESHOLD = float(os.getenv("ML_DRIFT_PSI_THRESHOLD", "0.2"))
_DRIFT_KS_THRESHOLD = float(os.getenv("ML_DRIFT_KS_THRESHOLD", "0.1"))
_SHADOW_MIN_PREDICTIONS = int(os.getenv("ML_SHADOW_MIN_PREDICTIONS", "500"))
_SHADOW_CONFIDENCE_LEVEL = float(os.getenv("ML_SHADOW_CONFIDENCE_LEVEL", "0.95"))
_RETRAIN_COOLDOWN_HOURS = int(os.getenv("ML_RETRAIN_COOLDOWN_HOURS", "24"))
_RETRAIN_FAILURE_COOLDOWN_S = max(1.0, float(os.getenv("ML_RETRAIN_FAILURE_COOLDOWN_S", "60")))
_CHAMPION_MIN_IMPROVEMENT = float(os.getenv("ML_CHAMPION_MIN_IMPROVEMENT", "0.02"))
_INFERENCE_TIMEFRAME = os.getenv("INFERENCE_TIMEFRAME", "daily").lower()
_CONTINUOUS_TIMEFRAME_S = 3600 if _INFERENCE_TIMEFRAME == "intraday" else 86400
_CONTINUOUS_TIMEFRAME_LABEL = "H1" if _INFERENCE_TIMEFRAME == "intraday" else "D1"
_DEFAULT_TRAINING_DATA_DAYS = "180" if _INFERENCE_TIMEFRAME == "intraday" else "1825"
_TRAINING_DATA_DAYS = int(os.getenv("ML_TRAINING_DATA_DAYS", _DEFAULT_TRAINING_DATA_DAYS))
_DRIFT_REFERENCE_BARS = max(200, int(os.getenv("ML_DRIFT_REFERENCE_BARS", "1000")))
_DRIFT_REFERENCE_MIN_SAMPLES = max(100, int(os.getenv("ML_DRIFT_REFERENCE_MIN_SAMPLES", "250")))
_ML_MUTATION_LOCK_KEY = "hopefx:ml:continuous:mutation"
_ML_RETRAIN_COOLDOWN_KEY = "hopefx:ml:continuous:retrain:cooldown"
_ML_MUTATION_LOCK_TTL_S = max(60, int(os.getenv("ML_CONTINUOUS_LOCK_TTL_S", "7200")))
_ML_EVIDENCE_LEADER_KEY = "hopefx:ml:continuous:evidence-leader"
_ML_EVIDENCE_LEADER_TTL_S = max(30, int(os.getenv("ML_CONTINUOUS_EVIDENCE_LEADER_TTL_S", "90")))
_ML_EVIDENCE_LEADER_RETRY_S = max(1.0, float(os.getenv("ML_CONTINUOUS_EVIDENCE_LEADER_RETRY_S", "5")))


class ContinuousLearningCoordinationError(RuntimeError):
    """Shared coordination required for an ML mutation but unavailable."""


def _distributed_coordination_required() -> bool:
    """True whenever per-process state is insufficient for safe mutation."""
    if os.getenv("APP_ENV", "development").lower() == "production":
        return True
    try:
        return int(os.getenv("WEB_CONCURRENCY", "1")) > 1
    except (TypeError, ValueError):
        return True


def _coordination_redis(event_bus: Any) -> Any:
    """Use the already-configured Sentinel/TLS-aware EventBus Redis client."""
    if not _distributed_coordination_required():
        return None
    if event_bus is None or getattr(event_bus, "_degraded", False):
        raise ContinuousLearningCoordinationError("continuous-learning mutation requires shared Redis coordination")
    client = getattr(event_bus, "_redis", None)
    if client is None:
        raise ContinuousLearningCoordinationError(
            "continuous-learning mutation requires a connected shared Redis client"
        )
    return client


class _MLMutationLease:
    """Owned Redis lease serialising one class of continuous-learning work."""

    _RENEW_SCRIPT = (
        "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('expire', KEYS[1], ARGV[2]) else return 0 end"
    )
    _DELETE_SCRIPT = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end"

    def __init__(
        self,
        event_bus: Any,
        *,
        key: str = _ML_MUTATION_LOCK_KEY,
        ttl_s: int = _ML_MUTATION_LOCK_TTL_S,
        label: str = "mutation",
    ) -> None:
        self._event_bus = event_bus
        self._redis: Any = None
        self._key = key
        self._ttl_s = ttl_s
        self._label = label
        self._token = f"{os.getpid()}:{uuid.uuid4().hex}"
        self._owned = False
        self._lost = False
        self._renew_task: asyncio.Task | None = None
        self._acquire_lock = asyncio.Lock()

    @property
    def token(self) -> str:
        return self._token

    @property
    def owned(self) -> bool:
        return self._owned and not self._lost

    async def acquire(self) -> bool:
        async with self._acquire_lock:
            if self._owned:
                try:
                    await self.ensure_owned()
                    return True
                except ContinuousLearningCoordinationError:
                    await self.release()

            self._lost = False
            if not _distributed_coordination_required():
                self._owned = True
                return True
            self._redis = _coordination_redis(self._event_bus)
            try:
                self._owned = bool(
                    await self._redis.set(
                        self._key,
                        self._token,
                        nx=True,
                        ex=self._ttl_s,
                    )
                )
            except Exception as exc:
                raise ContinuousLearningCoordinationError(
                    f"continuous-learning Redis {self._label} lease acquisition failed: {exc}"
                ) from exc
            if self._owned:
                self._renew_task = asyncio.create_task(
                    self._renew_loop(),
                    name=f"continuous_learning_{self._label}_lease",
                )
            return self._owned

    async def _renew_loop(self) -> None:
        interval = max(10.0, self._ttl_s / 3.0)
        while self._owned:
            try:
                await asyncio.sleep(interval)
                renewed = await self._redis.eval(
                    self._RENEW_SCRIPT,
                    1,
                    self._key,
                    self._token,
                    self._ttl_s,
                )
                if int(renewed or 0) != 1:
                    self._lost = True
                    logger.error(
                        "Continuous-learning distributed %s lease was lost",
                        self._label,
                    )
                    return
            except asyncio.CancelledError:
                return
            except Exception as exc:
                self._lost = True
                logger.error(
                    "Continuous-learning %s lease renewal failed: %s",
                    self._label,
                    exc,
                )
                return

    async def ensure_owned(self) -> None:
        if not _distributed_coordination_required():
            return
        if not self._owned or self._lost or self._redis is None:
            raise ContinuousLearningCoordinationError(f"continuous-learning {self._label} lease is not owned")
        try:
            owner = await self._redis.get(self._key)
        except Exception as exc:
            self._lost = True
            raise ContinuousLearningCoordinationError(
                f"continuous-learning {self._label} lease cannot be verified: {exc}"
            ) from exc
        if owner != self._token:
            self._lost = True
            raise ContinuousLearningCoordinationError(f"continuous-learning {self._label} lease ownership changed")

    async def release(self) -> None:
        task = self._renew_task
        self._renew_task = None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        if _distributed_coordination_required() and self._owned and self._redis is not None:
            with contextlib.suppress(Exception):
                await self._redis.eval(
                    self._DELETE_SCRIPT,
                    1,
                    self._key,
                    self._token,
                )
        self._owned = False
        self._lost = False


class _MLEvidenceLease(_MLMutationLease):
    """Elect one worker to own drift/shadow evidence for Redis pub/sub broadcasts."""

    def __init__(self, event_bus: Any) -> None:
        super().__init__(
            event_bus,
            key=_ML_EVIDENCE_LEADER_KEY,
            ttl_s=_ML_EVIDENCE_LEADER_TTL_S,
            label="evidence",
        )


async def _shared_retrain_cooldown_active(event_bus: Any) -> bool:
    if not _distributed_coordination_required() or _RETRAIN_COOLDOWN_HOURS <= 0:
        return False
    client = _coordination_redis(event_bus)
    try:
        return bool(await client.exists(_ML_RETRAIN_COOLDOWN_KEY))
    except Exception as exc:
        raise ContinuousLearningCoordinationError(f"continuous-learning cooldown check failed: {exc}") from exc


async def _claim_shared_retrain_cooldown(event_bus: Any, token: str) -> bool:
    if not _distributed_coordination_required() or _RETRAIN_COOLDOWN_HOURS <= 0:
        return True
    client = _coordination_redis(event_bus)
    try:
        return bool(
            await client.set(
                _ML_RETRAIN_COOLDOWN_KEY,
                token,
                nx=True,
                ex=max(1, _RETRAIN_COOLDOWN_HOURS * 3600),
            )
        )
    except Exception as exc:
        raise ContinuousLearningCoordinationError(f"continuous-learning cooldown reservation failed: {exc}") from exc


async def _release_shared_retrain_cooldown(event_bus: Any, token: str) -> None:
    if not _distributed_coordination_required() or _RETRAIN_COOLDOWN_HOURS <= 0:
        return
    client = _coordination_redis(event_bus)
    script = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end"
    with contextlib.suppress(Exception):
        await client.eval(script, 1, _ML_RETRAIN_COOLDOWN_KEY, token)


# ── Prometheus metrics ────────────────────────────────────────────────────────

try:
    from prometheus_client import Counter, Gauge

    _drift_detections = Counter(
        "hopefx_ml_drift_detections_total",
        "Number of drift events detected",
        ["drift_type"],
    )
    _retraining_runs = Counter(
        "hopefx_ml_retraining_runs_total",
        "Number of retraining runs",
        ["outcome"],
    )
    _shadow_predictions = Counter(
        "hopefx_ml_shadow_predictions_total",
        "Number of shadow model predictions",
    )
    _model_promotions = Counter(
        "hopefx_ml_model_promotions_total",
        "Number of model promotions",
    )
    _current_drift_score = Gauge(
        "hopefx_ml_current_drift_score",
        "Current drift score (PSI)",
    )
    _shadow_accuracy = Gauge(
        "hopefx_ml_shadow_accuracy",
        "Current shadow model accuracy",
    )
    _PROM_OK = True
except Exception:
    _PROM_OK = False


# ── Enums ─────────────────────────────────────────────────────────────────────


class DriftType(Enum):
    FEATURE_DRIFT = "feature_drift"
    PREDICTION_DRIFT = "prediction_drift"
    PERFORMANCE_DRIFT = "performance_drift"


class RetrainingState(Enum):
    IDLE = "idle"
    COLLECTING_DATA = "collecting_data"
    TRAINING = "training"
    VALIDATING = "validating"
    SHADOW_TESTING = "shadow_testing"
    PROMOTING = "promoting"
    FAILED = "failed"


class ShadowState(Enum):
    RUNNING = "running"
    EVALUATING = "evaluating"
    PROMOTED = "promoted"
    REJECTED = "rejected"


# ── Data Models ───────────────────────────────────────────────────────────────


@dataclass
class DriftReport:
    """Report from a drift detection check."""

    timestamp: datetime
    drift_type: DriftType
    score: float
    threshold: float
    is_drifted: bool
    details: dict[str, Any] = field(default_factory=dict)
    affected_features: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "drift_type": self.drift_type.value,
            "score": self.score,
            "threshold": self.threshold,
            "is_drifted": self.is_drifted,
            "details": self.details,
            "affected_features": self.affected_features,
        }


@dataclass
class ShadowResult:
    """Resolved, paired evidence for one challenger against the champion."""

    model_version: str
    predictions: int = 0
    correct_predictions: int = 0
    champion_correct_predictions: int = 0
    challenger_only_wins: int = 0
    champion_only_wins: int = 0
    ties: int = 0
    total_pnl: float = 0.0
    champion_pnl: float = 0.0
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    state: ShadowState = ShadowState.RUNNING

    @property
    def accuracy(self) -> float:
        if self.predictions == 0:
            return 0.0
        return self.correct_predictions / self.predictions

    @property
    def champion_accuracy(self) -> float:
        if self.predictions == 0:
            return 0.0
        return self.champion_correct_predictions / self.predictions

    @property
    def accuracy_improvement(self) -> float:
        return self.accuracy - self.champion_accuracy

    @property
    def pnl_improvement(self) -> float:
        """Relative improvement in simulated one-unit directional return.

        These are shadow pre-screen returns, not broker P&L and not a substitute
        for ModelRegistry's artifact-bound trade and reconciliation evidence.
        """
        if self.champion_pnl == 0:
            return 0.0
        return (self.total_pnl - self.champion_pnl) / abs(self.champion_pnl)

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_version": self.model_version,
            "predictions": self.predictions,
            "correct_predictions": self.correct_predictions,
            "champion_correct_predictions": self.champion_correct_predictions,
            "accuracy": self.accuracy,
            "champion_accuracy": self.champion_accuracy,
            "accuracy_improvement": self.accuracy_improvement,
            "challenger_only_wins": self.challenger_only_wins,
            "champion_only_wins": self.champion_only_wins,
            "ties": self.ties,
            "total_pnl": self.total_pnl,
            "champion_pnl": self.champion_pnl,
            "pnl_improvement": self.pnl_improvement,
            "started_at": self.started_at.isoformat(),
            "state": self.state.value,
        }


@dataclass
class PendingShadowObservation:
    """A scored live bar waiting for its exact target-horizon realized outcome."""

    decision_id: str
    symbol: str
    timeframe_s: int
    bar_timestamp: datetime
    anchor_close: float
    champion_prediction: float
    shadow_predictions: dict[str, float]
    target_horizon_bars: int = 1


# ── Drift Detection ──────────────────────────────────────────────────────────


class DriftDetector:
    """
    Monitors feature and prediction distributions for statistical drift.

    Uses Population Stability Index (PSI) for feature drift and
    Kolmogorov-Smirnov test for prediction distribution drift.
    """

    def __init__(self) -> None:
        self._reference_distributions: dict[str, np.ndarray] = {}
        self._current_window: dict[str, list[float]] = {}
        self._window_size = 1000
        self._last_check: datetime | None = None

    def set_reference(self, feature_name: str, distribution: np.ndarray) -> None:
        """Set the reference distribution for a feature (from training data)."""
        self._reference_distributions[feature_name] = distribution

    def add_observation(self, feature_name: str, value: float) -> None:
        """Add a new observation to the current window."""
        if feature_name not in self._current_window:
            self._current_window[feature_name] = []
        self._current_window[feature_name].append(value)
        # Keep window bounded
        if len(self._current_window[feature_name]) > self._window_size:
            self._current_window[feature_name] = self._current_window[feature_name][-self._window_size :]

    def coverage(self, *, min_samples: int = 100) -> dict[str, Any]:
        """Describe which *actually scored* features have measurable references.

        Historical references are intentionally built only from causal historical
        data. Live/data-layer-only features therefore remain explicitly
        unreferenced instead of receiving fabricated baselines.
        """
        reference_names = set(self._reference_distributions)
        observed_names = {name for name, values in self._current_window.items() if values}
        comparable = observed_names & reference_names
        measured = {name for name in comparable if len(self._current_window.get(name, [])) >= min_samples}
        warming = comparable - measured
        unreferenced = observed_names - reference_names

        if not observed_names or not measured:
            status = "unmeasured"
        elif unreferenced or warming:
            status = "partial"
        else:
            status = "measured"

        return {
            "measurement_status": status,
            "reference_feature_count": len(reference_names),
            "observed_feature_count": len(observed_names),
            "comparable_feature_count": len(comparable),
            "measured_feature_count": len(measured),
            "unreferenced_observed_feature_count": len(unreferenced),
            "unreferenced_observed_features": sorted(unreferenced),
            "warming_observed_feature_count": len(warming),
            "warming_observed_features": sorted(warming),
        }

    def check_drift(self) -> DriftReport:
        """
        Run drift detection on all tracked features.

        Returns a DriftReport with the overall drift score and affected features.
        """
        self._last_check = datetime.now(UTC)
        psi_scores: dict[str, float] = {}
        affected = []

        for feature_name, reference in self._reference_distributions.items():
            current = self._current_window.get(feature_name, [])
            if len(current) < 100:
                continue  # Not enough data

            current_arr = np.array(current)
            psi = self._calculate_psi(reference, current_arr)
            psi_scores[feature_name] = psi

            if psi > _DRIFT_PSI_THRESHOLD:
                affected.append(feature_name)

        # A numeric zero is retained for the dataclass score for compatibility,
        # but coverage says whether that zero was actually measured. Operators
        # must never interpret an empty PSI set as proof of stability.
        overall_score = max(psi_scores.values()) if psi_scores else 0.0
        is_drifted = bool(psi_scores) and overall_score > _DRIFT_PSI_THRESHOLD
        coverage = self.coverage(min_samples=100)

        if _PROM_OK:
            _current_drift_score.set(overall_score if psi_scores else float("nan"))
            if is_drifted:
                _drift_detections.labels(drift_type="feature_drift").inc()

        return DriftReport(
            timestamp=datetime.now(UTC),
            drift_type=DriftType.FEATURE_DRIFT,
            score=overall_score,
            threshold=_DRIFT_PSI_THRESHOLD,
            is_drifted=is_drifted,
            details={"psi_scores": psi_scores, **coverage},
            affected_features=affected,
        )

    def _calculate_psi(self, reference: np.ndarray, current: np.ndarray, bins: int = 20) -> float:
        """
        Calculate Population Stability Index (PSI).

        PSI < 0.1: No significant drift
        0.1 <= PSI < 0.2: Moderate drift
        PSI >= 0.2: Significant drift — retraining recommended
        """
        # Create bins from reference distribution
        breakpoints = np.linspace(
            min(reference.min(), current.min()),
            max(reference.max(), current.max()),
            bins + 1,
        )

        ref_counts = np.histogram(reference, bins=breakpoints)[0]
        cur_counts = np.histogram(current, bins=breakpoints)[0]

        # Normalize to proportions
        ref_pct = ref_counts / max(ref_counts.sum(), 1)
        cur_pct = cur_counts / max(cur_counts.sum(), 1)

        # Avoid division by zero
        ref_pct = np.clip(ref_pct, 1e-6, None)
        cur_pct = np.clip(cur_pct, 1e-6, None)

        # PSI formula
        psi = np.sum(
            (cur_pct - ref_pct) * np.log(cur_pct / ref_pct)
        )  # healer: ignore — cur_pct clipped to [1e-6, None] above; log/div safe
        return float(psi)

    def check_prediction_drift(self, recent_predictions: np.ndarray, reference_predictions: np.ndarray) -> DriftReport:
        """Check for drift in prediction distributions using KS test."""
        from scipy import stats

        ks_stat, p_value = stats.ks_2samp(reference_predictions, recent_predictions)
        # bool(): scipy returns numpy scalars, so a bare comparison yields a
        # numpy.bool_. DriftReport.to_dict() exists to build a JSON payload,
        # and json.dumps cannot serialise that -- the score beside it was
        # already coerced with float() for the same reason.
        is_drifted = bool(ks_stat > _DRIFT_KS_THRESHOLD)

        if _PROM_OK and is_drifted:
            _drift_detections.labels(drift_type="prediction_drift").inc()

        return DriftReport(
            timestamp=datetime.now(UTC),
            drift_type=DriftType.PREDICTION_DRIFT,
            score=float(ks_stat),
            threshold=_DRIFT_KS_THRESHOLD,
            is_drifted=is_drifted,
            details={"ks_statistic": float(ks_stat), "p_value": float(p_value)},
        )


# ── Retraining Orchestrator ──────────────────────────────────────────────────


class RetrainingOrchestrator:
    """
    Manages the full model retraining lifecycle.

    Steps:
    1. Collect recent training data from the tick store
    2. Engineer features using the existing feature pipeline
    3. Train a new model version
    4. Validate on out-of-sample data
    5. Deploy in shadow mode for live comparison
    """

    def __init__(self) -> None:
        self._state = RetrainingState.IDLE
        self._last_retrain: datetime | None = None
        self._last_failure_at: datetime | None = None
        self._failure_cooldown_until: datetime | None = None
        self._current_run_id: str | None = None
        self._model_registry: Any = None
        self._data_store: Any = None
        self._event_bus: Any = None
        self._target_horizon_bars: int = 1

    @property
    def state(self) -> RetrainingState:
        return self._state

    @property
    def can_retrain(self) -> bool:
        """Check success and failure cooldowns without blocking the monitor task."""
        now = datetime.now(UTC)
        if self._failure_cooldown_until is not None and now < self._failure_cooldown_until:
            return False
        if self._last_retrain is None:
            return True
        cooldown = timedelta(hours=_RETRAIN_COOLDOWN_HOURS)
        return now - self._last_retrain > cooldown

    @property
    def failure_cooldown_remaining_s(self) -> float:
        """Seconds until a failed retrain may be attempted again."""
        if self._failure_cooldown_until is None:
            return 0.0
        return max(0.0, (self._failure_cooldown_until - datetime.now(UTC)).total_seconds())

    def _resolve_retraining_target_horizon(self) -> int | None:
        """Use the serving champion's exact target horizon for its challenger."""
        if self._model_registry is None or not hasattr(self._model_registry, "active_version"):
            local = os.getenv("APP_ENV", "development").strip().lower()
            return 1 if local in {"development", "dev", "test", "testing", "local"} else None
        try:
            from ml.model_registry import resolve_target_horizon_bars

            active = self._model_registry.active_version()
            horizon = resolve_target_horizon_bars(active)
        except Exception as exc:
            logger.error("Retraining target horizon could not be resolved: %s", exc)
            return None
        if horizon is None:
            logger.error("Retraining refused: active model target horizon is missing or contradictory")
        return horizon

    async def trigger_retraining(
        self,
        drift_report: DriftReport,
        model_registry: Any = None,
        data_store: Any = None,
        event_bus: Any = None,
    ) -> str | None:
        """Trigger one globally serialized retraining run."""
        if model_registry is not None:
            self._model_registry = model_registry
        if data_store is not None:
            self._data_store = data_store
        if event_bus is not None:
            self._event_bus = event_bus
        if self._model_registry is None or not hasattr(self._model_registry, "register"):
            logger.error("Retraining refused: ModelRegistry registration gate unavailable")
            return None

        lease = _MLMutationLease(self._event_bus)
        try:
            acquired = await lease.acquire()
        except ContinuousLearningCoordinationError as exc:
            logger.error("Retraining refused: %s", exc)
            if _PROM_OK:
                _retraining_runs.labels(outcome="coordination_unavailable").inc()
            return None
        if not acquired:
            logger.info("Retraining skipped: another worker owns the ML mutation lease")
            if _PROM_OK:
                _retraining_runs.labels(outcome="concurrent").inc()
            return None

        try:
            if await _shared_retrain_cooldown_active(self._event_bus):
                logger.info("Retraining skipped: shared cross-worker cooldown is active")
                return None
            return await self._trigger_retraining_locked(drift_report, lease)
        except ContinuousLearningCoordinationError as exc:
            logger.error("Retraining refused: %s", exc)
            if _PROM_OK:
                _retraining_runs.labels(outcome="coordination_unavailable").inc()
            return None
        finally:
            await lease.release()

    async def _trigger_retraining_locked(
        self,
        drift_report: DriftReport,
        lease: _MLMutationLease,
    ) -> str | None:
        """Run retraining while the global mutation lease is held."""
        if not self.can_retrain:
            logger.info(
                "Retraining skipped: cooldown period active (last: %s)",
                self._last_retrain,
            )
            return None

        if self._state != RetrainingState.IDLE:
            logger.warning("Retraining already in progress (state: %s)", self._state.value)
            return None

        self._current_run_id = f"retrain_{int(time.time())}"

        try:
            target_horizon = self._resolve_retraining_target_horizon()
            if target_horizon is None:
                self._state = RetrainingState.FAILED
                if _PROM_OK:
                    _retraining_runs.labels(outcome="target_horizon_unproven").inc()
                return None
            self._target_horizon_bars = target_horizon

            # Step 1: Collect data
            self._state = RetrainingState.COLLECTING_DATA
            training_data = await self._collect_training_data()
            if training_data is None or len(training_data) < 1000:
                logger.warning(
                    "Insufficient training data (%d samples)", len(training_data) if training_data is not None else 0
                )
                self._state = RetrainingState.FAILED
                if _PROM_OK:
                    _retraining_runs.labels(outcome="insufficient_data").inc()
                return None

            # Step 2: Train
            self._state = RetrainingState.TRAINING
            model_path, metrics = await self._train_model(training_data)
            if model_path is None:
                self._state = RetrainingState.FAILED
                if _PROM_OK:
                    _retraining_runs.labels(outcome="training_failed").inc()
                return None

            # Step 3: Validate
            self._state = RetrainingState.VALIDATING
            is_valid = await self._validate_model(model_path, metrics)
            if not is_valid:
                self._state = RetrainingState.FAILED
                if _PROM_OK:
                    _retraining_runs.labels(outcome="validation_failed").inc()
                return None

            # Step 4: mutate the registry only while shared ownership is proven.
            await lease.ensure_owned()
            cooldown_claimed = await _claim_shared_retrain_cooldown(
                self._event_bus,
                lease.token,
            )
            if not cooldown_claimed:
                logger.info("Retraining registration skipped: shared cooldown is already claimed")
                self._state = RetrainingState.IDLE
                return None
            try:
                version_id = await self._register_model(model_path, metrics)
            except Exception:
                await _release_shared_retrain_cooldown(self._event_bus, lease.token)
                raise

            self._state = RetrainingState.IDLE
            self._last_retrain = datetime.now(UTC)

            if _PROM_OK:
                _retraining_runs.labels(outcome="success").inc()

            logger.info(
                "Retraining completed: version=%s accuracy=%.4f",
                version_id,
                metrics.get("oos_accuracy", 0),
            )
            return version_id

        except Exception as exc:
            logger.error("Retraining failed: %s", exc, exc_info=True)
            self._state = RetrainingState.FAILED
            if _PROM_OK:
                _retraining_runs.labels(outcome="error").inc()
            return None
        finally:
            if self._state == RetrainingState.FAILED:
                # A failed retrain must not sleep while holding the mutation lease
                # or block outcome resolution/promotion monitoring. Record a
                # non-blocking retry deadline and return the state machine to idle.
                self._last_failure_at = datetime.now(UTC)
                self._failure_cooldown_until = self._last_failure_at + timedelta(seconds=_RETRAIN_FAILURE_COOLDOWN_S)
                self._state = RetrainingState.IDLE
            elif self._state != RetrainingState.IDLE:
                # Cancellation must not strand the singleton in COLLECTING_DATA
                # or TRAINING after the outer lease has been released.
                self._state = RetrainingState.IDLE

    @staticmethod
    def _as_ohlcv_frame(data: Any) -> pd.DataFrame | None:
        """Normalise a historical-store response without guessing unnamed arrays."""
        if data is None:
            return None
        if isinstance(data, pd.DataFrame):
            frame = data.copy()
        elif isinstance(data, (list, tuple)) and data and isinstance(data[0], dict):
            frame = pd.DataFrame(data)
        else:
            logger.error(
                "Continuous learning refused historical data of type %s: OHLCV column names are required",
                type(data).__name__,
            )
            return None

        frame.columns = [str(c).lower() for c in frame.columns]
        if "bar_ts_ns" in frame.columns and "timestamp" not in frame.columns:
            frame["timestamp"] = pd.to_datetime(frame["bar_ts_ns"], unit="ns", utc=True)
        elif "ts_ns" in frame.columns and "timestamp" not in frame.columns:
            frame["timestamp"] = pd.to_datetime(frame["ts_ns"], unit="ns", utc=True)
        elif "timestamp" in frame.columns:
            frame["timestamp"] = pd.to_datetime(frame["timestamp"], utc=True, errors="coerce")

        if "timestamp" in frame.columns:
            frame = frame.dropna(subset=["timestamp"]).set_index("timestamp")

        required = ["open", "high", "low", "close"]
        if any(col not in frame.columns for col in required):
            logger.error(
                "Continuous learning OHLCV response is missing columns: %s",
                [c for c in required if c not in frame.columns],
            )
            return None
        if "volume" not in frame.columns:
            frame["volume"] = 0.0
        frame = frame[["open", "high", "low", "close", "volume"]].apply(pd.to_numeric, errors="coerce").dropna()
        if not frame.index.is_monotonic_increasing:
            frame = frame.sort_index()
        return frame

    async def _collect_training_data(self) -> pd.DataFrame | None:
        """Collect recent real OHLCV data from the configured durable store."""
        if not self._data_store:
            logger.warning("No data store configured for retraining")
            return None

        try:
            cutoff = datetime.now(UTC) - timedelta(days=_TRAINING_DATA_DAYS)
            data: Any = None

            if hasattr(self._data_store, "get_historical_data"):
                data = await self._data_store.get_historical_data(
                    symbol="XAU_USD",
                    timeframe=_CONTINUOUS_TIMEFRAME_LABEL,
                    start=cutoff,
                    end=datetime.now(UTC),
                )
            elif hasattr(self._data_store, "to_ohlcv_df"):
                # Train in the same bar regime served by InferenceEngine.
                # A short-retention backend must fail honestly as insufficient
                # data rather than silently changing the model timeframe.
                limit = max(
                    1000,
                    (_TRAINING_DATA_DAYS * 86400 + _CONTINUOUS_TIMEFRAME_S - 1) // _CONTINUOUS_TIMEFRAME_S,
                )
                data = await self._data_store.to_ohlcv_df(
                    "XAU_USD",
                    timeframe_s=_CONTINUOUS_TIMEFRAME_S,
                    limit=limit,
                )
            elif hasattr(self._data_store, "ohlcv"):
                limit = max(
                    1000,
                    (_TRAINING_DATA_DAYS * 86400 + _CONTINUOUS_TIMEFRAME_S - 1) // _CONTINUOUS_TIMEFRAME_S,
                )
                maybe = self._data_store.ohlcv(
                    "XAU_USD",
                    timeframe_s=_CONTINUOUS_TIMEFRAME_S,
                    limit=limit,
                )
                data = await maybe if asyncio.iscoroutine(maybe) else maybe
            elif hasattr(self._data_store, "read_range"):
                maybe = self._data_store.read_range(
                    symbol="XAU_USD",
                    start_ts=cutoff.timestamp(),
                    end_ts=time.time(),
                )
                data = await maybe if asyncio.iscoroutine(maybe) else maybe
            else:
                logger.error(
                    "Configured retraining store %s exposes no supported historical OHLCV method",
                    type(self._data_store).__name__,
                )
                return None

            return self._as_ohlcv_frame(data)
        except Exception as exc:
            logger.error("Data collection failed: %s", exc)
            return None

    async def _train_model(self, training_data: pd.DataFrame) -> tuple[Path | None, dict[str, Any]]:
        """Train a chronological challenger on the same extended feature family used live."""
        try:
            joblib = importlib.import_module("joblib")
            RandomForestClassifier = importlib.import_module("sklearn.ensemble").RandomForestClassifier
            Pipeline = importlib.import_module("sklearn.pipeline").Pipeline
            StandardScaler = importlib.import_module("sklearn.preprocessing").StandardScaler

            from ml.feature_set import FEATURE_SET_VERSION, stamp_feature_set_version
            from ml.features_extended import build_extended_features
            from ml.model_artifact_integrity import record_artifact
            from ml.oos_skill import oos_skill_metrics

            target_horizon = int(self._target_horizon_bars)
            if target_horizon <= 0:
                raise ValueError("continuous-learning target horizon must be positive")

            X, y = build_extended_features(
                training_data,
                macro_df=None,
                horizon=target_horizon,
                use_filtered_target=False,
                drop_unlabelled=True,
                min_move_atr=0.0,
            )
            if X is None or y is None or len(X) < 1000:
                raise ValueError(f"extended feature builder produced only {0 if X is None else len(X)} rows")

            split_idx = int(len(X) * 0.8)
            # Purge the full target horizon so no training label consumes a
            # price inside the OOS window.
            train_end = max(1, split_idx - target_horizon)
            X_train, y_train = X.iloc[:train_end], y.iloc[:train_end]
            X_oos, y_oos = X.iloc[split_idx:], y.iloc[split_idx:]
            if len(X_train) < 500 or len(X_oos) < 100:
                raise ValueError(f"insufficient chronological split train={len(X_train)} oos={len(X_oos)}")

            estimators = max(50, int(os.getenv("ML_CONTINUOUS_RF_ESTIMATORS", "300")))
            model = Pipeline(
                [
                    ("scale", StandardScaler()),
                    (
                        "model",
                        RandomForestClassifier(
                            n_estimators=estimators,
                            class_weight="balanced",
                            random_state=42,
                            n_jobs=-1,
                        ),
                    ),
                ]
            )
            await asyncio.to_thread(model.fit, X_train, y_train)
            # Bind the current feature-definition contract to the exact
            # challenger artifact, just like ml/train_advanced.py. Without this
            # stamp live inference can interpret a freshly-trained candidate as
            # a legacy feature-set model after promotion.
            stamp_feature_set_version(model, FEATURE_SET_VERSION)

            pred = await asyncio.to_thread(model.predict, X_oos)
            proba = await asyncio.to_thread(model.predict_proba, X_oos)
            positive = proba[:, 1] if getattr(proba, "ndim", 1) == 2 and proba.shape[1] > 1 else pred.astype(float)

            # Overlapping H-bar labels remain dependent across roughly H bars,
            # so the AUC bootstrap block matches the target horizon.
            skill = oos_skill_metrics(y_oos, positive, pred, block_len=target_horizon)
            accuracy = float(skill["oos_accuracy"])
            balanced = float(skill["oos_balanced_accuracy"])
            auc = float(skill["oos_auc"]) if skill.get("oos_auc") is not None else 0.5
            base_rate = float(skill["oos_base_rate"])
            majority = float(skill["oos_majority_baseline_accuracy"])
            p_value = float(skill["oos_p_value_vs_majority"])

            model_path = Path("ml/saved_models") / f"continuous_learning_{int(time.time())}.pkl"
            model_path.parent.mkdir(parents=True, exist_ok=True)
            await asyncio.to_thread(joblib.dump, model, model_path)
            record_artifact(model_path)

            end_value = training_data.index[-1] if len(training_data.index) else None
            data_end = end_value.isoformat() if hasattr(end_value, "isoformat") else None  # type: ignore[union-attr]
            metrics: dict[str, Any] = {
                "oos_accuracy": accuracy,
                "oos_auc": auc,
                "oos_p_value": p_value,
                "oos_balanced_accuracy": balanced,
                "oos_base_rate": base_rate,
                "oos_majority_baseline_accuracy": majority,
                "oos_auc_ci_low": skill.get("oos_auc_ci_low"),
                "oos_auc_ci_high": skill.get("oos_auc_ci_high"),
                "feature_count": int(X.shape[1]),
                "feature_set_version": FEATURE_SET_VERSION,
                "data_end": data_end,
                "symbol": "XAU_USD",
                "timeframe_s": _CONTINUOUS_TIMEFRAME_S,
                "target_horizon_bars": target_horizon,
                # Classification evidence can admit a challenger to SHADOW,
                # never to live. ModelRegistry.promote() separately requires
                # artifact-bound trade evidence and a credible Sharpe.
                "sharpe_gate_passed": False,
                "n_trades": None,
                "sharpe": None,
            }
            return model_path, metrics

        except Exception as exc:
            logger.error("Model training failed: %s", exc, exc_info=True)
            return None, {}

    async def _validate_model(self, model_path: Path, metrics: dict[str, Any]) -> bool:
        """Validate classification evidence before admitting a challenger to shadow."""
        min_accuracy = float(os.getenv("ML_MIN_OOS_ACCURACY", "0.55"))
        accuracy = float(metrics.get("oos_accuracy", 0) or 0)
        majority = float(metrics.get("oos_majority_baseline_accuracy", 1) or 1)
        auc = float(metrics.get("oos_auc", 0) or 0)
        auc_ci_low = metrics.get("oos_auc_ci_low")

        if accuracy < min_accuracy:
            logger.warning(
                "Model validation failed: accuracy %.4f < threshold %.4f",
                accuracy,
                min_accuracy,
            )
            return False
        if accuracy <= majority:
            logger.warning(
                "Model validation failed: accuracy %.4f does not beat OOS majority baseline %.4f",
                accuracy,
                majority,
            )
            return False
        if auc <= 0.5:
            logger.warning("Model validation failed: OOS AUC %.4f does not beat chance", auc)
            return False
        if not isinstance(auc_ci_low, int | float) or not np.isfinite(float(auc_ci_low)) or float(auc_ci_low) <= 0.5:
            logger.warning(
                "Model validation failed: OOS AUC lower confidence bound is not above chance: %r",
                auc_ci_low,
            )
            return False
        if not model_path.exists():
            logger.error("Model file not found: %s", model_path)
            return False

        logger.info(
            "Continuous-learning candidate passed classification admission only; "
            "live promotion remains blocked until ModelRegistry trade-evidence gates pass."
        )
        return True

    async def _register_model(self, model_path: Path, metrics: dict[str, Any]) -> str:
        """Register the new model in the model registry."""
        if self._model_registry and hasattr(self._model_registry, "register"):
            version = self._model_registry.register(
                name=f"continuous_learning_{int(time.time())}",
                file_path=model_path,
                oos_accuracy=metrics.get("oos_accuracy", 0),
                oos_auc=metrics.get("oos_auc", 0),
                oos_p_value=metrics.get("oos_p_value", 1.0),
                sharpe_gate_passed=False,
                n_trades=None,
                feature_count=int(metrics.get("feature_count", 0)),
                symbol=str(metrics.get("symbol") or "XAU_USD"),
                timeframe_s=int(metrics.get("timeframe_s", _CONTINUOUS_TIMEFRAME_S)),
                target_horizon_bars=int(metrics.get("target_horizon_bars", 1)),
                data_end=metrics.get("data_end") if isinstance(metrics.get("data_end"), str) else None,
                oos_majority_baseline_accuracy=metrics.get("oos_majority_baseline_accuracy"),
                oos_auc_ci_low=metrics.get("oos_auc_ci_low"),
                oos_balanced_accuracy=metrics.get("oos_balanced_accuracy"),
                oos_base_rate=metrics.get("oos_base_rate"),
                notes=(
                    "Continuous-learning shadow candidate. Classification evidence only; "
                    "live promotion requires separate artifact-bound trade evidence."
                ),
                sharpe=None,
            )
            return version.get("name", str(model_path))

        return str(model_path)


# ── Shadow Deployment ─────────────────────────────────────────────────────────


class ShadowDeployment:
    """Run challengers beside the champion without affecting trading decisions."""

    def __init__(self) -> None:
        self._shadows: dict[str, ShadowResult] = {}
        self._shadow_models: dict[str, Any] = {}
        self._shadow_context: dict[str, dict[str, Any]] = {}

    def deploy_shadow(
        self,
        version_id: str,
        model: Any,
        *,
        symbol: str | None = None,
        timeframe_s: int | None = None,
        target_horizon_bars: int = 1,
    ) -> None:
        """Deploy an isolated challenger with optional scoring provenance."""
        self._shadow_models[version_id] = model
        self._shadows[version_id] = ShadowResult(model_version=version_id)
        self._shadow_context[version_id] = {
            "symbol": symbol,
            "timeframe_s": timeframe_s,
            "target_horizon_bars": int(target_horizon_bars),
        }
        logger.info("Shadow model deployed: %s", version_id)

    def remove_shadow(self, version_id: str) -> None:
        """Remove a shadow model and all of its local comparison state."""
        self._shadow_models.pop(version_id, None)
        self._shadows.pop(version_id, None)
        self._shadow_context.pop(version_id, None)

    async def run_shadow_prediction(
        self,
        features: dict[str, float] | np.ndarray,
        champion_prediction: float,
        actual_outcome: float | None = None,
        *,
        symbol: str | None = None,
        timeframe_s: int | None = None,
        target_horizon_bars: int | None = None,
    ) -> dict[str, float]:
        """Score only challengers matching the champion's serving contract."""
        predictions: dict[str, float] = {}

        for version_id, model in self._shadow_models.items():
            try:
                context = self._shadow_context.get(version_id, {})
                expected_symbol = context.get("symbol")
                expected_timeframe = context.get("timeframe_s")
                expected_horizon = int(context.get("target_horizon_bars") or 1)
                if expected_horizon <= 0:
                    continue
                if target_horizon_bars is not None and expected_horizon != target_horizon_bars:
                    continue
                if expected_symbol is not None and symbol != expected_symbol:
                    continue
                if expected_timeframe is not None and timeframe_s != expected_timeframe:
                    continue

                model_input: Any
                if isinstance(features, dict):
                    expected = list(getattr(model, "feature_names_in_", []))
                    if expected:
                        missing = [name for name in expected if name not in features]
                        if missing:
                            logger.debug(
                                "Shadow prediction skipped for %s: %d required live features missing (e.g. %s)",
                                version_id,
                                len(missing),
                                missing[:5],
                            )
                            continue
                        model_input = pd.DataFrame(
                            [{name: features[name] for name in expected}],
                            columns=expected,
                        )
                    else:
                        model_input = np.asarray(list(features.values()), dtype=float).reshape(1, -1)
                else:
                    model_input = np.asarray(features, dtype=float).reshape(1, -1)

                if hasattr(model, "predict_proba"):
                    raw = model.predict_proba(model_input)
                    pred = raw[0][1] if getattr(raw, "ndim", 1) == 2 and raw.shape[1] > 1 else raw[0]
                elif hasattr(model, "predict"):
                    pred = model.predict(model_input)[0]
                else:
                    continue

                pred_value = float(pred)
                if not np.isfinite(pred_value):
                    continue
                predictions[version_id] = pred_value

                if actual_outcome is not None:
                    self.record_outcome(
                        version_id,
                        shadow_prediction=pred_value,
                        champion_prediction=float(champion_prediction),
                        actual_outcome=float(actual_outcome),
                        market_return=float(actual_outcome),
                    )

                if _PROM_OK:
                    _shadow_predictions.inc()

            except Exception as exc:
                logger.debug("Shadow prediction failed for %s: %s", version_id, exc)

        return predictions

    def record_outcome(
        self,
        version_id: str,
        *,
        shadow_prediction: float,
        champion_prediction: float,
        actual_outcome: float,
        market_return: float,
    ) -> None:
        """Record one realized, paired next-bar comparison."""
        result = self._shadows.get(version_id)
        if result is None:
            return

        actual_direction = 1 if actual_outcome > 0 else 0
        shadow_direction = 1 if shadow_prediction > 0.5 else 0
        champion_direction = 1 if champion_prediction > 0.5 else 0

        shadow_correct = shadow_direction == actual_direction
        champion_correct = champion_direction == actual_direction

        result.predictions += 1
        result.correct_predictions += int(shadow_correct)
        result.champion_correct_predictions += int(champion_correct)

        if shadow_correct and not champion_correct:
            result.challenger_only_wins += 1
        elif champion_correct and not shadow_correct:
            result.champion_only_wins += 1
        else:
            result.ties += 1

        # One-unit directional return is only a shadow pre-screen. It is not
        # executable/broker P&L and never satisfies the final promotion ledger.
        shadow_sign = 1.0 if shadow_direction == 1 else -1.0
        champion_sign = 1.0 if champion_direction == 1 else -1.0
        result.total_pnl += shadow_sign * market_return
        result.champion_pnl += champion_sign * market_return

    def record_pnl(self, version_id: str, shadow_pnl: float, champion_pnl: float) -> None:
        """Compatibility hook for explicitly simulated shadow returns."""
        if version_id in self._shadows:
            self._shadows[version_id].total_pnl += shadow_pnl
            self._shadows[version_id].champion_pnl += champion_pnl

    def get_shadow_results(self) -> dict[str, ShadowResult]:
        """Return a copy of all shadow result slots."""
        return dict(self._shadows)

    def evaluate_for_promotion(self, version_id: str) -> bool:
        """Pre-screen resolved paired evidence before registry promotion gates."""
        result = self._shadows.get(version_id)
        if not result:
            return False
        if result.predictions < _SHADOW_MIN_PREDICTIONS:
            return False
        if result.accuracy < 0.55:
            return False
        if result.accuracy_improvement < _CHAMPION_MIN_IMPROVEMENT:
            return False
        if result.pnl_improvement < _CHAMPION_MIN_IMPROVEMENT:
            return False

        if _PROM_OK:
            _shadow_accuracy.set(result.accuracy)
        return True


# ── Champion/Challenger Promotion ─────────────────────────────────────────────


def _promotion_approval_problem(run: Any, version_id: str) -> str | None:
    """Why ``run`` does not authorise promoting ``version_id`` (None when it does)."""
    if run is None:
        return "no approved experiment-tracker run was supplied"
    if getattr(run, "finished_at", None) is None:
        return "the challenger's run is not finished"
    params = getattr(run, "hyperparameters", {}) or {}
    if str(params.get("version_id", "")) != str(version_id):
        return f"the run records version {params.get('version_id')!r}, not {version_id!r}"
    from ml.experiment_tracker import approver_problem

    author = str(getattr(run, "author", "") or "")
    if not any(approver_problem(a, author) is None for a in getattr(run, "approvals", ()) or ()):
        return "the run has no approval from a human other than its author"
    return None


class ChampionChallenger:
    """
    Manages the promotion of challenger models to champion (production).

    Uses statistical testing to ensure the challenger genuinely outperforms
    the champion before promotion.
    """

    def __init__(self, model_registry: Any = None, event_bus: Any = None) -> None:
        self._model_registry = model_registry
        self._event_bus = event_bus
        self._promotion_history: list[dict[str, Any]] = []

    async def promote_if_ready(
        self,
        shadow_deployment: ShadowDeployment,
        version_id: str,
        *,
        approved_run: Any = None,
    ) -> bool:
        """
        Promote a challenger model if it passes all gates.

        Gates:
        1. Minimum prediction count
        2. Accuracy improvement > threshold
        3. P&L improvement > threshold
        4. Statistical significance (binomial test)
        """
        # M-04 / directive 16: a second person must have approved this exact
        # challenger's training run (ml.experiment_tracker.ExperimentStore.approve,
        # which refuses the run's author). The statistical gates below still run.
        problem = _promotion_approval_problem(approved_run, version_id)
        if problem:
            logger.warning("Model promotion refused for %s: %s", version_id, problem)
            return False
        if not shadow_deployment.evaluate_for_promotion(version_id):
            return False

        result = shadow_deployment.get_shadow_results().get(version_id)
        if not result:
            return False

        # Statistical significance test
        is_significant = self._test_significance(result)
        if not is_significant:
            logger.info(
                "Challenger %s not statistically significant yet (n=%d, acc=%.4f)",
                version_id,
                result.predictions,
                result.accuracy,
            )
            return False

        # A local-only "promotion" is not a production promotion. Fail closed
        # unless the authoritative registry gate is present.
        if not self._model_registry or not hasattr(self._model_registry, "promote"):
            logger.error("Model promotion refused for %s: ModelRegistry gate unavailable", version_id)
            return False
        lease = _MLMutationLease(self._event_bus)
        try:
            acquired = await lease.acquire()
        except ContinuousLearningCoordinationError as exc:
            logger.error("Model promotion refused for %s: %s", version_id, exc)
            return False
        if not acquired:
            logger.info("Model promotion deferred for %s: ML mutation lease is busy", version_id)
            return False
        try:
            await lease.ensure_owned()
            self._model_registry.promote(version_id)
            logger.info("Model promoted to production: %s", version_id)
        except Exception as exc:
            logger.error("Model promotion failed: %s", exc)
            return False
        finally:
            await lease.release()

        # Record promotion
        self._promotion_history.append(
            {
                "version_id": version_id,
                "promoted_at": datetime.now(UTC).isoformat(),
                "accuracy": result.accuracy,
                "champion_accuracy": result.champion_accuracy,
                "accuracy_improvement": result.accuracy_improvement,
                "pnl_improvement": result.pnl_improvement,
                "predictions": result.predictions,
            }
        )

        # Update shadow state
        result.state = ShadowState.PROMOTED
        shadow_deployment.remove_shadow(version_id)

        if _PROM_OK:
            _model_promotions.inc()

        return True

    def _test_significance(self, result: ShadowResult) -> bool:
        """Test paired challenger-vs-champion wins on the same resolved bars."""
        discordant = result.challenger_only_wins + result.champion_only_wins
        if discordant <= 0:
            return False
        try:
            from scipy import stats

            p_value = stats.binomtest(
                result.challenger_only_wins,
                discordant,
                0.5,
                alternative="greater",
            ).pvalue
            return bool(p_value < (1 - _SHADOW_CONFIDENCE_LEVEL))
        except Exception as exc:
            # Missing/broken significance tooling is absent evidence, not a pass.
            logger.warning("Shadow significance check unavailable: %s", exc)
            return False

    @property
    def promotion_history(self) -> list[dict[str, Any]]:
        return self._promotion_history


# ── Main Pipeline ─────────────────────────────────────────────────────────────


class ContinuousLearningPipeline:
    """
    Orchestrates the full continuous learning lifecycle.

    Combines drift detection, retraining, and shadow evaluation. Production
    model activation remains a separate, explicitly authorized operation.
    """

    def __init__(self) -> None:
        self._drift_detector = DriftDetector()
        self._retraining = RetrainingOrchestrator()
        self._shadow = ShadowDeployment()
        self._champion_challenger: ChampionChallenger | None = None
        self._model_registry: Any = None
        self._data_store: Any = None
        self._event_bus: Any = None
        self._evidence_lease: _MLEvidenceLease | None = None
        self._evidence_leadership_error: str | None = None
        self._running = False
        self._monitor_task: asyncio.Task | None = None
        self._prediction_task: asyncio.Task | None = None
        self._drift_history: list[DriftReport] = []
        self._trade_outcomes: list[dict[str, Any]] = []
        self._pending_predictions: dict[str, PendingShadowObservation] = {}
        self._resolved_prediction_ids: dict[str, None] = {}
        # Statistical samples are market bars, not API calls. These indexes
        # prevent repeated inference on the same symbol/timeframe/bar from
        # manufacturing independent shadow observations under fresh decision IDs.
        self._pending_bar_keys: dict[tuple[str, int, datetime], str] = {}
        self._closed_bar_keys: dict[tuple[str, int, datetime], None] = {}
        # Drift statistics use market bars as samples too. Repeated API calls
        # for the same completed bar must not inflate the PSI window.
        self._drift_bar_keys: dict[tuple[str, int, datetime], None] = {}
        # The monitor loop and prediction subscriber can both try to resolve
        # outcomes. Serialize that mutation inside a process so a bar is
        # credited at most once.
        self._outcome_resolution_lock = asyncio.Lock()
        self._lifecycle_lock = asyncio.Lock()

    async def start(
        self,
        model_registry: Any = None,
        data_store: Any = None,
        event_bus: Any = None,
    ) -> None:
        """Start the continuous learning pipeline without duplicating background loops."""
        async with self._lifecycle_lock:
            await self._start_locked(model_registry, data_store, event_bus)

    async def _start_locked(
        self,
        model_registry: Any = None,
        data_store: Any = None,
        event_bus: Any = None,
    ) -> None:
        if model_registry is not None:
            self._model_registry = model_registry
        if data_store is not None:
            self._data_store = data_store
        if event_bus is not None:
            self._event_bus = event_bus
        self._retraining._event_bus = self._event_bus
        self._champion_challenger = ChampionChallenger(
            self._model_registry,
            self._event_bus,
        )

        if not self._running or self._monitor_task is None or self._monitor_task.done():
            if (
                self._monitor_task is not None
                and self._monitor_task.done()
                and not self._monitor_task.cancelled()
                and self._monitor_task.exception() is not None
            ):
                logger.error("Continuous-learning monitor exited: %s", self._monitor_task.exception())
            self._running = True
            await self._initialize_reference_distributions()
            self._monitor_task = asyncio.create_task(
                self._monitoring_loop(),
                name="continuous_learning_monitor",
            )

        # Redis-aware subscription. subscribe_local() only receives the degraded
        # in-process path; run_subscriber() consumes Redis when healthy and
        # transparently falls back locally when it is not.
        if (
            self._event_bus is not None
            and hasattr(self._event_bus, "run_subscriber")
            and (self._prediction_task is None or self._prediction_task.done())
        ):
            self._prediction_task = asyncio.create_task(
                self._event_bus.run_subscriber("ml:prediction", self._on_prediction),
                name="continuous_learning_predictions",
            )

        logger.info("ContinuousLearningPipeline started")

    async def stop(self) -> None:
        """Stop the pipeline."""
        async with self._lifecycle_lock:
            await self._stop_locked()

    async def _stop_locked(self) -> None:
        self._running = False
        tasks = [task for task in (self._monitor_task, self._prediction_task) if task is not None]
        for task in tasks:
            task.cancel()
        if tasks:
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for result in results:
                if isinstance(result, BaseException) and not isinstance(result, asyncio.CancelledError):
                    logger.error("Continuous-learning background task stopped with error: %s", result)
        self._monitor_task = None
        self._prediction_task = None
        if self._evidence_lease is not None:
            await self._evidence_lease.release()
        logger.info("ContinuousLearningPipeline stopped")

    async def _ensure_evidence_leadership(self) -> bool:
        """Elect exactly one worker to mutate drift/shadow evidence in distributed mode.

        Redis pub/sub broadcasts each prediction to every worker subscriber. Process-local
        deduplication therefore cannot prevent the same market bar being counted once per
        worker. A renewable deployment-wide lease makes evidence accumulation single-writer.
        Missing shared coordination fails closed: the worker records no drift or shadow sample.
        """
        if not _distributed_coordination_required():
            self._evidence_leadership_error = None
            return True
        if self._evidence_lease is None:
            self._evidence_lease = _MLEvidenceLease(self._event_bus)
        try:
            owned = await self._evidence_lease.acquire()
        except ContinuousLearningCoordinationError as exc:
            message = str(exc)
            if message != self._evidence_leadership_error:
                logger.error("Continuous-learning evidence disabled: %s", message)
            self._evidence_leadership_error = message
            return False
        if owned:
            self._evidence_leadership_error = None
        return owned

    async def _on_prediction(self, message: dict) -> None:
        """Stage only real scored observations for drift and shadow evaluation."""
        if message.get("type") != "prediction" or message.get("scored") is not True:
            return
        model_version = str(message.get("model_version") or "").strip()
        if not model_version or model_version == "fallback":
            return
        if not await self._ensure_evidence_leadership():
            return

        features = message.get("features")
        if not isinstance(features, dict):
            return
        numeric: dict[str, float] = {}
        for feature_name, value in features.items():
            if isinstance(value, int | float) and not isinstance(value, bool) and np.isfinite(float(value)):
                numeric[str(feature_name)] = float(value)
        if not numeric:
            return

        if isinstance(message.get("timeframe_s"), bool):
            return
        try:
            decision_id = str(message["decision_id"]).strip()
            symbol = str(message["symbol"]).strip()
            timeframe_s = int(message["timeframe_s"])
            anchor_close = float(message["bar_close"])
            champion = float(message["probability"])
            bar_ts = pd.Timestamp(message["bar_timestamp"])
            bar_ts = bar_ts.tz_localize("UTC") if bar_ts.tzinfo is None else bar_ts.tz_convert("UTC")
        except (KeyError, TypeError, ValueError, OverflowError):
            return

        if (
            not decision_id
            or not symbol
            or timeframe_s <= 0
            or not np.isfinite(anchor_close)
            or anchor_close <= 0
            or not np.isfinite(champion)
            or champion < 0.0
            or champion > 1.0
            or pd.isna(bar_ts)
        ):
            return
        if decision_id in self._pending_predictions or decision_id in self._resolved_prediction_ids:
            return

        bar_dt = bar_ts.to_pydatetime()
        bar_key = (symbol, timeframe_s, bar_dt)

        if bar_key not in self._drift_bar_keys:
            for feature_name, value in numeric.items():
                self._drift_detector.add_observation(feature_name, value)
            self._drift_bar_keys[bar_key] = None
            while len(self._drift_bar_keys) > 10000:
                self._drift_bar_keys.pop(next(iter(self._drift_bar_keys)))

            # The same evidence-leader + same-bar gate that protects feature PSI
            # also protects model-output drift. Persist the report to Redis so an
            # admin request handled by another API worker sees the same evidence.
            try:
                from ml.drift_detector import record_deployment_prediction

                await record_deployment_prediction(
                    model_version,
                    champion,
                    redis_client=getattr(self._event_bus, "_redis", None),
                )
            except Exception as exc:
                logger.warning("Prediction-drift observation could not be recorded: %s", exc)

        target_raw = message.get("target_horizon_bars")
        if target_raw is None:
            local = os.getenv("APP_ENV", "development").strip().lower()
            if local in {"development", "dev", "test", "testing", "local"}:
                target_raw = 1
        if isinstance(target_raw, bool):
            return
        try:
            target_horizon_bars = int(target_raw)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return
        if target_horizon_bars <= 0:
            return

        # Resolve older observations before deciding whether this bar is new.
        # A delayed/repeated call for an already-resolved bar must not be able
        # to reopen that statistical sample with a fresh decision ID.
        await self._resolve_pending_outcomes()
        if bar_key in self._closed_bar_keys:
            return

        # Repeated scoring on the SAME unresolved market bar replaces the
        # pending view rather than increasing N. The newest real score wins,
        # but there can still be at most one eventual sample for this bar.
        previous_decision_id = self._pending_bar_keys.get(bar_key)
        if previous_decision_id is not None:
            self._pending_predictions.pop(previous_decision_id, None)

        if not self._shadow.get_shadow_results():
            return
        predictions = await self._shadow.run_shadow_prediction(
            numeric,
            champion_prediction=champion,
            symbol=symbol,
            timeframe_s=timeframe_s,
            target_horizon_bars=target_horizon_bars,
        )
        if not predictions:
            return

        self._pending_predictions[decision_id] = PendingShadowObservation(
            decision_id=decision_id,
            symbol=symbol,
            timeframe_s=timeframe_s,
            bar_timestamp=bar_dt,
            anchor_close=anchor_close,
            champion_prediction=champion,
            shadow_predictions=predictions,
            target_horizon_bars=target_horizon_bars,
        )
        self._pending_bar_keys[bar_key] = decision_id
        while len(self._pending_predictions) > 5000:
            dropped_id = next(iter(self._pending_predictions))
            dropped = self._pending_predictions.pop(dropped_id, None)
            if dropped is not None:
                dropped_key = (dropped.symbol, dropped.timeframe_s, dropped.bar_timestamp)
                self._pending_bar_keys.pop(dropped_key, None)
                self._closed_bar_keys[dropped_key] = None
            logger.warning(
                "Continuous learning expired unresolved shadow observation %s to keep the queue bounded",
                dropped_id,
            )

    async def _resolve_pending_outcomes(self) -> None:
        """Resolve pending labels once even when callbacks overlap."""
        async with self._outcome_resolution_lock:
            await self._resolve_pending_outcomes_locked()

    async def _resolve_pending_outcomes_locked(self) -> None:
        """Resolve exact target-horizon labels from real aggregated market data."""
        if not self._pending_predictions or self._data_store is None:
            return
        if not hasattr(self._data_store, "to_ohlcv_df"):
            return

        now = datetime.now(UTC)
        grouped: dict[tuple[str, int], list[PendingShadowObservation]] = {}
        for pending in self._pending_predictions.values():
            grouped.setdefault((pending.symbol, pending.timeframe_s), []).append(pending)

        resolved: list[str] = []
        expired: list[str] = []
        for (symbol, timeframe_s), observations in grouped.items():
            try:
                data = await self._data_store.to_ohlcv_df(
                    symbol,
                    timeframe_s=timeframe_s,
                    limit=512,
                )
                frame = RetrainingOrchestrator._as_ohlcv_frame(data)
            except Exception as exc:
                logger.debug(
                    "Shadow outcome lookup failed for %s/%ss: %s",
                    symbol,
                    timeframe_s,
                    exc,
                )
                continue

            if frame is None or frame.empty or not isinstance(frame.index, pd.DatetimeIndex):
                continue
            if frame.index.tz is None:
                frame = frame.copy()
                frame.index = frame.index.tz_localize("UTC")  # type: ignore[attr-defined]
            else:
                frame = frame.tz_convert("UTC")
            frame = frame[~frame.index.duplicated(keep="last")].sort_index()

            for pending in observations:
                anchor = pd.Timestamp(pending.bar_timestamp)
                anchor = anchor.tz_localize("UTC") if anchor.tzinfo is None else anchor.tz_convert("UTC")

                if anchor not in frame.index:
                    # Never substitute a different bar. If the exact anchor has
                    # aged out, expire it as unmeasured instead of inventing truth.
                    if now > pending.bar_timestamp + timedelta(seconds=timeframe_s * 512):
                        expired.append(pending.decision_id)
                    continue

                target_horizon = int(pending.target_horizon_bars)
                if target_horizon <= 0:
                    expired.append(pending.decision_id)
                    continue
                target_ts = anchor + pd.Timedelta(seconds=timeframe_s * target_horizon)
                target_complete_at = target_ts.to_pydatetime() + timedelta(seconds=timeframe_s)
                if now < target_complete_at:
                    continue
                if target_ts not in frame.index:
                    if now > pending.bar_timestamp + timedelta(seconds=timeframe_s * (512 + target_horizon)):
                        expired.append(pending.decision_id)
                    continue

                try:
                    target_close = float(frame.loc[target_ts, "close"])  # type: ignore[arg-type]
                except (TypeError, ValueError, KeyError):
                    continue
                if not np.isfinite(target_close) or target_close <= 0:
                    continue

                market_return = (target_close - pending.anchor_close) / pending.anchor_close
                if not np.isfinite(market_return):
                    continue

                for version_id, shadow_prediction in pending.shadow_predictions.items():
                    self._shadow.record_outcome(
                        version_id,
                        shadow_prediction=shadow_prediction,
                        champion_prediction=pending.champion_prediction,
                        actual_outcome=market_return,
                        market_return=market_return,
                    )
                resolved.append(pending.decision_id)

        for decision_id in resolved:
            pending = self._pending_predictions.pop(decision_id, None)  # type: ignore[arg-type]
            self._resolved_prediction_ids[decision_id] = None
            if pending is not None:
                bar_key = (pending.symbol, pending.timeframe_s, pending.bar_timestamp)
                self._pending_bar_keys.pop(bar_key, None)
                self._closed_bar_keys[bar_key] = None
        for decision_id in expired:
            pending = self._pending_predictions.pop(decision_id, None)  # type: ignore[arg-type]
            if pending is not None:
                bar_key = (pending.symbol, pending.timeframe_s, pending.bar_timestamp)
                self._pending_bar_keys.pop(bar_key, None)
                self._closed_bar_keys[bar_key] = None
            logger.warning(
                "Continuous learning discarded expired unmeasured shadow observation %s",
                decision_id,
            )

        while len(self._resolved_prediction_ids) > 10000:
            self._resolved_prediction_ids.pop(next(iter(self._resolved_prediction_ids)))
        while len(self._closed_bar_keys) > 10000:
            self._closed_bar_keys.pop(next(iter(self._closed_bar_keys)))

    async def record_trade_outcome(self, message: dict[str, Any]) -> None:
        """Retain real terminal trade evidence without inventing challenger P&L.

        A champion fill/close does not prove a shadow model would have taken the
        same trade, so this record is intentionally not credited to any shadow
        result. Promotion still requires its own artifact-bound trade ledger.
        """
        if message.get("type") not in ("fill", "closed"):
            return
        self._trade_outcomes.append(dict(message))
        if len(self._trade_outcomes) > 1000:
            self._trade_outcomes = self._trade_outcomes[-500:]

    async def _initialize_reference_distributions(self) -> None:
        """Build measured PSI references from the real durable market-data path.

        AsyncTickStore does not expose get_training_features(). The previous
        implementation therefore left every reference distribution empty in
        normal production startup, making feature drift permanently read as
        "no drift". Build the repository's canonical extended features from
        real XAUUSD bars instead. Missing history remains unmeasured; no
        synthetic distribution is created from summary statistics.
        """
        if self._data_store is None or not hasattr(self._data_store, "to_ohlcv_df"):
            logger.warning("Continuous-learning drift reference unavailable: durable OHLCV store is not configured")
            return

        try:
            raw = await self._data_store.to_ohlcv_df(
                "XAU_USD",
                timeframe_s=_CONTINUOUS_TIMEFRAME_S,
                limit=_DRIFT_REFERENCE_BARS,
            )
            frame = RetrainingOrchestrator._as_ohlcv_frame(raw)
            if frame is None or len(frame) < _DRIFT_REFERENCE_MIN_SAMPLES:
                logger.warning(
                    "Continuous-learning drift reference remains unmeasured: "
                    "only %d real %s bars are available (need at least %d)",
                    0 if frame is None else len(frame),
                    _CONTINUOUS_TIMEFRAME_LABEL,
                    _DRIFT_REFERENCE_MIN_SAMPLES,
                )
                return

            from ml.features_extended import build_extended_features

            features, _ = await asyncio.to_thread(
                build_extended_features,
                frame,
                macro_df=None,
                horizon=1,
                use_filtered_target=False,
                min_move_atr=0.0,
                drop_unlabelled=False,
            )
            if not isinstance(features, pd.DataFrame) or features.empty:
                logger.warning(
                    "Continuous-learning drift reference remains unmeasured: feature builder returned no rows"
                )
                return

            references: dict[str, np.ndarray] = {}
            # macro_df=None supplies compatibility zeros in the canonical
            # builder; those are not historical observations. Live snapshots
            # also cannot be reconstructed from this OHLCV-only data source.
            unavailable_macro_features = {
                "cot_large_spec_proxy",
                "cot_cb_buying_proxy",
                "cot_cb_buying_freq20",
                "cot_geopolitical",
                "cot_geo_score20",
            }
            for col_name in features.columns:
                if str(col_name).startswith(("im_", "macro_", "dl_")) or col_name in unavailable_macro_features:
                    continue
                values = pd.to_numeric(features[col_name], errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
                if len(values) < _DRIFT_REFERENCE_MIN_SAMPLES:
                    continue
                references[str(col_name)] = values.tail(_DRIFT_REFERENCE_BARS).to_numpy(dtype=float)

            if not references:
                logger.warning(
                    "Continuous-learning drift reference remains unmeasured: "
                    "no feature has enough finite historical samples"
                )
                return

            self._drift_detector._reference_distributions.clear()
            for col_name, values in references.items():  # type: ignore[assignment]
                self._drift_detector.set_reference(col_name, values)  # type: ignore[arg-type]
            logger.info(
                "Continuous-learning drift reference initialized: %d features from %d real %s bars",
                len(references),
                len(frame),
                _CONTINUOUS_TIMEFRAME_LABEL,
            )
        except Exception as exc:
            logger.warning(
                "Continuous-learning drift reference remains unmeasured: %s",
                exc,
            )

    async def _monitoring_loop(self) -> None:
        """Main monitoring loop — checks drift and triggers retraining."""
        while self._running:
            try:
                if not await self._ensure_evidence_leadership():
                    await asyncio.sleep(_ML_EVIDENCE_LEADER_RETRY_S)
                    continue

                # Startup can precede durable history availability. Retry real
                # references without inventing a baseline or replacing a ready one.
                if not self._drift_detector._reference_distributions:
                    await self._initialize_reference_distributions()

                # Check for drift
                drift_report = self._drift_detector.check_drift()
                self._drift_history.append(drift_report)

                # Keep history bounded
                if len(self._drift_history) > 1000:
                    self._drift_history = self._drift_history[-500:]

                if drift_report.is_drifted:
                    logger.warning(
                        "Drift detected: type=%s score=%.4f threshold=%.4f affected=%s",
                        drift_report.drift_type.value,
                        drift_report.score,
                        drift_report.threshold,
                        drift_report.affected_features,
                    )

                    # Trigger retraining
                    version_id = await self._retraining.trigger_retraining(
                        drift_report=drift_report,
                        model_registry=self._model_registry,
                        data_store=self._data_store,
                        event_bus=self._event_bus,
                    )

                    if version_id:
                        # Deploy in shadow mode
                        await self._deploy_shadow(version_id)

                # Resolve real next-bar labels before any promotion decision.
                await self._resolve_pending_outcomes()

                # Report shadow readiness; background monitoring never activates a model.
                await self._check_promotions()

            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("Monitoring loop error: %s", exc)

            await asyncio.sleep(_DRIFT_CHECK_INTERVAL_S)

    async def _deploy_shadow(self, version_id: str) -> None:
        """Deploy only a verified staging challenger with serving provenance."""
        try:
            if (
                not self._model_registry
                or not hasattr(self._model_registry, "load_model")
                or not hasattr(self._model_registry, "get_version")
            ):
                logger.error("Shadow deployment refused for %s: ModelRegistry unavailable", version_id)
                return

            entry = self._model_registry.get_version(version_id)
            if not isinstance(entry, dict) or entry.get("state") != "staging":
                logger.error("Shadow deployment refused for %s: version is not staging", version_id)
                return

            symbol = str(entry.get("symbol") or "").strip()
            timeframe_s = entry.get("timeframe_s")
            horizon = entry.get("target_horizon_bars")
            if (
                not symbol
                or isinstance(timeframe_s, bool)
                or not isinstance(timeframe_s, int)
                or timeframe_s <= 0
                or isinstance(horizon, bool)
                or not isinstance(horizon, int)
                or horizon <= 0
            ):
                logger.error(
                    "Shadow deployment refused for %s: symbol/timeframe/target-horizon provenance incomplete",
                    version_id,
                )
                return

            model = self._model_registry.load_model(version_id)
            # Shadow evidence must never be accumulated for a model whose
            # feature definitions are incompatible with the current scorer.
            # This is the same fail-closed contract enforced by live inference.
            from ml.feature_set import assert_feature_set_compatible

            assert_feature_set_compatible(model)
            self._shadow.deploy_shadow(
                version_id,
                model,
                symbol=symbol,
                timeframe_s=timeframe_s,
                target_horizon_bars=horizon,
            )
            logger.info("New model deployed in shadow mode: %s", version_id)
        except Exception as exc:
            logger.error("Shadow deployment failed for %s: %s", version_id, exc)

    async def _check_promotions(self) -> None:
        """Report promotion-ready shadows without mutating the production model.

        Only the explicit MLOps promotion endpoint may activate a model, and
        that endpoint requires a superadmin token with verified 2FA.
        """
        if not self._champion_challenger:
            return

        for version_id in list(self._shadow.get_shadow_results().keys()):
            if self._shadow.evaluate_for_promotion(version_id):
                logger.info(
                    "Shadow model %s is ready for explicit superadmin approval; not auto-promoting",
                    version_id,
                )

    # ── Public API ────────────────────────────────────────────────────────────

    def add_feature_observation(self, feature_name: str, value: float) -> None:
        """Add a feature observation for drift tracking."""
        self._drift_detector.add_observation(feature_name, value)

    async def run_shadow_predictions(
        self,
        features: dict[str, float] | np.ndarray,
        champion_prediction: float,
        actual_outcome: float | None = None,
    ) -> dict[str, float]:
        """Run shadow predictions and return results."""
        return await self._shadow.run_shadow_prediction(features, champion_prediction, actual_outcome)

    def health(self) -> dict[str, Any]:
        """Return pipeline health metrics."""
        return {
            "running": self._running,
            "retraining_state": self._retraining.state.value,
            "can_retrain": self._retraining.can_retrain,
            "retraining_last_failure_at": (
                self._retraining._last_failure_at.isoformat() if self._retraining._last_failure_at is not None else None
            ),
            "retraining_failure_cooldown_remaining_s": self._retraining.failure_cooldown_remaining_s,
            "retraining_target_horizon_bars": self._retraining._target_horizon_bars,
            "drift_history_count": len(self._drift_history),
            "latest_drift": self._drift_history[-1].to_dict() if self._drift_history else None,
            "drift_reference_ready": bool(self._drift_detector._reference_distributions),
            "drift_reference_feature_count": len(self._drift_detector._reference_distributions),
            "feature_drift_coverage": self._drift_detector.coverage(),
            "drift_observed_market_bars": len(self._drift_bar_keys),
            "shadow_models": {k: v.to_dict() for k, v in self._shadow.get_shadow_results().items()},
            "promotion_history": (self._champion_challenger.promotion_history if self._champion_challenger else []),
            "trade_outcome_count": len(self._trade_outcomes),
            "pending_shadow_outcomes": len(self._pending_predictions),
            "resolved_shadow_outcomes": len(self._resolved_prediction_ids),
            "prediction_stream_connected": self._prediction_task is not None and not self._prediction_task.done(),
            "data_store_configured": self._data_store is not None,
            "model_registry_configured": self._model_registry is not None,
            "distributed_coordination_required": _distributed_coordination_required(),
            "distributed_evidence_leader": (
                not _distributed_coordination_required()
                or (self._evidence_lease is not None and self._evidence_lease.owned)
            ),
            "distributed_evidence_leadership_error": self._evidence_leadership_error,
            "distributed_coordination_available": (
                not _distributed_coordination_required()
                or (
                    self._event_bus is not None
                    and not getattr(self._event_bus, "_degraded", False)
                    and getattr(self._event_bus, "_redis", None) is not None
                )
            ),
        }


# ── Module-level singleton ────────────────────────────────────────────────────

_pipeline: ContinuousLearningPipeline | None = None


def get_continuous_learning_pipeline() -> ContinuousLearningPipeline:
    """Return the module-level ContinuousLearningPipeline singleton."""
    global _pipeline
    if _pipeline is None:
        _pipeline = ContinuousLearningPipeline()
    return _pipeline
