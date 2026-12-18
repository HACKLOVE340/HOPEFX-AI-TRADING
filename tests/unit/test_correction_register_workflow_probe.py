"""The workflow probe distinguishes an unreadable environment from a defect."""

import sys
from types import SimpleNamespace

from scripts import correction_register as register


def test_missing_yaml_is_unverified_not_a_workflow_defect(monkeypatch):
    monkeypatch.setitem(sys.modules, "yaml", None)
    monkeypatch.setattr(
        register.subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=0, stdout=".github/workflows/ci.yml\n")
    )
    status, _ = register._p_no_workflow_triggers_a_dead_session_branch()
    assert status == register.UNVERIFIED


def test_failed_git_listing_is_unverified_even_with_partial_output(monkeypatch):
    monkeypatch.setattr(
        register.subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=1, stdout=".github/workflows/ci.yml\n")
    )
    status, _ = register._p_no_workflow_triggers_a_dead_session_branch()
    assert status == register.UNVERIFIED
