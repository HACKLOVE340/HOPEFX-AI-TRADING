"""M-04: a challenger is promoted only on an approval by someone other than its proposer.

`ChampionChallenger.promote_if_ready` used to promote on its statistical gates
alone, and `POST /api/mlops/promote/{version_id}` let the calling superadmin
promote with no record of who proposed the model. Now the challenger's
training run in `ml/experiment_tracker.py` must carry an approval recorded by
`ExperimentStore.approve`, which refuses the run's author (directive 16: no
self-approval at model promotion). The statistical gates are unchanged.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, require_role
from ml.experiment_tracker import DatasetRef, ExperimentStore, TrackerError

pytestmark = pytest.mark.unit

SHA = "0" * 64


def _run(store: ExperimentStore, version_id: str = "v2", author: str = "alice") -> str:
    rid = store.start_run(
        author=author,
        git_commit="abcdef1",
        entrypoint="ml/continuous_learning.py",
        datasets=[DatasetRef("d", SHA)],
        feature_set_id="fs",
        hyperparameters={"version_id": version_id},
        seed=0,
    )
    store.finish_run(rid, metrics={"oos_accuracy": 0.6})
    return rid


def _ready_shadow():
    from tests.unit.test_ml_continuous_learning import TestPromoteIfReady

    return TestPromoteIfReady()._ready_shadow()


@pytest.mark.asyncio
async def test_no_approved_run_means_no_promotion():
    from ml.continuous_learning import ChampionChallenger

    registry = MagicMock()
    assert await ChampionChallenger(model_registry=registry).promote_if_ready(_ready_shadow(), "v2") is False
    registry.promote.assert_not_called()


@pytest.mark.asyncio
async def test_an_unapproved_run_means_no_promotion(tmp_path):
    from ml.continuous_learning import ChampionChallenger

    store = ExperimentStore(tmp_path / "runs.jsonl")
    run = store.get(_run(store))
    registry = MagicMock()
    ok = await ChampionChallenger(model_registry=registry).promote_if_ready(_ready_shadow(), "v2", approved_run=run)
    assert ok is False
    registry.promote.assert_not_called()


@pytest.mark.asyncio
async def test_a_run_for_another_version_does_not_approve_this_one(tmp_path):
    from ml.continuous_learning import ChampionChallenger

    store = ExperimentStore(tmp_path / "runs.jsonl")
    rid = _run(store, version_id="v9")
    store.approve(rid, "bob")
    registry = MagicMock()
    ok = await ChampionChallenger(model_registry=registry).promote_if_ready(
        _ready_shadow(), "v2", approved_run=store.get(rid)
    )
    assert ok is False
    registry.promote.assert_not_called()


@pytest.mark.asyncio
async def test_a_second_persons_approval_lets_the_gates_decide(tmp_path):
    from ml.continuous_learning import ChampionChallenger

    store = ExperimentStore(tmp_path / "runs.jsonl")
    rid = _run(store)
    store.approve(rid, "bob")
    registry = MagicMock()
    ok = await ChampionChallenger(model_registry=registry).promote_if_ready(
        _ready_shadow(), "v2", approved_run=store.get(rid)
    )
    assert ok is True
    registry.promote.assert_called_once_with("v2")


def test_the_proposer_cannot_approve_their_own_run(tmp_path):
    store = ExperimentStore(tmp_path / "runs.jsonl")
    rid = _run(store, author="superadmin-1")
    with pytest.raises(TrackerError):
        store.approve(rid, "superadmin-1")


def _app(user: TokenPayload) -> FastAPI:
    from api.ml_ops import router

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[require_role("admin")] = lambda: user
    app.dependency_overrides[require_role("superadmin")] = lambda: user
    return app


def _pipeline():
    pipeline = MagicMock()
    pipeline._champion_challenger.promote_if_ready = AsyncMock(return_value=True)
    return pipeline


def _client(tmp_path, user):
    from api.ml_ops import router

    return TestClient(_app(user)), router.prefix


def test_the_route_requires_a_run_id(tmp_path):
    user = TokenPayload(sub="bob", role="superadmin", two_factor_verified=True)
    pipeline = _pipeline()
    client, prefix = _client(tmp_path, user)
    with patch("ml.continuous_learning.get_continuous_learning_pipeline", return_value=pipeline):
        resp = client.post(f"{prefix}/promote/v2")
    assert resp.status_code == 422
    pipeline._champion_challenger.promote_if_ready.assert_not_called()


def test_the_route_refuses_the_proposer_as_approver(tmp_path, monkeypatch):
    store = ExperimentStore(tmp_path / "runs.jsonl")
    rid = _run(store, author="bob")
    monkeypatch.setenv("HOPEFX_EXPERIMENT_STORE", str(tmp_path / "runs.jsonl"))
    user = TokenPayload(sub="bob", role="superadmin", two_factor_verified=True)
    pipeline = _pipeline()
    client, prefix = _client(tmp_path, user)
    with patch("ml.continuous_learning.get_continuous_learning_pipeline", return_value=pipeline):
        resp = client.post(f"{prefix}/promote/v2", params={"run_id": rid})
    assert resp.status_code == 403
    pipeline._champion_challenger.promote_if_ready.assert_not_called()


def test_the_route_records_a_second_persons_approval_and_passes_the_run(tmp_path, monkeypatch):
    store = ExperimentStore(tmp_path / "runs.jsonl")
    rid = _run(store, author="alice")
    monkeypatch.setenv("HOPEFX_EXPERIMENT_STORE", str(tmp_path / "runs.jsonl"))
    user = TokenPayload(sub="bob", role="superadmin", two_factor_verified=True)
    pipeline = _pipeline()
    client, prefix = _client(tmp_path, user)
    with patch("ml.continuous_learning.get_continuous_learning_pipeline", return_value=pipeline):
        resp = client.post(f"{prefix}/promote/v2", params={"run_id": rid})
    assert resp.status_code == 200, resp.text
    assert store.get(rid).approvals == ("bob",)
    kwargs = pipeline._champion_challenger.promote_if_ready.await_args.kwargs
    assert kwargs["approved_run"].run_id == rid
