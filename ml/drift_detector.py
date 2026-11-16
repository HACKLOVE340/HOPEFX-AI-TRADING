# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
ML Drift Detector — production-grade statistical drift monitoring.

Tracks feature and prediction drift for all deployed models using the
Kolmogorov-Smirnov two-sample test.  Drift events are stored in memory
and optionally persisted to Redis for dashboard display.

Usage
-----
    from ml.drift_detector import get_drift_detector

    detector = get_drift_detector()
    detector.record_prediction("advanced_oos", probability=0.72)
    report = detector.get_drift_report("advanced_oos")
    all_drift = detector.get_all_drift()   # called by superadmin endpoint
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from ml.model_paths import find_model_file, model_dir

logger = logging.getLogger(__name__)

UTC = timezone.utc

# Minimum samples before KS test is meaningful
_MIN_REFERENCE_SAMPLES = 100
_MIN_WINDOW_SAMPLES = 30
_DRIFT_P_THRESHOLD = 0.05
_WINDOW_SIZE = 200
_SHARED_REPORT_KEY = "hopefx:ml:prediction-drift:report"
_SHARED_REPORT_TTL_S = max(3600, int(os.getenv("ML_PREDICTION_DRIFT_REPORT_TTL_S", "604800")))
_REFERENCE_META_ALIASES = {
    # AdvancedModelPredictor reports this serving version while the measured
    # held-out probabilities live beside the exact advanced_oos artifact.
    "advanced_oos_v1": "advanced_oos_meta.json",
    "advanced_oos_v2": "advanced_oos_meta.json",
}

_MONITORED_MODELS = [
    "advanced_oos",
    "lstm_signal",
    "hybrid_ensemble",
    "rl_ppo",
    "xgb_macro",
    "rf_macro",
]


# Multi-symbol artifacts live in per-symbol subdirectories and are named
# `<symbol>_<model_type>`, e.g. `USD_JPY/xgb_meta.json` -> `USD_JPY_xgb`.
# They were committed to the repo but were invisible to monitoring, because
# `_MONITORED_MODELS` is a hardcoded list and reference resolution only looked
# at the top level of the model directory. A model that ships without a drift
# reference is a model nobody can tell has gone stale, so discovery is done
# from the directory rather than from a second list that can drift out of sync.
_MULTI_SYMBOL_META_GLOB = "*/*_meta.json"


def discover_symbol_models(model_dir_path: Path) -> list[str]:
    """Return ``<symbol>_<model>`` names for per-symbol artifacts on disk.

    Only directories that actually carry a metadata sidecar are reported, so a
    symbol directory containing something else is not silently announced as a
    deployed model. Ordering is stable to keep the report diffable.
    """
    if not model_dir_path.is_dir():
        return []
    discovered: list[str] = []
    for meta_path in sorted(model_dir_path.glob(_MULTI_SYMBOL_META_GLOB)):
        model_type = meta_path.name[: -len("_meta.json")]
        symbol = meta_path.parent.name
        if not symbol or not model_type:
            continue
        discovered.append(f"{symbol}_{model_type}")
    return discovered


