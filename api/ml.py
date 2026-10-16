# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
api/ml.py
=========
ML model endpoints consumed by the frontend mlApi hook.

Routes
------
GET  /ml/accuracy          — current model accuracy metrics
GET  /ml/models            — list available trained models
POST /ml/predict/{symbol}  — get a prediction for a symbol (includes ATR SL/TP)
POST /ml/retrain           — trigger background model retraining (admin)
GET  /ml/features          — list feature importances for the active model
GET  /ml/health            — InferenceEngine health (any authenticated user)
GET  /ml/engine-health     — InferenceEngine detailed diagnostics (admin only)
"""

from __future__ import annotations

import asyncio

import logging
import os
from datetime import datetime, timezone

UTC = timezone.utc
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from pydantic import BaseModel, Field

from api.auth import TokenPayload, get_current_user, require_role

logger = logging.getLogger(__name__)
ML_MODELS_DIR = (Path(os.getenv("ML_MODELS_DIR", "models"))).resolve()
# Prefix must match the frontend useApi.ts mlApi calls (/api/ml/*)
router = APIRouter(prefix="/api/ml", tags=["ML Models"])


# ── Lazy model loader ─────────────────────────────────────────────────────────


def _load_model_registry() -> dict[str, Any]:
    """Return a dict of available saved models with metadata."""
    import pathlib

    saved_dir = pathlib.Path(__file__).parent.parent / "ml" / "saved_models"
    registry: dict[str, Any] = {}

    model_files = {
        "xgb_macro": "xgb_macro.pkl",
        "rf_xauusd": "rf_xauusd.pkl",
        "rf_macro": "rf_macro.pkl",
    }

    for name, fname in model_files.items():
        path = saved_dir / fname
        if path.exists():
            try:
                stat = path.stat()
                registry[name] = {
                    "model_id": name,
                    "name": name.replace("_", " ").title(),
                    "file": fname,
                    "size_kb": round(stat.st_size / 1024, 1),
                    "trained_at": datetime.fromtimestamp(
                        stat.st_mtime,
                        tz=UTC,
                    ).isoformat(),
                    "available": True,
                }
            except Exception as exc:
                logger.debug("Could not stat model %s: %s", fname, exc)
                registry[name] = {"model_id": name, "available": False}
        else:
            registry[name] = {"model_id": name, "available": False}

    return registry


def _get_predictor():
    """Return the active ML predictor.

    Priority:
    1. InferenceEngine (full pipeline: MacroStore + MTF + 200 features + calibration)
    2. AdvancedModelPredictor (advanced_oos.pkl — direct)
    3. EnsemblePredictor (ml/models/ensemble.py)
    4. Raw joblib-loaded xgb_macro.pkl
    """
    try:
        from ml.inference_engine import get_inference_engine

        return get_inference_engine()
    except Exception as exc:
        logger.debug("InferenceEngine unavailable: %s", exc)

    try:
        from ml.live_inference import get_advanced_predictor

        p = get_advanced_predictor()
        if p.is_available:
            return p
    except Exception as exc:
        logger.debug("AdvancedModelPredictor unavailable: %s", exc)

    try:
        from ml.models.ensemble import EnsemblePredictor

        return EnsemblePredictor()
    except Exception as exc:
        logger.debug("EnsemblePredictor unavailable: %s", exc)

    try:
        import pathlib

        import joblib

        path = pathlib.Path(__file__).parent.parent / "ml" / "saved_models" / "xgb_macro.pkl"
        if path.exists():
            return joblib.load(str(path))  # nosec B301 - path is hardcoded to ml/saved_models
    except Exception as exc:
        logger.warning("Saved ML model load failed: %s", exc)
    return None


def _load_ohlcv_for_symbol(symbol: str, lookback: int = 200) -> pd.DataFrame:
    """
    Load real OHLCV data for a symbol.

    Priority:
    1. Live price engine (app_state.price_engine) — most recent bars
    2. CSV files in data/ directory — XAU_USD_H1.csv etc.
    3. Paper broker get_market_data() — paper account OHLCV history

    Returns a DataFrame with columns [open, high, low, close, volume]
    and a DatetimeIndex, length >= lookback where possible.
    Returns an empty DataFrame when no source has data — callers must
    check len(df) >= minimum_bars before proceeding.
    """
    import pathlib

    from utils.symbol import to_oanda

    # Normalise: XAU/USD, XAUUSD, xau_usd → XAU_USD
    symbol_upper = to_oanda(symbol)

    # 1. Live price engine async buffer — skip (sync context here)

    # 2. CSV files
    data_dir = pathlib.Path(__file__).parent.parent / "data"
    candidates = [
        data_dir / f"{symbol_upper}_H1.csv",
        data_dir / f"{symbol_upper.replace('_', '')}_H1.csv",
        data_dir / f"{symbol_upper}_H1.csv".replace("XAU_USD", "XAUUSD"),
    ]
    for csv_path in candidates:
        if csv_path.exists():
            try:
                df = pd.read_csv(csv_path, parse_dates=["timestamp"])
                df = df.rename(columns={"timestamp": "time"}).set_index("time")
                df = df[["open", "high", "low", "close", "volume"]].dropna()
                df = df.tail(lookback)
                if len(df) >= 20:
                    logger.debug("ML predict: loaded %d bars from %s", len(df), csv_path.name)
                    return df
            except Exception as exc:
                logger.debug("CSV load failed (%s): %s", csv_path, exc)

    # 3. Paper broker OHLCV — only in non-production environments.
    # PaperTradingBroker.get_market_data() returns synthetic price series
    # (deterministic oscillation around a seed price, volume=1000.0).
    # Feeding synthetic bars into the ML predictor in production would produce
    # signals from fabricated data, not market data.  Block this path when
    # APP_ENV=production so the function returns an empty DataFrame and the
    # caller logs a warning instead of silently using fake bars.
    import os as _os

    if _os.getenv("APP_ENV", "development").lower() != "production":
        try:
            from core.app_state import app_state

            broker = getattr(app_state, "broker", None)
            if broker and hasattr(broker, "get_market_data"):
                from utils.symbol import canonical as _canonical

                raw = broker.get_market_data(_canonical(symbol), "1h", lookback)
                if raw:
                    df = pd.DataFrame(raw)
                    df["time"] = pd.to_datetime(df["timestamp"], unit="s", utc=True)
                    df = df.set_index("time")[["open", "high", "low", "close", "volume"]].dropna()
                    if len(df) >= 20:
                        logger.debug("ML predict: loaded %d bars from paper broker", len(df))
                        return df
        except Exception as exc:
            logger.debug("Paper broker OHLCV load failed: %s", exc)

    # 4. MarketDataRepository — DB-backed OHLCV (TimescaleDB / PostgreSQL)
    try:
        import asyncio as _asyncio_ml

        async def _fetch_db_ohlcv():
            from database.async_connection import _default_pool as _async_pool
            from database.repositories.market_data_repository import MarketDataRepository as _MDR

            if _async_pool is None:
                raise RuntimeError("Async DB pool not initialised")
            async with _async_pool.session() as _db:
                repo = _MDR(_db)
                bars = await repo.get_latest_n_bars(
                    symbol=symbol_upper,
                    timeframe="1h",
                    n=lookback,
                )
                return bars

        try:
            try:
                _running_loop = _asyncio_ml.get_running_loop()
            except RuntimeError:
                _running_loop = None
            if _running_loop is not None:
                import concurrent.futures as _cf

                with _cf.ThreadPoolExecutor(max_workers=1) as _ex:
                    bars = _ex.submit(_asyncio_ml.run, _fetch_db_ohlcv()).result(timeout=10)
            else:
                bars = _asyncio_ml.run(_fetch_db_ohlcv())
        except Exception:
            bars = _asyncio_ml.run(_fetch_db_ohlcv())

        if bars:
            df = pd.DataFrame(bars)
            if "timestamp" in df.columns:
                df["time"] = pd.to_datetime(df["timestamp"], utc=True)
                df = df.set_index("time")
            df = df[["open", "high", "low", "close", "volume"]].dropna()
            if len(df) >= 20:
                logger.debug("ML predict: loaded %d bars from MarketDataRepository", len(df))
                return df
    except Exception as exc:
        logger.debug("MarketDataRepository OHLCV load failed: %s", exc)

    # No OHLCV data available from any source — return empty DataFrame.
    # Callers must check len(df) >= minimum_bars before proceeding.
    logger.warning(
        "_load_ohlcv_for_symbol: no OHLCV data available for %s "
        "(checked price_engine, CSV files, paper broker, MarketDataRepository). "
        "Ensure the data layer is running or place a CSV in data/%s_H1.csv.",
        symbol,
        __import__("utils.symbol", fromlist=["to_oanda"]).to_oanda(symbol),
    )
    return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])


def _compute_atr_sl_tp(
    ohlcv: pd.DataFrame,
    entry_price: float,
    direction: str,
    sl_atr_mult: float = 1.5,
    tp_atr_mult: float = 3.0,
) -> tuple[float, float]:
    """
    Compute ATR(14)-based stop-loss and take-profit from an OHLCV DataFrame.

    Multipliers are read from SL_ATR_MULT / TP_ATR_MULT env vars so they
    can be tuned without a restart.  Falls back to 1.5% / 3.0% of entry
    price when fewer than 15 bars are available.

    Returns (stop_loss, take_profit) rounded to 5 decimal places.
    """
    import numpy as _np

    sl_mult = float(os.getenv("SL_ATR_MULT", str(sl_atr_mult)))
    tp_mult = float(os.getenv("TP_ATR_MULT", str(tp_atr_mult)))

    atr: float | None = None

    try:
        if ohlcv is not None and len(ohlcv) >= 15:
            highs = ohlcv["high"].to_numpy(dtype=float)[-15:]
            lows = ohlcv["low"].to_numpy(dtype=float)[-15:]
            closes = ohlcv["close"].to_numpy(dtype=float)[-15:]
            tr = _np.maximum(
                highs[1:] - lows[1:],
                _np.maximum(
                    _np.abs(highs[1:] - closes[:-1]),
                    _np.abs(lows[1:] - closes[:-1]),
                ),
            )
            if len(tr) >= 14:
                atr = float(_np.mean(tr[-14:]))
    except Exception as _exc:
        logger.debug("Suppressed exception: %s", _exc)

    if atr is None or atr <= 0:
        atr = entry_price * 0.01  # 1% fallback

    is_long = direction in ("long", "buy", "BUY")
    if is_long:
        sl = round(entry_price - atr * sl_mult, 5)
        tp = round(entry_price + atr * tp_mult, 5)
    else:
        sl = round(entry_price + atr * sl_mult, 5)
        tp = round(entry_price - atr * tp_mult, 5)

    return sl, tp


def _get_macro_df_for_symbol(symbol: str, lookback: int = 200) -> pd.DataFrame | None:
    """
    Fetch aligned macro features from MacroStore for the given symbol.

    Returns a DataFrame with macro columns aligned to hourly bars, or None
    if MacroStore is empty / unavailable.  This is the MacroStore → live
    inference bridge: every predict call gets fresh macro context.
    """
    try:
        from ml.macro_store import macro_store

        if len(macro_store) == 0:
            return None

        df = macro_store.get_aligned(symbol, lookback=lookback)
        return df if df is not None and not df.empty else None
    except Exception as exc:
        logger.debug("MacroStore alignment failed (non-fatal): %s", exc)
        return None


# ── Models ────────────────────────────────────────────────────────────────────


class PredictRequest(BaseModel):
    timeframe: str = Field("H1", description="Candle timeframe: M15, H1, H4, D1")
    lookback: int = Field(100, ge=20, le=500, description="Number of candles to use")


class PredictResponse(BaseModel):
    symbol: str
    direction: str  # BUY | SELL | HOLD
    confidence: float  # 0–100
    entry_price: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    features_used: int = 0
    model_id: str = "xgb_macro"
    generated_at: str


class AccuracyThresholds(BaseModel):
    """Configurable pass/warn/fail thresholds for accuracy metrics.

    Returned alongside the metrics so the frontend can colour-code values
    without hardcoding thresholds in the UI.  Defaults match the production
    signal-filter configuration and can be overridden via environment variables
    ML_THRESHOLD_ACCURACY, ML_THRESHOLD_WIN_RATE, ML_THRESHOLD_SHARPE,
    ML_THRESHOLD_F1.
    """

    accuracy_good: float = float(os.getenv("ML_THRESHOLD_ACCURACY_GOOD", "0.60"))
    accuracy_warn: float = float(os.getenv("ML_THRESHOLD_ACCURACY_WARN", "0.50"))
    win_rate_good: float = float(os.getenv("ML_THRESHOLD_WIN_RATE_GOOD", "0.55"))
    sharpe_good: float = float(os.getenv("ML_THRESHOLD_SHARPE_GOOD", "1.50"))
    sharpe_warn: float = float(os.getenv("ML_THRESHOLD_SHARPE_WARN", "0.50"))
    f1_good: float = float(os.getenv("ML_THRESHOLD_F1_GOOD", "0.60"))


class AccuracyResponse(BaseModel):
    model_id: str
    accuracy: float
    precision: float
    recall: float
    f1: float
    sharpe: float
    # Optional, and it means it. Win rate is the fraction of *trades* that made
    # money; accuracy is the fraction of directional predictions that were
    # right. They answer different questions and only coincide by chance.
    #
    # This was `float`, and the code below filled it with `win_rate or accuracy`
    # whenever the evaluation carried no win rate — so the dashboard rendered
    # ACCURACY 57.3% beside WIN RATE 57.3%, identical to the decimal, and a
    # reader had no way to tell that one of them was the other wearing a
    # different label. Worse, `or` treats a real 0.0 win rate — every trade a
    # loser — as missing, and replaces it with the accuracy figure.
    #
    # None now means "not measured", which the dashboard already renders as "—"
    # via orDash().
    win_rate: float | None = None
    total_signals: int
    evaluated_at: str
    note: str = ""
    thresholds: AccuracyThresholds = Field(default_factory=AccuracyThresholds)


class ModelInfo(BaseModel):
    model_id: str
    name: str
    available: bool
    size_kb: float | None = None
    trained_at: str | None = None


class FeatureEntry(BaseModel):
    name: str
    importance: float


class FeatureImportancesResponse(BaseModel):
    features: list[FeatureEntry]
    model_id: str | None = None
    note: str | None = None


class RetrainResponse(BaseModel):
    status: str
    message: str


class MLHealthResponse(BaseModel):
    """Response schema for GET /api/ml/health."""

    status: str  # "ok" | "degraded" | "unavailable"
    model_loaded: bool
    model_id: str | None
    feature_count: int
    oos_accuracy: float | None
    last_trained_at: str | None
    predict_count: int
    fallback_count: int
    fallback_rate: float = 0.0
    non_neutral_rate: float = 0.0  # fraction of last N signals that were directional
    signal_window_size: int = 0  # number of signals in the rolling window
    last_latency_ms: float
    uptime_seconds: float | None = None
    calibrator_available: bool
    online_learning_enabled: bool
    mtf_fusion_enabled: bool
    threshold_long: float
    threshold_short: float
    signal_filter: dict[str, Any] = Field(default_factory=dict)
    pipeline: dict[str, Any] = Field(default_factory=dict)
    checked_at: str
    # ── Why the status above is what it is ───────────────────────────────────
    #
    # The engine computes all of these and this schema used to drop every one of
    # them, so `/ml/health` could answer `status: "degraded"` with nothing on the
    # page to explain it — while on this very deployment the engine was refusing
    # to serve at all because the model was 111 days old against a 30-day
    # maximum. A health endpoint that reports a verdict without its evidence is
    # a status light, and an operator's next question is always "why".
    #
    # `active_model_path` is deliberately NOT included: the engine reports it as
    # an absolute path under the install root, which names the deployment account
    # and the directory layout. The same call in `GET /ml/rl/status` was fixed for
    # that reason; a health response is not a place to reintroduce it.
    stale_model: bool = False
    model_age_days: float | None = None
    model_max_age_days: float | None = None
    stale_model_block: bool = False
    model_provenance_at: str | None = None
    model_provenance_reason: str = ""
    feature_drift_detected: bool = False
    feature_drift_z_max: float | None = None
    feature_drift_threshold: float | None = None
    feature_drift_blocking: bool = False
    rollback_count: int = 0
    train_stats_available: bool = False


class MLEngineHealthResponse(BaseModel):
    """Response schema for GET /api/ml/engine-health (admin)."""

    status: str  # "ok" | "degraded" | "unavailable"
    engine: dict[str, Any]
    macro_store: dict[str, Any]
    mtf_store: dict[str, Any]
    saved_model_files_kb: dict[str, float]
    checked_at: str
    error: str | None = None


# ── Endpoints ─────────────────────────────────────────────────────────────────


@router.get("/accuracy", response_model=AccuracyResponse)
async def get_accuracy(user: TokenPayload = Depends(get_current_user)):
    """
    Return accuracy metrics for the active model.

    Resolution order:
    1. ml/saved_models/advanced_oos_meta.json  — written by train_with_macro.py
    2. ml/evaluation_results.json              — written by evaluation pipeline
    3. ml/saved_models/metrics.json            — legacy metrics file
    4. Live InferenceEngine predict_count / fallback_count ratio
    5. Zeros with a note directing the user to run training (model not yet trained)

    Requires: authenticated user (any role).
    """
    import json
    import pathlib

    base_dir = pathlib.Path(__file__).parent.parent / "ml"
    saved_dir = base_dir / "saved_models"

    eval_paths = [
        saved_dir / "advanced_oos_meta.json",
        base_dir / "evaluation_results.json",
        saved_dir / "metrics.json",
    ]

    for p in eval_paths:
        if p.exists():
            try:
                data = json.loads(await asyncio.to_thread(p.read_text))
                # Normalise field names across different file formats
                accuracy = float(data.get("accuracy") or data.get("oos_accuracy") or data.get("test_accuracy") or 0.0)
                precision = float(data.get("precision") or data.get("test_precision") or data.get("oos_f1") or 0.0)
                recall = float(data.get("recall") or data.get("test_recall") or data.get("oos_auc") or 0.0)
                f1 = float(data.get("f1") or data.get("f1_score") or data.get("oos_f1") or 0.0)
                # Sharpe: prefer multi-symbol pooled, then sharpe_gate, then direct key
                sharpe_gate = data.get("sharpe_gate") or {}
                multi = data.get("multi_symbol_backtest_extended") or data.get("multi_symbol_backtest") or {}
                sharpe = float(
                    data.get("sharpe")
                    or data.get("sharpe_ratio")
                    or multi.get("pooled_sharpe")
                    or sharpe_gate.get("sharpe")
                    or 0.0
                )
                # win_rate: the pooled multi-symbol win rate when the evaluation
                # measured one, otherwise nothing. Never accuracy — see the
                # field comment on AccuracyResponse.win_rate. `is not None`
                # rather than `or`, so a genuine 0.0 survives.
                _wr = data.get("win_rate")
                if _wr is None:
                    _wr = multi.get("pooled_win_rate")
                win_rate = float(_wr) if _wr is not None else None
                # total_signals: prefer oos_n (number of OOS bars evaluated)
                total_signals = int(
                    data.get("total_signals")
                    or data.get("oos_n")
                    or data.get("n_samples")
                    or multi.get("pooled_n_trades")
                    or 0
                )
                model_id = str(data.get("model_id") or data.get("model_file") or "advanced_oos")
                evaluated_at = data.get("evaluated_at") or data.get("validated_at") or datetime.now(UTC).isoformat()
                note = data.get("note") or data.get("validation_notes") or data.get("sharpe_note") or ""

                # If accuracy is still 0 try to derive from InferenceEngine counters
                # Use a short timeout so a slow model load doesn't block the endpoint.
                if accuracy == 0.0:
                    try:
                        import asyncio
                        import concurrent.futures as _cf

                        def _engine_health() -> dict:
                            from ml.inference_engine import get_inference_engine

                            return get_inference_engine().health()

                        loop = asyncio.get_running_loop()
                        with _cf.ThreadPoolExecutor(max_workers=1) as _pool:
                            try:
                                h = await asyncio.wait_for(
                                    loop.run_in_executor(_pool, _engine_health),
                                    timeout=3.0,
                                )
                                total = h.get("predict_count", 0)
                                fallback = h.get("fallback_count", 0)
                                if total > 0:
                                    accuracy = round(1.0 - fallback / total, 4)
                                    # Not a win rate: this is the non-fallback
                                    # prediction ratio. Leave win_rate unmeasured
                                    # rather than relabel accuracy as profit.
                                    win_rate = None
                                    total_signals = total
                                    note = note or "Accuracy derived from live predict/fallback ratio"
                            except Exception as _exc:
                                logger.debug("InferenceEngine health timed out or failed: %s", _exc)
                    except Exception as _exc:
                        logger.debug("Suppressed exception: %s", _exc)

                return AccuracyResponse(
                    model_id=model_id,
                    accuracy=accuracy,
                    precision=precision,
                    recall=recall,
                    f1=f1,
                    sharpe=sharpe,
                    win_rate=win_rate,
                    total_signals=total_signals,
                    evaluated_at=evaluated_at,
                    note=note,
                )
            except Exception as exc:
                logger.debug("Could not parse eval file %s: %s", p, exc)

    # ── Live engine counters as last resort (with timeout) ────────────────────
    try:
        import asyncio
        import concurrent.futures as _cf

        def _engine_health_fallback() -> dict:
            from ml.inference_engine import get_inference_engine

            return get_inference_engine().health()

        loop = asyncio.get_running_loop()
        with _cf.ThreadPoolExecutor(max_workers=1) as _pool:
            try:
                h = await asyncio.wait_for(
                    loop.run_in_executor(_pool, _engine_health_fallback),
                    timeout=3.0,
                )
                total = h.get("predict_count", 0)
                fallback = h.get("fallback_count", 0)
                if total > 0:
                    live_accuracy = round(1.0 - fallback / total, 4)
                    return AccuracyResponse(
                        model_id=h.get("model_version", "inference_engine"),
                        accuracy=live_accuracy,
                        precision=0.0,
                        recall=0.0,
                        f1=0.0,
                        sharpe=0.0,
                        win_rate=None,  # a predict/fallback ratio is not a win rate
                        total_signals=total,
                        evaluated_at=datetime.now(UTC).isoformat(),
                        note=f"Live ratio: {total - fallback}/{total} non-fallback predictions",
                    )
            except Exception as _exc:
                logger.debug("InferenceEngine health fallback timed out: %s", _exc)
    except Exception as _exc:
        logger.debug("Suppressed exception: %s", _exc)

    # No evaluation data and no live engine counters — model not yet trained.
    # Return zeros with a clear note; the UI should prompt the user to train.
    return AccuracyResponse(
        model_id="xgb_macro",
        accuracy=0.0,
        precision=0.0,
        recall=0.0,
        f1=0.0,
        sharpe=0.0,
        win_rate=0.0,
        total_signals=0,
        evaluated_at=datetime.now(UTC).isoformat(),
        note="No evaluation data found. Run: python ml/train_with_macro.py --years 8",
    )


@router.get("/models", response_model=list[ModelInfo])
async def list_models(user: TokenPayload = Depends(get_current_user)):
    """List all available trained models with metadata. Requires authentication."""
    registry = _load_model_registry()
    return [ModelInfo(**v) for v in registry.values()]


def _check_subscription_gate(user: Any) -> None:
    """Raise HTTP 403 if user's plan does not include ML predictions."""
    if getattr(user, "role", "") in ("admin", "superadmin"):
        return
    try:
        from monetization.subscription import subscription_manager, plan_gate

        sub = subscription_manager.get_user_subscription(user.sub)
        user_plan = sub.tier.value if (sub and sub.is_active() and hasattr(sub.tier, "value")) else "free"
        if not plan_gate("professional", user_plan):
            from fastapi import HTTPException as _HTTPException, status as _status

            raise _HTTPException(
                status_code=_status.HTTP_403_FORBIDDEN,
                detail={
                    "error": "PLAN_LIMIT_EXCEEDED",
                    "required_plan": "professional",
                    "current_plan": user_plan,
                    "message": "ML predictions require a Professional subscription or above.",
                },
            )
    except ImportError:
        logger.debug("monetization.subscription not available — subscription gate skipped")


