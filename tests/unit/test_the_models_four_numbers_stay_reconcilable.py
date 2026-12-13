# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The four model numbers must stay distinguishable, or the docs lie again.

The registry records 0.5734 accuracy, the clean measurement is 0.534, the ledger
Sharpe is 0.6841, and Gate M reports 3.03. Every one of those has been described
elsewhere as "the model's" performance. They are different objects on different
windows with different cost assumptions, and three of them gate nothing.

`docs/audit/MODEL_METRICS_RECONCILIATION.md` explains each. These tests keep that
document honest against the data: if a figure moves, the document must be
updated, and if a claim about provenance stops being true the reconciliation is
worthless again.

Deliberately NOT tested: the exact values as constants. Pinning 0.5734 would mean
re-recording a measurement fails the suite, which pressures the number rather
than the claim. What is pinned is the RELATIONSHIP between them.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "audit" / "MODEL_METRICS_RECONCILIATION.md"
REGISTRY = ROOT / "ml" / "saved_models" / "registry.json"
LEDGER = ROOT / "ml" / "saved_models" / "trade_evidence.json"


@pytest.fixture(scope="module")
def entry() -> dict:
    return json.loads(REGISTRY.read_text())["versions"]["xgb_horizon5_v3"]


@pytest.fixture(scope="module")
def ledger() -> dict:
    return json.loads(LEDGER.read_text())


@pytest.fixture(scope="module")
def doc() -> str:
    return DOC.read_text()


def test_the_reconciliation_document_exists_and_names_all_four(doc):
    assert DOC.exists()
    for figure in ("0.5734", "0.534", "0.6841", "3.03"):
        assert figure in doc, f"the reconciliation no longer mentions {figure}"


def test_the_recorded_accuracy_is_disowned_by_its_own_caveat(entry, doc):
    """0.5734 must never be presented as skill, by the registry or the doc."""
    caveat = entry.get("metrics_caveat") or ""
    assert "leakage" in caveat.lower()
    assert "0.534" in caveat, "the caveat must carry the clean figure too"
    assert "base rate" in caveat.lower()

    # And the doc must say the same thing about the same number.
    assert "disowned" in doc.lower() or "not a measurement of skill" in doc.lower()


def test_the_clean_accuracy_is_compared_against_the_right_baseline(doc):
    """0.534 vs 0.5578. A comparison against 0.5 or 0.68 would be wrong."""
    assert "0.5578" in doc
    # The baseline must appear in the same section as the clean figure.
    idx = doc.index("0.534")
    window = doc[max(0, idx - 600) : idx + 600]
    assert "0.5578" in window or "base rate" in window.lower()


def test_the_clean_accuracy_is_below_the_baseline(entry):
    """The document's central claim, checked against the caveat's own numbers."""
    caveat = entry["metrics_caveat"]
    clean = float(re.search(r"scores (0\.\d+) against always-up", caveat).group(1))
    baseline = float(re.search(r"always-up (0\.\d+)", caveat).group(1))
    assert clean < baseline, (
        f"the registry now says the model beats the base rate ({clean} vs {baseline}); "
        "the reconciliation document is out of date"
    )


def test_the_ledger_sharpe_fails_the_gate(ledger):
    """If this ever passes, the doc's conclusion changes and must be revised."""
    sharpe = ledger["summary"]["sharpe"]
    assert sharpe < 1.0, "the ledger now clears the Sharpe gate — update the reconciliation"
    assert ledger["summary"]["sharpe_se"] > 0, "SE must be reported, not omitted"


def test_the_ledger_charges_a_cost(ledger):
    """0.6841 is only meaningful because 2.5 bps was actually deducted."""
    assert ledger["summary"]["cost_bps_per_trade"] > 0
    assert all(row["cost_return"] > 0 for s in ledger["symbols"] for row in s["trades"])


def test_the_ledger_is_a_reconstruction_not_realised_evidence(ledger, doc):
    from ml.verify_model import REALIZED_EVIDENCE_KINDS

    assert ledger["evidence_kind"] not in REALIZED_EVIDENCE_KINDS
    assert "reconstruction" in doc.lower()


