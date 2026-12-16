"""Tests for HMAC supply-chain manifest verification inside ml._verify_checksum."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai.supply_chain.manifest import build_manifest
from ml import _sha256, _verify_checksum


def test_verify_checksum_enforces_signed_supply_chain_manifest_when_enabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    artifact = tmp_path / "model.pkl"
    artifact.write_bytes(b"fake-model-bytes")
    (tmp_path / "model_checksums.json").write_text(
        json.dumps({"model.pkl": _sha256(artifact)}),
        encoding="utf-8",
    )

    # Without MODEL_MANIFEST_VERIFY and without manifest.json, existing SHA-256 check passes.
    monkeypatch.delenv("MODEL_MANIFEST_VERIFY", raising=False)
    monkeypatch.delenv("MODEL_MANIFEST_KEY", raising=False)
    assert _verify_checksum(artifact) is True

    # With MODEL_MANIFEST_VERIFY=true and no manifest.json, fails closed.
    monkeypatch.setenv("MODEL_MANIFEST_VERIFY", "true")
    assert _verify_checksum(artifact) is False

    # With a valid signed manifest.json + matching key, passes.
    key_str = "m" * 48
    manifest = build_manifest(
        tmp_path,
        ["model.pkl"],
        source="local:test",
        licence="MIT",
        created_by="test",
        key=key_str.encode("utf-8"),
    )
    (tmp_path / "manifest.json").write_text(manifest.to_json(), encoding="utf-8")
    monkeypatch.setenv("MODEL_MANIFEST_KEY", key_str)
    assert _verify_checksum(artifact) is True

    # Wrong key fails closed.
    monkeypatch.setenv("MODEL_MANIFEST_KEY", "x" * 48)
    assert _verify_checksum(artifact) is False
