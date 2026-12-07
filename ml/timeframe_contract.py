"""Shared causal timeframe and scalping-label contract.

This module is deliberately independent of any provider.  Providers must return
closed UTC OHLCV bars; downstream training and serving use the same canonical
names.  It does not promote models or change the live signal universe.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

TIMEFRAMES: tuple[str, ...] = ("M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1", "MN1")
TIMEFRAME_MINUTES: dict[str, int] = {
    "M1": 1,
    "M5": 5,
    "M15": 15,
    "M30": 30,
    "H1": 60,
    "H4": 240,
    "D1": 1440,
    "W1": 10080,
    "MN1": 43200,
}
SCALPING_TIMEFRAMES = frozenset(("M1", "M5", "M15"))


@dataclass(frozen=True)
class TradingCostModel:
    """Round-trip costs expressed in price units and elapsed latency.

    ``spread`` is the full bid/ask spread in price units.  ``slippage`` is the
    one-way adverse price movement.  ``latency_ms`` is converted to bars using
    the timeframe duration and conservatively rounded up.
    """

    spread: float
    slippage: float
    commission: float = 0.0
    latency_ms: float = 0.0

    def __post_init__(self) -> None:
        if any(not np.isfinite(v) or v < 0 for v in (self.spread, self.slippage, self.commission, self.latency_ms)):
            raise ValueError("trading costs and latency must be finite and non-negative")

    def latency_bars(self, timeframe: str) -> int:
        minutes = timeframe_minutes(timeframe)
        return max(0, int(np.ceil(self.latency_ms / (minutes * 60_000))))

    @property
    def round_trip_price_cost(self) -> float:
        return float(self.spread + 2.0 * self.slippage + 2.0 * self.commission)


def normalize_timeframe(value: str) -> str:
    raw = str(value).strip().upper().replace(" ", "")
    aliases = {
        "1M": "M1",
        "5M": "M5",
        "15M": "M15",
        "30M": "M30",
        "1H": "H1",
        "4H": "H4",
        "1D": "D1",
        "D": "D1",
        "1W": "W1",
        "W": "W1",
        "1MO": "MN1",
        "MN": "MN1",
        "M": "MN1",
    }
    result = aliases.get(raw, raw)
    if result not in TIMEFRAMES:
        raise ValueError(f"unsupported timeframe {value!r}; expected one of {TIMEFRAMES}")
    return result


def timeframe_minutes(value: str) -> int:
    return TIMEFRAME_MINUTES[normalize_timeframe(value)]


def validate_closed_ohlcv(frame: pd.DataFrame, timeframe: str, *, now: pd.Timestamp | None = None) -> dict[str, object]:
    """Validate provider bars and reject a still-forming final candle."""
    tf = normalize_timeframe(timeframe)
    required = {"open", "high", "low", "close", "volume"}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"{tf}: missing OHLCV columns: {missing}")
    if not isinstance(frame.index, pd.DatetimeIndex):
        raise ValueError(f"{tf}: index must be a DatetimeIndex")
    idx = pd.DatetimeIndex(frame.index)
    if idx.tz is None:
        raise ValueError(f"{tf}: timestamps must be timezone-aware UTC")
    idx = idx.tz_convert("UTC")
    if idx.has_duplicates or not idx.is_monotonic_increasing:
        raise ValueError(f"{tf}: timestamps must be unique and increasing")
    values = frame[["open", "high", "low", "close", "volume"]].to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values[:, :4] <= 0).any() or (values[:, 4] < 0).any():
        raise ValueError(f"{tf}: OHLCV contains non-finite or non-positive prices")
    if (frame["high"].to_numpy() < frame[["open", "close"]].max(axis=1).to_numpy()).any():
        raise ValueError(f"{tf}: high is below open/close")
    if (frame["low"].to_numpy() > frame[["open", "close"]].min(axis=1).to_numpy()).any():
        raise ValueError(f"{tf}: low is above open/close")
    reference = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now).tz_convert("UTC")
    complete_before = reference.floor(f"{timeframe_minutes(tf)}min")
    closed = idx < complete_before
    if len(closed) and not bool(closed[-1]):
        frame.drop(frame.index[-1], inplace=True)
    deltas = idx.to_series().diff().dropna().dt.total_seconds() / 60.0
    expected = timeframe_minutes(tf)
    gaps = int((deltas > expected * 1.5).sum())
    return {
        "timeframe": tf,
        "rows": int(len(frame)),
        "start": idx[0].isoformat() if len(idx) else None,
        "end": idx[-1].isoformat() if len(idx) else None,
        "gaps_gt_1_5x": gaps,
        "provider_bars_are_closed": True,
    }


def make_cost_aware_scalping_labels(
    frame: pd.DataFrame,
    *,
    timeframe: str,
    horizon_bars: int = 12,
    take_profit_atr: float = 1.0,
    stop_loss_atr: float = 1.0,
    costs: TradingCostModel,
) -> pd.DataFrame:
    """Create leakage-safe, cost-adjusted long/short outcome labels.

    The label is evaluated only after the entry becomes executable, including
    latency bars.  A class is positive only when TP is reached before SL and the
    net return after round-trip costs is positive.  Ambiguous same-bar TP/SL
    touches are labelled 0 rather than resolved optimistically.
    """
    tf = normalize_timeframe(timeframe)
    if horizon_bars < 1 or take_profit_atr <= 0 or stop_loss_atr <= 0:
        raise ValueError("horizon and ATR barriers must be positive")
    validate_closed_ohlcv(frame.copy(), tf)
    out = frame.copy()
    # A bar with a missing high, low, or close has no true range. Mark it NaN
    # explicitly; rolling(min_periods=14) then yields NaN for the windows it touches.
    valid_bar = out[["high", "low", "close"]].notna().all(axis=1)
    tr = pd.concat(
        [out.high - out.low, (out.high - out.close.shift()).abs(), (out.low - out.close.shift()).abs()], axis=1
    ).max(axis=1)
    tr = tr.where(valid_bar)
    atr = tr.rolling(14, min_periods=14).mean()
    delay = costs.latency_bars(tf)
    n = len(out)
    long_label = np.full(n, np.nan)
    short_label = np.full(n, np.nan)
    net_long = np.full(n, np.nan)
    net_short = np.full(n, np.nan)
    for i in range(n):
        entry_i = i + delay
        end_i = entry_i + horizon_bars
        if not np.isfinite(atr.iloc[i]) or end_i >= n:
            continue
        entry = float(out.close.iloc[entry_i])
        risk = float(atr.iloc[i])
        cost = costs.round_trip_price_cost
        long_tp, long_sl = entry + take_profit_atr * risk, entry - stop_loss_atr * risk
        short_tp, short_sl = entry - take_profit_atr * risk, entry + stop_loss_atr * risk
        highs = out.high.iloc[entry_i + 1 : end_i + 1].to_numpy(float)
        lows = out.low.iloc[entry_i + 1 : end_i + 1].to_numpy(float)

        # Loop variables are bound as defaults; outcome() is only called below,
        # inside this same iteration, so each call sees this iteration's values.
        def outcome(
            tp: float,
            sl: float,
            side: int,
            highs: np.ndarray = highs,
            lows: np.ndarray = lows,
            cost: float = cost,
            risk: float = risk,
            end_i: int = end_i,
            entry: float = entry,
        ) -> tuple[float, float]:
            for hi, lo in zip(highs, lows, strict=True):
                hit_tp = hi >= tp if side == 1 else lo <= tp
                hit_sl = lo <= sl if side == 1 else hi >= sl
                if hit_tp and hit_sl:
                    return 0.0, -cost
                if hit_tp:
                    return float(max(0.0, take_profit_atr * risk - cost)), 1.0
                if hit_sl:
                    return float(-(stop_loss_atr * risk + cost)), 0.0
            exit_price = float(out.close.iloc[end_i])
            gross = (exit_price - entry) * side
            return gross - cost, float(gross > cost)

        net_long[i], long_label[i] = outcome(long_tp, long_sl, 1)
        net_short[i], short_label[i] = outcome(short_tp, short_sl, -1)
    out[f"label_{tf}_long"] = long_label
    out[f"label_{tf}_short"] = short_label
    out[f"net_{tf}_long"] = net_long
    out[f"net_{tf}_short"] = net_short
    out.attrs["label_contract"] = {
        "timeframe": tf,
        "horizon_bars": horizon_bars,
        "latency_bars": delay,
        "cost_model": costs.__dict__,
        "ambiguous_bar_policy": "abstain",
    }
    return out
