# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The documentation, read where the reader already is.

## The defect this closes

`/docs` linked every guide to
``https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/blob/main/docs/…``. Three of
those links are the only body of three cards, so the page's answer to "how do I
install this?" was to leave the application. The drill-down census scored them
as departures the page never declared (F-35), and the owner's standard for every
page is that it acts where it stands.

The markdown is already in the repository that serves this app. This module
publishes the same files, read-only, over a fixed slug grammar, so the page can
open a document in place:

    GET /api/docs                      the catalogue the page draws
    GET /api/docs/{slug}               one document's markdown

## Why it is safe to publish a directory

It is not a file server. A slug must match ``[A-Za-z0-9._-]+``, must not contain
a path separator or ``..``, must end in ``.md``, and the resolved path must sit
*inside* ``docs/``. Anything else is a 404 with no detail about what exists —
an unknown document and a refused traversal are indistinguishable to a caller.
Underscore-prefixed and dot-prefixed files are not listed: they are working
notes, not documentation.

Nothing here reads outside ``docs/``, writes anything, or needs a credential.
The size ceiling exists because a 2 MB markdown file is a browser hang, not a
document: a caller gets a stated refusal instead of a stalled page.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from fastapi import APIRouter, HTTPException

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/docs", tags=["Documentation"])

DOCS_DIR: Path = Path(__file__).resolve().parent.parent / "docs"

#: A slug is a flat filename, nothing more. ``..`` cannot match because dots must
#: follow a leading alphanumeric and a separator cannot appear at all, but the
#: explicit checks below do not rely on the reader noticing that.
_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")

#: Beyond this the answer is a refusal, not a payload. Measured on the tree: the
#: largest guide is well under a quarter of this.
MAX_BYTES = 512 * 1024


def _is_listed(path: Path) -> bool:
    """Working notes (``_draft.md``, ``.keep``) are not documentation."""
    return not path.name.startswith(("_", "."))


def _resolve(slug: str) -> Path:
    """Return the document for ``slug`` or raise the same 404 for every refusal."""
    unknown = HTTPException(status_code=404, detail="Unknown document.")
    if not _SLUG_RE.match(slug) or ".." in slug:
        raise unknown
    if Path(slug).name != slug:  # a separator reached the pattern
        raise unknown
    if not slug.lower().endswith(".md"):
        raise unknown
    root = DOCS_DIR.resolve()
    candidate = (root / slug).resolve()
    if candidate.parent != root or not candidate.is_file() or not _is_listed(candidate):
        raise unknown
    return candidate


def _title_of(path: Path, text: str) -> str:
    """The document's own first heading, or its filename — never a guess."""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip()
    return path.stem.replace("_", " ").title()


def _entry(path: Path) -> dict[str, object]:
    size = path.stat().st_size
    title = path.stem.replace("_", " ").title()
    if size <= MAX_BYTES:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            text = ""
        title = _title_of(path, text)
    return {"slug": path.name, "title": title, "bytes": size, "readable": size <= MAX_BYTES}


@router.get("")
async def catalogue() -> dict[str, object]:
    """Every readable document, sorted by slug, with its real size."""
    if not DOCS_DIR.is_dir():
        return {"documents": [], "reason": "The docs directory is not present in this deployment."}
    entries = [_entry(path) for path in sorted(DOCS_DIR.glob("*.md")) if path.is_file() and _is_listed(path)]
    return {"documents": entries, "total": len(entries)}


@router.get("/{slug}")
async def document(slug: str) -> dict[str, object]:
    """One document's markdown, as the repository holds it."""
    path = _resolve(slug)
    size = path.stat().st_size
    if size > MAX_BYTES:
        raise HTTPException(
            status_code=413,
            detail=(
                f"{path.name} is {size:,} bytes, above the {MAX_BYTES:,}-byte reading limit. "
                "Read it in the repository instead; nothing was truncated."
            ),
        )
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=422, detail=f"{path.name} is not valid UTF-8.") from exc
    except OSError as exc:
        logger.warning("docs_library: %s unreadable: %s", path.name, exc)
        raise HTTPException(status_code=503, detail="The document could not be read.") from exc
    return {
        "slug": path.name,
        "title": _title_of(path, text),
        "bytes": size,
        "markdown": text,
    }
