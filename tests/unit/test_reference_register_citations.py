"""The reference register shows citation fields only where the repository records them.

The owner's citation format is local record, intended use, and rights action. The
index does not record intended use, and most local records are absent. The register
must say "not recorded" rather than invent a value, and it must never report a
licence reading for a reference whose licence file was not read.
"""

from __future__ import annotations

import importlib.util
import pathlib
import sys

import pytest

pytestmark = pytest.mark.unit

REPO = pathlib.Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def audit():
    spec = importlib.util.spec_from_file_location("ai_reference_audit", REPO / "scripts" / "ai_reference_audit.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _row(rid: str, **over) -> dict:
    base = {
        "id": rid,
        "title": f"Ref {rid}",
        "upstream": f"https://github.com/o/{rid}",
        "local_record": f"docs/ai/research/2026-10-17/{rid}.md",
        "local_record_present": False,
        "pins_declared_in_index": [],
        "pins_resolved": [],
        "licence_spdx": "MIT",
        "archived": False,
        "repo_reachable": True,
        "dependency_declared": [],
        "source_files_mentioning": {},
        "status": "reference-only",
    }
    base.update(over)
    return base


def _table_row(md: str, rid: str) -> list[str]:
    for line in md.splitlines():
        if line.startswith(f"| {rid} |"):
            return [c.strip() for c in line.strip("|").split("|")]
    raise AssertionError(f"no register row for {rid}")


def test_the_citation_columns_are_present(audit) -> None:
    md = audit.render_markdown([_row("R-02")])
    header = next(line for line in md.splitlines() if line.startswith("| ID |"))
    assert header.endswith("| Local record | Intended use | Rights action |")


def test_an_absent_local_record_is_said_to_be_absent(audit) -> None:
    cells = _table_row(audit.render_markdown([_row("R-02")]), "R-02")
    assert cells[-3].endswith("(absent from checkout)")


def test_intended_use_is_never_invented(audit) -> None:
    rows = [_row("R-02", local_record_present=True), _row("R-03")]
    md = audit.render_markdown(rows)
    for rid in ("R-02", "R-03"):
        assert _table_row(md, rid)[-2] == "not recorded"


def test_a_spdx_licence_without_a_read_is_not_given_a_rights_action(audit) -> None:
    cells = _table_row(audit.render_markdown([_row("R-02", licence_spdx="MIT")]), "R-02")
    assert cells[-1].startswith("not recorded")
    assert "no reading of the text" in cells[-1]


def test_a_licence_file_that_was_read_gives_its_recorded_action(audit) -> None:
    # R-13 has a recorded reading in LICENCE_READ; that reading, and only it, is shown.
    row = _row("R-13", licence_spdx="NOASSERTION")
    cells = _table_row(audit.render_markdown([row]), "R-13")
    assert cells[-1] == audit.LICENCE_READ["R-13"][2]


def test_no_reference_claims_an_intended_use(audit) -> None:
    md = audit.render_markdown([_row(f"R-{n:02d}") for n in range(1, 4)])
    assert "Intended use` as not recorded" in md
