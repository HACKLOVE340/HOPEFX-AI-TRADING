# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The AI Core council: departments reading the platform, and one synthesis.

The AI Core presence screen shows one voice. The council is the other half of
the picture: each Trading Core department reads its own part of the platform
through its read-only tool-bus action, and the synthesis stage merges the
readings into one recommendation that keeps every disagreement visible.

## Only real readings

Every finding comes from a bus action that really ran. Nothing here invents a
department's opinion:

* an action that reports `available: False` is an `unknown` finding, with the
  reason it gave. It is never `clear`. A department that could not measure
  is a gap, not a vote.
* an action that reports a reading but has no rule below yet is `no_rule`,
  labelled "measured, no council rule yet". It is neither a vote nor a gap. It is
  listed as its own line, and it does not lower the confidence. Choosing a
  threshold is a decision for the owner, so it is not made silently here.
* an action that raises is `unknown` with the error class only.

## Read-only, and fast

Only `read_only` actions are listed. The two that walk the whole tree
(`walk_code`, `check_broken_imports`) take 8-11 seconds and are left to a
background refresh; a request must not wait on them.

## Sources, honestly

`scan_secrets` counts candidate matches across the repository, including test
fixtures. Its finding is `concern` only as a candidate count, with the caveat in
the summary, and it is never presented as a confirmed leak. The count is split
into matches outside fixtures and matches inside them, so an operator knows
where to triage first.

Reference: the agent-discussion layout follows the reasoning-web pattern of
APEX-UI (MIT, pin a8732fad1078a809cadfa810cb0d89cf4445dbed) — a central node,
agents on a ring, consulted agents lit. The layout is re-implemented here; no
code is copied. See `frontend/src/components/ai/CouncilPanel.tsx`.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from typing import Any

from ai.agent.synthesis import NO_RULE, Finding, Recommendation, synthesise

logger = logging.getLogger(__name__)

#: (department, action) pairs the council reads. All are read-only and fast.
COUNCIL_ACTIONS: tuple[tuple[str, str], ...] = (
    ("risk_compliance", "check_drawdown"),
    ("markets_execution", "query_broker_status"),
    ("research_intelligence", "score_regime"),
    ("data_ops", "feed_health"),
    ("system_ops", "service_health"),
    ("system_ops", "host_resources"),
    ("system_ops", "recent_failures"),
    ("memory_ops", "memory_health"),
    ("platform_engineering", "scan_secrets"),
)

SUBJECT = "the platform's current state"


@dataclass(frozen=True)
class Reading:
    department: str
    action: str
    stance: str
    severity: str
    summary: str

    def as_finding(self) -> Finding:
        return Finding(
            department=self.department,
            stance=self.stance,
            severity=self.severity,
            summary=self.summary,
        )


def _reason(value: dict[str, Any]) -> str:
    raw = value.get("reason")
    return str(raw)[:160] if raw else "no reason given"


def interpret(department: str, action: str, value: Any) -> Reading:
    """Turn one action's value into a reading. Pure, so it can be tested directly."""
    if not isinstance(value, dict) or value.get("available") is not True:
        reason = _reason(value) if isinstance(value, dict) else "unexpected response"
        return Reading(department, action, "unknown", "info", f"not measured: {reason}")

    if action == "scan_secrets":
        count = value.get("finding_count")
        if isinstance(count, int) and count > 0:
            outside = value.get("outside_fixtures")
            top = value.get("top_files")
            if isinstance(outside, int) and 0 <= outside <= count and isinstance(top, list) and top:
                first = top[0] if isinstance(top[0], dict) else {}
                group = first.get("count")
                where = (
                    f" The largest group is {first.get('file')} ({group} matches)."
                    if isinstance(group, int) and first.get("file")
                    else ""
                )
                summary = (
                    f"{count} candidate secret matches, not confirmed. {outside} are outside test fixtures "
                    f"(by path).{where} Triage the largest group first."
                )
            else:
                summary = f"{count} candidate secret matches, not confirmed; fixtures are included, so triage first"
            return Reading(department, action, "concern", "warning", summary)
        return Reading(department, action, "clear", "info", "no candidate secret matches")

    return Reading(department, action, NO_RULE, "info", "measured, no council rule yet")


def read_council(bus: Any, *, operator: str = "council") -> list[Reading]:
    """Run every council action on `bus` and interpret what came back."""
    readings: list[Reading] = []
    for department, action in COUNCIL_ACTIONS:
        name = f"{department}.{action}"
        try:
            result = bus.invoke(name, operator=operator, allowed_actions={name})
            value = getattr(result, "value", None)
            readings.append(interpret(department, action, value))
        except Exception as exc:  # one action failing must not silence the rest
            logger.warning("council: %s raised %s", name, type(exc).__name__)
            readings.append(
                Reading(department, action, "unknown", "info", f"not measured: action raised {type(exc).__name__}")
            )
    return readings


def build_council(bus: Any, *, operator: str = "council") -> dict[str, Any]:
    """The council's view: every reading, and the one synthesis over them."""
    readings = read_council(bus, operator=operator)
    recommendation: Recommendation | None = None
    if readings:
        recommendation = synthesise(subject=SUBJECT, findings=[r.as_finding() for r in readings])
    counts = {
        stance: sum(1 for r in readings if r.stance == stance) for stance in ("concern", "clear", "unknown", NO_RULE)
    }
    return {
        "subject": SUBJECT,
        "readings": [asdict(r) for r in readings],
        "counts": counts,
        "synthesis": _as_dict(recommendation),
    }


def _as_dict(rec: Recommendation | None) -> dict[str, Any] | None:
    if rec is None:
        return None
    return {
        "headline": rec.headline,
        "severity": rec.severity,
        "confidence": rec.confidence,
        "disagreements": list(rec.disagreements),
        "unresolved": list(rec.unresolved),
        "unmapped": list(rec.unmapped),
        "contributing": list(rec.contributing),
    }
