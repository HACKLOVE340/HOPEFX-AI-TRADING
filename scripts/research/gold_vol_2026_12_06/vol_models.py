"""HAR-family / EWMA forecasters, purged walk-forward, losses and Diebold-Mariano tests (research only).

Conventions (PREREG.md section 3):
* Origin t uses information through session t only. Target for horizon h at origin t is
  Y_t(h) = mean(rv_total[t+1..t+h]) (level).
* Log models forecast log Y; the level forecast is exp(mu) x Duan smearing factor, the factor
  = mean over TRAINING rows of Y / exp(mu_hat). One rule for every log model (HAR family and TTM).
* Level forecasts are floored at the smallest training target (never <= 0).
* QLIKE(Y, F) = Y/F - log(Y/F) - 1 (primary). MSE on log: (log Y - m)^2, m = the model's log-scale
  forecast (uncorrected mu for log models; log F for level models) (secondary).
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy import stats

EMBARGO = 5
REFIT_EVERY = 63


def target(rv: np.ndarray, h: int) -> np.ndarray:
    n = len(rv)
    c = np.r_[0.0, np.cumsum(rv)]
    out = np.full(n, np.nan)
    i = np.arange(n - h)
    out[i] = (c[i + 1 + h] - c[i + 1]) / h
    return out


def _roll_mean(x: np.ndarray, w: int) -> np.ndarray:
    return (
        pd.Series(x).rolling(w, min_periods=w).mean().to_numpy()
    )  # healer: ignore: one-off research script, not imported by production


def har_features(d: pd.DataFrame, kind: str) -> np.ndarray:
    rv = d["rv_total"].to_numpy(float)
    rw, rm = _roll_mean(rv, 5), _roll_mean(rv, 22)
    if kind == "har":
        return np.c_[rv, rw, rm]
    if kind == "loghar":
        return np.log(np.c_[rv, rw, rm])  # healer: ignore: one-off research script, not imported by production
    if kind == "loghar_rs":
        p = d["rs_pos"].to_numpy(float) + 0.5 * d["gap2"].to_numpy(float)
        m = d["rs_neg"].to_numpy(float) + 0.5 * d["gap2"].to_numpy(float)
        return np.c_[
            np.log(np.maximum(p, 1e-12)), np.log(np.maximum(m, 1e-12)), np.log(rw), np.log(rm)
        ]  # healer: ignore: one-off research script, not imported by production
    if kind == "loghar_cj":
        rvi = d["rv"].to_numpy(float)
        c = np.minimum(rvi, d["bpv"].to_numpy(float)) + d["gap2"].to_numpy(float)
        c = np.maximum(c, 1e-12)
        js = np.clip(1.0 - c / rv, 0.0, 1.0)
        return np.c_[
            np.log(c), np.log(_roll_mean(c, 5)), np.log(_roll_mean(c, 22)), js
        ]  # healer: ignore: one-off research script, not imported by production
    raise ValueError(kind)


LOG_KINDS = {"loghar", "loghar_rs", "loghar_cj"}


def origins_folds(n: int, h: int, first_oos: int, last_origin: int, refit_every: int = REFIT_EVERY):
    """Expanding purged walk-forward. Train rows i satisfy i + h + EMBARGO < a (a = first origin of block)."""
    a = first_oos
    while a <= last_origin:
        b = min(a + refit_every, last_origin + 1)
        train_end = a - h - EMBARGO  # exclusive
        yield np.arange(0, train_end), np.arange(a, b)
        a = b


def ols(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    X = np.c_[np.ones(len(x)), x]
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    return beta


def walk_har(d: pd.DataFrame, kind: str, h: int, first_oos: int, last_origin: int, min_train: int = 250) -> dict:
    """Returns level forecast F, log-scale forecast m, for every origin in [first_oos, last_origin]."""
    x = har_features(d, kind)
    y = target(d["rv_total"].to_numpy(float), h)
    n = len(d)
    F, M = np.full(n, np.nan), np.full(n, np.nan)
    for tr_all, va in origins_folds(n, h, first_oos, last_origin):
        ok = np.isfinite(x[tr_all]).all(1) & np.isfinite(y[tr_all])
        tr = tr_all[ok]
        if len(tr) < min_train:
            continue
        floor = float(np.min(y[tr]))
        if kind in LOG_KINDS:
            beta = ols(x[tr], np.log(y[tr]))  # healer: ignore: one-off research script, not imported by production
            mu_tr = np.c_[np.ones(len(tr)), x[tr]] @ beta
            smear = float(
                np.mean(y[tr] / np.exp(mu_tr))
            )  # healer: ignore: one-off research script, not imported by production
            mu = np.c_[np.ones(len(va)), x[va]] @ beta
            F[va] = np.maximum(
                np.exp(mu) * smear, floor
            )  # healer: ignore: one-off research script, not imported by production
            M[va] = mu
        else:
            beta = ols(x[tr], y[tr])
            f = np.c_[np.ones(len(va)), x[va]] @ beta
            F[va] = np.maximum(f, floor)
            M[va] = np.log(F[va])  # healer: ignore: one-off research script, not imported by production
    return {"F": F, "M": M}


def ewma_riskmetrics(d: pd.DataFrame, lam: float = 0.94, seed_n: int = 22) -> np.ndarray:
    """sigma^2_{t+1|t} from close-to-close returns; flat over the horizon. Uses data through t only."""
    r2 = d["r_cc"].to_numpy(float) ** 2
    s = np.full(len(r2), np.nan)
    v = float(np.mean(r2[:seed_n]))
    for t in range(len(r2)):
        v = lam * v + (1 - lam) * r2[t]
        s[t] = v
    s[:seed_n] = np.nan
    return s


def smear_external(mu: np.ndarray, y: np.ndarray, h: int, first_oos: int, last_origin: int) -> np.ndarray:
    """Level forecast from an external log-scale forecast mu (e.g. TTM): same Duan rule, training rows only.

    Training rows for a block starting at a: rows i < a - h - EMBARGO where mu and y are finite
    (mu for those rows is the model's own earlier forecast, so it is out-of-sample for a zero-shot model).
    """
    n = len(mu)
    F = np.full(n, np.nan)
    for tr_all, va in origins_folds(n, h, first_oos, last_origin):
        ok = np.isfinite(mu[tr_all]) & np.isfinite(y[tr_all])
        tr = tr_all[ok]
        if len(tr) < 100:
            continue
        smear = float(np.mean(y[tr] / np.exp(mu[tr])))
        F[va] = np.maximum(np.exp(mu[va]) * smear, float(np.min(y[tr])))
    return F


def qlike(y: np.ndarray, f: np.ndarray) -> np.ndarray:
    r = y / f
    return r - np.log(r) - 1.0  # healer: ignore: one-off research script, not imported by production


def nw_lag(n: int, h: int) -> int:
    return int(max(h - 1, math.floor(4 * (n / 100.0) ** (2.0 / 9.0))))


def nw_lrv(d: np.ndarray, lag: int) -> float:
    d = d - d.mean()
    n = len(d)
    v = float(d @ d) / n
    for k in range(1, lag + 1):
        w = 1.0 - k / (lag + 1.0)
        v += 2 * w * float(d[k:] @ d[:-k]) / n
    return v


def dm_test(loss_base: np.ndarray, loss_cand: np.ndarray, h: int) -> dict:
    """One-sided DM: H1 candidate has lower expected loss. d = base - cand. Newey-West HAC; HLN small-sample factor."""
    d = loss_base - loss_cand
    d = d[np.isfinite(d)]
    n = len(d)
    lag = nw_lag(n, h)
    lrv = nw_lrv(d, lag)
    se = math.sqrt(lrv / n)
    t = d.mean() / se
    hln = math.sqrt((n + 1 - 2 * h + h * (h - 1) / n) / n)
    t_adj = t * hln
    p = float(1 - stats.t.cdf(t_adj, df=n - 1))
    tq = stats.t.ppf(0.975, df=n - 1)
    return {"n": n, "nw_lag": lag, "mean_diff": float(d.mean()), "se": se, "dm_t": float(t_adj), "p_one_sided": p,
            "ci95_low": float(d.mean() - tq * se / hln), "ci95_high": float(d.mean() + tq * se / hln),
            "lrv": lrv, "sd": float(d.std(ddof=1))}  # fmt: skip


def moments(d: np.ndarray) -> dict:
    d = d[np.isfinite(d)]
    return {"skew": float(stats.skew(d)), "kurtosis": float(stats.kurtosis(d, fisher=False))}
