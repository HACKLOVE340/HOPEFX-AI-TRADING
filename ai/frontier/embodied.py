# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# ruff: noqa: PLR2004  (a path needs at least two cells to move)
"""Embodied agent in a simulated grid world, every actuation gated by an ``ai.hri`` safety envelope.

There is NO real device. The agent's "body" is a cell in a numpy grid; each
move is expressed as an ``ai.hri.envelope.MotionRequest`` and executed only if
``SafetyEnvelope.check`` passes. A refused move is recorded and the cell is
avoided on replanning; missing human sensing halts the agent (fail-closed).
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from ai.hri.envelope import MotionRequest, SafetyEnvelope

LABEL = "simulation: grid-world body, no device, actuation gated by ai.hri envelope"

Cell = tuple[int, int]


@dataclass(frozen=True)
class GridWorld:
    width: int
    height: int
    obstacles: frozenset[Cell] = frozenset()
    cell_size: float = 1.0  # metres per cell

    def free(self, c: Cell) -> bool:
        return 0 <= c[0] < self.width and 0 <= c[1] < self.height and c not in self.obstacles

    def to_metres(self, c: Cell) -> tuple[float, float, float]:
        return (c[0] * self.cell_size, c[1] * self.cell_size, 0.0)


def plan(world: GridWorld, start: Cell, goal: Cell, avoid: set[Cell]) -> list[Cell] | None:
    """Breadth-first shortest path that knows obstacles and refused cells, nothing else."""
    prev: dict[Cell, Cell | None] = {start: None}
    q = deque([start])
    while q:
        c = q.popleft()
        if c == goal:
            path = [c]
            while (p := prev[path[-1]]) is not None:
                path.append(p)
            return path[::-1]
        for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n = (c[0] + d[0], c[1] + d[1])
            if n not in prev and world.free(n) and n not in avoid:
                prev[n] = c
                q.append(n)
    return None


@dataclass(frozen=True)
class EpisodeLog:
    reached_goal: bool
    halted_reason: str | None
    trajectory: tuple[Cell, ...]  # executed positions only
    refusals: tuple[tuple[Cell, tuple[str, ...]], ...]


@dataclass
class EmbodiedAgent:
    world: GridWorld
    envelope: SafetyEnvelope
    speed: float = 0.2  # m/s requested per move
    human_sensor: Callable[[Cell], float | None] = field(default=lambda _c: 10.0)
    max_steps: int = 500

    def run(self, start: Cell, goal: Cell) -> EpisodeLog:
        pos = start
        avoid: set[Cell] = set()
        traj: list[Cell] = [start]
        refusals: list[tuple[Cell, tuple[str, ...]]] = []
        for _ in range(self.max_steps):
            if pos == goal:
                return EpisodeLog(True, None, tuple(traj), tuple(refusals))
            path = plan(self.world, pos, goal, avoid)
            if path is None or len(path) < 2:
                return EpisodeLog(False, "no_safe_path", tuple(traj), tuple(refusals))
            nxt = path[1]
            req = MotionRequest(self.speed, self.world.to_metres(nxt), self.human_sensor(nxt))
            result = self.envelope.check(req)
            if not result.ok:
                refusals.append((nxt, result.violations))
                if "human_distance_unknown" in result.violations or "speed_missing_or_invalid" in result.violations:
                    return EpisodeLog(False, "sensing_or_command_invalid", tuple(traj), tuple(refusals))
                avoid.add(nxt)
                continue
            pos = nxt
            traj.append(pos)
        return EpisodeLog(pos == goal, None if pos == goal else "step_budget", tuple(traj), tuple(refusals))
