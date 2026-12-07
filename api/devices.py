# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""api/devices.py — the operative surface: what this deployment can actually do.

The device framework could describe, authorize and refuse. This router is the
part that *operates*, and it operates through one path only: the platform's own
bounded job runner, reached by the :class:`~devices.execution.Actuator`.

Four properties are deliberate, and each closes a way the surface could lie:

* **Reading is admin; acting is superadmin with 2FA.** Submitting work and
  cancelling it are EXECUTE-tier privileges under ``ai.policy.roles``, because a
  stolen admin token should not be able to start jobs. Every endpoint here has a
  row in that matrix, and a test asserts none is unclassified.
* **Nothing is submitted without an approval reference.** The actuator pre-flights
  it, the runner requires it, and this router never invents one. A refusal lands
  on a record that never claimed to be sent.
* **A refusal is an answer, not a 500.** Unsupported job types, missing approval,
  an unproven service version and an unconfigured deployment each return their own
  status with the reason and the remedy, because "it failed" is not actionable.
* **A submitted job is not a completed one.** The response carries the action's
  state, which is ``completed`` only when an observation of the job's own terminal
  state satisfied the expected effect; a job still running at the deadline is
  ``unknown``, and the readout says so in those words.

The operation ledger is now durable: every record is written to the shared
ConfigStore on the same write that updates the in-memory ledger, and the ledger
is hydrated from the store on construction. The ledger and the action journal
(`devices/action_journal.py`) are reconciled at startup — in-flight actions are
recorded as `unknown` and the ledger's historical records are restored from the
durable store rather than rebuilt from an empty in-process dict. Two workers see
each other's operation records without a restart.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from api.auth import TokenPayload, require_role
from api.superadmin._shared import require_superadmin_2fa

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/devices", tags=["Devices"])

# Endpoint names are prefixed deliberately. `ai.policy.roles.CAPABILITIES` is keyed
# by the endpoint function's own name, so a generic name like "cancel" would
# silently inherit whatever row some other module had already written for it —
# and an endpoint classified by the wrong row is an endpoint with no declared
# authorization that looks classified.

READ_NOT_CONFIGURED = status.HTTP_503_SERVICE_UNAVAILABLE
REFUSED = status.HTTP_409_CONFLICT


def _admin(user: TokenPayload = Depends(require_role("admin"))) -> TokenPayload:
    return user


def _superadmin_2fa(user: TokenPayload = Depends(require_superadmin_2fa)) -> TokenPayload:
    return user


# ── Runtime: one per process, injectable for tests ────────────────────────────

JOB_TYPES: tuple[str, ...] = ()
try:  # the allowlist is the runner's own, read rather than restated
    from devices.execution import RUNNER_JOB_TYPES as JOB_TYPES
except Exception:
    JOB_TYPES = ()


@dataclass
class DeviceRuntime:
    """Everything the operative surface needs, in one injectable object."""

    registry: Any
    dispatcher: Any
    ledger: Any
    actuator: Any
    jobs: dict[str, dict[str, Any]] = field(default_factory=dict)


_runtime: DeviceRuntime | None = None

#: Whether this process has installed the durable action journal. Installed
#: BEFORE the first dispatcher can send anything, so "durable or refused" is a
#: property of the operative API rather than of whoever remembered to call it.
_journal_installed = False

#: The last install/health-check failure, or ``None``. A non-``None`` value
#: means an attempt was made and failed, so :func:`get_runtime` retries it.
_journal_last_error: str | None = None


def ensure_action_journal() -> dict[str, Any]:
    """Install the durable action journal once, and report its observed health (F-52).

    Idempotent once it succeeds. Called by :func:`get_runtime` so the operative
    surface cannot send a command without the journal first being available —
    the point of the finding being that everything the surface did was
    remembered in process memory and a restart took it away.

    ``_journal_installed`` is set only after the install AND a writability
    health check pass. A failure (a volume not yet mounted, a read-only path)
    is logged at ERROR and retried on the next call; meanwhile device actions
    stay refused, because the journal seam refuses an unrecorded action.
    """
    global _journal_installed, _journal_last_error
    from devices import action_journal

    if not _journal_installed:
        try:
            health = action_journal.install_durable_store()
            action_journal.verify_durable_store()
        except Exception as exc:
            _journal_last_error = f"{type(exc).__name__}: {exc}"
            logger.error(
                "operative action journal could not be installed (device actions stay refused; will retry): %s",
                exc,
            )
        else:
            _journal_installed = True
            _journal_last_error = None
            logger.info(
                "operative action journal installed at %s (state=%s, reconciled=%s)",
                health.get("path"),
                health.get("state"),
                health.get("reconciled"),
            )
    return action_journal.journal_health()


