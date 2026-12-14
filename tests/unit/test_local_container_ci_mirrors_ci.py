"""scripts/ci/local_container_ci.sh must run what CI runs.

The local pre-merge gate is only worth running if a local pass predicts CI.
These tests read .github/workflows/ci.yml and fail when the test shard's pytest
flags, its environment or the coverage floors drift from the local script, and
check that the script refuses (exit 2, UNMEASURED) rather than reporting a pass
when docker is missing.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "ci" / "local_container_ci.sh"
CI = ROOT / ".github" / "workflows" / "ci.yml"


def _ci_test_step() -> dict:
    jobs = yaml.safe_load(CI.read_text(encoding="utf-8"))["jobs"]
    for step in jobs["test"]["steps"]:
        if "pytest tests/" in str(step.get("run", "")) and "shard" in str(step.get("run", "")):
            return step
    raise AssertionError("ci.yml test job has no sharded pytest step")


def test_the_pytest_flags_match_the_ci_shard_step() -> None:
    run = _ci_test_step()["run"]
    script = SCRIPT.read_text(encoding="utf-8")
    flags = re.findall(
        r"(-p scripts\.ci\.shard_tests|-m \"not slow and not e2e\"|--cov-config=\.coveragerc|"
        r"--cov-fail-under=0|--asyncio-mode=auto|--timeout=\d+)",
        run,
    )
    assert len(flags) >= 6, f"could not read the CI flags: {flags}"
    for flag in flags:
        assert flag in script, f"local_container_ci.sh lacks CI's pytest flag {flag}"


def test_every_ci_shard_environment_variable_is_set_locally() -> None:
    env = _ci_test_step()["env"]
    script = SCRIPT.read_text(encoding="utf-8")
    missing = [name for name in env if f"{name}=" not in script]
    assert not missing, f"CI sets these in the test shard and local_container_ci.sh does not: {missing}"


def test_the_coverage_floors_match_the_ci_coverage_job() -> None:
    ci = CI.read_text(encoding="utf-8")
    script = SCRIPT.read_text(encoding="utf-8")
    floors = re.findall(r'--include="([^"]+)" --fail-under=(\d+)', ci)
    assert floors, "ci.yml lists no per-package coverage floors"
    for path, floor in floors:
        assert f'"{path}:{floor}"' in script, f"floor {path} >= {floor}% is missing locally"
    assert "--fail-under=70" in ci and "--fail-under=70" in script


def test_without_docker_the_run_is_unmeasured_not_passed(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ("git", "sed", "sha256sum", "cut"):  # everything the script needs before docker
        real = subprocess.run(
            ["sh", "-c", f"command -v {tool}"], capture_output=True, text=True, check=False
        ).stdout.strip()
        if real:
            (bin_dir / tool).symlink_to(real)
    env = {**os.environ, "PATH": str(bin_dir)}
    result = subprocess.run(["/bin/bash", str(SCRIPT)], cwd=ROOT, env=env, capture_output=True, text=True, check=False)
    assert result.returncode == 2, (result.returncode, result.stderr)
    assert "UNMEASURED" in result.stderr


def test_an_unknown_argument_is_refused() -> None:
    result = subprocess.run(
        ["/bin/bash", str(SCRIPT), "--no-such-flag"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    assert result.returncode == 2
    assert "unknown argument" in result.stderr


def _fake_docker(tmp_path: Path) -> tuple[dict[str, str], Path]:
    """A `docker` that records its arguments and succeeds, so the script runs end to end in seconds."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "docker-calls.txt"
    docker = bin_dir / "docker"
    docker.write_text(f'#!/bin/sh\necho "$*" >> "{calls}"\nexit 0\n', encoding="utf-8")
    docker.chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "LOCAL_CONTAINER_CI_OUT": str(tmp_path / "out")}
    return env, calls


def test_the_summary_survives_job_names_with_spaces(tmp_path: Path) -> None:
    """Shard results are recorded as "test shard N"; the summary loop crashed on them (Hop's run of 81e7b275)."""
    env, _ = _fake_docker(tmp_path)
    result = subprocess.run(
        ["/bin/bash", str(SCRIPT), "--shard", "0"], cwd=ROOT, env=env, capture_output=True, text=True, check=False
    )
    assert "unbound variable" not in result.stderr, result.stderr
    summary = result.stdout.split("== summary", 1)[-1]
    assert "test shard 0" in summary and "PASSED" in summary, result.stdout
    assert result.returncode == 0, (result.returncode, result.stderr)


def test_host_network_mode_creates_no_bridge_network(tmp_path: Path) -> None:
    """--host-network is for Docker hosts that cannot route on a user bridge network."""
    env, calls = _fake_docker(tmp_path)
    result = subprocess.run(
        ["/bin/bash", str(SCRIPT), "--host-network", "--shard", "3"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, (result.returncode, result.stderr)
    log = calls.read_text(encoding="utf-8")
    assert "network create" not in log
    assert "--network host" in log
    assert "port=15435" in log and "--port 16382" in log  # shard 3's own ports
    assert "postgresql+asyncpg://postgres:postgres@127.0.0.1:15435/hopefx" in log  # pragma: allowlist secret
