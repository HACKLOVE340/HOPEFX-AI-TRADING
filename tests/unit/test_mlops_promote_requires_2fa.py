"""POST /api/mlops/promote/{version_id} requires a TOTP-verified superadmin token."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from api.auth import TokenPayload, require_role
from api.ml_ops import router

pytestmark = pytest.mark.unit

_PIPELINE_TARGET = "ml.continuous_learning.get_continuous_learning_pipeline"


def _app(user: TokenPayload | None = None) -> FastAPI:
    """Minimal app with the real route and 2FA checks, overriding only role extraction."""
    app = FastAPI()
    app.include_router(router)
    if user is not None:
        app.dependency_overrides[require_role("admin")] = lambda: user
        app.dependency_overrides[require_role("superadmin")] = lambda: user
    return app


def _pipeline() -> MagicMock:
    pipeline = MagicMock()
    pipeline._champion_challenger.promote_if_ready = AsyncMock(return_value=True)
    return pipeline


def test_gate_refuses_admin_token_even_when_totp_claim_is_present():
    from api.ml_ops import _require_admin_2fa_claim

    with pytest.raises(HTTPException) as exc:
        _require_admin_2fa_claim(TokenPayload(sub="admin-1", role="admin", two_factor_verified=True))
    assert exc.value.status_code == 403


def test_gate_refuses_superadmin_token_without_totp_claim():
    from api.ml_ops import _require_admin_2fa_claim

    with pytest.raises(HTTPException) as exc:
        _require_admin_2fa_claim(TokenPayload(sub="superadmin-1", role="superadmin", two_factor_verified=False))
    assert exc.value.status_code == 403


def test_gate_accepts_superadmin_token_with_totp_claim():
    from api.ml_ops import _require_admin_2fa_claim

    user = TokenPayload(sub="superadmin-1", role="superadmin", two_factor_verified=True)
    assert _require_admin_2fa_claim(user) is user


def test_promote_route_refuses_admin_even_with_totp_and_never_touches_pipeline():
    pipeline = _pipeline()
    app = _app(TokenPayload(sub="admin-1", role="admin", two_factor_verified=True))
    with patch(_PIPELINE_TARGET, return_value=pipeline):
        resp = TestClient(app).post(f"{router.prefix}/promote/v-test")
    assert resp.status_code == 403, resp.text[:200]
    pipeline._champion_challenger.promote_if_ready.assert_not_called()


def test_promote_route_refuses_superadmin_without_totp_and_never_touches_pipeline():
    pipeline = _pipeline()
    app = _app(TokenPayload(sub="superadmin-1", role="superadmin", two_factor_verified=False))
    with patch(_PIPELINE_TARGET, return_value=pipeline):
        resp = TestClient(app).post(f"{router.prefix}/promote/v-test")
    assert resp.status_code == 403, resp.text[:200]
    pipeline._champion_challenger.promote_if_ready.assert_not_called()


def test_promote_route_reaches_pipeline_only_with_superadmin_and_totp(tmp_path, monkeypatch):
    # M-04: the route also needs the challenger's tracker run, approved by the caller.
    from ml.experiment_tracker import DatasetRef, ExperimentStore

    store = ExperimentStore(tmp_path / "runs.jsonl")
    rid = store.start_run(
        author="alice",
        git_commit="abcdef1",
        entrypoint="ml/continuous_learning.py",
        datasets=[DatasetRef("d", "0" * 64)],
        feature_set_id="fs",
        hyperparameters={"version_id": "v-test"},
        seed=0,
    )
    store.finish_run(rid, metrics={"oos_accuracy": 0.6})
    monkeypatch.setenv("HOPEFX_EXPERIMENT_STORE", str(tmp_path / "runs.jsonl"))
    pipeline = _pipeline()
    app = _app(TokenPayload(sub="superadmin-1", role="superadmin", two_factor_verified=True))
    with patch(_PIPELINE_TARGET, return_value=pipeline):
        resp = TestClient(app).post(f"{router.prefix}/promote/v-test", params={"run_id": rid})
    assert resp.status_code == 200, resp.text[:200]
    pipeline._champion_challenger.promote_if_ready.assert_awaited_once()


def _activation_body() -> dict:
    return {
        "tenant_id": "tenant-alpha",
        "expected_active_manifest_id": None,
        "idempotency_key": "activation-1",
        "approval_note": "Reviewed holdout, leakage, costs, and live-feed compatibility.",
        "reviewed_leakage": True,
        "reviewed_oos": True,
        "reviewed_costs_and_risk": True,
        "reviewed_live_feed": True,
    }


def test_shared_rl_activation_refuses_admin_even_with_totp():
    app = _app(TokenPayload(sub="admin-1", role="admin", two_factor_verified=True))
    response = TestClient(app).post(
        f"{router.prefix}/shared-rl/candidates/{'a' * 64}/activate",
        json=_activation_body(),
    )
    assert response.status_code == 403, response.text[:200]


def test_shared_rl_activation_refuses_superadmin_without_totp():
    app = _app(TokenPayload(sub="superadmin-1", role="superadmin", two_factor_verified=False))
    response = TestClient(app).post(
        f"{router.prefix}/shared-rl/candidates/{'a' * 64}/activate",
        json=_activation_body(),
    )
    assert response.status_code == 403, response.text[:200]


def test_shared_rl_activation_reaches_service_only_with_superadmin_and_totp(monkeypatch):
    from ml.shared_serving import ActivationResult

    captured = {}
    monkeypatch.setattr("database.connection.SessionLocal", lambda: None)

    def activate(store, candidate_id, *, actor_id, review):
        captured.update(
            tenant_id=store.tenant_id,
            candidate_id=candidate_id,
            actor_id=actor_id,
            reviewed=review.reviewed_leakage
            and review.reviewed_oos
            and review.reviewed_costs_and_risk
            and review.reviewed_live_feed,
        )
        return ActivationResult(candidate_id, "b" * 64, "XAU_USD", "H1", 3, "event-id")

    monkeypatch.setattr("ml.shared_serving.activate_shared_candidate", activate)
    app = _app(TokenPayload(sub="superadmin-1", role="superadmin", two_factor_verified=True))
    response = TestClient(app).post(
        f"{router.prefix}/shared-rl/candidates/{'a' * 64}/activate",
        json=_activation_body(),
    )
    assert response.status_code == 200, response.text[:200]
    assert captured == {
        "tenant_id": "tenant-alpha",
        "candidate_id": "a" * 64,
        "actor_id": "superadmin-1",
        "reviewed": True,
    }


def _deactivation_body() -> dict:
    return {
        "tenant_id": "tenant-alpha",
        "expected_active_manifest_id": "a" * 64,
        "idempotency_key": "deactivation-1",
        "approval_note": "Disable the active candidate after safety review.",
    }


def test_shared_rl_deactivation_refuses_admin_even_with_totp():
    app = _app(TokenPayload(sub="admin-1", role="admin", two_factor_verified=True))
    response = TestClient(app).post(
        f"{router.prefix}/shared-rl/tenant-alpha/XAU_USD/H1/deactivate",
        json=_deactivation_body(),
    )
    assert response.status_code == 403, response.text[:200]


def test_shared_rl_deactivation_refuses_superadmin_without_totp():
    app = _app(TokenPayload(sub="superadmin-1", role="superadmin", two_factor_verified=False))
    response = TestClient(app).post(
        f"{router.prefix}/shared-rl/tenant-alpha/XAU_USD/H1/deactivate",
        json=_deactivation_body(),
    )
    assert response.status_code == 403, response.text[:200]


def test_shared_rl_deactivation_reaches_service_only_with_superadmin_and_totp(monkeypatch):
    from ml.shared_serving import DeactivationResult

    captured = {}
    monkeypatch.setattr("database.connection.SessionLocal", lambda: None)

    def deactivate(store, symbol, timeframe, **kwargs):
        captured.update(tenant_id=store.tenant_id, symbol=symbol, timeframe=timeframe, **kwargs)
        return DeactivationResult(symbol, timeframe, 5, "event-id", None)

    monkeypatch.setattr("ml.shared_serving.deactivate_shared_policy", deactivate)
    app = _app(TokenPayload(sub="superadmin-1", role="superadmin", two_factor_verified=True))
    response = TestClient(app).post(
        f"{router.prefix}/shared-rl/tenant-alpha/XAU_USD/H1/deactivate",
        json=_deactivation_body(),
    )
    assert response.status_code == 200, response.text[:200]
    assert response.json()["serving_state"] == "not_serving"
    assert captured == {
        "tenant_id": "tenant-alpha",
        "symbol": "XAU_USD",
        "timeframe": "H1",
        "expected_active_manifest_id": "a" * 64,
        "actor_id": "superadmin-1",
        "idempotency_key": "deactivation-1",
        "approval_note": "Disable the active candidate after safety review.",
    }
