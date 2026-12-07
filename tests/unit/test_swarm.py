"""ai/swarm: PSO, DE and consensus aggregation (domain 33). Research only."""

from __future__ import annotations

import ast
import pathlib

import numpy as np
import pytest

from ai.swarm import (
    SwarmError,
    borda_count,
    compare_optimisers,
    differential_evolution,
    optimise_backtest_objective,
    particle_swarm,
    robust_median,
    weighted_majority,
)


def sphere(x):
    return float(np.sum(x**2))


def rastrigin(x):
    return float(10 * x.size + np.sum(x**2 - 10 * np.cos(2 * np.pi * x)))


B2 = [(-5.12, 5.12)] * 2


def test_pso_finds_sphere_minimum():
    r = particle_swarm(sphere, B2, seed=1, max_iter=300)
    assert r.best_value < 1e-8
    assert np.allclose(r.best_x, 0, atol=1e-3)


def test_pso_finds_rastrigin_minimum():
    r = particle_swarm(rastrigin, B2, seed=3, n_particles=60, max_iter=400, patience=None)
    assert r.best_value < 1e-2
    assert np.allclose(r.best_x, 0, atol=0.1)


def test_reproducible_and_seed_matters():
    a = particle_swarm(rastrigin, B2, seed=7)
    b = particle_swarm(rastrigin, B2, seed=7)
    c = particle_swarm(rastrigin, B2, seed=8)
    assert a.history == b.history and np.array_equal(a.best_x, b.best_x)
    assert a.history != c.history
    d1 = differential_evolution(sphere, B2, seed=7)
    d2 = differential_evolution(sphere, B2, seed=7)
    assert d1.history == d2.history


def test_bounds_respected_even_when_optimum_is_outside():
    seen = []

    def f(x):
        seen.append(x.copy())
        return float(np.sum((x - 10.0) ** 2))  # optimum outside the box

    bounds = [(0.0, 2.0), (-1.0, 1.0)]
    for algo in (particle_swarm, differential_evolution):
        seen.clear()
        r = algo(f, bounds, seed=2, max_iter=50)
        pts = np.array(seen)
        assert pts[:, 0].min() >= 0.0 and pts[:, 0].max() <= 2.0
        assert pts[:, 1].min() >= -1.0 and pts[:, 1].max() <= 1.0
        assert r.best_x[0] == pytest.approx(2.0, abs=1e-6)


def test_history_monotone_and_early_stop():
    r = particle_swarm(sphere, B2, seed=1, max_iter=1000, patience=10)
    assert r.converged_early and r.iterations < 1000
    assert len(r.history) == r.iterations + 1
    assert all(b <= a for a, b in zip(r.history, r.history[1:], strict=False))


def test_de_comparison_runs():
    out = compare_optimisers(sphere, B2, seed=4, max_iter=150)
    assert set(out) == {"pso", "de"}
    assert out["de"].best_value < 1e-6 and out["pso"].best_value < 1e-6
    assert out["de"].algorithm == "de"


def test_non_finite_objective_and_bad_config_refused():
    with pytest.raises(SwarmError):
        particle_swarm(lambda x: float("nan"), B2)
    with pytest.raises(SwarmError):
        particle_swarm(sphere, [(1.0, 1.0)])
    with pytest.raises(SwarmError):
        optimise_backtest_objective(sphere, B2, algorithm="nope")


def test_user_objective_convenience():
    r = optimise_backtest_objective(lambda x: float((x[0] - 1) ** 2), [(-3, 3)], seed=1)
    assert r.best_x[0] == pytest.approx(1.0, abs=1e-3)


def test_weighted_majority_hand_checked():
    r = weighted_majority(["buy", "sell", "sell", "hold"], [3, 1, 1, 1])
    assert r.winner == "buy"
    assert r.tally == {"buy": 3.0, "sell": 2.0, "hold": 1.0}
    assert r.agreement == pytest.approx(3 / 6) and r.dissent == pytest.approx(0.5)
    assert not r.tied
    u = weighted_majority(["a", "a", "a"])
    assert u.agreement == 1.0 and u.dissent == 0.0
    assert weighted_majority(["a", "b"]).tied


def test_borda_hand_checked():
    # 3 voters, 3 candidates: points 2/1/0.
    rankings = [["a", "b", "c"], ["a", "c", "b"], ["b", "a", "c"]]
    r = borda_count(rankings)
    assert r.scores == {"a": 5.0, "b": 3.0, "c": 1.0}
    assert r.winner == "a" and r.ranking == ["a", "b", "c"]
    assert r.agreement == pytest.approx(5 / 6) and not r.tied
    with pytest.raises(SwarmError):
        borda_count([["a", "b"], ["a", "c"]])


def test_robust_median_rejects_outlier():
    r = robust_median([10.0, 10.2, 9.9, 10.1, 55.0])
    assert r.rejected == [55.0]
    assert r.value == pytest.approx(10.05)
    assert r.dissent == pytest.approx(0.2)
    clean = robust_median([1.0, 1.1, 0.9])
    assert clean.rejected == [] and clean.dissent == 0.0
    z = robust_median([5.0, 5.0, 5.0, 9.0])  # zero-MAD case
    assert z.value == 5.0 and z.rejected == [9.0]
    with pytest.raises(SwarmError):
        robust_median([1.0, float("inf")])


def test_package_does_not_import_trading_code():
    banned = {"backtesting", "risk", "execution", "brokers"}
    for p in pathlib.Path("ai/swarm").glob("*.py"):
        for node in ast.walk(ast.parse(p.read_text())):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            assert not any(n.split(".")[0] in banned for n in names), (p, names)
