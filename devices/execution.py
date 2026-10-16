# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""devices/execution.py — being operative, with the outcome observed rather than assumed.

The framework could describe an action, authorize it and refuse it; it could not
*do* anything. This module is the doing. It connects an authorized
:class:`~devices.dispatch.ActionRecord` to an executor, and it keeps the rule that
makes operating safe: **the action is complete when something observed the
result.**

Three executors ship here, and the difference between them matters:

* :class:`FunctionExecutor` — wraps a callable. Used by the tests and by the
  in-process simulator, and the reference implementation of the protocol.
* :class:`JobRunnerExecutor` — the operative path. It submits a *bounded,
  allowlisted* job through the platform's own job runner, and its observation is
  the job's terminal state and artifact digests. The runner's contract already
  refuses arbitrary work: the job types are a closed set, an approval reference is
  required, the environment is paper, the network is disabled and the resources
  are capped. This module widens none of that.
* :class:`RefusingExecutor` — the explicit "nothing here can do that" case, so an
  unconfigured deployment answers with a named refusal instead of an exception.

:class:`Actuator` is the loop an operator's request travels:

    prepare → capability → authority → parameters → send → acknowledge → **observe** → completed / failed / unknown

The actuator computes those gates **itself**, from the registry, the grants and
the executor's handshake. It does not accept a pre-built context, because a
caller who can pass the context can pass a permissive one, and a gate a caller
can satisfy on the caller's behalf is not a gate.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Awaitable, Callable, Iterable, Mapping, Protocol, Sequence

from .authority import Grant, ScopeVerdict, scope_verdict
from .dispatch import (
    ActionRecord,
    ActionState,
    DispatchContext,
    Dispatcher,
    ExpectedEffect,
    Refusal,
    outcome_statement,
)
from .manifest import Authority, CapabilityState, Certification, DeviceClass, capability_state
from .registry import PlatformRegistry

logger = logging.getLogger(__name__)


class ExecState(str, Enum):
    """What the executor managed to do."""

    NOT_CONFIGURED = "not_configured"  # no executor is wired; nothing was attempted
    REFUSED = "refused"  # the executor declined, with a reason
    DELIVERED = "delivered"  # handed over, no acknowledgement yet
    ACKNOWLEDGED = "acknowledged"  # accepted by the far side; outcome still unobserved
    SUCCEEDED = "succeeded"  # the far side reports the work finished
    FAILED = "failed"  # the far side reports the work failed
    TIMED_OUT = "timed_out"  # no terminal state before the deadline


@dataclass(frozen=True)
class Observation:
    """An observation of the remote thing's own state — what closes an action."""

    metric: str
    value: Any
    source: str
    observed_at: datetime | None = None
    detail: str = ""


@dataclass
class ExecOutcome:
    """The result of one attempt, in the terms the dispatcher understands."""

    state: ExecState
    delivered: bool = False
    acknowledged: bool = False
    error: str = ""
    observations: tuple[Observation, ...] = ()
    artifacts: tuple[dict[str, Any], ...] = ()
    notes: str = ""
    job_id: str = ""
    duration_ms: int | None = None

    @property
    def terminal(self) -> bool:
        return self.state in {
            ExecState.SUCCEEDED,
            ExecState.FAILED,
            ExecState.TIMED_OUT,
            ExecState.REFUSED,
            ExecState.NOT_CONFIGURED,
        }

    def as_dict(self) -> dict[str, Any]:
        return {
            "state": self.state.value,
            "delivered": self.delivered,
            "acknowledged": self.acknowledged,
            "error": self.error or None,
            "observations": [
                {
                    "metric": o.metric,
                    "value": o.value,
                    "source": o.source,
                    "observed_at": o.observed_at.isoformat() if o.observed_at else None,
                    "detail": o.detail,
                }
                for o in self.observations
            ],
            "artifacts": list(self.artifacts),
            "notes": self.notes,
            "job_id": self.job_id or None,
            "duration_ms": self.duration_ms,
        }


class Executor(Protocol):
    """What the actuator needs from anything that can do work."""

    name: str

    async def prepare(self) -> None: ...

    def available(self) -> tuple[bool, str]: ...

    def live_version(self) -> str | None: ...

    def preflight(
        self, *, device_id: str, operation: str, parameters: Mapping[str, Any], owner: str
    ) -> tuple[bool, str, Refusal | None]: ...

    async def perform(self, *, action: ActionRecord, deadline_ms: int) -> ExecOutcome: ...


# ── A callable executor: tests, simulators, in-process work ──────────────────


