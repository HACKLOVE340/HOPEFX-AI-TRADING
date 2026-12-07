# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""F-201: the authorised retrain was measured, and it was NOT promoted.

F-201 asked whether the horizon-5 candidate could be promoted. The owner
authorised a retrain on 2026-10-16, one was run against the clean bundled history,
and the answer was no. A "no" that lives only in a chat message is worth nothing —
six weeks later nobody can tell it apart from a promotion that was never attempted,
or from a candidate that nobody got round to measuring.

So the measurement is committed as a machine-readable record and these tests
re-derive it:

* ``test_the_recorded_verdict_is_what_the_gate_says`` recomputes the promotion
  verdict from the record's own recorded inputs using the *real* gate. A doctored
  record — "passed: true" over numbers that do not pass — fails here, which is the
  only property that makes the record evidence rather than testimony.
* ``test_the_candidate_does_not_beat_its_own_base_rate`` pins the substantive
  finding: predicted-up rate 1.0 with balanced accuracy 0.5 is a constant
  predictor, and its AUC interval straddles 0.5 from below.
* ``test_no_candidate_artifact_was_promoted`` pins the consequence: the candidate's
  digest appears in no registry entry, and the authoritative one is still the
  quarantined incumbent with its bytes unchanged.

None of these tests needs ``/tmp/a0-out``. They read the committed record, so they
run in CI and on a fresh clone where the rehearsal directory never existed.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
EVIDENCE = REPO / "ml" / "saved_models" / "F201_RETRAIN_EVIDENCE_2026-10-16.json"
REGISTRY = REPO / "ml" / "saved_models" / "registry.json"
INCUMBENT_ARTIFACT = REPO / "ml" / "saved_models" / "advanced_oos.pkl"

#: The digest of the incumbent at the time of the retrain. Pinned so that
#: "the bytes did not move" is checkable rather than assumed: replacing the
#: artifact while leaving the registry entry alone is exactly how a quarantined
#: model starts being served.
INCUMBENT_SHA256 = "dc7454d8b0cae44e34d2d6b2f2882021e24a01062500cf30792447b546c87ed4"  # pragma: allowlist secret — a published artifact digest, not a credential


@pytest.fixture(scope="module")
def record() -> dict:
    if not EVIDENCE.is_file():
        pytest.fail(
            f"{EVIDENCE.relative_to(REPO)} is missing. F-201's retrain verdict is only evidence while it is "
            "on disk and reproducible; regenerate it with scripts/record_f201_retrain.py."
        )
    return json.loads(EVIDENCE.read_text(encoding="utf-8"))


def test_the_record_is_generated_not_hand_written(record: dict) -> None:
    """The record names its generator, and cites no run directory that is missing."""
    assert record["finding"] == "F-201"
    assert record["generated_by"] == "scripts/record_f201_retrain.py"
    assert (REPO / record["generated_by"]).is_file(), "the named generator does not exist"
    assert record["command"], "a retrain record with no command is not a retrain record"
    assert record["candidate"]["sha256"] and len(record["candidate"]["sha256"]) == 64


def test_the_recorded_verdict_is_what_the_gate_says(record: dict) -> None:
    """Recompute the verdict from the record's own inputs with the real gate.

    This is the test that makes the record worth committing. It does not compare a
    stored boolean against an expected boolean — it runs
    ``ml.oos_skill.skill_over_base_rate_check``, the function the registry's own
    ``_base_rate_skill_check`` delegates to, over the values the record stores, and
    requires the result to match what the record claims.
    """
    from ml.oos_skill import REQUIRED_KEYS, skill_over_base_rate_check

    gate = record["promotion_gate"]
    assert tuple(gate["input_keys"]) == tuple(REQUIRED_KEYS), (
        "the record was measured against a different set of keys than the gate requires; "
        "the gate changed and this record needs regenerating"
    )

    passed, reason = skill_over_base_rate_check(gate["input_values"])
    assert passed is gate["passed"], (
        f"the record claims passed={gate['passed']} but the gate says {passed} for the same inputs. "
        "The record is not evidence of what it describes."
    )
    assert reason == gate["reason"], "the stored reason is not the reason the gate gives"


