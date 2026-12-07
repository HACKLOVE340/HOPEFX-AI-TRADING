"""The lineage module scrubs the git variables that name a repository.

Moved out of ``test_git_hook_environment_is_scrubbed.py`` on 2026-12-07. That file
runs other test files in nested pytest processes (about 20 s), and one import of
the lineage module paired all of it with ``ml/experiment_lineage.py``, whose
coverage run is capped at 60 s. The assertion is unchanged.
"""

from __future__ import annotations

import pytest

from scripts import git_env

pytestmark = pytest.mark.unit


def test_the_lineage_module_scrubs_only_variables_git_calls_repository_local(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`ml/experiment_lineage.py` carries its own short list (production must not import `scripts`)."""
    from ml import experiment_lineage as lineage

    monkeypatch.setenv("GIT_DIR", "/nonexistent")
    assert set(lineage._REPO_LOCATING_ENV) <= set(git_env.local_env_vars())
    assert {"GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE"} <= set(lineage._REPO_LOCATING_ENV)
    assert "GIT_DIR" not in lineage._git_env()