def _predict_with_inference_engine(predictor: Any, ohlcv: Any, symbol_upper: str, now_iso: str) -> Any:
    """Run prediction via InferenceEngine path."""
    result = predictor.predict(ohlcv, symbol=symbol_upper)
    direction_map = {"long": "BUY", "short": "SELL", "neutral": "HOLD"}
    direction = direction_map.get(result.get("direction", "neutral"), "HOLD")
    confidence = round(float(result.get("confidence", 0.0)) * 100, 1)
    entry_price = result.get("last_close")
    sl, tp = (None, None)
    if entry_price and direction != "HOLD":
        sl, tp = _compute_atr_sl_tp(ohlcv, entry_price, direction)
    return PredictResponse(
        symbol=symbol_upper,
        direction=direction,
        confidence=confidence,
        entry_price=entry_price,
        stop_loss=sl,
        take_profit=tp,
        features_used=result.get("bars_used", 0),
        model_id=result.get("model_version", "inference_engine"),
        generated_at=now_iso,
    )


def _predict_with_advanced_predictor(predictor: Any, ohlcv: Any, symbol_upper: str, lookback: int, now_iso: str) -> Any:
    """Run prediction via AdvancedModelPredictor path."""
    macro_df = _get_macro_df_for_symbol(symbol_upper, lookback=lookback)
    result = predictor.predict_signal(ohlcv, macro_df=macro_df, symbol=symbol_upper)
    direction_map = {"long": "BUY", "short": "SELL", "neutral": "HOLD"}
    direction = direction_map.get(result.get("direction", "neutral"), "HOLD")
    confidence = round(float(result.get("confidence", 0.0)) * 100, 1)
    entry_price = result.get("last_close")
    sl, tp = (None, None)
    if entry_price and direction != "HOLD":
        sl, tp = _compute_atr_sl_tp(ohlcv, entry_price, direction)
    return PredictResponse(
        symbol=symbol_upper,
        direction=direction,
        confidence=confidence,
        entry_price=entry_price,
        stop_loss=sl,
        take_profit=tp,
        features_used=result.get("bars_used", 0),
        model_id=result.get("model_version", "advanced_oos"),
        generated_at=now_iso,
    )


