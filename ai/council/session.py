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
* an action that reports a reading is interpreted by the rule registered for it
  in `_RULES`. All nine council actions have one, so a reading becomes a stance
  rather than being counted and ignored.
* an action whose reading has no rule yet is `no_rule`, labelled "measured, no
  council rule yet". It is neither a vote nor a gap: listed as its own line, and
  it does not lower the confidence. `tests/unit/test_council_rules.py` fails if a
  council action loses its rule.

## Ceilings are defaults, and every summary names the one it used

A host-metric rule needs a ceiling, and a ceiling is an owner decision. The
numbers live in `Ceilings` as named defaults, overridable per deployment
(`COUNCIL_CPU_CEILING_PCT`, `COUNCIL_MEMORY_CEILING_PCT`,
`COUNCIL_DISK_CEILING_PCT`), and the summary states the number it compared
against — "cpu 91.0% against a 90% ceiling". An operator can disagree with a
stated ceiling. They cannot disagree with "high load".

Leaving the six departments at `no_rule` was not the neutral option: it meant the
synthesis was computed over three readings out of nine, so the panel said
"11% agreement" about a council that had mostly not spoken.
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
import math
import os
from collections.abc import Callable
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


# ── Thresholds ────────────────────────────────────────────────────────────────
#
# Six departments were reporting `measured, no council rule yet` on every page
# load: the readings were real, and nothing turned them into a stance. A rule
# needs a ceiling, and a ceiling is an owner decision — so the numbers below are
# named defaults, overridable per deployment, and every summary states the
# ceiling it used. An operator reading "cpu 91% against a 90% ceiling" can
# disagree with the ceiling; an operator reading "high load" cannot.
#
# The alternative was worse. `no_rule` is not neutral for ever: it means six of
# nine departments never vote, so the synthesis was computed over three.


#: Percentages are compared on this scale; named so the comparison is not a 100.
_PERCENT_SCALE = 100.0


@dataclass(frozen=True)
class Ceilings:
    """Where a host metric stops being fine. Defaults, not measurements."""

    cpu_pct: float = 90.0
    memory_pct: float = 90.0
    disk_pct: float = 85.0


