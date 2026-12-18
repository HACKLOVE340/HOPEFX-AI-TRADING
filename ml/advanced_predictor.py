# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
ml/advanced_predictor.py
========================
Dedicated inference class for advanced_oos.pkl.

Responsibilities
----------------
- Load advanced_oos.pkl (sklearn Pipeline: StandardScaler → CalibratedXGB)
- Apply the identical 176-feature pipeline used during training
- Return calibrated probability, confidence score, and abstain decision
- Online incremental update via SGD adapter (feature-space partial_fit)
- Thread-safe singleton access via get_predictor()

Abstain logic
-------------
The predictor abstains (returns direction="neutral") when:
  1. Probability is within the dead-band [abstain_low, abstain_high]
  2. Feature variance is too low (flat market / no data)
  3. Fewer than MIN_BARS bars are available
  4. Model is unavailable (graceful degradation)

Confidence score
----------------
  confidence = |prob - 0.5| * 2   →  0.0 (50/50) … 1.0 (certain)
  high_confidence = confidence >= HIGH_CONF_THRESHOLD (default 0.60)

Online update
-------------
After a confirmed fill closes with a known outcome (1=up, 0=down), call
  predictor.update(feature_row, label)
This updates an SGD meta-learner that blends with the base model probability.
The base model is never mutated — only the lightweight adapter is updated.

Usage
-----
    from ml.advanced_predictor import get_predictor

    pred = get_predictor()
    result = pred.predict(ohlcv_df, symbol="XAU_USD")
    # result = {
    #   "direction": "long" | "short" | "neutral",
    #   "probability": 0.72,
    #   "confidence": 0.44,
    #   "high_confidence": False,
    #   "abstain": False,
    #   "model_version": "advanced_oos_v1",
    #   "bars_used": 200,
    #   "last_close": 2341.5,
    #   "feature_count": 176,
    #   "latency_ms": 12.3,
    # }
