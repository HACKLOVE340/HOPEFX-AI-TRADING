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
    flags = re.findall(r"(-p scripts\.ci\.shard_tests|-m \"not slow and not e2e\"|--cov-config=\.coveragerc|"
                       r"--cov-fail-under=0|--asyncio-mode=auto|--timeout=\d+)", run)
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
        real = subprocess.run(["sh", "-c", f"command -v {tool}"], capture_output=True, text=True).stdout.strip()
        if real:
            (bin_dir / tool).symlink_to(real)
    env = {**os.environ, "PATH": str(bin_dir)}
    result = subprocess.run(["/bin/bash", str(SCRIPT)], cwd=ROOT, env=env, capture_output=True, text=True)
    assert result.returncode == 2, (result.returncode, result.stderr)
    assert "UNMEASURED" in result.stderr


def test_an_unknown_argument_is_refused() -> None:
    result = subprocess.run(["/bin/bash", str(SCRIPT), "--no-such-flag"], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 2
    assert "unknown argument" in result.stderr
