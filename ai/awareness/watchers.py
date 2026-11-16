# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""What each department watches for on its own. Spec §2's `awareness/`.

The last of the four parts still typed `tuple[str, ...]` — "broker disconnect
detection", "live exposure vs rules", "strategy drift vs trained regime". Until
this, every department was purely reactive: it could answer a question an
operator asked and could not tell anyone that something had changed.

**An observation raises a PROPOSAL and never acts.** Spec §2 is explicit: every
department can recommend, and nothing places a trade, deploys code, rotates a
credential or changes a setting without passing the superadmin approval queue.
A watcher that could act would be the most dangerous thing in this codebase — it
would act on its own opinion with no human in the loop, on a schedule, at 3am.

That is enforced structurally rather than by convention: **this module does not
import the tool bus**, and `Observation` has no field that could express an
action. There is nothing to review for compliance because there is no way to
express the unsafe thing. `tests/unit/test_department_awareness.py` asserts both
properties so a later edit cannot quietly add the capability back.

**Watchers observe through the read actions that already exist.** A watcher does
not reach into the broker or the risk manager directly; it calls the same
read-only handlers the bus exposes. One source of truth, and a watcher can never
see more than an operator can.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import importlib
import logging
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any, cast

logger = logging.getLogger(__name__)

SEVERITIES = ("info", "warning", "critical")


@dataclass(frozen=True)
class Observation:
    """Something a department noticed. Deliberately inert.

    There is no `action`, `tool`, `execute`, `order` or `command` field, and
    there will not be one: an observation is a statement about the world, and
    the only thing that happens to it is that a human is asked about it.
    """

    department: str
    trigger: str
    severity: str
    summary: str
    detail: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.severity not in SEVERITIES:
            raise ValueError(f"severity {self.severity!r} is not one of {SEVERITIES}")
        if not self.summary.strip():
            raise ValueError("an observation needs a summary a human can read")

    def key(self) -> tuple[str, str]:
        """What makes two observations "the same open condition"."""
        return (self.department, self.trigger)


#: department -> {name: check}. A check returns an Observation or None.
_WATCHERS: dict[str, dict[str, Callable[[], Observation | None]]] = {}

#: Conditions currently raised, and at what severity. A watcher on a 60-second
#: loop would otherwise raise 1,440 proposals a day for one unchanged fact.
#: Cleared when the condition stops firing, so suppression never becomes
#: permanent blindness — and an escalation (warning -> critical) is new
#: information, so it raises again rather than being swallowed as a duplicate.
_OPEN: dict[tuple[str, str], str] = {}

#: Where a raised proposal goes. Set at startup; None means observations are
#: recorded in memory and nothing is queued, which is correct for a dev box.
_PROPOSAL_SINK: Callable[[dict[str, Any]], Any] | None = None

# Process counters are measurements, not health claims.  They are read by the
# telemetry layer and are also persisted in the runtime snapshot store.
_RUN_COUNT = 0
_FAILED_CHECKS = 0
_LAST_RUN_AT: str | None = None
_LAST_RUN_DURATION_MS: float | None = None
_LAST_FIRED_COUNT = 0


def set_proposal_sink(sink: Callable[[dict[str, Any]], Any] | None) -> None:
    global _PROPOSAL_SINK
    _PROPOSAL_SINK = sink


def register(department: str, name: str, check: Callable[[], Observation | None]) -> None:
    """Add a watcher. Replacing one by name is intentional and idempotent."""
    from ai.departments import DEPARTMENTS

    if department not in DEPARTMENTS:
        raise ValueError(f"unknown department {department!r}")
    _WATCHERS.setdefault(department, {})[name] = check


def registered() -> list[tuple[str, str]]:
    return [(department, name) for department, checks in _WATCHERS.items() for name in checks]


def stats() -> dict[str, Any]:
    """Return observed watcher activity without turning no-run into zero health."""
    return {
        "run_count": _RUN_COUNT,
        "failed_checks": _FAILED_CHECKS,
        "last_run_at": _LAST_RUN_AT,
        "last_run_duration_ms": _LAST_RUN_DURATION_MS,
        "last_fired_count": _LAST_FIRED_COUNT,
        "registered": len(registered()),
    }


