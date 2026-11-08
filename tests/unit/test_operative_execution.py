# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
tests/unit/test_operative_execution.py
======================================

The platform does work, and the record says what actually happened.

The framework up to this point could describe, authorize and refuse; this is the
layer that *operates*, and the property it must not lose while doing so is the
one that makes an operative platform trustworthy:

    an action is complete when something observed the result, not when a
    submission was accepted.

What is exercised here, in the order the failures would hurt:

1. **The operative path runs.** A job is submitted to the runner contract, its
   terminal state is observed, and the action completes *because of that
   observation* — asserted by checking the completing observation names the job.
2. **The actuator computes its own gates.** Callers name a device, an operation
   and parameters; capability, version matching, scope and reachability are
   computed from the registry and the live handshake. A caller cannot pass a
   permissive context, because it is not given the chance.
3. **A runner that is not deployed refuses instead of pretending** — and the
   refusal lands on a record that never claimed to be sent.
4. **The allowlist cannot be widened.** Accepted job types come from the runner's
   own model; a type outside it is refused, naming the set.
5. **Approval is not optional and is never invented.**
6. **A job still running at the deadline is ``unknown``, not ``failed``.**
7. **Learning from operating does not become authority.** The ledger records
   outcomes, cannot promote a certification, and says so in its own output.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from devices.authority import Enrollment, Grant, default_expiry
from devices.catalog_defaults import default_registry, job_runner_class, simulator_light
from devices.dispatch import ActionState, Dispatcher, ExpectedEffect, Refusal
from devices.execution import (
    Actuator,
    ExecOutcome,
    ExecState,
    FunctionExecutor,
    JobRunnerExecutor,
    Observation,
    OperationLedger,
    RUNNER_JOB_TYPES,
    RefusingExecutor,
)
from devices.manifest import Authority, CapabilityState
from devices.registry import PlatformRegistry
from devices.simulator import SimBehaviour, make_simulated_registry_entry

NOW = datetime(2026, 10, 13, 12, 0, tzinfo=timezone.utc)
LIGHT_ID = "kitchen:light"
RUNNER_ID = "runner:jobs"
RUNNER_VERSION = "hopefx-job-runner/1.0"

ALL_AUTHORITY = frozenset({Authority.READ, Authority.CONTROL, Authority.SENSITIVE, Authority.MOTION})


def _registry_with(
    *, light_firmware: str = "sim-1.0", runner_reachable: bool = True, authority: Authority = Authority.MOTION
) -> PlatformRegistry:
    registry = default_registry()
    for device_id, cls, firmware in (
        (LIGHT_ID, simulator_light(), light_firmware),
        (RUNNER_ID, job_runner_class(), None),  # a service reports its version at handshake time
    ):
        registry.enroll(
            Enrollment(
                device_id=device_id,
                adapter_id=cls.adapter_id,
                owner="alice",
                fingerprint=f"fp-{device_id}",
                enrolled_at=NOW - timedelta(days=40),
                model=cls.model,
                firmware=firmware,
            )
        )
        registry.add_grant(
            Grant(
                grant_id=f"g-{device_id}",
                owner="alice",
                device_ids=(device_id,),
                permissions=frozenset({authority}),
                granted_at=NOW - timedelta(days=10),
                # Finite (an authority that never lapses is not a grant) but a
                # decade out: the old 20-day window expired on 2026-11-02 and
                # every execution test started failing on a grant that had
                # nothing to do with what they test. Expiry semantics have
                # their own tests.
                expires_at=default_expiry(NOW, days=3650),
            )
        )
    if runner_reachable:
        registry.bind_gateway(RUNNER_ID, "runner-direct")
    return registry


# ── A fake runner that speaks the real contract ───────────────────────────────


