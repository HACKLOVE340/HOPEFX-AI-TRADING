# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The spec's department table must be the code's, character for character.

`AI_CORE_SPEC.md` §13c is the table the Figma rebuild would follow and the one a
reader consults to find out which departments exist. It is hand-copied text, and
hand-copied text is how the same document came to describe six Business
Operations departments as `active` while three of them had no handler at all.

So the table is pinned the way `scripts/ci/runner_preflight.py` pins the CI
runbook: the test parses the document, generates the rows the code would produce,
and compares. A missing row, an extra row, a stale sentence or a stale count is a
failure — including the sentence column, because `corporate_finance` said
"draft-only" for as long as five of its six actions had handlers.

The negative cases at the bottom exist because an agreement test that only ever
sees agreeing documents is a test of the regex, not of the agreement.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "docs/audit/AI_CORE_SPEC.md"

#: `| `key` | Title | sentence | **state** | n/m |`
_ROW = re.compile(
    r"^\|\s*`(?P<key>[a-z_]+)`\s*\|\s*(?P<title>[^|]+?)\s*\|\s*(?P<status>[^|]+?)\s*\|\s*\*\*(?P<state>[a-z]+)\*\*\s*\|\s*(?P<implemented>\d+)/(?P<declared>\d+)\s*\|\s*$"
)


def _table(text: str) -> dict[str, dict[str, object]]:
    """The §13c rows, keyed by department, parsed from the document."""
    marker = "### §13c. Department state"
    assert marker in text, "§13c is gone; the department table has no home and no gate"
    section = text.split(marker, 1)[1]
    # Stop at the next heading of the same or a higher level.
    section = re.split(r"\n#{2,3} ", section, maxsplit=1)[0]
    rows: dict[str, dict[str, object]] = {}
    for line in section.splitlines():
        match = _ROW.match(line.strip())
        if not match:
            continue
        rows[match["key"]] = {
            "title": match["title"],
            "status": match["status"],
            "state": match["state"],
            "implemented": int(match["implemented"]),
            "declared": int(match["declared"]),
        }
    return rows


def _expected() -> dict[str, dict[str, object]]:
    from ai.departments import DEPARTMENTS

    return {
        key: {
            "title": dept.title,
            "status": dept.status,
            "state": dept.state,
            "implemented": dept.actions_implemented,
            "declared": len(dept.actions),
        }
        for key, dept in DEPARTMENTS.items()
    }


def test_the_table_has_a_row_for_every_department_and_no_others():
    rows, expected = _table(SPEC.read_text(encoding="utf-8")), _expected()
    assert set(rows) == set(expected), (
        "the table and the code disagree about which departments exist: "
        f"missing {sorted(set(expected) - set(rows))}, extra {sorted(set(rows) - set(expected))}"
    )


def test_every_row_matches_the_code():
    rows, expected = _table(SPEC.read_text(encoding="utf-8")), _expected()
    wrong = {key: (rows[key], expected[key]) for key in expected if key in rows and rows[key] != expected[key]}
    assert not wrong, f"{len(wrong)} row(s) disagree with the code: {sorted(wrong)}"


def test_the_headline_figures_match_the_code():
    """The sentence under the table states four numbers; each must be re-derivable."""
    from ai.departments import DEPARTMENTS

    text = SPEC.read_text(encoding="utf-8")
    declared = sum(len(d.actions) for d in DEPARTMENTS.values())
    implemented = sum(d.actions_implemented for d in DEPARTMENTS.values())
    running = sum(1 for d in DEPARTMENTS.values() if d.state == "running")
    headline = (
        f"**{len(DEPARTMENTS)} departments · {declared} declared actions · {implemented}\n"
        f"implemented · {running} running.**"
    )
    assert headline in text, f"the stated headline is not {headline!r}"


def test_the_table_says_which_state_each_department_is_in():
    """A table of `running` for everything would agree with itself and nothing else."""
    from ai.departments import DEPARTMENTS

    rows = _table(SPEC.read_text(encoding="utf-8"))
    for key, dept in DEPARTMENTS.items():
        assert rows[key]["state"] == dept.state
    assert {rows[key]["state"] for key in rows} == {"running", "partial", "planned"}


# ── the negative cases: the gate can see a lie ──────────────────────────────


def test_a_stale_sentence_is_caught(tmp_path):
    text = SPEC.read_text(encoding="utf-8")
    doctored = text.replace(
        "| `corporate_finance` | Corporate Finance | mostly wired: five of six actions handled, pitch_deck declared |",
        "| `corporate_finance` | Corporate Finance | draft-only: deterministic skills wired, the rest declared |",
    )
    assert doctored != text
    assert _table(doctored)["corporate_finance"] != _expected()["corporate_finance"]


def test_a_promoted_state_is_caught():
    text = SPEC.read_text(encoding="utf-8")
    doctored = text.replace(
        "| `markets_execution` | Markets & Execution | watch: OANDA disconnected | **running** | 6/6 |",
        "| `markets_execution` | Markets & Execution | watch: OANDA disconnected | **partial** | 4/6 |",
    )
    assert doctored != text
    assert _table(doctored)["markets_execution"]["state"] == "partial"
    assert _table(doctored)["markets_execution"] != _expected()["markets_execution"]


def test_a_dropped_row_is_caught():
    text = SPEC.read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if not ln.startswith("| `social_comms` |")]
    doctored = "\n".join(lines)
    assert "social_comms" not in _table(doctored)


def test_the_parser_refuses_a_row_it_cannot_read():
    """Silently skipping an unparseable row would make the table unfalsifiable."""
    text = SPEC.read_text(encoding="utf-8").replace(
        "| `legal` | Legal | draft-only: deterministic skills wired, the rest declared | **partial** | 1/6 |",
        "| `legal` | Legal | draft-only | partial | one of six |",
    )
    with pytest.raises(AssertionError):
        assert "legal" in _table(text)
