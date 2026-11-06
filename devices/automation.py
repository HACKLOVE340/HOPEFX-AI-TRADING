# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""devices/automation.py — schedules that survive a restart without replaying a physical action.

The dangerous moment in any automation is the restart. A schedule that fired "turn
the light on" at 07:00 is harmless to replay at 09:00; a schedule that fired
"open the garage" or any motion command is not. So the rule here is not
"resume where you left off" but:

* on restart, every automation whose action is **motion or sensitive** is marked
  ``blocked_after_restart`` and does **not** catch up on a missed fire time — it
  resumes at its next future fire, and a human has to see the block (DEV-017);
* read/control automations may catch up once, bounded by a maximum lateness, and
  the catch-up is recorded as such rather than passed off as an on-time run;
* every attempt is logged with its outcome, retries are bounded per fire, and any
  retry that would re-perform a physical action is refused rather than attempted.

An automation never overrides a person. When an operator takes manual control,
automations targeting that device are suspended until they release it (DEV-018),
and a safety action outranks everything.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Callable, Iterable, Sequence

from .dispatch import ActionRecord, ActionState, Dispatcher, DispatchContext, ExpectedEffect
from .manifest import Authority

logger = logging.getLogger(__name__)


class AutomationState(str, Enum):
    ENABLED = "enabled"
    SUSPENDED_MANUAL = "suspended_manual_override"
    BLOCKED_AFTER_RESTART = "blocked_after_restart"
    DISABLED = "disabled"


class RunOutcome(str, Enum):
    EXECUTED = "executed"
    SKIPPED_NO_CATCHUP = "skipped_no_catchup"
    REFUSED = "refused"
    FAILED = "failed"
    DEFERRED_MANUAL = "deferred_manual_override"


@dataclass
class RunLog:
    automation_id: str
    due_at: datetime
    ran_at: datetime
    outcome: RunOutcome
    catch_up: bool
    attempts: int
    detail: str
    action_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "automation_id": self.automation_id,
            "due_at": self.due_at.isoformat(),
            "ran_at": self.ran_at.isoformat(),
            "outcome": self.outcome.value,
            "catch_up": self.catch_up,
            "attempts": self.attempts,
            "detail": self.detail,
            "action_id": self.action_id,
        }


@dataclass
class Automation:
    """A permitted schedule with a bounded retry policy and a visible override."""

    automation_id: str
    owner: str
    device_id: str
    operation: str
    authority: Authority
    parameters: dict[str, Any]
    schedule: str  # a human-readable cadence, e.g. "daily at 07:00"
    next_due: datetime
    enabled: bool = True
    max_retries: int = 2
    max_catch_up: timedelta = timedelta(minutes=15)
    expected: tuple[ExpectedEffect, ...] = ()
    state: AutomationState = AutomationState.ENABLED
    runs: list[RunLog] = field(default_factory=list)
    manual_override_by: str = ""
    blocked_reason: str = ""

    @property
    def is_person_override(self) -> bool:
        return bool(self.manual_override_by)

    def as_dict(self) -> dict[str, Any]:
        return {
            "automation_id": self.automation_id,
            "owner": self.owner,
            "device_id": self.device_id,
            "operation": self.operation,
            "authority": self.authority.value,
            "parameters": dict(self.parameters),
            "schedule": self.schedule,
            "next_due": self.next_due.isoformat(),
            "enabled": self.enabled,
            "state": self.state.value,
            "manual_override_by": self.manual_override_by or None,
            "blocked_reason": self.blocked_reason or None,
            "max_retries": self.max_retries,
            "runs": [r.as_dict() for r in self.runs[-20:]],
        }


