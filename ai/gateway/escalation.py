# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Small-to-big escalation: answer from the smallest eligible tier, climb only on a failed check.

``cascade`` starts at the cheapest tier ``tier_router.choose_tier`` allows on
this host. A tier's answer is accepted only if BOTH hold:

* self-consistency: across ``k`` samples from an injected sampler, the modal
  (whitespace/case-normalised) answer's share is at least
  ``agreement_threshold``; and
* an injected verifier accepts that answer.

Otherwise ``tier_router.escalate`` picks the next eligible higher tier. Every
step, with its reason, is recorded. The cascade REFUSES -- it never returns a
rejected answer or silently falls back to a weaker model -- when nothing higher
is eligible, ``max_escalations`` is spent, or the next tier would exceed the
budget (checked before sampling). Off unless ``TIER_ESCALATION_ENABLED`` is
exactly ``"true"``. The sampler and verifier are caller functions: this module
runs no model, opens no connection and is not wired into chat or trading.

``plan_speculative`` is a DESIGN object only: a draft + verifier pair is planned
only when both share a tokenizer fingerprint (name and vocab hash); nothing
executes and the plan has no execute method.
"""

from __future__ import annotations

import enum
import math
import os
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ai.gateway.hardware import HostReport
from ai.gateway.tier_router import TaskBar, choose_tier, escalate
from ai.gateway.tiers import ModelTier, TierModel, TierRegistry

ENV_FLAG = "TIER_ESCALATION_ENABLED"
_MIN_K = 2

#: Relative cost of ONE sample at each tier; a step costs ``k`` samples.
DEFAULT_TIER_COST: Mapping[ModelTier, float] = {
    ModelTier.S: 1.0,
    ModelTier.M: 2.0,
    ModelTier.L: 4.0,
    ModelTier.XL: 8.0,
}

Sampler = Callable[[TierModel, int], Sequence[Any]]
Verifier = Callable[[TierModel, Any], bool]


class EscalationStatus(enum.Enum):
    ANSWERED = "answered"
    REFUSED = "refused"
    DISABLED = "disabled"


@dataclass(frozen=True)
class EscalationConfig:
    k: int
    agreement_threshold: float
    max_escalations: int
    budget: float
    tier_cost: Mapping[ModelTier, float] = field(default_factory=lambda: dict(DEFAULT_TIER_COST))

    def __post_init__(self) -> None:
        if not isinstance(self.k, int) or isinstance(self.k, bool) or self.k < _MIN_K:
            raise ValueError("k must be an integer >= 2 (one sample cannot show consistency)")
        t = self.agreement_threshold
        if not isinstance(t, (int, float)) or not math.isfinite(t) or not 0 < t <= 1:
            raise ValueError("agreement_threshold must be a finite number in (0, 1]")
        if (
            not isinstance(self.max_escalations, int)
            or isinstance(self.max_escalations, bool)
            or self.max_escalations < 0
        ):
            raise ValueError("max_escalations must be an integer >= 0")
        if not isinstance(self.budget, (int, float)) or not math.isfinite(self.budget) or self.budget <= 0:
            raise ValueError("budget must be a finite positive number")

    def step_cost(self, tier: ModelTier) -> float:
        return float(self.tier_cost.get(tier, DEFAULT_TIER_COST[tier])) * self.k


@dataclass(frozen=True)
class EscalationStep:
    model_id: str
    tier: ModelTier
    consistency: float
    verified: bool | None  # None: verifier not reached
    passed: bool
    reason: str
    cost: float


@dataclass(frozen=True)
class EscalationResult:
    status: EscalationStatus
    answer: Any = None
    model_id: str | None = None
    steps: tuple[EscalationStep, ...] = ()
    reasons: tuple[str, ...] = ()
    spent: float = 0.0

    @property
    def escalations(self) -> int:
        return max(len(self.steps) - 1, 0)


def _norm(x: Any) -> str:
    return " ".join(str(x).split()).casefold()


def consistency(samples: Sequence[Any]) -> tuple[float, str]:
    """(share of samples equal to the modal normalised answer, that answer). Ties break alphabetically."""
    if not samples:
        return 0.0, ""
    counts = Counter(_norm(s) for s in samples)
    best = min(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return best[1] / len(samples), best[0]


def cascade(
    bar: TaskBar,
    registry: TierRegistry,
    host: HostReport,
    sampler: Sampler,
    verifier: Verifier,
    config: EscalationConfig,
    *,
    env: Mapping[str, str] | None = None,
) -> EscalationResult:
    environ = os.environ if env is None else env
    if environ.get(ENV_FLAG) != "true":
        return EscalationResult(EscalationStatus.DISABLED, reasons=(f"{ENV_FLAG} is not exactly 'true'",))

    route = choose_tier(bar, registry, host)
    if route.chosen is None:
        return EscalationResult(EscalationStatus.REFUSED, reasons=route.reasons)

    current = route.chosen
    steps: list[EscalationStep] = []
    spent = 0.0
    while True:
        cost = config.step_cost(current.tier)
        if spent + cost > config.budget:
            return EscalationResult(
                EscalationStatus.REFUSED,
                None,
                None,
                tuple(steps),
                (f"budget {config.budget:g} would be exceeded by {current.id} (cost {cost:g}, spent {spent:g})",),
                spent,
            )
        spent += cost
        score, verified, answer, why = 0.0, None, None, ""
        try:
            samples = list(sampler(current, config.k))
        except Exception as exc:
            samples, why = [], f"sampler error: {type(exc).__name__}"
        if not why and len(samples) != config.k:
            why = f"sampler returned {len(samples)} samples, expected {config.k}"
        if not why:
            score, modal = consistency(samples)
            answer = next(s for s in samples if _norm(s) == modal)
            if score < config.agreement_threshold:
                why = f"consistency {score:.2f} below threshold {config.agreement_threshold:g}"
            else:
                try:
                    verified = bool(verifier(current, answer))
                except Exception as exc:
                    verified, why = False, f"verifier error: {type(exc).__name__}"
                else:
                    if not verified:
                        why = "verifier rejected the answer"
        passed = not why
        steps.append(EscalationStep(current.id, current.tier, score, verified, passed, why or "accepted", cost))
        if passed:
            return EscalationResult(EscalationStatus.ANSWERED, answer, current.id, tuple(steps), (), spent)

        if len(steps) - 1 >= config.max_escalations:
            return EscalationResult(
                EscalationStatus.REFUSED,
                None,
                None,
                tuple(steps),
                (f"max_escalations {config.max_escalations} reached; last tier {current.id} failed: {why}",),
                spent,
            )
        nxt = escalate(
            current,
            confidence=score if score < config.agreement_threshold else 0.0,
            threshold=config.agreement_threshold,
            bar=bar,
            registry=registry,
            host=host,
        )
        if nxt.chosen is None or nxt.chosen.tier <= current.tier:
            return EscalationResult(
                EscalationStatus.REFUSED,
                None,
                None,
                tuple(steps),
                (f"no higher eligible tier than {current.id} ({current.tier.name}) on this host", *nxt.reasons),
                spent,
            )
        current = nxt.chosen


# ---- speculative decoding: design object only --------------------------------


@dataclass(frozen=True)
class TokenizerFingerprint:
    model_id: str
    tokenizer: str
    vocab_sha256: str


@dataclass(frozen=True)
class SpeculativeDecodingPlan:
    """A PLAN. It has no execute/run method; ``executed`` is always False."""

    draft_model_id: str
    verifier_model_id: str
    draft_tokens: int
    tokenizer: str
    vocab_sha256: str
    executed: bool = False


@dataclass(frozen=True)
class SpeculativeResult:
    plan: SpeculativeDecodingPlan | None
    reasons: tuple[str, ...] = ()

    @property
    def refused(self) -> bool:
        return self.plan is None


def plan_speculative(
    draft: TierModel,
    verifier: TierModel,
    tokenizers: Mapping[str, TokenizerFingerprint],
    *,
    draft_tokens: int = 4,
) -> SpeculativeResult:
    why: list[str] = []
    if verifier.tier <= draft.tier:
        why.append(f"verifier tier {verifier.tier.name} must be above draft tier {draft.tier.name}")
    if not isinstance(draft_tokens, int) or isinstance(draft_tokens, bool) or draft_tokens < 1:
        why.append("draft_tokens must be an integer >= 1")
    fd, fv = tokenizers.get(draft.id), tokenizers.get(verifier.id)
    if fd is None or fv is None:
        missing = [m for m, f in ((draft.id, fd), (verifier.id, fv)) if f is None]
        why.append(f"no tokenizer fingerprint for: {', '.join(missing)}")
    else:
        if not fd.vocab_sha256 or not fv.vocab_sha256:
            why.append("an empty vocab hash cannot establish a shared tokenizer")
        elif fd.vocab_sha256 != fv.vocab_sha256:
            why.append("vocab hash differs between draft and verifier: tokenizers are not shared")
        if fd.tokenizer != fv.tokenizer:
            why.append(f"tokenizer name differs ({fd.tokenizer!r} vs {fv.tokenizer!r})")
    if why:
        return SpeculativeResult(None, tuple(why))
    assert fd is not None
    return SpeculativeResult(
        SpeculativeDecodingPlan(draft.id, verifier.id, draft_tokens, fd.tokenizer, fd.vocab_sha256)
    )
