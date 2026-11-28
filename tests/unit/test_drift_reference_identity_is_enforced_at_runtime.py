# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A drift reference must be bound to the artifact it describes, at RUNTIME.

The identity fields — `model_sha256`, `feature_count`, `symbol` — were checked
only by a test. `DriftDetectorService._load_reference` read `oos_probabilities`
and adopted whatever it found. So a sidecar copied from another model, or left
behind by a previous artifact under the same name, would be accepted by the
service that acts on it, and every drift verdict afterwards would be measured
against the wrong distribution with a plausible number attached.

These tests drive `_reference_identity_problem` directly, in both directions:
a correct reference must be accepted (or the check is refused into uselessness
and someone deletes it), and each individual identity field must be able to
refuse it (or the check is decorative).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
SAVED = ROOT / "ml" / "saved_models"
SERVED = "xgb_horizon5_v3"
REFERENCE = SAVED / "xgb_horizon5_v3_meta.json"


def _service():
    from ml.drift_detector import DriftDetectorService

    svc = DriftDetectorService()
    svc._saved_model_dir = SAVED
    return svc


@pytest.fixture(scope="module")
def reference() -> dict:
    assert REFERENCE.exists(), (
        f"{REFERENCE.name} is missing — the served model's drift reference must be "
        "committed or the detector has nothing to measure against"
    )
    return json.loads(REFERENCE.read_text())


def test_the_committed_reference_is_accepted_for_its_own_model(reference):
    """The reference that ships must bind to the model that ships."""
    assert _service()._reference_identity_problem(SERVED, reference) is None


def test_it_declares_the_served_artifacts_digest(reference):
    import hashlib

    from ml.model_registry import get_registry

    entry = get_registry().entry_for_model(SERVED)
    artifact = ROOT / entry["file"]
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    assert reference["model_sha256"] == digest


@pytest.mark.parametrize(
    "field,value,fragment",
    [
        ("model_sha256", "9" * 64, "different artifact"),
        ("feature_count", 195, "features"),
        ("symbol", "BTC_USD", "different instrument"),
        ("symbol", "XAG_USD", "different instrument"),
    ],
)
def test_each_identity_field_can_refuse_a_reference(reference, field, value, fragment):
    tampered = dict(reference)
    tampered[field] = value
    problem = _service()._reference_identity_problem(SERVED, tampered)
    assert problem is not None, f"a wrong {field} was accepted"
    assert fragment in problem


def test_two_disagreeing_digest_fields_are_refused(reference):
    """A sidecar spelling the digest twice must agree with itself.

    The first version read `model_sha256 or artifact_sha256`, so a file could
    carry a correct digest in one field and a wrong one in the other and the
    check silently used whichever it read first — tampering with the second
    field was accepted. Two different digests do not identify one artifact.
    """
    svc = _service()
    contradictory = dict(reference)
    contradictory["artifact_sha256"] = "9" * 64
    problem = svc._reference_identity_problem(SERVED, contradictory)
    assert problem is not None
    assert "disagree" in problem

    # Both fields agreeing is fine, and `artifact_sha256` alone is enough.
    agreeing = dict(reference)
    agreeing["artifact_sha256"] = agreeing["model_sha256"]
    assert svc._reference_identity_problem(SERVED, agreeing) is None

    only_artifact = {"artifact_sha256": reference["model_sha256"],
                     "feature_count": reference["feature_count"]}
    assert svc._reference_identity_problem(SERVED, only_artifact) is None


def test_a_reference_with_no_declared_identity_is_refused():
    """Absence of identity is not permission — it is an unbindable reference."""
    problem = _service()._reference_identity_problem(SERVED, {})
    assert problem is not None
    assert "cannot be bound" in problem


def test_an_unregistered_model_cannot_have_its_reference_bound():
    """A model with no registry entry has no artifact digest to bind against."""
    problem = _service()._reference_identity_problem("not_a_registered_model", {"model_sha256": "a" * 64})
    assert problem is not None
    assert "could not be determined" in problem


def test_symbol_spellings_of_one_instrument_are_not_refused(reference):
    """`GC=F` (Yahoo), `GCF` and `XAU_USD` (venue pair) are the same instrument.

    The served entry declares the Yahoo ticker; the reference measured on the
    venue pair declares `XAU_USD`. Comparing them as raw strings refused a
    correct reference for being spelled the other way, which is a false alarm
    that sends an operator to regenerate something already right.
    """
    svc = _service()
    for spelling in ("XAU_USD", "XAUUSD", "GC=F", "GCF"):
        candidate = dict(reference)
        candidate["symbol"] = spelling
        assert svc._reference_identity_problem(SERVED, candidate) is None, spelling


def test_a_different_instrument_is_never_merged_with_gold(reference):
    """The equivalence table must not become a fuzzy match.

    `XAG` (silver) sits one character from a gold prefix; if the rule were
    substring-based a silver reference would pass a gold tracker.
    """
    svc = _service()
    for spelling in ("XAG_USD", "XAGUSD", "SI_F", "EUR_USD"):
        candidate = dict(reference)
        candidate["symbol"] = spelling
        assert svc._reference_identity_problem(SERVED, candidate) is not None, spelling


def test_a_model_outside_the_registry_binds_through_its_own_sidecar():
    """The LSTM and per-symbol models are not registry entries but ARE bindable.

    Their trainers write `model_file` + `model_sha256` beside the artifact, and
    the digest is checked against THOSE bytes — which is what makes the
    declaration more than a claim. Getting this wrong in either direction is a
    real failure: too strict and every reference for these models is refused
    (drift silently unmeasured), too loose and the digest is decoration.

    Found by running the real loader rather than calling the check directly: the
    LSTM trainer records a bare filename (`lstm_signal.pt`) while the
    multi-symbol trainer records a repository-relative path, and resolving both
    against the repo root refused the first.
    """
    import json

    svc = _service()
    cases = [
        ("lstm_signal", SAVED / "lstm_signal_meta.json"),
        ("BTC_USD_xgb", SAVED / "BTC_USD" / "xgb_meta.json"),
    ]
    for model, path in cases:
        if not path.exists():
            pytest.skip(f"{path.name} not present")
        meta = json.loads(path.read_text())
        problem = svc._reference_identity_problem(model, meta, path)
        assert problem is None, f"{model}: a correct reference was refused — {problem}"

        # And the same reference with tampered bytes must still be refused.
        tampered = dict(meta)
        tampered["model_sha256"] = "9" * 64
        assert svc._reference_identity_problem(model, tampered, path) is not None


def test_the_reference_loads_through_the_real_service_path():
    """The binding is only useful if the service actually reaches it.

    Calling `_reference_identity_problem` directly proves the rule; this drives
    `_load_reference`, which is the code the detector runs, and asserts a
    reference ends up attached.
    """
    import ml.drift_detector as dd

    svc = dd.DriftDetectorService(saved_model_dir=SAVED)
    tracker = dd.ModelDriftTracker("xgb_horizon5_v3")
    svc._load_reference("xgb_horizon5_v3", tracker)

    assert tracker._reference is not None, (
        "the served model's committed drift reference did not load; drift would "
        "be reported as unmeasured in a fresh deployment"
    )
    assert len(tracker._reference) > 100