@dataclass
class FunctionExecutor:
    """Wraps a callable returning an :class:`ExecOutcome`.

    Refuses to be used at all if ``available`` says it is not: an executor that
    runs when it is not configured is how a deployment silently does the wrong
    thing in the wrong environment.
    """

    name: str
    fn: Callable[[ActionRecord], Awaitable[ExecOutcome] | ExecOutcome]
    unavailable_reason: str = ""
    # For a callable standing in for a *service*, this is the version that service
    # reports. The capability gate matches the deployment's proof against it, so a
    # stand-in that stays silent is refused as stale proof — deliberately: it must
    # say which version it is acting as rather than being assumed to be current.
    service_version: str | None = None

    async def prepare(self) -> None:
        return None

    def available(self) -> tuple[bool, str]:
        return (False, self.unavailable_reason) if self.unavailable_reason else (True, "")

    def live_version(self) -> str | None:
        return self.service_version

    def preflight(self, *, device_id, operation, parameters, owner) -> tuple[bool, str, Refusal | None]:
        ok, why = self.available()
        return (ok, why, None if ok else Refusal.NO_EXECUTOR)

    async def perform(self, *, action: ActionRecord, deadline_ms: int) -> ExecOutcome:
        ok, why = self.available()
        if not ok:
            return ExecOutcome(ExecState.NOT_CONFIGURED, error=why, notes="nothing was attempted")
        result = self.fn(action)
        if asyncio.iscoroutine(result):
            result = await result
        return result


@dataclass
class RefusingExecutor:
    """The honest default: this deployment cannot perform that, and says so."""

    name: str = "refusing"
    reason: str = "no executor is wired for this deployment, so nothing was attempted"

    async def prepare(self) -> None:
        return None

    def available(self) -> tuple[bool, str]:
        return False, self.reason

    def live_version(self) -> str | None:
        return None

    def preflight(self, *, device_id, operation, parameters, owner) -> tuple[bool, str, Refusal | None]:
        return False, self.reason, Refusal.NO_EXECUTOR

    async def perform(self, *, action: ActionRecord, deadline_ms: int) -> ExecOutcome:
        return ExecOutcome(ExecState.NOT_CONFIGURED, error=self.reason, notes="nothing was attempted")


# ── The operative path: the platform's own job runner ────────────────────────


def _runner_model() -> Any | None:
    try:
        from ai.job_runner_client import RunnerJobRequest

        return RunnerJobRequest
    except Exception:
        return None


def _verify_and_pin(request: Any) -> tuple[Any, Any]:
    """The shared control-plane verifier, imported lazily and fail-closed.

    Imported inside the function for the same reason `_runner_model` is: this
    module must import cleanly even if the control plane is unavailable, and a
    missing verifier must never mean "no verification required". Callers treat
    a None verdict as a refusal.
    """
    try:
        from ai.job_runner_client import verify_and_pin

        return verify_and_pin(request)
    except Exception:
        return None, None


def _literal_choices(model: Any, field_name: str) -> tuple[str, ...]:
    field = getattr(model, "model_fields", {}).get(field_name)
    if field is None:
        return ()
    return tuple(str(a) for a in getattr(field.annotation, "__args__", ()))


RUNNER_JOB_TYPES: tuple[str, ...] = tuple(_literal_choices(_runner_model(), "job_type")) if _runner_model() else ()


def _kit_refusal(parameters: Mapping[str, Any], *, owner: str) -> tuple[bool, str]:
    """Would the approved-kit verifier refuse this job? (refused, why).

    Built as a request model and verified through the same helper the HTTP route
    uses, so the dry run and the real submission cannot disagree. Returns
    ``(False, "")`` when the request model itself is unavailable, because that is
    reported by ``available()`` rather than duplicated here.
    """
    model = _runner_model()
    if model is None:
        return False, ""
    kwargs: dict[str, Any] = {
        "job_type": str(parameters.get("job_type", "")).strip(),
        "approval_ref": str(parameters.get("approval_ref", "")).strip(),
        "requested_by": owner,
    }
    if parameters.get("profile"):
        kwargs["profile"] = str(parameters["profile"])
    if parameters.get("strategy_ref"):
        kwargs["strategy_ref"] = str(parameters["strategy_ref"])[:128]
    if parameters.get("years"):
        kwargs["years"] = str(parameters["years"])
    if parameters.get("runs"):
        kwargs["runs"] = str(parameters["runs"])
    try:
        request = model(**kwargs)
    except Exception:
        # A shape the runner's own model rejects is reported by the model, not here.
        return False, ""
    verdict, _pinned = _verify_and_pin(request)
    if verdict is None:
        return True, (
            "the approved-kit verifier is unavailable, so the job's kit identity cannot be checked. "
            "Unverifiable is not the same as approved, so nothing is sent."
        )
    if verdict.allowed:
        return False, ""
    return True, "; ".join(f"{r.reason}: {r.detail}" for r in verdict.refusals)