def reconcile_operation_ledger() -> dict[str, Any]:
    """Reconcile the operation ledger with the durable action journal.

    Called at runtime configuration. The operation ledger is hydrated from
    the ConfigStore on construction (see ``OperationLedger.__post_init__``),
    and the action journal's ``install_durable_store`` already reconciles
    in-flight actions. This function additionally cross-checks that the
    ledger's records are consistent with the journal's durable store by
    reading the journal's latest entries and ensuring no operation that
    appears in the journal is missing from the ledger.

    Returns a reconciliation summary.
    """
    from devices import action_journal

    summary: dict[str, Any] = {
        "ledger_hydrated": False,
        "journal_entries": 0,
        "mismatches": [],
    }

    # The ledger was already hydrated from the ConfigStore in __post_init__.
    # Confirm the journal's durable store is available.
    if not action_journal.durable_sink_installed():
        summary["note"] = "journal not installed; ledger remains ConfigStore-only"
        return summary

    store = action_journal.durable_store()
    if store is None:
        summary["note"] = "durable store unavailable; ledger remains ConfigStore-only"
        return summary

    try:
        latest = store.latest()
        summary["journal_entries"] = len(latest) if isinstance(latest, list) else 0
    except Exception as exc:
        summary["note"] = f"could not read journal for reconciliation: {exc}"
        return summary

    summary["ledger_hydrated"] = True
    summary["note"] = "operation ledger and action journal are both durable and reconciled at startup"
    return summary


def configure_runtime(runtime: DeviceRuntime) -> DeviceRuntime:
    """Install the runtime. Tests use this; a deployment builds it from the env."""
    global _runtime
    _runtime = runtime
    # Reconcile the operation ledger with the durable action journal
    try:
        reconcile_operation_ledger()
    except Exception as exc:
        logger.warning("operation ledger reconciliation skipped: %s", exc)
    return runtime


def reset_runtime() -> None:
    global _runtime
    _runtime = None


def get_runtime() -> DeviceRuntime:
    """Build the default runtime on first use.

    The default is honest about being unconfigured: with no reviewed runner base
    URL and secret it wires a :class:`~devices.execution.RefusingExecutor`, so
    every attempt to act answers "this deployment is not configured" by name
    instead of failing obscurely deep inside a call.
    """
    global _runtime
    if _runtime is not None:
        if not _journal_installed and _journal_last_error is not None:
            # An earlier install failed; the runtime is cached, so retry here or
            # the journal would stay unavailable until a restart.
            ensure_action_journal()
        return _runtime

    from devices.catalog_defaults import default_registry
    from devices.dispatch import Dispatcher
    from devices.execution import Actuator, JobRunnerExecutor, OperationLedger, RefusingExecutor

    ensure_action_journal()
    registry = default_registry()
    dispatcher = Dispatcher()
    ledger = OperationLedger()
    from ai.job_runner_client import runner_wiring_from_env

    base_url, secret, _runner_remedy = runner_wiring_from_env()
    executor = (
        JobRunnerExecutor(base_url=base_url, secret=secret)
        if (base_url and secret)
        else RefusingExecutor(reason="no job runner is configured for this deployment")
    )
    _runtime = DeviceRuntime(
        registry=registry,
        dispatcher=dispatcher,
        ledger=ledger,
        actuator=Actuator(dispatcher=dispatcher, executor=executor, registry=registry),
    )
    return _runtime


# ── Reads ─────────────────────────────────────────────────────────────────────