def run_all() -> list[Observation]:
    """Run every watcher once. Returns what fired this pass.

    A watcher that throws is logged at ERROR and skipped — one broken watcher
    must not blind the whole platform, and a watcher that has silently stopped
    watching is exactly the dead control this repository keeps finding.
    """
    global _RUN_COUNT, _FAILED_CHECKS, _LAST_RUN_AT, _LAST_RUN_DURATION_MS, _LAST_FIRED_COUNT
    started = time.perf_counter()
    fired: list[Observation] = []
    seen_this_pass: set[tuple[str, str]] = set()

    for department, checks in list(_WATCHERS.items()):
        for name, check in list(checks.items()):
            try:
                observation = check()
            except Exception:
                _FAILED_CHECKS += 1
                logger.exception(
                    "ai.awareness: watcher %s/%s failed — this department is not watching for it right now",
                    department,
                    name,
                )
                continue
            if observation is None:
                continue
            fired.append(observation)
            seen_this_pass.add(observation.key())
            _handle(observation)

    # Anything that was open and did not fire has cleared. Forgetting it here is
    # what lets the same condition raise again if it comes back.
    for key in [k for k in _OPEN if k not in seen_this_pass]:
        _OPEN.pop(key, None)

    _RUN_COUNT += 1
    _LAST_RUN_AT = datetime.now(UTC).isoformat()
    _LAST_RUN_DURATION_MS = round((time.perf_counter() - started) * 1000.0, 3)
    _LAST_FIRED_COUNT = len(fired)
    return fired


def _handle(observation: Observation) -> None:
    """Record it, and raise a proposal if this is news."""
    _remember(observation)

    previous = _OPEN.get(observation.key())
    if previous == observation.severity:
        return  # same condition, same severity, already queued
    _OPEN[observation.key()] = observation.severity
    _raise_proposal(observation, escalated=previous is not None)
    _notify(observation)


def _notify(observation: Observation) -> None:
    """Ask §19's policy whether to INTERRUPT somebody about this.

    A third channel, deliberately narrower than the two above it. `_remember`
    records what the department saw; `_raise_proposal` records what a human was
    asked about; this decides only whether to interrupt them now.

    It runs AFTER the proposal is queued and cannot affect it. That ordering is
    the safety property: a notification policy that could suppress a proposal
    would be one that can delete the audit record of a condition, whereas
    suppressing an interruption only means the operator reads it in the queue
    instead of being woken by it. Remove this function and every proposal is
    still queued exactly as before.

    Failure here is logged and swallowed for the same reason: a policy that
    cannot decide must not stop a condition being recorded.
    """
    try:
        from ai.notify.service import handle_observation

        handle_observation(observation)
    except Exception:
        logger.exception(
            "ai.awareness: notification policy failed for %s; the proposal was queued regardless",
            observation.trigger,
        )


def _remember(observation: Observation) -> None:
    """Every observation goes to memory, even a suppressed repeat.

    Memory is the record of what the department saw; the proposal queue is the
    record of what a human was asked about. Conflating them would either flood
    the queue or lose the history.
    """
    try:
        from ai.memory.store import remember

        remember(observation.department, "observation", asdict(observation))
    except Exception:
        logger.exception("ai.awareness: could not record observation %s", observation.trigger)


def _raise_proposal(observation: Observation, *, escalated: bool) -> None:
    """Ask a human. This is the only thing an observation ever causes."""
    if _PROPOSAL_SINK is None:
        logger.info(
            "ai.awareness: %s/%s fired (%s) with no proposal sink installed; recorded in memory only",
            observation.department,
            observation.trigger,
            observation.severity,
        )
        return

    title = f"[{observation.severity}] {observation.department}: {observation.trigger}"
    proposal = {
        "id": f"observation-{observation.department}-{observation.trigger}-{datetime.now(UTC).timestamp():.0f}",
        "title": f"{title} (escalated)" if escalated else title,
        # Its own kind, so an operator can tell a machine-noticed condition from
        # a change somebody proposed. It is also NOT "repair" or "upgrade", so
        # it never inherits the two-approver quorum meant for changes that act.
        "kind": "observation",
        "scope": observation.department,
        "reason": observation.summary,
        "changes": "None. This is an observation; no change has been prepared.",
        "evidence_ids": [],
        "rollback_plan": "Not applicable — nothing was changed.",
        "status": "pending",
        # Attributed to the department, never to a person. An operator reading
        # the queue has to be able to see that no human proposed this.
        "created_by": f"awareness:{observation.department}",
        "created_at": datetime.now(UTC).isoformat(),
        "detail": observation.detail,
        "severity": observation.severity,
    }
    try:
        _PROPOSAL_SINK(proposal)
    except Exception:
        logger.exception("ai.awareness: could not queue a proposal for %s", observation.trigger)


