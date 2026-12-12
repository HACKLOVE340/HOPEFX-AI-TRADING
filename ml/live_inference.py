# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
ml/live_inference.py
====================
Live inference helper for the advanced OOS model.

Bridges the gap between the signal engine's rolling OHLCV window and the
122-feature input expected by advanced_oos.pkl.

Usage
-----
    from ml.live_inference import AdvancedModelPredictor

    predictor = AdvancedModelPredictor()          # loads advanced_oos.pkl
    prob = predictor.predict_proba(ohlcv_df)      # returns float 0-1
    signal = predictor.predict_signal(ohlcv_df)   # returns dict

The predictor requires at least 100 bars of OHLCV history to produce
reliable features (rolling windows up to 60 bars + Hurst 40-bar window).
Fewer bars return probability=None (refused, absent) with a warning.

Feature cache
-------------
Under load (100 users watching live charts) recomputing all 122 features
on every price tick is expensive. A Redis-backed cache with a 1-minute TTL
stores the serialised feature vector keyed by (symbol, last_bar_timestamp).
Falls back to in-memory LRU when Redis is unavailable.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

from ml.model_paths import model_dir as _model_dir

_SAVED = _model_dir()
_MIN_BARS = 100  # minimum bars for reliable feature computation
_CACHE_TTL = int(os.getenv("FEATURE_CACHE_TTL_SECONDS", "60"))  # 1-minute default
_CACHE_PREFIX = "hopefx:features:"
_LOCAL_ENVIRONMENTS = frozenset({"development", "dev", "test", "testing", "local"})


def _registry_required() -> bool:
    """Production-like environments may serve only the registry active artifact."""
    return os.getenv("APP_ENV", "development").strip().lower() not in _LOCAL_ENVIRONMENTS


def _active_registry_identity(symbol: str | None = None) -> tuple[Path, str, int | None] | None:
    """The promoted serving identity, or None. Kept for callers that ask only that."""
    path, name, horizon, _caveat = _serving_registry_identity(symbol)
    if not name:
        return None
    return path, name, horizon


def _serving_registry_identity(symbol: str | None = None) -> tuple[Path, str, int | None, str]:
    """The model this process may serve, and the caveat attached to it.

    Three sources, in order: the symbol's promoted model when a per-symbol map
    names one (a symbol argument asks for the exact artifact mapped to it, not
    the global pointer), else the globally promoted model (state `active`), or —
    when nothing is promoted and the platform is in paper mode — the registry's
    recorded `serving.paper` substitute. The fourth element is the caveat: empty
    for a promoted model, and the registry's own wording for a paper substitute,
    so every caller holds the reason the model is being served without evidence.

    No fourth path. A loader that invented a fallback would be choosing a model
    nobody recorded, which is how an unmeasured artifact ends up in front of a
    trader with a version label it never had.
    """
    try:
        from ml.model_registry import get_registry, resolve_target_horizon_bars

        registry = get_registry()
        active = registry.active_version_for_symbol(symbol) if symbol is not None else registry.active_version()
        if active:
            name = str(active.get("name") or "").strip()
            path = registry.active_path_for_symbol(symbol) if symbol is not None else registry.active_path()
            if name and path is not None:
                return Path(path), name, resolve_target_horizon_bars(active), ""

        paper = registry.paper_serving()
        if paper:
            entry = paper["entry"]
            name = str(entry.get("name") or paper["version"]).strip()
            path = registry.paper_serving_path()
            if name and path is not None:
                logger.warning(
                    "No model is promoted; paper inference is served by %s under a recorded caveat: %s",
                    name,
                    paper.get("label") or paper.get("caveat", ""),
                )
                return Path(path), name, resolve_target_horizon_bars(entry), str(paper.get("caveat") or "")
    except Exception as exc:
        logger.warning("Serving model registry identity unavailable: %s", exc)
    return (Path(), "", None, "")


def _frame_timeframe_seconds(frame: pd.DataFrame) -> int | None:
    """Measure the median serving bar interval without guessing missing timestamps."""
    if not isinstance(frame.index, pd.DatetimeIndex) or len(frame) < 2:
        return None
    try:
        seconds = float(frame.index.to_series().diff().dropna().median().total_seconds())
    except Exception:
        return None
    if not np.isfinite(seconds) or seconds <= 0:
        return None
    return max(1, int(round(seconds)))


# ── Feature cache ─────────────────────────────────────────────────────────────


