# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The 2026-12-13 re-freeze moves citation line numbers and nothing else.

Every new line is re-located by its anchor (``ai.evals.citations.locate``), so
a hand-typed number that is wrong fails here rather than being trusted.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from ai.evals import citations
from ai.evals import model_eval_set_2026_12_08 as previous
from ai.evals import model_eval_set_2026_12_13 as rf


def test_the_refrozen_versions_verify_against_their_recorded_hashes():
    s1, s2 = rf.build_v1_suite(), rf.build_v2_suite()
    s1.verify(rf.V1_FROZEN_SUITE_SHA256)
    s2.verify(rf.V2_FROZEN_SUITE_SHA256)
    assert (s1.version, s2.version) == ("1-2026-12-13", "2-2026-12-13")
    previous.build_v1_suite().verify(previous.V1_FROZEN_SUITE_SHA256)
    previous.build_v2_suite().verify(previous.V2_FROZEN_SUITE_SHA256)


def test_only_the_listed_citation_lines_changed_and_nothing_else():
    changed: set[str] = set()
    for old_suite, new_suite in (
        (previous.build_v1_suite(), rf.build_v1_suite()),
        (previous.build_v2_suite(), rf.build_v2_suite()),
    ):
        assert [i.id for i in old_suite.items] == [i.id for i in new_suite.items]
        for old, new in zip(old_suite.items, new_suite.items, strict=True):
            if old == new:
                continue
            changed.add(old.id)
            assert replace(new, source=replace(new.source, line=old.source.line)) == old, old.id
            assert rf.LINE_MOVES[(old.source.path, old.source.line)] == new.source.line, old.id
    assert changed == rf.CORRECTED_IDS


@pytest.mark.parametrize(("key", "new_line"), sorted(rf.LINE_MOVES.items()))
def test_each_new_line_is_where_the_anchor_is_found(key, new_line):
    path, old_line = key
    anchors = {it.source.anchor for it in previous.build_v2_suite().items if it.source.line == old_line}
    assert anchors
    # Every anchor cited at the old line is on the new one, and the longest of
    # them occurs nowhere else in the file (so the move is not a coincidence).
    lines = (citations.ROOT / path).read_text(encoding="utf-8").split("\n")
    assert all(a in lines[new_line - 1] for a in anchors), anchors
    assert citations.locate(path, max(anchors, key=len)) == new_line


def test_no_citation_of_the_active_suite_has_drifted():
    assert citations.drift(rf.build_v2_suite().items) == []


def test_locate_refuses_an_anchor_that_is_absent_or_repeated(tmp_path):
    (tmp_path / "f.py").write_text("a = 1\nb = 1\nb = 1\n", encoding="utf-8")
    assert citations.locate("f.py", "a = 1", root=tmp_path) == 1
    with pytest.raises(citations.AnchorNotUnique):
        citations.locate("f.py", "b = 1", root=tmp_path)
    with pytest.raises(citations.AnchorNotUnique):
        citations.locate("f.py", "zzz", root=tmp_path)


def test_drift_reports_a_moved_anchor_and_main_exits_zero_when_none(tmp_path, capsys):
    from ai.evals.model_eval import Citation

    (tmp_path / "f.py").write_text("x = 0\nanchor_here = 1\n", encoding="utf-8")
    first = rf.build_v2_suite().items[0]
    moved = replace(first, source=Citation(path="f.py", line=1, anchor="anchor_here"))
    assert citations.drift([moved], root=tmp_path) == [(first.id, "f.py", 1, 2)]
    assert citations.main() == 0
    assert "0 citation(s) drifted" in capsys.readouterr().out
