# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Strategic planning (crosswalk 3.4.08).

A ``Goal`` carries measurable objectives and a deadline. A ``Plan`` decomposes
it hierarchically into milestones and tasks with dependencies (a DAG; cycles
are refused through ``ai.jobs.durable.order_steps``, the same ordering the
durable runner uses), checks resource/budget constraints, computes the critical
path, compares alternative plans on caller-supplied criteria (every score is an
ESTIMATE), revises a plan when a milestone fails or an assumption changes (each
revision recorded with its reason), and exports tasks as
``ai.jobs.durable.TaskSpec`` objects WITHOUT running them.

A plan may not contain trading, order, broker or risk-limit actions. Nothing
here calls a model or the network, and nothing is wired to trading, risk,
execution or brokers (an AST test enforces it).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

from ai.jobs.durable import (
    PermanentStepError,
    StepContext,
    StepSpec,
    TaskRefused,
    TaskSpec,
    order_steps,
)


class PlanRefused(ValueError):
    """A plan, goal or revision that cannot be accepted."""


_FORBIDDEN = re.compile(
    r"\b(trade|trades|trading|order|orders|broker|brokers|buy|sell|position|positions|"
    r"leverage|risk[-_ ]?limit|risk limits|kill[-_ ]?switch|execute[-_ ]?order|lot|lots)\b",
    re.IGNORECASE,
)


def _check_text(*texts: str) -> None:
    for t in texts:
        m = _FORBIDDEN.search(re.sub(r"[_\-.]", " ", t or ""))
        if m:
            raise PlanRefused(f"plans may not include trading/order/broker/risk-limit actions: {m.group(0)!r}")


@dataclass(frozen=True)
class Objective:
    """A measurable objective: ``metric`` must reach ``target`` (direction ``>=`` or ``<=``)."""

    metric: str
    target: float
    direction: str = ">="

    def __post_init__(self) -> None:
        if not self.metric:
            raise PlanRefused("objective needs a metric")
        if self.direction not in (">=", "<="):
            raise PlanRefused("direction must be '>=' or '<='")
        _check_text(self.metric)

    def met(self, value: float) -> bool:
        return value >= self.target if self.direction == ">=" else value <= self.target


@dataclass(frozen=True)
class Goal:
    title: str
    objectives: tuple[Objective, ...]
    deadline: datetime

    def __post_init__(self) -> None:
        if not self.objectives:
            raise PlanRefused("a goal needs at least one measurable objective")
        if self.deadline.tzinfo is None:
            raise PlanRefused("deadline must be timezone-aware")
        _check_text(self.title)

    def evaluate(self, observed: Mapping[str, float]) -> dict[str, bool | None]:
        """Per objective: True/False, or None when the metric was not observed."""
        return {o.metric: (o.met(observed[o.metric]) if o.metric in observed else None) for o in self.objectives}


@dataclass(frozen=True)
class PlanTask:
    name: str
    milestone: str
    duration: float
    depends_on: tuple[str, ...] = ()
    resources: Mapping[str, float] = field(default_factory=dict)
    description: str = ""

    def __post_init__(self) -> None:
        if not self.name or self.duration < 0:
            raise PlanRefused(f"task {self.name!r} needs a name and a non-negative duration")
        _check_text(self.name, self.description, self.milestone)


@dataclass(frozen=True)
class Milestone:
    name: str
    description: str = ""

    def __post_init__(self) -> None:
        _check_text(self.name, self.description)


@dataclass(frozen=True)
class Revision:
    version: int
    reason: str
    by: str
    at: str
    changes: str