def test_the_candidate_does_not_beat_its_own_base_rate(record: dict) -> None:
    """The substantive finding, stated as the numbers rather than as a conclusion."""
    m = record["measurement"]

    assert m["oos_accuracy"] == m["oos_majority_baseline_accuracy"], (
        "the candidate's accuracy no longer equals its base rate — the record describes a different run"
    )
    assert m["oos_balanced_accuracy"] == 0.5, "balanced accuracy 0.5 is what a constant predictor scores"
    assert m["oos_predicted_up_rate"] == 1.0, "the candidate's predicted-up rate is what makes it a constant predictor"
    assert m["oos_prior_shift_flagged"] is True

    assert m["oos_auc_ci_low"] < 0.5 < m["oos_auc_ci_high"], (
        "the AUC 95% interval now excludes 0.5; that is a different result and F-201 must be re-opened rather "
        "than left described by a stale record"
    )
    assert m["oos_auc"] < 0.5, "the point AUC is below 0.5, so ranking skill is not merely unproven but absent"

    assert record["promotion_gate"]["passed"] is False

    # The gate has two independent conditions and this candidate fails both. Pinning
    # that they are two — not one refusal restated — means a future reader can see
    # which rule would have to change for a different answer, and can see that
    # neither did.
    gate_inputs = record["promotion_gate"]["input_values"]
    accuracy_condition = gate_inputs["oos_accuracy"] > gate_inputs["oos_majority_baseline_accuracy"]
    auc_condition = gate_inputs["oos_auc_ci_low"] > 0.5
    assert accuracy_condition is False, "the accuracy condition now passes; F-201 needs re-opening"
    assert auc_condition is False, "the AUC-bound condition now passes; F-201 needs re-opening"


def test_no_candidate_artifact_was_promoted(record: dict) -> None:
    """Nothing in the registry serves the candidate, and the incumbent is untouched."""
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    candidate = record["candidate"]["sha256"]

    digests = {name: entry.get("sha256") for name, entry in registry["versions"].items()}
    assert candidate not in digests.values(), (
        f"the candidate artifact ({candidate[:12]}…) appears in the registry, so it was promoted despite the "
        "gate refusing it"
    )

    authoritative = registry["authoritative_version"]
    entry = registry["versions"][authoritative]
    assert entry["state"] == "quarantined", f"{authoritative} is {entry['state']!r}; F-201 closed with it quarantined"
    assert entry["sha256"] == INCUMBENT_SHA256, (
        f"{authoritative}'s recorded digest changed; the promoted artifact must not move without a gate pass"
    )
    assert entry["data_end"] and entry["evaluation_status"] == "measured_but_contaminated"


def test_the_incumbent_artifact_bytes_are_unchanged() -> None:
    """Digest the committed artifact itself, so a silent swap cannot pass the check above."""
    if not INCUMBENT_ARTIFACT.is_file():
        pytest.skip("the incumbent artifact is not present in this checkout")
    measured = hashlib.sha256(INCUMBENT_ARTIFACT.read_bytes()).hexdigest()
    assert measured == INCUMBENT_SHA256, (
        "ml/saved_models/advanced_oos.pkl does not match the digest the registry records for it. Either the "
        "artifact was replaced without a promotion, or the registry was edited to match new bytes."
    )


def test_the_record_says_why_the_incumbent_stays_quarantined(record: dict) -> None:
    """A refusal with no consequence recorded is a refusal someone will re-litigate."""
    incumbent = record["incumbent_unchanged"]
    assert incumbent["state"] == "quarantined"
    assert (
        incumbent["authoritative_version"] == json.loads(REGISTRY.read_text(encoding="utf-8"))["authoritative_version"]
    )
    assert "no skill" in incumbent["why_it_stays"].lower()
    assert record["promotion_gate"]["consequence"]
