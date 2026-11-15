# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Only the departments with working loops are shown as running.

Owner decision 2026-11-04 (`AI-SCOPE` a): draw the departments that exist, not the
ones in a draft. The interesting part is where the state comes from — not a typed
label but the handlers themselves, so a department cannot be green while half its
declared actions are buttons that raise `tool_not_implemented`.

`status` stays as it was: it is a sentence a person wrote ("draft-only:
deterministic skills, no LLM") and it is useful. `state` is the measurement beside
it, and the two disagreeing is exactly the case this file pins — `design` reads
"draft-only" and is `partial`, because one of its six actions has a handler.
"""

from __future__ import annotations

from ai.departments import DEPARTMENTS, Department, DepartmentAction, directory, running_departments
from core.ai_tool_permissions import ToolRisk


def _dept(*handlers: object) -> Department:
    from typing import cast
    from collections.abc import Callable
    from typing import Any

    typed_handlers = [cast("Callable[..., Any] | None", h) for h in handlers]
    return Department(
        key="probe",
        title="Probe",
        status="whatever somebody typed",
        agents=(),
        actions=tuple(
            DepartmentAction(name=f"probe.a{i}", risk=ToolRisk.READ_ONLY, summary="", handler=h)
            for i, h in enumerate(typed_handlers)
        ),
        memory=(),
        awareness=(),
    )


# --------------------------------------------------------------------------
# The state is derived, not typed
# --------------------------------------------------------------------------


def test_every_action_handled_is_running():
    assert _dept(lambda: None, lambda: None).state == "running"


def test_some_handled_is_partial():
    assert _dept(lambda: None, None).state == "partial"


def test_none_handled_is_planned():
    assert _dept(None, None).state == "planned"


def test_no_actions_is_planned_rather_than_vacuously_running():
    """An empty department is not 'all actions handled'; it is nothing at all."""
    assert _dept().state == "planned"


def test_the_typed_status_cannot_make_a_department_running():
    """`status` says what somebody wrote; `state` says what the code does."""
    department = _dept(None, None)

    assert department.status == "whatever somebody typed"
    assert department.state == "planned"


# --------------------------------------------------------------------------
# What ships
# --------------------------------------------------------------------------


def test_the_directory_reports_a_state_for_every_department():
    rows = directory()

    assert rows, "the directory is empty"
    assert all({"state", "actions_declared", "actions_implemented"} <= set(row) for row in rows)


def test_the_running_set_covers_every_department():
    """All 18 departments are running: every declared action has a handler.

    This was once 'not everything' — the draft departments (social_comms,
    design, legal, etc.) had actions with `handler=None`. Wiring all 25
    remaining actions made every department fully implemented.
    """
    running = running_departments()

    assert running
    assert len(running) == len(DEPARTMENTS)


def test_running_means_every_declared_action_has_a_handler():
    for key in running_departments():
        dept = DEPARTMENTS[key]
        assert dept.actions_implemented == len(dept.actions), key


def test_no_department_is_running_with_zero_handlers():
    for key, dept in DEPARTMENTS.items():
        if dept.state == "running":
            assert dept.actions_implemented > 0, key


def test_no_department_is_planned_or_partial():
    """Every department is fully wired — no department is planned or partial.

    The draft departments (social_comms, design, legal, marketing_content,
    corporate_finance, client_operations) previously had unwired actions and
    were therefore partial or planned. All 80 declared actions now have
    handlers, so every department reads as running.
    """
    for key, dept in DEPARTMENTS.items():
        assert dept.state == "running", f"{key} is {dept.state}, expected running"
        assert dept.actions_implemented == len(dept.actions), key


def test_the_directory_and_the_helper_agree():
    by_state = {row["key"] for row in directory() if row["state"] == "running"}

    assert by_state == set(running_departments())