# ── the default watchers ──────────────────────────────────────────────────────
# Each observes through a read-only department handler rather than reaching into
# the broker or the risk manager directly, so a watcher can never see more than
# an operator can and there is one source of truth per fact.


def _watch_broker_connection() -> Observation | None:
    """Spec §4: broker disconnect detection.

    Reads the live broker from app_state. Before this it called the status
    check with no broker, which reports "unavailable" on every run, so a
    connected venue raised a critical alarm forever. No broker configured still
    raises: orders cannot be placed, and that is the finding.
    """
    from core.app_state import app_state
    from ai.departments import markets_execution

    status = markets_execution.query_broker_status(broker=getattr(app_state, "broker", None))
    if status.get("available") and status.get("connected") is not False:
        return None
    return Observation(
        department="markets_execution",
        trigger="broker_unavailable",
        severity="critical",
        summary="The broker connection is not available. Orders cannot be placed or reconciled.",
        detail={"reason": status.get("reason", "disconnected" if status.get("available") else "unknown")},
    )


def _watch_drawdown() -> Observation | None:
    """Spec §4: live exposure vs rules."""
    from ai.departments import risk_compliance

    status = risk_compliance.check_drawdown()
    if not status.get("available"):
        return None
    if status.get("passed", True):
        return None
    return Observation(
        department="risk_compliance",
        trigger="drawdown_limit_breached",
        severity="critical",
        summary=f"Drawdown check is failing: {status.get('reason') or 'limit breached'}.",
        detail={k: v for k, v in status.items() if k != "available"},
    )


def _watch_regime_shift() -> Observation | None:
    """Spec §4: strategy drift vs trained regime."""
    from ai.departments import research

    regime = research.score_regime()
    if not regime.get("available"):
        return None
    name = str(regime.get("regime", "")).lower()
    if "high_vol" not in name and "crisis" not in name:
        return None
    return Observation(
        department="research_intelligence",
        trigger="volatility_regime_shift",
        severity="warning",
        summary=f"Market regime is {regime.get('regime')}; the production model was trained on a different one.",
        detail=dict(regime),
    )


def _watch_currency_exposure() -> Observation | None:
    """Spec §4: live exposure vs rules, per base currency."""
    from ai.departments import risk_compliance

    status = risk_compliance.currency_exposure()
    if not status.get("available") or not status.get("breaches"):
        return None
    breaches = list(status["breaches"])
    return Observation(
        department="risk_compliance",
        trigger="currency_exposure_breached",
        severity="critical",
        summary=(f"Gross exposure to {', '.join(breaches)} is above {status['limit_pct']:.0%} of equity."),
        detail={k: status[k] for k in ("groups", "breaches", "limit_pct", "equity")},
    )


def _watch_broken_imports() -> Observation | None:
    """Spec §4: commits touching security-sensitive files / CI failure patterns.

    Broken imports are the measurable half of that: `gate_broken_imports`
    already knows what is deliberately broken, and anything beyond its baseline
    is a real regression.
    """
    from ai.departments import platform_engineering

    result = platform_engineering.check_broken_imports()
    if not result.get("available"):
        return None
    broken = result.get("broken") or []
    if not broken:
        return None
    return Observation(
        department="platform_engineering",
        trigger="broken_imports_detected",
        severity="warning",
        summary=f"{len(broken)} import(s) do not resolve.",
        # Bounded: an observation is a summary for a human, not a full report.
        # The department's own action returns everything on request.
        detail={"count": len(broken), "sample": broken[:5]},
    )


def _watch_feed_staleness() -> Observation | None:
    """Spec §11 data agent: a source the quality engine has marked stale.

    Stale is not the same as absent. When the engine cannot be reached at all
    this returns None — an unavailable check is not a finding, and raising one
    would mean every process without a quality engine reports a stale feed.
    """
    from ai.departments import data_ops

    result = data_ops.stale_sources()
    if not result.get("available"):
        return None
    stale = result.get("stale") or []
    if not stale:
        return None
    return Observation(
        department="data_ops",
        trigger="feed_stale",
        severity="critical",
        summary=(
            f"{', '.join(stale)} {'is' if len(stale) == 1 else 'are'} stale. Prices from a stale "
            "source are the wrong prices, and everything downstream assumes freshness was checked."
        ),
        detail={"stale": stale, "checked": result.get("checked", [])},
    )


