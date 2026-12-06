"""T10 (PREREG_ADDENDUM_T10.md): daily-bar volatility targeting, written so production can copy it line for line.

Research only: registers, promotes and activates nothing.

    v_t      = (ln O_t - ln C_{t-1})^2 + 0.5 (ln H_t - ln L_t)^2 - (2 ln 2 - 1)(ln C_t - ln O_t)^2,  floored at VAR_FLOOR
    F_t      = Log-HAR h=1 forecast of v_{t+1} from v (purged expanding walk-forward, refit every 63, Duan smearing)
    sigma_t  = sqrt(F_t)
    target_t = median(sigma_{t-251}, ..., sigma_t)                       (the 252 most recent forecasts, t included)
    factor_t = clip(target_t / sigma_t, 0, CAP)                          (1.0 while fewer than 252 forecasts exist)
    pos_t    = factor_t * BASE_EXPOSURE, held over session t+1
    net_{t+1} = pos_t * r_{t+1} - cost * |pos_t - pos_{t-1}|             (cost charged in session t+1)
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

import vol_models as vm

VAR_FLOOR = 1e-8  # (1 bp)^2 per session; a flat bar (H = L, O = prev C) would otherwise give log(0)
GK_K = 2.0 * math.log(2.0) - 1.0  # 0.386294...
WINDOW = 252
CAP = 2.0
BASE_EXPOSURE = 1.0


def gk_gap_variance(o, h, l, c, prev_c, floor: float = VAR_FLOOR) -> np.ndarray:
    o, h, l, c, pc = (np.asarray(x, float) for x in (o, h, l, c, prev_c))
    gap = np.where(np.isfinite(pc), np.log(o) - np.log(pc), 0.0)  # no previous bar: gap term 0
    v = gap**2 + 0.5 * (np.log(h) - np.log(l)) ** 2 - GK_K * (np.log(c) - np.log(o)) ** 2
    return np.maximum(v, floor)


def forecasts(daily: pd.DataFrame, first: int, last: int) -> dict:
    """Log-HAR h=1 on the daily estimator: features AND target AND Duan factor AND floor all from v."""
    f = pd.DataFrame({"rv_total": daily["v_gk"].to_numpy(float)}, index=daily.index)
    r = vm.walk_har(f, "loghar", 1, first, last)
    return {"F": r["F"], "M": r["M"]}


def factor(F: np.ndarray, window: int = WINDOW, cap: float = CAP) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Returns (factor, target, sigma). Uses forecasts made at origins <= t only."""
    sigma = np.sqrt(F)
    s = pd.Series(sigma)
    target = s.rolling(window, min_periods=window).median().to_numpy()  # NaN forecasts: window not full -> NaN
    fac = np.where(np.isfinite(target) & np.isfinite(sigma) & (sigma > 0), np.clip(target / sigma, 0.0, cap), 1.0)
    return fac, target, sigma
