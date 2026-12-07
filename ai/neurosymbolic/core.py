# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Rule-constrained decisions, soft-rule features and a learned logistic combiner."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from ai.reasoning import Fact, FactBase, ProofNode, Rule, prove

_MATRIX_NDIM = 2
_N_CLASSES = 2


@dataclass(frozen=True)
class HardRule:
    """A veto. If ``goal`` is provable from the facts and rules, the model output is rejected."""

    id: str
    goal: Fact
    description: str = ""


@dataclass(frozen=True)
class SoftRule:
    """A weighted logic feature: 1.0 when ``goal`` is provable, else 0.0. Its weight is learned."""

    id: str
    goal: Fact
    description: str = ""


@dataclass(frozen=True)
class FiredRule:
    rule_id: str
    kind: str  # "hard" | "soft"
    proof: ProofNode

    def render(self) -> str:
        return f"[{self.kind}] {self.rule_id}\n{self.proof.render(1)}"


@dataclass(frozen=True)
class ConstrainedDecision:
    accepted: bool
    probability: float
    threshold: float
    violated: tuple[str, ...]
    fired: tuple[FiredRule, ...]
    reason: str


def _fire(goal: Fact, fb: FactBase, rules: Sequence[Rule]) -> ProofNode | None:
    return prove(goal, fb, rules)


def constrained_decision(
    probability: float,
    facts: FactBase,
    rules: Sequence[Rule],
    hard_rules: Sequence[HardRule],
    *,
    threshold: float = 0.5,
    soft_rules: Sequence[SoftRule] = (),
) -> ConstrainedDecision:
    """Accept the model's positive output only if it clears ``threshold`` and no hard rule fires.

    A hard rule overrides any score, however confident. Every fired rule (hard or
    soft) is returned with its proof tree.
    """
    if isinstance(probability, bool) or not isinstance(probability, (int, float)) or not math.isfinite(probability):
        raise ValueError("probability must be a finite number")
    if not 0.0 <= probability <= 1.0:
        raise ValueError("probability must be in [0, 1]")
    if not 0.0 <= threshold <= 1.0:
        raise ValueError("threshold must be in [0, 1]")
    fired: list[FiredRule] = []
    violated: list[str] = []
    for hr in hard_rules:
        proof = _fire(hr.goal, facts, rules)
        if proof is not None:
            fired.append(FiredRule(hr.id, "hard", proof))
            violated.append(hr.id)
    for sr in soft_rules:
        proof = _fire(sr.goal, facts, rules)
        if proof is not None:
            fired.append(FiredRule(sr.id, "soft", proof))
    if violated:
        reason = f"rejected by hard rule(s): {', '.join(violated)}"
        accepted = False
    elif probability < threshold:
        reason = f"model probability {probability:.4f} below threshold {threshold:.4f}"
        accepted = False
    else:
        reason = "model probability clears threshold and no hard rule fired"
        accepted = True
    return ConstrainedDecision(accepted, float(probability), threshold, tuple(violated), tuple(fired), reason)


def rule_features(fact_bases: Sequence[FactBase], rules: Sequence[Rule], soft_rules: Sequence[SoftRule]) -> np.ndarray:
    """One row per example, one 0/1 column per soft rule (provable or not)."""
    out = np.zeros((len(fact_bases), len(soft_rules)), dtype=float)
    for i, fb in enumerate(fact_bases):
        for j, sr in enumerate(soft_rules):
            out[i, j] = 1.0 if prove(sr.goal, fb, rules) is not None else 0.0
    return out


@dataclass(frozen=True)
class Contribution:
    feature: str
    value: float
    weight: float

    @property
    def contribution(self) -> float:
        return self.value * self.weight


