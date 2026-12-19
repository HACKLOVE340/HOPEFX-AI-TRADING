"""The 2026-12-14 re-freeze moves citation line numbers and nothing else.

Two PRs merged into main in parallel: ``e807dc12`` re-froze the suites as the
2026-12-13 versions, and PR #444 (commit ``48509fe1``) then moved code in
``risk/manager.py``, so all 18 of that module's moved citations pointed at the wrong
line again. Every older file stays byte-for-byte as it was (its hashes still
verify), and the new dated versions differ from the ORIGINAL frozen v1/v2 ONLY in
``source.line`` of the ids in ``CORRECTED_IDS`` — and from the 2026-12-13 versions
only in ``source.line`` too. That keeps a score measured on any of them a score on
the same questions.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from ai.evals import model_eval_set as v1
from ai.evals import model_eval_set_2026_12_08 as rf08
from ai.evals import model_eval_set_2026_12_13 as rf13
from ai.evals import model_eval_set_2026_12_14 as rf
from ai.evals import model_eval_set_2026_12_17 as active
from ai.evals import model_eval_set_v2 as v2

ROOT = Path(__file__).resolve().parents[2]


def test_every_older_version_still_verifies_against_its_recorded_hash():
    v1.build_suite().verify(v1.FROZEN_SUITE_SHA256)
    v2.build_suite().verify(v2.FROZEN_SUITE_SHA256)
    rf08.build_v1_suite().verify(rf08.V1_FROZEN_SUITE_SHA256)
    rf08.build_v2_suite().verify(rf08.V2_FROZEN_SUITE_SHA256)
    rf13.build_v1_suite().verify(rf13.V1_FROZEN_SUITE_SHA256)
    rf13.build_v2_suite().verify(rf13.V2_FROZEN_SUITE_SHA256)
    assert rf13.V1_FROZEN_SUITE_SHA256.startswith("7cb07c7a")
    assert rf13.V2_FROZEN_SUITE_SHA256.startswith("61c176b3")


def test_the_refrozen_versions_verify_against_their_recorded_hashes():
    s1, s2 = rf.build_v1_suite(), rf.build_v2_suite()
    s1.verify(rf.V1_FROZEN_SUITE_SHA256)
    s2.verify(rf.V2_FROZEN_SUITE_SHA256)
    assert (s1.version, s2.version) == ("1-2026-12-14", "2-2026-12-14")
    assert s1.name == s2.name == v1.SUITE_NAME
    older_v1 = {v1.FROZEN_SUITE_SHA256, rf08.V1_FROZEN_SUITE_SHA256, rf13.V1_FROZEN_SUITE_SHA256}
    older_v2 = {v2.FROZEN_SUITE_SHA256, rf08.V2_FROZEN_SUITE_SHA256, rf13.V2_FROZEN_SUITE_SHA256}
    assert rf.V1_FROZEN_SUITE_SHA256 not in older_v1
    assert rf.V2_FROZEN_SUITE_SHA256 not in older_v2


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


def test_against_the_2026_12_13_versions_only_line_numbers_differ():
    for old_suite, new_suite in (
        (rf13.build_v1_suite(), rf.build_v1_suite()),
        (rf13.build_v2_suite(), rf.build_v2_suite()),
    ):
        for old, new in _pairs(old_suite, new_suite):
            assert replace(new, source=replace(new.source, line=old.source.line)) == old, old.id
    # The same original lines are moved, and nothing new is.
    assert set(rf.LINE_MOVES) == set(rf13.LINE_MOVES)
    assert rf.CORRECTED_IDS == rf13.CORRECTED_IDS


def test_every_moved_citation_now_points_at_its_unique_anchor_and_the_2026_12_13_line_does_not():
    lines = (ROOT / "risk/manager.py").read_text(encoding="utf-8").split("\n")
    for it in rf.build_v2_suite().items:
        if it.id in rf.CORRECTED_IDS:
            successor = {item.id: item for item in active.build_v2_suite().items}[it.id]
            assert successor.source.path == it.source.path
            assert successor.source.anchor == it.source.anchor
            assert it.source.anchor in lines[successor.source.line - 1], it.id
            assert sum(it.source.anchor in line for line in lines) == 1, it.id
    for key, new_line in rf.LINE_MOVES.items():
        old_line = rf13.LINE_MOVES[key]
        if old_line == new_line:
            continue
        anchors = {it.source.anchor for it in rf.build_v2_suite().items if it.source.line == new_line}
        assert anchors and not any(a in lines[old_line - 1] for a in anchors), old_line


def test_every_historical_citation_is_valid_or_carried_by_the_active_successor():
    cache: dict[str, list[str]] = {}
    for it in rf.build_v2_suite().items:
        lines = cache.setdefault(it.source.path, (ROOT / it.source.path).read_text(encoding="utf-8").split("\n"))
        assert 1 <= it.source.line <= len(lines), it.id
        successor = {item.id: item for item in active.build_v2_suite().items}[it.id]
        assert successor.source.path == it.source.path and successor.source.anchor == it.source.anchor
        assert successor.source.anchor in lines[successor.source.line - 1], it.id
