# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The docs library publishes documentation, and refuses everything else.

The endpoint exists so `/docs` can open a guide without leaving the page. That
makes it a file reader reachable by slug, which is exactly the shape a directory
traversal wears, so the refusals are the subject of this file rather than a
footnote:

  * a traversal, an absolute path, a non-markdown file and an unknown name all
    answer the SAME 404 — a caller cannot use the difference to enumerate;
  * a working note is not documentation and is not listed or served;
  * a document over the reading ceiling is refused with its measured size, not
    silently truncated;
  * the catalogue is measured from the directory, so a document added to the
    repository appears without a second edit.

These call the route functions directly: no app boot, no database, no network —
the module has no dependencies beyond a directory.
"""

from __future__ import annotations

import asyncio

import pytest
from fastapi import HTTPException

from api import docs_library

pytestmark = [pytest.mark.unit]


def call(coro):
    return asyncio.run(coro)


def test_the_catalogue_lists_the_repository_documents():
    payload = call(docs_library.catalogue())
    documents = payload["documents"]
    assert payload["total"] == len(documents) > 10
    slugs = {entry["slug"] for entry in documents}
    # Named documents a reader is sent to by the page's cards.
    assert "INSTALLATION.md" in slugs
    assert "QUICKSTART.md" in slugs
    assert all(entry["slug"].endswith(".md") for entry in documents)
    assert all(isinstance(entry["bytes"], int) and entry["bytes"] > 0 for entry in documents)


def test_the_catalogue_hides_working_notes(tmp_path, monkeypatch):
    (tmp_path / "GUIDE.md").write_text("# A guide\n", encoding="utf-8")
    (tmp_path / "_draft.md").write_text("# Working notes\n", encoding="utf-8")
    (tmp_path / ".keep").write_text("", encoding="utf-8")
    monkeypatch.setattr(docs_library, "DOCS_DIR", tmp_path)

    payload = call(docs_library.catalogue())

    assert [entry["slug"] for entry in payload["documents"]] == ["GUIDE.md"]
    with pytest.raises(HTTPException) as refused:
        call(docs_library.document("_draft.md"))
    assert refused.value.status_code == 404


def test_a_document_comes_back_with_its_own_title():
    payload = call(docs_library.document("FAQ.md"))
    assert payload["slug"] == "FAQ.md"
    assert payload["markdown"].strip()
    assert payload["bytes"] == len(payload["markdown"].encode("utf-8"))
    # The title is the document's first H1, not the filename restyled.
    first_heading = next(line[2:].strip() for line in payload["markdown"].splitlines() if line.startswith("# "))
    assert payload["title"] == first_heading


@pytest.mark.parametrize(
    "slug",
    [
        "../../etc/passwd",
        "..%2F..%2Fetc%2Fpasswd",
        "/etc/passwd",
        "docs/FAQ.md",
        "FAQ.md/..",
        "FAQ.txt",
        "",
        ".keep",
        "nope.md",
        "FAQ.md\x00",
    ],
)
def test_every_non_document_is_the_same_404(slug):
    with pytest.raises(HTTPException) as refused:
        call(docs_library.document(slug))
    assert refused.value.status_code == 404
    # The refusal says nothing about what does exist.
    assert refused.value.detail == "Unknown document."


def test_a_document_over_the_ceiling_is_refused_with_its_size(tmp_path, monkeypatch):
    oversized = tmp_path / "HUGE.md"
    oversized.write_bytes(b"x" * (docs_library.MAX_BYTES + 1))
    monkeypatch.setattr(docs_library, "DOCS_DIR", tmp_path)

    with pytest.raises(HTTPException) as refused:
        call(docs_library.document("HUGE.md"))

    assert refused.value.status_code == 413
    assert "above the" in refused.value.detail
    assert "nothing was truncated" in refused.value.detail

    listing = call(docs_library.catalogue())
    entry = next(e for e in listing["documents"] if e["slug"] == "HUGE.md")
    assert entry["readable"] is False


def test_a_missing_docs_directory_is_stated_not_faked(tmp_path, monkeypatch):
    monkeypatch.setattr(docs_library, "DOCS_DIR", tmp_path / "absent")
    payload = call(docs_library.catalogue())
    assert payload["documents"] == []
    assert "not present" in str(payload["reason"])


def test_every_document_the_page_offers_exists():
    """The cards must not advertise a guide this deployment cannot open.

    `DocsPage` lists 29 markdown files by slug. A slug with no file behind it is
    a control that opens a refusal — honest, but on a documentation page it is a
    broken promise. This reads the page's own list rather than a copy of it.
    """
    import re
    from pathlib import Path

    page = Path(__file__).resolve().parents[2] / "frontend" / "src" / "pages" / "DocsPage.tsx"
    slugs = re.findall(r"href: '([A-Za-z0-9._-]+\.md)', doc: true", page.read_text(encoding="utf-8"))
    assert len(slugs) >= 25
    missing = [slug for slug in slugs if not (docs_library.DOCS_DIR / slug).is_file()]
    assert missing == []
    catalogue = {entry["slug"] for entry in call(docs_library.catalogue())["documents"]}
    assert set(slugs) <= catalogue
