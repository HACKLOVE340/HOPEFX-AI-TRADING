"""POST /api/mlops/promote/{version_id} requires a TOTP-verified admin token.

Owner decision Q-A (2026-10-20): promoting a shadow model to production needs
2FA on top of the admin role. The 2FA claim is issued at login only when TOTP
was completed (auth/service.py), so an admin token without it must be refused
before the continuous-learning pipeline is touched.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from api.auth import TokenPayload, require_role
from api.ml_ops import router

pytestmark = pytest.mark.unit

_PIPELINE_TARGET = "ml.continuous_learning.get_continuous_learning_pipeline"


def _app(user: TokenPayload | None = None) -> FastAPI:
    """Minimal app with the real ml_ops router; the role gate is overridden, the 2FA gate is not."""
    app = FastAPI()
    app.include_router(router)
    if user is not None:
        app.dependency_overrides[require_role("admin")] = lambda: user
    return app


def _pipeline() -> MagicMock:
    pipeline = MagicMock()
    pipeline._champion_challenger.promote_if_ready = AsyncMock(return_value=True)
    return pipeline


def test_gate_refuses_admin_token_without_totp_claim():
    from api.ml_ops import _require_admin_2fa_claim

    with pytest.raises(HTTPException) as exc:
        _require_admin_2fa_claim(TokenPayload(sub="admin-1", role="admin", two_factor_verified=False))
    assert exc.value.status_code == 403


def test_gate_accepts_admin_token_with_totp_claim():
    from api.ml_ops import _require_admin_2fa_claim

    user = TokenPayload(sub="admin-1", role="admin", two_factor_verified=True)
    assert _require_admin_2fa_claim(user) is user


def test_promote_route_refuses_without_totp_and_never_touches_pipeline():
    pipeline = _pipeline()
    app = _app(TokenPayload(sub="admin-1", role="admin", two_factor_verified=False))
    with patch(_PIPELINE_TARGET, return_value=pipeline):
        resp = TestClient(app).post(f"{router.prefix}/promote/v-test")
    assert resp.status_code == 403, resp.text[:200]
    pipeline._champion_challenger.promote_if_ready.assert_not_called()


def test_promote_route_reaches_pipeline_with_totp():
    pipeline = _pipeline()
    app = _app(TokenPayload(sub="admin-1", role="admin", two_factor_verified=True))
    with patch(_PIPELINE_TARGET, return_value=pipeline):
        resp = TestClient(app).post(f"{router.prefix}/promote/v-test")
    assert resp.status_code == 200, resp.text[:200]
    pipeline._champion_challenger.promote_if_ready.assert_awaited_once()