"""

from __future__ import annotations

import json
import hashlib
import io
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

# ── Constants ─────────────────────────────────────────────────────────────────
from ml.model_paths import model_dir as _model_dir

_SAVED = _model_dir()
_MODEL_FILE = _SAVED / "advanced_oos.pkl"
_META_FILE = _SAVED / "advanced_oos_meta.json"
_SCALER_FILE = _SAVED / "feature_scaler.pkl"

MIN_BARS: int = int(os.getenv("PREDICTOR_MIN_BARS", "100"))
THRESHOLD_LONG: float = float(os.getenv("SIGNAL_THRESHOLD_LONG", "0.58"))
THRESHOLD_SHORT: float = float(os.getenv("SIGNAL_THRESHOLD_SHORT", "0.42"))
# Dead-band inside which we abstain even if direction is technically set
ABSTAIN_LOW: float = float(os.getenv("SIGNAL_ABSTAIN_LOW", "0.46"))
ABSTAIN_HIGH: float = float(os.getenv("SIGNAL_ABSTAIN_HIGH", "0.54"))
HIGH_CONF_THRESHOLD: float = float(os.getenv("SIGNAL_HIGH_CONF", "0.60"))
# Online learning gate: only update adapter when enabled
ONLINE_LEARNING_ENABLED: bool = os.getenv("FEATURE_ONLINE_LEARNING", "false").lower() == "true"
# SGD adapter blend weight (0 = base model only, 1 = adapter only)
ADAPTER_BLEND: float = float(os.getenv("PREDICTOR_ADAPTER_BLEND", "0.15"))


# ── SGD online adapter ────────────────────────────────────────────────────────


class _SGDAdapter:
    """
    Lightweight SGD logistic regression that adapts on confirmed trade outcomes.

    Trained on the same 176-feature space as the base model.
    Its probability is blended with the base model at weight ADAPTER_BLEND.
    Uses warm_start so each partial_fit call continues from the previous state.
    """

    def __init__(self, n_features: int) -> None:
        self._n = n_features
        self._clf = None
        self._n_updates: int = 0
        self._lock = threading.Lock()
        # Rolling win/loss counter for adaptive class weighting (last 100 outcomes)
        from collections import deque as _deque

        self._recent_labels: _deque[int] = _deque(maxlen=100)
        self._init_clf()

    def _init_clf(self) -> None:
        try:
            from sklearn.linear_model import SGDClassifier  # type: ignore[import-untyped]

            # class_weight="balanced" is incompatible with partial_fit;
            # use equal weights and rely on balanced training data instead.
            self._clf = SGDClassifier(
                loss="log_loss",
                penalty="l2",
                alpha=1e-4,
                max_iter=1,
                warm_start=True,
                random_state=42,
            )
            # SGDClassifier.partial_fit() requires all classes to be declared
            # on the first call. These zero-vector primers carry no signal —
            # they exist solely to register classes=[0, 1] before real data
            # arrives via update(). The model is not used for inference until
            # at least _MIN_SAMPLES real updates have been applied.
            _primer_X = np.zeros((2, self._n))
            _primer_y = np.array([0, 1])
            self._clf.partial_fit(_primer_X, _primer_y, classes=[0, 1])  # type: ignore[attr-defined]
            logger.debug("SGD adapter initialised with %d features", self._n)
        except Exception as exc:
            logger.warning("SGD adapter init failed: %s", exc)
            self._clf = None

    def update(self, X: np.ndarray, y: int) -> None:
        """Incremental update on a single confirmed outcome."""
        if not ONLINE_LEARNING_ENABLED or self._clf is None:
            return
        with self._lock:
            try:
                # Include this candidate label when calculating the weight,
                # but only retain it after partial_fit succeeds.
                candidate_labels = (*self._recent_labels, y)
                # Adaptive sample weight: upweight minority class to prevent
                # drift toward loss-prediction under imbalanced fill outcomes
                n_labels = len(candidate_labels)
                if n_labels >= 10:
                    n_pos = sum(candidate_labels)
                    n_neg = n_labels - n_pos
                    if y == 1 and n_pos > 0:
                        _sw = n_neg / n_pos  # upweight wins if they're rarer
                    elif y == 0 and n_neg > 0:
                        _sw = n_pos / n_neg  # upweight losses if they're rarer
                    else:
                        _sw = 1.0
                    _sw = max(0.1, min(_sw, 10.0))  # clamp to [0.1, 10]
                else:
                    _sw = 1.0
                self._clf.partial_fit(X.reshape(1, -1), [y], classes=[0, 1], sample_weight=[_sw])
                self._recent_labels.append(y)
                self._n_updates += 1
                logger.debug("SGD adapter updated (n=%d sw=%.2f)", self._n_updates, _sw)
            except Exception as exc:
                # A failed fit is not training evidence and is never retained
                # in the rolling class-weight window.
                logger.warning("SGD adapter update failed: %s", exc)

    def predict_proba(self, X: np.ndarray) -> float | None:
        """Return P(up) from adapter, or None if not ready."""
        if self._clf is None or self._n_updates < 10:
            return None
        with self._lock:
            try:
                proba = self._clf.predict_proba(X.reshape(1, -1))
                return float(proba[0][1])
            except Exception:  # nosec B110 — return None on prediction failure
                return None

    @property
    def n_updates(self) -> int:
        return self._n_updates


# ── Main predictor ────────────────────────────────────────────────────────────


class AdvancedPredictor:
    """
    Production inference wrapper for advanced_oos.pkl.

    Thread-safe. Lazy-loads the model on first predict() call.
    Maintains an SGD adapter for online incremental updates.
    """

    # Age comes from the registered training timestamp bound to the artifact's
    # SHA-256, never from its filesystem timestamp.
    _MAX_AGE_HOURS: float = float(os.getenv("PREDICTOR_MAX_AGE_HOURS", "168"))

    def __init__(
        self,
        model_path: Path | None = None,
        min_bars: int = MIN_BARS,
    ) -> None:
        self._model_path = model_path if model_path is not None else _MODEL_FILE
        self._min_bars = min_bars
        self._model: Any | None = None
        self._feature_names: list | None = None
        self._feature_means: dict[str, float] = {}
        self._n_features: int = 176
        self._adapter: _SGDAdapter | None = None
        self._meta: dict[str, Any] = {}
        self._lock = threading.Lock()
        self._predict_count: int = 0
        self._abstain_count: int = 0
        self._dl_failure_count: int = 0  # consecutive data layer injection failures
        self._last_feature_window: pd.DataFrame | None = None  # set by _build_features
        self._version: str = "advanced_oos_v1"
        # Integrity state: None = unchecked, True = passed, False = failed
        self._integrity_ok: bool | None = None
        self._integrity_msg: str = ""
        # Last provenance timestamp seen by the age gate (for alert deduplication).
        self._model_mtime: float | None = None
        self._loaded_sha256: str | None = None
        self._load_meta()

    # ── Integrity check ───────────────────────────────────────────────────────

    def _verify_integrity(self, artifact_bytes: bytes | None = None) -> bool:
        """
        Verify the model artifact's SHA-256 digest before loading.

        Strategy (in order):
          1. Ask ModelRegistry for the registered digest of the active version.
          2. Fall back to scanning registry.json directly if the registry
             singleton is unavailable.
          3. If no digest is recorded, refuse the artifact before deserialization.

        Sets ``self._integrity_ok`` and ``self._integrity_msg``.
        Returns True only when a recorded digest matches the artifact bytes.
        """
        if not self._model_path.exists():
            self._integrity_ok = False
            self._integrity_msg = f"Artifact missing: {self._model_path}"
            return False

        # ── Attempt registry lookup ───────────────────────────────────────────
        expected_digest: str | None = None
        source = "unknown"
        try:
            from ml.model_registry import get_registry

            reg = get_registry()
            # Check active version first
            active = reg.active_version()
            if active:
                artifact = Path(active["file"])
                if artifact.resolve() == self._model_path.resolve():
                    expected_digest = active.get("sha256", "")
                    source = f"registry[active={active['name']}]"
            # Fall back: scan all versions for a matching file path
            if not expected_digest:
                for entry in reg.list_versions().values():
                    if Path(entry["file"]).resolve() == self._model_path.resolve():
                        expected_digest = entry.get("sha256", "")
                        source = f"registry[{entry['name']}]"
                        break
        except Exception as exc:
            logger.debug("Integrity check: registry lookup failed (%s)", exc)

        # ── No digest on record — fail closed ────────────────────────────────
        if not expected_digest:
            self._integrity_ok = False
            self._integrity_msg = (
                f"No SHA-256 on record for {self._model_path.name}; "
                "refusing unregistered model. Register the model via ModelRegistry."
            )
            logger.error("AdvancedPredictor: %s", self._integrity_msg)
            return False

        # ── Compute actual digest ─────────────────────────────────────────────
        try:
            if artifact_bytes is None:
                from ml.model_registry import sha256_file as _sha256

                actual = _sha256(self._model_path)
            else:
                actual = hashlib.sha256(artifact_bytes).hexdigest()
        except Exception as exc:
            self._integrity_ok = False
            self._integrity_msg = f"SHA-256 computation failed: {exc}"
            logger.error("AdvancedPredictor: %s", self._integrity_msg)
            return False

        if actual != expected_digest:
            self._integrity_ok = False
            self._integrity_msg = (
                f"SHA-256 MISMATCH for {self._model_path.name} "
                f"(source={source}): "
                f"expected {expected_digest[:16]}… got {actual[:16]}…"
            )
            logger.critical("AdvancedPredictor: INTEGRITY FAILURE — %s", self._integrity_msg)
            # Fire Sentry alert if available
            try:
                import sentry_sdk

                sentry_sdk.capture_message(
                    f"Model integrity failure: {self._integrity_msg}",
                    level="fatal",
                )
            except Exception as _exc:
                logger.debug("Suppressed exception: %s", _exc)
            return False

        self._integrity_ok = True
        self._integrity_msg = f"Integrity OK ({source}): {self._model_path.name} sha256={actual[:16]}…"
        logger.info("AdvancedPredictor: %s", self._integrity_msg)
        return True

    # ── Meta ──────────────────────────────────────────────────────────────────

    def _load_meta(self) -> None:
        try:
            meta_file = self._model_path.parent / _META_FILE.name
            if meta_file.exists():
                with meta_file.open(encoding="utf-8") as f:
                    self._meta = json.load(f)
                logger.debug(
                    "Model meta loaded: OOS accuracy=%.4f, AUC=%.4f",
                    self._meta.get("oos_accuracy", 0),
                    self._meta.get("oos_auc", 0),
                )
        except Exception as exc:
            logger.debug("Meta load failed (non-fatal): %s", exc)

    # ── Staleness check ───────────────────────────────────────────────────────

    def _is_stale(self) -> bool:
        """
        Return True when the model's TRAINING age exceeds its limit — fail closed.

        Age comes from the timestamp the model registry binds to the artifact's
        sha256 (``ml.inference_engine._model_training_time``), the same
        measurement ``InferenceEngine`` gates on. This used to read the file's
        mtime: a clone, a copy or a restored backup rewrites that, so the
        177-day-old committed artifact read as fresh here while the inference
        engine blocked it — the MODEL-AGE-IS-MTIME defect, still live on the
        scorer the paper engine uses (prediction-component audit).

        Stale when the age exceeds ``MODEL_MAX_AGE_DAYS`` (the platform gate) or
        ``PREDICTOR_MAX_AGE_HOURS`` (this scorer's own, stricter limit), and
        when the age cannot be established at all. ``MODEL_MAX_AGE_DAYS=0``
        disables the platform limit exactly as it does for the inference engine.
        """
        from ml.inference_engine import _MODEL_MAX_AGE_DAYS, _model_training_time

        limits_h = [h for h in (_MODEL_MAX_AGE_DAYS * 24.0, float(self._MAX_AGE_HOURS)) if h > 0]
        if not limits_h:
            return False
        trained_at, why = _model_training_time(self._model_path)
        if trained_at is None:
            age_hours = float("inf")
            detail = why
        else:
            age_hours = (time.time() - trained_at) / 3600.0
            detail = f"{age_hours:.1f}h since training"
        limit_h = min(limits_h)
        if age_hours <= limit_h:
            self._model_mtime = trained_at
            return False

        # Only log/alert once per process for the same provenance
        if self._model_mtime != (trained_at or -1.0):
            self._model_mtime = trained_at or -1.0
            msg = (
                f"AdvancedPredictor: model artifact is STALE ({detail}, limit={limit_h:.0f}h). "
                f"Predictions blocked until model is retrained and redeployed."
            )
            logger.critical(msg)
            try:
                import sentry_sdk

                sentry_sdk.capture_message(msg, level="fatal")
            except Exception as _sentry_exc:  # nosec B110
                logger.debug("Sentry capture failed (non-fatal): %s", _sentry_exc)
        return True

    # ── Model loading ─────────────────────────────────────────────────────────

    def _load(self) -> bool:
        """
        Lazy-load model. Returns True on success.

        Runs a SHA-256 integrity check before deserialising the artifact.
        A recorded digest mismatch is treated as a hard failure — the model
        is not loaded and predict() returns neutral for every call.
        """
        if self._model is not None:
            return True
        with self._lock:
            if self._model is not None:
                return True

            # Load only the exact bytes verified here. A file replacement after
            # verification cannot swap the pickle that joblib deserializes.
            try:
                artifact_bytes = self._model_path.read_bytes()
            except OSError as exc:
                logger.error("AdvancedPredictor: artifact read failed: %s", exc)
                return False
            if not self._verify_integrity(artifact_bytes):
                logger.error(
                    "AdvancedPredictor: refusing to load — integrity check failed: %s",
                    self._integrity_msg,
                )
                return False

            try:
                import joblib  # type: ignore[import-untyped]

                payload = joblib.load(io.BytesIO(artifact_bytes))  # nosec B301 - digest verified above
                self._model = payload
                self._loaded_sha256 = hashlib.sha256(artifact_bytes).hexdigest()
                # Extract feature names from the pipeline
                if hasattr(payload, "feature_names_in_"):
                    self._feature_names = list(payload.feature_names_in_)
                    self._n_features = len(self._feature_names)
                elif hasattr(payload, "steps"):
                    for _, step in payload.steps:
                        if hasattr(step, "feature_names_in_"):
                            self._feature_names = list(step.feature_names_in_)
                            self._n_features = len(self._feature_names)
                            break
                # Extract per-feature training means from scaler in pipeline (if any)
                self._feature_means = {}
                if hasattr(payload, "steps"):
                    for _, step in payload.steps:
                        if hasattr(step, "mean_") and hasattr(step, "feature_names_in_"):
                            self._feature_means = dict(
                                zip(list(step.feature_names_in_), step.mean_.tolist(), strict=False)
                            )
                            break
                self._adapter = _SGDAdapter(self._n_features)
                logger.info(
                    "AdvancedPredictor loaded: %s  features=%d  OOS_acc=%.4f",
                    self._model_path.name,
                    self._n_features,
                    self._meta.get("oos_accuracy", 0),
                )
                return True
            except Exception as exc:
                logger.error("AdvancedPredictor load failed: %s", exc)
                self._model = None
                return False

    @property
    def is_available(self) -> bool:
        return self._model_path.exists()

    @property
    def version(self) -> str:
        return self._version

    @property
    def artifact_digest(self) -> str:
        """SHA-256 of the artefact bytes that were deserialised, or "" if none.

        The prediction contract records this. It is deliberately the digest of
        the file, not of the version string: ``sha256("advanced_oos_v1")`` is
        the same constant for every artefact that ever carried that name, which
        is why it was useless as an integrity signal.
        """
        return self._loaded_sha256 or ""

    @property
    def meta(self) -> dict[str, Any]:
        return dict(self._meta)

    # ── Feature building ──────────────────────────────────────────────────────

    def _build_features(
        self,
        ohlcv: pd.DataFrame,
        macro_df: pd.DataFrame | None = None,
        symbol: str = "XAUUSD",
        as_of: pd.Timestamp | None = None,
        include_data_layer: bool = True,
    ) -> pd.DataFrame | None:
        """
        Build the feature row for the newest bar from a rolling OHLCV window.

        ``include_data_layer=False`` skips the data-layer injection. A13
        (owner decision 2026-10-24): the micro/tick/FRED groups are not causal
        (``data_layer/orchestrator.py``), so training paths pass False. Inference
        (``predict``) keeps the default, so live behaviour is unchanged.

        Uses the TRAINING builder, ``build_extended_features`` — this built
        ``build_advanced_features`` (the base 100) and the model's other 93
        features were zero-filled (prediction-component audit) — then appends
        the 26 data-layer features. ``as_of`` enforces causal filtering for
        backtesting — only data available at as_of is used.

        Returns the last row as a single-row DataFrame (a prediction is
        point-in-time), or None on failure. The whole window is kept on
        ``self._last_feature_window`` for ``predict``'s variance check, which
        used to read the single row — where every std is 0 — and so abstained
        as ``flat_market_low_variance`` on every call.
        """
        self._last_feature_window = None
        try:
            from ml import features_extended as _fe

            X, _ = _fe.build_extended_features(
                ohlcv,
                macro_df=macro_df,
                horizon=1,
                use_filtered_target=False,
                drop_unlabelled=False,  # A0 D1: keep the newest bar, whose label is unknowable
                compute_target=False,  # inference does not build future labels
                min_move_atr=0.0,
            )
            if X is None or X.empty:
                return None

            if include_data_layer:
                # Inject data layer features (microstructure, sentiment, macro calendar)
                try:
                    X = _fe.add_data_layer_features(X, as_of=as_of)
                    self._dl_failure_count = 0  # reset on success
                except Exception as exc:
                    self._dl_failure_count += 1
                    if self._dl_failure_count % 10 == 1:
                        logger.warning(
                            "AdvancedPredictor: data layer unavailable for %d predictions — "
                            "signal quality may be degraded: %s",
                            self._dl_failure_count,
                            exc,
                        )
                    else:
                        logger.debug(
                            "AdvancedPredictor: data layer injection failed (non-fatal): %s",
                            exc,
                        )

            self._last_feature_window = X
            return X.iloc[[-1]]
        except Exception as exc:
            logger.warning("Feature build failed for %s: %s", symbol, exc)
            return None

    def _align_features(self, X: pd.DataFrame) -> pd.DataFrame:
        """
        Align feature columns to the model's expected order.

        A missing column takes the training mean when the model's scaler
        recorded one. Without a recorded mean it stays NaN, and the caller
        refuses to score it: 0.0 is a reading, not "unknown" (2026-12-13).
        Extra columns are dropped.
        """
        if self._feature_names is None:
            return X
        missing = [c for c in self._feature_names if c not in X.columns]
        if missing:
            no_mean = [c for c in missing if c not in self._feature_means]
            logger.debug(
                "Filling %d missing features with the training mean; %d have none and stay NaN",
                len(missing) - len(no_mean),
                len(no_mean),
            )
            for col in missing:
                X[col] = self._feature_means.get(col, np.nan)
        return X[self._feature_names]

    @staticmethod
    def _unmeasured_columns(row: pd.DataFrame) -> list[str]:
        """Columns of a one-row frame whose value is NaN or infinite."""
        values = row.iloc[-1].to_numpy(dtype=float)
        return [str(c) for c, v in zip(row.columns, values, strict=False) if not np.isfinite(v)]

    # ── Core prediction ───────────────────────────────────────────────────────

    def predict(
        self,
        ohlcv: pd.DataFrame,
        macro_df: pd.DataFrame | None = None,
        symbol: str = "XAUUSD",
        mtf_df: pd.DataFrame | None = None,
        as_of: pd.Timestamp | None = None,
    ) -> dict[str, Any]:
        """
        Full inference pipeline. Returns a signal dict.

        Parameters
        ----------
        ohlcv    : H1 OHLCV DataFrame (at least MIN_BARS rows)
        macro_df : Aligned macro features (DXY, VIX, yields, SPX) — optional
        symbol   : Instrument symbol for logging/caching
        mtf_df   : MTF regime features (d_*/h_* columns) — optional

        Returns
        -------
        dict with keys:
          direction       : "long" | "short" | "neutral"
          probability     : float 0–1
          confidence      : float 0–1  (|prob-0.5|*2)
          high_confidence : bool
          abstain         : bool
          model_version   : str
          bars_used       : int
          last_close      : float
          feature_count   : int
          latency_ms      : float
          adapter_updates : int
        """
        t0 = time.perf_counter()
        self._predict_count += 1
        self._last_feature_window = None  # never judge this call on a previous window

        from ml.model_eligibility import active_model_eligibility

        eligibility = active_model_eligibility(symbol, expected_path=self._model_path)
        if not eligibility.allowed:
            logger.warning(
                "AdvancedPredictor: refusing %s for %s (%s): %s",
                eligibility.model,
                symbol,
                eligibility.code,
                eligibility.reason,
            )
            return self._neutral(
                ohlcv,
                reason=f"model_ineligible:{eligibility.code.lower()}",
                t0=t0,
            )

        # ── Staleness gate — block predictions from an aged artifact ─────────
        if self._is_stale():
            return self._neutral(ohlcv, reason="model_stale", t0=t0)

        # ── Unavailable / insufficient data ──────────────────────────────────
        if not self._load():
            return self._neutral(ohlcv, reason="model_unavailable", t0=t0)

        # ── Feature-set refusal (A0 fix #5), as on the InferenceEngine path ──
        # A model trained on feature definitions that have since changed is
        # refused before any column is built or zero-filled.
        try:
            from ml.feature_set import FeatureSetMismatchError, assert_feature_set_compatible

            assert_feature_set_compatible(self._model)
        except FeatureSetMismatchError as fs_exc:
            logger.error("AdvancedPredictor: REFUSING %s — %s", symbol, fs_exc)
            return self._neutral(ohlcv, reason="feature_set_mismatch", t0=t0)
        except Exception as fs_exc:
            # Fail closed on any other error in the check itself: an unverifiable
            # feature set is not scored either.
            logger.error("AdvancedPredictor: feature-set check failed for %s — %s", symbol, fs_exc)
            return self._neutral(ohlcv, reason="feature_set_check_error", t0=t0)

        if len(ohlcv) < self._min_bars:
            return self._neutral(
                ohlcv,
                reason=f"insufficient_bars_{len(ohlcv)}_need_{self._min_bars}",
                t0=t0,
            )

        # ── Build features ────────────────────────────────────────────────────
        X = self._build_features(ohlcv, macro_df=macro_df, symbol=symbol, as_of=as_of)
        if X is None or X.empty:
            return self._neutral(ohlcv, reason="feature_build_failed", t0=t0)

        # ── Append MTF regime features ────────────────────────────────────────
        if mtf_df is not None and not mtf_df.empty:
            try:
                # Trim to as_of so future regime data never propagates backward
                _mtf = mtf_df[mtf_df.index <= as_of] if as_of is not None else mtf_df
                # No fill: a regime column with no reading yet stays NaN and the
                # row is refused below, instead of being scored as 0.0.
                mtf_last = _mtf.reindex(X.index).ffill()
                mtf_cols = [c for c in mtf_last.columns if c not in X.columns]
                if mtf_cols:
                    # Only append MTF columns that the model was actually trained on;
                    # silently dropping unexpected MTF cols prevents dimension mismatches
                    if self._feature_names:
                        valid_mtf_cols = [c for c in mtf_cols if c in self._feature_names]
                        dropped = len(mtf_cols) - len(valid_mtf_cols)
                        if dropped > 0:
                            logger.debug("MTF: dropped %d cols not in model feature set", dropped)
                        mtf_cols = valid_mtf_cols
                    if mtf_cols:
                        X = pd.concat(
                            [X, mtf_last[mtf_cols]], axis=1
                        )  # healer: ignore — NaN is refused after _align_features
            except Exception as exc:
                logger.debug("MTF append failed (non-fatal): %s", exc)

        # ── Align to model feature space ──────────────────────────────────────
        X = self._align_features(X)
        X = X.replace([np.inf, -np.inf], np.nan)

        # ── Refuse an unmeasured feature (2026-12-13) ─────────────────────────
        # Every NaN used to become 0.0 here and the row was scored. 0.0 is a
        # reading (a z-score at the mean, an RSI at its floor), so a dead feed
        # produced a confident prediction instead of an abstention.
        unmeasured = self._unmeasured_columns(X.iloc[[-1]])
        if unmeasured:
            self._abstain_count += 1
            logger.warning(
                "AdvancedPredictor: refusing %s — %d feature(s) unmeasured on the scored row: %s",
                symbol,
                len(unmeasured),
                unmeasured[:10],
            )
            return self._neutral(ohlcv, reason=f"unmeasured_features:{len(unmeasured)}", t0=t0)

        # ── Per-feature variance check — across the WINDOW, not one row ──────
        # The model scores the newest row; data quality is judged on the last
        # 20 rows of the window it came from. A one-row frame has zero std in
        # every column, which made this check abstain on every call. Missing
        # cells on older rows are skipped, not zero-filled; a column with no
        # spread to measure counts as zero variance.
        window = getattr(self, "_last_feature_window", None)
        if window is not None and len(window) > 1:
            window = self._align_features(window.copy()).replace([np.inf, -np.inf], np.nan)
        else:
            window = X
        window = window.iloc[-min(len(window), 20) :]
        X = X.iloc[[-1]]
        feat_stds = np.nan_to_num(window.std(axis=0, ddof=0).to_numpy(dtype=float), nan=0.0)
        zero_var_mask = feat_stds < 1e-8
        zero_var_count = int(zero_var_mask.sum())
        if zero_var_count == X.shape[1]:
            # All features are flat — degenerate input
            self._abstain_count += 1
            return self._neutral(ohlcv, reason="flat_market_low_variance", t0=t0)
        if zero_var_count > X.shape[1] * 0.5:
            # More than half of features are zero-variance — likely missing macro/data layer
            zero_cols = X.columns[zero_var_mask].tolist()[:10]
            logger.warning(
                "AdvancedPredictor: %d/%d features have zero variance %s — signal quality degraded",
                zero_var_count,
                X.shape[1],
                zero_cols,
            )

        # ── Base model probability ────────────────────────────────────────────
        try:
            proba = self._model.predict_proba(X)  # type: ignore[union-attr]
            if proba.shape[1] > 1:
                # Resolve the "buy/positive" class index from model.classes_ when available
                classes = getattr(self._model, "classes_", None)
                pos_idx = list(classes).index(1) if classes is not None and 1 in classes else 1
                base_prob = float(proba[0][pos_idx])
            else:
                base_prob = float(proba[0][0])
            base_prob = float(np.clip(base_prob, 0.0, 1.0))
        except Exception as exc:
            logger.warning("Model predict_proba failed: %s", exc)
            return self._neutral(ohlcv, reason="predict_failed", t0=t0)

        # ── Blend with SGD adapter ────────────────────────────────────────────
        prob = base_prob
        if self._adapter is not None and ONLINE_LEARNING_ENABLED:
            adapter_prob = self._adapter.predict_proba(X.values[0])
            if adapter_prob is not None:
                adapter_prob = float(np.clip(adapter_prob, 0.0, 1.0))
                prob = (1.0 - ADAPTER_BLEND) * base_prob + ADAPTER_BLEND * adapter_prob

        # ── Confidence & abstain ──────────────────────────────────────────────
        confidence = abs(prob - 0.5) * 2.0  # 0.0 → 1.0
        high_confidence = confidence >= HIGH_CONF_THRESHOLD

        # Dead-band abstain: too close to 50/50
        abstain = ABSTAIN_LOW <= prob <= ABSTAIN_HIGH
        if abstain:
            self._abstain_count += 1

        # ── Direction ─────────────────────────────────────────────────────────
        if abstain:
            direction = "neutral"
        elif prob >= THRESHOLD_LONG:
            direction = "long"
        elif prob <= THRESHOLD_SHORT:
            direction = "short"
        else:
            direction = "neutral"
            abstain = True
            self._abstain_count += 1

        last_close = float(ohlcv.iloc[-1].get("close", ohlcv.iloc[-1].iloc[-1]))
        latency_ms = (time.perf_counter() - t0) * 1000.0

        return {
            "direction": direction,
            "probability": round(prob, 4),
            "base_probability": round(base_prob, 4),
            "confidence": round(confidence, 4),
            "high_confidence": high_confidence,
            "abstain": abstain,
            "model_version": self._version,
            "bars_used": len(ohlcv),
            "last_close": last_close,
            "feature_count": X.shape[1],
            "latency_ms": round(latency_ms, 2),
            "adapter_updates": self._adapter.n_updates if self._adapter else 0,
            "oos_accuracy": self._meta.get("oos_accuracy"),
            "oos_auc": self._meta.get("oos_auc"),
        }

    def _neutral(
        self,
        ohlcv: pd.DataFrame,
        reason: str = "unknown",
        t0: float = 0.0,
    ) -> dict[str, Any]:
        last_close = 0.0
        try:
            last_close = float(ohlcv.iloc[-1].get("close", ohlcv.iloc[-1].iloc[-1]))
        except Exception as _exc:
            logger.debug("Suppressed exception: %s", _exc)
        latency_ms = (time.perf_counter() - t0) * 1000.0
        return {
            "direction": "neutral",
            "probability": None,  # refused: absent, never 0.5
            "base_probability": None,
            "confidence": 0.0,
            "high_confidence": False,
            "abstain": True,
            "abstain_reason": reason,
            "model_version": self._version,
            "bars_used": len(ohlcv) if ohlcv is not None else 0,
            "last_close": last_close,
            "feature_count": 0,
            "latency_ms": round(latency_ms, 2),
            "adapter_updates": self._adapter.n_updates if self._adapter else 0,
        }

    # ── Online update ─────────────────────────────────────────────────────────

    def update(
        self,
        ohlcv: pd.DataFrame,
        label: int,
        macro_df: pd.DataFrame | None = None,
        symbol: str = "XAUUSD",
    ) -> bool:
        """
        Incremental update on a confirmed trade outcome.

        Parameters
        ----------
        ohlcv  : The OHLCV window that was used for the original prediction
        label  : 1 if the trade was profitable (price went up), 0 otherwise
        macro_df : Macro features at prediction time (optional)
        symbol : Instrument symbol

        Returns True if the adapter was updated successfully.
        """
        if not ONLINE_LEARNING_ENABLED:
            return False
        if not self._load():
            return False
        if len(ohlcv) < self._min_bars:
            return False

        # A13: training never sees the non-causal data-layer groups.
        X = self._build_features(ohlcv, macro_df=macro_df, symbol=symbol, include_data_layer=False)
        if X is None or X.empty:
            return False

        X = self._align_features(X)
        X = X.replace([np.inf, -np.inf], np.nan)
        if self._unmeasured_columns(X.iloc[[-1]]):
            # Never teach the adapter a zero that was not measured.
            return False

        if self._adapter is not None:
            self._adapter.update(X.values[-1], int(label))
            return True
        return False

    # ── Stats ─────────────────────────────────────────────────────────────────

    @property
    def stats(self) -> dict[str, Any]:
        return {
            "predict_count": self._predict_count,
            "abstain_count": self._abstain_count,
            "abstain_rate": (self._abstain_count / self._predict_count if self._predict_count > 0 else 0.0),
            "adapter_updates": self._adapter.n_updates if self._adapter else 0,
            "online_learning_enabled": ONLINE_LEARNING_ENABLED,
            "model_loaded": self._model is not None,
            "model_path": str(self._model_path),
            "n_features": self._n_features,
            "oos_accuracy": self._meta.get("oos_accuracy"),
            "oos_auc": self._meta.get("oos_auc"),
            "sharpe_gate": self._meta.get("sharpe_gate", {}),
            # Integrity check result (None = not yet checked)
            "integrity_ok": self._integrity_ok,
            "integrity_msg": self._integrity_msg,
            # Staleness
            "model_stale": self._is_stale(),
            "model_max_age_hours": self._MAX_AGE_HOURS,
            "model_mtime": self._model_mtime,
        }


# ── Module-level singleton ────────────────────────────────────────────────────
_predictor: AdvancedPredictor | None = None
_predictor_lock = threading.Lock()
_symbol_predictors: dict[str, tuple[tuple[str, str], AdvancedPredictor]] = {}
_MAX_SYMBOL_PREDICTORS = 32


def get_predictor(symbol: str | None = None) -> AdvancedPredictor:
    """Return the default predictor or the verified registry model for ``symbol``."""
    global _predictor
    if symbol is not None:
        normalized = str(symbol).strip().upper()
        try:
            from ml.model_registry import get_registry

            registry = get_registry()
            entry = registry.active_version_for_symbol(symbol)
            path = registry.active_path_for_symbol(symbol)
            if not entry or path is None:
                raise LookupError("symbol has no active registry model")
            identity = (str(entry.get("name") or ""), str(entry.get("sha256") or ""))
            if not identity[0] or not identity[1]:
                raise LookupError("symbol model identity is incomplete")
            key = "".join(ch for ch in normalized if ch.isalnum())
        except Exception as exc:
            token = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]
            logger.error("No verified model mapped to %s; refusing predictor fallback: %s", normalized, exc)
            predictor = AdvancedPredictor(model_path=_SAVED / ".unmapped-symbol" / f"{token}.pkl")
            predictor._version = f"unmapped-symbol:{token}"
            return predictor

        with _predictor_lock:
            cached = _symbol_predictors.get(key)
            if cached is None or cached[0] != identity or cached[1]._model_path.resolve() != Path(path).resolve():
                predictor = AdvancedPredictor(model_path=Path(path))
                predictor._version = identity[0]
                _symbol_predictors[key] = (identity, predictor)
                if len(_symbol_predictors) > _MAX_SYMBOL_PREDICTORS:
                    del _symbol_predictors[next(iter(_symbol_predictors))]
                return predictor
            return cached[1]

    if _predictor is None:
        with _predictor_lock:
            if _predictor is None:
                _predictor = AdvancedPredictor()
    return _predictor


# ── Hybrid Ensemble: XGBoost + LSTM + RL ─────────────────────────────────────


class HybridEnsemblePredictor:
    """
    Three-model ensemble: XGBoost (tabular) + LSTM (sequential) + RL agent.

    Blend weights are learned via a meta-learner (Ridge regression) trained
    on out-of-sample predictions from each component.  When a component is
    unavailable (e.g. torch not installed, RL model not trained), its weight
    is redistributed to the remaining components.

    Architecture
    ------------
    XGBoost  — calibrated probability from tabular features (176+)
    LSTM     — sequential probability from 60-bar feature sequences
    RL       — action confidence from a trained SB3 PPO/SAC agent
    Meta     — Ridge blender trained on component OOS predictions

    Thread-safe singleton via get_hybrid_predictor().
    """

    def __init__(
        self,
        xgb_weight: float = 0.50,
        lstm_weight: float = 0.30,
        rl_weight: float = 0.20,
        seq_len: int = 60,
        meta_blend: bool = True,
    ) -> None:
        self._xgb_weight = xgb_weight
        self._lstm_weight = lstm_weight
        self._rl_weight = rl_weight
        self._seq_len = seq_len
        self._meta_blend = meta_blend

        # Component availability flags
        self._has_xgb: bool = True
        self._has_lstm: bool = False
        self._has_rl: bool = False

        # Meta-blender (Ridge on component probabilities)
        self._meta: Any | None = None
        self._meta_scaler: Any | None = None
        self._meta_trained: bool = False

        self._lock = threading.Lock()
        self._predict_count: int = 0

        self._check_components()
        self._load_meta()

    def _load_meta(self) -> None:
        """Auto-load pre-trained Ridge meta-blender from saved_models/hybrid_meta.pkl."""
        meta_path = Path(__file__).parent / "saved_models" / "hybrid_meta.pkl"
        if not meta_path.exists():
            return
        try:
            import pickle

            with open(meta_path, "rb") as f:
                state = pickle.load(f)  # nosec B301 — path-confined local model file
            self._meta = state.get("meta")
            self._meta_scaler = state.get("scaler")
            if self._meta is not None:
                self._meta_trained = True
                logger.info("HybridEnsemble: loaded meta-blender from %s", meta_path)
        except Exception as exc:
            logger.warning("HybridEnsemble: failed to load meta-blender: %s", exc)

    def _check_components(self) -> None:
        """Probe which components are available without loading models."""
        try:
            import xgboost  # pylint: disable=unused-import  # noqa: F401

            self._has_xgb = True
        except ImportError:
            self._has_xgb = False
            logger.warning("HybridEnsemble: xgboost not available")

        try:
            import torch  # type: ignore[import-not-found]  # pylint: disable=unused-import    # noqa: F401

            self._has_lstm = True
        except ImportError:
            self._has_lstm = False
            logger.debug("HybridEnsemble: torch not available — LSTM disabled")

        try:
            import stable_baselines3  # type: ignore[import-not-found]  # pylint: disable=unused-import    # noqa: F401

            self._has_rl = True
        except ImportError:
            self._has_rl = False
            logger.debug("HybridEnsemble: stable_baselines3 not available — RL disabled")

    def _effective_weights(self) -> tuple:
        """Redistribute weights for unavailable components."""
        w_xgb = self._xgb_weight if self._has_xgb else 0.0
        w_lstm = self._lstm_weight if self._has_lstm else 0.0
        w_rl = self._rl_weight if self._has_rl else 0.0
        total = w_xgb + w_lstm + w_rl
        if total == 0.0:
            return 1.0, 0.0, 0.0
        return w_xgb / total, w_lstm / total, w_rl / total

    def _xgb_predict(self, X: Any) -> float | None:
        """XGBoost probability through the GATED AdvancedPredictor, or ``None``.

        ``None`` means the leg did not score (stale artifact, feature-set
        mismatch, missing model, bad input, failure). It used to return 0.5,
        which the meta-blender then read as a real input.

        Given an OHLCV DataFrame, the leg runs ``AdvancedPredictor.predict`` —
        the training features, the sha-bound staleness gate and the feature-set
        refusal. Given a pre-built feature array, it applies the same two gates
        before scoring it.
        """
        try:
            pred = get_predictor()
            if isinstance(X, pd.DataFrame) and {"open", "high", "low", "close"} <= set(X.columns):
                res = pred.predict(X)
                return None if res.get("abstain", True) else float(res["base_probability"])
            if pred._is_stale():
                return None
            if pred._model is None:
                pred._load()
            if pred._model is None:
                return None
            from ml.feature_set import assert_feature_set_compatible

            assert_feature_set_compatible(pred._model)
            X = np.asarray(X, dtype=float).reshape(1, -1)
            names = pred._feature_names or [f"f{i}" for i in range(X.shape[1])]
            if X.shape[1] != len(names):
                logger.warning(
                    "HybridEnsemble: XGB leg given %d features, model expects %d — not scoring",
                    X.shape[1],
                    len(names),
                )
                return None
            with pred._lock:
                X_df = pd.DataFrame(X, columns=names)
                X_df = pred._align_features(X_df)
                X_df = X_df.replace([np.inf, -np.inf], np.nan)
                bad = AdvancedPredictor._unmeasured_columns(X_df)
                if bad:
                    logger.warning("HybridEnsemble: XGB leg given unmeasured features %s — not scoring", bad[:10])
                    return None
                proba = pred._model.predict_proba(X_df)
            return float(proba[0][1]) if proba.shape[1] > 1 else float(proba[0][0])
        except Exception as exc:
            logger.debug("HybridEnsemble XGB leg did not score: %s", exc)
            return None

    def _lstm_predict(self, X_seq: Any) -> float | None:
        """LSTM probability via DeepPredictor (requires torch), or ``None``."""
        if not self._has_lstm:
            return None
        try:
            from research.pipeline.models_deep import DeepPredictor

            import os as _os

            _lstm_env = _os.getenv("LSTM_MODEL_PATH", "")
            model_path = Path(_lstm_env) if _lstm_env else Path(__file__).parent / "saved_models" / "lstm_signal.pt"
            if not model_path.exists():
                return None
            dp = DeepPredictor.load(model_path)
            proba = dp.predict(np.asarray(X_seq, dtype=float).reshape(1, self._seq_len, -1))
            return float(np.clip(proba[0], 0.0, 1.0))
        except Exception as exc:
            logger.debug("HybridEnsemble LSTM leg did not score: %s", exc)
            return None

    def _rl_predict(self, obs: Any) -> float | None:
        """RL agent action mapped to a probability, or ``None``."""
        if not self._has_rl:
            return None
        try:
            from ml.rl_agent import get_rl_agent

            agent = get_rl_agent()
            if agent is None:
                return None
            action, _confidence = agent.predict(obs)
            # Action space: 0=HOLD, 1=BUY, 2=SELL → probability. HOLD states no
            # directional view and an unknown action is no view at all: both
            # abstain (None), so the ensemble drops this leg instead of voting 0.5.
            action_map = {1: 0.8, 2: 0.2}
            probability = action_map.get(int(action))
            return None if probability is None else float(probability)
        except Exception as exc:
            logger.debug("HybridEnsemble RL leg did not score: %s", exc)
            return None

    def predict_proba(
        self,
        X: Any,
        X_seq: np.ndarray | None = None,
    ) -> float | None:
        """
        Blended probability P(up) from the components that SCORED, or ``None``.

        Parameters
        ----------
        X     : an OHLCV DataFrame (preferred — the XGB leg then builds the
                training features through the gated scorer), or a
                (1, n_features) tabular feature row
        X_seq : (1, seq_len, n_features) sequence for LSTM — optional

        ``None`` when no component scored. Three failed components used to
        return 0.5 each, and the Ridge meta-blender turned (0.5, 0.5, 0.5) into
        a constant 0.5532 served as the ensemble's probability
        (prediction-component audit). The meta-blender is used only when every
        component it was fitted on scored; otherwise the weighted average of
        the components that did.
        """
        with self._lock:
            self._predict_count += 1

        w_xgb, w_lstm, w_rl = self._effective_weights()

        tabular = X
        if isinstance(X, pd.DataFrame) and w_rl > 0:
            tabular = None  # the RL leg needs an observation vector, not an OHLCV frame
        p_xgb = self._xgb_predict(X) if w_xgb > 0 else None
        p_lstm = self._lstm_predict(X_seq if X_seq is not None else X) if w_lstm > 0 else None
        p_rl = (
            self._rl_predict(np.asarray(tabular, dtype=float).flatten()) if (w_rl > 0 and tabular is not None) else None
        )

        scored = [(p, w) for p, w in ((p_xgb, w_xgb), (p_lstm, w_lstm), (p_rl, w_rl)) if p is not None and w > 0]
        if not scored:
            return None

        # Ensemble disagreement penalty: when components strongly disagree the
        # blended confidence is less trustworthy. Compute std of the scored
        # components and apply a discount proportional to disagreement.
        _active_preds = [p for p, _ in scored]
        if len(_active_preds) > 1:
            _disagree_std = float(np.std(_active_preds))
            # discount blended result by up to 20% towards 0.5 when std > 0.15
            _disagree_penalty = min(1.0, _disagree_std / 0.15) * 0.20
        else:
            _disagree_penalty = 0.0

        all_scored = len(scored) == sum(1 for w in (w_xgb, w_lstm, w_rl) if w > 0) == 3
        if not all_scored:
            total = sum(w for _, w in scored)
            blended = sum(p * w for p, w in scored) / total
            blended = blended + (0.5 - blended) * _disagree_penalty
            return float(np.clip(blended, 0.0, 1.0))
        return self._blend_probabilities(
            p_xgb,  # type: ignore[arg-type]
            p_lstm,  # type: ignore[arg-type]
            p_rl,  # type: ignore[arg-type]
            weights=(w_xgb, w_lstm, w_rl),
            penalty=_disagree_penalty,
        )

    #: Logged once per process. The condition is structural — a scaler does not
    #: appear between predictions — and this sits on a per-tick path.
    _unscaled_meta_warned: bool = False

    def _blend_probabilities(
        self,
        p_xgb: float,
        p_lstm: float,
        p_rl: float,
        *,
        weights: tuple[float, float, float] = (1 / 3, 1 / 3, 1 / 3),
        penalty: float = 0.0,
    ) -> float:
        """Combine the component probabilities, via the meta-blender when usable.

        Extracted from :meth:`predict_proba` so the usability decision below can
        be tested without standing up three models.

        **The scaler is not optional (MASTER_OUTSTANDING A8(b)).** This read:

            if self._meta_scaler is not None:
                meta_input = self._meta_scaler.transform(meta_input)
            blended = float(self._meta.predict(meta_input)[0])

        so a missing scaler did not stop the prediction — it removed the
        transform and fed raw probabilities into a Ridge fitted on standardised
        ones. Its coefficients are in units of standard deviations from the
        training mean; handed raw [0,1] values they produce a number that is not
        a probability of anything, which is then clipped into [0,1] and returned
        as the ensemble's answer. Success reported for work that did not happen,
        on the money path, behind a guard that reads like an ordinary None check.

        The scaler goes missing in three unexotic ways: `_verify_checksum`
        refuses an artifact whose recorded sha256 does not match and is
        fail-closed in production (two artifacts are in that state today);
        `_load_meta` catches every exception at WARNING, so a partial pickle
        leaves `_meta` set and `_meta_scaler` None; and a `hybrid_meta.pkl`
        written before the scaler existed has no `"scaler"` key at all.

        Falling through is safe rather than drastic: the weighted average below
        is the path this ensemble used before the blender existed.
        """
        w_xgb, w_lstm, w_rl = weights

        if self._meta_blend and self._meta_trained and self._meta is not None:
            if self._meta_scaler is None:
                if not HybridEnsemblePredictor._unscaled_meta_warned:
                    HybridEnsemblePredictor._unscaled_meta_warned = True
                    logger.error(
                        "HybridEnsemble: meta-blender loaded WITHOUT its scaler — falling back "
                        "to the weighted average. Predicting through the Ridge would feed raw "
                        "probabilities to a model fitted on standardised ones. Check "
                        "saved_models/hybrid_meta.pkl and its checksum (MASTER_OUTSTANDING A8)."
                    )
            else:
                # Meta-blender: Ridge on scaled [p_xgb, p_lstm, p_rl]
                try:
                    meta_input = self._meta_scaler.transform(np.array([[p_xgb, p_lstm, p_rl]]))
                    blended = float(np.clip(float(self._meta.predict(meta_input)[0]), 0.0, 1.0))
                    # Apply disagreement penalty: pull towards 0.5
                    blended = blended + (0.5 - blended) * penalty
                    return float(np.clip(blended, 0.0, 1.0))
                except Exception:  # nosec B110 - meta-model failure falls through to weighted average
                    ...  # nosec B110

        # Weighted average fallback
        blended = w_xgb * p_xgb + w_lstm * p_lstm + w_rl * p_rl
        # Apply disagreement penalty: pull towards 0.5 when components disagree
        blended = blended + (0.5 - blended) * penalty
        return float(np.clip(blended, 0.0, 1.0))

    def fit_meta(
        self,
        p_xgb: np.ndarray,
        p_lstm: np.ndarray,
        p_rl: np.ndarray,
        y: np.ndarray,
    ) -> None:
        """
        Train the Ridge meta-blender on OOS component predictions.

        Call this after generating OOS predictions from each component
        on a held-out validation set.
        """
        from sklearn.linear_model import Ridge
        from sklearn.preprocessing import StandardScaler  # type: ignore[import-untyped]

        X_meta = np.column_stack([p_xgb, p_lstm, p_rl])
        scaler = StandardScaler()
        X_scaled = scaler.fit_transform(X_meta)

        meta = Ridge(alpha=1.0)
        meta.fit(X_scaled, y.astype(float))

        with self._lock:
            self._meta = meta
            self._meta_scaler = scaler
            self._meta_trained = True
        logger.info("HybridEnsemble meta-blender trained on %d samples", len(y))

    @property
    def component_status(self) -> dict[str, Any]:
        w_xgb, w_lstm, w_rl = self._effective_weights()
        return {
            "xgb_available": self._has_xgb,
            "lstm_available": self._has_lstm,
            "rl_available": self._has_rl,
            "effective_weights": {
                "xgb": round(w_xgb, 3),
                "lstm": round(w_lstm, 3),
                "rl": round(w_rl, 3),
            },
            "meta_trained": self._meta_trained,
            "predict_count": self._predict_count,
        }


_hybrid_predictor: HybridEnsemblePredictor | None = None
_hybrid_lock = threading.Lock()


def get_hybrid_predictor() -> HybridEnsemblePredictor:
    """Return the module-level HybridEnsemblePredictor singleton (thread-safe)."""
    global _hybrid_predictor
    if _hybrid_predictor is None:
        with _hybrid_lock:
            if _hybrid_predictor is None:
                _hybrid_predictor = HybridEnsemblePredictor()
    return _hybrid_predictor
