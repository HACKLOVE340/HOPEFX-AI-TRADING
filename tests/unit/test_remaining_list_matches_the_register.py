# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The remaining-list and the review page read the register the same way.

## What this guards

`audit-2026-10/REMAINING.md` is generated from `FINDINGS.md` and served in the app
at `/review/doc/remaining`, beside a progress page that counts the same register.
Two readers, one document — and the first version of the generator and the page
disagreed: the page said **62 rows / 43 done**, the generator said **58 / 39**, and
both were reading the same file with the same classifier.

The cause was the register's table having **two row shapes**:

* four columns (rows 1–53): `| # | Finding | Class | Why it ranks here |`
* five columns (rows 54–58): `| # | Finding | measured | evidence | state |`

Reading column 2 for both reported F-111 as `measured` — i.e. closed — while its
own last cell says `PARTLY FIXED … **OPEN**: …`. The fix is one shared helper
(`core.review_surfaces.class_cell`). These tests keep it shared and keep it
working, because the failure mode is silent: a list that is *shorter than it should
be* looks like progress.

## The injected-defect control

A gate that only asserts "the two agree" passes when both are wrong in the same
way, so the shape tests below feed the classifier the register's real shapes —
including the exact row that was mis-read — and assert the row is **open**. The
last test asserts the served document is byte-identical to a fresh build, which is
what makes a stale list impossible to serve.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
if str(REPO / "audit-2026-10") not in sys.path:
    sys.path.insert(0, str(REPO / "audit-2026-10"))

from core.review_surfaces import _findings_rows, _status_kind, class_cell


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


class TestTheRegisterHasTwoRowShapes:
    """Both shapes are in the file; a reader that assumes one mis-states rows."""

    def test_four_column_row_takes_its_class_from_the_third_cell(self) -> None:
        row = _cells("| 1 | **F-43** fixed palette | **FIXED 2026-10-14** | At 1.10:1 the title was invisible |")
        assert class_cell(row) == "**FIXED 2026-10-14**"
        assert _status_kind(class_cell(row)) == "done"

    def test_five_column_row_takes_its_state_from_the_last_cell(self) -> None:
        row = _cells(
            "| 58 | **F-111** a dark subtree | measured 2026-10-14 | /observability 23 elements | "
            "**PARTLY FIXED** — trading grounds follow the theme. **OPEN**: NewsTicker |"
        )
        assert class_cell(row).startswith("**PARTLY FIXED**")

    def test_the_row_that_was_mis_read_is_not_closed(self) -> None:
        """F-111's own line, as it stands in the register.

        Read as column 2 this said `measured 2026-10-14` — a closed row — and the
        open list lost the one finding whose decision is the owner's. This is the
        injection: the exact text, asserted open.
        """
        register = (REPO / "audit-2026-10" / "FINDINGS.md").read_text(encoding="utf-8")
        line = next(
            (ln for ln in register.splitlines() if ln.startswith("| 58 |") and "F-111" in ln),
            None,
        )
        assert line is not None, "the register no longer carries an F-111 row"
        cells = _cells(line)
        kind = _status_kind(class_cell(cells))
        assert kind == "open", f"F-111 read as {kind!r} — its cell says {class_cell(cells)[:80]!r}"

    def test_a_partly_fixed_row_is_never_done(self) -> None:
        for text in (
            "**PARTLY FIXED** — the measured cases are tokenised; the rest is open",
            "**PART-FIXED 2026-10-13** · the revocation store is done; the sweep is open",
        ):
            assert _status_kind(text) != "done", text