class FakeRunner:
    """Stands in for the private runner, answering the shapes it answers.

    It records what it was asked, so a test can assert *what was submitted* and
    not merely that something was.
    """

    def __init__(
        self,
        *,
        statuses: list[str],
        artifacts: list[dict] | None = None,
        error: str = "",
        version: str = RUNNER_VERSION,
        job_types: list[str] | None = None,
        fail_catalog: bool = False,
    ) -> None:
        self.statuses = statuses
        self.artifacts = artifacts or []
        self.error = error
        self.version = version
        self.job_types = job_types if job_types is not None else list(RUNNER_JOB_TYPES)
        self.fail_catalog = fail_catalog
        self.submitted: list[dict] = []
        self.polls = 0

    async def catalog(self):
        if self.fail_catalog:
            raise ConnectionError("runner did not answer")
        return {"version": self.version, "job_types": self.job_types}

    async def submit(self, request):
        self.submitted.append(request.payload())
        return {"job_id": "job-abc-123", "status": "queued"}

    async def get(self, job_id):
        self.polls += 1
        status = self.statuses[min(self.polls - 1, len(self.statuses) - 1)]
        row: dict = {"job_id": job_id, "status": status}
        if status in {"succeeded", "success", "completed", "done"}:
            row["artifacts"] = self.artifacts
            row["summary"] = "job finished"
        if status in {"failed", "error"}:
            row["error"] = self.error or "runner reported failure"
        return row


def _runner_executor(fake: FakeRunner, **overrides) -> JobRunnerExecutor:
    return JobRunnerExecutor(client=fake, poll_interval_s=0.0, **overrides)


# ── 1. The operative path runs, and completes on an observation ──────────────


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_job_runs_and_the_action_completes_on_the_job_state() -> None:
    fake = FakeRunner(
        statuses=["running", "succeeded"],
        artifacts=[{"name": "report.json", "bytes": 2048, "sha256": "ab" * 32}],
    )
    actuator = Actuator(Dispatcher(), _runner_executor(fake), _registry_with())

    result = await actuator.run(
        device_id=RUNNER_ID,
        operation="submit_job",
        owner="alice",
        # Kit jobs carry exactly job_type + approval_ref (the runner's own
        # model refuses caller options on kit families).
        parameters={"job_type": "report", "approval_ref": "APR-2026-1013-001"},
        expected=(ExpectedEffect("job_state", "eq", "succeeded"),),
    )

    assert result.action.refusal is None, result.action.refusal_reasons
    assert result.state is ActionState.COMPLETED
    assert result.outcome.state is ExecState.SUCCEEDED
    asserting_observation = result.action.observations[-1]
    assert asserting_observation["value"] == "succeeded"
    assert "job runner:job-abc-123" in asserting_observation["source"]
    assert result.outcome.artifacts[0]["name"] == "report.json"
    assert result.outcome.artifacts[0]["sha256"] == "ab" * 32
    assert fake.submitted, "the job really was submitted"
    assert result.gates["capability"] == CapabilityState.READY.value
    assert result.gates["scope"] == "allowed"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_what_is_submitted_is_bounded_and_paper() -> None:
    """The payload the runner receives, asserted rather than assumed."""
    fake = FakeRunner(statuses=["succeeded"])
    actuator = Actuator(Dispatcher(), _runner_executor(fake), _registry_with())
    await actuator.run(
        device_id=RUNNER_ID,
        operation="submit_job",
        owner="alice",
        parameters={"job_type": "backtest", "approval_ref": "APR-1"},
        expected=(ExpectedEffect("job_state", "eq", "succeeded"),),
    )
    payload = fake.submitted[0]
    assert payload["job_type"] == "backtest"
    assert payload["approval_ref"] == "APR-1"
    assert payload["requested_by"] == "alice"
    assert payload["environment"] == "paper"
    assert payload["network"] == "disabled"
    # Kit submissions carry no caller options; the client fills the bounded
    # paper defaults itself (the synthetic demo dataset, not account data).
    assert payload["parameters"]["dataset_ref"] == "synthetic-demo-v1"
    assert payload["resources"]["timeout_seconds"] == 900


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_failed_job_fails_the_action_with_the_runners_words() -> None:
    fake = FakeRunner(statuses=["failed"], error="strategy raised KeyError('x')")
    actuator = Actuator(Dispatcher(), _runner_executor(fake), _registry_with())
    result = await actuator.run(
        device_id=RUNNER_ID,
        operation="submit_job",
        owner="alice",
        parameters={"job_type": "monte_carlo", "approval_ref": "APR-2"},
        expected=(ExpectedEffect("job_state", "eq", "succeeded"),),
    )
    assert result.state is ActionState.FAILED
    assert "KeyError" in result.action.device_error