class _FeatureCache:
    """
    Redis-backed feature vector cache with in-memory LRU fallback.

    Keys are SHA-256 hashes of (symbol, last_bar_close_time).
    Values are JSON-serialised feature dicts with a TTL of _CACHE_TTL seconds.

    The cache is transparent — callers never need to know whether Redis is
    available. On a cache miss the caller recomputes and calls set().
    """

    _MAX_MEM = 128  # in-memory fallback capacity (entries)

    def __init__(self) -> None:
        self._redis = None
        self._mem: dict[str, tuple[float, str]] = {}  # key → (expires_at, value)
        self._connected = False

    def _try_connect(self) -> None:
        if self._connected:
            return
        self._connected = True
        try:
            import redis as _redis_lib

            from cache.redis_client import redis_url_for_clients

            url = redis_url_for_clients()
            if not url:
                logger.debug("Feature cache: REDIS_URL is not configured — using in-memory LRU")
                return
            client = _redis_lib.from_url(redis_url_with_password(url), socket_connect_timeout=1, socket_timeout=1)  # type: ignore[attr-defined]
            client.ping()
            self._redis = client
            logger.debug("Feature cache: Redis connected at %s", redact_redis_url(url))
        except Exception as exc:
            logger.debug("Feature cache: Redis unavailable (%s) — using in-memory LRU", exc)

    @staticmethod
    def _make_key(symbol: str, last_ts: Any) -> str:
        raw = f"{symbol}:{last_ts}"
        return _CACHE_PREFIX + hashlib.sha256(raw.encode()).hexdigest()[:16]

    def get(self, symbol: str, last_ts: Any) -> pd.DataFrame | None:
        """Return cached feature DataFrame or None on miss/error."""
        self._try_connect()
        key = self._make_key(symbol, last_ts)
        try:
            if self._redis is not None:
                raw = self._redis.get(key)
                if raw:
                    return pd.DataFrame([json.loads(raw)])
            else:
                entry = self._mem.get(key)
                if entry and entry[0] > time.monotonic():
                    return pd.DataFrame([json.loads(entry[1])])
                if entry:
                    del self._mem[key]
        except Exception as exc:
            logger.debug("Feature cache get error: %s", exc)
        return None

    def set(self, symbol: str, last_ts: Any, features: pd.DataFrame) -> None:
        """Store feature DataFrame in cache with TTL."""
        self._try_connect()
        key = self._make_key(symbol, last_ts)
        try:
            # NaN and inf are stored as NaN, never 0.0: a cache hit must give the
            # scorer what a miss gives it, and the scorer refuses an unmeasured input.
            row = features.iloc[0].replace([np.inf, -np.inf], np.nan)
            payload = json.dumps(row.to_dict())
            if self._redis is not None:
                self._redis.setex(key, _CACHE_TTL, payload)
            else:
                # Evict oldest entry if at capacity
                if len(self._mem) >= self._MAX_MEM:
                    oldest = min(self._mem, key=lambda k: self._mem[k][0])
                    del self._mem[oldest]
                self._mem[key] = (time.monotonic() + _CACHE_TTL, payload)
        except Exception as exc:
            logger.debug("Feature cache set error: %s", exc)

    def invalidate(self, symbol: str) -> int:
        """Remove all cached entries for a symbol. Returns count deleted."""
        self._try_connect()
        deleted = 0
        try:
            if self._redis is not None:
                pattern = f"{_CACHE_PREFIX}*"
                keys = self._redis.keys(pattern)
                if keys:
                    deleted = self._redis.delete(*keys)
            else:
                before = len(self._mem)
                self._mem.clear()
                deleted = before
        except Exception as exc:
            logger.debug("Feature cache invalidate error: %s", exc)
        return deleted

    @property
    def backend(self) -> str:
        self._try_connect()
        return "redis" if self._redis is not None else "memory"


def _mtf_for_rows(mtf_df: pd.DataFrame, index: pd.Index) -> pd.DataFrame:
    """MTF regime values for each feature row, carried forward; NaN before the first one.

    Never 0.0: a regime feature with no value yet is unmeasured, and the scorer
    refuses a non-finite required input rather than score a zero it never saw.
    """
    return mtf_df.reindex(index).ffill()


# Module-level cache singleton
_feature_cache = _FeatureCache()


