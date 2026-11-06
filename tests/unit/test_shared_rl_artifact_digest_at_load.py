"""A shared-RL artifact is deserialised only when its bytes match the manifest digest.

The default loaders used to call ``PPO.load(path)`` and ``joblib.load(path)``
directly, which deserialises whatever is on disk at that moment. Deserialisation
can run code, so the bytes that were hashed must be the bytes that are loaded.
"""

from __future__ import annotations

import hashlib

import pytest

from ml import shared_serving


def _artifact(tmp_path, payload: bytes = b"policy-bytes"):
    path = tmp_path / "shared_ppo.zip"
    path.write_bytes(payload)
    return path, hashlib.sha256(payload).hexdigest()


def test_matching_digest_returns_the_exact_bytes(tmp_path):
    path, digest = _artifact(tmp_path)
    assert shared_serving._verify_integrity(path, digest) == b"policy-bytes"


def test_tampered_file_is_refused_before_any_deserialisation(tmp_path):
    path, digest = _artifact(tmp_path)
    path.write_bytes(b"malicious-payload")
    with pytest.raises(ValueError, match="digest mismatch"):
        shared_serving._verify_integrity(path, digest)


def test_missing_digest_is_refused(tmp_path):
    path, _ = _artifact(tmp_path)
    with pytest.raises(ValueError, match="no usable digest"):
        shared_serving._verify_integrity(path, "")


def test_default_classifier_loader_refuses_a_tampered_file(tmp_path):
    path, digest = _artifact(tmp_path)
    path.write_bytes(b"malicious-payload")
    with pytest.raises(ValueError, match="digest mismatch"):
        shared_serving.SharedRLServingAdapter._load_classifier(path, digest)
