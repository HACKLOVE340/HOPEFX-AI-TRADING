#!/usr/bin/env python3
# Copyright (c) 2025-2026
# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
ML training pipeline runner.

Loads H1 OHLCV data from local CSV files (preferred) or falls back to
yfinance daily data. Trains Random Forest + XGBoost (+ LSTM if TensorFlow
is available) with class-balanced settings and saves weights to
ml/saved_models/.

Usage:
    python3 ml/run_training.py [--symbol XAU_USD] [--models rf,xgb,lstm]
    python3 ml/run_training.py --csv data/XAU_USD_H1.csv --symbol XAU_USD

Environment:
    ML_MODEL_DIR   — output directory (default: ml/saved_models)
    ML_SYMBOLS     — comma-separated symbols (default: committed multi-symbol universe)
    ML_H1_CSV_DIR  — directory containing <SYMBOL>_H1.csv files (default: data)
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import datetime, timezone

UTC = timezone.utc
from pathlib import Path

import pandas as pd

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

from ml.model_paths import model_dir as _resolve_model_dir

MODEL_DIR = str(_resolve_model_dir())
from ml.symbol_universe import training_symbols as _training_symbols

DEFAULT_SYMBOLS = _training_symbols()
H1_CSV_DIR = os.getenv("ML_H1_CSV_DIR", "data")

# H1 files are preferred when available. These committed daily histories are
# the deterministic offline fallback for training and backtest rehearsal;
# they are never used as a live-price fallback by the inference path.
HISTORICAL_CSVS = {
    "XAU_USD": "XAUUSD_40Y.csv",
    "EUR_USD": "EURUSD_X_10Y.csv",
    "GBP_USD": "GBPUSD_X_10Y.csv",
    "BTC_USD": "BTC_USD_10Y.csv",
    "ETH_USD": "ETH_USD_10Y.csv",
    "CL_F": "CL_F_10Y.csv",
    "SI_F": "SI_F_10Y.csv",
    "GC_F": "GC_F_10Y.csv",
}

# Internal data-layer symbols are intentionally provider-neutral.  Yahoo uses
# different spellings for FX, crypto, and futures; passing the internal form
# directly made every non-committed symbol look delisted.
YFINANCE_SYMBOLS = {
    "XAU_USD": "GC=F",
    # Yahoo's XAGUSD=X endpoint is unavailable in this environment; SI=F is
    # the same USD-denominated silver market and is already used by the macro
    # cross-asset feed.
    "XAG_USD": "SI=F",
    "EUR_USD": "EURUSD=X",
    "GBP_USD": "GBPUSD=X",
    "USD_JPY": "JPY=X",
    "AUD_USD": "AUDUSD=X",
    "NZD_USD": "NZDUSD=X",
    "USD_CAD": "CAD=X",
    "USD_CHF": "CHF=X",
    "BTC_USD": "BTC-USD",
    "ETH_USD": "ETH-USD",
    "CL_F": "CL=F",
    "SI_F": "SI=F",
    "GC_F": "GC=F",
}


def load_h1_csv(symbol: str, csv_dir: str = H1_CSV_DIR) -> pd.DataFrame | None:
    """Load H1 OHLCV data from a local CSV file.

    Looks for <csv_dir>/<SYMBOL>_H1.csv (e.g. data/XAU_USD_H1.csv).
    Returns None if the file does not exist.
    """
    path = Path(csv_dir) / f"{symbol}_H1.csv"
    if not path.exists():
        return None

    logger.info("Loading H1 data from %s ...", path)
    df = pd.read_csv(path, parse_dates=["timestamp"])
    df = df.rename(columns={"timestamp": "datetime"})
    df.columns = [c.lower() for c in df.columns]
    required = {"open", "high", "low", "close"}
    if not required.issubset(df.columns):
        logger.warning(
            "CSV missing required columns %s — skipping",
            required - set(df.columns),
        )
        return None
    if "volume" not in df.columns:
        df["volume"] = 0
    df["datetime"] = pd.to_datetime(df["datetime"], utc=True, errors="coerce")
    df = df.set_index("datetime")[["open", "high", "low", "close", "volume"]].sort_index().dropna()
    logger.info("  %d H1 bars loaded for %s", len(df), symbol)
    return df


def load_committed_history(symbol: str) -> tuple[pd.DataFrame, str] | None:
    """Load a named repository OHLCV history and return its provenance."""
    filename = HISTORICAL_CSVS.get(symbol.upper())
    if not filename:
        return None
    path = Path("data") / filename
    if not path.exists():
        return None
    df = pd.read_csv(path)
    df.columns = [str(c).strip().lower() for c in df.columns]
    date_col = "timestamp" if "timestamp" in df.columns else "date"
    if date_col not in df.columns:
        logger.warning("Committed history %s has no date/timestamp column — skipping", path)
        return None
    df = df.rename(columns={date_col: "datetime"})
    required = {"open", "high", "low", "close"}
    if not required.issubset(df.columns):
        logger.warning("Committed history %s missing required columns %s — skipping", path, required - set(df.columns))
        return None
    if "volume" not in df.columns:
        df["volume"] = 0.0
    df["datetime"] = pd.to_datetime(df["datetime"], utc=True, errors="coerce")
    df = (
        df.sort_values("datetime")
        .drop_duplicates("datetime")
        .set_index("datetime")[["open", "high", "low", "close", "volume"]]
        .dropna()
    )
    logger.info("Loading committed %s history from %s (%d bars)", symbol, path, len(df))
    return df, str(path)


