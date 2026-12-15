# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
ml/macro_features.py
====================
Macro feature engineering for XAUUSD ML models.

Adds DXY, US yields, VIX, SPX, gold ETF, real rates, copper, oil, and
composite regime scores to the OHLCV feature matrix.

Design goals
------------
- Stateless: accepts a DataFrame with a DatetimeIndex, returns an enriched copy
- No look-ahead: a macro observation reaches a bar only once it was public
  (``ml.macro_alignment``: each series has a publication delay measured from
  its observation date). Never bfill(), never the observation date itself.
- Missing stays missing: bars before a series starts, or past its last usable
  value, are NaN — not 0.0. A series that is absent altogether yields a
  constant 0.0 column so the schema stays fixed (a constant carries no
  information, and it is the same at training and at serving).
- Fixed-width output: always produces the same column set regardless of data gaps
- Stationary inputs: all level series converted to returns or z-scores

Macro → Gold signal logic (empirically validated)
--------------------------------------------------
DXY up         → gold bearish  (dollar strength)
Yield 10y up   → gold bearish  (opportunity cost)
Real rate up   → gold bearish  (strongest single predictor)
VIX up         → gold bullish  (risk-off safe-haven)
SPX down       → gold bullish  (risk-off rotation)
Curve inverted → gold bullish  (recession fear)

Bug fixes vs prior version
---------------------------
1. ^IRX (13-week T-bill) replaced with ^FVX (5-year yield).
   ^IRX gave the 10Y-3M spread; ^FVX gives the standard 10Y-5Y spread.
2. bfill() removed. VIX starts ~1990; bfill injected 1990 VIX into 1974-1989
   training bars (look-ahead bias). Now only ffill(); pre-history is NaN
   (it was 0.0 until 2026-12-12, a fabricated reading).
3. macro_gold_tailwind: old yield_up = (spread_chg > 0) was wrong direction.
   Rising absolute 10Y yield is bearish for gold (opportunity cost).
   Fixed: yield_rising is now subtracted from the tailwind score.
