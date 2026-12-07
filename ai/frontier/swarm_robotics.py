# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# ruff: noqa: PLR2004  (minimum swarm size)
"""Swarm-robotics simulation: boids flocking and fault-tolerant consensus.

Simulated point robots in 2-D; there is no robot hardware. Consensus reuses
``ai.swarm.robust_median`` so a faulty robot's reading is rejected, with the
rejection reported rather than hidden.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ai.swarm import RobustEstimate, robust_median

LABEL = "simulation: 2-D point robots, no hardware"


@dataclass(frozen=True)
class BoidsParams:
    radius: float = 3.0
    separation_radius: float = 0.8
    w_separation: float = 1.5
    w_alignment: float = 1.0
    w_cohesion: float = 0.05
    max_speed: float = 1.0
    dt: float = 0.1
    world: float = 20.0  # torus side length


def polarization(vel: np.ndarray) -> float:
    """Order parameter in [0, 1]: |mean of unit headings|."""
    norms = np.linalg.norm(vel, axis=1, keepdims=True)
    unit = vel / np.where(norms == 0, 1.0, norms)
    return float(np.linalg.norm(unit.mean(axis=0)))


@dataclass(frozen=True)
class FlockRun:
    polarization: tuple[float, ...]  # per step, index 0 = initial
    min_distance: tuple[float, ...]
    positions: np.ndarray
    velocities: np.ndarray


def simulate_flock(n: int = 30, steps: int = 300, *, params: BoidsParams = BoidsParams(), seed: int = 0) -> FlockRun:
    if n < 2 or steps < 0:
        raise ValueError("need at least two robots")
    p = params
    rng = np.random.default_rng(seed)
    pos = rng.uniform(0, p.world / 2, (n, 2))
    vel = rng.normal(size=(n, 2))
    vel *= p.max_speed / np.linalg.norm(vel, axis=1, keepdims=True)
    pol, mind = [polarization(vel)], []

    def distances() -> tuple[np.ndarray, np.ndarray]:
        d = pos[None, :, :] - pos[:, None, :]
        d -= p.world * np.round(d / p.world)  # torus
        return d, np.linalg.norm(d, axis=2)

    d, dist = distances()
    mind.append(float(dist[~np.eye(n, dtype=bool)].min()))
    for _ in range(steps):
        nb = (dist < p.radius) & ~np.eye(n, dtype=bool)
        cnt = nb.sum(axis=1, keepdims=True)
        safe = np.where(cnt == 0, 1, cnt)
        align = np.where(cnt > 0, (nb @ vel) / safe - vel, 0.0)
        cohes = np.where(cnt > 0, (nb[:, :, None] * d).sum(axis=1) / safe, 0.0)
        close = (dist < p.separation_radius) & ~np.eye(n, dtype=bool)
        sep = -(close[:, :, None] * d / np.where(dist == 0, 1, dist)[:, :, None] ** 2).sum(axis=1)
        vel = vel + p.w_alignment * align * p.dt * 5 + p.w_cohesion * cohes + p.w_separation * sep * p.dt
        speed = np.linalg.norm(vel, axis=1, keepdims=True)
        vel = vel * (p.max_speed / np.where(speed == 0, 1, speed))  # constant cruising speed
        pos = (pos + vel * p.dt) % p.world
        d, dist = distances()
        pol.append(polarization(vel))
        mind.append(float(dist[~np.eye(n, dtype=bool)].min()))
    return FlockRun(tuple(pol), tuple(mind), pos, vel)


@dataclass(frozen=True)
class ConsensusResult:
    estimate: RobustEstimate
    naive_mean: float
    faulty_rejected: tuple[int, ...]


def sensor_consensus(
    true_value: float, n: int, *, noise: float = 0.05, faulty: dict[int, float] | None = None, seed: int = 0
) -> ConsensusResult:
    """Each simulated robot reads ``true_value`` with noise; ``faulty`` maps robot id to a stuck reading."""
    rng = np.random.default_rng(seed)
    readings = true_value + rng.normal(scale=noise, size=n)
    for i, v in (faulty or {}).items():
        readings[i] = v
    est = robust_median(readings.tolist())
    rejected_vals = set(est.rejected)
    rejected = tuple(i for i, r in enumerate(readings.tolist()) if r in rejected_vals)
    return ConsensusResult(est, float(readings.mean()), rejected)
