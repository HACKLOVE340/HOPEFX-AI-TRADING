"""The compact on-disk layout of artifacts/requirements_traceability.json is lossless.

The matrix stores each test path once, in `paths`, and rows hold indexes into it,
so the committed file fits under the repository's 500 KB large-file limit
(726 KB indented, 544 KB merely compact). These tests pin that the layout loses
nothing, that every reader goes through scripts/traceability_artifact.py, and that
a corrupted index is caught rather than silently resolved to the wrong file.
"""

from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
ARTIFACT = REPO / "artifacts" / "requirements_traceability.json"
LIMIT = 500 * 1024


def _fmt():
    spec = importlib.util.spec_from_file_location("trace_fmt_under_test", REPO / "scripts" / "traceability_artifact.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _real_payload():
    return _fmt().load(ARTIFACT)


def test_the_committed_artifact_is_under_the_large_file_limit():
    assert ARTIFACT.stat().st_size < LIMIT, f"{ARTIFACT.stat().st_size} bytes"


def test_compact_then_expand_returns_the_real_rows_exactly():
    fmt = _fmt()
    payload = _real_payload()
    assert payload["requirements"], "the artifact has no rows"
    assert fmt.expand(fmt.compact(copy.deepcopy(payload))) == payload
    assert fmt.loads(fmt.dumps(payload)) == payload


def test_the_dump_is_deterministic():
    fmt = _fmt()
    payload = _real_payload()
    assert fmt.dumps(payload) == fmt.dumps(copy.deepcopy(payload))
    assert ARTIFACT.read_text(encoding="utf-8") == fmt.dumps(payload), "the committed file is not the canonical dump"


def test_every_cited_test_path_resolves_to_a_file():
    payload = _real_payload()
    missing = sorted({p for row in payload["requirements"] for p in row["test_files"] if not (REPO / p).is_file()})
    assert not missing, f"rows cite test files that do not exist: {missing[:5]}"
    assert all(isinstance(p, str) for row in payload["requirements"] for p in row["test_files"])


def test_a_corrupted_index_is_refused_not_resolved_elsewhere():
    fmt = _fmt()
    stored = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    row = next(r for r in stored["requirements"] if r["test_files"])
    row["test_files"][0] = len(stored["paths"]) + 7
    with pytest.raises(fmt.TraceabilityFormatError):
        fmt.expand(stored)


def test_a_shifted_index_changes_the_expanded_rows():
    """A corruption that stays in range must still be visible as a different matrix."""
    fmt = _fmt()
    original = _real_payload()
    stored = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    row = next(r for r in stored["requirements"] if r["test_files"])
    row["test_files"][0] = (row["test_files"][0] + 1) % len(stored["paths"])
    assert fmt.expand(stored) != original


def test_the_readers_decode_through_the_format_module():
    """No reader parses the compact layout itself: each one loads the shared module."""
    readers = [
        REPO / "scripts" / "requirements_traceability.py",
        REPO / "scripts" / "correction_register.py",
        REPO / "scripts" / "ci" / "assurance_report.py",
    ]
    for path in readers:
        text = path.read_text(encoding="utf-8")
        assert "traceability_artifact.py" in text, f"{path.name} does not use scripts/traceability_artifact.py"
        assert '"paths"' not in text.replace("traceability_artifact", ""), f"{path.name} reads the compact layout"


def test_the_readers_see_full_paths(monkeypatch):
    """The correction register's matrix probes read rows with path strings, not indexes."""
    spec = importlib.util.spec_from_file_location("cr_under_test", REPO / "scripts" / "correction_register.py")
    cr = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(__import__("sys").modules, spec.name, cr)  # dataclasses resolve via sys.modules
    spec.loader.exec_module(cr)
    payload = cr._traceability_format().loads(ARTIFACT.read_text(encoding="utf-8"))
    assert all(isinstance(p, str) for row in payload["requirements"] for p in row["test_files"])
    status, _evidence = cr._p_requirements_traceability()
    assert status in {cr.FIXED, cr.OPEN, cr.PARTIAL}, "the matrix probe could not read the artifact"
