# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""TwinModel: entities, declared dependencies, observed vs simulated state."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from ai.twin.device import DeviceTwin, TwinError

DEFAULT_STALE_AFTER_S = 120.0

#: Statuses (health "components", component-registry, breaker "state") that mean up.
_HEALTHY = frozenset({"healthy", "ok", "closed"})


@dataclass(frozen=True)
class Entity:
    name: str
    kind: str = "service"  # service | device
    depends_on: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ObservedState:
    """What a snapshot said. Never written by a simulation."""

    status: str
    healthy: bool
    observed_at: float
    detail: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Simulation:
    """A what-if result. ``kind`` is always "simulation"; it is not an observation."""

    scenario: str  # failure | recovery
    target: str
    affected: tuple[str, ...]
    assumptions: tuple[str, ...]
    simulated_at: float
    based_on_observed_at: float | None
    kind: str = "simulation"


@dataclass(frozen=True)
class ApplyResult:
    applied: tuple[str, ...]
    unknown: tuple[str, ...]  # in the snapshot, not a declared entity (never auto-created)
    ignored_older: tuple[str, ...]  # snapshot older than what is already held


@dataclass(frozen=True)
class CalibrationResult:
    predicted: tuple[str, ...]
    actual: tuple[str, ...]
    true_positives: tuple[str, ...]
    unobserved_predicted: tuple[str, ...]
    precision: float | None  # None when nothing was predicted: undefined, not 1.0
    recall: float | None  # None when nothing was actually impacted


def _is_healthy(status: str) -> bool:
    return status.strip().lower() in _HEALTHY


def normalise_snapshot(snapshot: Mapping[str, Any], observed_at: float) -> dict[str, ObservedState]:
    """Read the repo's existing dict shapes without modifying those modules.

    * ``core.health`` /health body or ``_probe_components``: ``{"components": {name: "healthy"|...}}``
    * ``ComponentRegistry.summary()``: ``{name: "ok"|"failed"|"skipped"|"pending"}``
    * ``resilience.service_circuit_breakers`` status: ``{"breakers": {name: {"state": ...}}}``
      (also ``ai.gateway.breakers.status()``: ``{name: {"state": ...}}``)
    """
    out: dict[str, ObservedState] = {}

    def put(name: str, status: Any, detail: Mapping[str, Any] | None = None) -> None:
        s = str(status)
        out[name] = ObservedState(s, _is_healthy(s), observed_at, dict(detail or {}))

    if isinstance(snapshot.get("breakers"), Mapping):
        for name, st in snapshot["breakers"].items():
            if isinstance(st, Mapping):
                put(name, st.get("state", "unknown"), st)
            else:
                put(name, st)
    if isinstance(snapshot.get("components"), Mapping):
        for name, st in snapshot["components"].items():
            put(name, st)
    if not out:
        for name, st in snapshot.items():
            if isinstance(st, Mapping) and "state" in st:
                put(name, st["state"], st)
            elif isinstance(st, str):
                put(name, st)
    return out