class ModelDriftTracker:
    """
    Per-model drift tracker.

    Maintains:
    - A reference distribution (baseline prediction probabilities)
    - A sliding window of recent predictions
    - KS-test drift reports (computed on-demand or every N predictions)
    """

    def __init__(self, model_name: str, window_size: int = _WINDOW_SIZE) -> None:
        self.model_name = model_name
        self._window_size = window_size
        self._reference: np.ndarray | None = None
        self._window: deque[float] = deque(maxlen=window_size)
        self._drift_events: list[dict[str, Any]] = []
        self._last_check_ts: str | None = None
        self._update_count: int = 0
        self._lock = threading.Lock()

    def set_reference(self, data: list[float] | np.ndarray) -> None:
        """Set a measured baseline distribution of historical probabilities."""
        reference = np.asarray(data, dtype=float)
        if reference.ndim != 1 or reference.size == 0:
            raise ValueError("prediction-drift reference must be a non-empty 1-D array")
        if not np.all(np.isfinite(reference)) or np.any((reference < 0.0) | (reference > 1.0)):
            raise ValueError("prediction-drift reference must contain only finite probabilities in [0, 1]")
        with self._lock:
            self._reference = reference
        logger.info(
            "DriftTracker[%s]: measured reference set, n=%d mean=%.3f",
            self.model_name,
            len(reference),
            float(reference.mean()),
        )

    def record(self, probability: float) -> bool:
        """
        Record a new prediction. Returns True when drift was detected.
        """
        with self._lock:
            self._window.append(float(probability))
            self._update_count += 1

        # Check every 20 predictions when reference is set
        if self._update_count % 20 == 0:
            result = self._evaluate()
            if result is not None and result.get("drifted", False):
                return True
        return False

    def get_report(self) -> dict[str, Any]:
        """Return the current drift status for this model."""
        with self._lock:
            n_window = len(self._window)
            reference = self._reference
            n_ref = len(reference) if reference is not None else 0
            window_mean = float(np.mean(list(self._window))) if n_window > 0 else None
            ref_mean = float(np.mean(reference)) if reference is not None and n_ref > 0 else None

        report: dict[str, Any] = {
            "model": self.model_name,
            "n_reference": n_ref,
            "n_window": n_window,
            "window_mean": round(window_mean, 4) if window_mean is not None else None,
            "reference_mean": round(ref_mean, 4) if ref_mean is not None else None,
            "drift_events": len(self._drift_events),
            "last_drift_event": self._drift_events[-1] if self._drift_events else None,
            "status": "ok",
            "checked_at": self._last_check_ts,
        }

        # Run KS test if we have enough measured samples.
        if n_window >= _MIN_WINDOW_SAMPLES and n_ref >= _MIN_REFERENCE_SAMPLES:
            ks_result = self._evaluate()
            if ks_result:
                report.update(ks_result)
                if ks_result.get("drifted") is None:
                    report["status"] = "evaluation_unavailable"
                else:
                    report["status"] = "drift_detected" if ks_result["drifted"] else "stable"
        elif n_ref < _MIN_REFERENCE_SAMPLES:
            report["status"] = "reference_insufficient"
        elif n_window < _MIN_WINDOW_SAMPLES:
            report["status"] = "warming_up"

        return report

    def _evaluate(self) -> dict[str, Any] | None:
        if self._reference is None or len(self._reference) < _MIN_REFERENCE_SAMPLES:
            return None
        window_arr = np.array(list(self._window), dtype=float)
        if len(window_arr) < _MIN_WINDOW_SAMPLES:
            return None

        try:
            from scipy.stats import ks_2samp

            stat, p_value = ks_2samp(self._reference, window_arr)
        except Exception as exc:
            # Do not manufacture a p-value or relabel a heuristic as a KS test.
            # Missing/broken statistical tooling means this comparison is unmeasured.
            ts = datetime.now(UTC).isoformat()
            self._last_check_ts = ts
            logger.warning(
                "DriftDetector[%s]: KS evaluation unavailable: %s",
                self.model_name,
                exc,
            )
            return {
                "method": "ks_2samp",
                "ks_statistic": None,
                "p_value": None,
                "drifted": None,
                "checked_at": ts,
                "evaluation_error": "ks_unavailable",
            }

        # bool(), not a bare comparison: scipy returns numpy scalars, so
        # `p_value < threshold` is a numpy.bool_. That value is put straight
        # into the payload GET /api/ml/drift returns, and neither json.dumps
        # nor FastAPI's jsonable_encoder can serialise it -- so the endpoint
        # 500s from the moment the KS test actually runs, which is exactly
        # when it has something to say.
        stat_value = float(np.asarray(stat, dtype=float))
        p_value_scalar = float(np.asarray(p_value, dtype=float))
        drifted = bool(p_value_scalar < _DRIFT_P_THRESHOLD)
        ts = datetime.now(UTC).isoformat()
        self._last_check_ts = ts

        result = {
            "method": "ks_2samp",
            "ks_statistic": round(stat_value, 4),
            "p_value": round(p_value_scalar, 4),
            "drifted": drifted,
            "checked_at": ts,
        }

        if drifted:
            event = {**result, "model": self.model_name}
            self._drift_events.append(event)
            self._drift_events = self._drift_events[-100:]  # cap at 100
            logger.warning(
                "DriftDetector[%s]: drift detected p=%.4f stat=%.4f",
                self.model_name,
                p_value,
                stat,
            )

        return result


