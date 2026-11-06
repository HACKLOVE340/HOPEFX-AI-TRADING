from __future__ import annotations

from pathlib import Path

from scripts.ai_acceptance_evidence import collect


REPO = Path(__file__).resolve().parents[2]


def test_static_acceptance_inventory_resolves_all_canonical_contracts():
    payload = collect(REPO)
    assert payload["summary"]["total"] == 15
    assert payload["summary"]["fail"] == 0
    assert payload["summary"]["unknown"] == 15
    assert payload["live_claim"] is False
    assert all(item["verification"] == "static" for item in payload["evidence"])


def test_acceptance_evidence_never_invents_http_or_freshness_values():
    payload = collect(REPO)
    for item in payload["evidence"]:
        assert item["http_status"] is None
        assert item["latency_ms"] is None
        assert item["freshness_seconds"] is None
        assert item["failure_reason"] is None
