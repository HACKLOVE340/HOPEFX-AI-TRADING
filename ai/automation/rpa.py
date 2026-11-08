# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""RPA: a recorded sequence of UI actions, replayed only as a governed plan.

A ``Recording`` holds steps whose string parameters may contain ``{name}``
placeholders. ``instantiate`` fills them from declared variables only (an
undeclared or missing variable refuses) and returns an ``ActionPlan`` of kind
``rpa``, which then goes through ``GovernedActionRunner`` like any other plan:
validated, dry-run by default, approved by someone else, dispatched by ToolBus.
"""

from __future__ import annotations

import re
import string
from collections.abc import Mapping
from dataclasses import dataclass

from ai.automation.plan import ActionPlan, ActionStep, PlanRefused, validate

_FIELD = string.Formatter()


def _fields(value: str) -> set[str]:
    return {f for _, f, _, _ in _FIELD.parse(value) if f}


@dataclass(frozen=True)
class Recording:
    name: str
    recorded_by: str
    steps: tuple[ActionStep, ...]
    variables: frozenset[str] = frozenset()
    allowed_domains: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        used: set[str] = set()
        for s in self.steps:
            for v in s.params.values():
                if isinstance(v, str):
                    used |= _fields(v)
        if undeclared := used - self.variables:
            raise PlanRefused([f"undeclared variables: {sorted(undeclared)}"])
        if any(not re.fullmatch(r"[a-z_][a-z0-9_]*", f) for f in used):
            raise PlanRefused(["variable names must be simple identifiers"])

    def instantiate(self, plan_id: str, values: Mapping[str, str], *, proposer: str) -> ActionPlan:
        if missing := self.variables - set(values):
            raise PlanRefused([f"missing variables: {sorted(missing)}"])
        if extra := set(values) - self.variables:
            raise PlanRefused([f"unknown variables: {sorted(extra)}"])
        steps = tuple(
            ActionStep(
                s.tool,
                {k: (v.format_map(dict(values)) if isinstance(v, str) else v) for k, v in s.params.items()},
            )
            for s in self.steps
        )
        plan = ActionPlan(plan_id, "rpa", proposer, f"replay {self.name}", steps, self.allowed_domains)
        if reasons := validate(plan):
            raise PlanRefused(reasons)
        return plan
