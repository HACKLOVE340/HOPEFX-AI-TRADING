# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Evolutionary architecture search (3.7.17) over small random-feature networks.

An architecture is (width, activation, ridge). Each candidate is a one-hidden-
layer network with fixed random input weights and a ridge-fitted readout, so
fitness (validation MSE + a size penalty) is cheap and deterministic per
seed. Every evaluated candidate is kept in ``history`` so the search is
auditable, not just its winner.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ml.research import SYNTHETIC

WIDTHS = (2, 4, 8, 16, 32, 64)
ACTIVATIONS = ("relu", "tanh", "identity")
RIDGES = (1e-4, 1e-2, 1.0)

_ACT = {"relu": lambda z: np.maximum(z, 0), "tanh": np.tanh, "identity": lambda z: z}


@dataclass(frozen=True)
class Arch:
    width: int
    activation: str
    ridge: float


@dataclass
class SearchResult:
    best: Arch
    best_fitness: float
    history: list[tuple[Arch, float]] = field(default_factory=list)
    data: str = SYNTHETIC


def evaluate(arch: Arch, Xtr, ytr, Xva, yva, *, size_penalty: float = 1e-4, seed: int = 0) -> float:
    rng = np.random.default_rng(seed)
    W = rng.normal(size=(Xtr.shape[1], arch.width))
    b = rng.normal(size=arch.width)
    act = _ACT[arch.activation]
    H = act(Xtr @ W + b)
    beta = np.linalg.solve(H.T @ H + arch.ridge * np.eye(arch.width), H.T @ ytr)
    pred = act(Xva @ W + b) @ beta
    return float(np.mean((pred - yva) ** 2)) + size_penalty * arch.width


def _random_arch(rng) -> Arch:
    return Arch(int(rng.choice(WIDTHS)), str(rng.choice(ACTIVATIONS)), float(rng.choice(RIDGES)))


def _mutate(a: Arch, rng) -> Arch:
    k = rng.integers(3)
    if k == 0:
        i = WIDTHS.index(a.width) + int(rng.choice([-1, 1]))
        return Arch(WIDTHS[min(max(i, 0), len(WIDTHS) - 1)], a.activation, a.ridge)
    if k == 1:
        return Arch(a.width, str(rng.choice(ACTIVATIONS)), a.ridge)
    return Arch(a.width, a.activation, float(rng.choice(RIDGES)))


def evolve(Xtr, ytr, Xva, yva, *, population: int = 8, generations: int = 10, seed: int = 0) -> SearchResult:
    rng = np.random.default_rng(seed)
    cache: dict[Arch, float] = {}
    history: list[tuple[Arch, float]] = []

    def fit(a: Arch) -> float:
        if a not in cache:
            cache[a] = evaluate(a, Xtr, ytr, Xva, yva, seed=seed)
            history.append((a, cache[a]))
        return cache[a]

    pop = [_random_arch(rng) for _ in range(population)]
    for _ in range(generations):
        ranked = sorted(pop, key=fit)
        parents = ranked[: max(2, population // 2)]
        children = [_mutate(parents[int(rng.integers(len(parents)))], rng) for _ in range(population - len(parents))]
        pop = parents + children
    best = min(cache, key=cache.get)
    return SearchResult(best, cache[best], history)
