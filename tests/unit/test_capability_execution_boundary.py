# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""CA-08 failing-first: capability execution stays declarative and non-shell."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from ai.capabilities.contracts import InvokeRequest

REPO = Path(__file__).resolve().parents[2]
GATE = REPO / "scripts" / "ci" / "gate_capability_execution_boundary.py"


@pytest.mark.parametrize(
    "key",
    [
        "code",
        "script",
        "python_code",
        "docker_socket",
        "host_path",
        "filesystem_path",
        "working_directory",
    ],
)
def test_execution_carrier_keys_are_refused_recursively(key: str) -> None:
    with pytest.raises(ValueError, match="execution primitive"):
        InvokeRequest(operation="lookup", arguments={"nested": {key: "fixture"}})


def _run_gate(root: Path):
    env = os.environ.copy()
    env["CAPABILITY_BOUNDARY_ROOT"] = str(root)
    return subprocess.run(  # nosec B603 -- fixed project-owned gate argv
        [sys.executable, str(GATE)],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    "source",
    [
        "import subprocess\nsubprocess.run(['true'])\n",
        "import os\nos.system('true')\n",
        "eval('1 + 1')\n",
        "exec('x = 1')\n",
        "open('/etc/passwd').read()\n",
        "import docker\n",
    ],
)
def test_boundary_gate_rejects_general_execution_and_host_access(tmp_path, source: str) -> None:
    (tmp_path / "adapter.py").write_text(source)
    result = _run_gate(tmp_path)
    assert result.returncode != 0, result.stdout + result.stderr
    assert "BLOCKED" in result.stdout


def test_boundary_gate_accepts_declarative_adapter_code(tmp_path) -> None:
    (tmp_path / "adapter.py").write_text(
        "from dataclasses import dataclass\n"
        "@dataclass(frozen=True)\n"
        "class Reference:\n"
        "    title: str\n"
    )
    result = _run_gate(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASSED" in result.stdout
