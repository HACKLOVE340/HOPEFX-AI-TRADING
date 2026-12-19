"""The 2026-12-13 re-freeze moves citation line numbers and nothing else.

Commit ``f5523a31b`` moved code in ``risk/manager.py`` after the 2026-12-08
re-freeze, so 14 of that module's moved citations pointed at the wrong line again.
Every older file stays byte-for-byte as it was (its hashes still verify), and the
new dated versions differ from the ORIGINAL frozen v1/v2 ONLY in ``source.line`` of
the ids in ``CORRECTED_IDS`` — and from the 2026-12-08 versions only in
``source.line`` too. That keeps a score measured on any of them a score on the same
questions.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from ai.evals import model_eval_set as v1
from ai.evals import model_eval_set_2026_12_08 as rf08
from ai.evals import model_eval_set_2026_12_13 as rf
from ai.evals import model_eval_set_2026_12_17 as active
from ai.evals import model_eval_set_v2 as v2

ROOT = Path(__file__).resolve().parents[2]


def test_every_older_version_still_verifies_against_its_recorded_hash():
    v1.build_suite().verify(v1.FROZEN_SUITE_SHA256)
    v2.build_suite().verify(v2.FROZEN_SUITE_SHA256)
    rf08.build_v1_suite().verify(rf08.V1_FROZEN_SUITE_SHA256)
    rf08.build_v2_suite().verify(rf08.V2_FROZEN_SUITE_SHA256)
    assert rf08.V1_FROZEN_SUITE_SHA256.startswith("3c706027")
    assert rf08.V2_FROZEN_SUITE_SHA256.startswith("af8d4cbc")


def test_the_refrozen_versions_verify_against_their_recorded_hashes():
    s1, s2 = rf.build_v1_suite(), rf.build_v2_suite()
    s1.verify(rf.V1_FROZEN_SUITE_SHA256)
    s2.verify(rf.V2_FROZEN_SUITE_SHA256)
    assert (s1.version, s2.version) == ("1-2026-12-13", "2-2026-12-13")
    assert s1.name == s2.name == v1.SUITE_NAME
    assert rf.V1_FROZEN_SUITE_SHA256 not in {v1.FROZEN_SUITE_SHA256, rf08.V1_FROZEN_SUITE_SHA256}
    assert rf.V2_FROZEN_SUITE_SHA256 not in {v2.FROZEN_SUITE_SHA256, rf08.V2_FROZEN_SUITE_SHA256}


def _pairs(old, new):
    assert [it.id for it in old.items] == [it.id for it in new.items], "order (and so splits) changed"
    return zip(old.items, new.items, strict=True)


def test_only_the_listed_citation_lines_changed_from_the_originals():
    changed: set[str] = set()
    for old_suite, new_suite in ((v1.build_suite(), rf.build_v1_suite()), (v2.build_suite(), rf.build_v2_suite())):
        for old, new in _pairs(old_suite, new_suite):
            if old == new:
                continue
            changed.add(old.id)
            # Everything except the line number is identical.
            assert replace(new, source=replace(new.source, line=old.source.line)) == old, old.id
            assert rf.LINE_MOVES[(old.source.path, old.source.line)] == new.source.line, old.id
    assert changed == rf.CORRECTED_IDS
    assert len(changed) == 18


def test_against_the_2026_12_08_versions_only_line_numbers_differ():
    for old_suite, new_suite in (
        (rf08.build_v1_suite(), rf.build_v1_suite()),
        (rf08.build_v2_suite(), rf.build_v2_suite()),
    ):
        for old, new in _pairs(old_suite, new_suite):
            assert replace(new, source=replace(new.source, line=old.source.line)) == old, old.id
    # The same original lines are moved, and nothing new is.
    assert set(rf.LINE_MOVES) == set(rf08.LINE_MOVES)
    assert rf.CORRECTED_IDS == rf08.CORRECTED_IDS


def _superseded(it, lines: list[str]) -> bool:
    """Has the newest re-freeze moved this 2026-12-13 citation to a line that holds its anchor?

    The 2026-12-13 module is never edited after its hashes were recorded; when code moves
    again, a later dated module carries the citation (its docstring says so). A stale
    2026-12-13 line is acceptable ONLY when that successor exists, moves the same item, and
    its line points at the anchor in the current tree.
    """
    by_id = {s.id: s for s in active.build_v2_suite().items}
    successor = by_id[it.id]
    return (
        successor.source.line != it.source.line
        and successor.source.path == it.source.path
        and successor.source.anchor == it.source.anchor
        and it.source.anchor in lines[successor.source.line - 1]
    )


def test_every_moved_citation_now_points_at_its_unique_anchor_and_the_2026_12_08_line_does_not():
    # Superseded 2026-12-14: PR #444 (commit 48509fe1) moved risk/manager.py again, so a
    # 2026-12-13 line may be stale, but only where model_eval_set_2026_12_14 carries it.
    lines = (ROOT / "risk/manager.py").read_text(encoding="utf-8").split("\n")
    for it in rf.build_v2_suite().items:
        if it.id in rf.CORRECTED_IDS:
            assert it.source.anchor in lines[it.source.line - 1] or _superseded(it, lines), it.id
            assert sum(it.source.anchor in line for line in lines) == 1, it.id
    for key, new_line in rf.LINE_MOVES.items():
        old_line = rf08.LINE_MOVES[key]
        if old_line == new_line:
            continue
        anchors = {it.source.anchor for it in rf.build_v2_suite().items if it.source.line == new_line}
        assert anchors and not any(a in lines[old_line - 1] for a in anchors), old_line


def test_every_citation_in_the_2026_12_13_v2_points_at_its_text_or_is_superseded():
    # Was "...in the active v2...": since 2026-12-14 the active suite is
    # model_eval_set_2026_12_17, checked with full strictness by
    # tests/unit/test_eval_suite_refreeze_2026_12_17.py.
    cache: dict[str, list[str]] = {}
    for it in rf.build_v2_suite().items:
        lines = cache.setdefault(it.source.path, (ROOT / it.source.path).read_text(encoding="utf-8").split("\n"))
        assert 1 <= it.source.line <= len(lines), it.id
        assert it.source.anchor in lines[it.source.line - 1] or _superseded(it, lines), (
            f"{it.id}: {it.source.path}:{it.source.line}"
        )
