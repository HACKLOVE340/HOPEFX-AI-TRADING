# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Population-based optimisers: particle swarm and differential evolution.

RESEARCH UTILITY. Nothing here is wired to trading and nothing may be used to
tune live trading or risk parameters. The objective is always a caller-supplied
callable; this package imports neither ``backtesting`` nor ``risk``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import numpy as np

_PAIR = 2
_MIN_PARTICLES = 2
_MIN_DE_POP = 4
_MAX_MUTATION = 2
Objective = Callable[[np.ndarray], float]


class SwarmError(ValueError):
    """Invalid optimiser configuration or objective output."""


@dataclass(frozen=True)
class OptimiseResult:
    """Outcome of one run. ``history`` holds the best value after each iteration
    (index 0 is the initial population), so a run can be audited and replayed."""

    algorithm: str
    best_x: np.ndarray
    best_value: float
    iterations: int
    evaluations: int
    converged_early: bool
    seed: int
    history: list[float] = field(default_factory=list)


def _bounds(bounds: Sequence[tuple[float, float]]) -> tuple[np.ndarray, np.ndarray]:
    if not bounds:
        raise SwarmError("bounds must not be empty")
    arr = np.asarray(bounds, dtype=float)
    if arr.ndim != _PAIR or arr.shape[1] != _PAIR or not np.all(np.isfinite(arr)):
        raise SwarmError("bounds must be finite (low, high) pairs")
    if np.any(arr[:, 0] >= arr[:, 1]):
        raise SwarmError("each bound needs low < high")
    return arr[:, 0], arr[:, 1]


def _score(objective: Objective, x: np.ndarray) -> float:
    v = float(objective(x.copy()))
    if not np.isfinite(v):
        # A NaN would silently lose every comparison; refuse instead.
        raise SwarmError("objective returned a non-finite value")
    return v


def particle_swarm(
    objective: Objective,
    bounds: Sequence[tuple[float, float]],
    *,
    n_particles: int = 30,
    max_iter: int = 200,
    inertia: float = 0.72,
    cognitive: float = 1.49,
    social: float = 1.49,
    seed: int = 0,
    patience: int | None = 30,
    tol: float = 1e-12,
) -> OptimiseResult:
    """Minimise ``objective`` inside ``bounds`` with global-best PSO.

    Positions are clipped to the bounds and velocities are zeroed on the clipped
    axis, so no evaluated point ever leaves the box. Stops early when the best
    value has not improved by more than ``tol`` for ``patience`` iterations.
    """
    if n_particles < _MIN_PARTICLES or max_iter < 1:
        raise SwarmError("need n_particles >= 2 and max_iter >= 1")
    if min(inertia, cognitive, social) < 0:
        raise SwarmError("inertia, cognitive and social must be >= 0")
    lo, hi = _bounds(bounds)
    dim = lo.size
    rng = np.random.default_rng(seed)
    span = hi - lo

    pos = lo + rng.random((n_particles, dim)) * span
    vel = (rng.random((n_particles, dim)) - 0.5) * span * 0.2
    pbest = pos.copy()
    pbest_val = np.array([_score(objective, p) for p in pos])
    evals = n_particles
    g = int(np.argmin(pbest_val))
    gbest, gbest_val = pbest[g].copy(), float(pbest_val[g])
    history = [gbest_val]
    stale = 0
    early = False
    it = 0

    for _ in range(max_iter):
        it += 1
        prev_best = gbest_val
        r1 = rng.random((n_particles, dim))
        r2 = rng.random((n_particles, dim))
        vel = inertia * vel + cognitive * r1 * (pbest - pos) + social * r2 * (gbest - pos)
        new = pos + vel
        out = (new < lo) | (new > hi)
        pos = np.clip(new, lo, hi)
        vel = np.where(out, 0.0, vel)
        for i in range(n_particles):
            v = _score(objective, pos[i])
            evals += 1
            if v < pbest_val[i]:
                pbest_val[i], pbest[i] = v, pos[i].copy()
        g = int(np.argmin(pbest_val))
        if pbest_val[g] < gbest_val:
            gbest, gbest_val = pbest[g].copy(), float(pbest_val[g])
        history.append(gbest_val)
        stale = 0 if prev_best - gbest_val > tol else stale + 1
        if patience is not None and stale >= patience:
            early = True
            break

    return OptimiseResult("pso", gbest, gbest_val, it, evals, early, seed, history)


