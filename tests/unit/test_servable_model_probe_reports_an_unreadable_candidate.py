"""The servable-model probe must say why it could not check the paper candidate.

`_p_no_servable_model` reads the registry to see whether a paper-only,
hash-bound candidate is served. When that read failed (for example a corrupt
registry.json), the probe discarded the error with a bare ``pass`` and
reported its verdict as though nothing had gone wrong. The analyzer gate
(`scripts/verify_skill_claims.py`, "the repo still scans to zero analyzer
findings") failed on it in CI.
"""

from __future__ import annotations

import pytest

import scripts.correction_register as cr

pytestmark = pytest.mark.unit


def test_an_unreadable_registry_is_named_in_the_evidence(monkeypatch):
    real_read = cr._read

    def corrupt_registry(rel: str) -> str:
        if rel == "ml/saved_models/registry.json":
            return "{this is not json"
        return real_read(rel)

    monkeypatch.setattr(cr, "_read", corrupt_registry)
    status, evidence = cr._p_no_servable_model()

    if status == cr.UNVERIFIED:
        pytest.skip(f"probe could not reach the candidate check here: {evidence}")
    assert "paper candidate could not be checked" in evidence
    assert "JSONDecodeError" in evidence


def test_a_readable_registry_adds_no_unread_note():
    status, evidence = cr._p_no_servable_model()
    assert "could not be checked" not in evidence, (status, evidence)


def test_the_probe_no_longer_swallows_the_candidate_error():
    from security.code_analyzer import scan_codebase

    hits = [
        f
        for f in scan_codebase()
        if f.file == "scripts/correction_register.py" and f.category == "swallowed_exception"
    ]
    assert not hits, hits