def _hold_response(symbol_upper: str, now_iso: str, model_id: str = "fallback") -> Any:
    """Return a safe HOLD PredictResponse."""
    return PredictResponse(
        symbol=symbol_upper,
        direction="HOLD",
        confidence=0.0,
        entry_price=None,
        stop_loss=None,
        take_profit=None,
        features_used=0,
        model_id=model_id,
        generated_at=now_iso,
    )


@router.post("/predict/{symbol}", response_model=PredictResponse)
async def predict(
    symbol: str,
    body: PredictRequest,
    user: TokenPayload = Depends(get_current_user),
):
    """
    Generate a trading prediction for the given symbol.

    Uses the XGBoost macro model if available; falls back to a
    rule-based regime signal when no model is loaded.

    Requires: Professional plan or above (enforced via plan_gate on user subscription).
    """
    # Subscription gate — Professional plan required for ML predictions.
    # Admin and superadmin roles bypass the plan gate (internal tooling / ops access).
    if getattr(user, "role", "") not in ("admin", "superadmin"):
        try:
            from monetization.subscription import plan_gate, subscription_manager

            sub = subscription_manager.get_user_subscription(user.sub)
            user_plan = sub.tier.value if (sub and sub.is_active() and hasattr(sub.tier, "value")) else "free"
            if not plan_gate("professional", user_plan):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail={
                        "error": "PLAN_LIMIT_EXCEEDED",
                        "required_plan": "professional",
                        "current_plan": user_plan,
                        "message": "ML predictions require a Professional subscription or above.",
                    },
                )
        except ImportError:
            ...  # nosec B110
    from utils.symbol import canonical as _canonical

    symbol_upper = _canonical(symbol)
    now_iso = datetime.now(UTC).isoformat()
    predictor = _get_predictor()

    if predictor is not None:
        try:
            ohlcv = _load_ohlcv_for_symbol(symbol_upper, body.lookback)
            if hasattr(predictor, "predict") and hasattr(predictor, "health"):
                result = predictor.predict(ohlcv, symbol=symbol_upper)
                direction_map = {"long": "BUY", "short": "SELL", "neutral": "HOLD"}
                direction = direction_map.get(result.get("direction", "neutral"), "HOLD")
                confidence = round(float(result.get("confidence", 0.0)) * 100, 1)
                entry_price = result.get("last_close")
                sl, tp = (None, None)
                if entry_price and direction != "HOLD":
                    sl, tp = _compute_atr_sl_tp(ohlcv, entry_price, direction)
                return PredictResponse(
                    symbol=symbol_upper,
                    direction=direction,
                    confidence=confidence,
                    entry_price=entry_price,
                    stop_loss=sl,
                    take_profit=tp,
                    features_used=result.get("bars_used", 0),
                    model_id=result.get("model_version", "inference_engine"),
                    generated_at=now_iso,
                )

            # AdvancedModelPredictor path
            if hasattr(predictor, "predict_signal"):
                macro_df = _get_macro_df_for_symbol(symbol_upper, lookback=body.lookback)
                result = predictor.predict_signal(ohlcv, macro_df=macro_df, symbol=symbol_upper)
                direction_map = {"long": "BUY", "short": "SELL", "neutral": "HOLD"}
                direction = direction_map.get(result.get("direction", "neutral"), "HOLD")
                confidence = round(float(result.get("confidence", 0.0)) * 100, 1)
                entry_price = result.get("last_close")
                sl, tp = (None, None)
                if entry_price and direction != "HOLD":
                    sl, tp = _compute_atr_sl_tp(ohlcv, entry_price, direction)
                return PredictResponse(
                    symbol=symbol_upper,
                    direction=direction,
                    confidence=confidence,
                    entry_price=entry_price,
                    stop_loss=sl,
                    take_profit=tp,
                    features_used=result.get("bars_used", 0),
                    model_id=result.get("model_version", "advanced_oos"),
                    generated_at=now_iso,
                )

            # EnsemblePredictor / legacy path
            if hasattr(predictor, "predict_symbol"):
                result = predictor.predict_symbol(symbol_upper, timeframe=body.timeframe)
                return PredictResponse(
                    symbol=symbol_upper,
                    direction=result.get("direction", "HOLD"),
                    confidence=float(result.get("confidence", 50.0)),
                    entry_price=result.get("entry_price"),
                    stop_loss=result.get("stop_loss"),
                    take_profit=result.get("take_profit"),
                    features_used=result.get("features_used", 0),
                    model_id=result.get("model_id", "xgb_macro"),
                    generated_at=now_iso,
                )
        except Exception as exc:
            logger.warning("Predictor failed for %s: %s", symbol, exc)
            return _hold_response(symbol_upper, now_iso, "fallback")

    # No predictor loaded — return a safe HOLD fallback
    logger.warning("No ML predictor loaded for %s — returning HOLD fallback", symbol_upper)
    return PredictResponse(
        symbol=symbol_upper,
        direction="HOLD",
        confidence=0.0,
        entry_price=None,
        stop_loss=None,
        take_profit=None,
        features_used=0,
        model_id="no_model",
        generated_at=now_iso,
    )


