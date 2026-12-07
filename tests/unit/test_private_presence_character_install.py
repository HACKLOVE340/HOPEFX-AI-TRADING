"""Owner decision 2026-12-01: the owner's own Mixamo-derived file is installed
locally, pinned by sha256, under the gitignored presence folder; never committed."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import fetch_presence_character as fpc

GLB = b"glTF" + b"\x02\x00\x00\x00" + b"\x00" * 24


def test_install_copies_and_pins(tmp_path: Path) -> None:
    src = tmp_path / "Michelle.glb"
    src.write_bytes(GLB)
    dest = tmp_path / "private"
    out = fpc.install_private(src, dest_dir=dest)
    assert out == dest / "character.glb"
    manifest = json.loads((dest / "character.json").read_text())
    assert manifest["sha256"] == hashlib.sha256(GLB).hexdigest()
    assert manifest["file"] == "character.glb"
    assert manifest["name"] == "Michelle"


def test_install_refuses_a_non_glb(tmp_path: Path) -> None:
    src = tmp_path / "x.glb"
    src.write_bytes(b"<html>")
    with pytest.raises(ValueError):
        fpc.install_private(src, dest_dir=tmp_path / "p")


def test_install_refuses_a_wrong_expected_sha(tmp_path: Path) -> None:
    src = tmp_path / "x.glb"
    src.write_bytes(GLB)
    with pytest.raises(fpc.PinMismatch):
        fpc.install_private(src, dest_dir=tmp_path / "p", expected_sha256="0" * 64)


def test_private_folder_is_gitignored() -> None:
    probe = ".cache/hopefx-presence/character.glb"
    r = subprocess.run(["git", "check-ignore", "-q", probe], cwd=ROOT, check=False)
    assert r.returncode == 0