# ── 2. The actuator computes its own gates ───────────────────────────────────


@pytest.mark.unit
@pytest.mark.asyncio
async def test_the_actuator_refuses_an_unenrolled_device() -> None:
    actuator = Actuator(Dispatcher(), RefusingExecutor(), _registry_with())
    result = await actuator.run(device_id="ghost:device", operation="submit_job", owner="alice", parameters={})
    assert result.action.refusal is Refusal.UNKNOWN_DEVICE
    assert result.outcome.state is ExecState.REFUSED
    assert "not enrolled" in result.action.refusal_reasons[0]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_the_actuator_refuses_another_accounts_device() -> None:
    actuator = Actuator(Dispatcher(), RefusingExecutor(), _registry_with())
    result = await actuator.run(
        device_id=RUNNER_ID,
        operation="submit_job",
        owner="mallory",
        parameters={"job_type": "report", "approval_ref": "X"},
    )
    assert result.action.refusal is Refusal.OUT_OF_SCOPE
    assert "another owner" in result.action.refusal_reasons[0]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_the_actuator_refuses_when_the_grant_lacks_the_authority() -> None:
    """A read-only grant cannot submit work — asserted with everything *else* satisfied,
    so the refusal that fires is the authority one and not an earlier gate."""
    actuator = Actuator(
        Dispatcher(),
        _runner_executor(FakeRunner(statuses=["succeeded"])),
        _registry_with(authority=Authority.READ),
    )
    result = await actuator.run(
        device_id=RUNNER_ID,
        operation="submit_job",
        owner="alice",
        parameters={"job_type": "report", "approval_ref": "X"},
    )
    assert result.action.refusal is Refusal.PERMISSION_MISSING
    assert "control is not granted" in result.action.refusal_reasons[0]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_service_reporting_an_unproven_version_is_refused_as_stale_proof() -> None:
    """The handshake is what the proof is matched against, so a new runner is not trusted by default."""
    fake = FakeRunner(statuses=["succeeded"], version="hopefx-job-runner/9.9")
    actuator = Actuator(Dispatcher(), _runner_executor(fake), _registry_with())
    result = await actuator.run(
        device_id=RUNNER_ID,
        operation="submit_job",
        owner="alice",
        parameters={"job_type": "report", "approval_ref": "APR-9"},
    )
    assert result.action.refusal is Refusal.STALE_PROOF
    assert "hopefx-job-runner/9.9" in result.action.refusal_reasons[0]
    assert fake.submitted == [], "nothing is submitted to a service this deployment was not proven against"


# ── 3. Not deployed means refused, not pretended ─────────────────────────────


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_deployment_with_no_runner_refuses_and_never_claims_it_sent() -> None:
    registry = _registry_with(runner_reachable=False)
    actuator = Actuator(Dispatcher(), JobRunnerExecutor(), registry)
    result = await actuator.run(
        device_id=RUNNER_ID,
        operation="submit_job",
        owner="alice",
        parameters={"job_type": "report", "approval_ref": "APR-3"},
    )
    assert result.action.refusal in {Refusal.NO_EXECUTOR, Refusal.UNREACHABLE}
    assert result.action.state is ActionState.PROPOSED, "a refusal before the send must not read as sent"
    assert result.outcome.state is ExecState.NOT_CONFIGURED
    assert result.action.history[-1].reason.startswith("refused:")


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_runner_that_does_not_answer_is_not_configured_with_a_reason() -> None:
    fake = FakeRunner(statuses=["succeeded"], fail_catalog=True)
    executor = _runner_executor(fake)
    await executor.prepare()
    ok, why = executor.available()
    assert ok is False
    assert "did not answer a handshake" in why
    assert executor.live_version() is None


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_runner_reporting_no_version_cannot_be_trusted() -> None:
    fake = FakeRunner(statuses=["succeeded"], version="")
    executor = _runner_executor(fake)
    await executor.prepare()
    ok, why = executor.available()
    assert ok is False
    assert "reported no version" in why


