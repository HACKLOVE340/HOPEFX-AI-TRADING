"""Executable deployment-runtime preflight contracts and negative controls."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from deployments.runtime_verify import Evidence, verify_compose, verify_kubernetes

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
VERIFIER = ROOT / "deployments" / "runtime_verify.py"
COMPOSE = ROOT / "docker-compose.yml"
K8S = ROOT / "k8s" / "k8s-deployment.yaml"
NETWORK_POLICY = ROOT / "k8s" / "network-policy.yaml"
DEPLOY = ROOT / "deployments" / "deploy.sh"


def _refusals(evidence: Evidence) -> list[str]:
    return [check.name for check in evidence.checks if check.status == "REFUSED"]


def test_production_compose_and_kubernetes_controls_emit_pass_evidence() -> None:
    evidence = Evidence()
    verify_compose(COMPOSE, evidence, ("app", "trading", "celery-worker", "celery-beat"))
    verify_kubernetes(K8S, evidence)
    assert _refusals(evidence) == []


def test_compose_preflight_refuses_injected_root_filesystem_weakening(tmp_path: Path) -> None:
    weakened = tmp_path / "weakened.yml"
    weakened.write_text(
        COMPOSE.read_text(encoding="utf-8").replace("    read_only: true", "    read_only: false", 1), encoding="utf-8"
    )
    evidence = Evidence()
    verify_compose(weakened, evidence, ("app",))
    assert "compose:app:read-only-root" in _refusals(evidence)


def test_kubernetes_preflight_refuses_injected_seccomp_weakening(tmp_path: Path) -> None:
    weakened = tmp_path / "weakened.yaml"
    weakened.write_text(
        K8S.read_text(encoding="utf-8").replace("type: RuntimeDefault", "type: Unconfined", 1), encoding="utf-8"
    )
    evidence = Evidence()
    verify_kubernetes(weakened, evidence)
    assert any(name.endswith(":pod-seccomp") for name in _refusals(evidence))


def test_cli_writes_structured_evidence_and_refuses_missing_required_service(tmp_path: Path) -> None:
    output = tmp_path / "evidence.json"
    result = subprocess.run(
        [
            sys.executable,
            str(VERIFIER),
            "--compose",
            str(COMPOSE),
            "--compose-service",
            "not-a-real-service",
            "--output",
            str(output),
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 2
    evidence = json.loads(output.read_text(encoding="utf-8"))
    assert evidence["status"] == "REFUSED"
    assert evidence["summary"]["refused"] >= 1
    assert any(check["name"] == "compose:not-a-real-service:present" for check in evidence["checks"])


def test_deploy_script_runs_preflight_before_candidate_compose_up() -> None:
    text = DEPLOY.read_text(encoding="utf-8")
    preflight = text.index("runtime_verify.py")
    candidate = text.index("up -d --build")
    assert preflight < candidate
    assert "preflight.json" in text
    assert "runtime preflight refused" in text


def test_network_policy_has_default_deny_and_bounded_api_egress() -> None:
    evidence = Evidence()
    from deployments.runtime_verify import verify_network_policy

    verify_network_policy(NETWORK_POLICY, evidence)
    assert _refusals(evidence) == []