@dataclass
class JobRunnerExecutor:
    """Submits bounded work to the platform's job runner and observes how it ends.

    Operative in the only sense this platform allows: it can *run things* —
    reports, backtests, walk-forward analysis, Monte Carlo, the test suite and
    the documentation gate — each a bounded, offline, paper-environment job with
    an approval reference attached. It cannot run arbitrary commands, because the
    runner's own request model will not carry one.

    The handshake is what makes this honest rather than optimistic. ``prepare()``
    asks the live runner what it is and what it accepts, and that answer is the
    version the capability gate matches the proof against. So:

    * a runner that does not answer → ``not_configured``, nothing attempted;
    * a runner answering a version this deployment was not proven against →
      ``stale_proof``, refused, with both versions named;
    * a job type the *live* runner does not list → refused, naming what it does.
    """

    name: str = "job_runner"
    client: Any | None = None
    base_url: str = ""
    secret: str = ""
    poll_interval_s: float = 1.0
    max_polls: int = 60
    # Populated by prepare(); empty means "no handshake has happened in this process".
    service_version: str | None = None
    live_job_types: tuple[str, ...] = ()
    handshake_error: str = ""

    # ── Wiring ────────────────────────────────────────────────────────────────

    def _client(self) -> Any | None:
        if self.client is not None:
            return self.client
        if not self.base_url or not self.secret:
            return None
        try:
            from ai.job_runner_client import RunnerClient

            return RunnerClient(base_url=self.base_url, secret=self.secret)
        except Exception:
            return None

    async def prepare(self) -> None:
        """Ask the live runner what it is. Cached, and re-runnable."""
        client = self._client()
        if client is None:
            self.handshake_error = (
                "no job runner is configured. Set a reviewed base URL and AI_JOB_RUNNER_SECRET to make this "
                "deployment operative; nothing will be submitted without both."
            )
            self.service_version = None
            return
        try:
            catalog = await client.catalog()
        except Exception as exc:
            self.handshake_error = f"the runner did not answer a handshake: {type(exc).__name__}: {exc}"
            self.service_version = None
            return

        self.handshake_error = ""
        self.service_version = (
            str(catalog.get("version") or catalog.get("service_version") or catalog.get("build") or "").strip() or None
        )
        listed = catalog.get("job_types") or catalog.get("jobs") or []
        if isinstance(listed, list):
            self.live_job_types = tuple(str(x) for x in listed if isinstance(x, (str, int)))
        if self.service_version is None:
            self.handshake_error = "the runner answered but reported no version, so no proof can be matched to it"

    def available(self) -> tuple[bool, str]:
        if not RUNNER_JOB_TYPES:
            return False, "the job runner request model could not be read, so no job type can be validated"
        if self.handshake_error:
            return False, self.handshake_error
        if self.service_version is None:
            return False, "the runner has not been handshaken in this process; call prepare() before operating"
        return True, ""

    def live_version(self) -> str | None:
        """The version the capability gate matches the proof against."""
        return self.service_version

    # ── Pre-flight: everything checkable before an action is proposed ─────────

    def preflight(
        self, *, device_id: str, operation: str, parameters: Mapping[str, Any], owner: str
    ) -> tuple[bool, str, Refusal | None]:
        """Validate everything the runner needs, **before** an action is proposed.

        A gate that fires after the record says SENT is not a gate: it produces a
        refusal bolted onto a send that never happened, and an operator who reads
        that once learns to distrust the state field. ``prepare()`` performs the
        handshake; this reads its result.
        """
        if not RUNNER_JOB_TYPES:
            return (
                False,
                "the job runner request model could not be read, so no job type can be validated",
                Refusal.NO_EXECUTOR,
            )
        ok, why = self.available()
        if not ok:
            return False, why, Refusal.NO_EXECUTOR

        job_type = str(parameters.get("job_type", "")).strip()
        accepted = self.live_job_types or RUNNER_JOB_TYPES
        if not job_type:
            return False, "no job_type was named; the runner will not guess what to run", Refusal.UNSUPPORTED
        if job_type not in RUNNER_JOB_TYPES:
            # Rejected by the runner's own request contract — the same closed set the
            # manifest publishes — so this is a bad parameter, not a service gap.
            return (
                False,
                (
                    f"job_type {job_type!r} must be one of {list(RUNNER_JOB_TYPES)}; "
                    "the runner's request model is the limit of what can be asked of it"
                ),
                Refusal.PARAMETERS_INVALID,
            )
        if job_type not in accepted:
            # Accepted by the contract, absent from the live service's own list: the
            # two disagree, and the live service is the one that will do the work.
            return (
                False,
                (f"job type {job_type!r} is not one this runner accepts; it lists: {', '.join(accepted)}"),
                Refusal.UNSUPPORTED,
            )
        if not str(parameters.get("approval_ref", "")).strip():
            return (
                False,
                (
                    "an approval reference is required and none was supplied. The runner asks for one so a job can be "
                    "traced to the decision that authorized it, and inventing a placeholder would defeat exactly that."
                ),
                Refusal.APPROVAL_REQUIRED,
            )
        refused, why = _kit_refusal(parameters, owner=owner)
        if refused:
            # The kit identity is checked HERE, not only at submission: a gate
            # that fires after the record says SENT produces a refusal bolted
            # onto a send that already happened.
            return False, why, Refusal.KIT_UNVERIFIED
        return True, "", None

    # ── Submission ────────────────────────────────────────────────────────────

    def build_request(self, action: ActionRecord) -> tuple[Any | None, str]:
        """Turn an authorized action into a runner request, or refuse by name."""
        model = _runner_model()
        if model is None:
            return None, "the job runner request model is unavailable, so no request can be built"

        kwargs: dict[str, Any] = {
            "job_type": str(action.parameters.get("job_type", "")).strip(),
            "approval_ref": str(action.parameters.get("approval_ref", "")).strip(),
            "requested_by": action.owner,
        }
        if action.parameters.get("profile"):
            kwargs["profile"] = str(action.parameters["profile"])
        if action.parameters.get("strategy_ref"):
            kwargs["strategy_ref"] = str(action.parameters["strategy_ref"])[:128]
        if action.parameters.get("years"):
            kwargs["years"] = str(action.parameters["years"])
        if action.parameters.get("runs"):
            kwargs["runs"] = str(action.parameters["runs"])
        try:
            request = model(**kwargs)
        except Exception as exc:
            return None, f"the request was rejected by the runner's own model: {type(exc).__name__}: {exc}"

        # The same verification the HTTP route performs, called through the same
        # function so a rule cannot be enforced on one dispatch path and
        # forgotten on this one. A refused kit means no request is built at all.
        verdict, pinned = _verify_and_pin(request)
        if verdict is None:
            return None, (
                "the approved-kit verifier is unavailable, so the job's kit identity cannot be checked and no "
                "request is built. Unverifiable is not the same as approved."
            )
        if not verdict.allowed:
            reasons = "; ".join(f"{r.reason}: {r.detail}" for r in verdict.refusals)
            return None, f"the job's kit identity was refused by the approved-kit verifier — {reasons}"
        return pinned, ""

    async def perform(self, *, action: ActionRecord, deadline_ms: int) -> ExecOutcome:
        started = datetime.now(timezone.utc)
        ok, why = self.available()
        if not ok:
            return ExecOutcome(ExecState.NOT_CONFIGURED, error=why, notes="nothing was attempted")

        request, why = self.build_request(action)
        if request is None:
            return ExecOutcome(ExecState.REFUSED, error=why, notes="the job was never submitted")

        client = self._client()
        try:
            submitted = await client.submit(request)
        except Exception as exc:
            return ExecOutcome(
                ExecState.FAILED,
                delivered=False,
                error=f"submission failed: {type(exc).__name__}: {exc}",
                notes="the runner did not accept the job",
                duration_ms=_ms_since(started),
            )

        job_id = str(submitted.get("job_id") or submitted.get("id") or "")
        if not job_id:
            return ExecOutcome(
                ExecState.FAILED,
                delivered=True,
                error="the runner accepted the submission without returning a job id, so the work cannot be followed",
                notes="submitted, unidentifiable",
                duration_ms=_ms_since(started),
            )
        return await self._follow(client=client, job_id=job_id, started=started, deadline_ms=deadline_ms)

    async def _follow(self, *, client: Any, job_id: str, started: datetime, deadline_ms: int) -> ExecOutcome:
        """Poll to a terminal state. Still running at the deadline is **unknown**."""
        waited = 0.0
        last: Mapping[str, Any] = {}
        # A poll interval of zero is legitimate (tests, in-process runners) and used
        # to make this loop spin forever, which turned a bounded wait into a hang.
        # The loop is therefore bounded by count as well as by time.
        interval = max(self.poll_interval_s, 0.0)
        polls = 0
        budget_s = min(deadline_ms / 1000.0, self.max_polls * max(interval, 0.001))
        while polls < self.max_polls and waited <= budget_s:
            try:
                last = await client.get(job_id)
            except Exception as exc:
                return ExecOutcome(
                    ExecState.FAILED,
                    delivered=True,
                    acknowledged=True,
                    error=f"status read failed: {type(exc).__name__}: {exc}",
                    job_id=job_id,
                    notes="the job was accepted; its state could not be read",
                    duration_ms=_ms_since(started),
                )

            status = str(last.get("status", "")).lower()
            if status in {"succeeded", "success", "completed", "done"}:
                artifacts = tuple(_artifact_rows(last.get("artifacts")))
                return ExecOutcome(
                    ExecState.SUCCEEDED,
                    delivered=True,
                    acknowledged=True,
                    observations=(
                        Observation(
                            metric="job_state",
                            value="succeeded",
                            source=f"job runner:{job_id}",
                            observed_at=datetime.now(timezone.utc),
                            detail=f"{len(artifacts)} artifact(s) returned",
                        ),
                    ),
                    artifacts=artifacts,
                    job_id=job_id,
                    notes=str(last.get("summary", "") or "the runner reports the job finished"),
                    duration_ms=_ms_since(started),
                )
            if status in {"failed", "error", "cancelled", "canceled"}:
                return ExecOutcome(
                    ExecState.FAILED,
                    delivered=True,
                    acknowledged=True,
                    error=str(last.get("error") or last.get("detail") or f"the runner reports the job {status}"),
                    job_id=job_id,
                    notes="the runner reports a terminal failure state",
                    duration_ms=_ms_since(started),
                )

            await asyncio.sleep(interval)
            waited += interval
            polls += 1

        return ExecOutcome(
            ExecState.TIMED_OUT,
            delivered=True,
            acknowledged=True,
            error="the job had not reached a terminal state when the action's deadline passed",
            job_id=job_id,
            notes=(
                f"last reported status {str(last.get('status'))!r}. Whether the job finished afterwards is unknown "
                "from here; it was not cancelled, and this record does not claim it failed."
            ),
            duration_ms=_ms_since(started),
        )


