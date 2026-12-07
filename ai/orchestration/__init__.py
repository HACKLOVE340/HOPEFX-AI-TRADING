# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Event-Driven Orchestration.

Extends the synchronous task graph (`ai/bus/graph.py`) with event-driven
dispatch. Tasks emit events, the dispatcher routes them, divisions
handle them in parallel, the workspace accumulates evidence, and the
verification layer consumes completion events.

This is what makes hundreds of agent instances feasible: instead of
synchronous request-response, agents communicate through structured
events and shared task state.
"""

from .dispatcher import EventDispatcher, OrchestrationEvent, EventType

__all__ = ["EventDispatcher", "OrchestrationEvent", "EventType"]