def test_gate_m_does_not_load_the_served_artifact():
    """The claim that makes 3.03 incomparable. If it starts loading the model,
    the two Sharpes become comparable and the document's key section is wrong."""
    source = (ROOT / "ml" / "ab_baseline.py").read_text()
    assert "XGBClassifier" in source, "gate M no longer trains its own model"
    for loader in ("load_model(", "joblib.load", "pickle.load"):
        assert loader not in source, (
            f"gate M now loads an artifact via {loader}; its numbers may be "
            "comparable to the ledger's and the reconciliation must be rewritten"
        )


def test_gate_m_charges_the_same_cost_the_ledger_does():
    """OD-05. This guard previously asserted the OPPOSITE — that Gate M charged
    nothing — which was true and is now false, so it had to be inverted rather
    than deleted. A deleted guard would let the cost silently go back to zero,
    and the two Sharpes would drift out of comparability again."""
    source = (ROOT / "ml" / "ab_baseline.py").read_text()
    assert "cost_bps" in source
    assert "DEFAULT_COST_BPS = 2.5" in source

    # Proposed ADR 0075 (2026-12-12): Gate M now charges the cost the paper
    # broker MEASURED (4.1 bps), and an override may only raise it. The guard
    # still refuses a costless default; it now also refuses one below the
    # measurement, which is the stricter form of the same rule.
    gate = (ROOT / "scripts" / "ci" / "gate_m_ml_edge.py").read_text()
    assert '_resolve_cost_bps(os.getenv("AB_COST_BPS", ""), _measured_cost_bps())' in gate, (
        "Gate M must charge the measured cost by default; 0 would restore the costless "
        "numbers the reconciliation document no longer claims"
    )
    import sys

    sys.path.insert(0, str(ROOT / "scripts" / "ci"))
    import gate_m_ml_edge as gate_m

    measured = gate_m._measured_cost_bps()
    assert measured is not None and measured >= 2.5, measured
    assert gate_m._resolve_cost_bps("0", measured)[0] is None, "a zero-cost override was accepted"


def test_the_two_gates_charge_the_ledger_the_same_cost():
    """If these drift apart, 'comparable' stops being true."""
    ledger = json.loads(LEDGER.read_text())["summary"]["cost_bps_per_trade"]
    ab = float(
        re.search(r"DEFAULT_COST_BPS = ([0-9.]+)", (ROOT / "ml" / "ab_baseline.py").read_text()).group(1)
    )
    assert ledger == ab, (
        f"Gate D charges {ledger} bps and Gate M charges {ab} bps; the "
        "reconciliation's comparability claim is no longer true"
    )


def test_gate_m_no_longer_claims_superiority_it_does_not_show():
    """It passes on a -1.2pp accuracy LOSS. The message must not say 'beats'."""
    source = (ROOT / "scripts" / "ci" / "gate_m_ml_edge.py").read_text()
    # Find the pass-branch print.
    idx = source.index("Gate M PASSED")
    message = source[idx : idx + 900]
    assert "REGRESSION GUARD" in message
    assert "beats the rule baseline" not in message, (
        "the pass message again asserts directional superiority that a -1.2pp "
        "accuracy loss with costless returns does not demonstrate"
    )


def test_the_doc_states_the_promotion_requirements_including_evidence_kind(doc):
    """All four conditions, because missing one makes promotion look nearer."""
    for required in ("Base rate", "Sharpe", "Evidence kind", "Freshness"):
        assert required in doc, f"the promotion table no longer lists {required}"


def test_no_source_file_still_quotes_68_percent_as_a_quality_claim():
    """The stale claim that started this. Permitted only in corrective prose."""
    offenders = []
    for path in list((ROOT / "core").rglob("*.py")) + list((ROOT / "config").rglob("*.py")):
        for number, line in enumerate(path.read_text().splitlines(), 1):
            # Word-boundary, not substring: `1234568%` is a different number and
            # matching it would make this guard cry wolf until someone deleted it.
            if not re.search(r"(?<![0-9.])68(?:\.0)?%", line):
                continue
            lowered = line.lower()
            if any(
                marker in lowered
                for marker in ("used to", "must not be quoted", "disowns", "no longer", "not the 68")
            ):
                continue
            offenders.append(f"{path.relative_to(ROOT)}:{number}: {line.strip()}")
    assert not offenders, "a module still asserts 68% as a quality figure:\n" + "\n".join(offenders)