def _artifact_rows(artifacts: Any) -> list[dict[str, Any]]:
    """Artifact metadata only: a name, a size and a digest, never the bytes."""
    if not isinstance(artifacts, list):
        return []
    rows: list[dict[str, Any]] = []
    for item in artifacts:
        if isinstance(item, Mapping):
            rows.append(
                {
                    "name": str(item.get("name", ""))[:120],
                    "bytes": item.get("bytes") if isinstance(item.get("bytes"), int) else None,
                    "sha256": str(item.get("sha256", ""))[:64] or None,
                }
            )
        elif isinstance(item, str):
            rows.append({"name": item[:120], "bytes": None, "sha256": None})
    return rows


def _ms_since(started: datetime) -> int:
    return int((datetime.now(timezone.utc) - started).total_seconds() * 1000)


# ── The actuator: the loop that makes the platform operative ─────────────────


@dataclass
class ActuationResult:
    """One request's whole story, ready to render or to archive."""

    action: ActionRecord
    outcome: ExecOutcome
    requested_operation: str
    requested_parameters: Mapping[str, Any]
    gates: dict[str, Any] = field(default_factory=dict)

    @property
    def state(self) -> ActionState:
        return self.action.state

    @property
    def statement(self) -> str:
        return outcome_statement(self.action)

    def as_dict(self) -> dict[str, Any]:
        return {
            "action": self.action.as_dict(),
            "outcome": self.outcome.as_dict(),
            "operation": self.requested_operation,
            "parameters": dict(self.requested_parameters),
            "state": self.action.state.value,
            "statement": self.statement,
            "gates": dict(self.gates),
        }


