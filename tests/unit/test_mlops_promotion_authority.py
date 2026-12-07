"""Model activation is a superadmin-plus-2FA action, not an admin action."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import ml_ops
from api.auth import TokenPayload, get_current_user


class _ChampionChallenger:
    def __init__(self, result: bool = True) -> None:
        self.result = result
        self.calls: list[tuple[object, str]] = []

    async def promote_if_ready(self, shadow: object, version_id: str, *, approved_run: object = None) -> bool:
        self.calls.append((shadow, version_id))
        return self.result


class _Pipeline:
    def __init__(self, challenger: _ChampionChallenger) -> None:
        self._champion_challenger = challenger
        self._shadow = object()


def _client_for(user: TokenPayload) -> TestClient:
    app = FastAPI()
    app.include_router(ml_ops.router)
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


def test_admin_cannot_promote_a_model(monkeypatch) -> None:
    challenger = _ChampionChallenger()
    pipeline = _Pipeline(challenger)
    monkeypatch.setattr("ml.continuous_learning.get_continuous_learning_pipeline", lambda: pipeline)
    client = _client_for(TokenPayload(sub="admin-1", role="admin", two_factor_verified=True))

    response = client.post("/api/mlops/promote/candidate-v2")

    assert response.status_code == 403
    assert challenger.calls == []


def test_superadmin_without_verified_2fa_cannot_promote_a_model(monkeypatch) -> None:
    challenger = _ChampionChallenger()
    pipeline = _Pipeline(challenger)
    monkeypatch.setattr("ml.continuous_learning.get_continuous_learning_pipeline", lambda: pipeline)
    client = _client_for(TokenPayload(sub="superadmin-1", role="superadmin", two_factor_verified=False))

    response = client.post("/api/mlops/promote/candidate-v2")

    assert response.status_code == 403
    assert challenger.calls == []


def test_verified_superadmin_can_request_a_ready_model_promotion(monkeypatch, tmp_path) -> None:
    # M-04: the caller approves the challenger's tracker run (proposed by someone else).
    from ml.experiment_tracker import DatasetRef, ExperimentStore

    store = ExperimentStore(tmp_path / "runs.jsonl")
    rid = store.start_run(
        author="alice",
        git_commit="abcdef1",
        entrypoint="ml/continuous_learning.py",
        datasets=[DatasetRef("d", "0" * 64)],
        feature_set_id="fs",
        hyperparameters={"version_id": "candidate-v2"},
        seed=0,
    )
    store.finish_run(rid, metrics={"oos_accuracy": 0.6})
    monkeypatch.setenv("HOPEFX_EXPERIMENT_STORE", str(tmp_path / "runs.jsonl"))
    challenger = _ChampionChallenger(result=True)
    pipeline = _Pipeline(challenger)
    monkeypatch.setattr("ml.continuous_learning.get_continuous_learning_pipeline", lambda: pipeline)
    client = _client_for(TokenPayload(sub="superadmin-1", role="superadmin", two_factor_verified=True))

    response = client.post("/api/mlops/promote/candidate-v2", params={"run_id": rid})

    assert response.status_code == 200
    assert response.json()["status"] == "success"
    assert challenger.calls == [(pipeline._shadow, "candidate-v2")]