@pytest.mark.unit
@pytest.mark.asyncio
async def test_the_refusing_executor_is_an_honest_default() -> None:
    actuator = Actuator(
        Dispatcher(),
        RefusingExecutor(reason="no executor is wired for this deployment"),
        _registry_with(),
    )
    result = await actuator.run(device_id=LIGHT_ID, operation="turn_on", owner="alice", parameters={})
    assert result.action.refusal is Refusal.NO_EXECUTOR
    assert result.action.state is ActionState.PROPOSED
    assert result.outcome.notes == "nothing was attempted"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_refusal_is_recorded_so_it_can_be_reviewed() -> None:
    actuator = Actuator(Dispatcher(), RefusingExecutor(), _registry_with())
    result = await actuator.run(device_id=LIGHT_ID, operation="turn_on", owner="alice", parameters={})
    ledger = OperationLedger()
    ledger.record_result(adapter_id="simulator.dimmable_light", operation="turn_on", result=result)
    row = ledger.for_operation("simulator.dimmable_light", "turn_on")
    assert row["refused"] == 1
    assert row["observed_total"] == 1


# ── 4. The allowlist is read, not restated ───────────────────────────────────


@pytest.mark.unit
def test_the_allowed_job_types_come_from_the_runners_own_model() -> None:
    """If the runner's contract changes, this module changes with it — or fails here."""
    from ai.job_runner_client import RunnerJobRequest

    literal = RunnerJobRequest.model_fields["job_type"].annotation
    assert tuple(str(a) for a in getattr(literal, "__args__", ())) == RUNNER_JOB_TYPES
    assert set(RUNNER_JOB_TYPES) == {"report", "backtest", "walk_forward", "monte_carlo", "test_suite", "docs_check"}

    cls = job_runner_class()
    assert cls.command("submit_job").param("job_type").choices == RUNNER_JOB_TYPES


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_job_type_outside_the_allowlist_is_refused_by_the_manifest_gate() -> None:
    """The parameter is an enum, so an arbitrary command never reaches the executor."""
    fake = FakeRunner(statuses=["succeeded"])
    actuator = Actuator(Dispatcher(), _runner_executor(fake), _registry_with())
    result = await actuator.run(
        device_id=RUNNER_ID,
        operation="submit_job",
        owner="alice",
        parameters={"job_type": "shell", "approval_ref": "APR-4"},
    )
    assert result.action.refusal is Refusal.PARAMETERS_INVALID
    assert "must be one of" in result.action.refusal_reasons[0]
    assert "report" in result.action.refusal_reasons[0]
    assert fake.submitted == []


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_job_type_the_live_runner_does_not_list_is_refused_naming_its_list() -> None:
    """Manifest and live service can disagree; the live service wins."""
    fake = FakeRunner(statuses=["succeeded"], job_types=["report"])
    executor = _runner_executor(fake)
    await executor.prepare()
    ok, why, refusal = executor.preflight(
        device_id=RUNNER_ID,
        operation="submit_job",
        parameters={"job_type": "backtest", "approval_ref": "A"},
        owner="alice",
    )
    assert ok is False
    assert refusal is Refusal.UNSUPPORTED
    assert "it lists: report" in why


@pytest.mark.unit
@pytest.mark.asyncio
async def test_an_unnamed_job_type_is_refused_rather_than_guessed() -> None:
    executor = _runner_executor(FakeRunner(statuses=["succeeded"]))
    await executor.prepare()
    ok, why, refusal = executor.preflight(
        device_id=RUNNER_ID, operation="submit_job", parameters={"approval_ref": "APR-5"}, owner="alice"
    )
    assert ok is False
    assert refusal is Refusal.UNSUPPORTED
    assert "will not guess what to run" in why