def _registry_serving_version() -> str | None:
    """The version the model registry serves, or None.

    Deliberately defensive: a drift roster must build even when the registry is
    absent, unreadable, or has nothing promoted. Returning None then is honest —
    there is no serving version to monitor — and the caller adds nothing.
    """
    try:
        from ml.model_registry import get_registry

        registry = get_registry()
        if registry is None:
            return None
        paper = registry.paper_serving() if callable(registry.paper_serving) else registry.paper_serving
        if isinstance(paper, dict):
            version = str(paper.get("version") or "").strip()
            if version:
                return version
        active = registry.active_version() if callable(registry.active_version) else registry.active_version
        return str(active).strip() if active else None
    except Exception:  # noqa: BLE001 - roster must not depend on registry health
        return None


class DriftDetectorService:
    """
    Multi-model drift monitoring service.

    Maintains one ModelDriftTracker per deployed model, auto-initialises
    reference distributions from OOS predictions stored in model meta files.
    """

    def __init__(self, saved_model_dir: Path | None = None) -> None:
        self._trackers: dict[str, ModelDriftTracker] = {}
        self._lock = threading.Lock()
        self._initialised = False
        self._last_observation_at: str | None = None
        self._last_observed_model: str | None = None
        # Tests/research can inject an isolated directory. Production uses the
        # canonical configured-first, packaged-fallback model path resolver.
        self._saved_model_dir = saved_model_dir

    def _ensure_initialised(self) -> None:
        if self._initialised:
            return
        with self._lock:
            if self._initialised:
                return
            root = self._saved_model_dir if self._saved_model_dir is not None else model_dir()
            models = list(_MONITORED_MODELS)
            for discovered in discover_symbol_models(root):
                if discovered not in models:
                    models.append(discovered)
            # The version the registry actually serves. It was missing from this
            # list entirely: `_MONITORED_MODELS` is a hardcoded roster of
            # artifacts, and the registry's serving version is a *version name*,
            # not a filename, so nothing discovered it. The consequence was that
            # a measured reference could exist for it and no tracker would ever
            # read it — the panel would report `warming_up` forever for the one
            # model whose drift matters most, and every other model would appear
            # to be the whole story.
            serving = _registry_serving_version()
            if serving and serving not in models:
                models.append(serving)
            for model in models:
                tracker = ModelDriftTracker(model)
                self._trackers[model] = tracker
                self._load_reference(model, tracker)
            self._initialised = True

    def _reference_meta_path(self, model: str) -> Path | None:
        """Resolve only a measured sidecar that is valid for this serving model."""
        filenames = [f"{model}_meta.json"]
        alias = _REFERENCE_META_ALIASES.get(model)
        if alias and alias not in filenames:
            filenames.append(alias)

        # `USD_JPY_xgb` -> `USD_JPY/xgb_meta.json`. Checked first because the
        # flat filename cannot exist for a per-symbol artifact.
        symbol_meta = self._symbol_meta_path(model)
        if symbol_meta is not None:
            return symbol_meta

        for filename in filenames:
            candidate: Path | None = None
            if self._saved_model_dir is not None:
                candidate = self._saved_model_dir / filename
                if candidate.exists():
                    return candidate
            else:
                candidate = find_model_file(filename)
                if candidate is not None:
                    return candidate
        return None

    def _symbol_meta_path(self, model: str) -> Path | None:
        """Resolve a per-symbol sidecar, or None when *model* is not one.

        Splits on the last underscore-run so a symbol like ``BTC_USD`` keeps its
        own underscore: ``BTC_USD_xgb`` -> (``BTC_USD``, ``xgb``).
        """
        symbol, _, model_type = model.rpartition("_")
        if not symbol or not model_type:
            return None
        filename = f"{model_type}_meta.json"
        root = self._saved_model_dir
        if root is not None:
            candidate = root / symbol / filename
            return candidate if candidate.exists() else None
        candidate = find_model_file(f"{symbol}/{filename}")
        return candidate

    def _load_reference(self, model: str, tracker: ModelDriftTracker) -> None:
        """Load measured OOS probabilities; absence remains explicitly unmeasured."""
        meta_path = self._reference_meta_path(model)
        if meta_path is None:
            logger.warning(
                "DriftDetector[%s]: no measured OOS probability reference is available",
                model,
            )
            return

        try:
            with open(meta_path, encoding="utf-8") as f:
                meta = json.load(f)
            probs = meta.get("oos_probabilities") or meta.get("val_probabilities") or []
            if len(probs) < _MIN_REFERENCE_SAMPLES:
                logger.warning(
                    "DriftDetector[%s]: probability reference has %d samples; need at least %d",
                    model,
                    len(probs),
                    _MIN_REFERENCE_SAMPLES,
                )
                return
            tracker.set_reference(probs)
        except Exception as exc:
            logger.warning("DriftDetector[%s]: measured reference could not be loaded: %s", model, exc)

    def record_prediction(self, model: str, probability: float) -> None:
        """Record one real live probability; invalid values are not evidence."""
        try:
            measured = float(probability)
        except (TypeError, ValueError):
            logger.warning("DriftDetector[%s]: ignored non-numeric probability %r", model, probability)
            return
        if not np.isfinite(measured) or not 0.0 <= measured <= 1.0:
            logger.warning("DriftDetector[%s]: ignored invalid probability %r", model, probability)
            return
        self._ensure_initialised()
        with self._lock:
            tracker = self._trackers.get(model)
            if tracker is None:
                tracker = ModelDriftTracker(model)
                self._trackers[model] = tracker
                self._load_reference(model, tracker)
        tracker.record(measured)
        self._last_observation_at = datetime.now(UTC).isoformat()
        self._last_observed_model = model

    def get_drift_report(self, model: str) -> dict[str, Any]:
        """Get drift report for a single model."""
        self._ensure_initialised()
        tracker = self._trackers.get(model)
        if tracker is None:
            return {"model": model, "status": "not_monitored"}
        return tracker.get_report()

    def get_all_drift(self) -> dict[str, Any]:
        """
        Return drift reports for all monitored models.

        Called by the superadmin /ml/drift endpoint.
        """
        self._ensure_initialised()
        reports = []
        drift_count = 0
        state_counts: dict[str, int] = {}

        with self._lock:
            tracker_items = list(self._trackers.items())

        for _model, tracker in tracker_items:
            report = tracker.get_report()
            reports.append(report)
            status = str(report.get("status") or "unmeasured")
            state_counts[status] = state_counts.get(status, 0) + 1
            if status == "drift_detected":
                drift_count += 1

        if drift_count:
            overall_status = "drift_detected"
        elif state_counts.get("evaluation_unavailable"):
            overall_status = "evaluation_unavailable"
        elif state_counts.get("reference_insufficient"):
            overall_status = "reference_insufficient"
        elif state_counts.get("warming_up"):
            overall_status = "warming_up"
        elif reports and state_counts.get("stable") == len(reports):
            overall_status = "stable"
        else:
            overall_status = "unmeasured"

        # Two different absences, which used to be reported as one.
        #
        # `models_measured` counts models that have a *verdict* — the KS test
        # ran and returned stable or drifted. A model can have a perfectly good
        # 700-sample reference and still have no verdict, because its live
        # window has not filled yet (`warming_up`). Reporting that as
        # "unmeasured" reads as "no reference exists", which is what the whole
        # reference work was supposed to fix, and it made the summary say 0 of
        # 6 measured directly above six non-zero `n_reference` values.
        #
        # `models_with_reference` is the count that answers "do we have real
        # data to compare against?".
        measured_count = state_counts.get("stable", 0) + state_counts.get("drift_detected", 0)
        with_reference = sum(1 for r in reports if int(r.get("n_reference") or 0) > 0)
        return {
            "drift_reports": reports,
            "total": len(reports),
            "models_drifted": drift_count,
            # Models with a verdict (stable or drifted).
            "models_measured": measured_count,
            "models_unmeasured": len(reports) - measured_count,
            # Models carrying a measured reference distribution, verdict or not.
            "models_with_reference": with_reference,
            "models_without_reference": len(reports) - with_reference,
            "status_counts": state_counts,
            "overall_status": overall_status,
            "last_observation_at": self._last_observation_at,
            "last_observed_model": self._last_observed_model,
            "last_checked": datetime.now(UTC).isoformat(),
        }

    def set_reference(self, model: str, data: list[float]) -> None:
        """Manually set the reference distribution for a model."""
        self._ensure_initialised()
        with self._lock:
            if model not in self._trackers:
                self._trackers[model] = ModelDriftTracker(model)
        self._trackers[model].set_reference(data)


