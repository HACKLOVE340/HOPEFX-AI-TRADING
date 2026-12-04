"""`ruff check .` debt is recorded and may only fall (scripts/ruff_ratchet.py).

The owner chose on 2026-12-04 to hold the existing lint debt with a ratchet
rather than land a 78-file cleanup. These tests drive the real ruff over a
throwaway project, so they prove the gate blocks a NEW finding — not that a
JSON file has a certain shape.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

from scripts import ruff_ratchet as rr

REPO = Path(__file__).resolve().parents[2]

try:
    _RUFF = rr._ruff_command()
except rr.Unmeasured:  # pragma: no cover - ruff is in requirements-ci
    _RUFF = None

needs_ruff = pytest.mark.skipif(_RUFF is None, reason="ruff is not installed")


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    (root / "pyproject.toml").write_text('[tool.ruff]\nline-length = 120\n[tool.ruff.lint]\nselect = ["F"]\n')
    (root / "a.py").write_text("import os\nimport sys\n")  # two F401
    (root / "b.py").write_text("x = 1\n")  # clean
    return root


def _check(root: Path, capsys) -> tuple[int, str]:
    code = rr.main(["--root", str(root), "--check"])
    out = capsys.readouterr()
    return code, out.out + out.err


@needs_ruff
def test_a_recorded_tree_passes(tmp_path, capsys):
    root = _project(tmp_path)
    assert rr.main(["--root", str(root), "--update"]) == 0
    doc = json.loads((root / rr.DEBT_REL).read_text())
    assert doc["files"] == {"a.py": 2}
    assert doc["rules"] == {"F401": 2}
    assert doc["ruff_version"] == rr.ruff_version()
    assert _check(root, capsys)[0] == 0


@needs_ruff
def test_a_new_finding_in_a_recorded_file_blocks(tmp_path, capsys):
    root = _project(tmp_path)
    rr.main(["--root", str(root), "--update"])
    (root / "a.py").write_text("import os\nimport sys\nimport json\n")
    code, out = _check(root, capsys)
    assert code == 1
    assert "a.py: 3 ruff findings, up from 2" in out


@needs_ruff
def test_a_new_file_with_a_finding_blocks(tmp_path, capsys):
    root = _project(tmp_path)
    rr.main(["--root", str(root), "--update"])
    (root / "c.py").write_text("import re\n")
    code, out = _check(root, capsys)
    assert code == 1
    assert "c.py: 1 ruff finding(s) in a file with no record" in out


@needs_ruff
def test_progress_passes_and_a_file_at_zero_must_leave_the_record(tmp_path, capsys):
    root = _project(tmp_path)
    rr.main(["--root", str(root), "--update"])
    (root / "a.py").write_text("import os\n\nprint(os.sep)\n")
    code, out = _check(root, capsys)
    assert code == 1, "a file at zero findings left in the record must block"
    assert "now has zero ruff findings" in out
    rr.main(["--root", str(root), "--update"])
    assert json.loads((root / rr.DEBT_REL).read_text())["files"] == {}
    assert _check(root, capsys)[0] == 0


@needs_ruff
def test_another_ruff_version_is_unmeasured_not_compared(tmp_path, capsys):
    root = _project(tmp_path)
    rr.main(["--root", str(root), "--update"])
    path = root / rr.DEBT_REL
    doc = json.loads(path.read_text())
    doc["ruff_version"] = "0.0.1"
    path.write_text(json.dumps(doc))
    code, out = _check(root, capsys)
    assert code == 2
    assert "UNMEASURED" in out


def test_a_missing_record_blocks(tmp_path, capsys):
    assert _check(tmp_path, capsys)[0] == 1


# ── the repository's own record and wiring ────────────────────────────────────


def test_the_record_is_measured_with_the_version_pre_commit_pins():
    config = (REPO / ".pre-commit-config.yaml").read_text()
    rev = re.search(r"astral-sh/ruff-pre-commit\s*\n\s*rev:\s*v([\d.]+)", config)
    assert rev, "the ruff-pre-commit pin is gone"
    assert rev.group(1) == rr.PINNED_RUFF_VERSION
    doc = json.loads((REPO / rr.DEBT_REL).read_text())
    assert doc["ruff_version"] == rr.PINNED_RUFF_VERSION
    assert doc["_total"] == sum(doc["files"].values()) == sum(doc["rules"].values())
    assert all(n > 0 for n in doc["files"].values()), "a file at zero must be deleted, not kept at 0"


def test_pre_commit_runs_the_ratchet_under_the_pinned_ruff():
    config = yaml.safe_load((REPO / ".pre-commit-config.yaml").read_text())
    hooks = [h for repo in config["repos"] for h in repo.get("hooks", []) if h.get("id") == "ruff-ratchet"]
    assert hooks, "the ruff-ratchet hook is not configured"
    hook = hooks[0]
    assert "scripts/ruff_ratchet.py --check" in hook["entry"]
    assert hook.get("pass_filenames") is False
    assert f"ruff=={rr.PINNED_RUFF_VERSION}" in hook.get("additional_dependencies", [])


@needs_ruff
def test_the_repository_is_within_its_record_under_the_pinned_ruff(capsys):
    if rr.ruff_version() != rr.PINNED_RUFF_VERSION:
        pytest.skip(f"ruff {rr.ruff_version()} installed; the record is for {rr.PINNED_RUFF_VERSION}")
    code, out = _check(REPO, capsys)
    assert code == 0, out
