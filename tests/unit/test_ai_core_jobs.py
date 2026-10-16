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
