"""deploy.py: the deploy, health-check, rollback and dry-run paths (MASTER_OUTSTANDING §A21).

``subprocess.run``, ``urllib.request.urlopen`` and ``time.sleep`` are replaced, so
no command runs and no host is contacted.
"""

from __future__ import annotations

import importlib
import runpy
import subprocess
import sys
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def dp(monkeypatch):
    sys.path.insert(0, str(REPO))
    try:
        module = importlib.import_module("deploy")
    finally:
        sys.path.pop(0)
    monkeypatch.setattr(module.time, "sleep", lambda *_a: None)
    return module


class _Runs:
    """Records every subprocess.run call and answers with a fixed return code."""

    def __init__(self, returncode: int = 0, stdout: str = ""):
        self.calls: list[list[str]] = []
        self.returncode = returncode
        self.stdout = stdout

    def __call__(self, cmd, **_kwargs):
        self.calls.append(list(cmd))
        return SimpleNamespace(returncode=self.returncode, stdout=self.stdout, stderr="")


@pytest.fixture
def runs(dp, monkeypatch):
    recorder = _Runs()
    monkeypatch.setattr(dp.subprocess, "run", recorder)
    return recorder


# ── _run and the availability probes ──────────────────────────────────────────


def test_run_skips_the_command_in_dry_run(dp, monkeypatch):
    def _never(*_a, **_k):
        raise AssertionError("dry-run must not execute")

    monkeypatch.setattr(dp.subprocess, "run", _never)
    result = dp._run(["docker", "compose", "up"], dry_run=True)
    assert result.returncode == 0


def test_run_executes_the_command_otherwise(dp, runs):
    dp._run(["docker", "compose", "version"])
    assert runs.calls == [["docker", "compose", "version"]]


def test_compose_and_kubernetes_probes_report_availability(dp, monkeypatch):
    monkeypatch.setattr(dp.subprocess, "run", _Runs(returncode=0))
    assert dp.DeploymentManager._is_compose_available() is True
    assert dp.DeploymentManager._is_kubernetes_available() is True
    monkeypatch.setattr(dp.subprocess, "run", _Runs(returncode=1))
    assert dp.DeploymentManager._is_compose_available() is False
    assert dp.DeploymentManager._is_kubernetes_available() is False


def test_missing_tools_mean_unavailable(dp, monkeypatch):
    def _missing(*_a, **_k):
        raise FileNotFoundError("docker")

    monkeypatch.setattr(dp.subprocess, "run", _missing)
    assert dp.DeploymentManager._is_compose_available() is False
    assert dp.DeploymentManager._is_kubernetes_available() is False


def test_a_hanging_probe_means_unavailable(dp, monkeypatch):
    def _hang(*_a, **_k):
        raise subprocess.TimeoutExpired(cmd="kubectl", timeout=5)

    monkeypatch.setattr(dp.subprocess, "run", _hang)
    assert dp.DeploymentManager._is_kubernetes_available() is False


# ── recording the current image ──────────────────────────────────────────────


def test_the_current_image_is_recorded_when_docker_knows_it(dp, monkeypatch):
    manager = dp.DeploymentManager(environments=["production"])
    monkeypatch.setattr(dp.subprocess, "run", _Runs(returncode=0, stdout="sha256:abc\n"))
    manager._record_current_state("production")
    assert manager._previous_image == "sha256:abc"


def test_an_unknown_image_is_not_recorded(dp, monkeypatch):
    manager = dp.DeploymentManager(environments=["production"])
    monkeypatch.setattr(dp.subprocess, "run", _Runs(returncode=1))
    manager._record_current_state("production")
    assert manager._previous_image is None


def test_no_docker_binary_is_tolerated_when_recording(dp, monkeypatch):
    manager = dp.DeploymentManager(environments=["production"])

    def _missing(*_a, **_k):
        raise FileNotFoundError("docker")

    monkeypatch.setattr(dp.subprocess, "run", _missing)
    manager._record_current_state("production")
    assert manager._previous_image is None


# ── deploy() ─────────────────────────────────────────────────────────────────


def test_an_unknown_environment_is_refused(dp, runs):
    manager = dp.DeploymentManager(environments=["production"])
    assert manager.deploy("moon") is False
    assert runs.calls == []


def test_a_successful_compose_deploy_returns_true(dp, monkeypatch):
    manager = dp.DeploymentManager(environments=["production"], dry_run=True)
    monkeypatch.setattr(dp.DeploymentManager, "_is_compose_available", staticmethod(lambda: False))
    monkeypatch.setattr(dp.DeploymentManager, "_is_kubernetes_available", staticmethod(lambda: False))
    assert manager.deploy("production") is True