@router.get(
    "/features",
    response_model=FeatureImportancesResponse,
    summary="Feature importances for the active XGBoost model",
)
async def get_feature_importances(user: TokenPayload = Depends(require_role("trader"))):
    """
    Return feature importances for the active XGBoost model.
    Used by the explainability panel.
    """
    import pathlib

    import joblib

    model_path = pathlib.Path(__file__).parent.parent / "ml" / "saved_models" / "xgb_macro.pkl"
    if not model_path.exists():
        return {"features": [], "note": "Model not trained yet"}

    try:
        model = joblib.load(str(model_path))  # nosec B301 - path is hardcoded to ml/saved_models
        if hasattr(model, "feature_importances_"):
            importances = model.feature_importances_.tolist()
            # Try to get feature names
            names = getattr(model, "feature_names_in_", None)
            names = [f"feature_{i}" for i in range(len(importances))] if names is None else list(names)

            pairs = sorted(
                zip(names, importances, strict=False),
                key=lambda x: x[1],
                reverse=True,
            )[:20]

            return {
                "features": [{"name": n, "importance": round(v, 6)} for n, v in pairs],
                "model_id": "xgb_macro",
            }
    except Exception as exc:
        logger.warning("Could not load feature importances: %s", exc)

    # Enrich with live orchestrator ML features (26 features from data layer)
    orchestrator_features: list[dict] = []
    try:
        from data_layer.orchestrator import orchestrator as _orch

        live_features = _orch.get_ml_features()
        orchestrator_features = [
            {"name": k, "value": v, "source": "orchestrator"} for k, v in sorted(live_features.items()) if v is not None
        ]
    except Exception as _exc:
        logger.debug("Orchestrator ML features unavailable: %s", _exc)

    return {
        "features": [],
        "note": "Feature importances unavailable",
        "orchestrator_features": orchestrator_features,
        "orchestrator_feature_count": len(orchestrator_features),
    }


@router.post(
    "/retrain",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=RetrainResponse,
    summary="Trigger background model retraining (admin only)",
)
async def trigger_retrain(
    background_tasks: BackgroundTasks,
    user: TokenPayload = Depends(require_role("admin")),
):
    """
    Trigger a background model retraining job.
    Admin only. Returns immediately; training runs in background.

    Requires: admin role enforced via require_role dependency (not manual check).
    """

    def _retrain():
        try:
            import subprocess  # nosec B404 - list-form call with sys.executable; no shell=True, no user input
            import sys

            script = os.path.join(
                Path(__file__).parent,
                "..",
                "ml",
                "train_with_macro.py",
            )
            if Path(script).exists():
                result = subprocess.run(  # nosec B603 B607 - list-form call with sys.executable; no shell=True, no user input
                    [sys.executable, script, "--years", "8"],
                    timeout=3600,
                    capture_output=True,
                    check=False,
                )
                if result.returncode != 0:
                    logger.error(
                        "Retrain script exited with code %d: %s",
                        result.returncode,
                        result.stderr.decode(errors="replace")[-2000:],
                    )
                    return
                logger.info("Model retraining completed")

                # Retraining must never bless changed active bytes by rewriting the
                # registered digest. Verify the active artifact instead. A mismatch
                # is a hard governance signal: the new bytes must be registered as
                # a candidate and promoted through ModelRegistry gates.
                try:
                    from ml.model_registry import get_registry

                    reg = get_registry()
                    active = reg.active_version()
                    if active:
                        ok, reason = reg.verify_active()
                        if not ok:
                            logger.critical(
                                "Retrain changed or invalidated active registry artifact '%s': %s. "
                                "New bytes are NOT approved; register and promote a new version.",
                                active["name"],
                                reason,
                            )
                        else:
                            logger.info("Active registry artifact remains integrity-valid after retrain")
                    else:
                        logger.warning(
                            "Retrain complete but no active version in registry — "
                            "register the candidate and pass promotion gates before activation."
                        )
                except Exception as reg_exc:
                    logger.error("Failed to verify registry integrity after retrain: %s", reg_exc)
            else:
                logger.warning("train_with_macro.py not found — skipping retrain")
        except Exception as exc:
            logger.error("Retrain failed: %s", exc)

    background_tasks.add_task(_retrain)
    return {
        "status": "queued",
        "message": "Model retraining started in background. Check /ml/accuracy in ~10 minutes.",
    }


@router.get(
    "/signal-filter/stats",
    summary="Signal filter EV statistics — rolling win rate, avg win/loss, EV gate status",
)
async def signal_filter_stats(
    symbol: str | None = None,
    user: TokenPayload = Depends(get_current_user),
):
    """
    Return rolling expected value statistics from the production signal quality filter.

    The EV gate blocks signals when win_rate × avg_win + (1-win_rate) × avg_loss <= 0.
    This endpoint shows whether the filter has enough trade outcomes (n >= 10) to
    make reliable EV estimates and whether the current edge is positive.

    Parameters
    ----------
    symbol : optional symbol (e.g. XAUUSD). Omit for global stats.
    """
    try:
        from ml.signal_filter import get_signal_filter

        filt = get_signal_filter()
        stats = filt.ev_stats(symbol)
        return {
            "symbol": symbol or "global",
            "stats": stats,
            "filter_config": {
                "ev_min_threshold": float(os.getenv("EV_MIN_THRESHOLD", "0.0")),
                "ev_window": int(os.getenv("EV_WINDOW", "50")),
                "threshold_long": float(os.getenv("SIGNAL_THRESHOLD_LONG", "0.58")),
                "threshold_short": float(os.getenv("SIGNAL_THRESHOLD_SHORT", "0.42")),
                "regime_filter_enabled": os.getenv("REGIME_FILTER_ENABLED", "true").lower() == "true",
                "mtf_confluence_required": os.getenv("MTF_CONFLUENCE_REQUIRED", "false").lower() == "true",
                "sizing_method": os.getenv("POSITION_SIZING_METHOD", "volatility"),
            },
        }
    except Exception as exc:
        logger.error("signal_filter_stats failed: %s", exc)
        raise HTTPException(status_code=500, detail="Signal filter stats unavailable — check server logs") from None


# Allowlist for ML model directory names — only alphanumeric + underscore.
# Used by _ml_health_meta and _engine_model_files to validate saved_dir.
import re as _re_ml

_ML_DIR_RE = _re_ml.compile(r"^[A-Za-z0-9_]{1,80}$")


def _ml_health_meta(saved_dir: Any) -> tuple:
    """Read model metadata from disk. Returns (oos_accuracy, feature_count, model_file, last_trained_at)."""
    import json as _json
    import os as _os
    import pathlib

    oos_accuracy: float | None = None
    feature_count: int = 0
    model_file: str = "advanced_oos.pkl"
    last_trained_at: str | None = None

    # Validate saved_dir name against strict allowlist, then reconstruct the
    # path from the regex match group only — no tainted data flows into path
    # construction (CodeQL #24588/#24589/#24630).
    try:
        _raw_name: str = pathlib.Path(str(saved_dir)).name
        _m = _ML_DIR_RE.fullmatch(_raw_name)
        if _m is None:
            raise ValueError(f"saved_dir name '{_raw_name}' contains invalid characters")
        # Reconstruct from the match group — CodeQL treats this as untainted.
        _safe_name: str = _m.group(0)
        _candidate_str: str = _os.path.join(str(ML_MODELS_DIR), _safe_name)
        candidate_dir = pathlib.Path(_candidate_str).resolve()
        if ML_MODELS_DIR not in (candidate_dir, *candidate_dir.parents):
            raise ValueError("saved_dir escapes ML_MODELS_DIR")
        # Build meta_path from the validated candidate_dir + a static filename.
        _meta_str: str = _os.path.join(str(candidate_dir), "advanced_oos_meta.json")
        meta_path = pathlib.Path(_meta_str)
    except Exception as exc:
        logger.warning("ml_health: invalid saved_dir %r: %s", saved_dir, exc)
        return oos_accuracy, feature_count, model_file, last_trained_at

    if meta_path.exists():
        try:
            meta = _json.loads(meta_path.read_text())
            oos_accuracy = float(meta.get("oos_accuracy", 0.0)) or None
            feature_count = int(meta.get("feature_count", 0))
            model_file = str(meta.get("model_file", "advanced_oos.pkl"))
            last_trained_at = meta.get("validated_at") or meta.get("trained_at")
        except Exception as exc:
            logger.debug("ml_health: meta parse failed: %s", exc)
    return oos_accuracy, feature_count, model_file, last_trained_at


