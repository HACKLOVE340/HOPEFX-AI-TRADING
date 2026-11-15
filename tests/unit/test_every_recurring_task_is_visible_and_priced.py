# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""BOPS row 11: the set of recurring tasks is visible, and the inventory is true.

The row's decision belongs to the owner, per schedule. That only works if the
owner can see the set. Each loop was already careful on its own — this file is
about whether the *inventory* is honest, which fails in four specific ways:

*   it says a task is off when the code is running it at its default;
*   it computes an interval itself, so it disagrees with the module that runs it;
*   it reports a task whose entry point no longer exists, describing a loop that
    cannot start;
*   it hides which loops spend money, which is the only column the owner needs.

Each of the four is asserted below, in both directions where a direction exists.
"""

from __future__ import annotations

import asyncio
import importlib
import os

import pytest

from ai import schedules


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for task in schedules.TASKS:
        monkeypatch.delenv(task.env_var, raising=False)
    yield


# --------------------------------------------------------------------------
# The registry describes things that exist
# --------------------------------------------------------------------------


def _resolves(entry_point: str) -> bool:
    """Whether `module:attribute` (or `module:Class.method`) is still there."""
    module_name, _, attribute = entry_point.partition(":")
    try:
        target: object = importlib.import_module(module_name)
    except Exception:
        return False
    for part in attribute.split("."):
        target = getattr(target, part, None)
        if target is None:
            return False
    return True


def test_every_row_names_an_entry_point_that_still_exists():
    """A row whose entry point was renamed describes a loop that cannot start."""
    for task in schedules.TASKS:
        assert task.entry_point, f"{task.key} names no entry point"
        assert _resolves(task.entry_point), f"{task.entry_point} no longer exists"


def test_no_two_rows_share_a_key_or_a_variable():
    keys = [task.key for task in schedules.TASKS]
    variables = [task.env_var for task in schedules.TASKS]

    assert len(keys) == len(set(keys))
    assert len(variables) == len(set(variables))


def test_only_the_two_loops_that_call_a_model_are_marked_as_spending():
    """Adding a spending loop has to be a conscious edit to this list."""
    spending = {task.key for task in schedules.TASKS if task.spends_money}

    assert spending == {"eval_schedule", "improve_cycle"}


def test_the_loops_that_hand_work_to_something_that_spends_are_named():
    """The free-looking loop that dispatches paid work is the one that gets missed."""
    dispatching = {task.key for task in schedules.TASKS if task.dispatches_paid_work}

    assert dispatching == {"trigger_drain", "agent_sweep"}


# --------------------------------------------------------------------------
# "Off" means off, and "on" means the code is running it
# --------------------------------------------------------------------------


def test_an_opt_in_task_is_off_when_its_variable_is_unset():
    rows = {row["key"]: row for row in schedules.inventory()["tasks"]}

    assert rows["eval_schedule"]["on"] is False
    assert rows["improve_cycle"]["on"] is False
    assert rows["eval_schedule"]["interval_seconds"] is None


def test_a_task_on_by_default_reports_the_interval_the_code_actually_uses():
    """Unset is not off: the caller applies its own default and the loop runs."""
    rows = {row["key"]: row for row in schedules.inventory()["tasks"]}

    assert rows["awareness_watchers"]["on"] is True
    assert rows["awareness_watchers"]["interval_seconds"] == 120.0
    assert rows["awareness_watchers"]["interval_source"] == "default"


def test_setting_the_variable_changes_the_answer(monkeypatch):
    monkeypatch.setenv("AI_EVAL_SCHEDULE_HOURS", "6")

    rows = {row["key"]: row for row in schedules.inventory()["tasks"]}

    assert rows["eval_schedule"]["on"] is True
    assert rows["eval_schedule"]["interval_seconds"] == 6 * 3600
    assert rows["eval_schedule"]["interval_source"] == "module"


def test_a_variable_the_calling_code_would_refuse_is_reported_as_off(monkeypatch):
    monkeypatch.setenv("AI_EVAL_SCHEDULE_HOURS", "not-a-number")

    row = {row["key"]: row for row in schedules.inventory()["tasks"]}["eval_schedule"]

    # The module is the authority and it refuses the value, so the inventory
    # repeats that refusal rather than re-reading the variable and disagreeing.
    assert row["on"] is False
    assert row["interval_source"] == "module"


@pytest.mark.parametrize("value", ["0", "-5", "inf", "nan"])
def test_an_interval_the_modules_would_refuse_is_not_reported_as_a_loop(monkeypatch, value):
    monkeypatch.setenv("AI_IMPROVE_CYCLE_HOURS", value)

    row = {row["key"]: row for row in schedules.inventory()["tasks"]}["improve_cycle"]

    assert row["on"] is False


def test_the_floor_the_calling_code_applies_is_applied_here_too(monkeypatch):
    """A one-second telemetry interval is a ten-second loop; the row must say so."""
    monkeypatch.setenv("AI_TELEMETRY_INTERVAL_S", "1")

    row = {row["key"]: row for row in schedules.inventory()["tasks"]}["ai_telemetry"]

    assert row["interval_seconds"] == 15.0


# --------------------------------------------------------------------------
# The inventory is asked, not re-derived
# --------------------------------------------------------------------------


def test_the_spending_loops_interval_is_asked_of_the_module_that_runs_it(monkeypatch):
    """An inventory that computes its own answer disagrees with the runner."""
    from ai.evals import schedule as eval_schedule

    monkeypatch.setenv("AI_EVAL_SCHEDULE_HOURS", "3")
    theirs = eval_schedule.interval_s()

    row = {row["key"]: row for row in schedules.inventory()["tasks"]}["eval_schedule"]

    assert theirs == 3 * 3600
    assert row["interval_seconds"] == theirs
    assert row["interval_source"] == "module"


def test_an_unreadable_module_is_reported_rather_than_called_off(monkeypatch):
    """`we could not tell` and `it is off` are different facts."""
    monkeypatch.setattr(schedules, "_AUTHORITATIVE", {"eval_schedule": ("ai.evals.nope", "interval_s")})

    row = {row["key"]: row for row in schedules.inventory()["tasks"]}["eval_schedule"]

    assert row["on"] is False
    assert "unreadable" in row["interval_source"]


# --------------------------------------------------------------------------
# The totals, and the route
# --------------------------------------------------------------------------


def test_the_totals_agree_with_the_rows_and_name_what_spends_now(monkeypatch):
    monkeypatch.setenv("AI_EVAL_SCHEDULE_HOURS", "12")

    inventory = schedules.inventory()
    rows = inventory["tasks"]

    assert inventory["totals"]["tasks"] == len(rows)
    assert inventory["totals"]["on"] == sum(1 for row in rows if row["on"])
    assert inventory["totals"]["off"] == sum(1 for row in rows if not row["on"])
    assert inventory["totals"]["spending_now"] == ["eval_schedule"]


def test_the_route_returns_the_same_inventory():
    from api.safe_agent_platform import schedules as route

    body = asyncio.run(route(_=None))

    assert body["totals"]["tasks"] == len(schedules.TASKS)
    assert {row["key"] for row in body["tasks"]} == {task.key for task in schedules.TASKS}


def test_the_inventory_says_what_it_cannot_measure():
    """It reports which loops run; it does not pretend to know the bill."""
    assert "cannot estimate a bill" in schedules.inventory()["cost_note"]


def test_the_inventory_does_not_start_anything():
    """Reporting must not be a side door into scheduling."""
    assert not hasattr(schedules, "start")
    assert not hasattr(schedules, "run")
    assert os.getenv("AI_EVAL_SCHEDULE_HOURS") is None
