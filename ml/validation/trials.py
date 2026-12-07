"""Deflate the best run's Sharpe by every trial the experiment ledger recorded.

QUANT_VALIDATION_RESEARCH section 6.1: without a trial log, N for the DSR is
unknown, and a hand-typed N is how deflation is quietly undone. Here N is the
count of finished runs of one ``entrypoint`` in ``ml/experiment_tracker.py``'s
hash-chained ledger. A trial that was run and not recorded still makes the
result optimistic -- that limit is stated, not solved.

Each run must record ``sharpe`` (per period), ``n_obs``, ``skew`` and
``kurtosis`` (non-excess) in its metrics; otherwise the answer is Unmeasured.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ml.experiment_tracker import ExperimentStore
from ml.validation.selection_bias import Unmeasured, deflated_sharpe_from_moments

_REQUIRED = ("n_obs", "skew", "kurtosis")


@dataclass(frozen=True)
class TrialDSR:
    dsr: float
    best_run_id: str
    best_sharpe: float
    n_trials: int
    trial_sharpe_variance: float
    run_ids: tuple[str, ...]


def trial_deflated_sharpe(store: ExperimentStore, *, entrypoint: str, metric: str = "sharpe") -> TrialDSR | Unmeasured:
    runs = [r for r in store.runs() if r.entrypoint == entrypoint and r.finished and metric in r.metrics]
    if len(runs) < 2:
        return Unmeasured(f"{len(runs)} finished run(s) of {entrypoint!r} record {metric!r}; need two")
    srs = [float(r.metrics[metric]) for r in runs]
    if not all(math.isfinite(s) for s in srs):
        return Unmeasured("a recorded trial Sharpe is non-finite")
    mean = sum(srs) / len(srs)
    var = sum((s - mean) ** 2 for s in srs) / (len(srs) - 1)
    best = max(range(len(runs)), key=lambda i: srs[i])
    run = runs[best]
    missing = [k for k in _REQUIRED if k not in run.metrics]
    if missing:
        return Unmeasured(f"best run {run.run_id} lacks {', '.join(missing)}")
    out = deflated_sharpe_from_moments(
        sharpe=srs[best],
        n_obs=int(run.metrics["n_obs"]),
        skew=float(run.metrics["skew"]),
        kurtosis=float(run.metrics["kurtosis"]),
        n_trials=len(runs),
        trial_sharpe_variance=var,
    )
    if isinstance(out, Unmeasured):
        return out
    return TrialDSR(out.value, run.run_id, srs[best], len(runs), var, tuple(r.run_id for r in runs))


__all__ = ["TrialDSR", "trial_deflated_sharpe"]
