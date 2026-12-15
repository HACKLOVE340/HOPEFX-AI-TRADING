"""Tests for Phase 4 durable multi-agent workflows and licence-gated corpus GraphRAG."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from ai.agent import credentials as agent_creds
from ai.agent.credentials import CredentialAuthority
from ai.agent.registry import AgentRegistry, reset_agent_registry
from ai.agent.specs import ensure_default_agents
from ai.assistant.corpus_sources import FACTS_SOURCE_ID, content_sha256
from ai.assistant.knowledge import Section
from ai.graph.corpus_graph import build_corpus_graphrag, graphrag_enabled, query_corpus_graph, status
from ai.jobs.agent_workflows import (
    AgentWorkflowStep,
    build_agent_workflow,
    platform_audit_workflow_spec,
    run_durable_agent_workflow,
)
from ai.jobs.durable import FAILED, SUCCEEDED, DurableTaskRunner, DurableTaskStore
from ai.knowledge.lifecycle import AssetState
from ai.knowledge.registry import Asset, KnowledgeRegistry
from ai.knowledge.sources import LicenceReview, Source, SourceType, TrustStatus
from ai.tools.bus import ToolResult


class _RecordingBus:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def invoke(self, name: str, **_kwargs: Any) -> ToolResult:
        self.calls.append(name)
        return ToolResult(name, True, {"ok": True, "tool": name})


@pytest.fixture(autouse=True)
def _isolated_state(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(agent_creds, "_CONFIG_STORE_AVAILABLE", False)
    reset_agent_registry(None)
    yield
    reset_agent_registry(None)


def test_platform_audit_durable_workflow_executes_dag_and_skips_completed_steps_on_resume(tmp_path: Path) -> None:
    reg = AgentRegistry()
    ensure_default_agents(reg)
    authority = CredentialAuthority(reg, key=b"w" * 48, clock=lambda: 10_000.0)
    bus = _RecordingBus()

    spec = platform_audit_workflow_spec(
        owner="super-1",
        bus=bus,
        registry=reg,
        credential_authority=authority,
    )
    db_path = tmp_path / "durable_wf.sqlite"
    store = DurableTaskStore(str(db_path))
    runner = DurableTaskRunner(store, sleep=lambda _s: None)

    outcome = run_durable_agent_workflow(spec, runner=runner, task_id="wf-audit-1")
    assert outcome.state == SUCCEEDED
    assert set(outcome.outputs) == {"data_ops", "risk_auditor", "platform_ops", "verifier"}
    assert outcome.outputs["verifier"]["upstream_steps"] == ["data_ops", "platform_ops", "risk_auditor"]
    assert outcome.outputs["data_ops"]["credential_id"] is not None
    assert len(bus.calls) == 4

    # Re-running the same task_id on a fresh runner must not re-execute completed steps.
    runner2 = DurableTaskRunner(DurableTaskStore(str(db_path)), sleep=lambda _s: None)
    resumed = runner2.run("wf-audit-1", spec)
    assert resumed.state == SUCCEEDED
    assert len(bus.calls) == 4


def test_durable_agent_workflow_fails_permanently_on_suspended_agent(tmp_path: Path) -> None:
    reg = AgentRegistry()
    ensure_default_agents(reg)
    reg.suspend("hopefx.agent.risk_auditor", "sec-1", "suspended for review")
    authority = CredentialAuthority(reg, key=b"k" * 48, clock=lambda: 20_000.0)
    bus = _RecordingBus()

    spec = platform_audit_workflow_spec(
        owner="super-1",
        bus=bus,
        registry=reg,
        credential_authority=authority,
    )
    outcome = run_durable_agent_workflow(spec, store_path=tmp_path / "fail_wf.sqlite", task_id="wf-fail-1")
    assert outcome.state == FAILED
    assert "risk_auditor" in outcome.reason
    assert "data_ops" in outcome.outputs
    assert "verifier" not in outcome.outputs


def test_durable_workflow_custom_step_governance_stop_without_authority() -> None:
    reg = AgentRegistry()
    ensure_default_agents(reg)
    reg.suspend("hopefx.agent.data_ops", "sec-1", "maintenance")
    bus = _RecordingBus()

    spec = build_agent_workflow(
        "single_step_suspended",
        (
            AgentWorkflowStep(
                name="data_check",
                agent_id="hopefx.agent.data_ops",
                department="data_ops",
                goal="check feeds",
                actions=("data_ops.feed_health",),
            ),
        ),
        owner="super-1",
        bus=bus,
        registry=reg,
    )
    outcome = run_durable_agent_workflow(spec)
    assert outcome.state == FAILED
    assert "agent_not_approved" in outcome.reason
    assert bus.calls == []


def test_corpus_graphrag_respects_feature_flag_and_licence_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CHAT_GRAPHRAG_ENABLED", raising=False)
    assert graphrag_enabled() is False
    snap = status()
    assert snap["enabled"] is False
    assert snap["licence_gated"] is True

    disabled_resp = query_corpus_graph("drawdown risk limits")
    assert disabled_resp["enabled"] is False
    assert disabled_resp["results"] == []

    now = datetime.now(UTC)
    sec = Section(
        source="platform_facts",
        heading="Risk Drawdown Guardrails",
        body="Daily drawdown limits and kill switch controls protect every trading account.",
    )
    pool = [("fact", sec)]
    sha = content_sha256([sec])

    kreg = KnowledgeRegistry()
    src = Source(
        id=FACTS_SOURCE_ID,
        source_type=SourceType.DOCUMENTATION,
        provider="hopefx",
        canonical_url="https://hopefx.local/platform_facts.md",
        owner="platform:assistant",
        trust_status=TrustStatus.TRUSTED,
        licence="AGPL-3.0",
        licence_review_status=LicenceReview.APPROVED,
        retrieval_allowed=True,
        training_allowed=False,
    )
    asset = Asset(
        id="asset-facts-1",
        source=src,
        sha256=sha,
        event_time=None,
        published_time=now,
        ingested_time=now,
        state=AssetState.APPROVED,
    )
    kreg.add_source(src)
    kreg.add_asset(asset)

    class _MiniGate:
        registry = kreg

        def filter(self, items: list[tuple[str, Section]]) -> list[tuple[str, Section]]:
            return list(items)

    index, stats = build_corpus_graphrag(gate=_MiniGate(), pool=pool)
    assert stats["documents_indexed"] == 1
    assert stats["documents_refused"] == 0
    assert stats["communities"] >= 1
    assert len(index.retrieve("drawdown kill switch")) == 1

    monkeypatch.setenv("CHAT_GRAPHRAG_ENABLED", "true")
    assert graphrag_enabled() is True
    enabled_resp = query_corpus_graph("drawdown kill switch", gate=_MiniGate(), pool=pool)
    assert enabled_resp["enabled"] is True
    assert len(enabled_resp["results"]) == 1
    assert "UNTRUSTED DATA" in enabled_resp["results"][0]["fenced"]
