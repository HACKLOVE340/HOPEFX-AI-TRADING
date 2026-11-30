"""Pinned Qwen3-4B GGUF fetch + Ollama import, stub-tested (HF plan item 9). Nothing is downloaded."""

from __future__ import annotations

import pytest

from ai.hf_models import pins
from scripts import fetch_assistant_gguf as fa


def test_the_gguf_is_pinned_to_a_revision_and_sha():
    p = pins.PINS[fa.PIN_KEY]
    assert p.repo == "Qwen/Qwen3-4B-GGUF" and len(p.revision) == 40 and len(p.sha256) == 64
    assert p.path.endswith("Q4_K_M.gguf") and "Apache-2.0" in p.licence


def test_refuses_below_the_disk_floor_without_downloading(tmp_path):
    called = []
    with pytest.raises(pins.DiskFloorError):
        fa.run(directory=tmp_path, opener=lambda u, t: called.append(u) or iter([]),
               free_bytes=lambda _: pins.MIN_FREE_BYTES, importer=lambda *a, **k: None)  # fmt: skip
    assert called == []


def test_imports_into_ollama_under_the_assistant_name_and_reports_the_env(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(fa.pins, "fetch", lambda key, d=None, **kw: tmp_path / "m.gguf")
    out = fa.run(directory=tmp_path, opener=None, importer=lambda path, name, **k: seen.update(path=path, name=name))
    assert seen == {"path": tmp_path / "m.gguf", "name": fa.OLLAMA_NAME}
    assert out == f"OLLAMA_MODEL={fa.OLLAMA_NAME}"
