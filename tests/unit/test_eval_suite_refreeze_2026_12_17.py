"""The new citation overlay preserves historic manifests and all question content."""

from dataclasses import replace
from pathlib import Path

from ai.evals import model_eval_set_2026_12_14 as old
from ai.evals import model_eval_set_2026_12_17 as current

ROOT = Path(__file__).resolve().parents[2]


def test_hashes_and_only_listed_citations_change():
    old.build_v1_suite().verify(old.V1_FROZEN_SUITE_SHA256)
    old.build_v2_suite().verify(old.V2_FROZEN_SUITE_SHA256)
    current.build_v1_suite().verify(current.V1_FROZEN_SUITE_SHA256)
    current.build_v2_suite().verify(current.V2_FROZEN_SUITE_SHA256)
    changed = set()
    for before, after in (
        (old.build_v1_suite(), current.build_v1_suite()),
        (old.build_v2_suite(), current.build_v2_suite()),
    ):
        assert [it.id for it in before.items] == [it.id for it in after.items]
        for a, b in zip(before.items, after.items, strict=True):
            if a != b:
                changed.add(a.id)
                assert b.source.line == current.LINE_MOVES[(a.source.path, a.source.line)]
                assert replace(b, source=replace(b.source, line=a.source.line)) == a
    assert changed == current.CORRECTED_IDS


def test_all_citations_and_moved_anchors_are_unique():
    cache = {}
    for it in current.build_v2_suite().items:
        if it.source.path not in cache:
            cache[it.source.path] = (ROOT / it.source.path).read_text(encoding="utf-8").splitlines()
        lines = cache[it.source.path]
        assert 1 <= it.source.line <= len(lines)
        assert it.source.anchor in lines[it.source.line - 1], it.id
        if it.id in current.CORRECTED_IDS:
            assert sum(it.source.anchor in line for line in lines) == 1, it.id
