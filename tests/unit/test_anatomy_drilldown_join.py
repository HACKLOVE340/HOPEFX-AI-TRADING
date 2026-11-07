"""F-41: use actual classified detail links, not a permanently pending column.

The four-floor score remains comparable with the historical capture. F4 is a
separate, explicitly supplied link capture; absence is pending, never false.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "audit-2026-10/analyze-anatomy.py"
spec = importlib.util.spec_from_file_location("anatomy_depth", SCRIPT)
assert spec is not None and spec.loader is not None
anatomy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(anatomy)


def test_detail_capture_is_measured_not_left_pending() -> None:
    row = {"counts": {"detail-route": 1}, "detail_routes": [{"href": "/positions/p1"}]}
    assert anatomy.drilldown_verdict(row) is True


def test_a_captured_page_with_no_record_links_really_is_false() -> None:
    assert anatomy.drilldown_verdict({"counts": {"known-route": 3}, "detail_routes": []}) is False


def test_absent_or_broken_capture_is_pending_not_zero() -> None:
    for row in (None, {"error": "capture failed"}, {"counts": {"detail-route": 1}, "detail_routes": []}):
        assert anatomy.drilldown_verdict(row) == "pending"


def test_the_cli_joins_only_the_supplied_capture_and_keeps_the_four_floor_score(tmp_path) -> None:
    capture = tmp_path / "anatomy.json"
    links = tmp_path / "links.json"
    out = tmp_path / "depth"
    capture.write_text(
        json.dumps(
            {
                "routes": [
                    {
                        "route": "/trade",
                        "counts_content": {"tables": 1, "buttons": 3},
                        "headings": ["Trade", "Positions"],
                        "markers": {"empty_state": True},
                    }
                ]
            }
        )
    )
    links.write_text(
        json.dumps(
            {
                "pages": [
                    {
                        "route": "/trade",
                        "counts": {"detail-route": 1},
                        "detail_routes": [{"href": "/positions/p1"}],
                    }
                ]
            }
        )
    )
    # Copy the instrument too: even the pre-fix CLI must be unable to overwrite
    # the standing capture when it ignores an option it does not yet understand.
    script = tmp_path / "analyze-anatomy.py"
    script.write_bytes(SCRIPT.read_bytes())
    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--anatomy",
            str(capture),
            "--links-classification",
            str(links),
            "--out-dir",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    lines = (out / "per-page.tsv").read_text().splitlines()
    row = dict(zip(lines[0].split("\t"), lines[1].split("\t"), strict=True))
    assert row["F4_drilldown"] == "True"
    assert row["score"] == "4", "joining F4 must not quietly change the old /4 denominator"
    summary = (out / "SUMMARY.md").read_text()
    assert "1 measured" in summary and "supplemental" in summary