async def persist_shared_drift_report(redis_client: Any, report: dict[str, Any]) -> dict[str, Any] | None:
    """Publish the evidence leader's report for every API worker to read."""
    if redis_client is None:
        return None
    payload = dict(report)
    payload.update(
        {
            "scope": "deployment_shared",
            "shared_state_available": True,
            "shared_at": datetime.now(UTC).isoformat(),
        }
    )
    try:
        await redis_client.set(
            _SHARED_REPORT_KEY,
            json.dumps(payload, separators=(",", ":")),
            ex=_SHARED_REPORT_TTL_S,
        )
    except Exception as exc:
        logger.warning("Prediction-drift shared report could not be persisted: %s", exc)
        return None
    return payload


async def record_deployment_prediction(
    model: str,
    probability: float,
    *,
    redis_client: Any = None,
) -> dict[str, Any]:
    """Record one deduplicated scored probability and publish its deployment report.

    The caller is responsible for deployment-wide sample deduplication. Production
    uses the continuous-learning evidence leader, which admits at most one sample
    per symbol/timeframe/market bar before calling this function.
    """
    detector = get_drift_detector()
    detector.record_prediction(model, probability)
    local = detector.get_all_drift()
    shared = await persist_shared_drift_report(redis_client, local)
    if shared is not None:
        return shared
    return {
        **local,
        "scope": "process_local",
        "shared_state_available": False,
    }


