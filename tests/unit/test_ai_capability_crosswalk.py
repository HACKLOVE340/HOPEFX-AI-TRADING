"""The 320-capability crosswalk must resolve, and every rule in it must be able to fail."""

from __future__ import annotations

from pathlib import Path

from scripts import ai_capability_crosswalk as cw
from scripts import ai_domain_capabilities as dom

PARTIAL = cw.domains.PARTIAL
NOT_IMPL = cw.domains.NOT_IMPLEMENTED


def _row(
    n: int,
    status: str = PARTIAL,
    evidence: str = "exists.py",
    gap: str = "x",
    maps: str = '"domain-01"',
    title: str | None = None,
    extra: str = "",
) -> str:
    dnum = (n - 1) // 20 + 1
    ev = f'["{evidence}"]' if evidence else "[]"
    return (
        f'["3.{dnum}.{(n - 1) % 20 + 1:02d}"]\noriginal_domain = "3.{dnum}"\n'
        f'title = "{title or f"T{n}"}"\nmaps_to = [{maps}]\nstatus = "{status}"\n'
        f'evidence = {ev}\ngap = "{gap}"\n{extra}\n'
    )


def _write(tmp_path: Path, rows: list[str], entries: int | None = None) -> Path:
    n = entries if entries is not None else len(rows)
    p = tmp_path / "cw.toml"
    p.write_text(f"[meta]\nentries = {n}\n\n" + "".join(rows), encoding="utf-8")
    return p


def _full(tmp_path: Path, override: dict[int, str] | None = None) -> Path:
    (tmp_path / "exists.py").write_text("", encoding="utf-8")
    rows = [_row(i) for i in range(1, 321)]
    for i, row in (override or {}).items():
        rows[i - 1] = row
    return _write(tmp_path, rows)


def _blocking(tmp_path: Path, override: dict[int, str] | None = None) -> list[str]:
    return cw.check(_full(tmp_path, override), repo=tmp_path).blocking


def test_the_committed_crosswalk_resolves_cleanly():
    report = cw.check()
    assert report.rows == 320
    assert report.blocking == []
    assert report.resolved > 0  # positive control: something was actually checked
    assert sorted(report.per_domain.values()) == [20] * 16


def test_no_committed_row_claims_verified_without_runtime_evidence():
    rows, _ = cw.load()
    for r in rows:
        if r.status == cw.VERIFIED:
            assert r.runtime_evidence, r.id


def test_every_committed_mapping_names_a_real_domain():
    rows, _ = cw.load()
    known = {e.id for e in dom.load()[0]}
    assert rows and all(set(r.maps_to) <= known and r.maps_to for r in rows)


def test_a_clean_synthetic_crosswalk_passes(tmp_path):
    assert _blocking(tmp_path) == []


def test_wrong_row_count_blocks(tmp_path):
    (tmp_path / "exists.py").write_text("", encoding="utf-8")
    reg = _write(tmp_path, [_row(i) for i in range(1, 320)])
    assert any("defines 320" in b for b in cw.check(reg, repo=tmp_path).blocking)


def test_declared_entry_count_mismatch_is_refused(tmp_path):
    (tmp_path / "exists.py").write_text("", encoding="utf-8")
    reg = _write(tmp_path, [_row(i) for i in range(1, 321)], entries=319)
    try:
        cw.load(reg)
    except cw.CrosswalkBroken:
        return
    raise AssertionError("a count that disagrees with the rows must be refused")


def test_a_domain_with_the_wrong_capability_count_blocks(tmp_path):
    # Move one row from 3.1 into 3.2: 19 and 21.
    moved = _row(1).replace('["3.1.01"]', '["3.2.21"]').replace('original_domain = "3.1"', 'original_domain = "3.2"')
    assert any("carries 19" in b for b in _blocking(tmp_path, {1: moved}))


def test_duplicate_id_is_refused(tmp_path):
    (tmp_path / "exists.py").write_text("", encoding="utf-8")
    rows = [_row(i) for i in range(1, 321)] + [_row(1)]
    reg = _write(tmp_path, rows, entries=321)
    try:
        cw.load(reg)
    except cw.CrosswalkBroken:
        return
    raise AssertionError("two rows with one id must be refused")


def test_duplicate_title_in_a_domain_blocks(tmp_path):
    assert any("duplicate capability title" in b for b in _blocking(tmp_path, {2: _row(2, title="T1")}))


def test_id_domain_mismatch_blocks(tmp_path):
    bad = _row(3).replace('original_domain = "3.1"', 'original_domain = "3.9"')
    assert any("does not match the id" in b for b in _blocking(tmp_path, {3: bad}))


def test_malformed_id_blocks(tmp_path):
    bad = _row(4).replace('["3.1.04"]', '["3.17.04"]')
    assert any("not of the form" in b for b in _blocking(tmp_path, {4: bad}))


def test_empty_maps_to_blocks(tmp_path):
    assert any("maps_to is empty" in b for b in _blocking(tmp_path, {5: _row(5, maps="")}))


def test_maps_to_an_unknown_domain_blocks(tmp_path):
    assert any("not a domain" in b for b in _blocking(tmp_path, {6: _row(6, maps='"domain-99"')}))


def test_missing_evidence_path_blocks(tmp_path):
    assert any("does not exist" in b for b in _blocking(tmp_path, {7: _row(7, evidence="gone.py")}))


def test_partial_without_evidence_blocks(tmp_path):
    assert any("no evidence" in b for b in _blocking(tmp_path, {8: _row(8, evidence="")}))


def test_not_implemented_with_evidence_blocks(tmp_path):
    assert any("pointer to nothing" in b for b in _blocking(tmp_path, {9: _row(9, NOT_IMPL)}))


def test_planned_with_evidence_blocks(tmp_path):
    assert any("pointer to nothing" in b for b in _blocking(tmp_path, {9: _row(9, "PLANNED")}))


def test_not_implemented_without_gap_blocks(tmp_path):
    assert any("without a gap" in b for b in _blocking(tmp_path, {10: _row(10, NOT_IMPL, "", gap="")}))


def test_partial_without_gap_blocks(tmp_path):
    assert any("without a gap" in b for b in _blocking(tmp_path, {11: _row(11, gap="")}))


def test_verified_without_runtime_evidence_blocks(tmp_path):
    assert any("runtime_evidence" in b for b in _blocking(tmp_path, {12: _row(12, cw.VERIFIED)}))


def test_unknown_status_blocks(tmp_path):
    assert any("unknown status" in b for b in _blocking(tmp_path, {13: _row(13, "DONE")}))


def test_a_missing_file_is_refused_not_passed(tmp_path):
    try:
        cw.load(tmp_path / "absent.toml")
    except cw.CrosswalkBroken:
        return
    raise AssertionError("a missing crosswalk must be refused")