# ── 5. Approval is required and never invented ───────────────────────────────


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_missing_approval_reference_blocks_submission_with_a_reason() -> None:
    fake = FakeRunner(statuses=["succeeded"])
    actuator = Actuator(Dispatcher(), _runner_executor(fake), _registry_with())
    result = await actuator.run(
        device_id=RUNNER_ID, operation="submit_job", owner="alice", parameters={"job_type": "report"}
    )
    assert result.action.refusal is Refusal.APPROVAL_REQUIRED
    assert result.action.state is ActionState.PROPOSED
    assert "inventing a placeholder would defeat exactly that" in result.action.refusal_reasons[0]
    assert fake.submitted == [], "nothing may reach the runner without an approval to trace it to"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_blank_approval_reference_counts_as_missing() -> None:
    executor = _runner_executor(FakeRunner(statuses=["succeeded"]))
    await executor.prepare()
    ok, why, refusal = executor.preflight(
        device_id=RUNNER_ID,
        operation="submit_job",
        parameters={"job_type": "report", "approval_ref": "   "},
        owner="alice",
    )
    assert ok is False
    assert refusal is Refusal.APPROVAL_REQUIRED
    assert "approval reference is required" in why


@pytest.mark.unit
def test_an_unhandshaken_executor_refuses_rather_than_assuming() -> None:
    """Pre-flight before prepare() must not guess a version."""
    executor = _runner_executor(FakeRunner(statuses=["succeeded"]))
    ok, why, refusal = executor.preflight(
        device_id=RUNNER_ID,
        operation="submit_job",
        parameters={"job_type": "report", "approval_ref": "A"},
        owner="alice",
    )
    assert ok is False
    assert refusal is Refusal.NO_EXECUTOR
    assert "call prepare() before operating" in why


# ── 6. A job still running is unknown, not failed ────────────────────────────


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_job_still_running_at_the_deadline_is_unknown_not_failed() -> None:
    fake = FakeRunner(statuses=["running"])  # never terminal
    actuator = Actuator(Dispatcher(), _runner_executor(fake), _registry_with())
    result = await actuator.run(
        device_id=RUNNER_ID,
        operation="submit_job",
        owner="alice",
        parameters={"job_type": "walk_forward", "approval_ref": "APR-6"},
        expected=(ExpectedEffect("job_state", "eq", "succeeded"),),
    )
    assert result.outcome.state is ExecState.TIMED_OUT
    assert result.state is ActionState.UNKNOWN, "nothing observed the end of the job"
    assert result.state is not ActionState.FAILED
    assert "not cancelled" in result.outcome.notes
    assert "whether the job finished afterwards is unknown" in result.outcome.notes.lower()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_success_reported_without_an_observation_does_not_complete() -> None:
    """A custom executor claiming success with nothing to show stops at acknowledged."""

    async def claims_success(action):
        return ExecOutcome(ExecState.SUCCEEDED, delivered=True, acknowledged=True, notes="trust me")

    actuator = Actuator(
        Dispatcher(),
        FunctionExecutor("wishful", claims_success, service_version=RUNNER_VERSION),
        _registry_with(),
    )
    result = await actuator.run(
        device_id=RUNNER_ID,
        operation="submit_job",
        owner="alice",
        parameters={"job_type": "report", "approval_ref": "APR-10"},
        expected=(ExpectedEffect("job_state", "eq", "succeeded"),),
    )
    assert result.state is ActionState.ACKNOWLEDGED
    assert result.state is not ActionState.COMPLETED
    assert result.action.completion_verifiable is False


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_submission_that_fails_is_reported_and_not_retried() -> None:
    class BrokenRunner(FakeRunner):
        async def submit(self, request):
            raise ConnectionError("runner unreachable")

    actuator = Actuator(
        Dispatcher(),
        _runner_executor(BrokenRunner(statuses=["succeeded"])),
        _registry_with(),
    )
    result = await actuator.run(
        device_id=RUNNER_ID,
        operation="submit_job",
        owner="alice",
        parameters={"job_type": "docs_check", "approval_ref": "APR-7"},
        expected=(ExpectedEffect("job_state", "eq", "succeeded"),),
    )
    assert result.outcome.state is ExecState.FAILED
    assert result.outcome.delivered is False
    assert "ConnectionError" in result.outcome.error
    assert result.state is ActionState.FAILED


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_status_read_that_fails_says_the_job_was_accepted_but_unreadable() -> None:
    class HalfRunner(FakeRunner):
        async def get(self, job_id):
            raise TimeoutError("status endpoint slow")

    actuator = Actuator(
        Dispatcher(),
        _runner_executor(HalfRunner(statuses=["succeeded"])),
        _registry_with(),
    )
    result = await actuator.run(
        device_id=RUNNER_ID,
        operation="submit_job",
        owner="alice",
        parameters={"job_type": "test_suite", "approval_ref": "APR-8"},
        expected=(ExpectedEffect("job_state", "eq", "succeeded"),),
    )
    assert result.outcome.delivered is True
    assert result.outcome.acknowledged is True
    assert "its state could not be read" in result.outcome.notes
    assert result.state is ActionState.FAILED