class AdvancedModelPredictor:
    """
    Wraps advanced_oos.pkl for live single-bar inference.

    The model was trained on the output of ml/advanced_features.py
    (122 stationary features). This class replicates that feature
    pipeline on a rolling OHLCV window so the signal engine can call
    predict_proba(df) with the last N bars and get a calibrated
    probability for the next bar's direction.

    Parameters
    ----------
    model_path : Path to the saved model pkl (default: advanced_oos.pkl)
    min_bars   : Minimum bars required; returns neutral if fewer available
    """

    def __init__(
        self,
        model_path: Path | None = None,
        min_bars: int = _MIN_BARS,
        cache: _FeatureCache | None = None,
        model_version: str | None = None,
        target_horizon_bars: int | None = None,
        symbol: str | None = None,
    ) -> None:
        # The symbol this predictor serves, when it serves exactly one. It is
        # what verification must consult: the per-symbol loader resolves
        # `USD_JPY` to its own artifact, and checking that artifact against the
        # GLOBAL pointer rejects a correctly mapped model for not being the
        # global one. None means "this predictor is not symbol-scoped" (the
        # shared/global instance), which keeps the global check below.
        self._symbol = str(symbol).strip().upper() if symbol else None
        resolved_version = model_version
        resolved_horizon = target_horizon_bars
        resolved_caveat = ""
        if model_path is None:
            path, name, horizon, caveat = _serving_registry_identity(self._symbol)
            if name:
                model_path, resolved_version, resolved_horizon = path, name, horizon
                resolved_caveat = caveat
            else:
                from ml.model_paths import find_model_file

                model_path = find_model_file("advanced_oos.pkl") or (_SAVED / "advanced_oos.pkl")

        self.model_path = Path(model_path)
        self.min_bars = min_bars
        self._model: Any | None = None
        self._feature_names: list | None = None
        self._expected_registry_version = resolved_version
        self._expected_target_horizon_bars = resolved_horizon
        self._version = resolved_version or f"unregistered:{self.model_path.stem}"
        #: Why these bytes are being served without promotion evidence. Empty for
        #: an evidence-promoted model; the registry's own wording for a paper
        #: substitute. It travels with the prediction rather than living in a log.
        self._evidence_caveat = resolved_caveat
        self._target_horizon_bars = resolved_horizon
        self._cache: _FeatureCache = cache or _feature_cache
        # The exact matrix handed to the model on the last successful scoring
        # call. The drift guard in ml/inference_engine.py builds its *own*
        # feature vector, which was never passed to the model — so it monitored
        # a distribution nothing scored. Recording what the model actually saw
        # is what lets the guard watch the right thing.
        # See docs/HARDENING_BACKLOG.md S4-01.
        self._last_scored_features: pd.DataFrame | None = None

    @property
    def target_horizon_bars(self) -> int | None:
        """Exact bars-ahead target for the serving registry version, if proven."""
        return self._target_horizon_bars

    @property
    def evidence_caveat(self) -> str:
        """Why these bytes are served without promotion evidence. Empty when promoted.

        A paper substitute is served because nothing passed the gate, not because
        the model is good. Carrying the sentence on the predictor is what lets a
        caller put it beside the prediction instead of in a log nobody reads.
        """
        return self._evidence_caveat

    @property
    def last_scored_features(self) -> pd.DataFrame | None:
        """Feature matrix passed to the model on the last scoring call.

        ``None`` when the most recent ``predict_proba`` returned neutral
        without scoring (model missing, too few bars, feature build failed), so
        a stale row is never mistaken for the current prediction's features.
        """
        return self._last_scored_features

    # ── Model loading ─────────────────────────────────────────────────────────

    def _registered_digest_mismatch(self, registry: Any) -> str | None:
        """Return the reason if this exact file is a registered version whose bytes
        no longer match its recorded SHA-256, else None.

        Runs even when no version is active. A local environment may serve an
        unregistered artifact, but a file that *is* registered must never load
        with different bytes; that is tampering, not a dev convenience.
        """
        from ml.model_registry import CHECKSUM_MISMATCH_MARKER

        target = self.model_path.resolve()
        for name, entry in (registry._load().get("versions") or {}).items():
            try:
                artifact = registry._resolve_artifact(entry).resolve()
            except Exception as exc:
                # An unresolvable registry entry cannot be the file being loaded, so
                # skipping it is correct; say so, rather than hiding the registry fault.
                logger.warning("registry entry %s could not be resolved for integrity check: %s", name, exc)
                continue
            if artifact != target:
                continue
            ok, reason = registry.verify(name)
            if not ok and CHECKSUM_MISMATCH_MARKER in reason:
                return reason
        return None

    def _verify_model_integrity(self) -> bool:
        """Bind serving bytes to the exact active registry version before load.

        Production-like environments refuse an unregistered path, an inactive
        path, an unreadable registry, or a version mismatch. Local development
        may use isolated fixture/research artifacts, but those keep an explicit
        unregistered version label.
        """
        try:
            from ml.model_registry import get_registry, resolve_target_horizon_bars

            registry = get_registry()
            # Symbol-scoped predictors verify against THEIR OWN active entry.
            # Falling back to the global pointer here is the defect: it made a
            # correctly mapped symbol model fail for not being the global one.
            if self._symbol:
                active = registry.active_version_for_symbol(self._symbol)
                if active is None:
                    logger.error(
                        "REFUSING to load %s: no registry model is mapped to %s",
                        self.model_path,
                        self._symbol,
                    )
                    return False
            else:
                active = registry.active_version()
            mismatch = self._registered_digest_mismatch(registry)
            if mismatch:
                logger.error("REFUSING to load %s: %s", self.model_path, mismatch)
                return False
            if not active:
                # Nothing is promoted. Two recorded identities can still speak
                # for the loaded bytes, checked in order:
                #
                # 1. The paper substitute — the registry's own serving intent
                #    for paper mode. Same bytes, same digest check, and the
                #    caveat stays attached. Live never reaches it:
                #    `paper_serving()` is None outside paper mode.
                # 2. A tracked record that must not serve — quarantined or
                #    retired — which `active_version()` refuses on purpose.
                #    That is not "nothing is registered": if these are tracked
                #    bytes, the digest recorded for them still applies, and a
                #    mismatch is refused in every environment. Skipping the
                #    check here would bypass digest verification exactly when
                #    the registry says the model is unfit to serve; the load
                #    carries "not serving" on its face.
                paper = registry.paper_serving()
                if paper:
                    paper_path = registry.paper_serving_path()
                    paper_name = str(paper["entry"].get("name") or paper["version"]).strip()
                    if paper_path is not None and self.model_path.resolve() == Path(paper_path).resolve():
                        if self._expected_registry_version and self._expected_registry_version != paper_name:
                            logger.error(
                                "REFUSING to load %s as %s: the paper substitute is %s",
                                self.model_path,
                                self._expected_registry_version,
                                paper_name,
                            )
                            return False
                        ok, reason = registry.verify(paper_name)
                        if not ok:
                            logger.error("REFUSING paper substitute %s: %s", paper_name, reason)
                            return False
                        self._expected_registry_version = paper_name
                        self._version = paper_name
                        self._evidence_caveat = str(paper.get("caveat") or "")
                        logger.warning(
                            "Serving %s as a PAPER substitute under a recorded caveat: %s",
                            paper_name,
                            paper.get("label") or "",
                        )
                        return True
                declared = registry.declared_identity()
                if declared is not None:
                    declared_name, declared_path, declared_entry = declared
                    if self.model_path.resolve() == Path(declared_path).resolve():
                        if self._expected_registry_version and self._expected_registry_version != declared_name:
                            logger.error(
                                "REFUSING to load %s as %s: tracked registry identity is %s",
                                self.model_path,
                                self._expected_registry_version,
                                declared_name,
                            )
                            return False
                        ok, reason = registry.verify(declared_name)
                        if not ok:
                            logger.error("REFUSING tracked model %s: %s", declared_name, reason)
                            return False
                        horizon = resolve_target_horizon_bars(declared_entry)
                        self._expected_registry_version = declared_name
                        self._expected_target_horizon_bars = horizon
                        self._version = declared_name
                        self._target_horizon_bars = horizon
                        logger.warning(
                            "Loading tracked model %s with registry state %r (not serving); bytes verified",
                            declared_name,
                            declared_entry.get("state"),
                        )
                        return True
                if _registry_required():
                    logger.error("REFUSING to load %s: ModelRegistry has no active version", self.model_path)
                    return False
                logger.warning(
                    "Model %s has no active registry identity; local environment allows it",
                    self.model_path,
                )
                return True

            active_name = str(active.get("name") or "").strip()
            active_path = registry.active_path()
            active_horizon = resolve_target_horizon_bars(active)
            if not active_name or active_path is None:
                if _registry_required():
                    logger.error("REFUSING to load %s: active registry identity is incomplete", self.model_path)
                    return False
                return True

            if self._expected_registry_version and self._expected_registry_version != active_name:
                logger.error(
                    "REFUSING to load %s as %s: registry active version is %s",
                    self.model_path,
                    self._expected_registry_version,
                    active_name,
                )
                return False

            if self.model_path.resolve() != Path(active_path).resolve():
                if _registry_required():
                    logger.error(
                        "REFUSING inactive/unregistered serving path %s; active path is %s",
                        self.model_path,
                        active_path,
                    )
                    return False
                logger.warning(
                    "Loading local unregistered model %s while registry active is %s",
                    self.model_path,
                    active_name,
                )
                return True

            ok, reason = registry.verify(active_name)
            if not ok:
                logger.error("REFUSING registry active model %s: %s", active_name, reason)
                return False

            self._expected_registry_version = active_name
            self._expected_target_horizon_bars = active_horizon
            self._version = active_name
            self._target_horizon_bars = active_horizon
            return True
        except Exception as exc:
            if _registry_required():
                logger.error(
                    "REFUSING to load %s: serving registry verification failed: %s",
                    self.model_path,
                    exc,
                )
                return False
            logger.warning(
                "Model integrity registry unavailable for local artifact %s: %s",
                self.model_path,
                exc,
            )
            return True

    def _load(self) -> bool:
        """Lazy-load the model on first call. Returns True if successful."""
        if self._model is not None:
            return True
        try:
            import joblib  # type: ignore[import-untyped]

            if not self._verify_model_integrity():
                return False

            # Defence in depth: the registry binds the exact serving version and
            # SHA; the per-directory checksum manifest independently checks the
            # artifact baseline before deserialisation.
            from ml import _verify_checksum

            if not _verify_checksum(self.model_path):
                # _verify_checksum has already logged CRITICAL with the specifics.
                logger.error(
                    "REFUSING to load %s: it failed its integrity check against "
                    "model_checksums.json. The file is present — this is a refusal, "
                    "not a missing model.",
                    self.model_path,
                )
                return False

            payload = joblib.load(self.model_path)  # nosec B301 - integrity-checked immediately above
            # advanced_oos.pkl is a sklearn Pipeline (scaler + calibrated XGB)
            self._model = payload
            logger.info("AdvancedModelPredictor loaded: %s", self.model_path.name)
            return True
        except Exception as exc:
            logger.warning("Could not load %s: %s", self.model_path, exc)
            # Fire Sentry alert — ML fallback will activate
            try:
                from monitoring.sentry_config import capture_ml_fallback_event

                capture_ml_fallback_event(
                    reason=str(exc),
                    fallback_model="xgb_macro.pkl",
                    fallback_accuracy=0.503,
                )
            except Exception as sentry_exc:
                logger.debug("Sentry capture failed (non-fatal): %s", sentry_exc)
            return False

    @property
    def is_available(self) -> bool:
        return self.model_path.exists()

    @property
    def version(self) -> str:
        return self._version

    # ── Feature building ──────────────────────────────────────────────────────

    def _build_features(
        self,
        ohlcv: pd.DataFrame,
        macro_df: pd.DataFrame | None = None,
        symbol: str = "XAUUSD",
    ) -> pd.DataFrame | None:
        """
        Build the advanced feature matrix from a rolling OHLCV window.

        Results are cached in Redis (or in-memory) for _CACHE_TTL seconds
        keyed by (symbol, last_bar_timestamp). Under load this prevents
        recomputing 122 features for every concurrent user on the same tick.

        Returns the last row as a single-row DataFrame, or None if
        feature building fails.
        """
        # ── Cache lookup ──────────────────────────────────────────────────────
        last_ts = ohlcv.index[-1] if hasattr(ohlcv.index, "__len__") else len(ohlcv)
        cached = self._cache.get(symbol, last_ts)
        if cached is not None:
            logger.debug("Feature cache HIT for %s @ %s", symbol, last_ts)
            return cached

        # ── Cache miss — compute features ─────────────────────────────────────
        try:
            # The TRAINING builder (build_extended_features, + data-layer
            # features when reachable). This built build_advanced_features — the
            # base 100 — and zero-filled the rest, so 93 of the committed model's
            # 193 features were 0 on every call (prediction-component audit).
            from ml.features_extended import build_inference_features

            X = build_inference_features(ohlcv, macro_df=macro_df)
            if X is None or X.empty:
                return None
            result = X.iloc[[-1]]  # last bar only

            self._cache.set(symbol, last_ts, result)
            logger.debug("Feature cache MISS for %s @ %s — computed and cached", symbol, last_ts)
            return result
        except Exception as exc:
            logger.warning("Feature build failed: %s", exc)
            return None

    # ── Prediction ────────────────────────────────────────────────────────────

    def predict_proba(
        self,
        ohlcv: pd.DataFrame,
        macro_df: pd.DataFrame | None = None,
        symbol: str = "XAUUSD",
        mtf_df: pd.DataFrame | None = None,
    ) -> float | None:
        """
        Return the probability that the next bar closes higher (0–1), or None
        when the model refused to score (absent, never a neutral 0.5).

        Parameters
        ----------
        ohlcv     : H1 OHLCV DataFrame (at least min_bars rows)
        macro_df  : Aligned macro features (DXY, VIX, yields, SPX) — optional
        symbol    : Instrument symbol for logging
        mtf_df    : MTF regime features (d_*/h_* columns from MTFFusionStore) — optional.
                    When provided, appended to the feature matrix before prediction.
                    Gate: only used when FEATURE_MTF_FUSION=true.

        Returns 0.5 (neutral) if:
        - The model file is missing
        - Fewer than min_bars are provided
        - Feature building fails
        - The model raises an exception
        """
        # Clear first: any early return below means we did not score, and the
        # drift guard must not then check the previous call's vector (S4-01).
        self._last_scored_features = None

        from ml.model_eligibility import active_model_eligibility

        serving_timeframe_s = _frame_timeframe_seconds(ohlcv)
        if serving_timeframe_s is None:
            logger.warning(
                "AdvancedModelPredictor: refusing %s because serving timeframe cannot be measured",
                symbol,
            )
            return None  # refused: absent, never 0.5
        eligibility = active_model_eligibility(
            symbol,
            expected_path=self.model_path,
            expected_timeframe_s=serving_timeframe_s,
        )
        if not eligibility.allowed:
            logger.warning(
                "AdvancedModelPredictor: refusing %s for %s (%s): %s",
                eligibility.model,
                symbol,
                eligibility.code,
                eligibility.reason,
            )
            return None  # refused: absent, never 0.5

        if not self._load():
            return None  # refused: absent, never 0.5

        # A0 fix #5: refuse a model trained on feature DEFINITIONS that have
        # since changed, before any column is built, aligned or zero-filled.
        # Raised, not turned into 0.5: a neutral probability is blended with the
        # online learner downstream and can still become a trade.
        from ml.feature_set import assert_feature_set_compatible

        assert_feature_set_compatible(self._model)

        if len(ohlcv) < self.min_bars:
            logger.debug(
                "Only %d bars available (need %d) — returning neutral 0.5",
                len(ohlcv),
                self.min_bars,
            )
            return None  # refused: absent, never 0.5

        X = self._build_features(ohlcv, macro_df=macro_df, symbol=symbol)
        if X is None or X.empty:
            return None  # refused: absent, never 0.5

        # Append MTF regime features when available (Phase 1 integration)
        if mtf_df is not None and not mtf_df.empty:
            try:
                # Align MTF features to the last row of X
                mtf_last = _mtf_for_rows(mtf_df, X.index)
                mtf_cols = [c for c in mtf_last.columns if c not in X.columns]
                if mtf_cols:
                    X = pd.concat([X, mtf_last[mtf_cols]], axis=1)
                    logger.debug(
                        "MTF features appended: %d d_*/h_* columns for %s",
                        len(mtf_cols),
                        symbol,
                    )
            except Exception as mtf_exc:
                logger.debug("MTF feature append failed (non-fatal): %s", mtf_exc)

        try:
            # Align feature columns to the exact train-time contract. Missing
            # required columns are missing evidence, not zeros. Zero-filling
            # changes the model input distribution and can manufacture a score.
            if hasattr(self._model, "feature_names_in_"):
                expected = [str(name) for name in self._model.feature_names_in_]  # type: ignore[union-attr]
            elif hasattr(self._model, "steps") and hasattr(self._model.steps[0][1], "feature_names_in_"):  # type: ignore[union-attr]
                expected = [str(name) for name in self._model.steps[0][1].feature_names_in_]  # type: ignore[union-attr]
            else:
                expected = None

            if expected is not None:
                missing = [c for c in expected if c not in X.columns]
                if missing:
                    logger.error(
                        "AdvancedModelPredictor: refusing score for %s because %d/%d required "
                        "features are absent (examples=%s)",
                        symbol,
                        len(missing),
                        len(expected),
                        missing[:8],
                    )
                    return None  # refused: absent, never 0.5
                X = X[expected]  # exact train-time order

            # Non-finite required inputs are also unmeasured. Coercing them to
            # zero would silently change feature meaning, so refuse the score.
            numeric_X = X.apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan)
            invalid_count = int(numeric_X.isna().sum().sum())
            if invalid_count:
                logger.error(
                    "AdvancedModelPredictor: refusing score for %s because the model input "
                    "contains %d non-finite/non-numeric values",
                    symbol,
                    invalid_count,
                )
                return None  # refused: absent, never 0.5
            X = numeric_X

            # Resolve the positive-class column from the fitted estimator's
            # declared classes. Assuming column 1 is P(1) silently reverses a
            # valid classifier with classes_ == [1, 0], while accepting a
            # one-class output invents a probability for an unknown contract.
            classes = getattr(self._model, "classes_", None)
            if classes is None and hasattr(self._model, "steps") and self._model.steps:  # type: ignore[union-attr]
                classes = getattr(self._model.steps[-1][1], "classes_", None)  # type: ignore[union-attr]
            labels = np.asarray(classes).tolist() if classes is not None else None
            if (
                not isinstance(labels, list)
                or len(labels) != 2
                or any(
                    isinstance(label, (bool, np.bool_)) or not isinstance(label, (int, np.integer)) for label in labels
                )
                or set(int(label) for label in labels) != {0, 1}
            ):
                raise ValueError("model classes_ must declare the exact binary label set {0, 1}")

            proba = np.asarray(self._model.predict_proba(X), dtype=float)  # type: ignore[union-attr, type-var]
            if proba.shape != (1, 2):
                raise ValueError(f"predict_proba returned shape {proba.shape}, expected (1, 2)")
            positive_index = labels.index(1)
            prob_up = float(proba[0, positive_index])
            if not np.isfinite(prob_up) or not 0.0 <= prob_up <= 1.0:
                raise ValueError("positive-class probability is not finite and within [0, 1]")

            # Publish the exact feature matrix only after a valid score exists.
            # InferenceEngine treats None as an abstention marker.
            self._last_scored_features = X.copy()
            return prob_up
        except Exception as exc:
            logger.warning("Model predict_proba failed: %s", exc)
            return None  # refused: absent, never 0.5

    def predict_signal(
        self,
        ohlcv: pd.DataFrame,
        macro_df: pd.DataFrame | None = None,
        symbol: str = "XAUUSD",
        threshold_long: float = 0.58,
        threshold_short: float = 0.42,
    ) -> dict[str, Any]:
        """
        Return a signal dict for the signal engine.

        Direction is 'long' when prob >= threshold_long,
        'short' when prob <= threshold_short, else 'neutral'.

        Parameters
        ----------
        threshold_long  : Minimum probability to generate a long signal
        threshold_short : Maximum probability to generate a short signal
        """
        prob = self.predict_proba(ohlcv, macro_df=macro_df, symbol=symbol)
        last = ohlcv.iloc[-1]
        last_close = float(last["close"]) if "close" in last.index else float(last.iloc[-1])

        if prob is None:
            return {
                "direction": "neutral",
                "probability": None,
                "confidence": 0.0,
                "model_version": self._version,
                "bars_used": len(ohlcv),
                "last_close": last_close,
            }

        if prob >= threshold_long:
            direction = "long"
            confidence = (prob - 0.5) * 2.0  # scale 0.5-1.0 → 0.0-1.0
        elif prob <= threshold_short:
            direction = "short"
            confidence = (0.5 - prob) * 2.0
        else:
            direction = "neutral"
            confidence = 0.0

        return {
            "direction": direction,
            "probability": round(prob, 4),
            "confidence": round(float(confidence), 4),
            "model_version": self._version,
            "bars_used": len(ohlcv),
            "last_close": last_close,
        }


