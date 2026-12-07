"""Rule-based premia and paper replications (pre-registered in QUANT_PREMIA_REPLICATION_2026-11-30.md).

Every strategy here is a fixed rule with no fitted parameter. Inputs are a wide frame of daily
closes (one column per symbol, UTC dates, development rows only); outputs are daily weights that
are known at t and applied to the return from t to t+1.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

CRYPTO = {"BTCUSD", "ETHUSD"}
COST_PER_UNIT = 1.25e-4
TARGET = 0.40  # MOP 2012 per-asset ex-ante vol target; Sharpe is invariant to it


def returns(closes: pd.DataFrame) -> pd.DataFrame:
    return np.log(closes).diff()  # healer: ignore: log of closes; assumes close > 0


def ann_factor(sym: str) -> float:
    return 365.0 if sym in CRYPTO else 252.0


def ewma_vol(r: pd.DataFrame) -> pd.DataFrame:
    """Annualised EWMA vol with centre of mass 60, each column on its own observed days."""
    out = {}
    for c in r.columns:
        s = r[c].dropna()
        out[c] = np.sqrt((s**2).ewm(com=60, min_periods=60).mean() * ann_factor(c))
    return pd.DataFrame(out).reindex(r.index).ffill()


def month_ends(index: pd.DatetimeIndex) -> pd.DatetimeIndex:
    s = pd.Series(index, index=index)
    return pd.DatetimeIndex(s.groupby(index.to_period("M")).max().to_numpy())


def hold_monthly(w_at_month_end: pd.DataFrame, index: pd.DatetimeIndex) -> pd.DataFrame:
    """Weights decided on month-end t apply from the next day until the next decision."""
    return w_at_month_end.reindex(index).ffill().shift(1)


def tsmom(closes: pd.DataFrame, months: int) -> pd.DataFrame:
    r = returns(closes)
    vol = ewma_vol(r)
    me = month_ends(closes.index)
    # assumes close > 0; ffill carries the last observed price
    look = np.log(closes).ffill().reindex(me)  # healer: ignore
    past = look - look.shift(months)
    w = np.sign(past) * TARGET / vol.reindex(me)
    return hold_monthly(w, closes.index)


def xsmom(closes: pd.DataFrame, months: int = 12, k: int = 3) -> pd.DataFrame:
    r = returns(closes)
    vol = ewma_vol(r)
    me = month_ends(closes.index)
    look = np.log(closes).ffill().reindex(me)
    past = look - look.shift(months)
    rank = past.rank(axis=1)
    n = past.notna().sum(axis=1)
    side = pd.DataFrame(0.0, index=me, columns=closes.columns)
    side[rank.le(k, axis=0)] = -1.0
    side[rank.gt((n - k), axis=0)] = 1.0
    side[(n < 2 * k).to_numpy()] = 0.0
    side[past.isna()] = 0.0
    w = side * TARGET / vol.reindex(me)
    return hold_monthly(w, closes.index)


def _phi(y: pd.DataFrame) -> pd.DataFrame:
    # exp(-y**2/4) is in (0, 1] for finite y; warm-up NaN in y means no position yet
    return y * np.exp(-(y**2) / 4.0) / 0.89  # healer: ignore


def macd_trend(closes: pd.DataFrame) -> pd.DataFrame:
    """Baz et al. (2015) multi-scale MACD, as in Lim et al. (2019); daily, × 40%/σ̂, applied from t+1."""
    px = closes.ffill()
    vol = ewma_vol(returns(closes))
    sig = []
    for s, lng in ((8, 24), (16, 48), (32, 96)):
        a_s, a_l = 1 / s, 1 / lng  # Lim et al. (2019): EWMA with alpha = 1/n
        # EWMA warm-up NaN is intended: no signal until the window fills
        m = px.ewm(alpha=a_s).mean() - px.ewm(alpha=a_l).mean()  # healer: ignore
        # rolling warm-up NaN is intended: no signal until the window fills
        q = m / px.rolling(63).std()  # healer: ignore
        # rolling warm-up NaN is intended: no signal until the window fills
        y = q / q.rolling(252).std()  # healer: ignore
        sig.append(_phi(y))
    w = (sum(sig) / 3.0) * TARGET / vol
    return w.shift(1)


def vol_managed(closes: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Moreira & Muir (2017): long scaled by 1/previous-month RV, vs the unscaled long."""
    r = returns(closes)
    me = month_ends(closes.index)
    per = r.index.to_period("M")
    rv = (r**2).groupby(per).sum(min_count=5)
    rv.index = pd.DatetimeIndex([me[me.to_period("M") == p_][0] for p_ in rv.index])
    scale = 1.0 / rv.replace(0, np.nan)
    scale = scale / scale.expanding().median().shift(1)  # causal normalisation; Sharpe is invariant to it
    managed = hold_monthly(scale.clip(upper=5.0), closes.index)
    plain = hold_monthly(pd.DataFrame(1.0, index=me, columns=closes.columns).where(rv.notna()), closes.index)
    return managed, plain


def faber(closes: pd.DataFrame, months: int = 10) -> pd.DataFrame:
    me = month_ends(closes.index)
    c = closes.ffill().reindex(me)
    # warm-up masked explicitly by .where(count == months)
    w = (c > c.rolling(months).mean()).astype(float).where(c.rolling(months).count() == months)  # healer: ignore
    return hold_monthly(w, closes.index)


