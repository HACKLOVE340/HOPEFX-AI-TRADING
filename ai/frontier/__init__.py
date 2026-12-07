# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Frontier AI research simulations (crosswalk section 3.13).

Every module here is RESEARCH / SIMULATION ONLY:

* ``neuromorphic``   leaky integrate-and-fire spiking network with STDP (software, no neuromorphic chip)
* ``neuro``          Hebbian (Oja) and predictive-coding learners
* ``alife``          cellular automata and an evolving population with measured statistics
* ``embodied``       a grid-world agent whose every actuation passes an ``ai.hri`` safety envelope;
                     no real device exists or is reachable
* ``swarm_robotics`` boids flocking and robust consensus (reuses ``ai.swarm``); simulated robots only
* ``quantum``        a numpy statevector simulator and variational classifier -- a CLASSICAL simulation
* ``breadth``        a breadth-evaluation harness across HOPEFX AI modules; it never claims AGI

All of it is seeded and deterministic, makes no network call, and nothing here is
wired to trading, risk, execution or brokers (``tests/unit/test_frontier_research.py``
enforces that with an AST check).
"""

RESEARCH_LABEL = "research/simulation only; not production, not wired to trading"

__all__ = ["RESEARCH_LABEL"]