def _watch_voice_providers() -> Observation | None:
    """Spec §11 voice agent: no synthesis provider configured.

    `info`, not a warning. Web Speech in the browser is a real fallback, so this
    is a note about identity — the AI sounds like a different person on every
    machine — rather than a fault.
    """
    from ai.departments import voice_interface

    status = voice_interface.voice_status()
    if not status.get("available"):
        return None
    providers = status.get("providers") or {}
    if any(providers.values()):
        return None
    return Observation(
        department="voice_interface",
        trigger="no_voice_provider",
        severity="info",
        summary=(
            "No speech provider is configured, so synthesis falls back to whatever voice the "
            "operating system provides — the AI has no consistent voice of its own."
        ),
        detail={"providers": providers},
    )


def _watch_unacknowledged_escalation() -> Observation | None:
    """Spec §11 notification agent: an interrupting notice nobody acknowledged.

    Deliberately scoped to `owner`. There is no listing here that spans
    operators, for the same reason the notification endpoints have none: one
    operator's unacknowledged alert is not another's business, and a watcher
    that enumerated everybody would be the cross-operator leak rebuilt as a
    background task.
    """
    from ai.departments import notification_ops

    pending = notification_ops.pending_notifications(operator="owner")
    if not pending.get("available"):
        return None
    outstanding = pending.get("unacknowledged") or []
    if not outstanding:
        return None
    return Observation(
        department="notification_ops",
        trigger="escalation_unacknowledged",
        severity="warning",
        summary=(
            f"{len(outstanding)} notification(s) delivered and not acknowledged. Unacknowledged is "
            "not the same as unseen, but it is the only signal there is."
        ),
        detail={"keys": outstanding[:10]},
    )


def _watch_news_feed_silence() -> Observation | None:
    """Spec §11 news agent: the headline feed has produced nothing.

    A quiet feed and a dead feed look identical from downstream, which is the
    reason to say something. Only raised when the manager is reachable and
    returns nothing — an unreachable manager is `available: False` and produces
    no observation, because nobody measured silence.
    """
    from ai.departments import news_intelligence

    result = news_intelligence.fetch_headlines(limit=1)
    if not result.get("available"):
        return None
    if result.get("headlines"):
        return None
    return Observation(
        department="news_intelligence",
        trigger="news_feed_silent",
        severity="info",
        summary=(
            "The headline feed is reachable and has returned nothing. A quiet feed and a stopped "
            "feed look the same from downstream, so this is worth noticing rather than assuming."
        ),
        detail={},
    )


#: Above this a host reading counts as pressure. Chosen to sit above
#: `frameBudget.ts`'s CPU_HIGH of 85 so the plane degrades its own rendering
#: first and only escalates to a proposal when that was not enough — two alarms
#: at the same threshold is one alarm and one duplicate.
_HOST_PRESSURE_PERCENT = 90.0


def _watch_host_pressure() -> Observation | None:
    """Spec §11 system agent: the machine is running out of something.

    §22's rule decides the None cases here, and it decides them twice. A probe
    that could not run returns None — an unavailable check is not a finding,
    and treating an unmeasured CPU as a busy one would raise a resource alarm
    on every deployment without psutil. A probe that ran and read low also
    returns None, which is the ordinary case.

    So the only thing that fires is a reading that exists and is high.
    """
    from ai.departments import system_ops

    result = system_ops.host_resources(operator="owner")
    if not result.get("available"):
        return None

    pressured: dict[str, float] = {}
    for name, reading in (result.get("readings") or {}).items():
        if not isinstance(reading, dict) or not reading.get("measured"):
            continue
        value = reading.get("value")
        if isinstance(value, (int, float)) and value >= _HOST_PRESSURE_PERCENT:
            pressured[name] = float(value)
    if not pressured:
        return None

    worst = max(pressured, key=lambda k: pressured[k])
    return Observation(
        department="system_ops",
        trigger="resource_pressure",
        severity="warning",
        summary=(
            f"{worst} is at {pressured[worst]:.0f}%. A machine this close to its limit drops frames "
            "and times out model calls, and both look like the platform being slow rather than full."
        ),
        detail={"readings": pressured},
    )


