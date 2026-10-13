# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""A name a module never defines fails only when that line runs.

Undefined names are the class of defect that static review misses and tests
reach only if they happen to execute the branch. Three were found in this
repository by sweeping for them rather than by reading:

* `ai/memory/tiers.py::remember` referenced `tenant_id`, `scope` and `version`
  which were not parameters — **every** call raised `NameError`, which is why 54
  tests across seven operator-memory suites were failing.
* `brokers/oanda_paper_clock.py::maybe_start` logged `stored_account`, which does
  not exist — the "already running" branch raised instead of preserving the run.
* two of my own files (the device executor's `Iterable`, a test's `subprocess`).

The sweep is the control. It is written so it cannot pass vacuously: it asserts
that the checker examined a plausible number of files, and it demonstrates on a
scratch file that the same invocation does report F821 when a name is missing.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]

#: Kept identical to the sweep run by hand while finding the defects above.
EXCLUDES = (".venv", "node_modules", "static", "frontend", "audit-2026-10")

#: The measured population at the time of writing (2 502 files). A floor, not an
#: equality: adding modules must not fail this test, but an exclude list that
#: swallowed the tree would.
MINIMUM_FILES_SCANNED = 2_000


def _ruff(*targets: str) -> subprocess.CompletedProcess[str]:
    """Run the checker with the interpreter running this test.

    `python3 -m ruff` resolves to the system interpreter, which is why the
    repository's older lint test skips in a virtualenv that *does* have ruff.
    """
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--select",
            "F821",
            "--no-cache",
            "--output-format",
            "concise",
            "--exclude",
            ",".join(EXCLUDES),
            *targets,
        ],
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
        check=False,
    )


def _require_ruff() -> None:
    if shutil.which("ruff") is None:
        probe = subprocess.run(
            [sys.executable, "-m", "ruff", "--version"],
            capture_output=True,
            text=True,
            check=False,
        )
        if probe.returncode != 0:
            pytest.fail(
                "ruff is required by requirements-ci.txt; without it this control "
                "cannot run, and a skipped control reads the same as a passing one"
            )


def test_no_module_uses_a_name_it_does_not_define() -> None:
    _require_ruff()
    result = _ruff(".")
    findings = [line for line in result.stdout.splitlines() if "F821" in line]
    assert findings == [], "undefined names:\n" + "\n".join(findings)


def test_the_sweep_examines_the_whole_tree() -> None:
    """An exclude that swallowed the repository would otherwise read as clean."""
    _require_ruff()
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--show-files",
            "--no-cache",
            "--exclude",
            ",".join(EXCLUDES),
            ".",
        ],
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
        check=False,
    )
    scanned = [line for line in result.stdout.splitlines() if line.strip().endswith(".py")]
    assert len(scanned) >= MINIMUM_FILES_SCANNED, (
        f"the sweep examined {len(scanned)} files; the tree holds far more, so the "
        "exclude list or the working directory is wrong"
    )


def test_the_sweep_reports_a_missing_name_in_a_scratch_file(tmp_path: Path) -> None:
    """The control can fail: the same invocation flags a name nobody defined."""
    _require_ruff()
    scratch = tmp_path / "scratch_module.py"
    scratch.write_text("def f():\n    return never_defined_anywhere\n", encoding="utf-8")

    result = _ruff(str(tmp_path))
    assert result.returncode != 0, "a missing name must make the check fail"
    assert "F821" in result.stdout
    assert "never_defined_anywhere" in result.stdout