def _ml_health_feature_count_from_predictor() -> int:
    """Derive feature count from the live predictor when meta file is missing."""
    try:
        from ml.live_inference import get_advanced_predictor

        pred = get_advanced_predictor()
        if pred.is_available and hasattr(pred, "_model"):
            n = getattr(pred._model, "n_features_in_", 0)
            return int(n) if n else 0
    except Exception as _exc:
        logger.debug("Suppressed exception: %s", _exc)
    return 0


@router.get(
    "/health",
    response_model=MLHealthResponse,
    summary="ML model health check",
    responses={
        200: {"description": "Model loaded and healthy"},
        206: {"description": "Model degraded (loaded but no trained weights)"},
        503: {"description": "Model unavailable — inference disabled"},
    },
)
async def ml_health(user: TokenPayload = Depends(get_current_user)):
    """
    Return the current health status of the production ML model.

    HTTP 200: model loaded and ready. HTTP 503: unavailable.
    """
    import pathlib

    checked_at = datetime.now(UTC).isoformat()
    saved_dir = pathlib.Path(__file__).parent.parent / "ml" / "saved_models"

    try:
        from ml.inference_engine import get_inference_engine

        engine = get_inference_engine()
        engine_health = engine.health()

        oos_accuracy, feature_count, model_file, last_trained_at = _ml_health_meta(saved_dir)
        if feature_count == 0:
            feature_count = _ml_health_feature_count_from_predictor()

        # Prefer live engine values over meta file
        feature_count = engine_health.get("feature_count", 0) or feature_count
        oos_accuracy = (
            engine_health.get("oos_accuracy") if engine_health.get("oos_accuracy") is not None else oos_accuracy
        )
        last_trained_at = engine_health.get("last_trained_at") or last_trained_at
        model_available = engine_health.get("model_available", False)

        payload = MLHealthResponse(
            status=engine_health.get("status", "ok" if model_available else "degraded"),
            model_loaded=model_available,
            model_id=engine_health.get("model_version", model_file),
            feature_count=feature_count,
            oos_accuracy=oos_accuracy,
            last_trained_at=last_trained_at,
            predict_count=engine_health.get("predict_count", 0),
            fallback_count=engine_health.get("fallback_count", 0),
            fallback_rate=engine_health.get("fallback_rate", 0.0),
            non_neutral_rate=engine_health.get("non_neutral_rate", 0.0),
            signal_window_size=engine_health.get("signal_window_size", 0),
            last_latency_ms=engine_health.get("last_latency_ms", 0.0),
            uptime_seconds=engine_health.get("uptime_seconds"),
            calibrator_available=engine_health.get("calibrator_available", False),
            online_learning_enabled=engine_health.get("online_learning_enabled", False),
            mtf_fusion_enabled=engine_health.get("mtf_fusion_enabled", True),
            threshold_long=engine_health.get("threshold_long", 0.58),
            threshold_short=engine_health.get("threshold_short", 0.42),
            signal_filter=engine_health.get("signal_filter", {}),
            pipeline=engine_health.get("pipeline", {}),
            checked_at=engine_health.get("checked_at", checked_at),
            stale_model=bool(engine_health.get("stale_model", False)),
            model_age_days=engine_health.get("model_age_days"),
            model_max_age_days=engine_health.get("model_max_age_days"),
            stale_model_block=bool(engine_health.get("stale_model_block", False)),
            model_provenance_at=engine_health.get("model_provenance_at"),
            model_provenance_reason=str(engine_health.get("model_provenance_reason") or ""),
            feature_drift_detected=bool(engine_health.get("feature_drift_detected", False)),
            feature_drift_z_max=engine_health.get("feature_drift_z_max"),
            feature_drift_threshold=engine_health.get("feature_drift_threshold"),
            feature_drift_blocking=bool(engine_health.get("feature_drift_blocking", False)),
            rollback_count=int(engine_health.get("rollback_count", 0) or 0),
            train_stats_available=bool(engine_health.get("train_stats_available", False)),
        )
        # Enrich with real live trade performance from TradeRepository
        live_trade_stats: dict = {}
        try:
            from database.async_connection import _default_pool as _async_pool
            from database.repositories.trade_repository import TradeRepository as _TR

            if _async_pool is None:
                raise RuntimeError("Async DB pool not initialised")
            async with _async_pool.session() as _db:
                # TradeRepository is stateless — the session goes to the method.
                # (This call site used to construct ``_TR(_db)`` and call
                # ``get_by_user(user_id=None, status=...)``, which matches no
                # signature and was swallowed by the except below — the "live
                # trade stats" enrichment never ran.)
                repo = _TR()
                closed = await repo.get_recent(_db, status="closed", limit=500)
                if closed:
                    pnls = [float(getattr(t, "realized_pnl", 0) or 0) for t in closed]
                    wins = sum(1 for p in pnls if p > 0)
                    live_trade_stats = {
                        "live_trade_count": len(closed),
                        "live_win_rate": round(wins / len(pnls), 4) if pnls else 0.0,
                        "live_total_pnl": round(sum(pnls), 2),
                    }
        except Exception as _te:
            logger.debug("ml_health: live trade stats failed: %s", _te)

        result = payload.model_dump()
        result.update(live_trade_stats)

        if not model_available:
            from fastapi.responses import JSONResponse

            return JSONResponse(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content=result)
        return result

    except Exception as exc:
        logger.warning("ml_health: InferenceEngine unavailable: %s", exc)

    predictor = _get_predictor()
    model_loaded = predictor is not None
    payload = MLHealthResponse(
        status="ok" if model_loaded else "unavailable",
        model_loaded=model_loaded,
        model_id=None,
        feature_count=0,
        oos_accuracy=None,
        last_trained_at=None,
        predict_count=0,
        fallback_count=0,
        fallback_rate=0.0,
        non_neutral_rate=0.0,
        signal_window_size=0,
        last_latency_ms=0.0,
        uptime_seconds=None,
        calibrator_available=False,
        online_learning_enabled=False,
        mtf_fusion_enabled=False,
        threshold_long=0.58,
        threshold_short=0.42,
        signal_filter={},
        pipeline={},
        checked_at=checked_at,
    )
    if not model_loaded:
        from fastapi.responses import JSONResponse

        return JSONResponse(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content=payload.model_dump())
    return payload


def _engine_macro_status() -> dict:
    """Return MacroStore availability dict."""
    try:
        from ml.macro_store import macro_store

        return {"available": len(macro_store) > 0, "series_count": len(macro_store)}
    except Exception as _exc:
        logger.debug("Suppressed exception: %s", _exc)
    return {"available": False, "series_count": 0}


def _engine_mtf_status() -> dict:
    """Return MTF store availability dict."""
    try:
        from research.pipeline.mtf_fusion import _MTF_STORE_SINGLETON

        if _MTF_STORE_SINGLETON is not None:
            return {"available": True, "ready": getattr(_MTF_STORE_SINGLETON, "is_ready", False)}
    except Exception as _exc:
        logger.debug("Suppressed exception: %s", _exc)
    return {"available": False, "ready": False}


def _engine_model_files(saved_dir: Any) -> dict:
    """Return {filename: size_kb} for all pkl/json files in saved_dir.

    saved_dir must be a Path or string whose final component passes the
    _ML_DIR_RE allowlist.  The resolved path is confined to ML_MODELS_DIR.
    """
    import os as _os
    import pathlib

    model_files: dict[str, float] = {}
    try:
        _raw_name: str = pathlib.Path(str(saved_dir)).name
        _m = _ML_DIR_RE.fullmatch(_raw_name)
        if _m is None:
            return model_files
        _safe_name: str = _m.group(0)
        _dir_str: str = _os.path.join(str(ML_MODELS_DIR), _safe_name)
        p = pathlib.Path(_dir_str).resolve()
        if ML_MODELS_DIR not in (p, *p.parents):
            return model_files
    except Exception:
        return model_files

    if p.exists():
        for ext in ("*.pkl", "*.json"):
            for f in p.glob(ext):
                try:
                    model_files[f.name] = round(f.stat().st_size / 1024, 1)
                except Exception as _exc:
                    logger.debug("Suppressed exception: %s", _exc)
    return model_files


@router.get(
    "/engine-health",
    response_model=MLEngineHealthResponse,
    summary="InferenceEngine detailed health (admin)",
    responses={
        200: {"description": "Engine healthy"},
        503: {"description": "Engine unavailable or model not loaded"},
    },
)
async def ml_engine_health(user: TokenPayload = Depends(require_role("admin"))):
    """
    Return detailed InferenceEngine diagnostics (admin only).

    HTTP 200: engine healthy. HTTP 503: unavailable or model not loaded.
    """
    import pathlib

    checked_at = datetime.now(UTC).isoformat()
    saved_dir = pathlib.Path(__file__).parent.parent / "ml" / "saved_models"

    try:
        from ml.inference_engine import get_inference_engine

        engine = get_inference_engine()
        health = engine.health()

        macro_status = _engine_macro_status()
        mtf_status = _engine_mtf_status()
        model_files = _engine_model_files(saved_dir)

        model_available = health.get("model_available", False)
        engine_status = health.get("status", "ok" if model_available else "degraded")
        if "macro_series_count" in health.get("pipeline", {}):
            macro_status["series_count"] = health["pipeline"]["macro_series_count"]

        payload = MLEngineHealthResponse(
            status=engine_status,
            engine=health,
            macro_store=macro_status,
            mtf_store=mtf_status,
            saved_model_files_kb=model_files,
            checked_at=health.get("checked_at", checked_at),
        )
        if not model_available:
            from fastapi.responses import JSONResponse

            return JSONResponse(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content=payload.model_dump())
        return payload

    except Exception as exc:
        logger.warning("ml_engine_health: %s", exc)
        from fastapi.responses import JSONResponse

        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=MLEngineHealthResponse(
                status="unavailable",
                engine={},
                macro_store={},
                mtf_store={},
                saved_model_files_kb={},
                checked_at=checked_at,
                error="ML engine unavailable — check server logs",
            ).model_dump(),
        )