# ── 7. Operating a device, end to end ────────────────────────────────────────


@pytest.mark.unit
@pytest.mark.asyncio
async def test_the_actuator_drives_a_device_and_completes_on_its_own_state() -> None:
    device = make_simulated_registry_entry(LIGHT_ID, behaviour=SimBehaviour.ACTS_AND_REPORTS)

    async def drive(action):
        reply = device.send(action.operation, action.parameters, now=NOW)
        if not reply["delivered"]:
            return ExecOutcome(ExecState.TIMED_OUT, delivered=False, error=reply["note"])
        observed = device.observation("on", now=NOW)
        return ExecOutcome(
            ExecState.SUCCEEDED,
            delivered=True,
            acknowledged=bool(reply["acknowledged"]),
            observations=(Observation("on", observed["value"], observed["source"], NOW),),
            notes=reply["note"],
        )

    actuator = Actuator(
        Dispatcher(),
        FunctionExecutor("in-process", drive),
        # The simulator is simulator-verified, so its gate is UNPROVEN by design.
        # This test asserts the actuator honours that rather than bypassing it,
        # so a service-verified class would be needed to dispatch — see below.
        _registry_with(),
    )
    result = await actuator.run(
        device_id=LIGHT_ID,
        operation="turn_on",
        owner="alice",
        parameters={},
        expected=(ExpectedEffect("on", "eq", True),),
    )
    assert result.action.refusal is Refusal.UNPROVEN, "a simulated device must not dispatch as if it were real"
    assert device.state["on"] is False, "nothing reached the device"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_device_dispatches_once_its_proof_covers_it() -> None:
    """The same loop works for a device the deployment was proven against."""
    from devices.manifest import Certification, DeviceClass

    device = make_simulated_registry_entry(LIGHT_ID, behaviour=SimBehaviour.ACTS_AND_REPORTS)
    promoted = DeviceClass(
        **{
            **simulator_light().__dict__,
            "certification": Certification.HARDWARE_VERIFIED,
            "firmware_proven": ("sim-1.0",),
            "certification_evidence": ("bench-run-2026-10-13 (test fixture standing in for a device)",),
        }
    )
    registry = _registry_with()
    registry.register_class(promoted)
    registry.bind_gateway(LIGHT_ID, "gw-home")

    async def drive(action):
        reply = device.send(action.operation, action.parameters, now=NOW)
        if not reply["delivered"]:
            return ExecOutcome(ExecState.TIMED_OUT, delivered=False, error=reply["note"])
        observed = device.observation("on", now=NOW)
        return ExecOutcome(
            ExecState.SUCCEEDED,
            delivered=True,
            acknowledged=bool(reply["acknowledged"]),
            observations=(Observation("on", observed["value"], observed["source"], NOW),),
        )

    actuator = Actuator(
        Dispatcher(),
        FunctionExecutor("in-process", drive),
        registry,
    )
    result = await actuator.run(
        device_id=LIGHT_ID,
        operation="turn_on",
        owner="alice",
        parameters={},
        expected=(ExpectedEffect("on", "eq", True),),
    )
    assert result.state is ActionState.COMPLETED
    assert device.state["on"] is True
    assert "confirms the change" in result.statement


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a_batch_runs_sequentially_and_each_request_is_reported_separately() -> None:
    fake = FakeRunner(statuses=["succeeded"])
    actuator = Actuator(Dispatcher(), _runner_executor(fake), _registry_with())
    results = await actuator.run_many(
        [
            {
                "device_id": RUNNER_ID,
                "operation": "submit_job",
                "parameters": {"job_type": "report", "approval_ref": "A"},
                "expected": (ExpectedEffect("job_state", "eq", "succeeded"),),
            },
            {
                "device_id": RUNNER_ID,
                "operation": "submit_job",
                "parameters": {"job_type": "test_suite", "approval_ref": "B"},
                "expected": (ExpectedEffect("job_state", "eq", "succeeded"),),
            },
            {
                "device_id": RUNNER_ID,
                "operation": "submit_job",
                "parameters": {"job_type": "shell", "approval_ref": "C"},
                "expected": (),
            },
        ],
        owner="alice",
    )
    assert [r.state for r in results] == [ActionState.COMPLETED, ActionState.COMPLETED, ActionState.PROPOSED]
    assert len(fake.submitted) == 2, "the refused request must not have been submitted"


