"""The HOPEFX 60-domain AI register must resolve, and its rules must be able to fail."""

from __future__ import annotations

from pathlib import Path

from scripts import ai_domain_capabilities as ac


def _row(i: int, status: str, evidence: str = "", gap: str = "x", extra: str = "") -> str:
    ev = f'["{evidence}"]' if evidence else "[]"
    return (
        f'[domain-{i:02d}]\nlayer = "A"\ntitle = "T{i}"\nstatus = "{status}"\nevidence = {ev}\ngap = "{gap}"\n{extra}\n'
    )


def _register(tmp_path: Path, rows: list[str], entries: int | None = None) -> Path:
    n = entries if entries is not None else len(rows)
    p = tmp_path / "reg.toml"
    p.write_text(f"[meta]\nentries = {n}\n\n" + "".join(rows), encoding="utf-8")
    return p


def _sixty(tmp_path: Path, override: dict[int, str] | None = None) -> Path:
    (tmp_path / "exists.py").write_text("", encoding="utf-8")
    rows = [_row(i, ac.PARTIAL, "exists.py") for i in range(1, 61)]
    for i, row in (override or {}).items():
        rows[i - 1] = row
    return _register(tmp_path, rows)


def test_the_committed_register_resolves_cleanly():
    report = ac.check()
    assert report.entries == 60
    assert report.blocking == []
    assert report.resolved > 0  # positive control: something was actually checked


def test_no_committed_row_claims_verified_without_runtime_evidence():
    entries, _ = ac.load()
    for e in entries:
        if e.status == ac.VERIFIED:
            assert e.runtime_evidence, e.id


def test_a_clean_synthetic_register_passes(tmp_path):
    assert ac.check(_sixty(tmp_path), repo=tmp_path).blocking == []


def test_missing_evidence_path_blocks(tmp_path):
    reg = _sixty(tmp_path, {5: _row(5, ac.PARTIAL, "gone.py")})
    assert any("does not exist" in b for b in ac.check(reg, repo=tmp_path).blocking)


def test_not_implemented_with_evidence_blocks(tmp_path):
    reg = _sixty(tmp_path, {7: _row(7, ac.NOT_IMPLEMENTED, "exists.py")})
    assert any("pointer to nothing" in b for b in ac.check(reg, repo=tmp_path).blocking)


def test_partial_without_gap_blocks(tmp_path):
    reg = _sixty(tmp_path, {9: _row(9, ac.PARTIAL, "exists.py", gap="")})
    assert any("without a gap" in b for b in ac.check(reg, repo=tmp_path).blocking)


def test_verified_without_runtime_evidence_blocks(tmp_path):
    reg = _sixty(tmp_path, {3: _row(3, ac.VERIFIED, "exists.py")})
    assert any("runtime_evidence" in b for b in ac.check(reg, repo=tmp_path).blocking)


def test_unknown_status_blocks(tmp_path):
    reg = _sixty(tmp_path, {2: _row(2, "DONE", "exists.py")})
    assert any("unknown status" in b for b in ac.check(reg, repo=tmp_path).blocking)


def test_wrong_domain_count_blocks(tmp_path):
    (tmp_path / "exists.py").write_text("", encoding="utf-8")
    reg = _register(tmp_path, [_row(1, ac.PARTIAL, "exists.py")])
    assert any("framework defines 60" in b for b in ac.check(reg, repo=tmp_path).blocking)