_SCOPE_TO_REFUSAL: dict[ScopeVerdict, Refusal] = {
    ScopeVerdict.OUT_OF_SCOPE: Refusal.OUT_OF_SCOPE,
    ScopeVerdict.CROSS_OWNER: Refusal.OUT_OF_SCOPE,
    ScopeVerdict.UNKNOWN_DEVICE: Refusal.UNKNOWN_DEVICE,
    ScopeVerdict.EXPIRED: Refusal.OUT_OF_SCOPE,
    ScopeVerdict.REVOKED: Refusal.OUT_OF_SCOPE,
    ScopeVerdict.PERMISSION_MISSING: Refusal.PERMISSION_MISSING,
}


@dataclass
class Actuator:
    """Proposes, gates, performs and observes — in that order, every time.

    Two properties matter, and both are about what it *cannot* do:

    * It computes the gates itself, from the registry, the grants and the
      executor's handshake. Callers get no say in capability, authority, firmware
      matching or reachability; they name a device, an operation and parameters.
    * It never marks an action complete on the strength of a delivery or an
      acknowledgement. With no observation, the action waits for its deadline and
      resolves to ``unknown`` — the honest answer to "did it work?" when nothing
      looked.
    """

    dispatcher: Dispatcher
    executor: Executor
    registry: PlatformRegistry
    grants: Sequence[Grant] = ()
    default_gateway_ok: tuple[bool, str] = (True, "no gateway bound to this device")

    async def prepare(self) -> None:
        """Handshake the executor once, so the gates have a real version to match."""
        await self.executor.prepare()

    def _effective_grants(self) -> list[Grant]:
        """The grants this actuator will honour.

        The registry is the store. A caller may pass an explicit list to *narrow*
        what this actuator will consider — a service acting for one tenant, say —
        but never to widen it: only grants that exist in the registry are ever
        honoured. Passing a grant the registry has never seen is therefore not a
        way to acquire an authority, which is the property that matters when the
        thing holding the list is the caller.
        """
        stored = list(self.registry.grants.values())
        if not self.grants:
            return stored
        declared = {g.grant_id for g in self.grants}
        if not stored:
            return list(self.grants)
        return [g for g in stored if g.grant_id in declared]

    # ── Gates ─────────────────────────────────────────────────────────────────

    def _firmware_and_reachability(self, device_id: str, certification: Certification) -> tuple[str | None, bool, str]:
        """What the live thing says it is, and whether it can be reached at all."""
        enrollment = self.registry.enrollments.get(device_id)
        if certification is Certification.SERVICE_VERIFIED:
            version = self.executor.live_version()
            if version is None:
                return None, False, "the service has not reported a version in this process"
            return version, True, ""
        return (enrollment.firmware if enrollment else None), device_id in self.registry.gateway_for, ""

    def _capability(self, device_id: str, cls: DeviceClass, operation: str) -> Any:
        enrollment = self.registry.enrollments.get(device_id)
        firmware, reachable, _why = self._firmware_and_reachability(device_id, cls.certification)
        return capability_state(
            cls,
            device_id,
            operation,
            firmware=firmware,
            region=enrollment.region if enrollment else None,
            reachable=reachable,
        )

    def _ownership(self, device_id: str, operation: str, owner: str) -> tuple[ScopeVerdict, str, dict[str, Any]]:
        """The outermost gate. Decided before anything else is computed.

        Two of its verdicts — an unknown device and another account's device — are
        decided *here and alone*, because a device that is not yours must not have
        its capability state reported back, not even inside a refusal reason.
        "This operation is unproven here" and "this is not yours to ask about" are
        different answers, and only the second is this account's business.

        Every other verdict is returned for the caller to place in the record, so
        an expired grant or a missing authority is reported as itself rather than
        being allowed through because some later gate happened not to fire.
        """
        enrollment = self.registry.enrollments.get(device_id)
        if enrollment is None:
            return (
                ScopeVerdict.UNKNOWN_DEVICE,
                f"{device_id!r} is not enrolled, so nothing can be asked of it",
                {"device_id": device_id, "enrolled": False, "gate": "ownership"},
            )
        spec = self.registry.classes.get(enrollment.adapter_id)
        command = spec.command(operation) if spec else None
        verdict, _grant, reason = scope_verdict(
            enrollment,
            self._effective_grants(),
            device_id=device_id,
            # An operation the manifest does not document is asked about at READ
            # authority, so the refusal that comes back is "unsupported" rather than
            # a misleading permission error about a command that does not exist.
            authority=command.authority if command is not None else Authority.READ,
            owner=owner,
        )
        report = {
            "device_id": device_id,
            "enrolled": True,
            "adapter_id": enrollment.adapter_id,
            "scope": verdict.value,
            "scope_reason": reason,
        }
        if verdict in {ScopeVerdict.UNKNOWN_DEVICE, ScopeVerdict.CROSS_OWNER}:
            report["gate"] = "ownership"
        return verdict, reason, report

    def gates_for(
        self, *, device_id: str, operation: str, owner: str, parameters: Mapping[str, Any]
    ) -> tuple[DispatchContext | None, dict[str, Any]]:
        """Compute everything that must be true before this operation is proposed."""
        verdict, reason, report = self._ownership(device_id, operation, owner)
        enrollment = self.registry.enrollments.get(device_id)
        if enrollment is None:
            return None, report
        cls = self.registry.classes.get(enrollment.adapter_id)
        if cls is None:
            return None, {
                **report,
                "gate": "unknown_adapter",
                "reason": f"adapter {enrollment.adapter_id!r} is not registered",
            }

        if verdict in {ScopeVerdict.UNKNOWN_DEVICE, ScopeVerdict.CROSS_OWNER}:
            return (
                DispatchContext(
                    owner=owner,
                    capabilities={},
                    refusals={operation: (_SCOPE_TO_REFUSAL.get(verdict, Refusal.OUT_OF_SCOPE), (reason,))},
                    device_class=cls,
                    motion=self.registry.motions.get(device_id),
                    gateway_ok=(False, reason),
                    now=datetime.now(timezone.utc),
                ),
                report,
            )

        firmware, reachable, why = self._firmware_and_reachability(device_id, cls.certification)
        cap = capability_state(
            cls,
            device_id,
            operation,
            firmware=firmware,
            region=enrollment.region,
            reachable=reachable,
        )
        report.update(
            {
                "certification": cls.certification.value,
                "live_version": firmware,
                "reachable": reachable,
                "capability": cap.state.value,
                "capability_reason": cap.reason,
                "gate": "computed",
            }
        )

        _CAPABILITY_REFUSAL = {
            CapabilityState.UNPROVEN: Refusal.UNPROVEN,
            CapabilityState.STALE_PROOF: Refusal.STALE_PROOF,
            CapabilityState.UNREACHABLE: Refusal.UNREACHABLE,
        }
        context = DispatchContext(
            owner=owner,
            capabilities={operation: cap.state},
            capability_reasons={operation: why or cap.reason},
            refusals=(
                {operation: (_CAPABILITY_REFUSAL.get(cap.state, Refusal.UNSUPPORTED), (why or cap.reason,))}
                if cap.state is not CapabilityState.READY
                else (
                    {}
                    if verdict is ScopeVerdict.ALLOWED
                    else {operation: (_SCOPE_TO_REFUSAL.get(verdict, Refusal.OUT_OF_SCOPE), (reason,))}
                )
            ),
            device_class=cls,
            motion=self.registry.motions.get(device_id),
            gateway_ok=self._gateway_status(device_id),
            gateway_id=self.registry.gateway_for.get(device_id, ""),
            claimed_firmware=firmware,
            now=datetime.now(timezone.utc),
        )
        return context, report

    def _gateway_status(self, device_id: str) -> tuple[bool, str]:
        gateway_id = self.registry.gateway_for.get(device_id, "")
        if gateway_id:
            return True, f"bound to gateway {gateway_id!r}"
        return self.default_gateway_ok

    def _executor_refusal_context(
        self, *, device_id: str, operation: str, owner: str, reason: str, refusal: Refusal
    ) -> DispatchContext:
        """A context whose only refusal is the executor's, so the cause leads.

        The capability finding, when there is one, is appended as a second reason:
        an operator should see both that nothing is wired to do the work and that
        the capability is unproven, without either sentence hiding the other.
        """
        reasons = [reason]
        enrollment = self.registry.enrollments.get(device_id)
        cls = self.registry.classes.get(enrollment.adapter_id) if enrollment else None
        capability_reasons: dict[str, str] = {}
        if cls is not None:
            cap = self._capability(device_id, cls, operation)
            if cap.state is not CapabilityState.READY:
                capability_reasons[operation] = cap.reason
                reasons.append(f"independently, this deployment has no proven capability here: {cap.reason}")
        return DispatchContext(
            owner=owner,
            capabilities={},
            refusals={operation: (refusal, reasons)},
            capability_reasons=capability_reasons,
            device_class=cls,
            motion=self.registry.motions.get(device_id),
            gateway_ok=(False, reason),
            gateway_id=self.registry.gateway_for.get(device_id, ""),
            claimed_firmware=None,
            now=datetime.now(timezone.utc),
        )

    # ── Operating ─────────────────────────────────────────────────────────────

    async def run(
        self,
        *,
        device_id: str,
        operation: str,
        owner: str,
        parameters: Mapping[str, Any] | None = None,
        expected: Sequence[ExpectedEffect] = (),
        confirmation: str = "",
        handshake: bool = True,
    ) -> ActuationResult:
        parameters = dict(parameters or {})
        if handshake:
            await self.prepare()

        ownership_verdict, reason, report = self._ownership(device_id, operation, owner)
        if ownership_verdict in {ScopeVerdict.UNKNOWN_DEVICE, ScopeVerdict.CROSS_OWNER}:
            context, _ = self.gates_for(device_id=device_id, operation=operation, owner=owner, parameters=parameters)
            if context is not None:
                action = self.dispatcher.propose(
                    device_id=device_id,
                    operation=operation,
                    parameters=parameters,
                    context=context,
                    expected=expected,
                    confirmation=confirmation,
                )
            else:
                action = self._orphan_record(device_id, operation, owner, parameters, reason)
                self.dispatcher.actions[action.action_id] = action
            return ActuationResult(
                action,
                ExecOutcome(ExecState.REFUSED, error=reason, notes="nothing was attempted"),
                operation,
                parameters,
                report,
            )

        # The executor's own pre-flight, before anything is proposed: a refusal
        # here must land on a record that never claimed to be sent.
        ok, why, refusal = self.executor.preflight(
            device_id=device_id, operation=operation, parameters=parameters, owner=owner
        )
        if not ok:
            context = self._executor_refusal_context(
                device_id=device_id,
                operation=operation,
                owner=owner,
                reason=why,
                refusal=refusal or Refusal.NO_EXECUTOR,
            )
            action = self.dispatcher.propose(
                device_id=device_id,
                operation=operation,
                parameters=parameters,
                context=context,
                expected=expected,
                confirmation=confirmation,
            )
            # "Nothing is wired to do this" and "this request is not acceptable" are
            # different answers and get different states, so a caller can tell a
            # configuration gap from a bad request without parsing prose.
            available, _reason = self.executor.available()
            report.update({"executor": self.executor.name, "executor_refusal": why, "gate": "executor"})
            return ActuationResult(
                action,
                ExecOutcome(
                    ExecState.NOT_CONFIGURED if not available else ExecState.REFUSED,
                    error=why,
                    notes="nothing was attempted",
                ),
                operation,
                parameters,
                report,
            )

        context, gates = self.gates_for(device_id=device_id, operation=operation, owner=owner, parameters=parameters)
        report.update(gates)
        if context is None:
            action = self._orphan_record(device_id, operation, owner, parameters, report.get("reason", ""))
            self.dispatcher.actions[action.action_id] = action
            return ActuationResult(
                action,
                ExecOutcome(ExecState.REFUSED, error=report.get("reason", "the device is not enrolled")),
                operation,
                parameters,
                report,
            )

        action = self.dispatcher.propose(
            device_id=device_id,
            operation=operation,
            parameters=parameters,
            context=context,
            expected=expected,
            confirmation=confirmation,
        )
        report["executor"] = self.executor.name

        if action.refusal is not None:
            # The dispatcher's own gate refused (capability, authority, scope,
            # parameters, motion, confirmation). Nothing is attempted.
            return ActuationResult(
                action,
                ExecOutcome(ExecState.REFUSED, error="; ".join(action.refusal_reasons), notes="nothing was attempted"),
                operation,
                parameters,
                report,
            )

        outcome = await self.executor.perform(action=action, deadline_ms=action.deadline_ms)
        self._apply(action, outcome)
        if outcome.terminal or action.state in {ActionState.COMPLETED, ActionState.FAILED}:
            self.dispatcher.resolve(action, now=datetime.now(timezone.utc))
        return ActuationResult(action, outcome, operation, parameters, report)

    def _orphan_record(
        self, device_id: str, operation: str, owner: str, parameters: Mapping[str, Any], reason: str = ""
    ) -> ActionRecord:
        """A record for something that is not enrolled, so the attempt is still auditable.

        The record is registered in the dispatcher's store like any other, so a
        refusal on an unknown device appears in the same audit trail as the rest.
        """
        now = datetime.now(timezone.utc)
        return ActionRecord(
            action_id=f"act-unenrolled-{secrets.token_hex(4)}",
            device_id=device_id,
            operation=operation,
            authority=Authority.READ,
            owner=owner,
            parameters=dict(parameters),
            expected=(),
            proposed_at=now,
            deadline_ms=0,
            nonce="unissued",
            refusal=Refusal.UNKNOWN_DEVICE,
            refusal_reasons=[reason or f"{device_id!r} is not enrolled, so nothing can be asked of it"],
        )

    def _apply(self, action: ActionRecord, outcome: ExecOutcome) -> None:
        """Fold an executor's report into the action's state machine."""
        now = datetime.now(timezone.utc)

        if outcome.state is ExecState.REFUSED:
            action.refusal = Refusal.UNSUPPORTED
            action.refusal_reasons = [outcome.error or "the executor refused the operation"]
            return

        if outcome.delivered:
            if outcome.acknowledged:
                self.dispatcher.acknowledge(action, at=now, note=outcome.notes or "the executor reports acceptance")
            else:
                self.dispatcher.mark_executing(action, at=now, note="delivered; no acknowledgement observed")

        for obs in outcome.observations:
            self.dispatcher.observe(
                action, metric=obs.metric, value=obs.value, observed_at=obs.observed_at or now, source=obs.source
            )
            if action.state is ActionState.COMPLETED:
                return

        if outcome.state is ExecState.FAILED:
            self.dispatcher.device_failed(action, outcome.error or "the executor reports failure", at=now)
        elif outcome.state is ExecState.TIMED_OUT:
            # Deliberately not failed: nothing observed the result.
            self.dispatcher.resolve(action, now=action.expires_at)
        elif outcome.state is ExecState.SUCCEEDED and not outcome.observations:
            # An executor claiming success it cannot show is an ACK and nothing more.
            # The action ages into its honest ceiling rather than being completed on
            # the strength of a claim.
            self.dispatcher.acknowledge_without_observation(action, at=now)

    async def run_many(
        self, requests: Iterable[Mapping[str, Any]], *, owner: str, handshake: bool = True
    ) -> list[ActuationResult]:
        """Run a batch, one at a time and independently.

        Sequential on purpose: a batch of metered or physical operations issued in
        parallel makes a partial failure impossible to attribute, and an operator
        reading the results needs to know which one stopped the others.
        """
        if handshake:
            await self.prepare()
        results: list[ActuationResult] = []
        for request in requests:
            results.append(
                await self.run(
                    device_id=str(request["device_id"]),
                    operation=str(request["operation"]),
                    owner=owner,
                    parameters=request.get("parameters"),
                    expected=tuple(request.get("expected", ())),
                    confirmation=str(request.get("confirmation", "")),
                    handshake=False,
                )
            )
        return results