# ── Module-level singleton ────────────────────────────────────────────────────
# Loaded lazily on first access so import cost is zero.
_predictor: AdvancedModelPredictor | None = None
_symbol_predictors: dict[str, AdvancedModelPredictor] = {}
_MAX_SYMBOL_PREDICTORS = 32


def _install_advanced_predictor(predictor: AdvancedModelPredictor | None) -> None:
    """Install a verified hot-reload candidate, or clear a refused singleton."""
    global _predictor, _symbol_predictors
    _predictor = predictor
    _symbol_predictors = {}


def get_advanced_predictor(symbol: str | None = None) -> AdvancedModelPredictor:
    """Return the predictor bound to the registry artifact for ``symbol``."""
    global _predictor
    if symbol is not None:
        identity = _active_registry_identity(symbol)
        if identity is None:
            label = str(symbol).strip().upper()
            logger.error("No active registry model is mapped to %s; refusing model fallback", label)
            token = hashlib.sha256(label.encode("utf-8")).hexdigest()[:16]
            return AdvancedModelPredictor(
                model_path=_SAVED / ".unmapped-symbol" / f"{token}.pkl",
                model_version=f"unmapped-symbol:{token}",
                symbol=symbol,
            )

        desired_path, desired_version, desired_horizon = identity
        key = symbol.strip().upper()
        predictor = _symbol_predictors.get(key)
        if (
            predictor is None
            or predictor.version != desired_version
            or predictor.model_path.resolve() != desired_path.resolve()
            or predictor.target_horizon_bars != desired_horizon
        ):
            predictor = AdvancedModelPredictor(
                model_path=desired_path,
                model_version=desired_version,
                target_horizon_bars=desired_horizon,
                # Verification must consult this symbol's registry identity, not
                # the global pointer; see `_verify_model_integrity`.
                symbol=symbol,
            )
            _symbol_predictors[key] = predictor
            if len(_symbol_predictors) > _MAX_SYMBOL_PREDICTORS:
                del _symbol_predictors[next(iter(_symbol_predictors))]
        return predictor

    identity = _active_registry_identity()

    if _predictor is None:
        _predictor = AdvancedModelPredictor()
        return _predictor

    if identity is not None:
        desired_path, desired_version, desired_horizon = identity
        if (
            _predictor.version != desired_version
            or _predictor.model_path.resolve() != desired_path.resolve()
            or _predictor.target_horizon_bars != desired_horizon
        ):
            logger.info(
                "Serving model identity changed: %s -> %s; replacing lazy predictor",
                _predictor.version,
                desired_version,
            )
            _predictor = AdvancedModelPredictor(
                model_path=desired_path,
                model_version=desired_version,
                target_horizon_bars=desired_horizon,
            )
    elif _registry_required() and not _predictor.version.startswith("unregistered:"):
        logger.error(
            "Serving registry identity disappeared; dropping cached predictor %s",
            _predictor.version,
        )
        _predictor = AdvancedModelPredictor()

    return _predictor


