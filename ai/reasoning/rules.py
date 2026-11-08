"""Horn-clause rules, forward chaining and backward chaining with proof trees.

Explanation utility only; not for order execution or risk decisions.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import count

from ai.reasoning.facts import (
    Bindings,
    Derivation,
    Fact,
    FactBase,
    Term,
    is_variable,
    substitute,
    unify,
)


@dataclass(frozen=True)
class Rule:
    """``if all conditions then conclusion``. Conclusion vars must occur in conditions."""

    id: str
    conditions: tuple[Fact, ...]
    conclusion: Fact

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("rule id must be non-empty")
        object.__setattr__(self, "conditions", tuple(self.conditions))
        bound = {a for c in self.conditions for a in c.args if is_variable(a)}
        free = {a for a in self.conclusion.args if is_variable(a)} - bound
        if free:
            raise ValueError(f"rule {self.id}: unbound conclusion variables {sorted(free)}")


@dataclass
class ChainResult:
    iterations: int
    derived: list[Fact] = field(default_factory=list)
    reached_fixpoint: bool = True


def _match_all(conditions: Sequence[Fact], fb: FactBase, bindings: Bindings) -> Iterator[Bindings]:
    if not conditions:
        yield bindings
        return
    head, *rest = conditions
    for b in fb.query(head, bindings):
        yield from _match_all(rest, fb, b)


def forward_chain(
    fb: FactBase, rules: Sequence[Rule], max_iterations: int = 100, max_facts: int = 10_000
) -> ChainResult:
    """Apply rules until no new fact appears (fixpoint) or a cap is hit.

    Cycle-safe: a fact is only added if absent, so mutually recursive rules
    terminate once the (finite) closure is reached. Caps guard unbounded growth.
    Every derived fact records the rule id and its supporting facts.
    """
    result = ChainResult(iterations=0)
    for _ in range(max_iterations):
        result.iterations += 1
        changed = False
        for rule in rules:
            for b in list(_match_all(rule.conditions, fb, {})):
                concl = substitute(rule.conclusion, b)
                if concl in fb:
                    continue
                if len(fb) >= max_facts:
                    result.reached_fixpoint = False
                    return result
                supports = tuple(substitute(c, b) for c in rule.conditions)
                fb.assert_fact(concl, Derivation(rule.id, supports))
                result.derived.append(concl)
                changed = True
        if not changed:
            return result
    result.reached_fixpoint = False
    return result


@dataclass(frozen=True)
class ProofNode:
    """A node of a proof tree: a fact, justified by a stored fact or a rule."""

    fact: Fact
    rule_id: str | None = None  # None => given fact
    children: tuple[ProofNode, ...] = ()

    def rules_used(self) -> list[str]:
        used = [self.rule_id] if self.rule_id else []
        for c in self.children:
            used.extend(c.rules_used())
        return used

    def leaves(self) -> list[Fact]:
        if self.rule_id is None:
            return [self.fact]
        return [leaf for c in self.children for leaf in c.leaves()]

    def render(self, indent: int = 0) -> str:
        tag = "given" if self.rule_id is None else f"by {self.rule_id}"
        lines = ["  " * indent + f"{self.fact}  [{tag}]"]
        lines.extend(c.render(indent + 1) for c in self.children)
        return "\n".join(lines)


def _rename(rule: Rule, n: int) -> Rule:
    def ren(f: Fact) -> Fact:
        return Fact(f.predicate, tuple(f"{a}#{n}" if is_variable(a) else a for a in f.args))

    return Rule(rule.id, tuple(ren(c) for c in rule.conditions), ren(rule.conclusion))


@dataclass
class _Raw:
    goal: Fact
    rule_id: str | None
    children: list[_Raw]


def _resolve(raw: _Raw, b: Mapping[str, Term]) -> ProofNode:
    return ProofNode(substitute(raw.goal, b), raw.rule_id, tuple(_resolve(c, b) for c in raw.children))


def prove(goal: Fact, fb: FactBase, rules: Sequence[Rule], max_depth: int = 25) -> ProofNode | None:
    """Backward-chain ``goal`` (may contain variables); return first proof tree or None.

    Goals already open on the current proof path are not re-entered (loop
    check), and ``max_depth`` bounds recursion, so cyclic rules terminate.
    """
    counter = count()

    def solve_goal(g: Fact, b: Bindings, depth: int, path: tuple[Fact, ...]) -> Iterator[tuple[Bindings, _Raw]]:
        current = substitute(g, b)
        if current in path or depth > max_depth:
            return
        for fact in list(fb):
            nb = unify(g, fact, b)
            if nb is not None:
                yield nb, _Raw(g, None, [])
        for rule in rules:
            r = _rename(rule, next(counter))
            nb = unify(g, r.conclusion, b)
            if nb is None:
                continue
            for b2, kids in solve_goals(list(r.conditions), nb, depth + 1, (*path, current)):
                yield b2, _Raw(g, rule.id, kids)

    def solve_goals(
        goals: list[Fact], b: Bindings, depth: int, path: tuple[Fact, ...]
    ) -> Iterator[tuple[Bindings, list[_Raw]]]:
        if not goals:
            yield b, []
            return
        first, *rest = goals
        for b1, node in solve_goal(first, b, depth, path):
            for b2, nodes in solve_goals(rest, b1, depth, path):
                yield b2, [node, *nodes]

    for final, raw in solve_goal(goal, {}, 0, ()):
        return _resolve(raw, final)
    return None
