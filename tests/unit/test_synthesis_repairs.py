"""Regression coverage for verified arena backlog repairs."""

from __future__ import annotations

import json
from pathlib import Path

import pytest


def test_model_registry_refuses_quarantined_active_pointer(tmp_path: Path) -> None:
    from ml.model_registry import ModelRegistry

    manifest = tmp_path / "registry.json"
    manifest.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "active_version": "contaminated",
                "versions": {
                    "contaminated": {
                        "name": "contaminated",
                        "state": "quarantined",
                        "file": "model.pkl",
                    }
                },
            }
        )
    )

    assert ModelRegistry(registry_path=manifest).active_version() is None


def test_model_registry_returns_only_explicitly_active_pointer(tmp_path: Path) -> None:
    from ml.model_registry import ModelRegistry

    manifest = tmp_path / "registry.json"
    manifest.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "active_version": "approved",
                "versions": {
                    "approved": {
                        "name": "approved",
                        "state": "active",
                        "file": "model.pkl",
                    }
                },
            }
        )
    )

    active_version = ModelRegistry(registry_path=manifest).active_version()
    assert active_version is not None
    assert active_version["name"] == "approved"


@pytest.mark.asyncio
async def test_prop_firm_acknowledgement_refuses_unacknowledged_persistence(monkeypatch: pytest.MonkeyPatch) -> None:
    from api import prop_firm
    from api.auth import TokenPayload
    from fastapi import HTTPException

    monkeypatch.setattr(prop_firm, "_get_alerts", lambda _user_id: [{"alert_id": "a-1", "acknowledged": False}])
    monkeypatch.setattr(prop_firm, "db_set", lambda *_args, **_kwargs: False)

    with pytest.raises(HTTPException) as exc_info:
        await prop_firm.acknowledge_breach_alert("a-1", TokenPayload(sub="owner", role="professional"))

    assert exc_info.value.status_code == 503
    assert "durably saved" in str(exc_info.value.detail)


def test_helm_read_only_workloads_wire_kill_switch_to_writable_state() -> None:
    api_deployment = Path("helm/hopefx/templates/deployment.yaml").read_text()
    trading_deployment = Path("helm/hopefx/templates/deployment-trading.yaml").read_text()

    assert "KILL_SWITCH_FLAG_FILE" in api_deployment
    assert "value: /app/state/kill_switch.flag" in api_deployment
    assert "name: kill-switch-state" in api_deployment
    assert "mountPath: /app/state" in api_deployment
    assert "KILL_SWITCH_FLAG_FILE" in trading_deployment
    assert "value: /app/state/kill_switch.flag" in trading_deployment
    assert "name: trading-state" in trading_deployment
    assert "mountPath: /app/state" in trading_deployment