@dataclass
class AutomationEngine:
    """Fires schedules, and refuses to replay the ones that must not be replayed."""

    dispatcher: Dispatcher
    automations: dict[str, Automation] = field(default_factory=dict)

    def add(self, automation: Automation) -> None:
        self.automations[automation.automation_id] = automation

    def after_restart(self, *, now: datetime | None = None) -> list[dict[str, Any]]:
        """Mark what a restart blocks, and say so — instead of catching up silently."""
        now = now or datetime.now(timezone.utc)
        blocked: list[dict[str, Any]] = []
        for a in self.automations.values():
            if not a.enabled or a.state is AutomationState.DISABLED:
                continue
            if a.authority in {Authority.MOTION, Authority.SENSITIVE}:
                a.state = AutomationState.BLOCKED_AFTER_RESTART
                a.blocked_reason = (
                    f"{a.authority.value} automations do not replay after a restart; the process cannot know "
                    "whether the action already happened, and repeating it would act on the physical world twice"
                )
                if a.next_due <= now:
                    a.next_due = _next_future_fire(a, now)
                blocked.append(
                    {
                        "automation_id": a.automation_id,
                        "authority": a.authority.value,
                        "reason": a.blocked_reason,
                        "resumes_at": a.next_due.isoformat(),
                    }
                )
            else:
                a.state = AutomationState.ENABLED
        return blocked

    def operator_override(self, automation_id: str, *, by: str) -> Automation:
        """A person takes control of a device; automations touching it stand down."""
        a = self.automations[automation_id]
        a.manual_override_by = by
        a.state = AutomationState.SUSPENDED_MANUAL
        return a

    def release_override(self, automation_id: str) -> Automation:
        a = self.automations[automation_id]
        a.manual_override_by = ""
        if a.state is AutomationState.SUSPENDED_MANUAL:
            a.state = AutomationState.ENABLED if a.enabled else AutomationState.DISABLED
        return a

    def due(self, *, now: datetime | None = None) -> list[Automation]:
        now = now or datetime.now(timezone.utc)
        return [a for a in self.automations.values() if a.enabled and a.next_due <= now]

    def run_due(
        self,
        *,
        contexts: Callable[[Automation], DispatchContext],
        now: datetime | None = None,
    ) -> list[RunLog]:
        """Execute everything due, respecting overrides, blocks and catch-up bounds."""
        now = now or datetime.now(timezone.utc)
        logs: list[RunLog] = []
        for a in self.due(now=now):
            if a.state is AutomationState.SUSPENDED_MANUAL:
                logs.append(
                    RunLog(
                        a.automation_id,
                        a.next_due,
                        now,
                        RunOutcome.DEFERRED_MANUAL,
                        False,
                        0,
                        f"a person ({a.manual_override_by}) holds this device; the schedule waits",
                    )
                )
                continue

            if a.state is AutomationState.BLOCKED_AFTER_RESTART:
                logs.append(
                    RunLog(a.automation_id, a.next_due, now, RunOutcome.SKIPPED_NO_CATCHUP, False, 0, a.blocked_reason)
                )
                a.next_due = _next_future_fire(a, now)
                continue

            lateness = now - a.next_due
            catch_up = lateness > timedelta(seconds=1)
            if catch_up and lateness > a.max_catch_up:
                log = RunLog(
                    a.automation_id,
                    a.next_due,
                    now,
                    RunOutcome.SKIPPED_NO_CATCHUP,
                    True,
                    0,
                    (
                        f"missed by {int(lateness.total_seconds())} s, beyond the "
                        f"{int(a.max_catch_up.total_seconds())} s catch-up bound; a missed schedule is not a "
                        "reason to act late"
                    ),
                )
                logs.append(log)
                a.runs.append(log)
                a.next_due = _next_future_fire(a, now)
                continue

            log = self._attempt(a, contexts(a), now=now, catch_up=catch_up)
            logs.append(log)
            a.runs.append(log)
            a.next_due = _next_future_fire(a, now)
        return logs

    def _attempt(self, a: Automation, context: DispatchContext, *, now: datetime, catch_up: bool) -> RunLog:
        attempts = 0
        last: ActionRecord | None = None
        detail = ""
        while attempts <= a.max_retries:
            attempts += 1
            last = self.dispatcher.propose(
                device_id=a.device_id,
                operation=a.operation,
                parameters=a.parameters,
                context=context,
                expected=a.expected,
            )
            if last.refusal is not None:
                return RunLog(
                    a.automation_id,
                    a.next_due if len(a.runs) == 0 else now,
                    now,
                    RunOutcome.REFUSED,
                    catch_up,
                    attempts,
                    "; ".join(last.refusal_reasons) or (last.refusal.value if last.refusal else ""),
                    last.action_id,
                )
            # A retry only repeats the *send*, never a physical action whose
            # outcome is unknown: an in-flight command is left to the deadline.
            if last.state is ActionState.SENT or last.state is ActionState.ACKNOWLEDGED:
                detail = "sent; outcome is decided by an observation, not by a retry"
                break
            detail = f"state after attempt {attempts}: {last.state.value}"
            if last.state in {ActionState.COMPLETED, ActionState.FAILED, ActionState.UNKNOWN}:
                break
        outcome = {
            ActionState.COMPLETED: RunOutcome.EXECUTED,
            ActionState.FAILED: RunOutcome.FAILED,
            ActionState.UNKNOWN: RunOutcome.FAILED,
        }.get(last.state if last else ActionState.UNKNOWN, RunOutcome.EXECUTED)
        return RunLog(a.automation_id, now, now, outcome, catch_up, attempts, detail, last.action_id if last else None)


def _next_future_fire(a: Automation, now: datetime) -> datetime:
    """Advance a schedule to its next future fire without inventing a cadence.

    Without a parsed cadence the safe advance is one interval past the miss, and
    the automation's ``schedule`` string remains the human's statement of intent.
    """
    step = timedelta(days=1) if "daily" in a.schedule.lower() else timedelta(hours=1)
    candidate = a.next_due + step
    while candidate <= now:
        candidate += step
    return candidate


def blocked_after_restart_summary(automations: Iterable[Automation]) -> dict[str, Any]:
    items: list[dict[str, Any]] = [a.as_dict() for a in automations if a.state is AutomationState.BLOCKED_AFTER_RESTART]
    return {
        "count": len(items),
        "automations": items,
        "statement": (
            "These schedules will not catch up on a fire time missed while the process was down. "
            "Repeating an access or motion action is a physical act with consequences; a person decides."
        ),
        "resumes": "each returns to its next future fire time",
    }


def describe_states(states: Sequence[AutomationState]) -> dict[str, int]:
    counts = {s.value: 0 for s in AutomationState}
    for s in states:
        counts[s.value] += 1
    return counts
