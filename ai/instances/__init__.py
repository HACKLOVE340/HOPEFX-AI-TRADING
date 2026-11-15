# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Dynamic Instance Scaling.

Extends the Agent Registry (`ai/agent/registry.py`) to support creating
multiple instances of a single role when workloads demand it. One role
(e.g. "cybersecurity research") can have N independent instances each
investigating a different part of a large assessment.

The system scales according to the problem, not to a fixed limit.
"""

from .scaler import InstanceScaler, AgentInstance, InstanceStatus

__all__ = ["InstanceScaler", "AgentInstance", "InstanceStatus"]
