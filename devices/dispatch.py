# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""devices/dispatch.py — the action lifecycle, and why an ACK is never an outcome.

A device command passes through eight states, and the ones that matter are the
ones that are easy to skip:

    proposed → authorized → sent → acknowledged → executing → completed
                                                  ↘ failed / unknown

The platform must never print **completed** because a network call succeeded or a
device said "ok". Wireless acknowledgement means the message arrived; it does not
mean a door locked, a light came on, or a car moved. Completion is therefore
claimed only when a *separate observation* of the device's own state satisfies
the command's expected effect (DEV-009). When the deadline passes without one,
the honest answer is **unknown** — not failed, because the device may well have
done it, and not completed, because nothing observed it.

Three other guarantees live here:

* **Deadlines and nonces** — every command carries an expiry and a single-use
  nonce, so a command that arrives late or twice is refused rather than
  re-executed against a physical system (DEV-016). A device whose link is
  presumed lost replays nothing; delivery is the gateway's business, and an
  uncertain outcome is reported as uncertain (DEV-005).
* **Motion authority** — a motion command requires a complete
  :class:`~devices.manifest.MotionSafetyRecord`, and the refusal names each
  missing item. There is no raw-motor fallback and no "unsafe override"
  (DEV-014, DEV-015).
* **Sensitive confirmation** — locks, alarms and anything that disarms protection
  require an explicit second confirmation in the request itself, distinct from
  the grant that permits the authority (DEV-011).

