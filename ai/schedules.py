# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Every recurring task, in one place, with what it costs to leave running.

BOPS row 11 asks for routines on a schedule and says the decision belongs to the
owner, per schedule, because turning a loop on starts paid model calls. The loops
were each individually careful — `ai/evals/schedule.py` and `ai/improve/cycle.py`
refuse a typo, start one interval late and consult the ceiling — and yet nobody
could answer "what is currently recurring on this deployment, and what does it
spend?" without opening eight files. A per-schedule decision that requires
reading eight files is a decision most operators make once, by not looking.

So this module is an inventory, not a scheduler. It does not start, stop or
re-time anything: a second scheduler would be a second place for a loop to live
and the first place to drift from the real one. It reports.

## The three distinctions that matter

* **opt-in or on by default.** A watcher that polls a local table every two
  minutes is a different decision from a loop that spends money, and conflating
  them makes every question about either one unanswerable.
* **spends model calls itself, or dispatches work that does.** `spends_money` is
  about the loop's own calls; `dispatches_paid_work` is about a loop that looks
  free and hands work to something that is not. The second is the one that gets
  missed.
* **where the interval actually comes from.** For the two spending loops the
  answer is asked of the module that runs them (`interval_s()`), not re-derived
  here — an inventory that computes its own answer disagrees with the runner the
  first time either changes, and then the inventory is the thing an operator
  believes.

