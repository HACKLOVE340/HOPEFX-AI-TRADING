# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Render the deployment, including configurations it must refuse."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


def _render(*overrides):
    helm = os.getenv("HOPEFX_HELM_BIN") or shutil.which("helm")
    if not helm:
        pytest.skip("Helm is unavailable; chart rendering is unverified")
    command = [
        helm,
        "template",
        "scale-test",
        str(ROOT / "helm/hopefx"),
        "--set",
        "image.digest=sha256:" + "a" * 64,
    ]
    for value in overrides:
        command.extend(["--set", value])
    return subprocess.run(command, capture_output=True, text=True, check=False)


def test_multiple_replicas_cannot_use_per_pod_redis():
    result = _render("replicaCount=2")
    assert result.returncode != 0
    assert "shared" in result.stderr.lower()


def test_autoscaling_cannot_bypass_shared_state_validation():
    result = _render("autoscaling.enabled=true")
    assert result.returncode != 0
    assert "shared" in result.stderr.lower()


@pytest.mark.parametrize(
    "redis_url",
    ["redis://localhost:6379/0", "redis://127.0.0.1:6379/0", "redis://[::1]:6379/0"],
)
def test_external_mode_refuses_a_loopback_redis(redis_url):
    result = _render("redis.sidecar.enabled=false", "env.REDIS_URL=" + redis_url)
    assert result.returncode != 0


def test_shared_redis_alone_does_not_make_sqlite_scalable():
    result = _render(
        "replicaCount=2",
        "redis.sidecar.enabled=false",
        "env.REDIS_URL=redis://shared-redis:6379/0",
    )
    assert result.returncode != 0
    assert "postgresql" in result.stderr.lower()


def test_shared_services_do_not_make_a_read_write_once_volume_multinode():
    result = _render(
        "replicaCount=2",
        "redis.sidecar.enabled=false",
        "env.REDIS_URL=redis://shared-redis:6379/0",
        "secrets.DATABASE_URL=postgresql://shared-db:5432/hopefx",
    )
    assert result.returncode != 0
    assert "readwritemany" in result.stderr.lower()


def test_renderable_shared_profile_has_no_local_redis_and_keeps_one_trading_writer():
    result = _render(
        "replicaCount=2",
        "redis.sidecar.enabled=false",
        "env.REDIS_URL=redis://shared-redis:6379/0",
        "secrets.DATABASE_URL=postgresql://shared-db:5432/hopefx",
        "persistence.enabled=false",
        "scaling.readinessConfirmed=true",
    )
    assert result.returncode == 0, result.stderr
    docs = list(yaml.safe_load_all(result.stdout))
    deployments = [doc for doc in docs if doc and doc.get("kind") == "Deployment"]
    api = next(doc for doc in deployments if not doc["metadata"]["name"].endswith("-trading"))
    trading = next(doc for doc in deployments if doc["metadata"]["name"].endswith("-trading"))
    assert api["spec"]["replicas"] == 2
    assert [container["name"] for container in api["spec"]["template"]["spec"]["containers"]] == ["hopefx"]
    assert trading["spec"]["replicas"] == 1
    assert trading["spec"]["strategy"]["type"] == "Recreate"


def test_local_state_profile_does_not_overlap_workers_during_rollout():
    result = _render()
    assert result.returncode == 0, result.stderr
    docs = list(yaml.safe_load_all(result.stdout))
    api = next(
        doc
        for doc in docs
        if doc and doc.get("kind") == "Deployment" and not doc["metadata"]["name"].endswith("-trading")
    )
    assert api["spec"]["strategy"]["type"] == "Recreate"


def test_operator_confirmation_is_required_after_the_prerequisites():
    result = _render(
        "replicaCount=2",
        "redis.sidecar.enabled=false",
        "env.REDIS_URL=redis://shared-redis:6379/0",
        "secrets.DATABASE_URL=postgresql://shared-db:5432/hopefx",
        "persistence.enabled=false",
    )
    assert result.returncode != 0
    assert "readinessConfirmed" in result.stderr


def test_multiple_trading_writers_are_refused():
    result = _render("trading.replicaCount=2")
    assert result.returncode != 0
    assert "trading" in result.stderr.lower()


def test_shared_profile_cannot_disable_shared_job_admission():
    result = _render(
        "replicaCount=2",
        "redis.sidecar.enabled=false",
        "env.REDIS_URL=redis://shared-redis:6379/0",
        "secrets.DATABASE_URL=postgresql://shared-db:5432/hopefx",
        "persistence.enabled=false",
        "scaling.readinessConfirmed=true",
        "env.HOPEFX_AI_REQUIRE_SHARED_JOBS=false",
    )
    assert result.returncode != 0
    assert "HOPEFX_AI_REQUIRE_SHARED_JOBS" in result.stderr
