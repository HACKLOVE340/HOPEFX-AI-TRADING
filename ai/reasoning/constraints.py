"""Simple constraint checker over a dict assignment.

Fail-closed: a constraint whose variables are missing from the assignment, or
whose custom predicate raises, is reported as violated. Explanation utility
only; not for order execution or risk decisions.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

Assignment = Mapping[str, Any]


@dataclass(frozen=True)
class Constraint:
    name: str
    variables: tuple[str, ...]
    predicate: Callable[[Assignment], bool]

    def holds(self, assignment: Assignment) -> bool:
        if any(v not in assignment for v in self.variables):
            return False
        try:
            return bool(self.predicate(assignment))
        except Exception:
            return False


def all_different(name: str, variables: Sequence[str]) -> Constraint:
    vs = tuple(variables)

    def pred(a: Assignment) -> bool:
        vals = [a[v] for v in vs]
        return len(set(vals)) == len(vals)

    return Constraint(name, vs, pred)


def in_range(name: str, variable: str, low: float, high: float) -> Constraint:
    return Constraint(name, (variable,), lambda a: low <= a[variable] <= high)


def all_equal(name: str, variables: Sequence[str]) -> Constraint:
    vs = tuple(variables)
    return Constraint(name, vs, lambda a: len({a[v] for v in vs}) <= 1)


def equals_value(name: str, variable: str, value: Any) -> Constraint:
    return Constraint(name, (variable,), lambda a: a[variable] == value)


def custom(name: str, variables: Sequence[str], predicate: Callable[[Assignment], bool]) -> Constraint:
    return Constraint(name, tuple(variables), predicate)


def violated_constraints(assignment: Assignment, constraints: Sequence[Constraint]) -> list[str]:
    """Names of violated constraints, in the order given."""
    return [c.name for c in constraints if not c.holds(assignment)]