# ── LiveInferenceLoop ─────────────────────────────────────────────────────────

import asyncio
import threading
from collections.abc import Callable
from datetime import timezone
from redis_url import redis_url_with_password
from redis_url import redact_redis_url

UTC = timezone.utc


class LiveInferenceLoop:
    """
    Orchestrator-wired live prediction loop.

    Runs an async tick loop that:
    1. Pulls the latest OHLCV window from the data_layer orchestrator
    2. Calls AdvancedModelPredictor.predict_signal()
    3. Applies SignalFilter gates (confidence, EV, regime, MTF)
    4. Publishes the filtered signal to registered callbacks

    The loop runs at `interval_seconds` cadence (default: 60s = 1 bar).
    It is designed to be started once per process and run indefinitely.

    Usage
    -----
        loop = LiveInferenceLoop(symbol="XAU_USD", interval_seconds=60)
        loop.add_callback(my_signal_handler)
        asyncio.run(loop.run())

    Callbacks receive a dict:
        {
          "symbol": "XAU_USD",
          "direction": "long" | "short" | "neutral",
          "probability": 0.72,
          "confidence": 0.44,
          "filtered": True | False,
          "filter_reason": "...",
          "model_version": "<registry-active-version>",
          "ts": "2025-01-01T12:00:00+00:00",
        }
    """

    def __init__(
        self,
        symbol: str = "XAU_USD",
        interval_seconds: float = 60.0,
        min_bars: int = 100,
        threshold_long: float = 0.58,
        threshold_short: float = 0.42,
    ) -> None:
        self.symbol = symbol
        self.interval_seconds = interval_seconds
        self.min_bars = min_bars
        self.threshold_long = threshold_long
        self.threshold_short = threshold_short

        self._predictor = get_advanced_predictor(self.symbol)
        self._callbacks: list[Callable[[dict[str, Any]], None]] = []
        self._running: bool = False
        self._tick_count: int = 0
        self._error_count: int = 0
        self._last_signal: dict[str, Any] | None = None
        self._last_eligibility_code: str | None = None
        self._lock = threading.Lock()

    def add_callback(self, fn: Callable[[dict[str, Any]], None]) -> None:
        """Register a callback invoked on every filtered signal."""
        with self._lock:
            self._callbacks.append(fn)

    def remove_callback(self, fn: Callable[[dict[str, Any]], None]) -> None:
        with self._lock:
            self._callbacks = [c for c in self._callbacks if c is not fn]

    async def _fetch_ohlcv(self) -> pd.DataFrame | None:
        """
        Pull the latest OHLCV window from the data layer.

        Strategy (in priority order):
        1. GoldFeedManager OHLCV cache via orchestrator's gold feed
        2. MacroStore / replay engine (offline / backtest path)
        3. Return None — caller will skip the tick

        The orchestrator does not expose a get_ohlcv() method; OHLCV is
        assembled from the tick stream by the broker/data-feed layer.
        We delegate to the broker's OHLCV store when available.
        """
        try:
            # Primary: broker OHLCV store (live trading path)
            from brokers.ohlcv_store import get_ohlcv_store

            store = get_ohlcv_store()
            ohlcv = store.get(self.symbol, bars=self.min_bars + 20)
            if ohlcv is not None and len(ohlcv) >= self.min_bars:
                return ohlcv
        except Exception as exc:
            logger.debug("LiveInferenceLoop: broker OHLCV store unavailable: %s", exc)

        try:
            # Secondary: replay engine (backtest / paper trading path)
            from data_layer.orchestrator import orchestrator

            replay = orchestrator._replay
            if replay is not None and hasattr(replay, "get_ohlcv"):
                ohlcv = await asyncio.get_running_loop().run_in_executor(
                    None, replay.get_ohlcv, self.symbol, self.min_bars + 20
                )
                if ohlcv is not None and len(ohlcv) >= self.min_bars:
                    return ohlcv
        except Exception as exc:
            logger.debug("LiveInferenceLoop: replay OHLCV unavailable: %s", exc)

        return None

    async def _fetch_macro(self, ohlcv: pd.DataFrame | None = None) -> pd.DataFrame | None:
        """
        Pull macro features from MacroStore aligned to the given OHLCV index.

        Uses MacroStore.align_to_hourly() so each macro series is forward-filled
        to the hourly bars — no look-ahead bias.  Returns None when MacroStore is
        empty or unavailable; the predictor degrades gracefully without macro features.
        """
        try:
            from ml.macro_store import macro_store

            if len(macro_store) == 0:
                return None
            if ohlcv is None or ohlcv.empty:
                return None
            macro_df = macro_store.align_to_hourly(ohlcv)
            if macro_df.empty:
                return None
            return macro_df
        except Exception as exc:  # nosec B110 — optional macro features
            logger.debug("LiveInferenceLoop._fetch_macro: %s", exc)
            return None

    def _check_model_eligibility(self, ohlcv: pd.DataFrame) -> Any:
        """Apply the authoritative gate to the exact frame about to be scored."""
        from ml.model_eligibility import active_model_eligibility

        return active_model_eligibility(
            self.symbol,
            expected_path=getattr(self._predictor, "model_path", None),
            expected_timeframe_s=_frame_timeframe_seconds(ohlcv),
        )

    def _apply_signal_filter(self, signal: dict[str, Any], ohlcv: pd.DataFrame) -> dict[str, Any]:
        """
        Run SignalFilter gates and annotate the signal dict.

        Uses SignalFilter.check() (the correct public API).
        On any filter error the signal passes through with filter_reason set.
        """
        try:
            from ml.signal_filter import get_signal_filter

            sf = get_signal_filter()
            result = sf.check(
                signal=signal,
                ohlcv=ohlcv,
                symbol=self.symbol,
            )
            signal["filtered"] = result.passed
            signal["filter_reason"] = result.reason
            signal["filter_gate"] = result.gate
        except Exception as exc:
            # A safety filter that cannot run is not permission to trade.
            logger.error("LiveInferenceLoop: signal filter unavailable; blocking signal: %s", exc)
            signal["direction"] = "neutral"
            signal["probability"] = None  # refused: absent, never 0.5
            signal["confidence"] = 0.0
            signal["filtered"] = False
            signal["filter_reason"] = "filter_unavailable"
            signal["filter_gate"] = "signal_filter"
        return signal

    async def _tick(self) -> None:
        """Single inference tick: fetch → predict → filter → publish."""
        from datetime import datetime

        ohlcv = await self._fetch_ohlcv()
        if ohlcv is None or len(ohlcv) < self.min_bars:
            logger.debug(
                "LiveInferenceLoop: insufficient bars (%s) for %s",
                len(ohlcv) if ohlcv is not None else 0,
                self.symbol,
            )
            return

        try:
            from ml.daily_aggregator import ensure_daily

            model_ohlcv = ensure_daily(ohlcv, min_bars=self.min_bars)
        except Exception as exc:
            logger.error("LiveInferenceLoop: timeframe alignment failed for %s: %s", self.symbol, exc)
            return
        if model_ohlcv is None:
            logger.warning(
                "LiveInferenceLoop: refusing %s score because serving timeframe is unproven or insufficient",
                self.symbol,
            )
            return

        macro = await self._fetch_macro(model_ohlcv)

        # Observe promotion/rollback in long-lived loops without process restart.
        self._predictor = get_advanced_predictor(self.symbol)

        eligibility = self._check_model_eligibility(model_ohlcv)
        self._last_eligibility_code = eligibility.code
        if not eligibility.allowed:
            # Publish a neutral, explicitly blocked status so operators can see
            # why the loop is idle, but never call the ineligible model.
            logger.error(
                "LiveInferenceLoop: model %s is ineligible for %s (%s): %s",
                eligibility.model or getattr(self._predictor, "version", "unknown"),
                self.symbol,
                eligibility.code,
                eligibility.reason,
            )
            signal = {
                "direction": "neutral",
                "probability": None,  # refused: absent, never 0.5
                "confidence": 0.0,
                "model_version": eligibility.model or getattr(self._predictor, "version", "ineligible"),
                "bars_used": len(ohlcv),
                "last_close": float(ohlcv["close"].iloc[-1]) if "close" in ohlcv.columns else None,
                "filtered": False,
                "filter_reason": eligibility.reason,
                "filter_gate": "model_eligibility",
                "eligibility_code": eligibility.code,
            }
        else:
            try:
                signal = self._predictor.predict_signal(
                    model_ohlcv,
                    macro_df=macro,
                    symbol=self.symbol,
                    threshold_long=self.threshold_long,
                    threshold_short=self.threshold_short,
                )
            except Exception as exc:
                logger.warning("LiveInferenceLoop: predict_signal failed: %s", exc)
                self._error_count += 1
                return
            signal = self._apply_signal_filter(signal, model_ohlcv)

        signal["symbol"] = self.symbol
        signal["ts"] = datetime.now(UTC).isoformat()

        with self._lock:
            self._last_signal = signal
            self._tick_count += 1
            callbacks = list(self._callbacks)

        for cb in callbacks:
            try:
                cb(signal)
            except Exception as exc:
                logger.warning("LiveInferenceLoop: callback error: %s", exc)

        logger.info(
            "LiveInferenceLoop tick #%d: %s dir=%s prob=%s conf=%.3f filtered=%s",
            self._tick_count,
            self.symbol,
            signal.get("direction"),
            (f"{signal['probability']:.3f}" if signal.get("probability") is not None else "unmeasured"),
            signal.get("confidence", 0.0),
            signal.get("filtered"),
        )

    async def run(self) -> None:
        """Run the inference loop indefinitely until stop() is called."""
        self._running = True
        logger.info(
            "LiveInferenceLoop started: symbol=%s interval=%.0fs",
            self.symbol,
            self.interval_seconds,
        )
        while self._running:
            start = time.monotonic()
            try:
                await self._tick()
            except Exception as exc:
                logger.error("LiveInferenceLoop: unhandled tick error: %s", exc)
                self._error_count += 1
            elapsed = time.monotonic() - start
            sleep_for = max(0.0, self.interval_seconds - elapsed)
            await asyncio.sleep(sleep_for)
        logger.info("LiveInferenceLoop stopped: symbol=%s", self.symbol)

    def stop(self) -> None:
        """Signal the loop to stop after the current tick completes."""
        self._running = False

    @property
    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "symbol": self.symbol,
                "running": self._running,
                "tick_count": self._tick_count,
                "error_count": self._error_count,
                "interval_seconds": self.interval_seconds,
                "last_eligibility_code": self._last_eligibility_code,
                "last_signal": self._last_signal,
            }
