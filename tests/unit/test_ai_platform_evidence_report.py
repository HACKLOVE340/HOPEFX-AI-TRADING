from __future__ import annotations

from pathlib import Path

import pytest

from scripts.ai_platform_evidence_report import build_rows, parse_catalogue, resolve_catalogue

ROOT = Path(__file__).resolve().parents[2]


def test_tracked_reference_register_parses_once_per_reference() -> None:
    catalogue = ROOT / "docs" / "ai" / "research" / "REFERENCE_REGISTER_91.md"

    rows = parse_catalogue(catalogue)

    assert len(rows) == 91
    assert len({row["id"] for row in rows}) == 91
    assert rows[0] == {"id": "R-01", "title": "OpenHands / Agent Canvas"}
    assert rows[-1] == {"id": "R-91", "title": "Voice playback ownership"}


def test_original_line_catalogue_format_remains_supported(tmp_path: Path) -> None:
    catalogue = tmp_path / "catalogue.txt"
    catalogue.write_text("R-01 — First reference\nR-02 — Second reference\n", encoding="utf-8")

    assert parse_catalogue(catalogue) == [
        {"id": "R-01", "title": "First reference"},
        {"id": "R-02", "title": "Second reference"},
    ]


def test_default_resolution_falls_back_to_tracked_register(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    register = repo / "docs" / "ai" / "research" / "REFERENCE_REGISTER_91.md"
    register.parent.mkdir(parents=True)
    register.write_text("# register\n", encoding="utf-8")
    uploaded = tmp_path / "missing-upload.txt"

    assert resolve_catalogue(repo, uploaded=uploaded) == register.resolve()


def test_clean_checkout_matrix_keeps_static_only_inventory_truthful() -> None:
    catalogue = ROOT / "docs" / "ai" / "research" / "REFERENCE_REGISTER_91.md"

    rows = build_rows(ROOT, catalogue, ROOT / "audit")

    assert len(rows) == 91
    assert sum(row["audit_state"] == "audited" for row in rows) == 43
    assert sum(row["audit_state"] == "static-only" for row in rows) == 48
    assert sum(row["audit_state"] == "not-audited" for row in rows) == 0


def test_missing_catalogue_rows_fail_loudly(tmp_path: Path) -> None:
    catalogue = tmp_path / "empty.txt"
    catalogue.write_text("not a reference catalogue\n", encoding="utf-8")

    with pytest.raises(ValueError, match="No R-NN catalogue rows"):
        parse_catalogue(catalogue)