Every row names the function that starts it, and a test asserts each of those
still exists. A row whose entry point has been renamed is a row describing a task
that no longer runs.
"""

from __future__ import annotations

import math
import importlib
import logging
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Callable

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RecurringTask:
    """One thing this deployment does again and again, described honestly."""

    key: str
    title: str
    #: The variable that decides the interval. Named even when it defaults on.
    env_var: str
    #: The value the code applies when the variable is unset, in words.
    default: str
    #: Whether the task runs on a fresh deployment with nothing configured.
    on_by_default: bool
    #: True only when this loop itself issues paid model calls.
    spends_money: bool
    #: True when the loop hands work to something that spends (a job, an agent).
    dispatches_paid_work: bool
    #: Module and symbol that starts it, so a rename cannot go unnoticed.
    entry_point: str | None
    #: What it does, in one sentence an operator can act on.
    what_it_does: str
    #: Anything that can stop it running even when it is "on".
    depends_on: str = ""
    #: The same value as `default` in seconds, so `on` is a measurement rather
    #: than a reading of whether somebody set a variable. None means unset is off.
    default_seconds: float | None = None
    #: The floor the calling code applies to whatever the variable says.
    floor_seconds: float = 0.0

    @property
    def opt_in(self) -> bool:
        return not self.on_by_default


TASKS: tuple[RecurringTask, ...] = (
    RecurringTask(
        key="eval_schedule",
        title="Evaluation suite",
        env_var="AI_EVAL_SCHEDULE_HOURS",
        default="off",
        default_seconds=None,
        on_by_default=False,
        spends_money=True,
        dispatches_paid_work=False,
        entry_point="ai.evals.schedule:run_forever",
        what_it_does=(
            "Runs the eval suite so the promotion gate has evidence newer than its 24-hour bound. "
            "Every case is a paid model call, which is why it is off unless the owner sets an interval."
        ),
        depends_on="a working model chain and budget headroom",
    ),
    RecurringTask(
        key="improve_cycle",
        title="Self-improvement cycle",
        env_var="AI_IMPROVE_CYCLE_HOURS",
        default="off",
        default_seconds=None,
        on_by_default=False,
        spends_money=True,
        dispatches_paid_work=False,
        entry_point="ai.improve.cycle:run_forever",
        what_it_does=(
            "Proposes fixes from open findings. Its proposals land in the approval queue as pending "
            "entries; it does not apply them, and it does not run unless the owner sets an interval."
        ),
        depends_on="a working model chain, budget headroom, and Redis for the halt switch",
    ),
    RecurringTask(
        key="awareness_watchers",
        title="Department awareness watchers",
        env_var="AI_AWARENESS_INTERVAL_S",
        default="120 seconds",
        default_seconds=120.0,
        on_by_default=True,
        spends_money=False,
        dispatches_paid_work=False,
        entry_point="core.startup_factories:init_ai_awareness",
        what_it_does=(
            "Runs every department's registered watchers and queues what they notice as pending "
            "proposals. Watchers read platform state; they do not call a model."
        ),
    ),
    RecurringTask(
        key="ai_telemetry",
        title="Durable AI telemetry snapshot",
        env_var="AI_TELEMETRY_INTERVAL_S",
        default="60 seconds (floor 15)",
        default_seconds=60.0,
        floor_seconds=15.0,
        on_by_default=True,
        spends_money=False,
        dispatches_paid_work=False,
        entry_point="core.startup_factories:init_durable_ai_telemetry",
        what_it_does="Persists runtime measurements so they survive a restart. Reads counters; spends nothing.",
    ),
    RecurringTask(
        key="trigger_drain",
        title="Event-triggered task dispatcher",
        env_var="AI_TRIGGER_DRAIN_INTERVAL_S",
        default="0.25 seconds (floor 0.05)",
        default_seconds=0.25,
        floor_seconds=0.05,
        on_by_default=True,
        spends_money=False,
        dispatches_paid_work=True,
        entry_point="core.startup_factories:init_ai_triggered_tasks",
        what_it_does=(
            "Drains the trigger bus and starts the reviewed tasks it finds. The drain is free; the tasks "
            "it starts are jobs, and a job is where the spending happens."
        ),
    ),
    RecurringTask(
        key="agent_sweep",
        title="Agentic health sweep",
        env_var="AI_AGENT_SWEEP_INTERVAL_S",
        default="900 seconds",
        default_seconds=900.0,
        on_by_default=True,
        spends_money=False,
        dispatches_paid_work=True,
        entry_point="core.startup_factories:init_ai_agent_sweep",
        what_it_does=(
            "Sweeps the departments named in AI_AGENT_SWEEP_DEPARTMENTS and reports failures on the agent bus. "
            "Starts nothing at all when there is no tool bus on app state."
        ),
        depends_on="a tool bus on app state; without one the factory logs and returns",
    ),
    RecurringTask(
        key="outbox_relay",
        title="Outbox relay",
        env_var="OUTBOX_RELAY_INTERVAL_SECONDS",
        default="2 seconds",
        default_seconds=2.0,
        on_by_default=True,
        spends_money=False,
        dispatches_paid_work=False,
        entry_point="core.outbox:OutboxRelay.run",
        what_it_does="Delivers queued outbound messages. No model call, and a delivery that fails stays queued.",
    ),
    RecurringTask(
        key="financial_reconciliation",
        title="Financial reconciliation",
        env_var="RECONCILIATION_INTERVAL_SECONDS",
        default="300 seconds",
        default_seconds=300.0,
        on_by_default=True,
        spends_money=False,
        dispatches_paid_work=False,
        entry_point="finance.reconciliation:run_forever",
        what_it_does=(
            "Records a broker account snapshot and compares it against the "
            "internal ledger using Decimal arithmetic. Discrepancies are "
            "logged at ERROR for operator action — never auto-resolved. "
            "Financial integrity, no model call."
        ),
    ),
    RecurringTask(
        key="secrets_refresh",
        title="Secrets refresh",
        env_var="SECRETS_REFRESH_INTERVAL_SECONDS",
        default="300 seconds",
        default_seconds=300.0,
        on_by_default=True,
        spends_money=False,
        dispatches_paid_work=False,
        entry_point="core.secrets_manager:SecretsManager.refresh_loop",
        what_it_does="Re-reads the secret store so a rotation is picked up without a restart.",
    ),
    RecurringTask(
        key="signal_engine",
        title="Signal engine tick",
        env_var="SIGNAL_ENGINE_INTERVAL",
        default="60 seconds",
        default_seconds=60.0,
        on_by_default=True,
        spends_money=False,
        dispatches_paid_work=False,
        entry_point="core.signal_engine:run_signal_engine",
        what_it_does="Computes signals on the platform's own models. Local arithmetic; no vendor is called.",
    ),
    RecurringTask(
        key="price_stream",
        title="Price broadcast",
        env_var="PRICE_STREAM_INTERVAL",
        default="1 second",
        default_seconds=1.0,
        on_by_default=True,
        spends_money=False,
        dispatches_paid_work=False,
        entry_point="core.background_tasks:price_stream_loop",
        what_it_does="Pushes the broker's in-memory price table to connected clients. Reads a table; spends nothing.",
    ),
)

#: Tasks whose interval must be asked of the module that runs them, rather than
#: re-derived here. Each entry is (module, function) and is called with no
#: arguments, returning seconds or None when the task is off.
_AUTHORITATIVE: dict[str, tuple[str, str]] = {
    "eval_schedule": ("ai.evals.schedule", "interval_s"),
    "improve_cycle": ("ai.improve.cycle", "interval_s"),
}


def _resolve(key: str) -> tuple[float | None, str]:
    """(interval_seconds, source). `source` says who answered, because it differs."""
    authoritative = _AUTHORITATIVE.get(key)
    if authoritative is not None:
        module_name, function_name = authoritative
        try:
            module = importlib.import_module(module_name)
            resolved: Callable[[], float | None] = getattr(module, function_name)
            return resolved(), "module"
        except Exception as exc:
            # Not None with a shrug: an unreadable interval is a task we cannot
            # describe, and saying "off" would be inventing a fact.
            logger.warning("ai.schedules: %s's own interval could not be read (%s)", key, exc)
            return None, f"unreadable ({type(exc).__name__})"
    task = _BY_KEY[key]
    raw = (os.getenv(task.env_var, "") or "").strip()
    if not raw:
        # Unset is not "off" — the calling code applies its own default, and an
        # inventory that called those tasks off would report a fresh deployment
        # as idle while eight loops are running.
        if task.default_seconds is None:
            return None, "environment (unset = off)"
        return max(task.floor_seconds, task.default_seconds), "default"
    try:
        parsed = float(raw)
    except ValueError:
        return None, f"environment ({task.env_var} is not a number)"
    if parsed <= 0 or (isinstance(parsed, float) and (math.isnan(parsed) or math.isinf(parsed))):
        # The modules refuse these themselves; reporting them as a tiny interval
        # would describe a loop that does not exist.
        return None, "environment (not a positive finite interval)"
    return max(task.floor_seconds, parsed), "environment"


#: Humanisation boundaries for `_human` — under a minute reads in seconds,
#: under 90 minutes in minutes, under two days in hours, else days.
_HUMAN_MINUTES_BELOW = 90
_HUMAN_HOURS_BELOW = 5400
_HUMAN_DAYS_BELOW = 172800
_BY_KEY: dict[str, RecurringTask] = {task.key: task for task in TASKS}


def _human(seconds: float | None) -> str | None:
    if seconds is None:
        return None
    if seconds < _HUMAN_MINUTES_BELOW:
        return f"{seconds:g} seconds"
    if seconds < _HUMAN_HOURS_BELOW:
        return f"{seconds / 60:g} minutes"
    if seconds < _HUMAN_DAYS_BELOW:
        return f"{seconds / 3600:g} hours"
    return f"{seconds / 86400:g} days"


def inventory() -> dict[str, Any]:
    """Every recurring task with its live state, cost character and entry point.

    Read by `/safe-platform/schedules`. The shape is deliberately flat and
    complete: an operator deciding about one schedule should not have to ask a
    second question to find out what it costs.
    """
    rows: list[dict[str, Any]] = []
    for task in TASKS:
        interval, source = _resolve(task.key)
        on = interval is not None
        rows.append(
            {
                "key": task.key,
                "title": task.title,
                "env_var": task.env_var,
                "default": task.default,
                "on_by_default": task.on_by_default,
                "opt_in": task.opt_in,
                "on": on,
                "interval_seconds": interval,
                "interval_human": _human(interval),
                "interval_source": source,
                "spends_model_calls": task.spends_money,
                "dispatches_paid_work": task.dispatches_paid_work,
                "entry_point": task.entry_point,
                "depends_on": task.depends_on,
                "what_it_does": task.what_it_does,
            }
        )

    spending = [row["key"] for row in rows if row["spends_model_calls"] and row["on"]]
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "tasks": rows,
        "totals": {
            "tasks": len(rows),
            "on": sum(1 for row in rows if row["on"]),
            "off": sum(1 for row in rows if not row["on"]),
            "spending_now": spending,
            "dispatches_paid_work": [row["key"] for row in rows if row["dispatches_paid_work"]],
        },
        # Said plainly, because the inventory cannot answer it: a schedule that
        # runs four times an hour costs four times what one run costs, and only
        # the owner knows the ceiling.
        "cost_note": (
            "This reports which loops run and whether they spend. It cannot estimate a bill: "
            "the cost of one run is a model-price question and the interval is set here. "
            "Turning on a spending schedule is an owner decision, per schedule."
        ),
    }


__all__ = ["TASKS", "RecurringTask", "inventory"]
