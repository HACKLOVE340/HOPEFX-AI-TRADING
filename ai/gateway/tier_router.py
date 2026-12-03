"""Pick the cheapest tier that has MEASURED it can do the task on this host.

Returns an explicit refusal (never an exception, never a silent fallback to a
lesser model). Unmeasured models are never chosen. Not wired into chat.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ai.gateway.hardware import HostReport, host_satisfies
from ai.gateway.tiers import ModelState, ModelTier, TierModel, TierRegistry


@dataclass(frozen=True)
class TaskBar:
    task: str
    min_score: float


@dataclass(frozen=True)
class RouteResult:
    chosen: TierModel | None
    reasons: tuple[str, ...] = ()
    skipped: tuple[tuple[str, str], ...] = ()  # (model_id, why it was skipped)

    @property
    def refused(self) -> bool:
        return self.chosen is None


def choose_tier(
    bar: TaskBar,
    registry: TierRegistry,
    host: HostReport,
    *,
    above: ModelTier | None = None,
) -> RouteResult:
    skipped: list[tuple[str, str]] = []
    eligible: list[TierModel] = []
    for m in registry.list():
        if above is not None and m.tier <= above:
            continue
        why: list[str] = []
        score = m.measured.get(bar.task)
        if score is None:
            why.append(f"unmeasured for task {bar.task!r}")
        elif not math.isfinite(score) or score < bar.min_score:
            why.append(f"measured {score} below bar {bar.min_score}")
        if not host_satisfies(m.hardware_need, host):
            n = m.hardware_need
            why.append(f"hardware not met: needs {n.kind} {n.min_vram_gb:g} GB vram, host lacks it")
        if m.state not in (ModelState.SERVABLE, ModelState.ACTIVE):
            why.append(f"not servable (state={m.state.value})")
        if why:
            skipped.append((m.id, "; ".join(why)))
        else:
            eligible.append(m)
    if not eligible:
        reasons = [f"no model clears bar {bar.min_score} for {bar.task!r} on this host"]
        unmeasured = [mid for mid, why in skipped if "unmeasured" in why]
        if unmeasured:
            reasons.append(f"unmeasured models never chosen: {', '.join(unmeasured)}")
        return RouteResult(None, tuple(reasons), tuple(skipped))
    best = min(eligible, key=lambda m: (int(m.tier), tuple(-v for v in m.version)))
    return RouteResult(best, (), tuple(skipped))


def escalate(
    current: TierModel,
    *,
    confidence: float,
    threshold: float,
    bar: TaskBar,
    registry: TierRegistry,
    host: HostReport,
) -> RouteResult:
    """Keep ``current`` if confident; otherwise the next eligible higher tier or a refusal."""
    if isinstance(confidence, (int, float)) and math.isfinite(confidence) and confidence >= threshold:
        return RouteResult(current, ("confidence sufficient",))
    return choose_tier(bar, registry, host, above=current.tier)
