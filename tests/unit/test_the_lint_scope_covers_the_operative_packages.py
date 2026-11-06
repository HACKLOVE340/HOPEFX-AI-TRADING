# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_the_lint_scope_covers_the_operative_packages.py
===============================================================
F-74 — the CI lint gate did not watch the packages the platform grew.

`ruff check` in `.github/workflows/ci.yml` named eleven paths. `devices/`,
`ai/`, `persistence/`, `tracing/`, `social/`, `monetization/`, `database/` and
`scripts/` were not among them, so the device framework — including the code
that sends commands to hardware — was never linted in CI at all. Measured at
`f561366`: `devices/` held 26 findings and `ai/` 3, and the CI-scoped paths held
19 (18 of them an unused `noqa` directive, one a type-union ordering).

The gate is worth having only if it cannot shrink quietly, so this file asserts
the scope **by running the same command CI runs** and by checking that each
package expected to be covered is named in the workflow. Both checks fail if a
directory is dropped:

* the workflow assertions fail the moment a path leaves the list;
* the lint run fails if a listed directory has findings, which is the state the
  list was widened out of.

The second half also pins the ruff version, because the gate used to install
`ruff>=0.9.0`: a green branch could turn red with no commit touching it, which
is a gate reporting the tool's release schedule rather than the code (F-73).
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
WORKFLOW = REPO / ".github" / "workflows" / "ci.yml"

#: Packages the lint gate must cover. Each one ships to production; each was
#: outside the list at `f561366`.
REQUIRED_PACKAGES = (
    "devices/",
    "ai/",
    "persistence/",
    "tracing/",
    "social/",
    "monetization/",
    "database/",
    "scripts/",
)


def _commands_only(block: str) -> str:
    """*block* with comment lines removed.

    The first version of this file searched the whole step body, and the
    negative control caught it: dropping ``devices/`` from the command still
    passed, because the explanatory comment above the command names every
    package. A check satisfied by prose is not a check (F-74's own lesson).
    """
    return "\n".join(ln for ln in block.splitlines() if not ln.lstrip().startswith("#"))


def _ruff_step_script() -> str:
    """The `run:` body of the workflow step that installs and runs ruff."""
    text = WORKFLOW.read_text()
    marker = "- name: Run ruff (lint + format check)"
    assert marker in text, f"the ruff step is gone from {WORKFLOW.name}"
    body = text.split(marker, 1)[1]
    run_index = body.index("run: |")
    lines: list[str] = []
    for line in body[run_index:].splitlines()[1:]:
        if line.strip() and not line.startswith(" " * 10):
            break
        lines.append(line)
    return "\n".join(lines)


def test_the_gate_covers_every_required_package():
    """A package missing from the list is a package nothing lints."""
    script = _commands_only(_ruff_step_script())
    check_block = script.split("ruff format --check", 1)[0]
    missing = [pkg for pkg in REQUIRED_PACKAGES if pkg not in check_block]
    assert not missing, (
        f"these packages are not linted by CI: {missing}. Every one of them ships, "
        "and the device framework's code that talks to hardware was outside this "
        "gate for its whole life (F-74)."
    )


def test_the_format_check_covers_the_same_paths():
    """A lint gate whose format check covers less is two different gates."""
    script = _commands_only(_ruff_step_script())
    check_block = script.split("ruff check", 1)[1].split("ruff format --check", 1)[0]
    format_block = script.split("ruff format --check", 1)[1]
    for pkg in REQUIRED_PACKAGES:
        assert pkg in check_block, f"{pkg} missing from ruff check"
        assert pkg in format_block, f"{pkg} missing from ruff format --check"


def test_the_ruff_version_is_pinned():
    """`>=` means the formatter that judges the tree can change without a commit."""
    script = _commands_only(_ruff_step_script())
    install = [ln for ln in script.splitlines() if "pip install" in ln and "ruff" in ln]
    assert install, "no ruff install line found"
    spec = install[0]
    assert re.search(r'"ruff==\d+\.\d+\.\d+"', spec), (
        f"ruff must be pinned to an exact version, found: {spec.strip()} — an "
        "unpinned formatter makes this gate a report on ruff's release schedule"
    )


@pytest.mark.skipif(shutil.which("ruff") is None and not (REPO / ".venv/bin/ruff").exists(),
                    reason="ruff is not installed in this environment")
def test_the_lint_gate_passes_as_ci_runs_it():
    """Run the gate's own command. A list that cannot pass is not a gate."""
    ruff = REPO / ".venv/bin/ruff"
    if not ruff.exists():  # pragma: no cover - environment dependent
        ruff = Path(shutil.which("ruff") or "ruff")

    script = _commands_only(_ruff_step_script())
    check_block = script.split("ruff check", 1)[1].split("ruff format --check", 1)[0]
    paths = [tok for tok in check_block.replace("\\", " ").split() if tok.endswith("/") or tok.endswith(".py")]
    assert paths, "could not read the path list out of the workflow"

    result = subprocess.run(
        [str(ruff), "check", *paths],
        check=False,
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert result.returncode == 0, (
        "the lint gate CI runs does not pass on this tree:\n"
        f"{result.stdout[-4000:]}{result.stderr[-1000:]}"
    )
