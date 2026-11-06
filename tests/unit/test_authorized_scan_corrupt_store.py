"""A corrupt scan-store file must refuse, not read as empty and get overwritten.

Measured 2026-10-21: ``read_json`` returned the default for a corrupt file and
logged nothing, so ``findings()`` answered ``[]`` and the next write replaced the
corrupt file. Two states that must stay distinct: "no findings" and "the findings
file would not parse".
"""

import pytest

from security.authorized_scan.store import ScanStore, ScanStoreCorrupt


def test_missing_findings_file_reads_as_empty(tmp_path):
    store = ScanStore(tmp_path)
    assert store.findings() == []


def test_corrupt_findings_file_refuses_instead_of_reading_empty(tmp_path):
    store = ScanStore(tmp_path)
    path = store._path("findings")
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ScanStoreCorrupt):
        store.findings()


def test_corrupt_findings_file_is_not_overwritten_by_a_write(tmp_path):
    """Both real writers read before they write (runner.py and api.py), so the
    read is the guard: a corrupt file refuses there and is never replaced."""
    store = ScanStore(tmp_path)
    path = store._path("findings")
    corrupt = "{not json"
    path.write_text(corrupt, encoding="utf-8")
    with pytest.raises(ScanStoreCorrupt):
        rows = store.findings()
        store.set_findings(rows + [{"id": "new"}])
    assert path.read_text(encoding="utf-8") == corrupt, "a corrupt findings file was overwritten"