# ── RL Agent endpoints ────────────────────────────────────────────────────────


class RLTrainRequest(BaseModel):
    symbol: str = "XAU_USD"
    timeframe: str = "H1"
    candles: int = 2000
    timesteps: int = 100_000
    train_split: float = 0.8


class RLWalkForwardRequest(BaseModel):
    symbol: str = "XAU_USD"
    timeframe: str = "H1"
    candles: int = 3000
    n_folds: int = 5
    timesteps_per_fold: int = 50_000
    train_pct: float = 0.70


@router.post("/rl/train", tags=["ML Models"])
async def rl_train(
    req: RLTrainRequest,
    user: TokenPayload = Depends(require_role("admin")),
) -> dict:
    """
    Trigger PPO RL agent training on OANDA candles.
    Runs synchronously (use a background task queue for production).
    Requires: admin role.
    """
    try:
        import asyncio

        from ml.rl_agent import ForexTradingEnv, RLAgent

        # Load candles from the data layer
        df = _load_ohlcv_for_symbol(req.symbol, req.candles)
        candles_list = df.to_dict("records")

        split = int(len(candles_list) * req.train_split)
        train_c = candles_list[:split]
        test_c = candles_list[split:]

        agent = RLAgent(model_name=f"hopefx_ppo_{req.symbol.lower()}")

        train_env = ForexTradingEnv(train_c)
        test_env = ForexTradingEnv(test_c)

        # Run in thread pool to avoid blocking the event loop
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(
            None,
            lambda: agent.train(train_env, timesteps=req.timesteps, verbose=0),
        )
        metrics = await loop.run_in_executor(None, lambda: agent.evaluate(test_env))

        return {
            "status": "trained",
            "symbol": req.symbol,
            "timeframe": req.timeframe,
            "train_candles": len(train_c),
            "test_candles": len(test_c),
            "timesteps": req.timesteps,
            "model_path": agent.model_path,
            "metrics": metrics,
        }
    except ImportError as exc:
        logger.error("rl_train: missing RL dependencies: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="RL dependencies not installed — check server logs",
        ) from None
    except Exception as exc:
        logger.error("rl_train failed: %s", exc)
        raise HTTPException(status_code=500, detail="RL training failed — check server logs") from None


@router.post("/rl/walk-forward", tags=["ML Models"])
async def rl_walk_forward(
    req: RLWalkForwardRequest,
    user: TokenPayload = Depends(require_role("admin")),
) -> dict:
    """
    Run walk-forward evaluation of the PPO agent.
    Returns per-fold metrics and aggregate stability score.
    Requires: admin role.
    """
    try:
        import asyncio
        from dataclasses import asdict

        from ml.rl_agent import walk_forward_eval

        df = _load_ohlcv_for_symbol(req.symbol, req.candles)
        candles_list = df.to_dict("records")

        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(
            None,
            lambda: walk_forward_eval(
                candles=candles_list,
                symbol=req.symbol,
                timeframe=req.timeframe,
                n_folds=req.n_folds,
                timesteps_per_fold=req.timesteps_per_fold,
                train_pct=req.train_pct,
            ),
        )

        return asdict(result)

    except ImportError as exc:
        logger.error("rl_walk_forward: missing RL dependencies: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="RL dependencies not installed — check server logs",
        ) from None
    except Exception as exc:
        logger.error("rl_walk_forward failed: %s", exc)
        raise HTTPException(status_code=500, detail="RL walk-forward failed — check server logs") from None


def _relative_model_dir(path: str | Path) -> str:
    """Render a model directory for display without leaking the server layout."""
    try:
        return Path(path).resolve().relative_to(Path(__file__).resolve().parents[1]).as_posix()
    except (ValueError, OSError):
        # Outside the repo (a mounted volume, say) — name the leaf only.
        return Path(path).name


@router.get("/rl/status", tags=["ML Models"])
async def rl_status(user: TokenPayload = Depends(get_current_user)) -> dict:
    """Return RL agent runtime status and saved model inventory.

    Reads live state from Redis (key ``rl:agent:status``) when available,
    falling back to model-file metadata so the response always has the
    fields the frontend RLStatus interface requires.
    """
    import json as _json
    from datetime import datetime, timezone

    from ml.rl_agent import _MODEL_DIR

    # ── Model file inventory ──────────────────────────────────────────────────
    models = []
    latest_mtime: float = 0.0
    latest_version = "1.0"
    if Path(_MODEL_DIR).is_dir():
        for fname in sorted(os.listdir(_MODEL_DIR)):
            if fname.endswith(".zip"):
                fpath = Path(_MODEL_DIR) / fname
                mtime = os.path.getmtime(fpath)
                models.append(
                    {
                        "name": fname,
                        "size_kb": round(os.path.getsize(fpath) / 1024, 1),
                        "modified": mtime,
                    }
                )
                if mtime > latest_mtime:
                    latest_mtime = mtime
                    # Derive a version string from the filename stem if possible
                    # e.g. hopefx_ppo_v2.zip → "2.0"
                    stem = Path(fname).stem
                    parts = stem.rsplit("_v", 1)
                    latest_version = f"{parts[-1]}.0" if len(parts) == 2 else "1.0"

    # ── Live agent state from Redis ───────────────────────────────────────────
    agent_state: dict = {}
    try:
        from cache.redis_client import get_sync_redis_client

        rc = get_sync_redis_client()
        if rc:
            raw = rc.get("rl:agent:status")
            if raw:
                agent_state = _json.loads(raw)
    except Exception:  # nosec B110 — Redis optional  # noqa: S110
        pass

    # ── Build response with guaranteed fields ─────────────────────────────────
    now_iso = datetime.now(timezone.utc).isoformat()
    last_updated = agent_state.get(
        "last_updated",
        datetime.fromtimestamp(latest_mtime, tz=timezone.utc).isoformat() if latest_mtime else now_iso,
    )

    return {
        # Fields required by the frontend RLStatus interface
        "status": agent_state.get("status", "idle" if models else "no_model"),
        "episode": int(agent_state.get("episode", 0)),
        "total_reward": float(agent_state.get("total_reward", 0.0)),
        "win_rate": float(agent_state.get("win_rate", 0.0)),
        "last_updated": last_updated,
        "model_version": agent_state.get("model_version", latest_version),
        # Extended fields for the model inventory table.
        #
        # Repo-relative, not absolute. This emitted the resolved server path
        # ("/home/<user>/HOPEFX-AI-TRADING/ml/saved_models/rl"), which tells any
        # caller the deployment account name, the install root and the directory
        # layout — free reconnaissance in an API response, and of no use to the
        # UI, which only labels the inventory table with it.
        "model_dir": _relative_model_dir(_MODEL_DIR),
        "models": models,
        "count": len(models),
    }


# ── Model Card ─────────────────────────────────────────────────────────────────


