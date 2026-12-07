# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Digital twin of the platform's services and a contract for device twins (domain 39).

Observed state (what a health snapshot said, and when) and simulated state (what a
what-if predicts) live in separate fields and separate types. Nothing here fetches
anything: snapshots are passed in. Nothing here acts: device twins only PROPOSE.
"""

from ai.twin.device import CommandProposal, DeviceTwin, DeviceTwinBase, StateField, TwinError
from ai.twin.model import (
    ApplyResult,
    CalibrationResult,
    Entity,
    ObservedState,
    Simulation,
    TwinModel,
    calibrate,
    normalise_snapshot,
)

__all__ = [
    "ApplyResult",
    "CalibrationResult",
    "CommandProposal",
    "DeviceTwin",
    "DeviceTwinBase",
    "Entity",
    "ObservedState",
    "Simulation",
    "StateField",
    "TwinError",
    "TwinModel",
    "calibrate",
    "normalise_snapshot",
]