def _watch_kill_switch_state() -> Observation | None:
    """Spec §11 redteam: the trading halt is engaged and nobody has said why.

    The kill switch is the highest-consequence piece of state in the platform:
    while it is active nothing trades. That is the correct behaviour and not
    itself a finding — an operator who pulled it deliberately should not be
    nagged. What is worth noticing is a halt whose reason is empty, which is
    what an unexplained or unknown trigger leaves behind, and which nobody is
    then investigating.

    A switch that cannot be read returns None. An unreadable switch is not an
    active one, and reporting it as active would raise a security alarm on
    every deployment where the module is absent.
    """
    try:
        from kill_switch import get_kill_switch
    except Exception:  # pragma: no cover - optional import
        return None
    try:
        switch = get_kill_switch()
        status = switch.status()
    except Exception:
        return None
    if not isinstance(status, dict) or not status.get("active"):
        return None
    reason = str(status.get("reason") or "").strip()
    if reason:
        return None
    return Observation(
        department="redteam",
        trigger="kill switch state",
        severity="critical",
        summary=(
            "Trading is halted by the kill switch with no reason recorded. A halt "
            "without a cause cannot be reviewed, so the question of whether it was "
            "correct cannot be answered from the platform's own state."
        ),
        detail={
            "activated_at": status.get("activated_at"),
            "flag_file_exists": status.get("flag_file_exists"),
        },
    )


def _failing_health_components() -> list[str] | None:
    """Names of components reporting an unhealthy status, or None if unreadable.

    The first version of this watcher imported `get_health_summary` from
    `api.health`. No such function exists there, and the import sat inside a
    `except Exception: return None`, so the watcher could never fire and never
    said so — a detection gap monitor that was itself an undetected gap. The
    name is real in spirit but the function is `_run_all_checks`, which is
    async; this is called from sync watcher code, so the coroutine is driven
    here.

    Returns None — never an empty list — when the answer is genuinely unknown,
    so the caller can stay silent rather than report "all healthy".
    """
    try:
        from api.health import _run_all_checks
    except Exception:  # pragma: no cover - import cycle guard
        logger.debug("detection-gap watcher: api.health unavailable", exc_info=True)
        return None

    try:
        coro = _run_all_checks()
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            components = asyncio.run(coro)
        else:
            # Already inside an event loop: we cannot block on our own loop, so
            # run it on a private one rather than silently returning None.
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                components = pool.submit(asyncio.run, coro).result(timeout=15)
    except Exception:
        logger.debug("detection-gap watcher: health checks unreadable", exc_info=True)
        return None

    failing = [
        str(getattr(c, "name", ""))
        for c in components or ()
        if str(getattr(c, "status", "")).lower() in {"down", "degraded", "failed", "unhealthy"}
    ]
    failing = [name for name in failing if name]
    return sorted(failing) or None


def _watch_detection_gaps() -> Observation | None:
    """Spec §11 redteam: a component is failing health checks nobody has triaged.

    A degraded or failed component is the closest thing this platform has to a
    detection gap it can observe from inside: something is not working and, if
    no observation has been raised for it, nothing is looking. Only a measured
    unhealthy report fires; an unavailable health endpoint returns None.
    """
    summary = _failing_health_components()
    if not summary:
        return None
    names = summary
    return Observation(
        department="redteam",
        trigger="detection gaps",
        severity="warning",
        summary=(
            f"{len(names)} component(s) are failing health checks: "
            f"{', '.join(names[:5])}. A failing component that raises no finding "
            "is a detection gap, not a resolved incident."
        ),
        detail={"failing_components": names},
    )


def _watch_camera_consent_withdrawn() -> Observation | None:
    """Spec §11 vision agent: vision is configured and consent is not held.

    `info`, not a warning, and deliberately so. Consent withheld is the
    CORRECT state, not a fault — the point of noticing it is that a model
    asked to look at something will be refused, and the refusal should not
    read to an operator as the feature being broken.
    """
    from ai.departments import vision_ops

    status = vision_ops.vision_status(operator="owner")
    if not status.get("available"):
        return None
    if not status.get("vendor_configured"):
        # Nothing to consent to. Reporting withheld consent for a capability
        # that cannot run would be an alarm about a hypothetical.
        return None
    if status.get("camera_consent"):
        return None
    return Observation(
        department="vision_ops",
        trigger="camera_consent_withdrawn",
        severity="info",
        summary=(
            "Vision is configured and camera consent is not held, so any request to look at "
            "something will be refused. That is the gate working, not a fault."
        ),
        detail={"consent_reason": status.get("consent_reason", "")},
    )