@router.get(
    "/model-card",
    summary="Formal Model Card — metadata, performance, drift status, limitations",
    response_description=(
        "Structured Model Card for the currently active production model, following the Google Model Card 1.0 schema."
    ),
)
async def get_model_card(
    user: TokenPayload = Depends(get_current_user),
) -> dict[str, Any]:
    """
    Return a formal Model Card for the active production ML model.

    The card includes:
    - **model_details**: name, version, type, training date, authors
    - **intended_use**: trading signals for XAU/USD, not financial advice
    - **training_data**: source, date range, feature count, OOS split
    - **evaluation_results**: OOS accuracy, AUC, F1, Sharpe, walk-forward fold stats
    - **drift_status**: live feature-distribution drift from the inference engine
    - **quantitative_analysis**: feature importances (top 10), regime filter status
    - **caveats_and_recommendations**: known limitations and risk warnings

    Accessible by any authenticated user.  Useful for regulatory transparency,
    model governance, and live monitoring dashboards.
    """
    import json
    import pathlib

    saved_dir = pathlib.Path(__file__).parent.parent / "ml" / "saved_models"
    registry_path = saved_dir / "registry.json"
    report_path = saved_dir / "advanced_training_report.json"
    feature_stats_path = saved_dir / "feature_stats.json"
    feat_imp_path = saved_dir / "feature_importances.json"

    # ── Load model registry ──────────────────────────────────────────────
    registry: dict[str, Any] = {}
    active_meta: dict[str, Any] = {}
    try:
        if registry_path.exists():
            registry = json.loads(await asyncio.to_thread(registry_path.read_text))
            active_version = registry.get("active_version", "")
            active_meta = registry.get("versions", {}).get(active_version, {})
    except Exception as exc:
        logger.warning("model_card: could not read registry.json: %s", exc)

    # ── Load training report ─────────────────────────────────────────────
    training_report: dict[str, Any] = {}
    try:
        if report_path.exists():
            training_report = json.loads(await asyncio.to_thread(report_path.read_text))
    except Exception as exc:
        logger.warning("model_card: could not read training report: %s", exc)

    # ── Load drift / feature stats ───────────────────────────────────────
    feature_stats: dict[str, Any] = {}
    try:
        if feature_stats_path.exists():
            _raw_stats = json.loads(await asyncio.to_thread(feature_stats_path.read_text))
            # surface top-level keys for the drift section
            feature_stats["_available"] = True
            feature_stats.update({k: v for k, v in _raw_stats.items() if not isinstance(v, dict)})
    except Exception as exc:
        logger.warning("model_card: could not read feature_stats.json: %s", exc)

    # ── Load feature importances ─────────────────────────────────────────
    feature_importances: list[dict] = []
    try:
        if feat_imp_path.exists():
            raw = json.loads(await asyncio.to_thread(feat_imp_path.read_text))
            # Accept list[{feature, importance}] or dict{feature: importance}
            if isinstance(raw, dict):
                feature_importances = sorted(
                    [{"feature": k, "importance": v} for k, v in raw.items() if v is not None],
                    key=lambda x: x["importance"],
                    reverse=True,
                )[:10]
            elif isinstance(raw, list):
                feature_importances = raw[:10]
        elif active_meta.get("top_features"):
            # Fall back to registry top_features list
            feature_importances = [{"feature": f, "importance": None} for f in active_meta["top_features"][:10]]
    except Exception as exc:
        logger.warning("model_card: could not load feature importances: %s", exc)

    # ── Live drift status from inference engine ──────────────────────────
    drift_status: dict[str, Any] = {"available": False}
    try:
        eng = _get_predictor()
        if eng is not None:
            drift_status = {
                "available": True,
                "drift_detected": getattr(eng, "_drift_detected", False),
                "drift_z_max": round(getattr(eng, "_drift_z_max", 0.0), 3),
                "drift_z_threshold": float(os.getenv("DRIFT_Z_THRESHOLD", "4.0")),
                "drift_window": int(os.getenv("DRIFT_WINDOW", "50")),
                "block_on_drift": os.getenv("DRIFT_BLOCK", "false").lower() == "true",
            }
        # Enhance with PSI + KS-test from DriftMonitor
        try:
            from ml.drift_monitor import get_drift_monitor

            monitor = get_drift_monitor()
            # Expose monitor configuration in the card
            drift_status["psi_monitor_loaded"] = monitor._stats != {}
            drift_status["psi_red_threshold"] = 0.25
            drift_status["psi_yellow_threshold"] = 0.10
            drift_status["ks_p_threshold"] = 0.05
            drift_status["framework"] = "z-score + PSI + KS-test (production)"
        except Exception:
            drift_status["framework"] = "z-score (lightweight)"
    except Exception as exc:
        logger.debug("model_card: could not get drift status: %s", exc)

    # ── Walk-forward fold summary ────────────────────────────────────────
    wf = active_meta.get("walk_forward") or training_report.get("walk_forward") or {}

    # ── Build the Model Card response ────────────────────────────────────
    version = active_meta.get("name") or registry.get("active_version") or "unknown"
    promoted_at = active_meta.get("promoted_at") or active_meta.get("registered_at") or ""

    card: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at": datetime.now(UTC).isoformat(),
        "model_details": {
            "name": "HOPEFX XAU/USD Signal Classifier",
            "version": version,
            "type": active_meta.get("ensemble", "XGBoost gradient boosted trees"),
            "task": "Binary classification — next-N-bar directional signal (BUY / SELL)",
            "horizon_bars": active_meta.get("horizon", 5),
            # Not "GC=F (XAU/USD)". An unrecorded symbol is unrecorded, and
            # labelling it with a COMEX futures contract put a different
            # instrument's name on a model card — the same substitution
            # `config/multi_source_feed.yaml` blanks Yahoo to prevent (F-196).
            "symbol": active_meta.get("symbol") or "unrecorded — see the model registry",
            "promoted_at": promoted_at,
            "registry_state": active_meta.get("state", "active"),
            "pkl_file": active_meta.get("file", ""),
            "sha256": active_meta.get("sha256", ""),
            "authors": ["HOPEFX AI Team"],
            "license": "AGPL-3.0",
        },
        "intended_use": {
            "primary_use": (
                "Generate directional trading signals for XAU/USD (Gold) on daily bars. "
                "Signals are consumed by the HopeFXEngine for paper and live execution."
            ),
            "out_of_scope": [
                "Financial advice or investment recommendations for end users",
                "Real-time tick-level prediction (model uses daily bars)",
                "Instruments other than XAU/USD without re-training",
                "Leveraged position sizing beyond configured risk limits",
            ],
            "intended_users": ["Automated trading system only — not for direct human trading decisions"],
        },
        "training_data": {
            "source": "Yahoo Finance (yfinance GC=F) — daily OHLCV bars",
            "symbol": active_meta.get("symbol", "GC=F"),
            "years": active_meta.get("years", "~50"),
            "oos_years": active_meta.get("oos_years", 8),
            "oos_period": active_meta.get("oos_period", ""),
            "feature_count": active_meta.get("feature_count", 0),
            "feature_layers": active_meta.get("feature_layers", ["base", "extended"]),
            "macro_features": active_meta.get("macro_features", True),
            "n_trades_oos": active_meta.get("n_trades", 0),
        },
        "evaluation_results": {
            "oos_accuracy": active_meta.get("oos_accuracy"),
            "oos_auc": active_meta.get("oos_auc"),
            "oos_f1": active_meta.get("oos_f1"),
            "oos_p_value": active_meta.get("oos_p_value"),
            "oos_significant": active_meta.get("oos_significant", True),
            "sharpe": active_meta.get("sharpe"),
            "sharpe_se": active_meta.get("sharpe_se"),
            "sharpe_gate_passed": active_meta.get("sharpe_gate_passed"),
            "cv_accuracy": active_meta.get("cv_accuracy"),
            "cv_accuracy_std": active_meta.get("cv_accuracy_std"),
            "walk_forward": {
                "folds": wf.get("folds", 6),
                "mean_accuracy": wf.get("mean_accuracy"),
                "std_accuracy": wf.get("std_accuracy"),
                "mean_f1": wf.get("mean_f1"),
                "mean_auc": wf.get("mean_auc"),
                "regime_filter_applied": wf.get("regime_filter_applied", True),
                "fold2_note": wf.get(
                    "fold2_note",
                    "Fold-2 below-chance accuracy caused by parabolic-bubble regime. "
                    "Filter active. See docs/FOLD2_REGIME_ANALYSIS.md.",
                ),
            },
        },
        "quantitative_analysis": {
            "feature_importances_top10": feature_importances,
            "abstain_threshold": active_meta.get("abstain_threshold"),
            "abstain_rate": active_meta.get("abstain_rate"),
            "regime_filter": {
                "enabled": True,
                "type": "HIGH_VOL_PARABOLIC",
                "rule": ("Abstain when close > 1.30 × MA200 OR (RV14 > 2.5 × RV90 AND close ≤ 75% of 200-bar peak)"),
                "reference": "docs/FOLD2_REGIME_ANALYSIS.md",
            },
        },
        "drift_monitoring": drift_status,
        "caveats_and_recommendations": {
            "known_limitations": [
                "Walk-forward Fold-2 (gold parabolic bubble ~2011-2012) showed 44.4% accuracy. "
                "Regime filter mitigates this but extreme market regimes may still degrade performance.",
                "CV accuracy (99%) is inflated by CalibratedClassifierCV in-sample leakage. "
                "OOS accuracy (59.9%) is the reliable performance estimate.",
                "Model is trained on daily bars only. Intraday volatility is not captured.",
                "Macro features (WGC data, DXY) are fetched at startup and may lag by 1–2 days.",
            ],
            "risk_warnings": [
                "PAST PERFORMANCE IS NOT INDICATIVE OF FUTURE RESULTS.",
                "This model produces signals, not guarantees. All trades carry risk of loss.",
                "Daily loss limits, drawdown limits, and kill-switch mechanisms must remain active.",
                "Paper trading mode is the default. Live trading requires explicit opt-in.",
            ],
            "recommended_monitoring": [
                "Check /api/ml/model-card?drift_status.drift_detected daily",
                "If drift_z_max > 4.0, investigate feature pipeline health",
                "Compare rolling 30-day accuracy vs OOS baseline (target: within 5pp)",
                "Review walk-forward Fold-2 regime filter activation rate weekly",
            ],
        },
        "notes": active_meta.get("notes", ""),
    }

    return card


@router.get(
    "/drift-report",
    summary="Real-time feature drift report (PSI + KS-test)",
    tags=["ML Models"],
)
async def get_drift_report(user: TokenPayload = Depends(require_role("admin"))) -> dict:
    """
    Compute and return a statistical drift report for the live feature distribution.

    Uses PSI (Population Stability Index) and the two-sample Kolmogorov-Smirnov
    test to identify features whose distribution has shifted significantly from
    the training distribution.

    Thresholds:
    - PSI < 0.10 → green (no significant drift)
    - PSI 0.10–0.25 → yellow (investigate)
    - PSI > 0.25 → red (retrain recommended)
    - KS p-value < 0.05 → distributions significantly different

    Returns:
        Full ``DriftReport`` in JSON — overall_status, requires_retrain flag,
        per-feature PSI/KS/z-score breakdown (top 20 by PSI).
    """
    try:
        from ml.drift_monitor import get_drift_monitor

        monitor = get_drift_monitor()

        # Pull live feature buffer from InferenceEngine if available
        live_features = None
        try:
            eng = _get_predictor()
            if eng is not None and hasattr(eng, "_drift_buffer") and len(eng._drift_buffer) >= 50:
                import numpy as np
                import pandas as pd

                arr = np.array(list(eng._drift_buffer))
                # Column names from cached feature list
                col_names = getattr(eng, "_last_feature_names", None)
                if col_names and len(col_names) == arr.shape[1]:
                    live_features = pd.DataFrame(arr, columns=col_names)
                else:
                    live_features = pd.DataFrame(arr)
        except Exception as _exc:  # non-fatal: drift buffer may be partially populated
            logger.debug("Could not build live feature DataFrame for drift check: %s", _exc)

        if live_features is None:
            return {
                "overall_status": "unknown",
                "message": "Insufficient live feature data (need ≥50 ticks). "
                "Start live inference to populate the drift buffer.",
                "requires_retrain": False,
                "live_samples": 0,
            }

        report = monitor.compute(live_features)
        return report.to_dict()

    except Exception as exc:
        logger.error("drift_report: unexpected error: %s", exc)
        return {
            "overall_status": "error",
            "error": type(exc).__name__,
            "requires_retrain": False,
            "live_samples": 0,
        }