def fetch_ohlcv_yfinance(
    symbol: str,
    period: str = "2y",
    interval: str = "1d",
) -> pd.DataFrame:
    """Fallback: download OHLCV data from Yahoo Finance (daily bars)."""
    try:
        import yfinance as yf  # type: ignore[import-untyped]
    except ImportError:
        raise RuntimeError("yfinance not installed — run: pip install yfinance") from None

    provider_symbol = YFINANCE_SYMBOLS.get(symbol.upper(), symbol)
    logger.info("Fetching %s (%s) from yfinance (%s, %s)...", symbol, provider_symbol, period, interval)
    ticker = yf.Ticker(provider_symbol)
    df = ticker.history(period=period, interval=interval)
    if df.empty:
        raise ValueError(f"No data returned for {symbol}")

    df.columns = [c.lower() for c in df.columns]
    df = df[["open", "high", "low", "close", "volume"]].dropna()
    logger.info("  %d daily bars fetched for %s", len(df), symbol)
    return df


def load_data(
    symbol: str,
    csv_path: str | None,
    period: str,
    *,
    return_source: bool = False,
) -> pd.DataFrame | tuple[pd.DataFrame, str]:
    """Load training data: explicit CSV > H1 CSV > committed history > yfinance.

    The default return remains a DataFrame for existing callers. The runner
    opts into ``return_source`` so manifests record the actual history used.
    """

    def result(frame: pd.DataFrame, source: str):
        return (frame, source) if return_source else frame

    if csv_path:
        logger.info("Loading explicit CSV: %s", csv_path)
        df = pd.read_csv(csv_path, parse_dates=["timestamp"])
        df.columns = [c.lower() for c in df.columns]
        if "timestamp" in df.columns:
            df = df.rename(columns={"timestamp": "datetime"})
        if "volume" not in df.columns:
            df["volume"] = 0
        if "datetime" in df.columns:
            df["datetime"] = pd.to_datetime(df["datetime"], utc=True, errors="coerce")
            df = df.set_index("datetime")[["open", "high", "low", "close", "volume"]].sort_index().dropna()
        else:
            df = df[["open", "high", "low", "close", "volume"]].dropna()
        logger.info("  %d bars loaded from %s", len(df), csv_path)
        return result(df, csv_path)

    h1 = load_h1_csv(symbol)
    if h1 is not None:
        return result(h1, str(Path(H1_CSV_DIR) / f"{symbol}_H1.csv"))

    committed = load_committed_history(symbol)
    if committed is not None:
        return result(*committed)

    # Last resort: yfinance (daily bars, less data)
    logger.warning(
        "No H1 CSV found for %s — falling back to yfinance daily data. "
        "For better accuracy place data/%s_H1.csv in the data/ directory.",
        symbol,
        symbol,
    )
    return result(fetch_ohlcv_yfinance(symbol, period=period), f"yfinance:{symbol}:{period}")


