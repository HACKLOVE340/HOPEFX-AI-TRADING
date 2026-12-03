"""Read-only licence evidence helper: no network, temp files only."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from scripts import show_manifest_licence as s

TEXT = "".join(f"line {i}\n" for i in range(1, 61)).encode()


def _mf(tmp_path, sha=None, read=True):
    rec = {
        "id": "org/m",
        "tier": "S",
        "role": "quantised_runtime",
        "revision": "a" * 40,
        "licence": "apache-2.0",
        "licence_file_name": "LICENSE" if read else None,
        "licence_file_read": read,
        "licence_file_sha256": (sha or hashlib.sha256(TEXT).hexdigest()) if read else None,
        "licence_file_bytes": len(TEXT) if read else None,
        "distillation_eligible": read,
        "distillation_block_reason": None if read else "no_licence_file",
        "download_approved": False,
        "files": [],
    }
    ds = {"id": "org/d", "purpose": "eval", "revision": "b" * 40, "licence": "mit", "licence_text_read": False}
    p = tmp_path / "m.json"
    p.write_text(json.dumps({"models": [rec], "datasets": [ds]}))
    return p


def test_prints_the_manifest_evidence(tmp_path, capsys):
    rc = s.main(["org/m", "--manifest", str(_mf(tmp_path))])
    out = capsys.readouterr().out
    assert rc == 0
    assert "apache-2.0" in out and "LICENSE" in out and str(len(TEXT)) in out
    assert hashlib.sha256(TEXT).hexdigest() in out and "distillation_eligible: true" in out


def test_matching_file_is_verified_and_first_40_lines_printed(tmp_path, capsys):
    f = tmp_path / "LICENSE"
    f.write_bytes(TEXT)
    rc = s.main(["org/m", "--manifest", str(_mf(tmp_path)), "--file", str(f)])
    out = capsys.readouterr().out
    assert rc == 0 and "sha256 matches" in out.lower()
    assert "line 40\n" in out and "line 41" not in out


def test_mismatching_file_exits_2_and_prints_no_text(tmp_path, capsys):
    f = tmp_path / "LICENSE"
    f.write_bytes(TEXT + b"tampered\n")
    rc = s.main(["org/m", "--manifest", str(_mf(tmp_path)), "--file", str(f)])
    out = capsys.readouterr()
    assert rc == 2 and "MISMATCH" in out.err and "line 1\n" not in out.out


def test_missing_local_file_exits_2(tmp_path, capsys):
    rc = s.main(["org/m", "--manifest", str(_mf(tmp_path)), "--file", str(tmp_path / "nope")])
    assert rc == 2 and "cannot read" in capsys.readouterr().err


def test_record_without_licence_evidence_cannot_verify_a_file(tmp_path, capsys):
    f = tmp_path / "LICENSE"
    f.write_bytes(TEXT)
    rc = s.main(["org/m", "--manifest", str(_mf(tmp_path, read=False)), "--file", str(f)])
    assert rc == 2 and "no licence file evidence" in capsys.readouterr().err


def test_dataset_record_is_shown_but_has_no_file_hash(tmp_path, capsys):
    p = _mf(tmp_path)
    assert s.main(["org/d", "--manifest", str(p)]) == 0
    assert "licence_text_read: false" in capsys.readouterr().out
    f = tmp_path / "LICENSE"
    f.write_bytes(TEXT)
    assert s.main(["org/d", "--manifest", str(p), "--file", str(f)]) == 2


def test_unknown_repo_and_bad_manifest_exit_1(tmp_path, capsys):
    assert s.main(["org/zzz", "--manifest", str(_mf(tmp_path))]) == 1
    assert s.main(["org/m", "--manifest", str(tmp_path / "missing.json")]) == 1
    assert "ERROR" in capsys.readouterr().err


def test_helper_is_read_only_and_networkless():
    src = Path(s.__file__).read_text(encoding="utf-8")
    for banned in ("urllib", "requests", "socket", "write_text", "write_bytes", "open(" + "'w"):
        assert banned not in src