def _watch_memory_not_durable() -> Observation | None:
    """Spec §11 memory agent: memory will not survive a restart.

    `durable` is tri-state on purpose. None means the backend could not be
    read, and that is not the same as "not durable" — one is a question and the
    other is an answer. Only a measured False fires.
    """
    from ai.departments import memory_ops

    health = memory_ops.memory_health(operator="owner")
    if not health.get("available"):
        return None
    durable = health.get("durable")
    if durable is None or durable:
        return None
    return Observation(
        department="memory_ops",
        trigger="memory_not_durable",
        severity="warning",
        summary=(
            "Department memory is in-process only, so everything it holds is lost on restart. "
            "An operator who has been told the AI remembers them has been told something that "
            "stops being true at the next deploy."
        ),
        detail={"department_store": health.get("department_store", {})},
    )


#: Refusals of the assistant's lookups, within the bus's retained audit, that
#: make the watcher speak. One refusal is a user asking for something they are
#: not entitled to; several in an hour is a gate or a permission set that has
#: stopped letting the assistant do its job.
CHAT_REFUSALS_THRESHOLD = 3


def _watch_chat_lookups_refused() -> Observation | None:
    """The chat assistant's read-only lookups are being refused by the gates.

    Reads the tool bus's own audit — tool name, reason codes, time; never a
    user's message — for `assistant.*` refusals in the last hour. None when no
    bus exists yet: unbuilt is not the same as refusing.
    """
    from datetime import UTC, datetime, timedelta

    from core.app_state import app_state

    bus = getattr(app_state, "ai_tool_bus", None)
    if bus is None or not hasattr(bus, "audit"):
        return None
    since = datetime.now(UTC) - timedelta(hours=1)
    refused = []
    for entry in bus.audit():
        if not str(entry.get("tool", "")).startswith("assistant.") or entry.get("allowed"):
            continue
        try:
            at = datetime.fromisoformat(str(entry.get("at")))
        except ValueError:
            continue
        if at >= since:
            refused.append(entry)
    if len(refused) < CHAT_REFUSALS_THRESHOLD:
        return None
    codes = sorted({code for entry in refused for code in entry.get("reason_codes", [])})
    return Observation(
        department="assistant",
        trigger="chat_lookups_refused",
        severity="warning",
        summary=(
            f"The chat assistant's lookups were refused {len(refused)} times in the last hour "
            f"({', '.join(codes) or 'no reason recorded'}); users asking about their account get no figures."
        ),
        detail={"refusals": len(refused), "reason_codes": codes},
    )


def _watch_confidence_calibration() -> Observation | None:
    """Research: an agent's stated confidence and its hit rate disagree.

    Thresholds are the owner's, 2026-10-23: a 0.10 gap across at least 50 resolved
    predictions in one confidence band. No flagged band returns None, which means
    nothing was flagged. It does not mean the agent is calibrated.
    """
    from ai.core import calibration

    flagged = calibration.gaps(min_resolved=50, min_gap=0.10)
    if not flagged:
        return None
    worst = max(flagged, key=lambda g: abs(g["gap"]))
    direction = "overconfident" if worst["gap"] < 0 else "underconfident"
    return Observation(
        department="research_intelligence",
        trigger="confidence calibration",
        severity="warning",
        summary=(
            f"{len(flagged)} confidence band(s) are miscalibrated; the widest is {worst['agent']} at "
            f"{worst['stated']:.0%} stated, {worst['observed']:.0%} observed ({direction}, "
            f"{worst['resolved']} resolved)."
        ),
        detail={"count": len(flagged), "bands": flagged[:10]},
    )


def _watch_orphaned_orders() -> Observation | None:
    """Markets: the broker holds a position with no open DB row.

    Reads the reconciler's mismatch state through the read-only accessor. When the
    reconciler is not running, the check is unavailable, and that is reported as
    such. It is not reported as clear.
    """
    from core.app_state import app_state

    reconciler = getattr(app_state, "position_reconciler", None)
    if reconciler is None:
        return Observation(
            department="markets_execution",
            trigger="orphaned-order flagging",
            severity="info",
            summary="Orphaned-order check unavailable: the position reconciler is not running, so broker positions with no DB row are not being checked.",
            detail={"available": False},
        )
    symbols = reconciler.broker_orphan_symbols()
    if not symbols:
        return None
    return Observation(
        department="markets_execution",
        trigger="orphaned-order flagging",
        severity="warning",
        summary=f"The broker holds {len(symbols)} position(s) with no open DB row: {', '.join(symbols[:5])}. Manual review required.",
        detail={"available": True, "symbols": symbols},
    )


