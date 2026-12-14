"""The Colab notebook only drives scripts/colab_train_all.py at a pinned commit.

Run with ``pytest --noconftest tests/unit/test_colab_notebook.py``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NOTEBOOK = ROOT / "notebooks" / "colab_train_all.ipynb"


def _source() -> str:
    nb = json.loads(NOTEBOOK.read_text())
    return "\n".join("".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code")


def test_the_notebook_runs_the_runner_at_a_pinned_commit() -> None:
    source = _source()
    assert "scripts/colab_train_all.py" in source
    assert "--expect-commit" in source
    assert "git push" not in source
    assert "socket" not in source  # network is blocked by the runner, not reopened by the notebook


def test_the_notebook_pins_a_full_commit_and_checks_it() -> None:
    source = _source()
    m = re.search(r'REPO_COMMIT = "([0-9a-f]{40})"', source)
    assert m, "REPO_COMMIT must be a full 40-hex commit"
    assert "assert head == REPO_COMMIT" in source


def test_the_notebook_installs_the_pinned_lock_in_its_own_environment() -> None:
    source = _source()
    assert "requirements.lock" in source and '"uv", "venv"' in source


def test_the_notebook_uploads_no_data_and_holds_no_secret() -> None:
    source = _source()
    assert "files.upload" not in source and "userdata.get" not in source
    assert not re.search(r"(api[_-]?key|token|password)\s*=", source, re.IGNORECASE)