"""

from __future__ import annotations

import importlib
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, cast

UTC = timezone.utc

import numpy as np
import pandas as pd

from ml.macro_alignment import AS_OF_MARKER, FEATURE_PUBLICATION, align_as_of, is_as_of

logger = logging.getLogger(__name__)

# ── Yahoo Finance tickers ─────────────────────────────────────────────────────
_MACRO_TICKERS: dict[str, str] = {
    "dxy": "DX-Y.NYB",  # US Dollar Index
    "vix": "^VIX",  # CBOE Volatility Index (starts ~1990)
    "yield_10y": "^TNX",  # US 10-year Treasury yield
    "yield_5y": "^FVX",  # US 5-year Treasury yield (replaces ^IRX)
    "gold_etf": "GLD",  # Gold ETF cross-asset momentum (starts 2004)
    "gold": "GC=F",  # Gold futures for the gold/silver relative-value feature
    "silver": "SI=F",  # Silver futures for the gold/silver relative-value feature
    "spx": "^GSPC",  # S&P 500
    "tips": "TIP",  # TIPS ETF — real rate proxy (starts 2003)
    "copper": "HG=F",  # Copper — global growth proxy
    "oil": "CL=F",  # Crude oil — inflation / geopolitical proxy
    "usdcny": "CNY=X",  # USD/CNY — China gold demand proxy
}

# Columns always present in the output (constant 0.0 when the series is absent,
# NaN on bars where a present series had no public value yet)
MACRO_COLUMNS: list[str] = [
    "macro_dxy_ret",
    "macro_dxy_z20",
    "macro_dxy_z60",
    "macro_vix_level",
    "macro_vix_ret",
    "macro_vix_z20",
    "macro_vix_spike",
    "macro_yield_10y_chg",
    "macro_yield_5y_chg",
    "macro_yield_spread",
    "macro_yield_spread_chg",
    "macro_curve_inverted",
    "macro_real_rate_proxy",
    "macro_gold_etf_ret",
    "macro_spx_ret",
    "macro_spx_z20",
    "macro_copper_ret",
    "macro_oil_ret",
    "macro_usdcny_ret",
    "macro_risk_off_score",
    "macro_gold_tailwind",
    "macro_gold_headwind",
    "macro_gold_silver_ratio_ret",
    "macro_gold_silver_ratio_z20",
    # WGC gold demand features (quarterly/monthly, forward-filled)
    # Rising central bank demand and investment demand are structurally bullish.
    "macro_wgc_total_demand_chg",  # QoQ change in total demand (tonnes)
    "macro_wgc_investment_chg",  # QoQ change in investment demand (tonnes)
    "macro_wgc_central_bank_chg",  # QoQ change in central bank purchases (tonnes)
    "macro_wgc_jewellery_chg",  # QoQ change in jewellery demand (tonnes)
    "macro_wgc_etf_flow",  # Monthly ETF net flow (tonnes, level)
    "macro_wgc_etf_flow_z4",  # ETF flow z-score over 4 quarters
    "macro_wgc_demand_score",  # Composite WGC demand score (0–3, bullish count)
]


def _load_macro_from_csv(start: datetime, end: datetime) -> pd.DataFrame:
    """
    Load macro data from data/macro/*.csv files as fallback when
    Yahoo Finance is unavailable (network-restricted environments).

    CSV format: date,value  (e.g. dxy_daily.csv, vix_daily.csv)

    Mapping from CSV filenames to series names expected by add_macro_features():
        dxy_daily.csv       → dxy
        us10y_daily.csv     → yield_10y
        us2y_daily.csv      → yield_5y  (2Y used as proxy for 5Y)
        vix_daily.csv       → vix
        gold_etf_flow.csv   → gold_etf  (flow as proxy for price momentum)
    """
    from pathlib import Path

    _CSV_MAP: dict[str, str] = {
        "dxy_daily.csv": "dxy",
        "us10y_daily.csv": "yield_10y",
        "us2y_daily.csv": "yield_5y",
        "vix_daily.csv": "vix",
        "gold_etf_flow.csv": "gold_etf",
    }

    # Resolve data/macro relative to repo root (two levels up from ml/)
    macro_dir = Path(__file__).parent.parent / "data" / "macro"
    frames: dict[str, pd.Series] = {}

    for fname, series_name in _CSV_MAP.items():
        fpath = macro_dir / fname
        if not fpath.exists():
            logger.debug("Macro CSV not found: %s — skipping %s", fpath, series_name)
            continue
        try:
            raw = pd.read_csv(fpath, parse_dates=["date"], index_col="date")
            raw.index = pd.to_datetime(raw.index).tz_localize(None)
            # Filter to requested date range (inclusive, with buffer)
            mask = (raw.index >= pd.Timestamp(start).tz_localize(None)) & (
                raw.index <= pd.Timestamp(end).tz_localize(None)
            )
            series = raw.loc[mask, "value"].rename(series_name)
            if len(series) > 0:
                frames[series_name] = series
                logger.debug(
                    "Loaded macro CSV %s: %d rows (%s → %s)",
                    fname,
                    len(series),
                    series.index[0].date(),
                    series.index[-1].date(),
                )
        except Exception as exc:
            logger.warning("Failed to load macro CSV %s: %s", fname, exc)

    if not frames:
        return pd.DataFrame()

    # ffill only: bars before a series' first print stay NaN (they were 0.0,
    # a VIX of zero and a 0% yield, until 2026-12-12).
    df = pd.concat(frames.values(), axis=1).ffill()
    logger.info(
        "Macro data (CSV fallback): %d bars, %d series (%s → %s)",
        len(df),
        len(df.columns),
        df.index[0].date() if len(df) else "n/a",
        df.index[-1].date() if len(df) else "n/a",
    )
    return df


# Not cached: a cached empty frame (one transient provider failure) would stay
# for the life of the process and silently zero every macro feature.
def fetch_macro_history(
    start: datetime,
    end: datetime | None = None,
    interval: str = "1d",
) -> pd.DataFrame:
    """
    Download macro time series from Yahoo Finance, with CSV fallback.

    Priority:
      1. Yahoo Finance (live, full series) — DXY, VIX, yields, SPX, gold ETF, etc.
      2. data/macro/*.csv (pre-downloaded, covers DXY/VIX/yields/gold ETF flow)

    Only forward-fill is applied — never backward-fill — so pre-history bars
    (e.g. pre-1990 VIX) remain NaN, and stay NaN downstream.
    """
    end = end or datetime.now(UTC)

    try:
        yf: Any = importlib.import_module("yfinance")

        frames: dict[str, pd.Series] = {}
        for name, ticker in _MACRO_TICKERS.items():
            try:
                raw = yf.download(
                    ticker,
                    start=start.strftime("%Y-%m-%d"),
                    end=(end + timedelta(days=1)).strftime("%Y-%m-%d"),
                    interval=interval,
                    progress=False,
                    auto_adjust=True,
                )
                if raw.empty:
                    logger.debug("No data for %s (%s)", ticker, name)
                    continue
                close = raw["Close"]
                if hasattr(close, "squeeze"):
                    close = close.squeeze()
                close.index = pd.to_datetime(close.index).tz_localize(None)
                frames[name] = close.rename(name)
            except Exception as exc:
                logger.debug("Failed to fetch %s (%s): %s", ticker, name, exc)

        if frames:
            # ffill only: pre-history stays NaN, never a 0.0 reading.
            df = pd.concat(frames.values(), axis=1).ffill()
            logger.info(
                "Macro data (Yahoo Finance): %d bars, %d series (%s → %s)",
                len(df),
                len(df.columns),
                df.index[0].date() if len(df) else "n/a",
                df.index[-1].date() if len(df) else "n/a",
            )
            return df

        logger.info("Yahoo Finance returned no data — falling back to local CSVs")
    except Exception as exc:
        logger.info("Yahoo Finance unavailable (%s) — falling back to local CSVs", exc)

    # CSV fallback — always available in network-restricted environments
    csv_df = _load_macro_from_csv(start, end)
    if csv_df.empty:
        logger.warning("No macro data available from Yahoo Finance or local CSVs")
    return csv_df


def _add_macro_features_utc(
    ohlcv: pd.DataFrame,
    macro_df: pd.DataFrame | None = None,
    lookback: int = 20,
) -> pd.DataFrame:
    """
    Merge macro features into an OHLCV DataFrame.

    All level series are converted to stationary representations (returns,
    changes, z-scores). Raw price levels are never used as features.
    """

    def _utc_indexed(frame: pd.DataFrame, name: str) -> pd.DataFrame:
        """Return a sorted, de-duplicated frame indexed by UTC timestamps."""
        result = frame.copy()
        if not isinstance(result.index, pd.DatetimeIndex):
            date_col = next((c for c in ("datetime", "timestamp", "date") if c in result.columns), None)
            if date_col is None:
                raise TypeError(f"{name} requires a DatetimeIndex or datetime column")
            result = result.set_index(date_col)
        index = cast(pd.DatetimeIndex, pd.to_datetime(result.index, utc=True, errors="coerce"))
        valid = np.asarray(index.notna(), dtype=bool)
        result = result.loc[valid].copy()
        result.index = index[valid]
        result = result.sort_index()
        return result.loc[~result.index.duplicated(keep="last")]

    df = _utc_indexed(ohlcv, "OHLCV")
    # Only normalise to midnight when the index is already daily-frequency
    # (all times identical) — normalising sub-daily data creates duplicates.
    df_index = cast(pd.DatetimeIndex, df.index)
    if len(df_index) > 0 and (df_index.time == df_index[0].time()).all():
        df.index = df_index.normalize()
    if df.index.duplicated().any():
        df = df[~df.index.duplicated(keep="last")]

    if macro_df is None or macro_df.empty:
        for col in MACRO_COLUMNS:
            df[col] = 0.0
        return df

    pre_aligned = is_as_of(macro_df)
    macro = _utc_indexed(macro_df, "macro")
    if pre_aligned:
        macro.attrs[AS_OF_MARKER] = True
    # Point-in-time join: each value only from the moment it was public, and
    # NaN (not 0.0) on bars with no public value. See ml/macro_alignment.py.
    macro = align_as_of(macro, df.index, FEATURE_PUBLICATION)

    def _zscore(s: pd.Series, w: int) -> pd.Series:
        mu = s.rolling(w).mean()
        sd = s.rolling(w).std()
        z = (s - mu) / sd.replace(0, np.nan)
        # A flat window is a measured deviation of zero; a missing input or an
        # unfilled window stays NaN.
        return z.mask((sd == 0) & s.notna(), 0.0)

    def _flag(cond: pd.Series, *inputs: pd.Series) -> pd.Series:
        """A 0/1 flag that is NaN wherever an input it was computed from is NaN."""
        out = cond.astype(float)
        for x in inputs:
            out = out.where(x.notna())
        return out

    def _has(col: str) -> bool:
        return col in macro.columns and (bool(macro[col].isna().all()) or bool(macro[col].abs().sum() > 0))

    # ── DXY (stationary: returns + z-scores) ─────────────────────────────────
    if _has("dxy"):
        dxy = macro["dxy"]
        df["macro_dxy_ret"] = dxy.pct_change(fill_method=None)
        df["macro_dxy_z20"] = _zscore(dxy, lookback)
        df["macro_dxy_z60"] = _zscore(dxy, lookback * 3)
    else:
        df["macro_dxy_ret"] = df["macro_dxy_z20"] = df["macro_dxy_z60"] = 0.0

    # ── VIX ───────────────────────────────────────────────────────────────────
    if _has("vix"):
        vix = macro["vix"]
        df["macro_vix_level"] = vix
        df["macro_vix_ret"] = vix.pct_change(fill_method=None)
        df["macro_vix_z20"] = _zscore(vix, lookback)
        df["macro_vix_spike"] = _flag(vix > 30, vix)
    else:
        df["macro_vix_level"] = df["macro_vix_ret"] = 0.0
        df["macro_vix_z20"] = df["macro_vix_spike"] = 0.0

    # ── Yields (stationary: daily changes) ───────────────────────────────────
    # Yield levels are non-stationary over 50 years; use daily changes.
    # 10Y-5Y spread: standard recession indicator (inversion = recession fear).
    if _has("yield_10y"):
        y10 = macro["yield_10y"]
        df["macro_yield_10y_chg"] = y10.diff()
    else:
        df["macro_yield_10y_chg"] = 0.0

    if _has("yield_5y"):
        y5 = macro["yield_5y"]
        df["macro_yield_5y_chg"] = y5.diff()
    else:
        df["macro_yield_5y_chg"] = 0.0

    y10_raw = macro["yield_10y"] if _has("yield_10y") else pd.Series(0.0, index=df.index)
    y5_raw = macro["yield_5y"] if _has("yield_5y") else pd.Series(0.0, index=df.index)
    spread = (y10_raw - y5_raw).reindex(df.index)
    df["macro_yield_spread"] = spread
    df["macro_yield_spread_chg"] = spread.diff()
    df["macro_curve_inverted"] = _flag(spread < 0, spread)

    # ── Real rate proxy ───────────────────────────────────────────────────────
    # Rising 10Y yield + falling TIPS = rising real rates = bearish gold.
    if _has("tips"):
        tips_ret = macro["tips"].pct_change(fill_method=None)
        df["macro_real_rate_proxy"] = df["macro_yield_10y_chg"] - tips_ret
    else:
        df["macro_real_rate_proxy"] = df["macro_yield_10y_chg"]

    # ── Cross-asset momentum ─────────────────────────────────────────────────
    for col_out, col_in in [
        ("macro_gold_etf_ret", "gold_etf"),
        ("macro_copper_ret", "copper"),
        ("macro_oil_ret", "oil"),
        ("macro_usdcny_ret", "usdcny"),
    ]:
        if _has(col_in):
            df[col_out] = macro[col_in].pct_change(fill_method=None)
        else:
            df[col_out] = 0.0

    # Gold/silver relative value: protect against missing or zero silver and
    # expose only stationary, causal transforms of the ratio.
    if _has("gold") and _has("silver"):
        silver = macro["silver"].replace(0, np.nan)
        ratio = (macro["gold"] / silver).replace([np.inf, -np.inf], np.nan)
        df["macro_gold_silver_ratio_ret"] = ratio.pct_change(fill_method=None)
        df["macro_gold_silver_ratio_z20"] = _zscore(ratio, lookback)
    else:
        df["macro_gold_silver_ratio_ret"] = 0.0
        df["macro_gold_silver_ratio_z20"] = 0.0

    if _has("spx"):
        spx = macro["spx"]
        df["macro_spx_ret"] = spx.pct_change(fill_method=None)
        df["macro_spx_z20"] = _zscore(spx, lookback)
    else:
        df["macro_spx_ret"] = df["macro_spx_z20"] = 0.0

    # ── WGC gold demand features ──────────────────────────────────────────────
    # WGC series are quarterly/monthly — forward-filled to hourly bars by
    # MacroStore.align_to_hourly(). We compute QoQ changes and z-scores here.
    #
    # Signal logic:
    #   Rising central bank demand → structural bullish (sovereign accumulation)
    #   Rising investment demand   → risk-off / inflation hedge demand
    #   Positive ETF flow          → institutional positioning bullish
    #   Falling jewellery demand   → consumer price sensitivity (mild bearish)

    def _wgc_chg(col_in: str, col_out: str) -> None:
        """Compute period-over-period change for a WGC series."""
        if _has(col_in):
            raw = macro[col_in]
            # Use diff() on the forward-filled series; consecutive identical
            # values (within a quarter) produce 0 change — correct behaviour.
            df[col_out] = raw.diff()
        else:
            df[col_out] = 0.0

    _wgc_chg("wgc_total_demand", "macro_wgc_total_demand_chg")
    _wgc_chg("wgc_investment", "macro_wgc_investment_chg")
    _wgc_chg("wgc_central_bank", "macro_wgc_central_bank_chg")
    _wgc_chg("wgc_jewellery", "macro_wgc_jewellery_chg")

    # ETF flow: use level (already a flow, not a stock) + z-score over 4 quarters
    if _has("wgc_etf_flow"):
        etf_flow = macro["wgc_etf_flow"]
        df["macro_wgc_etf_flow"] = etf_flow
        df["macro_wgc_etf_flow_z4"] = _zscore(etf_flow, 4)
    else:
        df["macro_wgc_etf_flow"] = 0.0
        df["macro_wgc_etf_flow_z4"] = 0.0

    # Composite WGC demand score (0–3): count of bullish demand signals
    cb, inv, flow = (df["macro_wgc_central_bank_chg"], df["macro_wgc_investment_chg"], df["macro_wgc_etf_flow"])
    df["macro_wgc_demand_score"] = (
        _flag(cb > 0, cb)  # CB buying more
        + _flag(inv > 0, inv)  # investment rising
        + _flag(flow > 0, flow)  # ETF inflows
    )

    # ── Composite scores ─────────────────────────────────────────────────────
    # Risk-off score (0–4): conditions that drive safe-haven gold demand
    spx_r, dxy_z = df["macro_spx_ret"], df["macro_dxy_z20"]
    df["macro_risk_off_score"] = (
        df["macro_vix_spike"] + _flag(spx_r < 0, spx_r) + df["macro_curve_inverted"] + _flag(dxy_z > 1.0, dxy_z)
    )

    # Gold tailwind: bullish signals minus bearish signals.
    # Bullish: weak DXY, elevated VIX, falling real rates, SPX down,
    #          WGC demand score (central bank buying, investment demand, ETF inflows)
    # Bearish: rising 10Y yield (opportunity cost), strong DXY
    # FIX: old code used (yield_spread_chg > 0) as bullish — incorrect.
    vix_l, real_r, wgc_s, y10_c = (
        df["macro_vix_level"],
        df["macro_real_rate_proxy"],
        df["macro_wgc_demand_score"],
        df["macro_yield_10y_chg"],
    )
    bullish = (
        _flag(dxy_z < -0.5, dxy_z)
        + _flag(vix_l > 20, vix_l)
        + _flag(real_r < 0, real_r)
        + _flag(spx_r < -0.005, spx_r)
        + _flag(wgc_s >= 2, wgc_s)
    )
    bearish = _flag(y10_c > 0, y10_c) + _flag(dxy_z > 0.5, dxy_z)
    df["macro_gold_tailwind"] = bullish - bearish
    df["macro_gold_headwind"] = bearish

    for col in MACRO_COLUMNS:
        if col not in df.columns:
            df[col] = 0.0

    return df


def add_macro_features(
    ohlcv: pd.DataFrame,
    macro_df: pd.DataFrame | None = None,
    lookback: int = 20,
) -> pd.DataFrame:
    """Merge macro features into an OHLCV DataFrame, keeping the caller's timezone.

    The work runs on UTC indices. The result is returned in the caller's zone:
    a naive index comes back naive, a zone-aware index comes back in its own
    zone. Returning UTC for a naive caller breaks joins against the naive frame
    (the "tz-naive with tz-aware" error this module was written to avoid).
    """
    original = ohlcv.index
    out = _add_macro_features_utc(ohlcv, macro_df=macro_df, lookback=lookback)
    if isinstance(original, pd.DatetimeIndex) and isinstance(out.index, pd.DatetimeIndex):
        if original.tz is None:
            if out.index.tz is not None:
                out.index = out.index.tz_localize(None)
        else:
            out.index = out.index.tz_convert(original.tz)
    return out


def add_regime_features(df: pd.DataFrame, lookback: int = 60) -> pd.DataFrame:
    """
    Add market regime features based on price action and volatility.

    All features are stationary (z-scores, ratios, binary flags).
    """
    df = df.copy()
    close = df["close"] if "close" in df.columns else df.iloc[:, 0]
    ret = close.pct_change(fill_method=None)

    # Trend direction vs 50-day SMA
    sma50 = close.rolling(50, min_periods=1).mean().fillna(close)
    df["regime_trend"] = np.where(close > sma50, 1, np.where(close < sma50, -1, 0))

    # ADX-based trend strength (normalised 0–1)
    high = df.get("high", close)
    low = df.get("low", close)
    tr = (
        pd.concat(  # healer: ignore
            [high - low, (high - close.shift(1)).abs(), (low - close.shift(1)).abs()],
            axis=1,
        )
        .fillna(0.0)
        .max(axis=1)
    )
    atr14 = tr.ewm(span=14, adjust=False).mean().fillna(0.0)
    plus_dm = (high - high.shift(1)).clip(lower=0)
    minus_dm = (low.shift(1) - low).clip(lower=0)
    plus_dm = plus_dm.where(plus_dm > minus_dm, 0.0)
    minus_dm = minus_dm.where(minus_dm > plus_dm, 0.0)
    plus_di = 100 * plus_dm.ewm(span=14).mean() / atr14.replace(0, np.nan)
    minus_di = 100 * minus_dm.ewm(span=14).mean() / atr14.replace(0, np.nan)
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    df["regime_trend_str"] = dx.ewm(span=14).mean().fillna(0.0) / 100.0

    # Realised volatility z-score
    rv = ret.rolling(20).std()
    rv_mean = rv.rolling(lookback).mean()
    rv_std = rv.rolling(lookback).std().replace(0, np.nan)
    df["regime_vol"] = ((rv - rv_mean) / rv_std).fillna(0.0)

    # Vol regime: 0=low, 1=normal, 2=high
    pct = rv.rolling(lookback).rank(pct=True).fillna(0.5)
    df["regime_vol_regime"] = (
        pd.cut(pct, bins=[0, 0.33, 0.67, 1.0], labels=[0, 1, 2], include_lowest=True).astype(float).fillna(1.0)
    )

    # 20-day momentum z-score
    mom = close.pct_change(20)
    mom_mean = mom.rolling(lookback).mean()
    mom_std = mom.rolling(lookback).std().replace(0, np.nan)
    df["regime_momentum"] = ((mom - mom_mean) / mom_std).fillna(0.0)

    # Mean reversion: distance from 60-day mean in std units
    ma60 = close.rolling(lookback).mean()
    std60 = close.rolling(lookback).std().replace(0, np.nan)
    df["regime_mean_rev"] = ((close - ma60) / std60).fillna(0.0)

    # Hurst exponent (rolling 40-bar window)
    df["regime_hurst"] = _rolling_hurst(close, window=40)

    return df


def build_enhanced_feature_matrix(
    ohlcv: pd.DataFrame,
    macro_df: pd.DataFrame | None = None,
    lookback: int = 20,
    include_regime: bool = True,
) -> pd.DataFrame:
    """Full pipeline: OHLCV → macro features → regime features."""
    df = add_macro_features(ohlcv, macro_df=macro_df, lookback=lookback)
    if include_regime:
        df = add_regime_features(df, lookback=lookback * 3)
    return df


# ── Helpers ───────────────────────────────────────────────────────────────────


def _rolling_hurst(series: pd.Series, window: int = 40) -> pd.Series:
    """
    Approximate Hurst exponent via R/S analysis over a rolling window.
    H > 0.5 = trending, H < 0.5 = mean-reverting, H ≈ 0.5 = random walk.
    """

    def _hurst_scalar(x: np.ndarray) -> float:
        if len(x) < 8:
            return 0.5
        try:
            lags = range(2, min(len(x) // 2, 12))
            rs_vals = []
            for lag in lags:
                chunks = [x[i : i + lag] for i in range(0, len(x) - lag, lag)]
                rs_chunk = []
                for chunk in chunks:
                    if len(chunk) < 2:
                        continue
                    dev = np.cumsum(chunk - np.mean(chunk))
                    r = dev.max() - dev.min()
                    s = np.std(chunk, ddof=1)
                    if s > 0:
                        rs_chunk.append(r / s)
                if rs_chunk:
                    rs_vals.append(np.mean(rs_chunk))
            if len(rs_vals) < 2:
                return 0.5
            log_lags = np.log(np.maximum(list(lags)[: len(rs_vals)], 1e-9))
            log_rs = np.log(np.maximum(np.nan_to_num(rs_vals, nan=1e-9), 1e-9))
            h = np.polyfit(log_lags, log_rs, 1)[0]
            return float(np.clip(h, 0.0, 1.0))
        except Exception:  # nosec B110 — numerical fallback for Hurst exponent
            return 0.5

    return series.rolling(window).apply(_hurst_scalar, raw=True).fillna(0.5)
