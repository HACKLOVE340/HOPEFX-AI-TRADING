"""Tests for Phase 4 GenUI council/roster cards and framework bridge hardening."""

from __future__ import annotations

from pathlib import Path

import pytest

from ai.frameworks._core import ArtifactNotVerified
from ai.frameworks.governance import audit_framework_bridges
from ai.frameworks.transformers_bridge import LocalPipeline
from ai.frameworks.vllm_bridge import OfflineEngine
from ai.generative_ui.builders import build_agent_roster_card, build_council_card
from ai.generative_ui.schema import ComponentId, UIDescriptor
from ai.supply_chain.manifest import build_manifest


def test_build_council_card_and_agent_roster_card_validate_against_schema() -> None:
    synthesis = {
        "summary": "1 disagreement across 2 department readings.",
        "readings": [
            {"department": "risk_compliance", "stance": "concern", "summary": "drawdown nearing ceiling"},
            {"department": "research_intelligence", "stance": "clear", "summary": "regime stable"},
        ],
        "disagreements": ["risk_compliance vs research_intelligence"],
    }
    council_card = build_council_card(synthesis, read_at="2026-12-15T00:00:00+00:00")
    parsed_council = UIDescriptor.model_validate(council_card)
    assert parsed_council.component is ComponentId.STATUS_PANEL
    assert parsed_council.props["overall"] == "degraded"
    assert len(parsed_council.props["components"]) == 2

    roster_card = build_agent_roster_card(
        [
            {
                "agent_id": "hopefx.presence.orchestrator",
                "department": "presence_orchestration",
                "role": "orchestrator",
                "status": "approved",
                "tool_count": 12,
            }
        ],
        read_at="2026-12-15T00:00:00+00:00",
    )
    parsed_roster = UIDescriptor.model_validate(roster_card)
    assert parsed_roster.component is ComponentId.DATA_TABLE
    assert parsed_roster.props["total"] == 1
    assert parsed_roster.props["rows"][0]["agent_id"] == "hopefx.presence.orchestrator"


def test_transformers_and_vllm_bridges_enforce_signed_manifest_when_requested(tmp_path: Path) -> None:
    model_dir = tmp_path / "local-model"
    model_dir.mkdir()
    cfg = model_dir / "config.json"
    cfg.write_text('{"model_type": "tiny"}', encoding="utf-8")

    # Without require_manifest, existing local model_dir / model_path still constructs cleanly.
    pipe_plain = LocalPipeline("text-classification", model_dir)
    assert pipe_plain.model_dir == model_dir
    engine_plain = OfflineEngine(model_dir)
    assert engine_plain.model_path == model_dir

    # With require_manifest=True and no manifest, both refuse fail-closed.
    with pytest.raises(ArtifactNotVerified):
        LocalPipeline("text-classification", model_dir, require_manifest=True)
    with pytest.raises(ArtifactNotVerified):
        OfflineEngine(model_dir, require_manifest=True)

    # With a valid signed manifest, both accept; tampering causes refusal.
    key = b"s" * 48
    manifest = build_manifest(
        model_dir,
        ["config.json"],
        source="local:test",
        licence="MIT",
        created_by="test",
        key=key,
    )
    pipe_verified = LocalPipeline(
        "text-classification",
        model_dir,
        manifest=manifest,
        base_dir=model_dir,
        key=key,
        require_manifest=True,
    )
    assert pipe_verified.require_manifest is True
    engine_verified = OfflineEngine(
        model_dir,
        manifest=manifest,
        base_dir=model_dir,
        key=key,
        require_manifest=True,
    )
    assert engine_verified.require_manifest is True

    cfg.write_text('{"model_type": "tampered"}', encoding="utf-8")
    with pytest.raises(ArtifactNotVerified):
        LocalPipeline("text-classification", model_dir, manifest=manifest, base_dir=model_dir, key=key)
    with pytest.raises(ArtifactNotVerified):
        OfflineEngine(model_dir, manifest=manifest, base_dir=model_dir, key=key)


def test_audit_framework_bridges_verifies_all_ten_tool_bridges() -> None:
    report = audit_framework_bridges()
    assert report["ok"] is True
    assert report["bridge_count"] == 10
    assert report["violations"] == []