Routing a destination to a vehicle is *not* a motion command and never becomes
one: see the aspirational workflow in :mod:`devices.motion`.
"""

from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Iterable, Mapping, Sequence

from . import action_journal
from .manifest import (
    Authority,
    CapabilityState,
    CommandSpec,
    DeviceClass,
    MotionSafetyRecord,
    validate_parameters,
)

logger = logging.getLogger(__name__)


class ActionState(str, Enum):
    """The eight states of a physical action. All eight are displayed, always."""

    PROPOSED = "proposed"
    AUTHORIZED = "authorized"
    SENT = "sent"
    ACKNOWLEDGED = "acknowledged"
    EXECUTING = "executing"
    COMPLETED = "completed"
    FAILED = "failed"
    UNKNOWN = "unknown"


TERMINAL_STATES = frozenset({ActionState.COMPLETED, ActionState.FAILED, ActionState.UNKNOWN})
IN_FLIGHT_STATES = frozenset({ActionState.SENT, ActionState.ACKNOWLEDGED, ActionState.EXECUTING})


class Refusal(str, Enum):
    """Why a command was not sent. Each is a distinct, actionable fact."""

    UNSUPPORTED = "unsupported_operation"
    UNPROVEN = "capability_unproven"
    STALE_PROOF = "proof_invalidated_by_firmware"
    UNREACHABLE = "device_unreachable"
    OUT_OF_SCOPE = "device_out_of_scope"
    PERMISSION_MISSING = "permission_missing"
    SENSITIVE_NOT_CONFIRMED = "sensitive_operation_not_confirmed"
    MOTION_AUTHORITY_ABSENT = "motion_authority_absent"
    PARAMETERS_INVALID = "parameters_invalid"
    EXPIRED = "command_expired"
    REPLAYED = "command_replayed"
    AMBIGUOUS_DEVICE = "ambiguous_device"
    STALE_GATEWAY = "gateway_identity_stale"
    UNKNOWN_DEVICE = "unknown_device"
    ASPIRATIONAL = "aspirational_not_implemented"
    # Added with the operative layer: a deployment that cannot send anything must
    # be able to say so *before* the record claims it was sent. A refusal that
    # arrives after a fabricated SENT teaches an operator that SENT is decorative.
    NO_EXECUTOR = "no_executor_configured"
    APPROVAL_REQUIRED = "approval_reference_required"
    # Added with F-52: an action that cannot be recorded durably is not sent.
    # Recording after the fact would document a physical change the platform had
    # no durable account of while it was happening.
    JOURNAL_UNAVAILABLE = "action_journal_unavailable"
    # Added with the execution-kit boundary (§11.3): a job whose kit identity was
    # not verified against the approved-kit catalogue is not sent. Kept distinct
    # from PARAMETERS_INVALID because the actionable fact is different — the
    # parameters may be perfectly well formed while the kit they name is unknown,
    # revoked, or pinned with a digest that is not the reviewed one.
    KIT_UNVERIFIED = "execution_kit_unverified"


@dataclass(frozen=True)
class ExpectedEffect:
    """What the device's own state must show for this command to count as done.

    ``tolerance`` exists for analogue readings; ``compare`` is a named operator
    rather than a lambda so the expectation survives serialisation and review.
    """

    metric: str
    operator: str  # "eq" | "gte" | "lte" | "changed_from" | "within"
    value: Any = None
    tolerance: float | None = None

    def satisfied_by(self, observed: Any, *, previous: Any = None) -> tuple[bool, str]:
        if observed is None:
            return False, "no observation to compare"
        try:
            if self.operator == "eq":
                return (observed == self.value), f"{observed!r} vs expected {self.value!r}"
            if self.operator == "gte":
                return (float(observed) >= float(self.value)), f"{observed!r} vs minimum {self.value!r}"
            if self.operator == "lte":
                return (float(observed) <= float(self.value)), f"{observed!r} vs maximum {self.value!r}"
            if self.operator == "changed_from":
                return (observed != previous), f"{observed!r} vs previous {previous!r}"
            if self.operator == "within":
                if self.tolerance is None or self.value is None:
                    return False, "an 'within' expectation needs a value and a tolerance"
                return (abs(float(observed) - float(self.value)) <= float(self.tolerance)), (
                    f"{observed!r} vs {self.value!r} ± {self.tolerance!r}"
                )
        except (TypeError, ValueError):
            return False, f"{observed!r} cannot be compared as required"
        return False, f"unknown operator {self.operator!r}"

    def as_dict(self) -> dict[str, Any]:
        return {"metric": self.metric, "operator": self.operator, "value": self.value, "tolerance": self.tolerance}


@dataclass(frozen=True)
class StateChange:
    state: ActionState
    at: datetime
    reason: str


@dataclass
class ActionRecord:
    """One attempt to change something physical, with its whole history."""

    action_id: str
    device_id: str
    operation: str
    authority: Authority
    owner: str
    parameters: Mapping[str, Any]
    expected: tuple[ExpectedEffect, ...]
    proposed_at: datetime
    deadline_ms: int
    nonce: str
    requires_observation: bool = True
    confirmation: str = ""
    state: ActionState = ActionState.PROPOSED
    history: list[StateChange] = field(default_factory=list)
    refusal: Refusal | None = None
    refusal_reasons: list[str] = field(default_factory=list)
    observations: list[dict[str, Any]] = field(default_factory=list)
    # Observations that positively contradict the expectation, kept so the deadline
    # can rule on them. A contradiction is never conclusive on its own: a device
    # that has not applied a command yet is indistinguishable from one that will not.
    contradicting_evidence: list[dict[str, Any]] = field(default_factory=list)
    device_error: str = ""
    gateway_id: str = ""
    completion_verifiable: bool = True

    @property
    def expires_at(self) -> datetime:
        return self.proposed_at + timedelta(milliseconds=self.deadline_ms)

    def _move(self, state: ActionState, reason: str, at: datetime) -> None:
        self.state = state
        self.history.append(StateChange(state, at, reason))

    def as_dict(self, now: datetime | None = None) -> dict[str, Any]:
        now = now or datetime.now(timezone.utc)
        return {
            "action_id": self.action_id,
            "device_id": self.device_id,
            "operation": self.operation,
            "authority": self.authority.value,
            "owner": self.owner,
            "parameters": dict(self.parameters),
            "state": self.state.value,
            "refusal": self.refusal.value if self.refusal else None,
            "refusal_reasons": list(self.refusal_reasons),
            "expected": [e.as_dict() for e in self.expected],
            "requires_observation": self.requires_observation,
            "completion_verifiable": self.completion_verifiable,
            "proposed_at": self.proposed_at.isoformat(),
            "expires_at": self.expires_at.isoformat(),
            "seconds_to_deadline": max(0, int((self.expires_at - now).total_seconds())),
            "gateway_id": self.gateway_id or None,
            "observations": list(self.observations),
            "device_error": self.device_error or None,
            "contradicting_evidence": list(self.contradicting_evidence),
            "history": [{"state": h.state.value, "at": h.at.isoformat(), "reason": h.reason} for h in self.history],
            "outcome_statement": outcome_statement(self, now=now),
        }


def outcome_statement(record: ActionRecord, *, now: datetime | None = None) -> str:
    """One sentence an operator can act on, in the language of physical facts."""
    if record.refusal is not None:
        return f"Refused: {'; '.join(record.refusal_reasons) or record.refusal.value}"
    if record.state is ActionState.COMPLETED:
        because = record.observations[-1]["satisfied_by"] if record.observations else "an observation"
        return f"The device's own state confirms the change ({because})."
    if record.state is ActionState.FAILED:
        if record.device_error:
            return f"The device reported a failure: {record.device_error}"
        if record.contradicting_evidence:
            last = record.contradicting_evidence[-1]
            return (
                f"The deadline passed and the device's own state contradicts the command "
                f"({last['metric']}={last['value']!r}: {last['contradicts']}). It did not take effect."
            )
        return "The device refused or contradicted the command."
    if record.state is ActionState.UNKNOWN:
        return (
            "The command was sent but nothing observed the result before the deadline. "
            "Whether the device acted is unknown — check the device, do not assume either way."
        )
    if record.state is ActionState.ACKNOWLEDGED and not record.completion_verifiable:
        return (
            "The device acknowledged the command, and this operation's effect cannot be observed "
            "from here, so completion is not claimed."
        )
    if record.state in IN_FLIGHT_STATES:
        return "Sent; waiting for the device to report the change."
    if record.state is ActionState.AUTHORIZED:
        return "Authorized and about to be sent."
    return "Proposed; not yet authorized."


@dataclass
class DispatchContext:
    """Everything a dispatch needs to be refused honestly rather than optimistically."""

    owner: str
    capabilities: Mapping[str, CapabilityState]
    refusals: Mapping[str, tuple[Refusal, Sequence[str]]] = field(default_factory=dict)
    # Why each capability is in the state it is in. Without this the gate can only
    # say "capability state is stale_proof" — the classification — while throwing
    # away the part an operator can act on ("proven on A; this device reports B").
    capability_reasons: Mapping[str, str] = field(default_factory=dict)
    device_class: DeviceClass | None = None
    motion: MotionSafetyRecord | None = None
    gateway_ok: tuple[bool, str] = (True, "")
    claimed_firmware: str | None = None
    gateway_id: str = ""
    now: datetime | None = None


class Dispatcher:
    """Creates action records, moves them through the states, and refuses loudly."""

    def __init__(self, *, journal: Any = None) -> None:
        self.actions: dict[str, ActionRecord] = {}
        self._used_nonces: set[tuple[str, str]] = set()
        #: Where action events go so they survive the process (F-52). ``None``
        #: means the module-level journal, which is the unconfigured seam: reads
        #: and refusals are journalled best-effort, every state change that
        #: sends or advances a command is refused unless the record was
        #: durably acknowledged.
        self._journal = journal

    def _journal_entry(self, record: ActionRecord) -> dict[str, Any]:
        return record.as_dict()

    def _write_journal(self, record: ActionRecord, *, state: ActionState, require_durable: bool) -> None:
        """Record a state change; raise ActionJournalUnavailable when it must not proceed.

        The rule, stated once:

        * a **refusal or a read** is best-effort — the platform's own read path
          must not become unavailable because a journal file is missing;
        * a state change **after** the command left (acknowledged, executing,
          completed, failed, unknown) is best-effort too, because the command is
          already out and dropping the outcome helps nobody;
        * **sending** — AUTHORIZED → SENT — requires an acknowledged durable
          record whenever a durable journal is installed, and refuses the send
          when the write is not acknowledged. A deployment with no durable
          journal is reporting ``not_configured`` on the health surface and its
          records are labelled process-local; see ``api/devices.py``, which
          installs the durable journal before the operative API can send
          anything.
        """
        journal = action_journal if self._journal is None else self._journal
        journal.record(
            self._journal_entry(record),
            action_id=record.action_id,
            state=state.value,
            reason=record.refusal_reasons[-1] if record.refusal_reasons else "",
            require_durable=require_durable and journal.durable_sink_installed(),
        )

    # ── Proposal ──────────────────────────────────────────────────────────────

    def propose(
        self,
        *,
        device_id: str,
        operation: str,
        parameters: Mapping[str, Any] | None = None,
        context: DispatchContext,
        confirmation: str = "",
        expected: Sequence[ExpectedEffect] = (),
    ) -> ActionRecord:
        now = context.now or datetime.now(timezone.utc)
        parameters = dict(parameters or {})
        spec = context.device_class.command(operation) if context.device_class else None
        deadline_ms = spec.deadline_ms if spec else 30_000
        authority = spec.authority if spec else Authority.READ

        record = ActionRecord(
            action_id=f"act-{secrets.token_hex(8)}",
            device_id=device_id,
            operation=operation,
            authority=authority,
            owner=context.owner,
            parameters=parameters,
            expected=tuple(expected),
            proposed_at=now,
            deadline_ms=deadline_ms,
            nonce=f"nonce-{secrets.token_hex(12)}",
            confirmation=confirmation,
            gateway_id=context.gateway_id,
        )

        refusal, reasons = self._refuse(record, spec, context)
        if refusal is not None:
            record.refusal = refusal
            record.refusal_reasons = reasons
            record._move(ActionState.PROPOSED, f"refused: {refusal.value}", now)
            self.actions[record.action_id] = record
            self._write_journal(record, state=ActionState.PROPOSED, require_durable=False)
            logger.info(
                "device command refused", extra={"device": device_id, "operation": operation, "refusal": refusal.value}
            )
            return record

        record._move(ActionState.AUTHORIZED, "permissions, capability and parameters validated", now)
        # The durable record is written BEFORE the command is handed over: an
        # action the platform cannot account for while it is happening is not an
        # action it should be taking. A refused journal is a refusal to act.
        try:
            self._write_journal(record, state=ActionState.AUTHORIZED, require_durable=True)
        except action_journal.ActionJournalUnavailable as exc:
            record.refusal = Refusal.JOURNAL_UNAVAILABLE
            record.refusal_reasons = [str(exc)]
            record._move(
                ActionState.AUTHORIZED,
                f"refused: {Refusal.JOURNAL_UNAVAILABLE.value}",
                now,
            )
            self.actions[record.action_id] = record
            logger.error(
                "device command refused: no durable action journal",
                extra={"device": device_id, "operation": operation},
            )
            return record

        self._used_nonces.add((device_id, record.nonce))
        record._move(ActionState.SENT, "handed to the bound gateway", now)
        self._write_journal(record, state=ActionState.SENT, require_durable=True)
        self.actions[record.action_id] = record
        return record

    def _refuse(
        self, record: ActionRecord, spec: CommandSpec | None, context: DispatchContext
    ) -> tuple[Refusal | None, list[str]]:
        """The single ordered gate. Everything that must be true before sending."""
        if context.device_class is None:
            # An unknown device still reports the caller's own specific sentence
            # when one was prepared, instead of a generic "no adapter" line.
            prepared = context.refusals.get(record.operation)
            if prepared is not None:
                refusal, reasons = prepared
                return refusal, list(reasons)
            return Refusal.UNKNOWN_DEVICE, [f"no adapter is registered for {record.device_id!r}"]

        if spec is None:
            return Refusal.UNSUPPORTED, [
                f"{context.device_class.brand} {context.device_class.model} does not document an operation "
                f"named {record.operation!r}; the manifest is the limit of what may be asked of it"
            ]

        state = context.capabilities.get(record.operation)
        if state is not None and state is not CapabilityState.READY:
            mapped = {
                CapabilityState.UNSUPPORTED: Refusal.UNSUPPORTED,
                CapabilityState.UNPROVEN: Refusal.UNPROVEN,
                CapabilityState.STALE_PROOF: Refusal.STALE_PROOF,
                CapabilityState.UNREACHABLE: Refusal.UNREACHABLE,
            }[state]
            specific = context.capability_reasons.get(record.operation)
            # Specific first: which proof is missing and what was seen instead is
            # what tells a reviewer what to do next. The classification follows it
            # so the record still reads machine-checkably.
            return mapped, (
                [specific, f"capability state is {state.value} for {record.operation!r}"]
                if specific
                else [f"capability state is {state.value} for {record.operation!r}"]
            )

        if record.operation in context.refusals:
            refusal, reasons = context.refusals[record.operation]
            return refusal, list(reasons)

        accepted, parameter_problems = validate_parameters(spec, record.parameters)
        if parameter_problems:
            return Refusal.PARAMETERS_INVALID, parameter_problems
        record.parameters = accepted

        if spec.authority is Authority.MOTION:
            gaps = (
                context.motion.missing()
                if context.motion
                else (
                    "a validated device-local controller",
                    "an operating envelope",
                    "a supervision policy",
                    "a tested stop mechanism",
                    "a named accountable operator",
                    "recorded safety evidence",
                )
            )
            if gaps:
                return Refusal.MOTION_AUTHORITY_ABSENT, [
                    "motion is blocked until every safety item is evidenced; missing: " + "; ".join(gaps)
                ]

        if spec.authority is Authority.SENSITIVE and not record.confirmation.strip():
            return Refusal.SENSITIVE_NOT_CONFIRMED, [
                f"{record.operation!r} changes access or protection and needs an explicit confirmation "
                "in the request; a control grant never implies this one"
            ]

        ok, why = context.gateway_ok
        if not ok:
            return Refusal.STALE_GATEWAY, [why]

        if record.requires_observation and not record.expected:
            # Without a way to observe the effect, the honest ceiling is "acknowledged".
            record.completion_verifiable = False

        return None, []

    # ── Progress ──────────────────────────────────────────────────────────────

    def _record(self, record: ActionRecord) -> ActionRecord:
        self.actions[record.action_id] = record
        return record

    def acknowledge(self, record: ActionRecord, *, at: datetime | None = None, note: str = "") -> ActionRecord:
        """The device said it heard us. That is all this means."""
        at = at or datetime.now(timezone.utc)
        if record.state is not ActionState.SENT:
            return record
        record._move(ActionState.ACKNOWLEDGED, note or "device acknowledged the command (not the outcome)", at)
        self._write_journal(record, state=ActionState.ACKNOWLEDGED, require_durable=False)
        return self._record(record)

    def acknowledge_without_observation(self, record: ActionRecord, *, at: datetime | None = None) -> ActionRecord:
        """An ACK on an unobservable operation ages into its honest ceiling, not 'completed'."""
        record = self.acknowledge(record, at=at)
        record.completion_verifiable = False
        return record

    def mark_executing(self, record: ActionRecord, *, at: datetime | None = None, note: str = "") -> ActionRecord:
        at = at or datetime.now(timezone.utc)
        if record.state not in IN_FLIGHT_STATES:
            return record
        record._move(ActionState.EXECUTING, note or "device reports the operation is in progress", at)
        self._write_journal(record, state=ActionState.EXECUTING, require_durable=False)
        return self._record(record)

    def device_failed(self, record: ActionRecord, error: str, *, at: datetime | None = None) -> ActionRecord:
        at = at or datetime.now(timezone.utc)
        record.device_error = error
        record._move(ActionState.FAILED, f"device reported an error: {error}", at)
        self._write_journal(record, state=ActionState.FAILED, require_durable=False)
        return self._record(record)

    def observe(
        self,
        record: ActionRecord,
        *,
        metric: str,
        value: Any,
        observed_at: datetime | None = None,
        source: str = "device state",
        previous: Any = None,
    ) -> ActionRecord:
        """Feed an observation of the device's own state back into the record.

        Only a satisfied expectation completes a command. An observation that
        contradicts the expectation fails it — that is a real signal, and far
        better than waiting out the deadline.
        """
        observed_at = observed_at or datetime.now(timezone.utc)
        entry = {
            "metric": metric,
            "value": value,
            "observed_at": observed_at.isoformat(),
            "source": source,
        }
        relevant = [e for e in record.expected if e.metric == metric]
        if not relevant:
            entry["satisfied_by"] = None
            entry["note"] = "recorded for the audit trail; this command's expected effect does not name this metric"
            record.observations.append(entry)
            return self._record(record)

        for effect in relevant:
            ok, why = effect.satisfied_by(value, previous=previous)
            entry["satisfied_by"] = why if ok else None
            if ok:
                record.observations.append(entry)
                record._move(
                    ActionState.COMPLETED, f"observed {metric}={value!r} satisfies {effect.as_dict()}", observed_at
                )
                self._write_journal(record, state=ActionState.COMPLETED, require_durable=False)
                return self._record(record)
            # A contradiction is evidence, not a verdict. It is recorded and the
            # deadline rules on it: a device that has not yet applied a command is
            # indistinguishable here from one that never will, and calling it a
            # failure early is what makes an operator re-send a command that is
            # about to succeed.
            contradicted = _contradicts(effect, value, previous=previous)
            if contradicted:
                entry["satisfied_by"] = None
                entry["contradicts"] = why
                entry["note"] = "contradicts the expectation; recorded as evidence and decided at the deadline"
                record.observations.append(entry)
                record.contradicting_evidence.append(entry)
                record._move(
                    ActionState.EXECUTING,
                    f"an observation contradicts so far ({why}); waiting for the deadline or a new reading",
                    observed_at,
                )
                self._write_journal(record, state=ActionState.EXECUTING, require_durable=False)
                return self._record(record)
            entry["note"] = f"observed but not yet conclusive: {why}"

        record.observations.append(entry)
        return self._record(record)

    def resolve(self, record: ActionRecord, *, now: datetime | None = None) -> ActionRecord:
        """Apply the deadline. Late with no observation is **unknown**, never 'done'."""
        now = now or datetime.now(timezone.utc)
        if record.state not in IN_FLIGHT_STATES:
            return record
        if now < record.expires_at:
            return record

        # At the deadline there are three honest outcomes, and they are different:
        #   observed and satisfied  -> completed (handled by observe())
        #   observed and contradicted -> failed, with the evidence quoted
        #   never observed at all   -> unknown, because nothing here saw anything
        if record.contradicting_evidence:
            last = record.contradicting_evidence[-1]
            record._move(
                ActionState.FAILED,
                (
                    f"the deadline passed ({record.deadline_ms} ms) and the device's state still contradicts "
                    f"the command ({last['metric']}={last['value']!r}: {last['contradicts']})"
                ),
                now,
            )
            self._write_journal(record, state=ActionState.FAILED, require_durable=False)
            return self._record(record)

        record._move(
            ActionState.UNKNOWN,
            (
                f"the deadline passed ({record.deadline_ms} ms) with no observation of the result. "
                "It may have happened; nothing here saw it."
                if record.requires_observation
                else "the deadline passed and this operation's effect cannot be observed from here"
            ),
            now,
        )
        self._write_journal(record, state=ActionState.UNKNOWN, require_durable=False)
        return self._record(record)

    def replay(self, record: ActionRecord, *, now: datetime | None = None) -> tuple[bool, str]:
        """A nonce is single-use per device: a duplicated command is refused, not repeated."""
        now = now or datetime.now(timezone.utc)
        key = (record.device_id, record.nonce)
        if key in self._used_nonces and record.state in TERMINAL_STATES:
            return False, (
                f"nonce {record.nonce[:10]}… has already been used for {record.device_id!r}; "
                "a repeated physical action is refused"
            )
        return True, "nonce unused"

    def overdue(self, *, now: datetime | None = None) -> list[ActionRecord]:
        """In-flight records past their deadline — the operator's queue."""
        now = now or datetime.now(timezone.utc)
        return [r for r in self.actions.values() if r.state in IN_FLIGHT_STATES and now >= r.expires_at]

    def unresolved(self) -> list[ActionRecord]:
        """Records in the ``unknown`` state: sent, unobserved, undetermined."""
        return [r for r in self.actions.values() if r.state is ActionState.UNKNOWN]

    def send_stop(
        self,
        *,
        device_id: str,
        owner: str,
        context: DispatchContext,
        confirmation: str,
        reason: str = "operator stop",
    ) -> ActionRecord:
        """Stop is different from every other command, and is modelled that way.

        It is not deadline-bound (it is immediate), its success cannot be claimed
        from here, and remote delivery may fail — the safe behaviour has to be a
        device-local watchdog. So this returns a record whose honest terminal
        state is *sent*, with the delivery caveat attached (DEV-016).
        """
        now = context.now or datetime.now(timezone.utc)
        record = ActionRecord(
            action_id=f"stop-{secrets.token_hex(8)}",
            device_id=device_id,
            operation="stop",
            authority=Authority.MOTION,
            owner=owner,
            parameters={"reason": reason},
            expected=(),
            proposed_at=now,
            deadline_ms=5_000,
            nonce=f"nonce-{secrets.token_hex(12)}",
            requires_observation=False,
            confirmation=confirmation,
            gateway_id=context.gateway_id,
        )
        record.completion_verifiable = False
        if context.device_class is not None and context.device_class.command("stop") is None:
            record.refusal = Refusal.UNSUPPORTED
            record.refusal_reasons = [
                f"{context.device_class.brand} {context.device_class.model} does not document a stop operation; "
                "a stop that cannot be delivered cannot be offered"
            ]
            record._move(ActionState.PROPOSED, "refused: unsupported_operation", now)
            return self._record(record)

        ok, why = context.gateway_ok
        if not ok:
            record.refusal = Refusal.STALE_GATEWAY
            record.refusal_reasons = [why]
            record._move(ActionState.PROPOSED, "refused: gateway_identity_stale", now)
            return self._record(record)

        record._move(ActionState.AUTHORIZED, "stop requests bypass queueing", now)
        record._move(
            ActionState.SENT,
            "stop delivered to the gateway; remote delivery can fail, so the safe behaviour must be device-local",
            now,
        )
        # Best-effort on purpose: a stop must not be withheld because the journal
        # is unavailable. That asymmetry with propose() is deliberate — refusing
        # to *start* is safe, refusing to *stop* is not.
        self._write_journal(record, state=ActionState.SENT, require_durable=False)
        return self._record(record)