async def get_deployment_drift_report() -> dict[str, Any]:
    """Return the deployment-shared report, never pretending local state is global."""
    redis_client = None
    try:
        from cache.redis_client import get_redis

        redis_client = await get_redis()
        if redis_client is not None:
            raw = await redis_client.get(_SHARED_REPORT_KEY)
            if raw:
                decoded = json.loads(raw)
                if isinstance(decoded, dict):
                    return decoded
    except Exception as exc:
        logger.warning("Prediction-drift shared report could not be read: %s", exc)

    local = get_drift_detector().get_all_drift()
    payload = {
        **local,
        "scope": "process_local",
        "shared_state_available": False,
    }
    distributed_required = os.getenv("APP_ENV", "development").strip().lower() == "production"
    try:
        distributed_required = distributed_required or int(os.getenv("WEB_CONCURRENCY", "1")) > 1
    except ValueError:
        distributed_required = True
    if distributed_required:
        payload["local_overall_status"] = local["overall_status"]
        payload["overall_status"] = "shared_state_unavailable"
    return payload


# ── Singleton ─────────────────────────────────────────────────────────────────

_detector: DriftDetectorService | None = None
_detector_lock = threading.Lock()


def get_drift_detector() -> DriftDetectorService:
    global _detector
    if _detector is None:
        with _detector_lock:
            if _detector is None:
                _detector = DriftDetectorService()
    return _detector
