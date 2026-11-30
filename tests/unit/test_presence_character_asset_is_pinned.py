"""Rose (owner choice 2026-11-30) is fetched by a sha256-pinned script, never committed.

The pin is recorded twice: in the fetch script, and in the frontend manifest that
re-checks the bytes before parsing. They must agree.
"""

from __future__ import annotations

import hashlib
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "fetch_presence_character.py"
TS_MANIFEST = ROOT / "frontend" / "src" / "hub" / "character" / "roseAsset.ts"


def _mod():
    spec = importlib.util.spec_from_file_location("fetch_presence_character", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclasses resolve their module by name
    spec.loader.exec_module(mod)
    return mod


def test_pin_records_source_sha256_and_cc0() -> None:
    pin = _mod().ROSE
    assert re.fullmatch(r"[0-9a-f]{64}", pin.sha256)
    assert pin.url.startswith("https://arweave.net/raw/")
    assert pin.licence == "CC0-1.0"
    assert pin.author == "Polygonal Mind"
    assert "100avatars" in pin.collection.lower()


def test_frontend_manifest_agrees_with_the_script() -> None:
    pin = _mod().ROSE
    ts = TS_MANIFEST.read_text()
    assert pin.sha256 in ts
    assert pin.url in ts
    assert "CC0-1.0" in ts


def test_wrong_bytes_are_refused_and_nothing_is_written(tmp_path: Path) -> None:
    mod = _mod()
    dest = tmp_path / "rose.vrm"
    with pytest.raises(mod.PinMismatch):
        mod.fetch(dest, opener=lambda url, timeout, max_bytes: b"not rose")
    assert not dest.exists()


def test_right_bytes_are_written(tmp_path: Path) -> None:
    mod = _mod()
    body = b"pretend-vrm"
    pin = mod.Pin(**{**mod.ROSE.__dict__, "sha256": hashlib.sha256(body).hexdigest(), "size": len(body)})
    dest = tmp_path / "rose.vrm"
    mod.fetch(dest, pin=pin, opener=lambda url, timeout, max_bytes: body)
    assert dest.read_bytes() == body


def test_the_asset_is_gitignored_not_committed() -> None:
    rel = "frontend/public/presence/rose.vrm"
    out = subprocess.run(["git", "ls-files", rel], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    assert out.strip() == ""
    ign = subprocess.run(
        ["git", "check-ignore", "--no-index", rel], cwd=ROOT, capture_output=True, text=True, check=False
    )
    assert ign.stdout.strip() == rel
