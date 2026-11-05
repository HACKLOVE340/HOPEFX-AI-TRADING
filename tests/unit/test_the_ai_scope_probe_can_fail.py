# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""`AI-SCOPE`'s probe must be able to report something other than FIXED.

The finding it replaces was `OWNER` — a probe that returned a constant, which is
honest for a question nobody answered and a lie the moment the answer arrives.
Its replacement reads two artefacts: the record (ADR 0037) and the code the
first answer required. Every case below is a way the probe could have been
written to always pass, and each one asserts it does not.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import correction_register as register  # noqa: E402

_ACCEPTED = """# 0037. Test record

- Status: accepted
- Date: 2026-11-04

## Decision

(a) Only the departments that run are drawn.
(b) Provider inference until the machine is known.
(c) Customisable settings stay out of v1.
(d) Build order: gateway → guardrails → evals → cache → MCP tool bus.
"""


def test_the_committed_tree_is_fixed():
    status, evidence = register._p_ai_scope()
    assert status == register.FIXED
    assert "0000" not in evidence
    assert "departments," in evidence


def _with_record(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str) -> Path:
    decisions = tmp_path / "docs" / "decisions"
    decisions.mkdir(parents=True)
    (decisions / "0037-test.md").write_text(text, encoding="utf-8")
    monkeypatch.setattr(register, "ROOT", tmp_path)
    return decisions


def test_no_record_is_open(tmp_path, monkeypatch):
    monkeypatch.setattr(register, "ROOT", tmp_path)
    status, evidence = register._p_ai_scope()
    assert status == register.OPEN
    assert "no record" in evidence


def test_a_proposed_record_is_open(tmp_path, monkeypatch):
    _with_record(tmp_path, monkeypatch, _ACCEPTED.replace("- Status: accepted", "- Status: proposed"))
    assert register._p_ai_scope()[0] == register.OPEN


def test_a_record_that_drops_one_answer_is_open(tmp_path, monkeypatch):
    """Three of four is the failure mode a headline count would hide."""
    _with_record(tmp_path, monkeypatch, _ACCEPTED.replace("(c) Customisable settings stay out of v1.\n", ""))
    status, evidence = register._p_ai_scope()
    assert status == register.OPEN
    assert "(c)" in evidence


def test_a_row_that_calls_itself_running_is_partial(monkeypatch):
    """The defect the whole answer exists to prevent: a typed label."""
    real_directory = register_directory()

    def _lying_directory():
        rows = real_directory()
        for row in rows:
            if row["key"] == "social_comms":
                row["state"] = "running"
                row["actions_implemented"] = row["actions_declared"]
        return rows

    monkeypatch.setattr("ai.departments.directory", _lying_directory)
    status, evidence = register._p_ai_scope()
    assert status == register.PARTIAL
    assert "social_comms" in evidence


def test_a_running_set_wider_than_the_handlers_support_is_partial(monkeypatch):
    """`running_departments()` is read fresh, so widening it must move the status."""
    real = register_running()
    monkeypatch.setattr("ai.departments.running_departments", lambda: (*real, "social_comms"))
    status, evidence = register._p_ai_scope()
    assert status == register.PARTIAL
    assert "returns 10 where the handlers support 9" in evidence


def register_directory():
    from ai.departments import directory

    return directory


def register_running():
    from ai.departments import running_departments

    return running_departments()