def run_pipeline(
    symbol: str,
    model_types: list[str],
    model_dir: str,
    csv_path: str | None = None,
    period: str = "2y",
) -> dict:
    """Load data and run the full training pipeline for one symbol."""
    # ml/training.py is shadowed by ml/training/ package — load directly
    import importlib.util as _ilu

    _spec = _ilu.spec_from_file_location(
        "ml_training_module",
        os.path.join(Path(__file__).parent, "training.py"),
    )
    _mod = _ilu.module_from_spec(_spec)  # type: ignore[arg-type]
    _spec.loader.exec_module(_mod)  # type: ignore[union-attr]
    train_ml_pipeline = _mod.train_ml_pipeline

    loaded = load_data(symbol, csv_path, period, return_source=True)
    if isinstance(loaded, tuple):
        df, data_source = loaded
    else:  # compatibility with older integrations that stubbed load_data
        df = loaded
        data_source = csv_path or f"data/{symbol}_H1.csv"

    # Sanitise symbol for directory name (e.g. XAU_USD → XAU_USD)
    safe_sym = symbol.replace("=", "").replace("/", "").replace("\\", "")
    out_dir = Path(model_dir) / safe_sym
    Path(out_dir).mkdir(parents=True, exist_ok=True)

    logger.info("Training models for %s → %s (%d bars)", symbol, out_dir, len(df))
    results = train_ml_pipeline(
        df=df,
        model_types=model_types,
        prediction_horizon=1,
        test_size=0.2,
        model_dir=out_dir,
    )

    # Write a manifest so the app knows which weights are available
    manifest = {
        "symbol": symbol,
        "trained_at": datetime.now(UTC).isoformat(),
        "data_source": data_source,
        "rows": len(df),
        "models": {},
    }
    for name, info in results.items():
        manifest["models"][name] = {  # type: ignore[index]
            "path": info.get("model_path", ""),
            "metrics": {k: v for k, v in (info.get("metrics") or {}).items() if isinstance(v, int | float)},
        }

    manifest_path = Path(out_dir) / "manifest.json"
    with Path(manifest_path).open("w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    logger.info("Manifest written: %s", manifest_path)

    # ── Register trained models with ModelRegistry ────────────────────────────
    # Each model artifact is registered as a staging version.  Promotion to
    # production requires the Sharpe gate to pass (ModelRegistry.promote()).
    _register_with_model_registry(results, symbol, out_dir)

    return results


def _register_with_model_registry(
    results: dict,
    symbol: str,
    out_dir: Path,
) -> None:
    """Register each trained model artifact with ModelRegistry (staging state).

    Errors are non-fatal — the training artifacts are already saved to disk.
    The registry is a convenience layer for integrity verification and
    promotion gating; missing it does not break inference.
    """
    try:
        from ml.model_registry import ModelRegistry

        reg = ModelRegistry()
        for name, info in results.items():
            model_path = info.get("model_path", "")
            if not model_path or not Path(model_path).exists():
                logger.debug("ModelRegistry: skipping %s — no artifact at %s", name, model_path)
                continue
            metrics = {k: v for k, v in (info.get("metrics") or {}).items() if isinstance(v, int | float)}
            version_name = f"{symbol}_{name}_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}"
            try:
                entry = reg.register(
                    name=version_name,
                    file_path=Path(model_path),
                    symbol=symbol,
                    oos_accuracy=float(metrics.get("oos_accuracy", metrics.get("accuracy", 0.0))),
                    oos_auc=float(metrics.get("oos_auc", metrics.get("auc", 0.0))),
                    oos_p_value=float(metrics.get("oos_p_value", metrics.get("p_value", 1.0))),
                    sharpe_gate_passed=bool(metrics.get("sharpe_gate_passed", False)),
                    n_trades=int(metrics["n_trades"]) if metrics.get("n_trades") is not None else None,
                    feature_count=int(metrics.get("feature_count", 0)),
                    notes=f"Registered by ml/run_training.py ({name})",
                    data_end=metrics.get("data_end") if isinstance(metrics.get("data_end"), str) else None,  # type: ignore[arg-type]
                    sharpe=float(metrics["sharpe"]) if metrics.get("sharpe") is not None else None,
                    oos_majority_baseline_accuracy=metrics.get("oos_majority_baseline_accuracy"),
                    oos_auc_ci_low=metrics.get("oos_auc_ci_low"),
                    oos_balanced_accuracy=metrics.get("oos_balanced_accuracy"),
                    oos_base_rate=metrics.get("oos_base_rate"),
                )
                logger.info(
                    "ModelRegistry: registered '%s'  sha256=%s…  state=staging",
                    version_name,
                    entry.get("sha256", "")[:16],
                )
            except Exception as reg_exc:
                logger.warning("ModelRegistry: failed to register %s: %s", name, reg_exc)
    except ImportError:
        logger.debug("ModelRegistry not available — skipping registry registration")
    except Exception as exc:
        logger.warning("ModelRegistry: registration error (non-fatal): %s", exc)


def main():
    parser = argparse.ArgumentParser(description="HOPEFX ML training pipeline")
    parser.add_argument(
        "--symbol",
        default=None,
        help="Single symbol to train (overrides ML_SYMBOLS)",
    )
    parser.add_argument("--csv", default=None, help="Explicit path to OHLCV CSV file")
    parser.add_argument(
        "--period",
        default="2y",
        help="yfinance fallback period (default: 2y)",
    )
    parser.add_argument(
        "--models",
        default="random_forest,xgboost",
        help="Comma-separated model types: random_forest,xgboost,lstm",
    )
    parser.add_argument(
        "--model-dir",
        default=MODEL_DIR,
        help="Output directory for saved weights",
    )
    args = parser.parse_args()

    symbols = [args.symbol] if args.symbol else DEFAULT_SYMBOLS
    model_types = [m.strip() for m in args.models.split(",")]

    logger.info("=" * 60)
    logger.info("HOPEFX ML Training Pipeline")
    logger.info("Symbols: %s", symbols)
    logger.info("Models:  %s", model_types)
    logger.info("Data:    H1 CSV, committed multi-symbol OHLCV history, or yfinance fallback")
    logger.info("Output:  %s", args.model_dir)
    logger.info("=" * 60)

    all_ok = True
    for sym in symbols:
        try:
            results = run_pipeline(
                sym,
                model_types,
                args.model_dir,
                csv_path=args.csv,
                period=args.period,
            )
            for name, info in results.items():
                m = info.get("metrics") or {}
                acc = m.get("accuracy", m.get("rmse", "n/a"))
                logger.info("  %-20s %-15s metric=%s", sym, name, acc)
        except Exception:
            logger.exception("Failed for %s", sym)
            all_ok = False

    if not all_ok:
        sys.exit(1)
    logger.info("Training complete. Weights saved to %s", args.model_dir)


if __name__ == "__main__":
    main()
