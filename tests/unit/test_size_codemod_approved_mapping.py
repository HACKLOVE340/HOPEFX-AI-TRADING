"""The owner-approved size mapping (`--approved`, 2026-10-09) is safe to apply.

`scripts/frontend_size_codemod.py` has two tables, and they must stay separate:

* `EXACT` maps only byte-identical sizes, so nothing moves at the default density.
* `APPROVED_SIZE_MAP` maps the sizes that sit *between* tokens (9, 14, 16, 18,
  20, 22, 24). Those are visible changes, approved by the owner as a
  nearest-token mapping. They must never leak into `EXACT`, or `--selftest`
  would stop being a guarantee that nothing moves.

These tests pin four things: every approved target is a token `:root` declares;
the approved table is disjoint from `EXACT`; a style literal is rewritten to the
approved token; and a chart or canvas literal is never rewritten.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from scripts.frontend_size_codemod import (
    APPROVED_SIZE_MAP,
    EXACT,
    _declared,
    rewrite,
    selftest,
    selftest_approved,
)


def test_every_approved_target_is_a_declared_token():
    assert selftest_approved() == 0


def test_approved_table_is_disjoint_from_the_byte_identical_table():
    overlap = set(APPROVED_SIZE_MAP) & set(EXACT)
    assert not overlap, f"{sorted(overlap)} would make --selftest's guarantee false"
    # The exact-mapping guarantee itself must still hold.
    assert selftest() == 0


def test_approved_targets_match_the_owner_list():
    # Recorded decision (2026-10-09). Changing one of these is a new approval.
    assert APPROVED_SIZE_MAP == {
        "9": "--fs-micro",
        "14": "--fs-body",
        "16": "--fs-value",
        "18": "--fs-title",
        "20": "--fs-head",
        "22": "--fs-head",
        "24": "--fs-head",
    }


def test_style_literal_is_rewritten_to_the_approved_token():
    src = "const s = <span style={{ fontSize: 14, color: 'red' }}>x</span>;"
    out, counts = rewrite(src, allow_declarations=False, table=APPROVED_SIZE_MAP)
    assert "fontSize: 'var(--fs-body)'" in out
    assert counts == {"--fs-body": 1}


def test_chart_literal_is_never_rewritten():
    # A chart library takes fontSize as a number. The writer must refuse this
    # shape even with the approved table, because a string would be silent.
    src = "chart.applyOptions({ layout: { fontSize: 14 } });"
    out, counts = rewrite(src, allow_declarations=False, table=APPROVED_SIZE_MAP)
    assert out == src
    assert counts == {}


def test_declared_tokens_read_from_root_are_the_scale():
    declared = _declared(":root")
    assert declared["--fs-body"] == "13px"
    assert declared["--fs-head"] == "21px"
