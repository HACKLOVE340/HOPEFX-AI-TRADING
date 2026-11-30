"""Pinned HF artifacts: revision-pinned URLs, namespaced cache, sha256, disk floor."""

from __future__ import annotations

import hashlib
import ast
from pathlib import Path

import pytest

from ai.hf_models import pins


def _pin(body: bytes, key="t.bin", repo="acme/model", path="tokenizer.json"):
    p = pins.HFPin(key, repo, "a" * 40, path, hashlib.sha256(body).hexdigest(), len(body), "MIT", "card", "test")
    pins.register(p)
    return p


def test_urls_are_pinned_to_a_revision_never_main():
    for p in pins.PINS.values():
        assert "/resolve/main/" not in p.url and len(p.revision) == 40, p.key
        assert p.url == f"https://huggingface.co/{p.repo}/resolve/{p.revision}/{p.path}"


def test_every_pin_records_a_sha256_and_licence():
    for p in pins.PINS.values():
        assert len(p.sha256) == 64 and p.size > 0 and p.licence and p.licence_source, p.key


def test_cache_paths_are_namespaced_by_repo(tmp_path):
    a = _pin(b"x", key="a.tok", repo="one/m")
    b = _pin(b"x", key="b.tok", repo="two/m")
    assert pins.pin_path(a, tmp_path) != pins.pin_path(b, tmp_path)


def test_fetch_streams_verifies_and_caches(tmp_path):
    body = b"hello" * 1000
    p = _pin(body, key="ok.bin")
    got = pins.fetch("ok.bin", tmp_path, opener=lambda u, t: iter([body[:7], body[7:]]), free_bytes=lambda _: 10**12)
    assert got.read_bytes() == body and pins.locate("ok.bin", tmp_path) == got
    assert got == pins.pin_path(p, tmp_path)


def test_fetch_discards_a_mismatch(tmp_path):
    _pin(b"good", key="bad.bin")
    with pytest.raises(pins.PinUnavailable):
        pins.fetch("bad.bin", tmp_path, opener=lambda u, t: iter([b"evil"]), free_bytes=lambda _: 10**12)
    assert not any(tmp_path.rglob("*bad*"))


def test_fetch_refuses_below_the_disk_floor_without_downloading(tmp_path):
    _pin(b"z" * 100, key="big.bin")
    called = []
    with pytest.raises(pins.DiskFloorError):
        pins.fetch(
            "big.bin",
            tmp_path,
            opener=lambda u, t: called.append(u) or iter([]),
            free_bytes=lambda _: pins.MIN_FREE_BYTES + 50,
        )
    assert called == []


def test_locate_refuses_a_tampered_file(tmp_path):
    p = _pin(b"orig", key="tamper.bin")
    path = pins.pin_path(p, tmp_path)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"changed")
    with pytest.raises(pins.PinUnavailable):
        pins.locate("tamper.bin", tmp_path)


def test_package_opens_no_socket():
    root = Path(__file__).resolve().parents[2] / "ai" / "hf_models"
    for f in root.glob("*.py"):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            names = (
                [a.name for a in node.names]
                if isinstance(node, ast.Import)
                else ([node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
            )
            for n in names:
                assert n.split(".")[0] not in {"socket", "urllib", "requests", "httpx", "http", "huggingface_hub"}, (
                    f,
                    n,
                )
