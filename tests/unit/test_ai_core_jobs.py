from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai.policy import roles as policy
from api.ai_core_jobs import router
from api.auth import TokenPayload, get_current_user


def client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="op-admin", role="admin")
    return TestClient(app)


def _runner_seam(monkeypatch, fake_class):
    """Point the route surface at a stand-in **client factory**.

    The four routes used to build their own client (`RunnerClient()`), so a test
    could patch the class and intercept them. They now take the client from one
    server-owned dependency (`api.ai_core_jobs._runner` -> `runner_client()`),
    because building their own was exactly the defect: every route took the
    constructor's "no endpoint" default, so the whole surface answered 503 by
    construction and no operator could tell which setting would unblock it (G01,
    the expansion plan's one *confirmed blocked path*). The seam moved with the
    fix, so these tests move with it — the factory is now the thing that must be
    reached, and the thing a stand-in replaces.
    """
    monkeypatch.setattr("api.ai_core_jobs.runner_client", lambda: fake_class())


def test_job_submit_requires_operator_binding_and_uses_typed_catalog(monkeypatch):
    class FakeClient:
        async def submit(self, body):
            return {"job_id": "job-1", "job_type": body.job_type, "status": "queued"}

    _runner_seam(monkeypatch, FakeClient)
    response = client().post(
        "/api/ai-core/jobs", json={"job_type": "backtest", "approval_ref": "approval-1", "requested_by": "other-user"}
    )
    assert response.status_code == 403
    response = client().post(
        "/api/ai-core/jobs", json={"job_type": "backtest", "approval_ref": "approval-1", "requested_by": "op-admin"}
    )
    assert response.status_code == 202
    assert response.json()["job_type"] == "backtest"


def test_job_policy_rows_exist():
    assert policy.capability_for("catalog") is not None
    assert policy.capability_for("submit") is not None
    assert policy.capability_for("get_job") is not None
    assert policy.capability_for("cancel") is not None
    # Every route in this module carries a row. `list_jobs` was added with the
    # runner's history route, and reading a history is a read: it must not inherit
    # the APPROVE tier that cancelling a running job sits at.
    listing = policy.capability_for("list_jobs")
    assert listing is not None, "the job history route has no declared authorization"
    assert listing.tier == policy.VIEW


def test_every_route_in_this_module_is_classified():
    """A route with no capability row has no declared authorization.

    The same rule `test_ai_control_plane_authorization.py` applies to
    `api/safe_agent_platform.py`, applied here — this module grew a route without
    one before, and the row is the only record of what it is allowed to do.
    """
    import ast
    import pathlib

    module = pathlib.Path("api/ai_core_jobs.py")
    tree = ast.parse(module.read_text(encoding="utf-8"))
    endpoints = {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        and any(
            isinstance(d, ast.Call)
            and isinstance(d.func, ast.Attribute)
            and isinstance(d.func.value, ast.Name)
            and d.func.value.id == "router"
            for d in node.decorator_list
        )
    }
    unclassified = sorted(endpoints - set(policy.CAPABILITIES))
    assert not unclassified, f"AI-core job routes with no capability row: {unclassified}"


class _FakeListingClient:
    """Stands in for the configured client, and records what the route asked it."""

    def __init__(self):
        self.calls = []

    async def list_jobs(self, *, limit=None):
        self.calls.append(limit)
        return {
            "jobs": [{"job_id": "job-1", "state": "succeeded", "artifact_count": 1}],
            "returned": 1,
            "available": 1,
            "scanned": 1,
            "scan_truncated": False,
            "limit": limit or 50,
            "state_counts": {"succeeded": 1},
        }