class TwinModel:
    """Twin of the platform. Observed and simulated state never share a field."""

    def __init__(self, stale_after_s: float = DEFAULT_STALE_AFTER_S) -> None:
        if stale_after_s <= 0:
            raise TwinError("stale_after_s must be positive")
        self.stale_after_s = stale_after_s
        self._entities: dict[str, Entity] = {}
        self._observed: dict[str, ObservedState] = {}
        self._simulations: list[Simulation] = []

    # -- structure ---------------------------------------------------------
    def add_entity(self, name: str, depends_on: Iterable[str] = (), kind: str = "service") -> Entity:
        if name in self._entities:
            raise TwinError(f"entity {name!r} already declared")
        ent = Entity(name, kind, frozenset(depends_on))
        self._entities[name] = ent
        return ent

    def add_device(self, twin: DeviceTwin, depends_on: Iterable[str] = ()) -> Entity:
        return self.add_entity(twin.device_id, depends_on, kind="device")

    @classmethod
    def from_components(cls, components: Mapping[str, Any], **kw: Any) -> TwinModel:
        """Build from ``ComponentRegistry._components`` (objects with ``.deps``) or ``{name: {"deps": [...]}}``."""
        model = cls(**kw)
        for name, comp in components.items():
            deps = comp.get("deps", []) if isinstance(comp, Mapping) else getattr(comp, "deps", [])
            model._entities[name] = Entity(name, "service", frozenset(deps))
        return model

    def validate(self) -> list[str]:
        """Problems in the declared graph: undeclared dependencies and cycles."""
        problems = [
            f"{e.name} depends on undeclared {d}"
            for e in self._entities.values()
            for d in sorted(e.depends_on)
            if d not in self._entities
        ]
        visiting, done = 1, 2
        state: dict[str, int] = {}

        def visit(n: str) -> bool:
            if state.get(n) == visiting:
                return True
            if state.get(n) == done or n not in self._entities:
                return False
            state[n] = visiting
            cyc = any(visit(d) for d in self._entities[n].depends_on)
            state[n] = done
            return cyc

        if any(visit(n) for n in list(self._entities)):
            problems.append("dependency cycle")
        return problems

    @property
    def entities(self) -> Mapping[str, Entity]:
        return dict(self._entities)

    # -- observed state ----------------------------------------------------
    def apply_snapshot(self, snapshot: Mapping[str, Any], observed_at: float) -> ApplyResult:
        applied, unknown, older = [], [], []
        for name, obs in normalise_snapshot(snapshot, observed_at).items():
            if name not in self._entities:
                unknown.append(name)
            elif name in self._observed and self._observed[name].observed_at > observed_at:
                older.append(name)
            else:
                self._observed[name] = obs
                applied.append(name)
        return ApplyResult(tuple(sorted(applied)), tuple(sorted(unknown)), tuple(sorted(older)))

    def sync_device(self, twin: DeviceTwin, raw: Mapping[str, Any], observed_at: float) -> Any:
        if twin.device_id not in self._entities:
            raise TwinError(f"device {twin.device_id!r} not registered")
        obs = twin.sync(raw, observed_at)
        self._observed[twin.device_id] = obs
        return obs

    def observed(self, name: str) -> ObservedState | None:
        return self._observed.get(name)

    def last_synced(self, name: str) -> float | None:
        o = self._observed.get(name)
        return o.observed_at if o else None

    def is_stale(self, name: str, now: float) -> bool:
        """Never-synced counts as stale: absence of data is not freshness."""
        ts = self.last_synced(name)
        return ts is None or (now - ts) > self.stale_after_s

    def stale_entities(self, now: float) -> list[str]:
        return sorted(n for n in self._entities if self.is_stale(n, now))

    # -- simulated state ---------------------------------------------------
    def dependents(self, name: str) -> set[str]:
        """Everything that transitively depends on ``name``."""
        if name not in self._entities:
            raise TwinError(f"unknown entity {name!r}")
        found: set[str] = set()
        frontier = [name]
        while frontier:
            cur = frontier.pop()
            for e in self._entities.values():
                if cur in e.depends_on and e.name not in found and e.name != name:
                    found.add(e.name)
                    frontier.append(e.name)
        return found

    def _based_on(self) -> float | None:
        return max((o.observed_at for o in self._observed.values()), default=None)

    def simulate_failure(self, entity: str, now: float = 0.0) -> Simulation:
        affected = tuple(sorted(self.dependents(entity)))
        sim = Simulation(
            "failure",
            entity,
            affected,
            (f"{entity} becomes unavailable", "every declared dependency is a hard dependency (no fallback)"),
            now,
            self._based_on(),
        )
        self._simulations.append(sim)
        return sim

    def simulate_recovery(self, entity: str, now: float = 0.0) -> Simulation:
        """Entities now observed unhealthy that would come back if ``entity`` recovered.

        Only dependents observed unhealthy are considered, and only when every one of
        their dependencies is observed healthy or itself recovers.
        """
        deps = self.dependents(entity)
        recovered: set[str] = {entity}

        def ok(n: str) -> bool:
            o = self._observed.get(n)
            return n in recovered or (o is not None and o.healthy)

        changed = True
        while changed:
            changed = False
            for n in sorted(deps - recovered):
                o = self._observed.get(n)
                if o is not None and not o.healthy and all(ok(d) for d in self._entities[n].depends_on):
                    recovered.add(n)
                    changed = True
        sim = Simulation(
            "recovery",
            entity,
            tuple(sorted(recovered - {entity})),
            (f"{entity} becomes healthy", "dependents are down only because of their dependency chain"),
            now,
            self._based_on(),
        )
        self._simulations.append(sim)
        return sim

    @property
    def simulations(self) -> tuple[Simulation, ...]:
        return tuple(self._simulations)


def calibrate(simulation: Simulation, observed_after: Mapping[str, ObservedState]) -> CalibrationResult:
    """Score a failure simulation against a later observation.

    Actual impact = entities observed unhealthy later, excluding the failed target (its
    failure is the premise). Predicted entities absent from the later snapshot are
    reported as ``unobserved_predicted`` and excluded from precision.
    """
    if simulation.scenario != "failure":
        raise TwinError("only failure simulations are calibrated")
    predicted = set(simulation.affected)
    actual = {n for n, o in observed_after.items() if not o.healthy and n != simulation.target}
    unobserved = predicted - set(observed_after)
    scored = predicted - unobserved
    tp = scored & actual
    precision = len(tp) / len(scored) if scored else None
    recall = len(tp) / len(actual) if actual else None
    return CalibrationResult(
        tuple(sorted(predicted)),
        tuple(sorted(actual)),
        tuple(sorted(tp)),
        tuple(sorted(unobserved)),
        precision,
        recall,
    )