# ── 8. Learning from operating is not authority ──────────────────────────────


@pytest.mark.unit
@pytest.mark.asyncio
async def test_the_ledger_records_outcomes_and_cannot_authorize() -> None:
    fake = FakeRunner(statuses=["succeeded"])
    actuator = Actuator(Dispatcher(), _runner_executor(fake), _registry_with())
    ledger = OperationLedger()
    for _ in range(3):
        result = await actuator.run(
            device_id=RUNNER_ID,
            operation="submit_job",
            owner="alice",
            parameters={"job_type": "report", "approval_ref": "A"},
            expected=(ExpectedEffect("job_state", "eq", "succeeded"),),
        )
        ledger.record_result(adapter_id="hopefx.job_runner", operation="submit_job", result=result)

    row = ledger.for_operation("hopefx.job_runner", "submit_job")
    assert row["completed"] == 3
    assert row["completion_rate"] == 1.0
    assert row["authorization_effect"].startswith("none")
    assert "do not authorize" in row["statement"]


@pytest.mark.unit
def test_an_operation_never_run_says_so_rather_than_guessing() -> None:
    row = OperationLedger().for_operation("tesla.fleet.vehicle", "set_charge_limit")
    assert row["observed_total"] == 0
    assert row["state"] == "never_operated_here"
    assert "absence of any record" in row["statement"]


@pytest.mark.unit
def test_the_ledger_cannot_promote_a_certification() -> None:
    """Operating successfully a thousand times is not hardware evidence."""
    from devices.manifest import capability_state

    cls = simulator_light()
    ledger = OperationLedger()
    for _ in range(1000):
        bucket = ledger.records.setdefault(cls.adapter_id, {}).setdefault(
            "turn_on",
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
        bucket["completed"] += 1
        bucket["observed_total"] += 1
        bucket["last"] = "completed"
    row = ledger.for_operation(cls.adapter_id, "turn_on")
    assert row["completed"] == 1000
    cap = capability_state(cls, LIGHT_ID, "turn_on", firmware="sim-1.0")
    assert cap.state is CapabilityState.UNPROVEN, "a thousand simulated runs are still not a device"
    assert "simulator only" in cap.reason
