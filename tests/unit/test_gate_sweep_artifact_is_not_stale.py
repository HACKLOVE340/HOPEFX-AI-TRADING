# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A recorded gate sweep must describe the tree that reads it.

`scripts/ci/gate_sweep.py` runs the CI gates once and writes
`artifacts/gate_sweep_latest.json`; `correction_register.py`'s GATES-UNOBSERVED
probe reads it instead of running 70 s of subprocesses inside a 120 s test
timeout.

That split creates the obvious hazard: a committed artifact stating "everything
passes" that nobody re-ran. The probe closes it by comparing the recorded git
HEAD and a digest of the gate sources against the working tree, and returning
UNVERIFIED — never FIXED — when either disagrees. These tests drive that
comparison from both sides, because a staleness check that can only pass is the
same decorative green tick the artifact itself could become.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]


def _probe():
    from scripts.correction_register import _p_gates_are_green_locally

    return _p_gates_are_green_locally


def _current_digest() -> str:
    digest = hashlib.sha256()
    for script in sorted(
        s for s in (ROOT / "scripts" / "ci").glob("gate_*.py") if s.name != "gate_sweep.py"
    ):
        digest.update(script.name.encode())
        digest.update(script.read_bytes())
    return digest.hexdigest()


def test_the_committed_artifact_matches_the_gate_sources() -> None:
    """The shipped artifact must not be stale on arrival.

    If this fails, re-run `python scripts/ci/gate_sweep.py` and commit the
    result. It is deliberately a failure rather than a skip: an artifact that
    does not describe the tree is exactly what the probe refuses.
    """
    artifact = ROOT / "artifacts" / "gate_sweep_latest.json"
    assert artifact.exists(), "no gate sweep artifact — run scripts/ci/gate_sweep.py"
    record = json.loads(artifact.read_text())
    assert record["gates_digest"] == _current_digest(), (
        "the recorded sweep predates an edit to a gate script; re-run gate_sweep.py"
    )


def test_an_edited_gate_invalidates_the_recorded_sweep(monkeypatch) -> None:
    """A stale digest must read as UNVERIFIED, not FIXED."""
    import scripts.correction_register as register

    artifact = ROOT / "artifacts" / "gate_sweep_latest.json"
    original = json.loads(artifact.read_text())

    tampered = dict(original)
    tampered["gates_digest"] = "0" * 64
    monkeypatch.setattr(
        register, "json", type("J", (), {"loads": staticmethod(lambda _t: tampered), "JSONDecodeError": json.JSONDecodeError})
    )
    status, evidence = _probe()()
    assert status == register.UNVERIFIED, (status, evidence)
    assert "STALE" in evidence


def test_a_sweep_from_another_commit_is_not_trusted(monkeypatch) -> None:
    """HEAD disagreement alone is enough to distrust the artifact."""
    import scripts.correction_register as register

    artifact = ROOT / "artifacts" / "gate_sweep_latest.json"
    original = json.loads(artifact.read_text())
    elsewhere = dict(original)
    elsewhere["gates_digest"] = _current_digest()
    elsewhere["git_head"] = "1" * 40
    monkeypatch.setattr(
        register, "json", type("J", (), {"loads": staticmethod(lambda _t: elsewhere), "JSONDecodeError": json.JSONDecodeError})
    )
    status, evidence = _probe()()
    assert status == register.UNVERIFIED, (status, evidence)
    assert "STALE" in evidence


def test_a_current_sweep_with_a_failing_gate_reports_open(monkeypatch) -> None:
    """A fresh sweep is still not a pass if a gate failed."""
    import scripts.correction_register as register

    artifact = ROOT / "artifacts" / "gate_sweep_latest.json"
    original = json.loads(artifact.read_text())
    with_failure = dict(original)
    with_failure["gates_digest"] = _current_digest()
    with_failure["failed"] = ["gate_a_auth_coverage"]
    monkeypatch.setattr(
        register, "json", type("J", (), {"loads": staticmethod(lambda _t: with_failure), "JSONDecodeError": json.JSONDecodeError})
    )
    status, evidence = _probe()()
    assert status == register.OPEN, (status, evidence)
    assert "gate_a_auth_coverage" in evidence
