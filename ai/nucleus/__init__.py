# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The Central Intelligence Nucleus.

Sits between the conversation surface (`ai/assistant/service.py`) and the
execution fabric (`ai/agent/orchestrator.py`). It is the component that:

* classifies request complexity (simple / complex / deep investigation);
* selects agents from the governed registry (`ai/agent/registry.py`);
* creates a task plan as a `TaskGraph` (`ai/bus/graph.py`);
* dispatches the plan through the orchestrator;
* collects results into the shared workspace (`ai/workspace/`);
* synthesizes the final result, keeping disagreements visible.

Nothing here calls a model directly. The nucleus is a planner and a
synthesizer; model calls happen inside agent execution.
"""

from .planner import CentralNucleus, ComplexityLevel, NucleusPlan

__all__ = ["CentralNucleus", "ComplexityLevel", "NucleusPlan"]
