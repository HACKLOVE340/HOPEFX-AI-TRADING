"""Typed facts, unification and a small fact base.

Deterministic and dependency-free. Explanation/reasoning utility only: it must
not be wired into order execution or risk decisions.

Terms are plain scalars (str, int, float, bool). A string starting with ``?``
is a variable (e.g. ``"?x"``). Facts stored in a :class:`FactBase` are ground.

Truth-maintenance limits: derived facts are *not* individually justified
against retraction. Retracting any base fact conservatively drops **all**
derived facts; re-run forward chaining to recompute what still holds. This
trades efficiency for guaranteed consistency (no stale conclusions).
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

Term = Any
Bindings = dict[str, Term]


def is_variable(term: Term) -> bool:
    return isinstance(term, str) and term.startswith("?") and len(term) > 1


@dataclass(frozen=True)
class Fact:
    """A predicate applied to a tuple of terms. May contain variables (pattern)."""

    predicate: str
    args: tuple[Term, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.predicate, str) or not self.predicate:
            raise ValueError("predicate must be a non-empty string")
        object.__setattr__(self, "args", tuple(self.args))

    def is_ground(self) -> bool:
        return not any(is_variable(a) for a in self.args)

    def __str__(self) -> str:
        return f"{self.predicate}({', '.join(map(str, self.args))})"


@dataclass(frozen=True)
class Derivation:
    """Why a derived fact holds: the rule id and the supporting ground facts."""

    rule_id: str
    supports: tuple[Fact, ...]


def walk(term: Term, bindings: Mapping[str, Term]) -> Term:
    """Follow variable bindings to their current value."""
    while is_variable(term) and term in bindings:
        term = bindings[term]
    return term


def _same_kind(a: Term, b: Term) -> bool:
    # bool is an int subclass: keep True distinct from 1.
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return True
    return type(a) is type(b)


def unify_terms(a: Term, b: Term, bindings: Bindings) -> Bindings | None:
    """Unify two terms; returns extended copy of bindings or None."""
    a, b = walk(a, bindings), walk(b, bindings)
    if is_variable(a) and is_variable(b) and a == b:
        return bindings
    if is_variable(a):
        return {**bindings, a: b}
    if is_variable(b):
        return {**bindings, b: a}
    if not _same_kind(a, b):
        return None
    return bindings if a == b else None


def unify(pattern: Fact, other: Fact, bindings: Mapping[str, Term] | None = None) -> Bindings | None:
    """Unify two facts (either may contain variables). None if they do not match."""
    if pattern.predicate != other.predicate or len(pattern.args) != len(other.args):
        return None
    current: Bindings = dict(bindings or {})
    for x, y in zip(pattern.args, other.args, strict=True):
        result = unify_terms(x, y, current)
        if result is None:
            return None
        current = result
    return current


def substitute(fact: Fact, bindings: Mapping[str, Term]) -> Fact:
    return Fact(fact.predicate, tuple(walk(a, bindings) for a in fact.args))


class FactBase:
    """Ground facts, split into asserted (base) and derived (with derivation)."""

    def __init__(self) -> None:
        self._base: dict[Fact, None] = {}
        self._derived: dict[Fact, Derivation] = {}

    # -- mutation ---------------------------------------------------------
    def assert_fact(self, fact: Fact, derivation: Derivation | None = None) -> bool:
        """Add a ground fact. Returns True if the fact base changed."""
        if not fact.is_ground():
            raise ValueError(f"cannot assert non-ground fact: {fact}")
        if derivation is None:
            self._derived.pop(fact, None)  # asserting promotes to base
            if fact in self._base:
                return False
            self._base[fact] = None
            return True
        if fact in self._base or fact in self._derived:
            return False
        self._derived[fact] = derivation
        return True

    def retract(self, fact: Fact) -> bool:
        """Retract a base fact; drops ALL derived facts (see module docstring)."""
        if fact not in self._base:
            return False
        del self._base[fact]
        self._derived.clear()
        return True

    def clear_derived(self) -> None:
        self._derived.clear()

    # -- access -----------------------------------------------------------
    def __contains__(self, fact: object) -> bool:
        return fact in self._base or fact in self._derived

    def __len__(self) -> int:
        return len(self._base) + len(self._derived)

    def __iter__(self) -> Iterator[Fact]:
        yield from self._base
        yield from self._derived

    def is_base(self, fact: Fact) -> bool:
        return fact in self._base

    def derivation(self, fact: Fact) -> Derivation | None:
        return self._derived.get(fact)

    def derived_facts(self) -> list[Fact]:
        return list(self._derived)

    def query(self, pattern: Fact, bindings: Mapping[str, Term] | None = None) -> list[Bindings]:
        """All binding sets under which ``pattern`` matches a stored fact."""
        out: list[Bindings] = []
        for fact in self:
            if fact.predicate != pattern.predicate:
                continue
            result = unify(pattern, fact, bindings)
            if result is not None:
                out.append(result)
        return out