@dataclass
class LogisticCombiner:
    """L2-regularised logistic regression fitted by Newton/IRLS. Deterministic.

    Columns are typically ``[model_score, soft_rule_1, ...]``; the learned weight on
    each rule column is that rule's weight in the combined decision.
    """

    l2: float = 1e-6
    max_iter: int = 100
    tol: float = 1e-10
    feature_names: tuple[str, ...] = ()
    coef_: np.ndarray | None = field(default=None, repr=False)
    intercept_: float = 0.0
    converged_: bool = False

    def fit(self, X: np.ndarray, y: np.ndarray, feature_names: Sequence[str] | None = None) -> LogisticCombiner:
        X = np.asarray(X, dtype=float)
        y = np.asarray(y, dtype=float)
        if X.ndim != _MATRIX_NDIM or y.shape != (X.shape[0],):
            raise ValueError("X must be 2-D and y must have one label per row")
        if not np.all(np.isfinite(X)):
            raise ValueError("X must be finite")
        if not np.all((y == 0) | (y == 1)):
            raise ValueError("y must be 0/1")
        if len(np.unique(y)) < _N_CLASSES:
            raise ValueError("y must contain both classes")
        names = tuple(feature_names) if feature_names is not None else tuple(f"x{i}" for i in range(X.shape[1]))
        if len(names) != X.shape[1]:
            raise ValueError("feature_names length must match X columns")
        Z = np.hstack([np.ones((X.shape[0], 1)), X])
        w = np.zeros(Z.shape[1])
        reg = np.full(Z.shape[1], self.l2)
        reg[0] = 0.0
        self.converged_ = False
        for _ in range(self.max_iter):
            # clipped; exp(500) is finite
            p = 1.0 / (1.0 + np.exp(-np.clip(Z @ w, -500, 500)))  # healer: ignore
            grad = Z.T @ (p - y) + reg * w
            H = (Z * (p * (1 - p))[:, None]).T @ Z + np.diag(reg) + 1e-12 * np.eye(Z.shape[1])
            step = np.linalg.solve(H, grad)
            w -= step
            if float(np.max(np.abs(step))) < self.tol:
                self.converged_ = True
                break
        self.intercept_ = float(w[0])
        self.coef_ = w[1:].copy()
        self.feature_names = names
        return self

    def _check(self) -> np.ndarray:
        if self.coef_ is None:
            raise RuntimeError("combiner is not fitted")
        return self.coef_

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        coef = self._check()
        z = np.asarray(X, dtype=float) @ coef + self.intercept_
        # clipped; exp(500) is finite
        return 1.0 / (1.0 + np.exp(-np.clip(z, -500, 500)))  # healer: ignore

    @property
    def weights(self) -> dict[str, float]:
        coef = self._check()
        return {n: float(c) for n, c in zip(self.feature_names, coef, strict=True)}

    def contributions(self, x: Sequence[float]) -> list[Contribution]:
        coef = self._check()
        row = np.asarray(x, dtype=float)
        if row.shape != coef.shape:
            raise ValueError("x must have one value per feature")
        items = [Contribution(n, float(v), float(c)) for n, v, c in zip(self.feature_names, row, coef, strict=True)]
        return sorted(items, key=lambda c: abs(c.contribution), reverse=True)


@dataclass(frozen=True)
class Explanation:
    decision: ConstrainedDecision | None
    proofs: tuple[FiredRule, ...]
    top_contributions: tuple[Contribution, ...]
    intercept: float

    def render(self) -> str:
        lines: list[str] = []
        if self.decision is not None:
            lines.append(f"decision: {'ACCEPT' if self.decision.accepted else 'REJECT'} - {self.decision.reason}")
        lines.append("rules fired:" if self.proofs else "rules fired: none")
        lines.extend(fr.render() for fr in self.proofs)
        lines.append(f"intercept: {self.intercept:+.4f}")
        lines.extend(
            f"  {c.feature}: value={c.value:.4f} weight={c.weight:+.4f} contribution={c.contribution:+.4f}"
            for c in self.top_contributions
        )
        return "\n".join(lines)


def explain(
    combiner: LogisticCombiner,
    x: Sequence[float],
    *,
    decision: ConstrainedDecision | None = None,
    facts: FactBase | None = None,
    rules: Sequence[Rule] = (),
    soft_rules: Sequence[SoftRule] = (),
    top_k: int = 3,
) -> Explanation:
    """Proof trees (from ``decision`` and/or proving ``soft_rules``) plus the top-k feature contributions."""
    proofs: dict[str, FiredRule] = {}
    if decision is not None:
        proofs.update({fr.rule_id: fr for fr in decision.fired})
    if facts is not None:
        for sr in soft_rules:
            if sr.id in proofs:
                continue
            proof = prove(sr.goal, facts, rules)
            if proof is not None:
                proofs[sr.id] = FiredRule(sr.id, "soft", proof)
    contribs = combiner.contributions(x)[: max(0, top_k)]
    return Explanation(decision, tuple(proofs.values()), tuple(contribs), combiner.intercept_)
