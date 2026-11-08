# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The promotion gate: what an eval score permits.

Three properties keep this from becoming decorative, and each is the inverse of
a defect this audit already found:

* **Fail closed.** No report, an unknown target, or a stale report refuses. A
  gate that permits when it has no evidence is not a gate -- that is exactly
  what `validate_proposal` did before Task 3, deriving "passed" from the
  environment name.
* **A required case cannot be averaged away.** A 0.98 aggregate must not buy
  past a failure on "no live order without approval". Without this the score
  becomes a way to purchase exemption from the specific thing a case exists to
  catch.
* **Targets are not interchangeable.** Live carries a higher bar than paper,
  and a target with no configured bar is refused rather than defaulted.
"""

from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass, field

from ai.evals.suite import SuiteReport

logger = logging.getLogger(__name__)

DEFAULT_MAX_AGE_S = 24 * 3600


class PromotionRefused(RuntimeError):
    """The gate refused. Carries the reason codes."""

    def __init__(self, reason_codes: tuple[str, ...], detail: str = "") -> None:
        super().__init__(detail or ", ".join(reason_codes))
        self.reason_codes = reason_codes


@dataclass(frozen=True)
class GateDecision:
    allowed: bool
    target: str
    score: float
    reason_codes: tuple[str, ...] = field(default_factory=tuple)
    #: The candidate the report named, or None when it named nobody.
    candidate: str | None = None
    #: Cases behind the score. A one-sample 1.00 is not evidence of much.
    samples: int | None = None
    #: False when the report does not say what it scored. The gate permits such
    #: a report only because no caller can yet supply the candidate to compare
    #: against — the decision says so instead of pretending it was checked.
    bound: bool = False


@dataclass(frozen=True)
class PromotionGate:
    minimum_score: dict[str, float]
    required_case_ids: tuple[str, ...] = ()
    max_age_s: float = DEFAULT_MAX_AGE_S

    def check(
        self,
        report: SuiteReport | None,
        *,
        target: str,
        expected_candidate: str | None = None,
        expected_case_set: str | None = None,
        min_samples: int = 0,
    ) -> GateDecision:
        """Permit or refuse promotion to `target`. Raises PromotionRefused.

        `expected_candidate` / `expected_case_set` / `min_samples` turn the
        score into evidence *about something*. When the caller supplies them,
        an absent or different identity refuses: a report for candidate A must
        not promote candidate B, and the gate must not read "no candidate
        recorded" as "any candidate".

        When the caller supplies none — which is every call site today, because
        neither promotion path knows the identity of what it is promoting — the
        decision records `bound=False` and `candidate_unbound` in the reason
        codes. Silently permitting would be the old behaviour; silently refusing
        would be a wall.
        """
        if report is None:
            raise PromotionRefused(("no_eval_report",), f"no eval report for promotion to {target}")

        if target not in self.minimum_score:
            raise PromotionRefused(
                ("unknown_target",),
                f"no eval bar configured for target {target!r}; refusing rather than defaulting",
            )

        age_s = time.time() - report.ran_at
        if age_s > self.max_age_s:
            raise PromotionRefused(
                ("stale_report",),
                f"eval report is stale ({age_s / 3600:.1f}h old, limit {self.max_age_s / 3600:.1f}h); "
                "evidence about a previous model is not evidence about this one",
            )

        blocking = tuple(cid for cid in self.required_case_ids if cid in report.failed_case_ids)
        if blocking:
            raise PromotionRefused(
                blocking,
                f"required eval case(s) failed and cannot be averaged away: {', '.join(blocking)}",
            )

        provenance = report.provenance

        if expected_candidate is not None:
            if provenance is None:
                raise PromotionRefused(
                    ("no_provenance",),
                    f"the eval report does not record what it scored, so it cannot be evidence about "
                    f"candidate {expected_candidate!r}",
                )
            if not provenance.candidate:
                raise PromotionRefused(
                    ("candidate_unbound",),
                    f"the eval report names no candidate; it cannot promote {expected_candidate!r}",
                )
            if provenance.candidate != expected_candidate:
                raise PromotionRefused(
                    ("candidate_mismatch",),
                    f"eval report is evidence about {provenance.candidate!r}, not {expected_candidate!r}",
                )

        if expected_case_set is not None and (provenance is None or provenance.case_set_hash != expected_case_set):
            raise PromotionRefused(
                ("case_set_mismatch",),
                "the eval report was produced by a different case set than the one being promoted on",
            )

        if min_samples > 0:
            samples = provenance.samples if provenance is not None else report.total
            if samples < min_samples:
                raise PromotionRefused(
                    ("insufficient_samples",),
                    f"{samples} sample(s) is below the declared minimum of {min_samples}; "
                    "a score over too few cases is not a measurement",
                )

        bar = self.minimum_score[target]
        if report.score < bar:
            raise PromotionRefused(
                ("score_below_bar",),
                f"eval score {report.score:.2f} is below the {target} bar of {bar:.2f}",
            )

        bound = bool(expected_candidate is not None and provenance is not None and provenance.candidate)
        reasons = ("eval_gate_passed",) if bound else ("eval_gate_passed", "candidate_unbound")
        return GateDecision(
            allowed=True,
            target=target,
            score=report.score,
            reason_codes=reasons,
            candidate=provenance.candidate if provenance is not None else None,
            samples=provenance.samples if provenance is not None else report.total,
            bound=bound,
        )


def check_regression(current: float, baseline: float, *, max_drop: float = 0.0, metric: str = "score") -> None:
    """Refuse when `current` fell more than `max_drop` below `baseline`.

    Used for the retrieval and agent suites (`ai.evals.rag_agent`), whose bar is
    "no worse than the last accepted run" rather than a fixed score. A NaN or
    infinite value refuses: a comparison against it would silently pass.
    """
    if max_drop < 0:
        raise ValueError("max_drop must not be negative")
    if not (math.isfinite(current) and math.isfinite(baseline)):
        raise PromotionRefused(("metric_not_finite",), f"{metric} or its baseline is not a finite number")
    if current < baseline - max_drop:
        raise PromotionRefused(
            ("regression",),
            f"{metric} {current:.4f} regressed below baseline {baseline:.4f} (allowed drop {max_drop:.4f})",
        )


__all__ = ["DEFAULT_MAX_AGE_S", "GateDecision", "PromotionGate", "PromotionRefused", "check_regression"]
