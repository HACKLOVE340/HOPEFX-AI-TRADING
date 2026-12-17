"""The model card must not present the quarantined model as evidence of edge.

`GET /api/ml/model-card` read `oos_accuracy` 0.5734 from the registry, defaulted
`oos_significant` to True, and listed "OOS accuracy (59.9%) is the reliable
performance estimate" as a limitation, while `registry.json` itself says the
served model is quarantined, promoted is None and its accuracy "must not be
quoted as evidence of edge". These tests pin the stdlib helper the route uses.
"""

from __future__ import annotations

import json
from pathlib import Path

from ml.model_card_evidence import edge_evidence, known_limitations

REGISTRY = Path(__file__).resolve().parents[2] / "ml" / "saved_models" / "registry.json"


def _registry() -> dict:
    return json.loads(REGISTRY.read_text())


def test_committed_registry_reports_no_edge() -> None:
    ev = edge_evidence(_registry())
    assert ev["evidence_of_edge"] is False
    assert ev["promoted"] is None
    assert "not evidence of edge" in (ev["label"] or "")
    assert ev["caveat"]


def test_missing_serving_block_is_not_evidence_either() -> None:
    ev = edge_evidence({})
    assert ev["evidence_of_edge"] is False
    assert ev["promoted"] is None


def test_a_promoted_version_alone_does_not_claim_edge() -> None:
    # Only an explicit promotion by the gate is reported; the helper never
    # turns a promotion into an edge claim, because Gate M decides that.
    ev = edge_evidence({"serving": {"promoted": "v9", "reason": "passed"}})
    assert ev["promoted"] == "v9"
    assert ev["evidence_of_edge"] is False


def test_limitations_drop_the_stale_accuracy_claims() -> None:
    text = " ".join(known_limitations(_registry()))
    assert "59.9%" not in text
    assert "reliable performance estimate" not in text
    assert "not evidence of edge" in text or "quarantined" in text


def test_route_uses_the_helper_and_no_default_significance() -> None:
    src = (Path(__file__).resolve().parents[2] / "api" / "ml.py").read_text()
    assert "edge_evidence(" in src
    assert "known_limitations(" in src
    assert '"oos_significant", True' not in src
    assert "is the reliable performance estimate" not in src