def differential_evolution(
    objective: Objective,
    bounds: Sequence[tuple[float, float]],
    *,
    pop_size: int = 30,
    max_iter: int = 200,
    mutation: float = 0.7,
    crossover: float = 0.9,
    seed: int = 0,
    patience: int | None = 30,
    tol: float = 1e-12,
) -> OptimiseResult:
    """Minimise ``objective`` with DE/rand/1/bin. Baseline to compare PSO against."""
    if pop_size < _MIN_DE_POP or max_iter < 1:
        raise SwarmError("need pop_size >= 4 and max_iter >= 1")
    if not (0 < mutation <= _MAX_MUTATION) or not (0 <= crossover <= 1):
        raise SwarmError("mutation must be in (0, 2] and crossover in [0, 1]")
    lo, hi = _bounds(bounds)
    dim = lo.size
    rng = np.random.default_rng(seed)

    pop = lo + rng.random((pop_size, dim)) * (hi - lo)
    fit = np.array([_score(objective, p) for p in pop])
    evals = pop_size
    best_val = float(fit.min())
    history = [best_val]
    stale = 0
    early = False
    it = 0

    for _ in range(max_iter):
        it += 1
        prev_best = best_val
        for i in range(pop_size):
            choices = [j for j in range(pop_size) if j != i]
            a, b, c = rng.choice(choices, size=3, replace=False)
            mutant = np.clip(pop[a] + mutation * (pop[b] - pop[c]), lo, hi)
            cross = rng.random(dim) < crossover
            cross[rng.integers(dim)] = True  # at least one gene from the mutant
            trial = np.where(cross, mutant, pop[i])
            v = _score(objective, trial)
            evals += 1
            if v <= fit[i]:
                pop[i], fit[i] = trial, v
        best_val = float(fit.min())
        history.append(best_val)
        stale = 0 if prev_best - best_val > tol else stale + 1
        if patience is not None and stale >= patience:
            early = True
            break

    k = int(np.argmin(fit))
    return OptimiseResult("de", pop[k].copy(), float(fit[k]), it, evals, early, seed, history)


def compare_optimisers(
    objective: Objective,
    bounds: Sequence[tuple[float, float]],
    *,
    seed: int = 0,
    max_iter: int = 200,
) -> dict[str, OptimiseResult]:
    """Run PSO and DE on the same objective, bounds and seed."""
    return {
        "pso": particle_swarm(objective, bounds, seed=seed, max_iter=max_iter),
        "de": differential_evolution(objective, bounds, seed=seed, max_iter=max_iter),
    }


def optimise_backtest_objective(
    objective: Objective,
    bounds: Sequence[tuple[float, float]],
    *,
    algorithm: str = "pso",
    seed: int = 0,
    **kwargs: float | int | None,
) -> OptimiseResult:
    """Convenience for offline research: minimise a user-supplied objective
    (e.g. negative Sharpe from the caller's own backtest). This module never
    imports or runs a backtest itself, and its output must not be applied to
    live trading or risk parameters."""
    if algorithm == "pso":
        return particle_swarm(objective, bounds, seed=seed, **kwargs)  # type: ignore[arg-type]
    if algorithm == "de":
        return differential_evolution(objective, bounds, seed=seed, **kwargs)  # type: ignore[arg-type]
    raise SwarmError(f"unknown algorithm {algorithm!r}")
