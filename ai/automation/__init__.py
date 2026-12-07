# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Governed computer-use / browser-use / RPA plans (crosswalk 3.14.05, 3.14.06, 3.14.11).

Contracts only: no handler that drives a desktop or browser is registered, and
no production caller exists.
"""

from ai.automation.plan import (
    KIND_ACTIONS,
    ActionPlan,
    ActionStep,
    GovernedActionRunner,
    PlanRefused,
    RunReport,
    StepOutcome,
    validate,
)
from ai.automation.rpa import Recording

__all__ = [
    "KIND_ACTIONS",
    "ActionPlan",
    "ActionStep",
    "GovernedActionRunner",
    "PlanRefused",
    "Recording",
    "RunReport",
    "StepOutcome",
    "validate",
]
