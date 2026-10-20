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


def test_job_submit_requires_operator_binding_and_uses_typed_catalog(monkeypatch):
    class FakeClient:
        async def submit(self, body):
            return {"job_id": "job-1", "job_type": body.job_type, "status": "queued"}

    monkeypatch.setattr("api.ai_core_jobs.RunnerClient", FakeClient)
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
