# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The capability-caller screen explains rows without dismissing them.

`scripts/capability_callers.py` screens 159 live/staged capabilities for one with
no production caller. It found four, and all four turned out to be false
positives of symbol matching — a route handler the router calls, a helper its own
module calls, a class its factory builds, a record its own function constructs.

Recording that is worth doing *only* if the record expires. A comment saying
"inspected, fine" is how a screen becomes a list of rows everybody has agreed not
to look at, and the next real dead capability lands in it and is skimmed. So each
inspection carries a proof: a substring that must still be in a file. Rename the
route, move the call site, delete the constructor — the explanation goes stale and
`--check` fails, which forces the row back in front of a person.

This file asserts both halves: the explanations are true today, and they stop
being true when the code stops matching them.
"""

from __future__ import annotations

import importlib.util
import pathlib
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "capability_callers.py"


def _screen():
    """Import the script by path, registering it as a module.

    `dataclasses` resolves annotations through `sys.modules`, so an unregistered
    spec fails for a reason that has nothing to do with being wrong.
    """
    name = "capability_callers_under_test"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def screen():
    return _screen()


def _row(screen, capability: str, production_files: int = 1):
    return screen.Row(
        capability=capability,
        section="18",
        symbol="SomeSymbol",
        production_files=production_files,
        any_files=2,
        module_reached=True,
    )


# --------------------------------------------------------------------------
# The explanations are true on this tree
# --------------------------------------------------------------------------


def test_every_explanation_proves_itself(screen):
    """A proof that does not hold is an explanation nobody can check."""
    stale = screen.stale_explanations(repo=REPO)

    assert stale == [], [f"{e.capability}: {e.proof_file} no longer contains {e.proof_text!r}" for e in stale]


def test_every_explained_capability_is_still_in_the_registry(screen):
    """A renamed capability would silently stop being explained by its entry."""
    from ai.hub.capabilities import REGISTRY

    known = {cap.id for cap in REGISTRY}
    missing = [entry.capability for entry in screen.EXPLAINED if entry.capability not in known]

    assert missing == []


def test_every_explanation_says_why_in_its_own_words(screen):
    """`False positive` on its own is a shrug; the reason has to name the caller."""
    for entry in screen.EXPLAINED:
        assert len(entry.why) > 60, entry.capability
        assert entry.proof_text.strip(), entry.capability


# --------------------------------------------------------------------------
# Nothing is dismissed
# --------------------------------------------------------------------------


def test_an_explained_row_is_still_counted_as_flagged(screen):
    """The screen's own number must not shrink because somebody looked.

    `unexplained` is what decides whether a person is needed; it must not be what
    decides whether the row counts. The row stays flagged, stays in the output and
    is listed under INSPECTED with its reason — only the "needing inspection"
    number drops.
    """
    row = _row(screen, "vision.pointing")

    assert row.uncalled is True
    assert row.capability in {entry.capability for entry in screen.EXPLAINED}
    assert screen.unexplained([row]) == []

    source = SCRIPT.read_text(encoding="utf-8")
    assert 'flag" if False' not in source
    # The printed totals are computed from `flagged` and `unexplained`, never by
    # filtering rows out of `flagged`.
    assert "len(flagged)} flagged" in source
    assert "len(needs_inspection)} needing inspection" in source


def test_an_uninspected_row_is_reported_as_needing_inspection(screen):
    row = _row(screen, "a.capability.nobody.looked.at")

    assert [r.capability for r in screen.unexplained([row])] == ["a.capability.nobody.looked.at"]


def test_an_inspected_row_does_not_need_inspecting_again(screen):
    row = _row(screen, "vision.no_retention")

    assert screen.unexplained([row]) == []


def test_a_used_row_is_never_reported(screen):
    """A row with two production callers is not a finding, explained or not."""
    used = _row(screen, "any.capability", production_files=3)

    assert used.uncalled is False
    assert screen.unexplained([used]) == []


# --------------------------------------------------------------------------
# The explanations expire
# --------------------------------------------------------------------------


def test_an_explanation_whose_proof_is_gone_is_stale(screen, tmp_path, monkeypatch):
    """The whole point: rename the route and the record stops being believed."""
    entry = screen.Explains(
        capability="vision.no_retention",
        why="pretend this was recorded against a route that has since been renamed",
        proof_file="api/safe_agent_platform.py",
        proof_text='@router.post("/vision/interpret/renamed-away")',
    )

    assert screen.explanation_holds(entry, repo=REPO) is False


def test_a_stale_explanation_puts_its_row_back_in_front_of_a_person(screen, monkeypatch):
    stale_entry = screen.Explains(
        capability="vision.pointing",
        why="a record whose proof no longer exists",
        proof_file="frontend/src/hub/landmarks.ts",
        proof_text="this line was removed from the file",
    )
    monkeypatch.setattr(screen, "EXPLAINED", (stale_entry,))
    row = _row(screen, "vision.pointing")

    assert [e.capability for e in screen.stale_explanations(repo=REPO)] == ["vision.pointing"]
    assert [r.capability for r in screen.unexplained([row])] == ["vision.pointing"]


def test_a_missing_proof_file_is_stale_rather_than_assumed(screen):
    entry = screen.Explains(
        capability="gone",
        why="points at a file this repository does not have",
        proof_file="docs/does-not-exist.md",
        proof_text="anything",
    )

    assert screen.explanation_holds(entry, repo=REPO) is False


# --------------------------------------------------------------------------
# `--check` used to be an argument that did nothing
# --------------------------------------------------------------------------


def test_check_mode_is_implemented_and_can_return_a_non_zero_status():
    """It was accepted and ignored, which is a flag that cannot fail."""
    source = SCRIPT.read_text(encoding="utf-8")

    assert "args.check" in source
    assert "return 1" in source


def test_the_screen_states_that_it_is_not_a_verdict():
    source = SCRIPT.read_text(encoding="utf-8")

    assert "SCREEN, not a verdict" in source
