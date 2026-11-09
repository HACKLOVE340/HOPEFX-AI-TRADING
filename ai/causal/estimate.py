"""ATE estimators: regression adjustment and inverse-propensity weighting.

Inputs are ``Mapping[str, np.ndarray]`` of equal-length 1-D columns. Treatment is
binary (0/1). Results are :class:`CausalEstimate` objects labelled as estimates.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ai.causal.graph import AdjustmentRefused, CausalGraph

Data = Mapping[str, np.ndarray]
Estimator = Callable[[Data, str, str, Sequence[str]], float]

_NEWTON_TOL = 1e-9
_MIN_UNITS_AFTER_TRIM = 10
_MAX_TRIM = 0.5


@dataclass(frozen=True)
class CausalEstimate:
    """An average-treatment-effect *estimate*. Not a fact; see ``assumptions``."""

    value: float
    method: str
    treatment: str
    outcome: str
    adjustment_set: tuple[str, ...]
    n: int
    graph_edges: tuple[tuple[str, str], ...] | None = None
    ci: tuple[float, float] | None = None
    ci_level: float | None = None
    diagnostics: dict[str, Any] = field(default_factory=dict)
    label: str = "estimate"

    @property
    def assumptions(self) -> list[str]:
        out = []
        if self.graph_edges is None:
            out.append("no graph supplied: adjustment-set validity was NOT checked")
        else:
            out.append(f"declared DAG edges: {list(self.graph_edges)}")
        out += [
            f"adjustment set {list(self.adjustment_set)} blocks every backdoor path",
            "no unmeasured confounding beyond the declared graph",
            "positivity: every unit had non-zero chance of each treatment arm",
            "SUTVA: no interference between units, one version of treatment",
        ]
        if self.method == "regression_adjustment":
            out.append("outcome model is linear and additive in treatment and covariates")
        if self.method == "ipw":
            out.append("propensity model is logistic-linear in the adjustment set")
        return out

    def summary(self) -> str:
        ci = ""
        if self.ci is not None and self.ci_level is not None:
            ci = f" CI{self.ci_level:.0%}=[{self.ci[0]:.4g}, {self.ci[1]:.4g}]"
        return (
            f"ESTIMATE (not a fact) of ATE({self.treatment} -> {self.outcome}) = "
            f"{self.value:.4g} via {self.method}{ci}; assumes: " + "; ".join(self.assumptions)
        )


def _validate(
    data: Data,
    treatment: str,
    outcome: str,
    adjustment: Sequence[str],
    graph: CausalGraph | None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if graph is not None:
        res = graph.check_backdoor(treatment, outcome, adjustment)
        if not res.valid:
            raise AdjustmentRefused(res.reason)
    t = np.asarray(data[treatment], dtype=float)
    y = np.asarray(data[outcome], dtype=float)
    if not np.isin(t, (0.0, 1.0)).all():
        raise ValueError("treatment must be binary 0/1")
    cols = [np.asarray(data[c], dtype=float) for c in adjustment]
    x = np.column_stack(cols) if cols else np.empty((len(t), 0))
    if not (np.isfinite(y).all() and np.isfinite(x).all()):
        raise ValueError("non-finite values in outcome or adjustment")
    return t, y, x


def naive_difference(data: Data, treatment: str, outcome: str, adjustment: Sequence[str] = ()) -> float:
    """Unadjusted difference in means. Biased under confounding; comparison only."""
    t = np.asarray(data[treatment], dtype=float)
    y = np.asarray(data[outcome], dtype=float)
    treated, control = t == 1, t == 0
    if not treated.any() or not control.any():
        raise ValueError("both a treated and a control group are required for a difference in means")
    # both groups verified non-empty just above
    return float(y[treated].mean() - y[control].mean())  # healer: ignore


def _ra_value(data: Data, treatment: str, outcome: str, adjustment: Sequence[str]) -> float:
    t, y, x = _validate(data, treatment, outcome, adjustment, None)
    design = np.column_stack([np.ones_like(t), t, x])
    beta, *_ = np.linalg.lstsq(design, y, rcond=None)
    return float(beta[1])


def fit_logistic(x: np.ndarray, t: np.ndarray, *, l2: float = 1e-6, iters: int = 50) -> np.ndarray:
    """Newton-Raphson logistic regression with intercept; returns coefficients."""
    design = np.column_stack([np.ones(len(t)), x])
    beta = np.zeros(design.shape[1])
    for _ in range(iters):
        # clipped to [-30, 30], exp cannot overflow
        p = 1.0 / (1.0 + np.exp(-np.clip(design @ beta, -30, 30)))  # healer: ignore
        grad = design.T @ (t - p) - l2 * beta
        hess = (design * (p * (1 - p))[:, None]).T @ design + l2 * np.eye(len(beta))
        step = np.linalg.solve(hess, grad)
        beta += step
        if np.max(np.abs(step)) < _NEWTON_TOL:
            break
    return beta


def _propensity(x: np.ndarray, t: np.ndarray) -> np.ndarray:
    beta = fit_logistic(x, t)
    design = np.column_stack([np.ones(len(t)), x])
    # clipped to [-30, 30]
    return 1.0 / (1.0 + np.exp(-np.clip(design @ beta, -30, 30)))  # healer: ignore


def _ipw_parts(
    data: Data, treatment: str, outcome: str, adjustment: Sequence[str], trim: float
) -> tuple[float, dict[str, Any]]:
    t, y, x = _validate(data, treatment, outcome, adjustment, None)
    e = _propensity(x, t)
    keep = (e >= trim) & (e <= 1 - trim)
    if keep.sum() < _MIN_UNITS_AFTER_TRIM or t[keep].min() == t[keep].max():
        raise ValueError("too few units remain after propensity trimming")
    t, y, e = t[keep], y[keep], e[keep]
    w1, w0 = t / e, (1 - t) / (1 - e)
    # Both arms are non-empty (min != max above) and every kept e is in (0, 1), so w1.sum() > 0 and w0.sum() > 0.
    # sums positive
    value = float((w1 * y).sum() / w1.sum() - (w0 * y).sum() / w0.sum())  # Hajek  # healer: ignore
    # counts a boolean mask, no division
    trimmed = int((~keep).sum())  # healer: ignore
    return value, {"trimmed": trimmed, "trim_bounds": (trim, 1 - trim)}


def make_ipw_estimator(trim: float = 0.01) -> Estimator:
    """Plain-float IPW estimator, for use with refuters and the bootstrap."""

    def est(data: Data, treatment: str, outcome: str, adjustment: Sequence[str]) -> float:
        return _ipw_parts(data, treatment, outcome, adjustment, trim)[0]

    return est


regression_estimator: Estimator = _ra_value


def bootstrap_ci(
    data: Data,
    treatment: str,
    outcome: str,
    adjustment: Sequence[str],
    estimator: Estimator,
    *,
    n_boot: int = 200,
    level: float = 0.95,
    seed: int = 0,
) -> tuple[float, float]:
    """Seeded percentile bootstrap CI for ``estimator``."""
    rng = np.random.default_rng(seed)
    cols = {c: np.asarray(data[c]) for c in (treatment, outcome, *adjustment)}
    n = len(cols[treatment])
    vals = []
    for _ in range(n_boot):
        idx = rng.integers(0, n, n)
        try:
            vals.append(estimator({c: v[idx] for c, v in cols.items()}, treatment, outcome, adjustment))
        except (ValueError, np.linalg.LinAlgError):
            continue
    if len(vals) < max(10, n_boot // 2):
        raise ValueError("bootstrap failed on too many resamples")
    a = (1 - level) / 2
    lo, hi = np.quantile(vals, [a, 1 - a])
    return float(lo), float(hi)


def _finish(
    value: float,
    method: str,
    data: Data,
    treatment: str,
    outcome: str,
    adjustment: list[str],
    graph: CausalGraph | None,
    estimator: Estimator,
    n_boot: int,
    seed: int,
    diagnostics: dict[str, Any],
) -> CausalEstimate:
    ci = None
    if n_boot > 0:
        ci = bootstrap_ci(data, treatment, outcome, adjustment, estimator, n_boot=n_boot, seed=seed)
    return CausalEstimate(
        value=value,
        method=method,
        treatment=treatment,
        outcome=outcome,
        adjustment_set=tuple(adjustment),
        n=len(np.asarray(data[treatment])),
        graph_edges=tuple(graph.edge_list()) if graph is not None else None,
        ci=ci,
        ci_level=0.95 if ci else None,
        diagnostics=diagnostics,
    )


def estimate_ate_regression(
    data: Data,
    treatment: str,
    outcome: str,
    adjustment: Sequence[str],
    *,
    graph: CausalGraph | None = None,
    n_boot: int = 200,
    seed: int = 0,
) -> CausalEstimate:
    """OLS regression adjustment: coefficient on treatment in Y ~ 1 + T + Z.

    With ``graph`` given, an adjustment set failing the backdoor criterion raises
    :class:`AdjustmentRefused`.
    """
    adj = list(adjustment)
    _validate(data, treatment, outcome, adj, graph)
    value = _ra_value(data, treatment, outcome, adj)
    return _finish(
        value,
        "regression_adjustment",
        data,
        treatment,
        outcome,
        adj,
        graph,
        _ra_value,
        n_boot,
        seed,
        {},
    )


def estimate_ate_ipw(
    data: Data,
    treatment: str,
    outcome: str,
    adjustment: Sequence[str],
    *,
    graph: CausalGraph | None = None,
    trim: float = 0.01,
    n_boot: int = 200,
    seed: int = 0,
) -> CausalEstimate:
    """Hajek inverse-propensity-weighted ATE with a logistic propensity and trimming."""
    if not 0 <= trim < _MAX_TRIM:
        raise ValueError("trim must be in [0, 0.5)")
    adj = list(adjustment)
    _validate(data, treatment, outcome, adj, graph)
    value, diag = _ipw_parts(data, treatment, outcome, adj, trim)
    return _finish(
        value,
        "ipw",
        data,
        treatment,
        outcome,
        adj,
        graph,
        make_ipw_estimator(trim),
        n_boot,
        seed,
        diag,
    )