def equal_risk(closes: pd.DataFrame, target_port: float | None = None, clip_hi: float = 3.0) -> pd.DataFrame:
    r = returns(closes)
    vol = ewma_vol(r)
    w = (TARGET / vol).div(vol.notna().sum(axis=1), axis=0)
    w = w.shift(1)
    if target_port is None:
        return w
    pr = (w * r).sum(axis=1, min_count=1)
    pvol = np.sqrt((pr**2).ewm(com=30, min_periods=60).mean() * 252)
    lev = (target_port / pvol).clip(0, clip_hi).shift(1)
    return w.mul(lev, axis=0)


def equal_risk_cov_target(closes: pd.DataFrame, target_port: float = 0.10) -> pd.DataFrame:
    """T0b: equal-risk book scaled reduce-only by ex-ante sqrt(w' S w), S = EWMA cov (com 60) to t-1."""
    r = returns(closes)
    w = equal_risk(closes)  # already lagged one day
    cov = r.ewm(com=60, min_periods=60).cov() * 252.0  # pairwise on observed days; MultiIndex (date, sym)
    lev = pd.Series(np.nan, index=r.index)
    dates = r.index
    for i in range(1, len(dates)):
        wt = w.loc[dates[i]]
        held = wt.dropna().index
        if len(held) == 0:
            continue
        try:
            s = cov.loc[dates[i - 1]].loc[held, held].to_numpy(float)
        except KeyError:
            lev.iloc[i] = 0.0  # fail closed: no measured covariance, no position
            continue
        v = wt[held].to_numpy(float)
        if not np.isfinite(s).all():
            lev.iloc[i] = 0.0  # fail closed: no measured vol, no position
            continue
        pv = float(np.sqrt(max(v @ s @ v, 0.0)))
        lev.iloc[i] = min(1.0, target_port / pv) if (pv > 0 and np.isfinite(pv)) else 0.0
    return w.mul(lev, axis=0)


def portfolio(weights: pd.DataFrame, closes: pd.DataFrame) -> tuple[pd.Series, pd.DataFrame, pd.Series]:
    """Daily costed portfolio return (mean over assets with a weight), per-asset sleeves, turnover."""
    r = returns(closes).reindex(weights.index)
    w = weights.where(r.notna())
    n = w.notna().sum(axis=1).replace(0, np.nan)
    sleeve = w * r - COST_PER_UNIT * (w.fillna(0).diff().abs())
    port = sleeve.sum(axis=1, min_count=1) / n
    turnover = w.fillna(0).diff().abs().sum(axis=1) / n
    return port.dropna(), sleeve, turnover


def stats(r: pd.Series, per_year: float = 252.0) -> dict[str, float]:
    r = r.dropna()
    eq = r.cumsum()
    return {
        "n": int(len(r)),
        "sharpe_ann": float(r.mean() / r.std() * np.sqrt(per_year)) if r.std() > 0 else float("nan"),
        "max_drawdown_logret": float((eq - eq.cummax()).min()),
        "mean_daily": float(r.mean()),
    }


__all__ = [
    "equal_risk",
    "ewma_vol",
    "equal_risk_cov_target",
    "faber",
    "macd_trend",
    "portfolio",
    "returns",
    "stats",
    "tsmom",
    "vol_managed",
    "xsmom",
]


def combine_equal_risk(parts: pd.DataFrame, window: int = 252, min_periods: int = 126) -> pd.Series:
    """Equal-risk average of strategy return streams, each scaled by its lagged trailing std.

    A component whose trailing std is zero or undefined (flat during warm-up) gets no weight
    that day instead of an infinite one (the B5 defect, 2026-11-30).
    """
    sd = parts.rolling(window, min_periods=min_periods).std().shift(1)
    sd = sd.where(sd > 0)
    scaled = parts / sd
    return scaled.mean(axis=1, skipna=True).dropna() * 0.01  # unit scale; Sharpe-invariant


def reduce_only_cov_overlay(weights: pd.DataFrame, closes: pd.DataFrame, target_port: float = 0.10) -> pd.DataFrame:
    """T0b overlay on any book: lev_t = min(1, target / sqrt(w' S w)), S = EWMA cov (com 60) to t-1.

    ``weights`` are already the weights applied on day t. Fails closed (no position) when S is not
    measured for the held assets. Never levers up.
    """
    r = returns(closes)
    cov = r.ewm(com=60, min_periods=60).cov() * 252.0
    w = weights.reindex(r.index)
    lev = pd.Series(np.nan, index=r.index)
    dates = r.index
    for i in range(1, len(dates)):
        wt = w.loc[dates[i]].dropna()
        wt = wt[wt != 0]
        if wt.empty:
            continue
        try:
            s = cov.loc[dates[i - 1]].loc[wt.index, wt.index].to_numpy(float)
        except KeyError:
            lev.iloc[i] = 0.0
            continue
        if not np.isfinite(s).all():
            lev.iloc[i] = 0.0
            continue
        v = wt.to_numpy(float)
        pv = float(np.sqrt(max(v @ s @ v, 0.0)))
        lev.iloc[i] = min(1.0, target_port / pv) if (pv > 0 and np.isfinite(pv)) else 0.0
    return w.mul(lev, axis=0)