def test_the_job_history_forwards_the_limit_and_does_not_default_it(monkeypatch):
    """The runner owns the default and the ceiling; the control plane forwards.

    Repeating either number here would be a second copy of a bound that can then
    drift from the one actually enforced — and a route that quietly substituted
    its own default would answer a different question than the one asked.
    """
    fake = _FakeListingClient()
    _runner_seam(monkeypatch, lambda: fake)

    response = client().get("/api/ai-core/jobs")
    assert response.status_code == 200
    assert response.json()["jobs"][0]["job_id"] == "job-1"
    assert fake.calls == [None], "the route invented a limit the caller did not give"

    assert client().get("/api/ai-core/jobs", params={"limit": 5}).status_code == 200
    assert fake.calls[-1] == 5


class _FakeArtifactClient:
    def __init__(self, *, refusal=None):
        self.calls = []
        self.refusal = refusal

    async def artifact(self, job_id, name):
        self.calls.append((job_id, name))
        if self.refusal is not None:
            raise self.refusal
        return b'{"headline": "measured"}', {
            "content-type": "application/json",
            "content-disposition": 'attachment; filename="report.json"',
            "x-artifact-sha256": "a" * 64,
            "x-artifact-kind": "document",
        }


def test_the_artifact_route_returns_the_bytes_and_the_runners_own_digest(monkeypatch):
    """The digest the console compares against is the runner's, forwarded not invented."""
    fake = _FakeArtifactClient()
    _runner_seam(monkeypatch, lambda: fake)

    response = client().get("/api/ai-core/jobs/job-1/artifacts/report.json")
    assert response.status_code == 200
    assert response.content == b'{"headline": "measured"}'
    assert response.headers["X-Artifact-Sha256"] == "a" * 64
    assert response.headers["X-Artifact-Kind"] == "document"
    assert response.headers["content-type"].startswith("application/json")
    assert fake.calls == [("job-1", "report.json")]


def test_a_changed_artifact_is_a_conflict_and_never_a_502(monkeypatch):
    """Altered evidence must not be flattened into a fault a console would retry.

    ``artifact_bytes_changed_since_measurement`` is a verdict about what is on disk.
    Rendered as a 502 it reads as "the runner had a problem, try again", and a retry
    that turns altered evidence into a successful verify is the one outcome this
    route exists to prevent.
    """
    from ai.job_runner_client import RunnerRefused

    refusal = RunnerRefused(
        409,
        {
            "detail": {
                "reason": "artifact_bytes_changed_since_measurement",
                "detail": "recorded 3d82faff…, measured 00000000…",
            }
        },
    )
    _runner_seam(monkeypatch, lambda: _FakeArtifactClient(refusal=refusal))

    response = client().get("/api/ai-core/jobs/job-1/artifacts/report.json")
    assert response.status_code == 409
    assert response.json()["detail"]["detail"]["reason"] == "artifact_bytes_changed_since_measurement"


def test_an_unconfigured_runner_makes_the_artifact_unavailable_with_the_setting_named(monkeypatch):
    class Unconfigured:
        async def artifact(self, job_id, name):
            raise RuntimeError("the AI job runner is not configured: set AI_JOB_RUNNER_URL")

    _runner_seam(monkeypatch, Unconfigured)
    response = client().get("/api/ai-core/jobs/job-1/artifacts/report.json")
    assert response.status_code == 503
    assert "AI_JOB_RUNNER_URL" in str(response.json()["detail"])


def test_an_unreachable_runner_makes_the_history_unavailable_not_empty(monkeypatch):
    """ "Nothing has ever run here" and "I cannot ask" are different facts."""

    class Unconfigured:
        async def list_jobs(self, *, limit=None):
            raise RuntimeError("the AI job runner is not configured: set AI_JOB_RUNNER_URL")

    _runner_seam(monkeypatch, Unconfigured)
    response = client().get("/api/ai-core/jobs")
    assert response.status_code == 503
    detail = str(response.json()["detail"])
    assert "AI_JOB_RUNNER_URL" in detail, f"the refusal does not name the setting to fix: {detail}"
    assert "jobs" not in response.json(), "an unavailable history answered with an empty list"
