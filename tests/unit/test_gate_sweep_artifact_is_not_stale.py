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


def _inject(monkeypatch, record: dict) -> None:
    """Point the probe at *record* without touching the committed artifact.

    Goes through pytest's monkeypatch so the real `json` module is restored for
    the rest of the session: an earlier version assigned to the module directly
    and left every later test reading a stub.
    """
    import scripts.correction_register as register

    monkeypatch.setattr(
        register,
        "json",
        type(
            "J",
            (),
            {"loads": staticmethod(lambda _t: record), "JSONDecodeError": json.JSONDecodeError},
        ),
    )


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
    _inject(monkeypatch, tampered)
    status, evidence = _probe()()
    assert status == register.UNVERIFIED, (status, evidence)
    assert "STALE" in evidence


def test_the_recorded_commit_does_not_make_the_sweep_unsatisfiable(monkeypatch) -> None:
    """HEAD must not be part of the staleness test.

    The artifact is committed, so the commit it names is out of date the moment
    it lands. Comparing against HEAD made the probe UNVERIFIED *always* — strict
    in appearance and unsatisfiable in fact, which is a check nobody reads. What
    the probe must measure is whether the gates themselves changed, and that is
    the digest.

    This is the regression test for that mistake, not for a hypothetical one: the
    first version did compare HEAD, and the probe reported UNVERIFIED on the
    commit that recorded the artifact.
    """
    import scripts.correction_register as register

    artifact = ROOT / "artifacts" / "gate_sweep_latest.json"
    record = json.loads(artifact.read_text())
    record["gates_digest"] = _current_digest()
    record["git_head"] = "1" * 40  # a commit that is certainly not HEAD
    _inject(monkeypatch, record)

    status, evidence = _probe()()
    assert status != register.UNVERIFIED, (
        f"a recorded HEAD different from HEAD must NOT be treated as stale: {evidence}"
    )


def test_a_current_sweep_with_a_failing_gate_reports_open(monkeypatch) -> None:
    """A fresh sweep is still not a pass if a gate failed."""
    import scripts.correction_register as register

    artifact = ROOT / "artifacts" / "gate_sweep_latest.json"
    original = json.loads(artifact.read_text())
    with_failure = dict(original)
    with_failure["gates_digest"] = _current_digest()
    with_failure["failed"] = ["gate_a_auth_coverage"]
    _inject(monkeypatch, with_failure)
    status, evidence = _probe()()
    assert status == register.OPEN, (status, evidence)
    assert "gate_a_auth_coverage" in evidence
