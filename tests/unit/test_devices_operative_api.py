# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""
tests/unit/test_devices_operative_api.py
========================================

The operative surface, exercised through HTTP rather than through its own objects.

A module that works when called directly and is unreachable from the running app
is not a feature. These tests go through the router, so what is asserted is what a
superadmin's browser would actually receive:

1. **Reading is admin; acting is superadmin with 2FA.** Both are asserted, and the
   policy matrix that decides it is asserted against the module's own source, so
   an endpoint added later without a row fails here rather than quietly inheriting
   a lenient one.
2. **The catalog tells the truth about whether this deployment can operate**, and
   names the remedy when it cannot.
3. **A submission without an approval reference is refused with 409 and nothing is
   sent** — asserted by checking the fake runner received nothing.
4. **A job type outside the runner's contract is refused**, with the accepted set.
5. **A submitted job that the runner reports succeeded completes on that
   observation**; one still running at the deadline comes back ``unknown``.
6. **The ledger says outright that it authorizes nothing.**
"""

from __future__ import annotations

import ast
import pathlib

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai.policy import roles as policy
from api.auth import TokenPayload, get_current_user
from api.devices import DeviceRuntime, configure_runtime, get_runtime, reset_runtime, router
from api.superadmin._shared import require_superadmin_2fa
from devices.catalog_defaults import default_registry
from devices.dispatch import Dispatcher
from devices.execution import Actuator, JobRunnerExecutor, OperationLedger, RefusingExecutor

_MODULE = pathlib.Path("api/devices.py")
VIEW_ENDPOINTS = [
    "device_inventory",
    "device_operative_catalog",
    "device_capability",
    "device_actions",
    "device_action_detail",
    "device_ledger_summary",
]
ACTING_ENDPOINTS = ["device_job_submit", "device_job_cancel"]


@pytest.fixture(autouse=True)
def _clean_runtime():
    reset_runtime()
    yield
    reset_runtime()


# ── The fake runner, answering the shapes the real one answers ────────────────


class FakeRunner:
    def __init__(self, *, statuses: list[str] | None = None, version: str = "hopefx-job-runner/1.0") -> None:
        self.statuses = statuses or ["succeeded"]
        self.version = version
        self.submitted: list[dict] = []
        self.cancelled: list[str] = []
        self.polls = 0

    async def catalog(self):
        return {"version": self.version, "job_types": ["report", "backtest", "test_suite", "docs_check"]}

    async def submit(self, request):
        self.submitted.append(request.payload())
        return {"job_id": "job-api-1", "status": "queued"}

    async def get(self, job_id):
        self.polls += 1
        status = self.statuses[min(self.polls - 1, len(self.statuses) - 1)]
        row = {"job_id": job_id, "status": status}
        if status == "succeeded":
            row["artifacts"] = [{"name": "report.json", "bytes": 10, "sha256": "cd" * 32}]
        return row

    async def cancel(self, job_id):
        self.cancelled.append(job_id)
        return {"job_id": job_id, "status": "cancelled"}


def _install(runner: FakeRunner | None, *, configured: bool = True):
    registry = default_registry()
    if configured and runner is not None:
        executor = JobRunnerExecutor(client=runner, poll_interval_s=0.0, max_polls=3)
    else:
        executor = RefusingExecutor(reason="no job runner is configured for this deployment")
    dispatcher = Dispatcher()
    runtime = DeviceRuntime(
        registry=registry,
        dispatcher=dispatcher,
        ledger=OperationLedger(),
        actuator=Actuator(dispatcher=dispatcher, executor=executor, registry=registry),
    )
    # Enroll the runner and grant the operator authority, so the tests that must
    # reach the executor fail for the reason under test and not for a missing grant.
    from datetime import datetime, timedelta, timezone

    from devices.authority import Enrollment, Grant, default_expiry
    from devices.catalog_defaults import job_runner_class

    now = datetime.now(timezone.utc)
    cls = job_runner_class()
    registry.enroll(
        Enrollment(
            device_id="runner:jobs",
            adapter_id=cls.adapter_id,
            owner="root",
            fingerprint="fp-runner",
            enrolled_at=now - timedelta(days=1),
            model=cls.model,
            firmware=None,
        )
    )
    from devices.manifest import Authority

    registry.add_grant(
        Grant(
            grant_id="g-runner",
            owner="root",
            device_ids=("runner:jobs",),
            permissions=frozenset({Authority.READ, Authority.CONTROL}),
            granted_at=now - timedelta(hours=1),
            expires_at=default_expiry(now, days=7),
        )
    )
    return configure_runtime(runtime), runner


def _client(*, role: str = "superadmin", two_factor: bool = True) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    token = TokenPayload(sub="root", role=role, two_factor_verified=two_factor)
    app.dependency_overrides[get_current_user] = lambda: token
    app.dependency_overrides[require_superadmin_2fa] = lambda: token
    return TestClient(app)


def _admin_client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(
        sub="root", role="admin", two_factor_verified=True
    )
    return TestClient(app)


# ── 1. Authorization ─────────────────────────────────────────────────────────


@pytest.mark.unit
def test_every_operative_endpoint_has_a_policy_row() -> None:
    """An endpoint with no row has no declared authorization, not a default one."""
    tree = ast.parse(_MODULE.read_text(encoding="utf-8"))
    endpoints = {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        and any(
            isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.value.id == "router"
            for d in node.decorator_list
        )
    }
    assert endpoints, "the scan found no endpoints, so it proves nothing"
    unclassified = sorted(endpoints - set(policy.CAPABILITIES))
    assert not unclassified, f"endpoints with no capability row: {unclassified}"


@pytest.mark.unit
@pytest.mark.parametrize("name", ACTING_ENDPOINTS)
def test_acting_endpoints_are_superadmin_with_2fa(name: str) -> None:
    capability = policy.capability_for(name)
    assert capability is not None, f"{name} is unclassified"
    assert capability.tier == policy.EXECUTE
    assert capability.min_role == "superadmin", f"{name} admits {capability.min_role}"
    assert capability.requires_2fa, f"{name} does not require 2FA"

    source = _MODULE.read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) or node.name != name:
            continue
        defaults = list(node.args.defaults) + [d for d in node.args.kw_defaults if d is not None]
        deps = {ast.unparse(d) for d in defaults if ast.unparse(d).startswith("Depends(")}
        assert any("_superadmin_2fa" in d for d in deps), f"{name} does not use the 2FA dependency"
        assert not any("_admin" in d for d in deps), f"{name} still depends on the admin-only gate"
        break
    else:
        raise AssertionError(f"{name} not found")


@pytest.mark.unit
@pytest.mark.parametrize("name", VIEW_ENDPOINTS)
def test_reading_endpoints_are_admin_view(name: str) -> None:
    capability = policy.capability_for(name)
    assert capability is not None
    assert capability.tier == policy.VIEW
    assert capability.min_role == "admin"


@pytest.mark.unit
def test_a_viewer_token_cannot_read_the_operative_surface() -> None:
    _install(FakeRunner())
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="v", role="viewer", two_factor_verified=True)
    with TestClient(app) as c:
        assert c.get("/api/devices/inventory").status_code == 403


# ── 2. The catalog is honest about whether this deployment can operate ───────


@pytest.mark.unit
def test_the_catalog_reports_the_job_types_and_the_approval_requirement() -> None:
    _install(FakeRunner())
    body = _client().get("/api/devices/operative/catalog").json()
    assert body["configured"] is True
    assert body["executor"] == "job_runner"
    assert body["runner_version"] == "hopefx-job-runner/1.0"
    assert set(body["job_types"]["declared_by_the_runner_contract"]) == {
        "report",
        "backtest",
        "walk_forward",
        "monte_carlo",
        "test_suite",
        "docs_check",
    }
    assert body["job_types"]["offered_by_the_live_runner"] == ["report", "backtest", "test_suite", "docs_check"]
    assert body["approval_required"] is True
    assert "will not invent one" in body["approval_note"]
    assert body["environment"] == "paper" and body["network"] == "disabled"
    assert body["remedy"] is None


@pytest.mark.unit
def test_an_unconfigured_deployment_says_what_is_missing() -> None:
    _install(None, configured=False)
    body = _client().get("/api/devices/operative/catalog").json()
    assert body["configured"] is False
    assert "no job runner is configured" in body["reason"]
    assert "AI_JOB_RUNNER_URL" in body["remedy"]
    assert "AI_JOB_RUNNER_EXPECTED_COMMIT" in body["remedy"]
    assert "describe and refuse, but not operate" in body["remedy"]


@pytest.mark.unit
def test_the_inventory_labels_evidence_rather_than_asserting_devices() -> None:
    _install(FakeRunner())
    body = _client().get("/api/devices/inventory").json()
    rows = {row["adapter_id"]: row for row in body["adapters"]}
    assert rows["hopefx.job_runner"]["certification"] == "service_verified"
    assert rows["simulator.dimmable_light"]["certification"] == "simulator_verified"
    assert rows["tesla.fleet.vehicle"]["certification"] == "spec_only"
    assert body["counts"]["proven_on_hardware"] == 0
    assert "is not a working one" in body["note"]
    job_types = next(op for op in rows["hopefx.job_runner"]["operations"] if op["operation"] == "submit_job")[
        "parameters"
    ]
    assert {p["name"] for p in job_types} >= {"job_type", "approval_ref"}
    assert job_types[0]["choices"], "the allowlist is published, not implied"


# ── 2b. The capability read ─────────────────────────────────────────────────


@pytest.mark.unit
def test_the_capability_read_reports_each_operation_and_its_state() -> None:
    _install(FakeRunner())
    body = _client().get("/api/devices/runner:jobs/capability").json()
    assert body["adapter_id"] == "hopefx.job_runner"
    assert body["certification"] == "service_verified"
    assert body["firmware_reported"] is None, "a service reports its version at handshake time, not at enrollment"
    row = next(op for op in body["operations"] if op["operation"] == "submit_job")
    assert row["state"] == "ready", "the live handshake is what makes it ready"
    assert "hopefx-job-runner/1.0" in row["reason"]
    assert row["scope"] == "allowed"


@pytest.mark.unit
def test_the_capability_read_of_an_unknown_device_is_404_and_says_what_that_means() -> None:
    _install(FakeRunner())
    response = _client().get("/api/devices/some:other-device/capability")
    assert response.status_code == 404
    assert "not enrolled" in response.json()["detail"]


@pytest.mark.unit
def test_the_capability_read_of_another_accounts_device_reports_scope_not_capability() -> None:
    """A device that is not yours does not get its capability state reported back."""
    _install(FakeRunner())
    from datetime import datetime, timedelta, timezone

    from devices.authority import Enrollment

    runtime = get_runtime()
    now = datetime.now(timezone.utc)
    runtime.registry.enroll(
        Enrollment(
            device_id="others:light",
            adapter_id="simulator.dimmable_light",
            owner="mallory",
            fingerprint="fp-other",
            enrolled_at=now - timedelta(days=2),
            model="Simulated dimmable light",
            firmware="sim-1.0",
        )
    )
    runtime.registry.bind_gateway("others:light", "gw-other")
    body = _client().get("/api/devices/others:light/capability").json()
    row = next(op for op in body["operations"] if op["operation"] == "turn_on")
    assert row["scope"] == "cross_owner"
    assert "another owner" in row["reason"]
    assert "simulator only" not in row["reason"], "capability state must not leak for another account's device"


# ── 3. Refusals land before the send ────────────────────────────────────────


@pytest.mark.unit
def test_a_submission_without_an_approval_reference_is_refused_and_nothing_is_sent() -> None:
    _runtime, runner = _install(FakeRunner())
    response = _client().post("/api/devices/operative/jobs", json={"job_type": "report"})
    assert response.status_code == 422, "the request model itself demands the field"


@pytest.mark.unit
def test_a_blank_approval_reference_is_refused_with_409_and_nothing_is_sent() -> None:
    _runtime, runner = _install(FakeRunner())
    response = _client().post("/api/devices/operative/jobs", json={"job_type": "report", "approval_ref": "   "})
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["refusal"] == "approval_reference_required"
    assert "inventing a placeholder would defeat exactly that" in detail["refusal_reasons"][0]
    assert detail["state"] == "proposed", "a refusal must not read as sent"
    assert runner.submitted == [], "nothing may reach the runner without an approval"


@pytest.mark.unit
def test_a_job_type_outside_the_contract_is_refused_with_the_accepted_set() -> None:
    _runtime, runner = _install(FakeRunner())
    response = _client().post("/api/devices/operative/jobs", json={"job_type": "shell", "approval_ref": "APR-1"})
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["refusal"] == "parameters_invalid"
    assert "must be one of" in detail["refusal_reasons"][0]
    assert runner.submitted == []


@pytest.mark.unit
def test_a_job_type_the_live_runner_does_not_offer_is_refused_naming_its_list() -> None:
    _runtime, runner = _install(FakeRunner())
    response = _client().post("/api/devices/operative/jobs", json={"job_type": "monte_carlo", "approval_ref": "APR-2"})
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert "it lists: report" in detail["refusal_reasons"][0]
    assert runner.submitted == []


@pytest.mark.unit
def test_an_unconfigured_deployment_refuses_with_503_not_500() -> None:
    _install(None, configured=False)
    response = _client().post("/api/devices/operative/jobs", json={"job_type": "report", "approval_ref": "APR-3"})
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert "no job runner is configured" in detail["refusal_reasons"][0]
    assert detail["outcome"]["state"] == "not_configured"
    assert detail["outcome"]["notes"] == "nothing was attempted"


@pytest.mark.unit
def test_a_version_the_deployment_was_not_proven_against_is_refused() -> None:
    _runtime, runner = _install(FakeRunner(version="hopefx-job-runner/9.9"))
    response = _client().post("/api/devices/operative/jobs", json={"job_type": "report", "approval_ref": "APR-4"})
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["refusal"] == "proof_invalidated_by_firmware"
    assert "hopefx-job-runner/9.9" in detail["refusal_reasons"][0]
    assert runner.submitted == []


# ── 4. Operating ───────────────────────────────────────────────────────────


@pytest.mark.unit
def test_a_submitted_job_completes_on_the_runners_observed_terminal_state() -> None:
    _runtime, runner = _install(FakeRunner(statuses=["running", "succeeded"]))
    # `report` is a kit job: the runner's own model forbids caller options
    # (profile/dataset_ref/strategy_ref/years/runs) on kit families, so the
    # body is exactly job_type + approval_ref. Sending `profile` here is a
    # guaranteed runner-side refusal, not a terminal-state test.
    response = _client().post(
        "/api/devices/operative/jobs",
        json={"job_type": "report", "approval_ref": "APR-2026-1013-001"},
    )
    assert response.status_code == 202
    body = response.json()
    assert body["state"] == "completed"
    assert body["gates"]["capability"] == "ready"
    assert body["gates"]["scope"] == "allowed"
    assert body["outcome"]["artifacts"][0]["name"] == "report.json"
    assert runner.submitted[0]["approval_ref"] == "APR-2026-1013-001"
    assert runner.submitted[0]["requested_by"] == "root", "the operator comes from the token, not the body"
    assert runner.submitted[0]["environment"] == "paper"
    assert "confirms the change" in body["statement"]

    detail = _client().get(f"/api/devices/actions/{body['action_id']}").json()
    assert detail["action"]["observations"][-1]["value"] == "succeeded"


@pytest.mark.unit
def test_a_job_still_running_at_the_deadline_comes_back_unknown() -> None:
    _runtime, _runner = _install(FakeRunner(statuses=["running"]))
    response = _client().post("/api/devices/operative/jobs", json={"job_type": "backtest", "approval_ref": "APR-5"})
    assert response.status_code == 202
    body = response.json()
    assert body["state"] == "unknown"
    assert body["outcome"]["state"] == "timed_out"
    assert "not cancelled" in body["outcome"]["notes"]
    assert body["state"] != "failed"


@pytest.mark.unit
def test_the_action_ledger_is_readable_and_scoped_honestly() -> None:
    _runtime, _runner = _install(FakeRunner())
    _client().post("/api/devices/operative/jobs", json={"job_type": "docs_check", "approval_ref": "APR-6"})
    body = _client().get("/api/devices/actions").json()
    assert body["total"] == 1
    assert "since this process started" in body["scope"]
    assert "complete history" in body["scope"], "the scope limit is stated, not implied"


@pytest.mark.unit
def test_an_unknown_action_id_is_a_404_that_does_not_claim_it_never_happened() -> None:
    _install(FakeRunner())
    response = _client().get("/api/devices/actions/act-does-not-exist")
    assert response.status_code == 404
    assert "not a claim that it never happened" in response.json()["detail"]


# ── 5. Learning from operating authorizes nothing ──────────────────────────


@pytest.mark.unit
def test_the_ledger_says_that_its_rates_do_not_authorize_a_run() -> None:
    _runtime, _runner = _install(FakeRunner())
    _client().post("/api/devices/operative/jobs", json={"job_type": "report", "approval_ref": "APR-7"})
    body = _client().get("/api/devices/ledger/summary").json()
    assert body["operations_observed"] == 1
    row = body["operations"][0]
    assert row["completion_rate"] == 1.0
    assert row["authorization_effect"].startswith("none")
    assert "do not authorize" in row["statement"]
    assert "not an authorization input" in body["note"]


# ── 6. The routes are reachable from the real app, not merely registered ────


def _get(app, path: str) -> tuple[int, str]:
    """One request through the real ASGI stack, without running the lifespan.

    The lifespan is skipped for the same measured reasons the panel-evidence
    suite records: it costs minutes in a full-suite process and its only effect
    here is the startup gate, which has its own documented switch. What is under
    test is whether the route answers at all.
    """
    import asyncio

    import httpx

    async def _send():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get(path)
            return response.status_code, response.text

    return asyncio.run(_send())


@pytest.mark.unit
def test_the_operative_routes_are_reachable_through_the_real_app(monkeypatch) -> None:
    """Taken as a whole, because this repository has been bitten twice.

    A router included after `register_page_routes(app)` resolves in the route
    table and answers the SPA catch-all's own 404 over HTTP — `registration is not
    reachability`, recorded twice in this audit. So this asserts the answer comes
    from the auth dependency (401), not from a catch-all, and carries a control
    that the catch-all still answers unknown paths.
    """
    monkeypatch.setenv("STARTUP_GATE", "false")
    from app import app

    for path in (
        "/api/devices/inventory",
        "/api/devices/operative/catalog",
        "/api/devices/actions",
        "/api/devices/ledger/summary",
    ):
        status, body = _get(app, path)
        assert status == 401, f"{path} answered {status} rather than the auth gate: {body[:160]}"
        assert "No route for" not in body

    status, body = _get(app, "/api/definitely-not-a-route")
    assert status == 404 and "No route for" in body, (
        f"the catch-all no longer answers unknown /api paths ({status}: {body[:120]}), so this test can no "
        "longer tell 'reachable' from 'shadowed'"
    )


@pytest.mark.unit
def test_the_operative_routes_carry_their_v1_alias(monkeypatch) -> None:
    """The alias loop walks the table once, at the point it runs, so it must see these."""
    monkeypatch.setenv("STARTUP_GATE", "false")
    from app import app

    status, body = _get(app, "/api/v1/devices/operative/catalog")
    assert status == 401, f"the v1 alias answered {status}: {body[:160]}"


# ── 7. Cancelling is a request, not a rollback ─────────────────────────────


@pytest.mark.unit
def test_cancelling_a_job_says_it_is_not_a_rollback() -> None:
    _runtime, runner = _install(FakeRunner())
    body = _client().post("/api/devices/operative/jobs/operative/jobs/job-api-1/cancel")
    assert body.status_code in {404, 200}, body.text
    # the route is /operative/jobs/{job_id}/cancel
    body = _client().post("/api/devices/operative/jobs/job-api-1/cancel").json()
    assert body["job_id"] == "job-api-1"
    assert runner.cancelled == ["job-api-1"]
    assert "Cancellation is not a rollback" in body["note"]