def test_a_failed_health_check_rolls_back_and_returns_false(dp, monkeypatch):
    manager = dp.DeploymentManager(environments=["production"])
    rolled = []
    monkeypatch.setattr(dp.DeploymentManager, "_record_current_state", lambda self, env: None)
    monkeypatch.setattr(dp.DeploymentManager, "_pull_images", lambda self, env: None)
    monkeypatch.setattr(dp.DeploymentManager, "_apply_deployment", lambda self, env: None)
    monkeypatch.setattr(dp.DeploymentManager, "check_health", lambda self, env: False)
    monkeypatch.setattr(dp.DeploymentManager, "rollback", lambda self, env: rolled.append(env) or True)
    assert manager.deploy("production") is False
    assert rolled == ["production"]


def test_a_failed_command_rolls_back_and_returns_false(dp, monkeypatch):
    manager = dp.DeploymentManager(environments=["production"])
    rolled = []
    monkeypatch.setattr(dp.DeploymentManager, "_record_current_state", lambda self, env: None)

    def _fail(self, env):
        raise subprocess.CalledProcessError(1, ["docker", "compose", "pull"])

    monkeypatch.setattr(dp.DeploymentManager, "_pull_images", _fail)
    monkeypatch.setattr(dp.DeploymentManager, "rollback", lambda self, env: rolled.append(env) or True)
    assert manager.deploy("production") is False
    assert rolled == ["production"]


# ── check_health() ───────────────────────────────────────────────────────────


class _Response:
    def __init__(self, status: int):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


def test_health_check_is_skipped_in_dry_run(dp, monkeypatch):
    def _never(*_a, **_k):
        raise AssertionError("dry-run must not call the network")

    monkeypatch.setattr("urllib.request.urlopen", _never)
    assert dp.DeploymentManager(environments=["production"], dry_run=True).check_health("production") is True


def test_an_environment_without_a_url_is_not_checked(dp, monkeypatch):
    monkeypatch.setitem(dp.HEALTH_ENDPOINTS, "staging", "")
    assert dp.DeploymentManager(environments=["staging"]).check_health("staging") is True


def test_a_healthy_endpoint_passes_on_the_first_attempt(dp, monkeypatch):
    monkeypatch.setitem(dp.HEALTH_ENDPOINTS, "development", "http://127.0.0.1:9/health")
    monkeypatch.setattr("urllib.request.urlopen", lambda url, timeout: _Response(200))
    assert dp.DeploymentManager(environments=["development"]).check_health("development") is True


def test_a_non_200_then_200_passes_after_retry(dp, monkeypatch):
    monkeypatch.setitem(dp.HEALTH_ENDPOINTS, "development", "http://127.0.0.1:9/health")
    statuses = iter([503, 200])
    monkeypatch.setattr("urllib.request.urlopen", lambda url, timeout: _Response(next(statuses)))
    assert dp.DeploymentManager(environments=["development"]).check_health("development") is True


def test_connection_errors_exhaust_the_retries(dp, monkeypatch):
    monkeypatch.setitem(dp.HEALTH_ENDPOINTS, "development", "http://127.0.0.1:9/health")
    attempts = []

    def _refuse(url, timeout):
        attempts.append(url)
        raise urllib.error.URLError("refused")

    monkeypatch.setattr("urllib.request.urlopen", _refuse)
    assert dp.DeploymentManager(environments=["development"]).check_health("development") is False
    assert len(attempts) == dp.HEALTH_CHECK_RETRIES


def test_the_development_check_uses_the_same_path_as_deploy_sh(dp):
    assert dp.HEALTH_ENDPOINTS["development"] == "http://localhost:8000/api/health/live"


def test_staging_and_production_have_no_built_in_host(dp, monkeypatch):
    monkeypatch.delenv("HOPEFX_STAGING_HEALTH_URL", raising=False)
    monkeypatch.delenv("HOPEFX_PRODUCTION_HEALTH_URL", raising=False)
    importlib.reload(dp)
    assert dp.HEALTH_ENDPOINTS["staging"] == ""
    assert dp.HEALTH_ENDPOINTS["production"] == ""


def test_an_operator_can_name_the_staging_and_production_hosts(dp, monkeypatch):
    monkeypatch.setenv("HOPEFX_STAGING_HEALTH_URL", "https://stg.example/health")
    monkeypatch.setenv("HOPEFX_PRODUCTION_HEALTH_URL", "https://prd.example/health")
    importlib.reload(dp)
    assert dp.HEALTH_ENDPOINTS["staging"] == "https://stg.example/health"
    assert dp.HEALTH_ENDPOINTS["production"] == "https://prd.example/health"


def test_an_environment_without_a_url_logs_how_to_set_one(dp, monkeypatch, caplog):
    monkeypatch.setitem(dp.HEALTH_ENDPOINTS, "production", "")
    with caplog.at_level("WARNING"):
        assert dp.DeploymentManager(environments=["production"]).check_health("production") is True
    assert any("HOPEFX_PRODUCTION_HEALTH_URL" in r.message for r in caplog.records)


# ── rollback() ───────────────────────────────────────────────────────────────


