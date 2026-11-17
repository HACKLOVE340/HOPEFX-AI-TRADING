# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A workflow that does not trigger reports nothing, which reads as "no news".

The branch allowlists had been narrowed to individual branch names — one for
`gates-self-hosted.yml` (`arena/d4139f7a-…`), one for `scale-concurrency.yml`
(`arena/ba94b376-…`) — and neither branch exists any more. So the workflow that
proves the gates ran was skipped on every feature branch, and the failure mode
is silent: a skipped run leaves no red check to look at.

`ci.yml` and `tests.yml` were already corrected to `arena/**` and `agent/**`.
These tests hold the whole set, because the defect reappears one file at a time.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"

#: Full-hex branch slugs (`arena/1a2b3c4d-…`) name one ephemeral branch.
_EPHEMERAL = re.compile(r"^(?:arena|agent)/[0-9a-f]{6,}(?:[-/].*)?$")


def _push_branches(path: Path) -> list[str]:
    data = yaml.safe_load(path.read_text())
    # PyYAML parses the `on:` key as boolean True.
    triggers = data.get(True) or data.get("on") or {}
    push = triggers.get("push")
    if not isinstance(push, dict):
        return []
    branches = push.get("branches") or []
    return [str(b) for b in branches]


def _all_workflows() -> list[Path]:
    return sorted(WORKFLOWS.glob("*.yml"))


def test_every_workflow_parses():
    for path in _all_workflows():
        yaml.safe_load(path.read_text())


def test_no_workflow_pins_one_ephemeral_branch():
    offenders = []
    for path in _all_workflows():
        for branch in _push_branches(path):
            if _EPHEMERAL.match(branch):
                offenders.append(f"{path.name}: {branch}")
    assert not offenders, (
        "these workflows trigger on one named arena/agent branch, which will stop "
        "existing:\n  " + "\n  ".join(offenders)
    )


def test_the_gate_of_record_runs_on_every_feature_branch():
    """gates-self-hosted.yml is the only proof the gates ran on a runner."""
    branches = _push_branches(WORKFLOWS / "gates-self-hosted.yml")
    assert "arena/**" in branches
    assert "agent/**" in branches
    assert "main" in branches


def test_the_gate_of_record_still_asks_for_the_runbook_runner():
    """Its label set must match docs/runbooks/ci-self-hosted-runner.md.

    A mismatch queues the job forever, which looks like a runner problem and is
    a configuration problem.
    """
    data = yaml.safe_load((WORKFLOWS / "gates-self-hosted.yml").read_text())
    runs_on = data["jobs"]["gates"]["runs-on"]
    assert runs_on == ["self-hosted", "linux", "x64", "hopefx"]