@router.get(
    "/drift/status",
    summary="Live feature drift status",
    tags=["ML Models"],
)
async def get_drift_status(user: TokenPayload = Depends(require_role("admin"))) -> dict:
    """
    Return the current feature drift status from the inference engine and drift monitor.

    Provides a lightweight summary suitable for dashboard polling — use
    ``/drift-report`` for the full per-feature PSI/KS breakdown.
    """
    status: dict[str, Any] = {
        "available": False,
        "drift_detected": False,
        "drift_z_max": 0.0,
        "drift_z_threshold": float(os.getenv("DRIFT_Z_THRESHOLD", "4.0")),
        "drift_window": int(os.getenv("DRIFT_WINDOW", "50")),
        "block_on_drift": os.getenv("DRIFT_BLOCK", "false").lower() == "true",
        "framework": "z-score",
        "psi_red_threshold": 0.25,
        "psi_yellow_threshold": 0.10,
        "ks_p_threshold": 0.05,
    }
    try:
        eng = _get_predictor()
        if eng is not None:
            status["available"] = True
            status["drift_detected"] = getattr(eng, "_drift_detected", False)
            status["drift_z_max"] = round(getattr(eng, "_drift_z_max", 0.0), 3)
            try:
                from ml.drift_monitor import get_drift_monitor

                monitor = get_drift_monitor()
                status["psi_monitor_loaded"] = monitor._stats != {}
                status["framework"] = "z-score + PSI + KS-test (production)"
            except Exception:
                status["psi_monitor_loaded"] = False
    except Exception as exc:
        logger.debug("drift_status: %s", exc)
    return status


@router.get(
    "/sharpe-circuit-breaker/status",
    summary="Sharpe circuit breaker state for all tracked model versions",
    tags=["ML Models"],
)
async def get_sharpe_circuit_breaker_status(user: TokenPayload = Depends(require_role("admin"))) -> dict:
    """
    Return the current state of the Sharpe circuit breaker for every tracked
    model version.

    When a model's rolling Sharpe drops below the configured threshold for
    the required number of consecutive windows, the circuit opens and the
    model is gated out of production.  This endpoint exposes that state so
    the superadmin ML panel can surface it without polling the full model card.
    """
    try:
        from ml.sharpe_circuit_breaker import get_sharpe_cb

        cb = get_sharpe_cb()
        states = cb.get_status()
        any_open = any(v.get("is_open", False) for v in states.values())
        return {
            "available": True,
            "any_open": any_open,
            "models": states,
            "config": {
                "min_sharpe": float(os.getenv("SHARPE_CB_MIN_SHARPE", "0.5")),
                "consecutive_windows": int(os.getenv("SHARPE_CB_CONSECUTIVE", "3")),
                "eval_interval_s": int(os.getenv("SHARPE_CB_EVAL_INTERVAL_S", "300")),
                "reset_after_s": int(os.getenv("SHARPE_CB_RESET_AFTER_S", "3600")),
            },
        }
    except Exception as exc:
        logger.debug("sharpe_circuit_breaker_status: %s", exc)
        return {
            "available": False,
            "any_open": False,
            "models": {},
            "error": type(exc).__name__,
        }


# ── SHAP / Feature Importance ────────────────────────────────────────────────


@router.get(
    "/explain/{model_name}",
    summary="SHAP feature importance for a deployed model",
    tags=["ML Models"],
)
async def get_model_explanation(
    model_name: str,
    top_n: int = 30,
    user: TokenPayload = Depends(require_role("trader")),
) -> dict:
    """
    Return SHAP TreeExplainer global feature importance for the named model.

    Uses cached results (TTL 1 hour) — subsequent calls are instant.
    Falls back to XGBoost/RF built-in `feature_importances_` when SHAP is
    not available for the model type.
    """
    from ml.explainability import get_shap_values

    return get_shap_values(model_name, top_n=top_n)


@router.get(
    "/feature-importance/{model_name}",
    summary="Built-in feature importances for a deployed model (fast)",
    tags=["ML Models"],
)
async def get_model_feature_importance(
    model_name: str,
    top_n: int = 30,
    user: TokenPayload = Depends(require_role("trader")),
) -> dict:
    """Return XGBoost/RF built-in feature_importances_ (faster than SHAP)."""
    from ml.explainability import get_feature_importance

    return get_feature_importance(model_name, top_n=top_n)


# ── Model-level Drift Detector (KS-test) ─────────────────────────────────────


@router.get(
    "/model-drift",
    summary="KS-test model-output drift across all production models",
    tags=["ML Models"],
)
async def get_model_drift(user: TokenPayload = Depends(require_role("admin"))) -> dict:
    """
    Return per-model prediction distribution drift using Kolmogorov-Smirnov
    tests on a sliding window of recent predictions vs the reference distribution.

    Status values distinguish unmeasured/warming/evaluation-unavailable states
    from a statistically measured ``stable`` or ``drift_detected`` state.
    """
    from ml.drift_detector import get_deployment_drift_report

    return await get_deployment_drift_report()


# ── A/B Testing ───────────────────────────────────────────────────────────────


@router.get(
    "/ab-tests",
    summary="List all active A/B tests",
    tags=["ML Models"],
)
async def list_ab_tests(user: TokenPayload = Depends(require_role("admin"))) -> dict:
    """Return all active A/B model comparison tests."""
    from ml.ab_testing import get_ab_test_manager

    return {"tests": get_ab_test_manager().list_tests()}


@router.post(
    "/ab-tests",
    summary="Create a new A/B test",
    tags=["ML Models"],
    status_code=201,
)
async def create_ab_test(
    challenger_model: str,
    traffic_split: float = 0.20,
    control_model: str = "advanced_oos",
    name: str | None = None,
    _user: TokenPayload = Depends(require_role("admin")),
) -> dict:
    """
    Start a new A/B test comparing challenger_model against control_model.

    ``traffic_split`` fraction of requests are routed to the challenger.
    """
    from ml.ab_testing import get_ab_test_manager

    test = get_ab_test_manager().create_test(
        challenger_model=challenger_model,
        traffic_split=traffic_split,
        control_model=control_model,
        name=name,
    )
    return test.to_dict()


@router.post(
    "/ab-tests/{test_id}/result",
    summary="Record a prediction result for an A/B test",
    tags=["ML Models"],
)
async def record_ab_result(
    test_id: str,
    arm: str,
    correct: bool,
    _user: TokenPayload = Depends(require_role("admin")),
) -> dict:
    """Record whether the ``arm`` prediction was correct."""
    from ml.ab_testing import get_ab_test_manager

    mgr = get_ab_test_manager()
    ok = mgr.record_result(test_id, arm, correct=correct)
    return {"recorded": ok}


@router.delete(
    "/ab-tests/{test_id}",
    summary="Stop an A/B test",
    tags=["ML Models"],
)
async def stop_ab_test(
    test_id: str, winner: str | None = None, _user: TokenPayload = Depends(require_role("admin"))
) -> dict:
    """Stop a running A/B test and optionally declare a winner."""
    from ml.ab_testing import get_ab_test_manager

    stopped = get_ab_test_manager().stop_test(test_id, winner=winner)
    return {"stopped": stopped, "test_id": test_id}


# ── Training Manager ──────────────────────────────────────────────────────────


@router.get(
    "/training-jobs",
    summary="List all training jobs (active + recent)",
    tags=["ML Models"],
)
async def list_training_jobs(user: TokenPayload = Depends(require_role("admin"))) -> dict:
    """Return all active and recently completed model training jobs."""
    from ml.training_manager import get_training_manager

    return {"jobs": get_training_manager().list_jobs()}


@router.post(
    "/training-jobs",
    summary="Start a model training job",
    tags=["ML Models"],
    status_code=202,
)
async def start_training_job(model: str, _user: TokenPayload = Depends(require_role("admin"))) -> dict:
    """
    Dispatch a background training job for the named model.

    Supported models: ``advanced_oos``, ``lstm_signal``, ``rl_ppo``,
    ``hybrid_ensemble``, ``xgb_macro``, ``rf_macro``.
    """
    from ml.training_manager import get_training_manager

    job = get_training_manager().start_job(model)
    return job.__dict__ if hasattr(job, "__dict__") else job


@router.delete(
    "/training-jobs/{job_id}",
    summary="Cancel a running training job",
    tags=["ML Models"],
)
async def cancel_training_job(job_id: str, _user: TokenPayload = Depends(require_role("admin"))) -> dict:
    """Cancel a background training job by ID."""
    from ml.training_manager import get_training_manager

    cancelled = get_training_manager().cancel_job(job_id)
    return {"cancelled": cancelled, "job_id": job_id}


# ── Superadmin-facing aliases ────────────────────────────────────────────────
# api/superadmin/ml_ai.py calls these; map them to the endpoint functions above.


async def get_ml_status(user=None):
    """Return ML engine status summary (superadmin alias)."""
    return await ml_engine_health(user=user)  # type: ignore[call-arg]


async def get_rl_status(user=None):
    """Return RL model status (superadmin alias)."""
    return await rl_status(user=user)  # type: ignore[call-arg]


async def control_rl_agent(action: str) -> dict:
    """Start or stop the RL agent (superadmin action).

    Args:
        action: ``"start"`` or ``"stop"``

    Returns:
        Status dict with ``action`` and ``status`` keys.
    """
    from ml.rl_agent import RLAgent

    try:
        agent = RLAgent.get_instance()
        if action == "start":
            await agent.start()
        elif action == "stop":
            await agent.stop()
        else:
            return {"action": action, "status": "error", "detail": f"Unknown action: {action}"}
        return {"action": action, "status": "ok"}
    except Exception as exc:
        logger.warning("control_rl_agent %s failed: %s", action, exc)
        return {"action": action, "status": "error", "detail": str(exc)}