def test_rollback_uses_compose_when_kubernetes_is_absent(dp, monkeypatch):
    manager = dp.DeploymentManager(environments=["production"])
    monkeypatch.setattr(dp.DeploymentManager, "_is_kubernetes_available", staticmethod(lambda: False))
    monkeypatch.setattr(dp.DeploymentManager, "_rollback_compose", lambda self, env: "compose")
    assert manager.rollback("production") == "compose"


def test_rollback_uses_kubernetes_when_available(dp, monkeypatch):
    manager = dp.DeploymentManager(environments=["production"])
    monkeypatch.setattr(dp.DeploymentManager, "_is_kubernetes_available", staticmethod(lambda: True))
    monkeypatch.setattr(dp.DeploymentManager, "_rollback_kubernetes", lambda self, env: "k8s")
    assert manager.rollback("production") == "k8s"


def test_an_exception_during_rollback_is_reported_as_failure(dp, monkeypatch):
    manager = dp.DeploymentManager(environments=["production"])
    monkeypatch.setattr(dp.DeploymentManager, "_is_kubernetes_available", staticmethod(lambda: False))

    def _boom(self, env):
        raise RuntimeError("no docker")

    monkeypatch.setattr(dp.DeploymentManager, "_rollback_compose", _boom)
    assert manager.rollback("production") is False


def test_compose_rollback_restores_the_previous_image(dp, runs):
    manager = dp.DeploymentManager(environments=["production"])
    manager._previous_image = "sha256:old"
    assert manager._rollback_compose("production") is True
    assert ["docker", "tag", "sha256:old", "hopefx-trading:production"] in runs.calls
    assert runs.calls[-1][-2:] == ["up", "-d"]


def test_compose_rollback_without_a_previous_image_still_brings_the_stack_up(dp, runs):
    manager = dp.DeploymentManager(environments=["production"])
    assert manager._rollback_compose("production") is True
    assert not any(c[:2] == ["docker", "tag"] for c in runs.calls)


def test_a_failed_compose_rollback_command_returns_false(dp, monkeypatch):
    manager = dp.DeploymentManager(environments=["production"])

    def _fail(cmd, **_k):
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(dp, "_run", _fail)
    assert manager._rollback_compose("production") is False


def test_kubernetes_rollback_undoes_the_restart_and_waits(dp, runs):
    manager = dp.DeploymentManager(environments=["production"])
    assert manager._rollback_kubernetes("production") is True
    assert any("rollout" in c and "undo" in c for c in runs.calls)
    assert any("status" in c for c in runs.calls)


def test_a_failed_kubernetes_rollback_returns_false(dp, monkeypatch):
    manager = dp.DeploymentManager(environments=["production"])

    def _fail(cmd, **_k):
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(dp, "_run", _fail)
    assert manager._rollback_kubernetes("production") is False


def test_kubernetes_deploy_restarts_and_waits(dp, runs):
    manager = dp.DeploymentManager(environments=["staging"])
    manager._deploy_kubernetes("staging")
    assert runs.calls[0][:3] == ["kubectl", "rollout", "restart"]
    assert "hopefx-staging" in runs.calls[0]
    assert runs.calls[1][:3] == ["kubectl", "rollout", "status"]


def test_apply_deployment_prefers_kubernetes_when_present(dp, monkeypatch):
    manager = dp.DeploymentManager(environments=["staging"])
    chosen = []
    monkeypatch.setattr(dp.DeploymentManager, "_is_kubernetes_available", staticmethod(lambda: True))
    monkeypatch.setattr(dp.DeploymentManager, "_deploy_kubernetes", lambda self, env: chosen.append("k8s"))
    monkeypatch.setattr(dp.DeploymentManager, "_deploy_compose", lambda self, env: chosen.append("compose"))
    manager._apply_deployment("staging")
    assert chosen == ["k8s"]


def test_pull_images_runs_only_when_compose_is_available(dp, runs, monkeypatch):
    manager = dp.DeploymentManager(environments=["staging"])
    monkeypatch.setattr(dp.DeploymentManager, "_is_compose_available", staticmethod(lambda: False))
    manager._pull_images("staging")
    assert runs.calls == []
    monkeypatch.setattr(dp.DeploymentManager, "_is_compose_available", staticmethod(lambda: True))
    manager._pull_images("staging")
    assert runs.calls == [["docker", "compose", "-f", "docker-compose.yml", "pull"]]


# ── command-line entry point ──────────────────────────────────────────────────


def test_the_command_line_dry_run_exits_zero(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["deploy.py", "production", "--dry-run"])
    monkeypatch.setattr(subprocess, "run", _Runs(returncode=1))  # probes say "unavailable"
    with pytest.raises(SystemExit) as exc:
        runpy.run_path(str(REPO / "deploy.py"), run_name="__main__")
    assert exc.value.code == 0


def test_the_command_line_rejects_an_unknown_environment(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["deploy.py", "moon"])
    with pytest.raises(SystemExit) as exc:
        runpy.run_path(str(REPO / "deploy.py"), run_name="__main__")
    assert exc.value.code == 2