def _ceiling(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError:
        logger.warning("council: %s=%r is not a number; using %.0f", name, raw, default)
        return default
    if not 0 < value <= _PERCENT_SCALE:
        logger.warning("council: %s=%r is outside 0-100; using %.0f", name, raw, default)
        return default
    return value


def ceilings() -> Ceilings:
    """Current ceilings, read at call time so a deployment can change them."""
    return Ceilings(
        cpu_pct=_ceiling("COUNCIL_CPU_CEILING_PCT", 90.0),
        memory_pct=_ceiling("COUNCIL_MEMORY_CEILING_PCT", 90.0),
        disk_pct=_ceiling("COUNCIL_DISK_CEILING_PCT", 85.0),
    )


def _no_rule_note(action: str) -> Reading:
    """A measured action with no rule. Named, so the gap is visible."""
    return Reading("", action, NO_RULE, "info", "measured, no council rule yet")


def _pct(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if math.isnan(number) or math.isinf(number):  # not a reading, whatever the field says
        return None
    return number


def _rule_drawdown(department: str, action: str, value: dict[str, Any]) -> Reading:
    passed = value.get("passed")
    if not isinstance(passed, bool):
        return Reading(department, action, "unknown", "info", "not measured: the risk manager returned no pass/fail")
    reason = str(value.get("reason") or "").strip()
    if passed:
        return Reading(department, action, "clear", "info", "drawdown is inside the configured limit")
    return Reading(
        department,
        action,
        "concern",
        "warning",
        f"the risk manager refuses on drawdown: {reason or 'it gave no reason'}",
    )


def _rule_broker(department: str, action: str, value: dict[str, Any]) -> Reading:
    connected = value.get("connected")
    if not isinstance(connected, bool):
        return Reading(department, action, "unknown", "info", "not measured: the broker returned no connection state")
    broker = str(value.get("broker") or "the broker")
    mode = str(value.get("mode") or "unknown")
    if connected:
        return Reading(department, action, "clear", "info", f"{broker} is connected ({mode} mode)")
    return Reading(
        department,
        action,
        "concern",
        "warning",
        f"{broker} is not connected ({mode} mode) — no order can reach a venue until it is",
    )


def _rule_regime(department: str, action: str, value: dict[str, Any]) -> Reading:
    regime = value.get("regime")
    if not isinstance(regime, dict):
        return Reading(department, action, "unknown", "info", "not measured: the router returned no regime object")
    name = str(regime.get("regime") or regime.get("name") or "").strip()
    symbol = str(value.get("symbol") or "the symbol")
    if not name:
        return Reading(department, action, "unknown", "info", "not measured: the regime object carries no name")
    confidence = _pct(regime.get("confidence"))
    duration = regime.get("duration")
    detail = []
    if confidence is not None:
        detail.append(f"confidence {confidence:.0%}")
    if isinstance(duration, int) and duration >= 0:
        detail.append(f"{duration} bars in it")
    suffix = f" ({', '.join(detail)})" if detail else ""
    if name.upper() == "UNKNOWN":
        # The detector answering UNKNOWN is a measurement, and a load-bearing
        # one: the router scales every position by 0.5 on it.
        return Reading(
            department,
            action,
            "concern",
            "warning",
            f"{symbol} is UNKNOWN{suffix} — position size stays on the detector's fallback scale",
        )
    return Reading(department, action, "clear", "info", f"{symbol} is {name}{suffix}")


def _rule_feed(department: str, action: str, value: dict[str, Any]) -> Reading:
    sources = value.get("sources")
    if not isinstance(sources, dict) or not sources:
        # Not "all sources are fine": the engine holds state only for sources
        # that have delivered a tick, so an empty map means nothing was checked.
        return Reading(
            department,
            action,
            "unknown",
            "info",
            "not measured: the quality engine has validated no ticks, so no source has a reading",
        )
    dead = sorted(name for name, state in sources.items() if not bool((state or {}).get("is_alive", True)))
    if dead:
        return Reading(
            department,
            action,
            "concern",
            "warning",
            f"{len(dead)} of {len(sources)} sources are stale: {', '.join(dead)}",
        )
    return Reading(department, action, "clear", "info", f"{len(sources)} sources measured; none stale")


def _rule_service_health(department: str, action: str, value: dict[str, Any]) -> Reading:
    engine = value.get("neural_engine")
    if not isinstance(engine, dict) or not engine.get("status"):
        return Reading(department, action, "unknown", "info", "not measured: the model layer returned no status")
    status = str(engine.get("status")).lower()
    reasons = [str(r) for r in (engine.get("reasons") or []) if r]
    tail = f": {'; '.join(reasons)}" if reasons else ""
    if status == "ready":
        return Reading(department, action, "clear", "info", f"the model layer is ready{tail}")
    if status in {"degraded", "offline"}:
        return Reading(
            department,
            action,
            "concern",
            "warning" if status == "degraded" else "critical",
            f"the model layer is {status}{tail}",
        )
    return Reading(department, action, "unknown", "info", f"not measured: unrecognised model-layer status {status!r}")


def _rule_host(department: str, action: str, value: dict[str, Any]) -> Reading:
    readings = value.get("readings")
    if not isinstance(readings, dict):
        return Reading(department, action, "unknown", "info", "not measured: host telemetry returned no readings")
    limits = ceilings()
    ceiling_for = {"cpu": limits.cpu_pct, "memory": limits.memory_pct, "disk": limits.disk_pct}
    fine: list[str] = []
    over: list[str] = []
    for name, ceiling in ceiling_for.items():
        reading = readings.get(name)
        if not isinstance(reading, dict) or not reading.get("measured"):
            continue
        number = _pct(reading.get("value"))
        if number is None:
            continue
        line = f"{name} {number:.1f}% against a {ceiling:.0f}% ceiling"
        (over if number >= ceiling else fine).append(line)
    if over:
        return Reading(department, action, "concern", "warning", "above ceiling: " + "; ".join(over))
    if not fine:
        unmeasured = value.get("unmeasured") or {}
        why = "; ".join(f"{k}: {v}" for k, v in sorted(unmeasured.items())[:3]) or "no probe returned a value"
        return Reading(department, action, "unknown", "info", f"not measured: {why}")
    return Reading(department, action, "clear", "info", "within ceiling: " + "; ".join(fine))


def _rule_failures(department: str, action: str, value: dict[str, Any]) -> Reading:
    measured = value.get("measured") or {}
    unmeasured = value.get("unmeasured") or {}
    security = measured.get("security") if isinstance(measured, dict) else None
    denials = security.get("tool_denials") if isinstance(security, dict) else None
    if isinstance(denials, dict) and denials.get("measured"):
        count = _pct(denials.get("value"))
        if count is not None and count > 0:
            return Reading(
                department,
                action,
                "concern",
                "warning",
                f"{int(count)} tool call(s) were refused by the permission layer",
            )
    if unmeasured:
        why = "; ".join(f"{k}: {v}" for k, v in sorted(unmeasured.items()))
        return Reading(department, action, "unknown", "info", f"not fully measured: {why}")
    return Reading(department, action, "clear", "info", "no measured counter reports a failure")


def _rule_memory(department: str, action: str, value: dict[str, Any]) -> Reading:
    durable = value.get("durable")
    if durable is True:
        return Reading(department, action, "clear", "info", "memory is backed by a durable store")
    if durable is False:
        return Reading(
            department,
            action,
            "concern",
            "warning",
            "memory is in-process only — it will not survive a restart",
        )
    reason = str(value.get("durable_reason") or "durability was not reported")
    return Reading(department, action, "unknown", "info", f"not measured: {reason}")


#: One rule per measurable action. An action absent from here stays `no_rule`,
#: and `tests/unit/test_council_rules.py` fails if a council action has a rule
#: that is not listed here or a reading shape the rule silently ignores.
_RULES: dict[str, Callable[[str, str, dict[str, Any]], Reading]] = {
    "check_drawdown": _rule_drawdown,
    "query_broker_status": _rule_broker,
    "score_regime": _rule_regime,
    "feed_health": _rule_feed,
    "service_health": _rule_service_health,
    "host_resources": _rule_host,
    "recent_failures": _rule_failures,
    "memory_health": _rule_memory,
}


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
        outside = value.get("outside_fixtures")
        if isinstance(count, int) and count > 0 and isinstance(outside, int) and outside == 0:
            # Every candidate sits inside a test fixture, by path. Reporting that
            # as a concern made the panel's single permanent warning a line an
            # operator learns to scroll past, which is how the real one gets
            # missed. It is still counted, and still named as unconfirmed.
            return Reading(
                department,
                action,
                "clear",
                "info",
                f"{count} candidate secret matches, all inside test fixtures by path; none outside them",
            )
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

    rule = _RULES.get(action)
    if rule is not None:
        return rule(department, action, value)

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