@dataclass
class Plan:
    goal: Goal
    milestones: list[Milestone]
    tasks: list[PlanTask]
    budget: Mapping[str, float] = field(default_factory=dict)
    assumptions: dict[str, str] = field(default_factory=dict)
    version: int = 1
    revisions: list[Revision] = field(default_factory=list)
    failed_milestones: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.validate()

    # -- structure -----------------------------------------------------
    def validate(self) -> None:
        names = {m.name for m in self.milestones}
        if len(names) != len(self.milestones):
            raise PlanRefused("duplicate milestone")
        for t in self.tasks:
            if t.milestone not in names:
                raise PlanRefused(f"task {t.name!r} references unknown milestone {t.milestone!r}")
        for k, v in self.assumptions.items():
            _check_text(k, v)
        self.order()
        violations = self.budget_violations()
        if violations:
            raise PlanRefused("budget exceeded: " + ", ".join(f"{k} {u}>{c}" for k, (u, c) in violations.items()))

    def order(self) -> list[PlanTask]:
        """Topological order; refuses cycles, duplicates and unknown dependencies."""
        by = {t.name: t for t in self.tasks}
        try:
            ordered = order_steps([StepSpec(t.name, _unbound, tuple(t.depends_on)) for t in self.tasks])
        except TaskRefused as exc:
            raise PlanRefused(str(exc)) from exc
        return [by[s.name] for s in ordered]

    def resource_use(self) -> dict[str, float]:
        use: dict[str, float] = {}
        for t in self.tasks:
            for k, v in t.resources.items():
                use[k] = use.get(k, 0.0) + float(v)
        return use

    def budget_violations(self) -> dict[str, tuple[float, float]]:
        use = self.resource_use()
        return {k: (use[k], float(cap)) for k, cap in self.budget.items() if use.get(k, 0.0) > float(cap)}

    def critical_path(self) -> tuple[list[str], float]:
        """Longest-duration dependency chain (earliest-finish schedule)."""
        finish: dict[str, float] = {}
        prev: dict[str, str | None] = {}
        for t in self.order():
            p = max(t.depends_on, key=lambda d: finish[d]) if t.depends_on else None
            start = finish[p] if p is not None else 0.0
            finish[t.name] = start + t.duration
            prev[t.name] = p
        if not finish:
            return [], 0.0
        end = max(finish, key=lambda n: finish[n])
        path: list[str] = []
        cur: str | None = end
        while cur is not None:
            path.append(cur)
            cur = prev[cur]
        return list(reversed(path)), finish[end]

    def hierarchy(self) -> dict[str, list[str]]:
        tree: dict[str, list[str]] = {m.name: [] for m in self.milestones}
        for t in self.tasks:
            tree[t.milestone].append(t.name)
        return tree

    # -- revision ------------------------------------------------------
    def _record(self, reason: str, by: str, changes: str) -> None:
        if not reason.strip() or not by.strip():
            raise PlanRefused("a revision needs a reason and an author")
        self.version += 1
        self.revisions.append(Revision(self.version, reason, by, datetime.now(UTC).isoformat(), changes))

    def mark_milestone_failed(self, milestone: str, *, reason: str, by: str) -> list[str]:
        """Record a failed milestone; returns tasks (in other milestones) now blocked by it."""
        if milestone not in {m.name for m in self.milestones}:
            raise PlanRefused(f"unknown milestone {milestone!r}")
        self.failed_milestones.add(milestone)
        failed_tasks = {t.name for t in self.tasks if t.milestone == milestone}
        blocked: set[str] = set()
        changed = True
        while changed:
            changed = False
            for t in self.tasks:
                if (
                    t.name not in blocked
                    and t.name not in failed_tasks
                    and any(d in failed_tasks or d in blocked for d in t.depends_on)
                ):
                    blocked.add(t.name)
                    changed = True
        self._record(reason, by, f"milestone {milestone} failed; blocked: {sorted(blocked)}")
        return sorted(blocked)

    def revise(
        self,
        *,
        reason: str,
        by: str,
        tasks: list[PlanTask] | None = None,
        milestones: list[Milestone] | None = None,
        assumptions: Mapping[str, str] | None = None,
    ) -> None:
        """Replace parts of the plan. The new shape is validated before anything is changed."""
        candidate = replace(
            self,
            milestones=list(milestones if milestones is not None else self.milestones),
            tasks=list(tasks if tasks is not None else self.tasks),
            assumptions={**self.assumptions, **(assumptions or {})},
            revisions=list(self.revisions),
            failed_milestones=set(self.failed_milestones),
        )  # __post_init__ validates
        changes = []
        if tasks is not None:
            changes.append("tasks")
        if milestones is not None:
            changes.append("milestones")
        if assumptions:
            changes.append("assumptions " + ", ".join(sorted(assumptions)))
        self.milestones, self.tasks, self.assumptions = candidate.milestones, candidate.tasks, candidate.assumptions
        self._record(reason, by, "; ".join(changes) or "no structural change")

    # -- export --------------------------------------------------------
    def to_task_specs(
        self,
        *,
        owner: str,
        bind: Callable[[PlanTask], Callable[[StepContext], object]] | None = None,
        max_cost: float | None = None,
    ) -> list[TaskSpec]:
        """One durable ``TaskSpec`` per milestone. Builds specs only; runs nothing.

        Steps are unbound (they raise ``PermanentStepError``) unless ``bind``
        supplies a function. Cross-milestone dependencies are dropped from the
        step graph and kept in ``params['external_depends_on']`` for the caller.
        """
        if not owner:
            raise PlanRefused("export needs an owner")
        specs: list[TaskSpec] = []
        ordered = self.order()
        for m in self.milestones:
            if m.name in self.failed_milestones:
                continue
            members = [t for t in ordered if t.milestone == m.name]
            local = {t.name for t in members}
            steps = [
                StepSpec(
                    t.name,
                    bind(t) if bind else _unbound,
                    tuple(d for d in t.depends_on if d in local),
                    idempotency_key=f"plan:{self.goal.title}:v{self.version}:{t.name}",
                )
                for t in members
            ]
            external = {t.name: [d for d in t.depends_on if d not in local] for t in members}
            specs.append(
                TaskSpec(
                    name=f"{self.goal.title}/{m.name}",
                    steps=steps,
                    owner=owner,
                    params={"plan_version": self.version, "external_depends_on": external},
                    max_cost=max_cost,
                )
            )
        return specs


def _unbound(ctx: StepContext) -> object:
    raise PermanentStepError(f"plan step {ctx.step!r} has no bound implementation")


@dataclass(frozen=True)
class ScenarioScore:
    name: str
    score: float
    criteria: dict[str, float]
    duration: float
    label: str = "ESTIMATE (not a measured outcome)"


def compare_scenarios(
    plans: Mapping[str, Plan],
    criteria: Mapping[str, Callable[[Plan], float]],
    weights: Mapping[str, float] | None = None,
) -> list[ScenarioScore]:
    """Score alternative plans on caller-supplied criteria; best first. Scores are estimates."""
    if not plans or not criteria:
        raise PlanRefused("need at least one plan and one criterion")
    weights = weights or dict.fromkeys(criteria, 1.0)
    out = []
    for name, plan in plans.items():
        vals = {k: float(fn(plan)) for k, fn in criteria.items()}
        total = sum(weights.get(k, 0.0) * v for k, v in vals.items())
        out.append(ScenarioScore(name, total, vals, plan.critical_path()[1]))
    return sorted(out, key=lambda s: (-s.score, s.name))
