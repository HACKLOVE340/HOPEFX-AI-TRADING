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


def test_the_notebooks_default_size_fits_the_l4_colab_falls_back_to() -> None:
    # Colab often gives an L4 (about 22 GB usable) instead of an A100, so the
    # size the notebook ships with must be one the planner accepts there.
    from ml.finetune.colab_qlora import SIZE_PLANS_24GB, check_fits, plan_for

    m = re.search(r'FINETUNE_SIZE = "([A-Z-]+)"', _source())
    assert m, "the notebook must set FINETUNE_SIZE"
    plan = plan_for(m.group(1), 22.0)
    assert plan is SIZE_PLANS_24GB[m.group(1)]
    check_fits(plan, 22.0)


def _publish_settings_cell() -> str:
    nb = json.loads(NOTEBOOK.read_text())
    cells = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
    (cell,) = [c for c in cells if c.startswith("# 15. Private Hugging Face route settings")]
    return cell


def test_the_publish_cell_defaults_to_the_owners_repo_name_and_leaves_the_owner_blank() -> None:
    cell = _publish_settings_cell()
    assert 'HF_REPO_NAME = "hopefx-assistant"' in cell
    assert 'HF_USERNAME = ""' in cell  # never guessed: the owner types his own username
    assert 'HF_REPO_ID = f"{HF_USERNAME.strip()}/{HF_REPO_NAME.strip()}"' in cell
    assert "RUN_PUBLISH = False" in cell


def test_the_publish_cell_refuses_an_empty_username_before_anything_runs() -> None:
    import pytest

    cell = _publish_settings_cell().replace("RUN_PUBLISH = False", "RUN_PUBLISH = True", 1)
    with pytest.raises(ValueError, match="HF_USERNAME is empty"):
        exec(compile(cell, "cell15", "exec"), {"DRIVE_DIR": "/nonexistent"})
    ns: dict = {"DRIVE_DIR": "/nonexistent", "PUBLISH_EXPORT": None}
    filled = cell.replace('HF_USERNAME = ""', 'HF_USERNAME = "someone"', 1).replace(
        "PUBLISH_EXPORT = None", 'PUBLISH_EXPORT = "/x"', 1
    )
    exec(compile(filled, "cell15", "exec"), ns)
    assert ns["HF_REPO_ID"] == "someone/hopefx-assistant"
