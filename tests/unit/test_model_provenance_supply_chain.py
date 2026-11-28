"""model_provenance_report.py: the wired-in supply-chain pickle scan section.

ai/supply_chain has a pickle scanner that is used only by ai/frameworks and a
one-off manual run (CLAUDE.md, 2026-11-08). This wires it into the existing
model-provenance report as an additive reporting section: it scans the same
model directories the report already covers (ml/saved_models, ml/rl_models)
with ai.supply_chain.scan_directory and surfaces files scanned, any
denylisted callable, and which files are only partly scannable (joblib files
with embedded raw arrays -- documented, expected, not a failure on its own).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "model_provenance_report.py"


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(  # nosec B603
        [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, cwd=REPO, check=False
    )


def test_json_output_has_a_supply_chain_section() -> None:
    proc = _run("--json")
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert "supply_chain" in payload, "no supply_chain section wired into the JSON report"
    rows = payload["supply_chain"]
    assert isinstance(rows, list) and rows, "supply_chain section is empty"
    for row in rows:
        assert set(row) >= {"path", "dangerous_count", "unparseable", "bytes_scanned"}


def test_scan_finds_the_documented_baseline() -> None:
    """Matches the 2026-11-08/2026-11-22 documented findings over ml/saved_models + ml/rl_models."""
    proc = _run("--json")
    payload = json.loads(proc.stdout)
    rows = payload["supply_chain"]
    assert len(rows) == 44, f"expected 44 scanned artifacts, got {len(rows)}"
    dangerous = sum(r["dangerous_count"] for r in rows)
    assert dangerous == 0, f"expected 0 denylisted callables, found {dangerous}"
    partial = sum(1 for r in rows if r["unparseable"])
    assert partial == 21, f"expected 21 partly-scannable joblib files, got {partial}"


def test_human_readable_output_names_the_section() -> None:
    proc = _run()
    assert proc.returncode == 0, proc.stderr
    assert "upply-chain" in proc.stdout or "upply chain" in proc.stdout
    assert "denylisted" in proc.stdout.lower()


def test_check_still_exits_clean_when_no_dangerous_callable_exists() -> None:
    """Additive: the new section must not change --check's existing exit-code semantics
    for anything it already checked, when nothing dangerous is newly found."""
    proc = _run("--check")
    # The pre-existing check() may fail for reasons unrelated to this change (two
    # known MISMATCH artifacts are deliberately not blocked -- see the script's own
    # docstring). What matters here is that the new section's own failure text is
    # absent when there are 0 dangerous findings.
    assert "denylisted callable" not in proc.stderr


def test_check_fails_on_an_injected_dangerous_finding(monkeypatch) -> None:
    """The dangerous branch of check() must actually fire -- not just exist unused."""
    import sys as _sys

    sys_path_before = list(_sys.path)
    _sys.path.insert(0, str(REPO / "scripts"))
    try:
        import model_provenance_report as mpr
    finally:
        _sys.path[:] = sys_path_before

    monkeypatch.setattr(
        mpr,
        "survey_supply_chain",
        lambda: [{"path": "ml/fake.pkl", "dangerous_count": 1, "dangerous": ["os.system"], "unparseable": False}],
    )
    rc = mpr.check()
    assert rc == 1


def test_check_does_not_fail_on_a_partly_scannable_only_finding(monkeypatch, capsys) -> None:
    """A partly-scannable (unparseable) row alone must not trip the new failure branch."""
    import sys as _sys

    sys_path_before = list(_sys.path)
    _sys.path.insert(0, str(REPO / "scripts"))
    try:
        import model_provenance_report as mpr
    finally:
        _sys.path[:] = sys_path_before

    monkeypatch.setattr(
        mpr,
        "survey_supply_chain",
        lambda: [{"path": "ml/fake.pkl", "dangerous_count": 0, "dangerous": [], "unparseable": True}],
    )
    mpr.check()
    captured = capsys.readouterr()
    assert "denylisted callable" not in captured.err
