# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_tutorial_scripts.py
===================================
The Academy's written lessons must exist, stay out of the production notes, and
never hard-fail.

The page showed "Coming soon" for all fifteen episodes while their scripts sat
in ``docs/VIDEO_TUTORIALS.md``. These tests hold the other end of the repair:
the document parses, the lessons carry what a reader can act on (the commands
from the demo sections in particular), the thumbnail briefs and equipment
checklists do not leak into the reading experience, and a missing or malformed
document degrades to "no lesson" rather than an exception.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tutorials import scripts

pytestmark = pytest.mark.unit

DOC = Path(__file__).resolve().parents[2] / "docs" / "VIDEO_TUTORIALS.md"


# ── the real document ────────────────────────────────────────────────────────


def test_every_episode_in_the_series_has_a_lesson() -> None:
    catalogue = scripts._catalogue()
    assert sorted(catalogue) == list(range(1, 16)), f"lessons found for {sorted(catalogue)}"


def test_the_lessons_are_blocks_not_markdown() -> None:
    """The frontend renders structure with its own tokens; it is not a parser."""
    kinds = {"heading", "paragraph", "bullets", "code"}
    for number in range(1, 16):
        blocks = scripts.lesson(number)
        assert blocks, f"episode {number} has no lesson"
        assert all(b["kind"] in kinds for b in blocks)
        assert not any("```" in b.get("text", "") for b in blocks), "a fence leaked through"


def test_the_demo_commands_survive_parsing() -> None:
    """A reader runs these; a paragraph would destroy them."""
    episode_one = scripts.lesson(1)
    assert episode_one is not None
    code = [b["text"] for b in episode_one if b["kind"] == "code"]
    assert code, "episode 1 lost its demo code block"
    assert "curl http://localhost:8000/api/signals/latest" in "\n".join(code)


def test_production_notes_are_not_part_of_the_lesson() -> None:
    """Thumbnail briefs and equipment lists are for the person filming."""
    production = ("Thumbnail", "Screen Recording Plan", "Pre-Recording", "Post-Recording", "Equipment")
    for number in range(1, 16):
        lesson = scripts.lesson(number)
        assert lesson is not None
        headings = [b["text"] for b in lesson if b["kind"] == "heading"]
        for note in production:
            assert not any(note.lower() in h.lower() for h in headings), (
                f"episode {number} teaches {note!r}, which is a production note"
            )


def test_the_document_and_the_catalogue_describe_the_same_series() -> None:
    """Two sources of truth for the same fifteen episodes must agree.

    A ``script_ready`` episode is a claim that the script exists — so an episode
    carrying that status and no lesson is a broken promise, either to the reader
    (nothing to read) or to this parser (a format it silently stopped reading).
    """
    from api.tutorials import _EPISODES

    for episode in _EPISODES:
        number = episode["episode"]
        if episode.get("status") == "script_ready":
            assert scripts.has_lesson(number), f"episode {number} says script_ready with no script"
        title = scripts.episode_title(number)
        if title is not None:
            assert title == episode["title"], (
                f"episode {number} is {episode['title']!r} in the catalogue and {title!r} in the document"
            )


# ── what it refuses to do ────────────────────────────────────────────────────


def test_an_unknown_episode_has_no_lesson() -> None:
    assert scripts.lesson(99) is None
    assert scripts.has_lesson(99) is False
    assert scripts.episode_title(99) is None


def test_a_missing_document_is_not_fatal(tmp_path: Path) -> None:
    assert scripts.parse_file(tmp_path / "gone.md") == {}


def test_a_document_with_no_episodes_is_not_fatal() -> None:
    assert scripts.parse("# Some other document\n\nNothing to see.\n") == {}


def test_an_episode_with_only_production_notes_has_no_lesson() -> None:
    """The fallback is "no lesson", not a page of thumbnail briefs."""
    text = (
        "## Episode 1 — A Title\n\n"
        "### Thumbnail\nDark background.\n\n"
        "### Chapter Markers\n```\n0:00 Intro\n```\n\n"
        "### Screen Recording Plan\n- Open the repo\n"
    )
    assert scripts.parse(text) == {}


def test_a_lesson_keeps_the_sections_the_author_wrote() -> None:
    text = (
        "## Episode 4 — Indicators\n\n"
        "### Script Outline\n**[0:00] Hook**\nWelcome.\n\n"
        "### Indicators Covered\n- RSI\n- MACD\n"
    )
    parsed = scripts.parse(text)
    headings = [b["text"] for b in parsed[4]["lesson"] if b["kind"] == "heading"]
    # Sections appear in the order the document writes them, each with its own name.
    assert headings == ["Script Outline", "[0:00] Hook", "Indicators Covered"]
    bullets = [b for b in parsed[4]["lesson"] if b["kind"] == "bullets"]
    assert bullets and bullets[0]["items"] == ["RSI", "MACD"]