def _contradicts(effect: ExpectedEffect, observed: Any, *, previous: Any = None) -> bool:
    """True when the observation is positively incompatible with the expectation.

    Narrow on purpose: only exact-value and bounded comparisons can contradict.
    ``changed_from`` cannot — a value equal to the previous one may simply be an
    observation taken too early, which is inconclusive rather than contradictory.
    """
    try:
        if effect.operator == "eq":
            return observed != effect.value
        if effect.operator == "gte":
            return float(observed) < float(effect.value)
        if effect.operator == "lte":
            return float(observed) > float(effect.value)
        if effect.operator == "within" and effect.value is not None and effect.tolerance is not None:
            return abs(float(observed) - float(effect.value)) > float(effect.tolerance)
    except (TypeError, ValueError):
        return False
    return False


def summarise_actions(actions: Iterable[ActionRecord], *, now: datetime | None = None) -> dict[str, Any]:
    """Counts by state, plus the two lists an operator actually needs."""
    now = now or datetime.now(timezone.utc)
    counts = {s.value: 0 for s in ActionState}
    for a in actions:
        counts[a.state.value] += 1
    return {
        "as_of": now.isoformat(),
        "counts": counts,
        "awaiting_observation": [
            {"action_id": a.action_id, "device_id": a.device_id, "operation": a.operation, "state": a.state.value}
            for a in actions
            if a.state in IN_FLIGHT_STATES
        ],
        "unknown_outcome": [
            {
                "action_id": a.action_id,
                "device_id": a.device_id,
                "operation": a.operation,
                "statement": outcome_statement(a, now=now),
            }
            for a in actions
            if a.state is ActionState.UNKNOWN
        ],
        "refused": [
            {
                "action_id": a.action_id,
                "device_id": a.device_id,
                "operation": a.operation,
                "refusal": a.refusal.value if a.refusal else None,
                "reasons": list(a.refusal_reasons),
            }
            for a in actions
            if a.refusal is not None
        ],
        "note": (
            "'unknown' is not a failure and not a success: the command was sent and nothing observed the result. "
            "Only an observation of device state produces 'completed'."
        ),
    }
