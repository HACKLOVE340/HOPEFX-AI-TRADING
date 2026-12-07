"""scripts/fetch_presence_models.py puts the pinned smart-turn model and onnxruntime-web's
wasm under frontend/public/presence/ (gitignored), so the browser loads nothing from a CDN."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location("fpm", ROOT / "scripts" / "fetch_presence_models.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_copies_the_verified_model_and_the_runtime(tmp_path, monkeypatch):
    m = _load()
    model = tmp_path / "cache" / "smart-turn-v3.2-cpu.onnx"
    model.parent.mkdir()
    model.write_bytes(b"model")
    ort = tmp_path / "ort"
    ort.mkdir()
    for n in m.ORT_FILES:
        (ort / n).write_bytes(b"w")
    dest = tmp_path / "public"
    monkeypatch.setattr(m.weights, "fetch", lambda name, opener=None: model)
    out = m.install(dest=dest, ort_dist=ort)
    assert (dest / "smart-turn-v3.2-cpu.onnx").read_bytes() == b"model"
    assert sorted(p.name for p in (dest / "ort").iterdir()) == sorted(m.ORT_FILES)
    assert out["model"].endswith("smart-turn-v3.2-cpu.onnx")


def test_missing_runtime_files_are_an_error(tmp_path, monkeypatch):
    import pytest

    m = _load()
    model = tmp_path / "m.onnx"
    model.write_bytes(b"x")
    monkeypatch.setattr(m.weights, "fetch", lambda name, opener=None: model)
    with pytest.raises(FileNotFoundError):
        m.install(dest=tmp_path / "p", ort_dist=tmp_path / "nope")


def test_the_destination_is_gitignored():
    import subprocess

    r = subprocess.run(
        ["git", "check-ignore", "frontend/public/presence/ort/x.wasm"],
        check=False,
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0
