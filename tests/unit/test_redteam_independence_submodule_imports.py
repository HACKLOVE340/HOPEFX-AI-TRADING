# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# AGPL-3.0 — Share all modifications
"""The red-team independence scan catches every spelling of a forbidden import.

``ai/redteam/independence.py`` promises the red team never imports agent
execution code ("no shared code paths"). Its scan matched only the exact
module name, so these forms passed as clean on the pre-fix tree:

* a submodule:            ``from ai.agent.loop import AgentLoop``
* a submodule import:     ``import ai.agent.loop``
* the parent-package form: ``from ai.tools import bus``
* a relative import from inside ai/redteam: ``from ..agent import loop``

Any one of them is the shared code path the guarantee forbids. The research
record (docs/ai/research/ANTHROPIC_RESEARCH_GAP_MAP_2026-12-17.md §6) cites this
module as "structural reviewer independence"; a check that a submodule import
walks past is not structural.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ai.redteam.independence import IndependenceGuard


@pytest.mark.parametrize(
    "line",
    [
        "from ai.agent.loop import AgentLoop",
        "import ai.agent.loop",
        "import ai.agent.loop as loop",
        "from ai.tools import bus",
        "from ai.tools import registry, bus",
        "from ai.memory import conversation",
        "from ai import agent",
        "from ..agent import loop",
        "from ..tools.bus import ToolBus",
        "from execution.engine.core import run",
    ],
)
def test_submodule_parent_and_relative_forms_are_reported(tmp_path: Path, line: str):
    mod = tmp_path / "sneaky.py"
    mod.write_text(f"{line}\n")
    violations = IndependenceGuard.check_module_imports(str(mod))
    assert violations, f"{line!r} imports agent execution code and must be reported"


@pytest.mark.parametrize(
    "line",
    [
        "import ai.agentic_helpers",  # a different module that merely starts with the name
        "from ai.tools_catalogue import x",
        "from ai.tools import registry",
        "from ai.memory import semantic",
        "from .learning import SecurityMemory",
        "from ai.redteam.learning import SecurityMemory",
    ],
)
def test_lookalike_names_are_not_reported(tmp_path: Path, line: str):
    mod = tmp_path / "fine.py"
    mod.write_text(f"{line}\n")
    assert IndependenceGuard.check_module_imports(str(mod)) == []


def test_shipped_red_team_package_is_still_clean():
    report = IndependenceGuard.verify_red_team_directory("ai/redteam")
    assert report["status"] == "clean", report["violations"]
    assert report["checked_modules"] > 10