#: Defaults chosen here, not provided by the owner. Confirm before relying on them.
CHURN_WINDOW_DAYS = 30
PAYMENT_GAP_HOURS = 24


def _unavailable(department: str, trigger: str, why: str) -> Observation:
    return Observation(
        department=department,
        trigger=trigger,
        severity="info",
        summary=f"{trigger.capitalize()} check unavailable: {why}. Nothing is reported as clear.",
        detail={"available": False},
    )


def _watch_client_churn() -> Observation | None:
    """Client operations: paid, active accounts with no new login session in the window.

    Proxy, not a measured churn rate. A session row is written when a session is
    created. If an existing session keeps working without a new row, an active paid
    account can look inactive here. Counts only, no account identities.
    """
    from datetime import UTC, datetime, timedelta

    from core.app_state import app_state

    factory = getattr(app_state, "db_session_factory", None)
    if factory is None:
        return _unavailable("client_operations", "churn signals", "no database session factory")
    try:
        from sqlalchemy import select

        from database.user_models import User, UserSession

        # UserSession.created_at is a naive UTC column, so compare with a naive cutoff.
        cutoff = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=CHURN_WINDOW_DAYS)
        with factory() as session:
            recent: Any = select(UserSession.user_id).where(cast(Any, UserSession.created_at >= cutoff))
            count = (
                session.query(User.id)
                .filter(User.plan != "free", User.status == "active", ~User.id.in_(recent))
                .count()
            )
    except Exception as exc:
        return _unavailable("client_operations", "churn signals", f"query failed ({type(exc).__name__})")
    if count == 0:
        return None
    return Observation(
        department="client_operations",
        trigger="churn signals",
        severity="warning",
        summary=(
            f"{count} paid active account(s) have no new login session in {CHURN_WINDOW_DAYS} days. "
            "Counts only; this is a proxy, not a measured churn rate."
        ),
        detail={"count": count, "window_days": CHURN_WINDOW_DAYS, "proxy": "no new session row"},
    )


def _watch_reconciliation_gaps() -> Observation | None:
    """Client operations: crypto payments still pending or confirming after the window.

    A payment that never leaves pending or confirming is one the books cannot close.
    Counts only, no payment identities.
    """
    from datetime import UTC, datetime, timedelta

    from core.app_state import app_state

    factory = getattr(app_state, "db_session_factory", None)
    if factory is None:
        return _unavailable("client_operations", "reconciliation gaps", "no database session factory")
    try:
        from database.models import CryptoPayment

        cutoff = datetime.now(UTC) - timedelta(hours=PAYMENT_GAP_HOURS)
        with factory() as session:
            count = (
                session.query(CryptoPayment.id)
                .filter(CryptoPayment.status.in_(["pending", "confirming"]), CryptoPayment.created_at < cutoff)
                .count()
            )
    except Exception as exc:
        return _unavailable("client_operations", "reconciliation gaps", f"query failed ({type(exc).__name__})")
    if count == 0:
        return None
    return Observation(
        department="client_operations",
        trigger="reconciliation gaps",
        severity="warning",
        summary=(
            f"{count} crypto payment(s) older than {PAYMENT_GAP_HOURS} hours are still pending or confirming. "
            "Counts only."
        ),
        detail={"count": count, "window_hours": PAYMENT_GAP_HOURS},
    )


#: Public SEC Nigeria circulars feed. No credentials. Window is a default to confirm.
REGULATORY_FEED_URL = "https://sec.gov.ng/feeds/circulars.rss"
REGULATORY_WINDOW_DAYS = 14
_FEED_TIMEOUT_SECONDS = 10
_TITLES_SHOWN = 5


def _read_regulatory_feed(url: str = REGULATORY_FEED_URL) -> bytes:
    """Fetch the feed with a bounded timeout. Raises on any failure; callers report unavailable."""
    import urllib.request

    request = urllib.request.Request(url, headers={"User-Agent": "HOPEFX-awareness/1.0"})
    with urllib.request.urlopen(request, timeout=_FEED_TIMEOUT_SECONDS) as response:
        return response.read(2_000_000)


