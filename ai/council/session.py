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
    ("system_ops", "model_serving"),
    ("memory_ops", "memory_health"),
    ("platform_engineering", "scan_secrets"),
)

SUBJECT = "the platform's current state"

#: What question each reading answers. Only readings that name the same question
#: can contradict each other, so this is what stops the panel pairing "the model
#: layer is offline" with "the drawdown is inside its limit" as a disagreement.
TOPIC_BY_ACTION: dict[str, str] = {
    "check_drawdown": "portfolio_risk",
    "query_broker_status": "execution_venue",
    "score_regime": "market_state",
    "feed_health": "market_data",
    "service_health": "model_layer",
    "host_resources": "host_capacity",
    "recent_failures": "failure_counters",
    "model_serving": "model_serving",
    "memory_health": "memory_store",
    "scan_secrets": "credentials",
}


@dataclass(frozen=True)
class Reading:
    department: str
    action: str
    stance: str
    severity: str
    summary: str
    topic: str = ""

    def __post_init__(self) -> None:
        if not self.topic:
            object.__setattr__(self, "topic", TOPIC_BY_ACTION.get(self.action, ""))

    def as_finding(self) -> Finding:
        return Finding(
            department=self.department,
            stance=self.stance,
            severity=self.severity,
            summary=self.summary,
            topic=self.topic,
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


def _regime_counts(regimes: list[dict[str, Any]]) -> str:
    """`trending_up x3, range_bound x2` — the shape of the book in one clause."""
    tally: dict[str, int] = {}
    for row in regimes:
        tally[str(row.get("regime"))] = tally.get(str(row.get("regime")), 0) + 1
    return ", ".join(f"{name} ×{count}" for name, count in sorted(tally.items(), key=lambda kv: (-kv[1], kv[0])))


def _rule_regime_universe(department: str, action: str, value: dict[str, Any]) -> Reading:
    """The whole approved universe, not one instrument.

    The council used to ask about XAUUSD and print the answer as the platform's
    market state. Eight approved exports exist; a reading over one of them is a
    reading about that one.
    """
    regimes = [row for row in (value.get("regimes") or []) if isinstance(row, dict)]
    unclassified = value.get("unclassified") or {}
    unmeasured = value.get("unmeasured") or {}
    universe = value.get("universe") or []
    timeframe = str(value.get("timeframe") or "?")
    total = len(universe) or (len(regimes) + len(unclassified) + len(unmeasured))
    as_of = str(value.get("as_of") or "")[:10]

    if not regimes:
        return Reading(
            department,
            action,
            "unknown",
            "info",
            f"not measured: no regime could be read for any of {total} approved symbols at {timeframe}",
        )

    stamp = f", data to {as_of}" if as_of else ""
    if unclassified:
        named = ", ".join(f"{sym} ({why})" for sym, why in sorted(unclassified.items()))
        return Reading(
            department,
            action,
            "concern",
            "warning",
            f"{len(unclassified)} of {total} approved symbols had bars but no regime — {named}{stamp}; "
            "position size stays on the detector's fallback scale for them while "
            f"{len(regimes)} are classified ({_regime_counts(regimes)})",
        )
    if unmeasured:
        named = ", ".join(sorted(unmeasured))
        return Reading(
            department,
            action,
            "clear",
            "info",
            f"{len(regimes)} of {total} approved symbols classified at {timeframe} "
            f"({_regime_counts(regimes)}){stamp}; no export to read for {named}",
        )
    lowest = min(regimes, key=lambda row: float(row.get("confidence") or 0.0))
    return Reading(
        department,
        action,
        "clear",
        "info",
        f"{len(regimes)} of {total} approved symbols classified at {timeframe} "
        f"({_regime_counts(regimes)}){stamp}; weakest confidence {lowest.get('symbol')} "
        f"{float(lowest.get('confidence') or 0.0):.2f}",
    )


def _rule_regime(department: str, action: str, value: dict[str, Any]) -> Reading:
    if isinstance(value.get("regimes"), list):
        return _rule_regime_universe(department, action, value)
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
        # Two different facts wear this name, and the council reported both as a
        # warning about the market. If the router never had bars, nothing was
        # measured and the 0.5 fallback is what is operating — a gap, not a
        # finding. If it had bars and still said UNKNOWN, that is a measurement.
        detection = regime.get("detection") if isinstance(regime.get("detection"), dict) else {}
        if detection and detection.get("ran") is False:
            return Reading(
                department,
                action,
                "unknown",
                "info",
                f"not measured: the detector has no regime for {symbol} — "
                f"{detection.get('reason') or 'no bars'}",
            )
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


def _how_measured(reading: dict[str, Any]) -> str:
    """The sampling behind a host number, so a bare percentage is never the whole answer.

    `cpu` is the median of several samples; reporting it without that is how a
    100 ms spike became a permanent "above ceiling" concern.
    """
    ctx = reading.get("context")
    if not isinstance(ctx, dict) or not ctx:
        return ""
    bits: list[str] = []
    samples, window, peak, cores = ctx.get("samples"), ctx.get("window_s"), ctx.get("peak"), ctx.get("cores")
    if isinstance(samples, int) and samples > 1 and isinstance(window, (int, float)):
        bits.append(f"median of {samples} × {window:g}s samples")
    if isinstance(peak, (int, float)):
        bits.append(f"peak {peak:.1f}%")
    if isinstance(cores, int):
        bits.append(f"{cores} cores")
    return f" ({', '.join(bits)})" if bits else ""


def _rule_host(department: str, action: str, value: dict[str, Any]) -> Reading:
    readings = value.get("readings")
    if not isinstance(readings, dict):
        return Reading(department, action, "unknown", "info", "not measured: host telemetry returned no readings")
    limits = ceilings()
    ceiling_for = {"cpu": limits.cpu_pct, "memory": limits.memory_pct, "disk": limits.disk_pct}
    fine: list[str] = []
    over: list[str] = []
    spiked: list[str] = []
    for name, ceiling in ceiling_for.items():
        reading = readings.get(name)
        if not isinstance(reading, dict) or not reading.get("measured"):
            continue
        number = _pct(reading.get("value"))
        if number is None:
            continue
        how = _how_measured(reading)
        line = f"{name} {number:.1f}% against a {ceiling:.0f}% ceiling{how}"
        ctx = reading.get("context") if isinstance(reading.get("context"), dict) else {}
        peak = ctx.get("peak")
        if number >= ceiling:
            over.append(line)
        elif isinstance(peak, (int, float)) and peak >= ceiling:
            # The sustained figure is under the ceiling and one sample was not.
            # Naming it keeps the spike visible without making every busy moment
            # a concern an operator has to dismiss.
            fine.append(line)
            spiked.append(f"{name} peaked at {peak:.1f}% during the window (not sustained)")
        else:
            fine.append(line)
    if over:
        return Reading(department, action, "concern", "warning", "above ceiling: " + "; ".join(over))
    if not fine:
        unmeasured = value.get("unmeasured") or {}
        why = "; ".join(f"{k}: {v}" for k, v in sorted(unmeasured.items())[:3]) or "no probe returned a value"
        return Reading(department, action, "unknown", "info", f"not measured: {why}")
    summary = "within ceiling: " + "; ".join(fine)
    if spiked:
        summary += ". Spikes seen: " + "; ".join(spiked)
    return Reading(department, action, "clear", "info", summary)


def _first_sentence(text: str, limit: int = 220) -> str:
    """The reason, cut at a sentence boundary — a panel line is not a report."""
    cleaned = " ".join(str(text or "").split())
    if not cleaned:
        return ""
    head, sep, _ = cleaned.partition(". ")
    head = head.rstrip()
    out = head if head.endswith((".", "!", "?")) else head + ("." if sep else "")
    return out if len(out) <= limit else out[: limit - 1].rstrip() + "…"


def _rule_model_serving(department: str, action: str, value: dict[str, Any]) -> Reading:
    """Whether anything earned the right to serve inference.

    `system_ops.service_health` answers "can this deployment reach its model
    vendors" and read as "the model layer is offline". It cannot answer whether
    a model was *promoted*, which is a different fact and the one that decides
    whether a prediction may size risk. On 2026-11-05 nothing was promoted and
    every surface said nothing about it.
    """
    promoted = value.get("promoted")
    if promoted:
        return Reading(department, action, "clear", "info", f"{promoted} is promoted and serving inference")
    pointer = str(value.get("pointer") or "")
    state = str(value.get("pointer_state") or "")
    reason = _first_sentence(str(value.get("reason") or ""))
    paper = value.get("paper") if isinstance(value.get("paper"), dict) else None
    where = f"{pointer} is {state}" if pointer and state else (pointer or "the registry names no pointer")
    why = f" — {reason.rstrip('.')}" if reason else ""
    if paper and paper.get("version"):
        return Reading(
            department,
            action,
            "concern",
            "warning",
            f"no model is promoted: {where}{why}. Paper inference uses {paper['version']} "
            "under a recorded caveat, so a prediction from it is not evidence of edge",
        )
    return Reading(
        department,
        action,
        "concern",
        "critical",
        f"no model is promoted and none is recorded for paper inference: {where}{why}; inference refuses",
    )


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
    "model_serving": _rule_model_serving,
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
        if not isinstance(count, int) or count == 0:
            return Reading(department, action, "clear", "info", "no candidate secret matches")
        if isinstance(outside, int) and outside == 0:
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

        undetermined = value.get("undetermined")
        confirmed = value.get("confirmed")
        stale = value.get("stale_entries")
        accepted = value.get("baseline_accepted")
        digests = value.get("digest_matches")

        if not isinstance(undetermined, int) or undetermined > 0:
            # The scanner returned matches with no triage state attached: nobody
            # has said whether these are secrets. That is a real thing to review,
            # not a permanent count to scroll past.
            top = value.get("top_files")
            where = ""
            if isinstance(top, list) and top and isinstance(top[0], dict) and top[0].get("file"):
                group = top[0].get("count")
                where = (
                    f" The largest group is {top[0]['file']} ({group} matches)."
                    if isinstance(group, int)
                    else ""
                )
            return Reading(
                department,
                action,
                "concern",
                "warning",
                f"{count} candidate secret matches, not confirmed. {outside} are outside test fixtures "
                f"(by path).{where} Triage the largest group first.",
            )

        if isinstance(confirmed, int) and confirmed > 0:
            # `.secrets.baseline` is the triage record: `is_secret: true` is a
            # secret somebody looked at and confirmed. This is the one reading in
            # this section that is not triage — it is an incident.
            return Reading(
                department,
                action,
                "concern",
                "critical",
                f"{confirmed} of {count} secret-scan matches are marked confirmed in .secrets.baseline — "
                "credentials that must be rotated, not triaged",
            )

        if isinstance(stale, int) and stale > 0:
            # Drift, not a leak: accepted entries that no longer point at a line
            # in the tree mean the baseline was not re-run, so the audit has
            # stopped covering the files that moved.
            return Reading(
                department,
                action,
                "concern",
                "warning",
                f"{stale} of {count} secret-scan matches no longer point at a line in the tree — "
                "the baseline is stale and no longer covers the files that moved; re-run detect-secrets",
            )

        triaged = accepted if isinstance(accepted, int) else count
        digest_tail = (
            f", of which {digests} are content digests (sha256/md5 keys in audit evidence), not credentials"
            if isinstance(digests, int) and digests > 0
            else ""
        )
        return Reading(
            department,
            action,
            "clear",
            "info",
            f"{triaged} secret-scan matches are all triaged as accepted in .secrets.baseline "
            f"(0 confirmed, 0 stale){digest_tail}",
        )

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
