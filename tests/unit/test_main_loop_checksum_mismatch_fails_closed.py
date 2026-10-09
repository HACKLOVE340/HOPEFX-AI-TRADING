"""Regression: a tampered active model artifact must stop a production process.

Before this fix, ``core.main_loop._verify_model_registry`` treated every
integrity failure as non-fatal whenever ``PAPER_TRADING`` was set, so a
production process in paper mode would keep serving bytes that no longer match
the digest recorded in ``registry.json``. The docstring of that function
already said a mismatch is fatal; this test pins the behaviour to the docstring.

The tests use a real ``ModelRegistry`` manifest on disk and a real artifact file,
so the digest check is the production code path, not a stub.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

import core.main_loop as main_loop
import ml.model_registry as model_registry

pytestmark = pytest.mark.unit


def _write_registry(tmp_path: Path, artifact: Path, digest: str) -> Path:
    manifest = {
        "schema_version": model_registry._SCHEMA_VERSION,
        "active_version": "approved_v1",
        "versions": {
            "approved_v1": {
                "name": "approved_v1",
                "file": str(artifact),
                "sha256": digest,
                "state": "active",
            }
        },
    }
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(manifest))
    return path


@pytest.fixture
def approved_artifact(tmp_path, monkeypatch):
    artifact = tmp_path / "approved_v1.pkl"
    approved_bytes = b"approved model bytes"
    artifact.write_bytes(approved_bytes)
    digest = hashlib.sha256(approved_bytes).hexdigest()
    registry_file = _write_registry(tmp_path, artifact, digest)
    monkeypatch.setattr(model_registry, "_REGISTRY_FILE", registry_file)
    return artifact


def _tamper(artifact: Path) -> None:
    artifact.write_bytes(b"tampered model bytes")


def test_mismatch_is_fatal_in_production_paper_mode(approved_artifact, monkeypatch):
    _tamper(approved_artifact)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("PAPER_TRADING", "true")

    with pytest.raises(SystemExit):
        main_loop._verify_model_registry()


def test_mismatch_is_fatal_in_production_live_mode(approved_artifact, monkeypatch):
    _tamper(approved_artifact)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("PAPER_TRADING", "false")

    with pytest.raises(SystemExit):
        main_loop._verify_model_registry()


def test_intact_artifact_passes_in_production(approved_artifact, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("PAPER_TRADING", "true")

    main_loop._verify_model_registry()  # must not raise


def test_missing_artifact_stays_non_fatal_in_paper_mode(approved_artifact, monkeypatch):
    # Paper mode may run before an artifact exists. Only a *mismatch* is refused.
    approved_artifact.unlink()
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("PAPER_TRADING", "true")

    main_loop._verify_model_registry()  # must not raise


def test_mismatch_is_not_fatal_in_development(approved_artifact, monkeypatch):
    _tamper(approved_artifact)
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("PAPER_TRADING", "true")

    main_loop._verify_model_registry()  # warning only outside production


def test_the_mismatch_marker_is_what_verify_reports(approved_artifact):
    _tamper(approved_artifact)
    ok, msg = model_registry.ModelRegistry().verify("approved_v1")

    assert ok is False
    assert msg.startswith(model_registry.CHECKSUM_MISMATCH_MARKER)