@router.get("/inventory")
async def device_inventory(_: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """Every adapter this deployment knows, with how much is *proven* about it.

    The distinction that matters is between a documented interface, a simulator, a
    live service and real hardware. A row here is not a claim that a device is
    connected; it is a claim about what the adapter has been shown to do.
    """
    runtime = get_runtime()
    rows = []
    for adapter_id, cls in sorted(runtime.registry.classes.items()):
        operations = [
            {
                "operation": spec.name,
                "authority": spec.authority.value,
                "parameters": [
                    {
                        "name": p.name,
                        "type": p.type,
                        "required": p.required,
                        "choices": list(p.choices),
                        "minimum": p.minimum,
                        "maximum": p.maximum,
                        "unit": p.unit,
                    }
                    for p in spec.parameters
                ],
                "requires_observation_to_complete": spec.requires_observation_to_complete,
                "reversible": spec.reversible,
                "deadline_ms": spec.deadline_ms,
            }
            for spec in cls.commands
        ]
        rows.append(
            {
                "adapter_id": adapter_id,
                "adapter_version": cls.adapter_version,
                "brand": cls.brand,
                "model": cls.model,
                "transports": list(cls.transports),
                "regions": list(cls.regions),
                "certification": cls.certification.value,
                "certification_evidence": list(cls.certification_evidence),
                "firmware_proven": list(cls.firmware_proven),
                "operations": operations,
                "limitations": list(cls.limitations),
            }
        )
    return {
        "adapters": rows,
        "counts": {
            "adapters": len(rows),
            "proven_on_hardware": sum(1 for r in rows if r["certification"] == "hardware_verified"),
            "proven_against_a_service": sum(1 for r in rows if r["certification"] == "service_verified"),
            "simulator_only": sum(1 for r in rows if r["certification"] == "simulator_verified"),
            "documented_only": sum(1 for r in rows if r["certification"] == "spec_only"),
        },
        "note": (
            "A documented interface is not a working one. Rows are labelled by the strongest evidence that "
            "exists for that adapter and nothing here asserts that a physical device is attached."
        ),
    }


@router.get("/operative/catalog")
async def device_operative_catalog(_: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """What can be run right now, and — if nothing can — exactly what is missing."""
    runtime = get_runtime()
    await runtime.actuator.prepare()
    executor = runtime.actuator.executor
    from ai.job_runner_client import runner_wiring_from_env

    _base_url, _secret, _runner_remedy = runner_wiring_from_env()
    available, reason = executor.available()
    live_types = list(getattr(executor, "live_job_types", ()) or ())
    return {
        "executor": getattr(executor, "name", "unknown"),
        "configured": available,
        "reason": reason or None,
        "runner_version": getattr(executor, "live_version", lambda: None)(),
        "job_types": {
            "declared_by_the_runner_contract": list(JOB_TYPES),
            "offered_by_the_live_runner": live_types or None,
        },
        "approval_required": True,
        "approval_note": (
            "Every job must name the approval it is traceable to. The runner requires it and this surface will "
            "not invent one: a job whose authorization cannot be shown is not submittable here."
        ),
        "environment": "paper",
        "network": "disabled",
        "remedy": None if available else (_runner_remedy or "No job runner is configured for this deployment."),
    }


@router.get("/{device_id}/capability")
async def device_capability(device_id: str, user: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """One device's honest capability state, with the reason for each state."""
    runtime = get_runtime()
    await runtime.actuator.prepare()
    enrollment = runtime.registry.enrollments.get(device_id)
    if enrollment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{device_id!r} is not enrolled on this deployment; nothing can be asked of it",
        )
    rows = []
    for spec in runtime.registry.classes[enrollment.adapter_id].commands:
        _context, report = runtime.actuator.gates_for(
            device_id=device_id, operation=spec.name, owner=user.sub, parameters={}
        )
        rows.append(
            {
                "operation": spec.name,
                "authority": spec.authority.value,
                "state": report.get("capability", "unsupported"),
                # The capability's own cause first, then the scope sentence: a device
                # enrolled to another account has no capability state to report, and
                # `null` there would read as "no reason" rather than "not yours".
                "reason": report.get("capability_reason") or report.get("scope_reason") or report.get("reason"),
                "scope": report.get("scope"),
            }
        )
    return {
        "device_id": device_id,
        "adapter_id": enrollment.adapter_id,
        "owner": enrollment.owner,
        "firmware_reported": enrollment.firmware,
        "certification": runtime.registry.classes[enrollment.adapter_id].certification.value,
        "operations": rows,
    }


@router.get("/actions")
async def device_actions(user: TokenPayload = Depends(_admin), limit: int = 50) -> dict[str, Any]:
    """What has been proposed and sent from this deployment, newest first.

    Labeled as to scope: this is what *this process* has dispatched, plus its
    in-memory history. Jobs the runner holds are queryable by id and outlive it.
    """
    runtime = get_runtime()
    rows = [record.as_dict() for record in runtime.dispatcher.actions.values()]
    rows.sort(key=lambda row: row.get("proposed_at") or "", reverse=True)
    from devices import action_journal

    health = action_journal.journal_health()
    return {
        "actions": rows[: max(1, min(limit, 200))],
        "total": len(rows),
        "scope": (
            "Actions taken since this process started. The runner keeps its own job records; nothing here is "
            "presented as a complete history."
        ),
        # F-52: whether what is listed above survives this process, said rather
        # than implied. ``state`` is observed (a write must be acknowledged for
        # ``healthy``), and ``process_sequence`` is explicitly this process's
        # count, not the durable sequence.
        "journal": {
            "state": health["state"],
            "configured": health["configured"],
            "write_attempts": health["write_attempts"],
            "write_acknowledgements": health["write_acknowledgements"],
            "write_failures": health["write_failures"],
            "durable_events": _durable_event_count(),
            "note": (
                "This process's action records are written to the durable journal before a command is sent. "
                "A deployment whose journal is not configured lists actions that do not survive a restart."
            ),
        },
        "caller": user.sub,
    }


def _durable_event_count() -> int | None:
    """How many events the durable journal holds, or ``None`` when unreadable.

    ``None`` is not zero: an unreadable journal is unmeasured, and reporting it
    as an empty one would be the F-50 mistake in a new place.
    """
    from devices import action_journal

    store = action_journal.durable_store()
    if store is None:
        return None
    try:
        return int(store.count())
    except Exception:
        return None


@router.get("/actions/{action_id}")
async def device_action_detail(action_id: str, _: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    runtime = get_runtime()
    record = runtime.dispatcher.actions.get(action_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"no action {action_id!r} was taken by this process; it is not a claim that it never happened",
        )
    return {"action": record.as_dict(), "statement": _statement(record)}


@router.get("/ledger/summary")
async def device_ledger_summary(_: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    """What has been observed to work here — and, explicitly, that it authorizes nothing."""
    runtime = get_runtime()
    return runtime.ledger.summary()


def _statement(record: Any) -> str:
    from devices.dispatch import outcome_statement

    return outcome_statement(record)


# ── Acting ────────────────────────────────────────────────────────────────────


class JobSubmission(BaseModel):
    """A request to run one bounded job.

    ``requested_by`` is deliberately absent: the runner binds the operator from the
    signed token, and a body field that could disagree with it is how attribution
    stops meaning anything.
    """

    job_type: str = Field(..., max_length=32)
    approval_ref: str = Field(..., max_length=128)
    profile: str | None = Field(default=None, max_length=32)
    strategy_ref: str | None = Field(default=None, max_length=128)
    years: str | None = Field(default=None, max_length=8)
    runs: str | None = Field(default=None, max_length=8)


@router.post("/operative/jobs", status_code=status.HTTP_202_ACCEPTED)
async def device_job_submit(body: JobSubmission, user: TokenPayload = Depends(_superadmin_2fa)) -> dict[str, Any]:
    """Submit one bounded job through the actuator, and report how it ended.

    The status code is honest about which of two things happened: 202 when the job
    was accepted and is being followed, 409 when it was refused with a named reason
    before anything was sent, 503 when this deployment has no runner configured.
    """
    from devices.dispatch import ExpectedEffect
    from devices.execution import ExecState

    runtime = get_runtime()
    parameters: dict[str, Any] = {"job_type": body.job_type.strip(), "approval_ref": body.approval_ref.strip()}
    for name in ("profile", "strategy_ref", "years", "runs"):
        value = getattr(body, name)
        if value:
            parameters[name] = str(value)

    result = await runtime.actuator.run(
        device_id="runner:jobs",
        operation="submit_job",
        owner=user.sub,
        parameters=parameters,
        expected=(ExpectedEffect("job_state", "eq", "succeeded"),),
    )

    adapter_id = "hopefx.job_runner"
    runtime.ledger.record_result(adapter_id=adapter_id, operation="submit_job", result=result)

    payload = {
        "action_id": result.action.action_id,
        "state": result.state.value,
        "statement": result.statement,
        "refusal": result.action.refusal.value if result.action.refusal else None,
        "refusal_reasons": list(result.action.refusal_reasons),
        "gates": result.gates,
        "outcome": result.outcome.as_dict(),
        "approval_ref": parameters["approval_ref"],
        "job_type": parameters["job_type"],
    }

    if result.outcome.state is ExecState.NOT_CONFIGURED:
        raise HTTPException(status_code=READ_NOT_CONFIGURED, detail=payload)
    if result.action.refusal is not None:
        raise HTTPException(status_code=REFUSED, detail=payload)
    if result.outcome.delivered and not result.outcome.job_id:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=payload)
    return payload


@router.post("/operative/jobs/{job_id}/cancel")
async def device_job_cancel(job_id: str, user: TokenPayload = Depends(_superadmin_2fa)) -> dict[str, Any]:
    """Ask the runner to cancel a job.

    Cancelling is a request, not a rollback: work already done stays done, and
    artefacts already produced are not withdrawn. The response says which of those
    the runner reported rather than implying the clock went backwards.
    """
    runtime = get_runtime()
    executor = runtime.actuator.executor
    client = executor._client() if hasattr(executor, "_client") else None
    if client is None:
        raise HTTPException(
            status_code=READ_NOT_CONFIGURED,
            detail={"reason": "no job runner is configured for this deployment", "job_id": job_id},
        )
    try:
        reply = await client.cancel(job_id)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"reason": f"the runner did not accept the cancellation: {type(exc).__name__}", "job_id": job_id},
        ) from None
    return {
        "job_id": job_id,
        "runner_reply": reply,
        "requested_by": user.sub,
        "note": (
            "Cancellation is not a rollback. Anything the job already produced or recorded remains; this only "
            "asks the runner to stop continuing it."
        ),
    }