def _entry_datetime(entry) -> datetime | None:
    from datetime import UTC, datetime
    from email.utils import parsedate_to_datetime

    raw = entry.get("published") or entry.get("updated") or ""
    if not raw:
        return None
    try:
        parsed = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        try:
            parsed = datetime.strptime(raw.strip(), "%B %d, %Y")
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def _watch_regulatory_changes(read=_read_regulatory_feed) -> Observation | None:
    """Legal: circulars the regulator published in the window.

    Titles and dates only. Feed links are not followed, because the published feed
    carries localhost links. A feed that cannot be read is reported as unavailable,
    never as "no changes".
    """
    from datetime import UTC, datetime, timedelta

    try:
        feedparser = importlib.import_module("feedparser")

        parsed = feedparser.parse(read())
        if getattr(parsed, "bozo", 0) and not parsed.entries:
            raise ValueError("feed did not parse")
    except Exception as exc:
        return Observation(
            department="legal",
            trigger="regulatory changes",
            severity="info",
            summary=f"Regulatory changes check unavailable: the circulars feed could not be read ({type(exc).__name__}). Nothing is reported as clear.",
            detail={"available": False},
        )
    cutoff = datetime.now(UTC) - timedelta(days=REGULATORY_WINDOW_DAYS)
    recent = []
    for entry in parsed.entries:
        when = _entry_datetime(entry)
        if when is not None and when >= cutoff:
            recent.append(str(entry.get("title", "")).strip()[:160])
    if not recent:
        return None
    return Observation(
        department="legal",
        trigger="regulatory changes",
        severity="info",
        summary=(
            f"{len(recent)} SEC Nigeria circular(s) published in the last {REGULATORY_WINDOW_DAYS} days: "
            + "; ".join(recent[:_TITLES_SHOWN])
            + ("." if len(recent) <= _TITLES_SHOWN else f"; and {len(recent) - _TITLES_SHOWN} more.")
        ),
        detail={"available": True, "count": len(recent), "titles": recent[:20], "window_days": REGULATORY_WINDOW_DAYS},
    )


def install_default_watchers() -> None:
    """Register one watcher per department, for the triggers spec §4 names."""
    register("markets_execution", "broker_connection", _watch_broker_connection)
    register("risk_compliance", "drawdown", _watch_drawdown)
    register("risk_compliance", "currency_exposure", _watch_currency_exposure)
    register("research_intelligence", "regime_shift", _watch_regime_shift)
    register("research_intelligence", "confidence calibration", _watch_confidence_calibration)
    register("markets_execution", "orphaned-order flagging", _watch_orphaned_orders)
    register("client_operations", "churn signals", _watch_client_churn)
    register("client_operations", "reconciliation gaps", _watch_reconciliation_gaps)
    register("legal", "regulatory changes", _watch_regulatory_changes)
    register("platform_engineering", "broken_imports", _watch_broken_imports)
    # Cluster B (§11). Each department declares an awareness trigger, and a
    # department that declares one without registering a watcher notices
    # nothing — `test_every_department_has_at_least_one_watcher` is what
    # catches that, and it caught exactly this when the four were added.
    register("data_ops", "feed_stale", _watch_feed_staleness)
    register("voice_interface", "no_voice_provider", _watch_voice_providers)
    register("notification_ops", "escalation_unacknowledged", _watch_unacknowledged_escalation)
    register("news_intelligence", "news_feed_silent", _watch_news_feed_silence)
    # Cluster C (§11). Same rule: a declared awareness trigger with no watcher
    # behind it is a department that notices nothing, and the test above is
    # what catches it — it caught exactly this when these three were added.
    register("system_ops", "resource_pressure", _watch_host_pressure)
    register("vision_ops", "camera_consent_withdrawn", _watch_camera_consent_withdrawn)
    register("memory_ops", "memory_not_durable", _watch_memory_not_durable)
    # Redteam's two live triggers (2026-11-14). The other two it declares --
    # "threat intelligence" and "remediation status" -- have no telemetry in
    # this repository and are named as prose exemptions rather than given
    # watchers that would never fire.
    register("redteam", "kill switch state", _watch_kill_switch_state)
    register("redteam", "detection gaps", _watch_detection_gaps)
    # The chat assistant's tools (2026-10-02).
    register("assistant", "chat_lookups_refused", _watch_chat_lookups_refused)


def reset_for_testing() -> None:
    _WATCHERS.clear()
    _OPEN.clear()
    set_proposal_sink(None)


__all__ = [
    "SEVERITIES",
    "Observation",
    "install_default_watchers",
    "register",
    "registered",
    "stats",
    "reset_for_testing",
    "run_all",
    "set_proposal_sink",
]