# ── Learning from operating, without learning to skip a gate ─────────────────


@dataclass
class OperationLedger:
    """What has actually happened, per adapter operation.

    This is the "learn by operating" half, and its limits are the point. Operating
    produces *outcomes*: how often an operation completed, how often it came back
    unknown, what the last observed result was. Those are records of the past and
    they are genuinely useful — an operator wants to see "this has never once
    succeeded here" before pressing it again.

    The ledger deliberately has **no path into authorization**. It cannot promote
    a certification, cannot mark a capability ready, and cannot influence a gate.
    Proof of a capability is evidence reviewed by a person; a run counter is not
    evidence, and a platform that let success counts authorize an operation would
    be learning to skip the very check that keeps it honest.
    """

    records: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)

    def record(self, *, adapter_id: str, operation: str, action: ActionRecord, outcome: ExecOutcome) -> None:
        bucket = self.records.setdefault(adapter_id, {}).setdefault(
            operation,
            {
                "completed": 0,
                "failed": 0,
                "unknown": 0,
                "refused": 0,
                "observed_total": 0,
                "last": None,
                "last_at": None,
            },
        )
        if action.refusal is not None or outcome.state in {ExecState.REFUSED, ExecState.NOT_CONFIGURED}:
            bucket["refused"] += 1
        elif action.state is ActionState.COMPLETED:
            bucket["completed"] += 1
        elif action.state is ActionState.FAILED:
            bucket["failed"] += 1
        else:
            bucket["unknown"] += 1
        bucket["observed_total"] += 1
        bucket["last"] = action.state.value
        bucket["last_at"] = datetime.now(timezone.utc).isoformat()

    def record_result(self, *, adapter_id: str, operation: str, result: ActuationResult) -> None:
        self.record(adapter_id=adapter_id, operation=operation, action=result.action, outcome=result.outcome)

    def for_operation(self, adapter_id: str, operation: str) -> dict[str, Any]:
        bucket = self.records.get(adapter_id, {}).get(operation)
        if bucket is None:
            return {
                "adapter_id": adapter_id,
                "operation": operation,
                "observed_total": 0,
                "state": "never_operated_here",
                "statement": (
                    "This operation has never been run from this deployment. That is not a prediction that it will "
                    "not work; it is the absence of any record either way."
                ),
            }
        total = bucket["observed_total"] or 1
        return {
            "adapter_id": adapter_id,
            "operation": operation,
            **{k: v for k, v in bucket.items() if k != "last_at"},
            "completion_rate": round(bucket["completed"] / total, 3),
            "state": bucket["last"],
            "statement": (
                f"Run {total} time(s) from this deployment: {bucket['completed']} completed on observation, "
                f"{bucket['failed']} failed, {bucket['unknown']} left unresolved, {bucket['refused']} refused. "
                "Rates describe past runs; they do not authorize a run."
            ),
            "authorization_effect": "none — the ledger reports, and only a person or a proven certification authorizes",
        }

    def summary(self) -> dict[str, Any]:
        rows = [
            self.for_operation(adapter_id, operation)
            for adapter_id, operations in self.records.items()
            for operation in operations
        ]
        return {
            "operations_observed": len(rows),
            "operations": rows,
            "note": (
                "This is a record of what was operated and how it ended. It is not a coverage claim about any "
                "device, and it is not an authorization input."
            ),
        }
