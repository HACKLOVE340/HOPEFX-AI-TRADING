"""A cited registry entry resolves only when it really exists, and a lookup
that breaks says so instead of reading as "not found".

Found by the code analyzer's swallowed-exception rule (2026-12-06):
``EvidenceVerifier._check_registry_entry`` treated the return of
``ai.hub.capabilities.verify()`` as a dict (it is a ``VerificationReport``, so
that branch never matched) and called ``ModelRegistry.get`` (no such method),
with both failures swallowed by ``except Exception: pass``. Every registry
citation -- including ``model:xgb_horizon5_v3``, which IS registered -- came
back "Registry entry not found".
"""

from __future__ import annotations

import json
import logging

import pytest

from ml import model_registry
from ai.verification.evidence import EvidenceVerifier


def _registry_sources(text: str):
    return [s for s in EvidenceVerifier()._verify_sources(text) if s.kind == "registry"]


@pytest.fixture
def tmp_model_registry(tmp_path, monkeypatch):
    path = tmp_path / "registry.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": 2,
                "active_version": "my_model_v1",
                "versions": {"my_model_v1": {"file": "my_model_v1.pkl"}},
            }
        )
    )
    monkeypatch.setattr(model_registry, "_REGISTRY_FILE", path)
    return path


def test_a_registered_model_is_found(tmp_model_registry):
    [src] = _registry_sources("Backtest used model:my_model_v1 as the baseline.")
    assert src.source == "model:my_model_v1"
    assert src.resolved is True, src.detail


def test_an_absent_model_is_not_found(tmp_model_registry):
    [src] = _registry_sources("Backtest used model:no_such_model_zz as the baseline.")
    assert src.resolved is False
    assert "not found" in src.detail.lower()


def test_the_committed_active_model_is_found():
    # The exact citation the analyzer triage showed resolving False.
    [src] = _registry_sources("Signal came from model:xgb_horizon5_v3.")
    assert src.resolved is True, src.detail


def test_a_capability_id_is_found_and_an_unknown_one_is_not():
    [found] = _registry_sources("See capability:arch.layer_a.presence for the claim.")
    assert found.source == "capability:arch.layer_a.presence"
    assert found.resolved is True, found.detail
    [missing] = _registry_sources("See capability:arch.no_such_capability_zz for the claim.")
    assert missing.resolved is False


def test_a_broken_lookup_is_reported_as_an_error_not_as_absent(tmp_model_registry, monkeypatch, caplog):
    def boom(self, name):
        raise RuntimeError("manifest unreadable")

    monkeypatch.setattr(model_registry.ModelRegistry, "get_version", boom)
    with caplog.at_level(logging.WARNING, logger="ai.verification.evidence"):
        [src] = _registry_sources("Backtest used model:my_model_v1 as the baseline.")
    assert src.resolved is False  # unverified stays unverified (fail closed)
    assert "lookup failed" in src.detail.lower() and "RuntimeError" in src.detail
    assert "not found" not in src.detail.lower()
    assert any(r.levelno >= logging.WARNING for r in caplog.records)
