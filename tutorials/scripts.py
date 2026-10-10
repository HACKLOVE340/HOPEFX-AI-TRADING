# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tutorials/scripts.py
====================
The written lesson behind each Academy episode.

``docs/VIDEO_TUTORIALS.md`` is the series' source of truth: the scripts, the
chapter markers, the thumbnail briefs and the per-episode gate. The Academy page
had the catalogue and the gate, and for every episode it showed a "Coming soon"
panel — while the script itself sat unread in the repository. Fifteen cards, and
nothing to learn from.

This module turns that document into the lesson a reader can use today:

- **Content sections only.** ``Script Outline``, ``What to Build``,
  ``Concepts Covered``, ``Indicators Covered`` and ``Useful Commands for Demos``
  are what a reader came for. Thumbnail briefs, recording plans and equipment
  checklists are production notes and stay out of the lesson.
- **Blocks, not markdown.** The document is parsed into structured blocks
  (``heading`` / ``paragraph`` / ``bullets`` / ``code``) so the frontend renders
  structure with its own design tokens instead of shipping a markdown parser to
  the browser. Code fences keep their formatting, which matters: the scripts
  contain the exact commands a reader is meant to run.
- **Never fatal.** A missing document, an unreadable one, or an episode whose
  sections are all production notes yields ``None``, and the Academy falls back
  to the behaviour it had before.

The video, when it is produced, takes the same slot: the API overlays the
generator's ``video_url`` onto the episode and the page plays it instead.
"""

from __future__ import annotations

import logging
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[1]
DOC_PATH = REPO_ROOT / "docs" / "VIDEO_TUTORIALS.md"

#: Sections that teach. Everything else in the document is a production note.
CONTENT_SECTIONS: tuple[str, ...] = (
    "Script Outline",
    "What to Build",
    "Concepts Covered",
    "Indicators Covered",
    "Useful Commands for Demos",
)

_EPISODE_RE = re.compile(r"^##\s+Episode\s+(\d+)\s*[—–-]\s*(.+?)\s*$", re.M)
_SECTION_RE = re.compile(r"^###\s+(.+?)\s*$", re.M)
_BOLD_LINE_RE = re.compile(r"^\*\*(.+?)\*\*$")
_BULLET_RE = re.compile(r"^[-*]\s+(.*)$")
_FENCE_RE = re.compile(r"^\s*```")


def _flush(blocks: list[dict[str, Any]], para: list[str], bullets: list[str]) -> None:
    """Turn the accumulated paragraph/bullet lines into blocks, in order."""
    if bullets:
        blocks.append({"kind": "bullets", "items": list(bullets)})
        bullets.clear()
    if para:
        blocks.append({"kind": "paragraph", "text": " ".join(para)})
        para.clear()


def _blocks(body: str) -> list[dict[str, Any]]:
    """Parse one section body into renderable blocks.

    A line that is *entirely* bold is a heading — that is how the scripts mark
    their timed beats (``**[0:00–1:00] Hook**``). Bold that introduces a line
    rather than being one (``**Duration:** 15 min | …``) stays a paragraph.
    """
    blocks: list[dict[str, Any]] = []
    para: list[str] = []
    bullets: list[str] = []
    code: list[str] | None = None

    for raw in body.splitlines():
        if code is not None:
            if _FENCE_RE.match(raw):
                blocks.append({"kind": "code", "text": "\n".join(code).strip("\n")})
                code = None
            else:
                code.append(raw)
            continue

        line = raw.strip()
        if _FENCE_RE.match(raw):
            _flush(blocks, para, bullets)
            code = []
            continue
        if not line:
            _flush(blocks, para, bullets)
            continue

        bullet = _BULLET_RE.match(line)
        if bullet:
            if para:
                _flush(blocks, para, bullets)
            bullets.append(bullet.group(1).strip())
            continue

        heading = _BOLD_LINE_RE.match(line)
        if heading:
            _flush(blocks, para, bullets)
            blocks.append({"kind": "heading", "level": 3, "text": heading.group(1).strip()})
            continue

        if bullets:
            _flush(blocks, para, bullets)
        para.append(line)

    if code is not None:  # an unterminated fence still yields its content
        blocks.append({"kind": "code", "text": "\n".join(code).strip("\n")})
    _flush(blocks, para, bullets)
    return blocks


def parse(text: str) -> dict[int, dict[str, Any]]:
    """Parse the tutorials document into ``{episode: {title, lesson}}``.

    ``lesson`` is a flat block list: each content section contributes a level-2
    heading block followed by its own blocks, so the reader sees the section
    names the script author wrote.
    """
    episodes: dict[int, dict[str, Any]] = {}
    matches = list(_EPISODE_RE.finditer(text))
    for i, match in enumerate(matches):
        number = int(match.group(1))
        title = match.group(2).strip()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[match.end() : end]

        # Split the episode body at its `### ` subsections.
        sections = list(_SECTION_RE.finditer(body))
        lesson: list[dict[str, Any]] = []
        for j, section in enumerate(sections):
            name = section.group(1).strip()
            if name not in CONTENT_SECTIONS:
                continue
            stop = sections[j + 1].start() if j + 1 < len(sections) else len(body)
            section_body = body[section.end() : stop]
            # A `---` rule separating episodes is not part of any section.
            section_body = section_body.split("\n---", 1)[0]
            inner = _blocks(section_body)
            if not inner:
                continue
            lesson.append({"kind": "heading", "level": 2, "text": name})
            lesson.extend(inner)

        if lesson:
            episodes[number] = {"title": title, "lesson": lesson}
    return episodes


def parse_file(path: Path) -> dict[int, dict[str, Any]]:
    """Parse a document from disk. Missing or unreadable files yield no lessons."""
    try:
        return parse(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        logger.debug("tutorial document unreadable (%s): %s", path, exc)
        return {}


@lru_cache(maxsize=1)
def _catalogue() -> dict[int, dict[str, Any]]:
    """The parsed document, read once per process."""
    return parse_file(DOC_PATH)


def lesson(episode: int) -> list[dict[str, Any]] | None:
    """The lesson blocks for one episode, or ``None`` when there are none."""
    entry = _catalogue().get(episode)
    return list(entry["lesson"]) if entry else None


def has_lesson(episode: int) -> bool:
    """Whether this episode has written content to read."""
    return bool(_catalogue().get(episode))


def episode_title(episode: int) -> str | None:
    """The title the document gives this episode, if it is described there."""
    entry = _catalogue().get(episode)
    return entry["title"] if entry else None
