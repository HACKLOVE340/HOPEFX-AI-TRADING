"""Admin model controls use authoritative registry selection and actual reload."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException

pytestmark = pytest.mark.unit


def isolate_handoff(monkeypatch, registry, reload_result):
    import api.superadmin.ml_ai as routes
    import ml.inference_engine as inference
    import ml.model_registry as models

    reload_model = Mock(return_value=reload_result)
    monkeypatch.setattr(routes, "_log_superadmin_action", Mock())
    monkeypatch.setattr(models, "get_registry", lambda: registry)
    monkeypatch.setattr(inference, "get_inference_engine", lambda: SimpleNamespace(reload_model=reload_model))
    return routes, reload_model


@pytest.mark.asyncio
@pytest.mark.parametrize("reload_result", [True, False])
async def test_rollback_selects_qualified_retired_model_and_requires_reload(tmp_path, monkeypatch, reload_result):
    from ml.model_registry import ModelRegistry

    registry = ModelRegistry(tmp_path / "registry.json")
    for name in ("previous", "current", "new_staging"):
        artifact = tmp_path / f"{name}.pkl"
        artifact.write_bytes(name.encode())
        registry.register(name, artifact)
    manifest = registry._load()
    manifest["active_version"] = "current"
    manifest["versions"]["previous"].update(state="retired", promoted_at="2026-10-01T00:00:00+00:00")
    manifest["versions"]["current"].update(state="active", promoted_at="2026-10-02T00:00:00+00:00")
    registry._save(manifest)
    routes, reload_model = isolate_handoff(monkeypatch, registry, reload_result)

    if reload_result:
        result = await routes.rollback_model("current", user=None)
        assert result["rolled_back_to"] == "previous"
    else:
        with pytest.raises(HTTPException) as error:
            await routes.rollback_model("current", user=None)
        assert error.value.status_code == 503
    assert registry.active_version()["name"] == "previous"
    reload_model.assert_called_once_with()


@pytest.mark.asyncio
async def test_staging_only_has_no_qualified_rollback_target(tmp_path, monkeypatch):
    from ml.model_registry import ModelRegistry

    registry = ModelRegistry(tmp_path / "registry.json")
    artifact = tmp_path / "candidate.pkl"
    artifact.write_bytes(b"candidate")
    registry.register("candidate", artifact)
    before = registry._path.read_bytes()
    routes, reload_model = isolate_handoff(monkeypatch, registry, True)
    with pytest.raises(HTTPException) as error:
        await routes.rollback_model("current", user=None)
    assert error.value.status_code == 404
    assert registry._path.read_bytes() == before
    reload_model.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("reload_result", [True, False])
async def test_deploy_uses_registry_promotion_and_requires_reload(monkeypatch, reload_result):
    registry = SimpleNamespace(promote=Mock())
    routes, reload_model = isolate_handoff(monkeypatch, registry, reload_result)
    body = routes.DeployModelBody(model="qualified-candidate", version="recorded-version")
    if reload_result:
        result = await routes.deploy_model(body, user=None)
        assert result["status"] == "deployed"
    else:
        with pytest.raises(HTTPException) as error:
            await routes.deploy_model(body, user=None)
        assert error.value.status_code == 503
    registry.promote.assert_called_once_with("qualified-candidate")
    reload_model.assert_called_once_with()