class TestTheTwoReadersAgree:
    """The page and the generator must not hold two totals for one register."""

    def test_row_count_and_kinds_match_between_the_page_and_the_generator(self) -> None:
        import build_remaining as br

        page_rows = _findings_rows(REPO)
        generated = br.register_rows()
        assert len(page_rows) == len(generated), (
            f"the page counts {len(page_rows)} rows and the generator {len(generated)} — "
            "one of them is reading a different table"
        )
        page_kinds = sorted(_status_kind(r["status"]) for r in page_rows)
        generated_kinds = sorted(r.kind for r in generated)
        assert page_kinds == generated_kinds

    def test_no_row_is_unclassifiable(self) -> None:
        kinds = [_status_kind(r["status"]) for r in _findings_rows(REPO)]
        assert kinds, "no rows were read at all — the parse is broken, not the register"
        assert "other" not in kinds, (
            f"{kinds.count('other')} rows have no readable state; a row whose state cannot be "
            "read is silently neither fixed nor open"
        )

    def test_rows_inside_the_provenance_comment_are_not_counted(self, tmp_path) -> None:
        """Test comments themselves, not uniqueness of unrelated live rank/IDs.

        The live register has distinct findings with colliding ranks/IDs. An
        assertion that all ranks are unique is not a comment-exclusion control.
        """
        register = tmp_path / "audit-2026-10" / "FINDINGS.md"
        register.parent.mkdir()
        register.write_text(
            "| 1 | **F-43** current finding | **FIXED** | measured |\n"
            "<!-- provenance only\n"
            "| 1 | **F-43** current finding | **FIXED** | measured |\n"
            "-->\n"
        )
        rows = _findings_rows(tmp_path)
        assert len(rows) == 1
        assert rows[0]["title"] == "current finding"

    def test_different_findings_with_colliding_ids_are_not_discarded(self, tmp_path, monkeypatch) -> None:
        import build_remaining as br

        register = tmp_path / "audit-2026-10" / "FINDINGS.md"
        register.parent.mkdir()
        register.write_text(
            "| 81 | **F-139** missing page operation | **FIXED** | measured |\n"
            "| 81 | **F-139** empty equity curve | **FIXED** | different defect |\n"
        )
        monkeypatch.setattr(br, "REGISTER", register)
        rows = br.register_rows()
        assert len(rows) == 2, "a colliding label is not a duplicate finding"
        assert [r.ident for r in rows] == ["F-139", "F-139"]
        assert "missing page operation" in rows[0].title
        assert "empty equity curve" in rows[1].title

    def test_an_absent_register_is_not_a_clean_empty_list(self, tmp_path, monkeypatch) -> None:
        import build_remaining as br

        monkeypatch.setattr(br, "REGISTER", tmp_path / "audit-2026-10" / "FINDINGS.md")
        with pytest.raises(br.Unreadable):
            br.register_rows()


class TestTheServedDocumentIsCurrent:
    """A stale list is the failure this whole file exists to prevent."""

    @pytest.mark.parametrize("name", ["remaining"])
    def test_the_generated_document_matches_a_fresh_build(self, name: str) -> None:
        import re

        import build_remaining as br

        path = REPO / "audit-2026-10" / "REMAINING.md"
        assert path.exists(), "REMAINING.md is missing — the app serves a 404 for /review/doc/remaining"

        def _mask_live_probe_row(text: str) -> str:
            # The live-counts row reads `/review/summary.json` off whatever app
            # is answering on :8000 at build time — an ops reading, not one of
            # the document's sources. A dev server running during one build and
            # not the next made this comparison flip with the environment, so
            # the row is masked in both texts: everything the document DERIVES
            # must match; the probe row says whatever the machine said.
            return re.sub(
                r"^\| the running app's own counts \|.*/review/summary\.json.*\|$",
                "| the running app's own counts | <masked live probe> | /review/summary.json |",
                text,
                flags=re.MULTILINE,
            )

        fresh = _mask_live_probe_row(br.build())
        assert fresh == _mask_live_probe_row(path.read_text(encoding="utf-8")), (
            "REMAINING.md is stale. Run: python audit-2026-10/build_remaining.py"
        )

    def test_the_document_is_served_by_the_app(self) -> None:
        from core.review_surfaces import DOCS

        assert "remaining" in DOCS, "the generated list is not reachable from the running platform"
        assert DOCS["remaining"].name == "REMAINING.md"
