"""EvidenceVerifier: registry lookups and independent-review verdicts map to honest outcomes."""

from __future__ import annotations

import logging
import sys
import types

import pytest

from ai.verification.evidence import EvidenceVerifier

pytestmark = pytest.mark.unit


def _caps(monkeypatch, result):
    mod = types.ModuleType("ai.hub.capabilities")
    mod.verify = result if callable(result) else (lambda: result)
    monkeypatch.setitem(sys.modules, "ai.hub.capabilities", mod)


def _registry(monkeypatch, get):
    mod = types.ModuleType("ml.model_registry")

    class ModelRegistry:
        def get(self, entry):
            return get(entry)

    mod.ModelRegistry = ModelRegistry
    monkeypatch.setitem(sys.modules, "ml.model_registry", mod)


def test_an_entry_named_in_the_capability_register_is_found(monkeypatch):
    _caps(monkeypatch, {"ml.signal": "LIVE xgb_horizon5_v3"})
    assert EvidenceVerifier()._check_registry_entry("xgb_horizon5_v3") is True


def test_an_entry_in_the_model_registry_is_found(monkeypatch):
    _caps(monkeypatch, {"other": "nothing"})
    _registry(monkeypatch, lambda e: {"version": e})
    assert EvidenceVerifier()._check_registry_entry("v9") is True


def test_an_entry_neither_register_knows_is_not_found_and_the_failures_are_logged(monkeypatch, caplog):
    def boom():
        raise RuntimeError("register unavailable")

    def missing(entry):
        raise KeyError(entry)

    _caps(monkeypatch, boom)
    _registry(monkeypatch, missing)
    with caplog.at_level(logging.DEBUG, logger="ai.verification.evidence"):
        assert EvidenceVerifier()._check_registry_entry("ghost") is False
    text = caplog.text
    assert "result scan failed for ghost" in text and "registry lookup failed for ghost" in text


@pytest.mark.parametrize(
    ("verdict", "expected"),
    [
        ({"verdict": "confirm"}, "confirmed"),
        ({"verdict": "refute"}, "refuted"),
        ({"verdict": "maybe"}, "uncertain"),
        ({}, "uncertain"),
    ],
)
def test_the_reviewer_verdict_maps_to_an_outcome(verdict, expected):
    assert EvidenceVerifier(reviewer=lambda f: verdict)._run_independent_review("x") == expected


def test_no_reviewer_is_reported_as_not_reviewed():
    assert EvidenceVerifier()._run_independent_review("x") == "not_reviewed"


def test_a_failing_reviewer_is_uncertain_not_confirmed(caplog):
    def broken(_):
        raise TimeoutError("reviewer down")

    with caplog.at_level(logging.WARNING, logger="ai.verification.evidence"):
        assert EvidenceVerifier(reviewer=broken)._run_independent_review("x") == "uncertain"
    assert "Independent review failed" in caplog.text
