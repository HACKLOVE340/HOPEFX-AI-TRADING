# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# ruff: noqa: PLR2004  (rule numbers, neighbour counts and array ranks are the model's own constants)
"""Artificial-life research: cellular automata and an evolving agent population.

Every run reports measured statistics (density, entropy, fitness, diversity),
not narratives. Seeded and deterministic.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

LABEL = "research: artificial-life simulation with measured statistics"


def elementary_ca(rule: int, width: int, steps: int, *, seed: int | None = None) -> np.ndarray:
    """Wolfram elementary CA on a ring. Single centre cell if ``seed`` is None, else random start.

    Returns a (steps + 1, width) array of 0/1.
    """
    if not 0 <= rule <= 255 or width < 3 or steps < 0:
        raise ValueError("invalid CA parameters")
    table = np.array([(rule >> i) & 1 for i in range(8)], dtype=np.uint8)
    if seed is None:
        row = np.zeros(width, dtype=np.uint8)
        row[width // 2] = 1
    else:
        row = np.random.default_rng(seed).integers(0, 2, width).astype(np.uint8)
    out = [row]
    for _ in range(steps):
        idx = (np.roll(row, 1) << 2) | (row << 1) | np.roll(row, -1)
        row = table[idx]
        out.append(row)
    return np.array(out)


def life_step(grid: np.ndarray) -> np.ndarray:
    """One Game of Life step on a torus."""
    g = np.asarray(grid, dtype=np.uint8)
    n = sum(np.roll(np.roll(g, dy, 0), dx, 1) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dy, dx) != (0, 0))
    return ((n == 3) | ((g == 1) & (n == 2))).astype(np.uint8)


def binary_entropy(grid: np.ndarray) -> float:
    p = float(np.mean(grid))
    if p in (0.0, 1.0):
        return 0.0
    return -(p * math.log2(p) + (1 - p) * math.log2(1 - p))


@dataclass(frozen=True)
class GenerationStats:
    generation: int
    mean_fitness: float
    max_fitness: float
    diversity: float  # mean pairwise Hamming distance / genome length


@dataclass(frozen=True)
class EvolutionRun:
    stats: tuple[GenerationStats, ...]
    best_genome: np.ndarray


def evolve(
    target: np.ndarray,
    *,
    population: int = 40,
    generations: int = 60,
    mutation_rate: float = 0.02,
    selection: bool = True,
    seed: int = 0,
) -> EvolutionRun:
    """Evolve bit-string agents toward a hidden environmental ``target`` pattern.

    Fitness is the fraction of matching bits. Tournament selection + uniform
    crossover + mutation; with ``selection=False`` parents are drawn at random,
    which is the drift-only control.
    """
    t = np.asarray(target, dtype=np.uint8)
    if t.ndim != 1 or t.size == 0 or population < 2 or not 0 <= mutation_rate <= 1:
        raise ValueError("invalid evolution parameters")
    rng = np.random.default_rng(seed)
    pop = rng.integers(0, 2, (population, t.size)).astype(np.uint8)
    stats: list[GenerationStats] = []

    def record(gen: int, fit: np.ndarray) -> None:
        diffs = (pop[:, None, :] != pop[None, :, :]).mean(axis=2)
        div = float(diffs.sum() / (population * (population - 1)))
        stats.append(GenerationStats(gen, float(fit.mean()), float(fit.max()), div))

    for gen in range(generations + 1):
        fit = (pop == t).mean(axis=1)
        record(gen, fit)
        if gen == generations:
            break

        def pick() -> np.ndarray:
            if not selection:
                return pop[rng.integers(population)]
            a, b = rng.integers(population, size=2)
            return pop[a] if fit[a] >= fit[b] else pop[b]

        children = []
        for _ in range(population):
            mask = rng.random(t.size) < 0.5
            child = np.where(mask, pick(), pick())
            flip = rng.random(t.size) < mutation_rate
            children.append(np.where(flip, 1 - child, child).astype(np.uint8))
        pop = np.array(children)
    fit = (pop == t).mean(axis=1)
    return EvolutionRun(tuple(stats), pop[int(np.argmax(fit))].copy())
