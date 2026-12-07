# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""UCT Monte Carlo Tree Search (crosswalk 3.4.13).

Seeded and deterministic for a given environment and seed. The returned
``value`` of each root action is a Monte Carlo ESTIMATE from rollouts, not a
guarantee.
"""

from __future__ import annotations

import math
import random
from collections.abc import Hashable, Sequence
from dataclasses import dataclass, field
from typing import Protocol


class Environment(Protocol):
    def actions(self, state: Hashable) -> Sequence[Hashable]: ...
    def step(self, state: Hashable, action: Hashable) -> Hashable: ...
    def is_terminal(self, state: Hashable) -> bool: ...
    def reward(self, state: Hashable) -> float: ...


@dataclass
class _Node:
    state: Hashable
    parent: _Node | None
    action: Hashable | None
    untried: list[Hashable]
    children: list[_Node] = field(default_factory=list)
    visits: int = 0
    total: float = 0.0


@dataclass(frozen=True)
class MCTSResult:
    best_action: Hashable
    visits: dict[Hashable, int]
    values: dict[Hashable, float]
    iterations: int
    kind: str = "estimate"


def mcts(
    env: Environment,
    root_state: Hashable,
    *,
    iterations: int = 1000,
    exploration: float = math.sqrt(2),
    rollout_depth: int = 100,
    seed: int = 0,
) -> MCTSResult:
    """Run UCT from ``root_state`` and return the most-visited root action."""
    if iterations < 1:
        raise ValueError("iterations must be >= 1")
    if env.is_terminal(root_state):
        raise ValueError("root state is terminal: nothing to search")
    rng = random.Random(seed)
    root = _Node(root_state, None, None, list(env.actions(root_state)))
    if not root.untried:
        raise ValueError("root state has no actions")

    for _ in range(iterations):
        node = root
        # selection
        while not node.untried and node.children:
            log_n = math.log(node.visits)
            node = max(
                node.children,
                key=lambda c: c.total / c.visits + exploration * math.sqrt(log_n / c.visits),
            )
        # expansion
        if node.untried and not env.is_terminal(node.state):
            action = node.untried.pop(rng.randrange(len(node.untried)))
            nxt = env.step(node.state, action)
            child = _Node(nxt, node, action, [] if env.is_terminal(nxt) else list(env.actions(nxt)))
            node.children.append(child)
            node = child
        # rollout
        state, depth = node.state, 0
        while not env.is_terminal(state) and depth < rollout_depth:
            acts = env.actions(state)
            if not acts:
                break
            state = env.step(state, acts[rng.randrange(len(acts))])
            depth += 1
        value = float(env.reward(state))
        # backpropagation
        back: _Node | None = node
        while back is not None:
            back.visits += 1
            back.total += value
            back = back.parent

    visits = {c.action: c.visits for c in root.children}
    values = {c.action: c.total / c.visits for c in root.children}
    best = max(root.children, key=lambda c: (c.visits, c.total / c.visits)).action
    return MCTSResult(best_action=best, visits=visits, values=values, iterations=iterations)
