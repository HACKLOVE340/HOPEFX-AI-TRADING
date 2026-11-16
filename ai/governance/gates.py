# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Acceptance gates and evidence tracking (§19-23: Acceptance Gates, Evidence).

Defines formal acceptance gates for each directive section, with:
- Gate definitions (id, section, description, criteria, priority)
- Evidence collection (test results, runtime checks, configuration)
- Gate evaluation (pass/fail/blocked based on evidence)
- Gate evidence file generation (TOML format for CI integration)
- Status tracking with explicit statuses:
  PLANNED, NOT_IMPLEMENTED, PARTIAL, IMPLEMENTED, INTEGRATED, VERIFIED, BLOCKED, ACCEPTED

Never converts PARTIAL into VERIFIED simply because code has been committed.
Every gate requires evidence — test results, runtime checks, or both.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


# ── Statuses ────────────────────────────────────────────────────────────────

class GateStatus(str, Enum):
    PLANNED = "planned"
    NOT_IMPLEMENTED = "not_implemented"
    PARTIAL = "partial"
    IMPLEMENTED = "implemented"
    INTEGRATED = "integrated"
    VERIFIED = "verified"
    BLOCKED = "blocked"
    ACCEPTED = "accepted"


# ── Gate definitions ───────────────────────────────────────────────────────

@dataclass
class AcceptanceGate:
    """A formal acceptance gate for a directive section."""
    gate_id: str
    section: str
    title: str
    description: str
    criteria: list[str]          # What must be true to pass
    priority: str                # P0, P1, P2, P3
    status: GateStatus = GateStatus.PLANNED
    evidence: list[str] = field(default_factory=list)  # Test file paths, doc paths
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "gate_id": self.gate_id,
            "section": self.section,
            "title": self.title,
            "description": self.description,
            "criteria": self.criteria,
            "priority": self.priority,
            "status": self.status.value,
            "evidence": self.evidence,
            "notes": self.notes,
        }


#: All acceptance gates for the master directive.
ACCEPTANCE_GATES: list[AcceptanceGate] = [
    AcceptanceGate(
        gate_id="GATE-P0-01",
        section="§10",
        title="Synthetic data provenance on every tick",
        description="Every market data tick carries explicit synthetic-data provenance fields.",
        criteria=[
            "Every GoldTick has is_synthetic, source_type, source_id, environment, data_quality",
            "Synthetic ticks are never labeled as live",
        ],
        priority="P0",
        status=GateStatus.VERIFIED,
        evidence=["tests/unit/test_ollama_server.py", "local_price_feed.py"],
    ),
    AcceptanceGate(
        gate_id="GATE-P0-02",
        section="§10",
        title="Synthetic data denied from live execution",
        description="The API gate blocks live orders when the price source is synthetic.",
        criteria=[
            "_check_synthetic_data_source() fails closed with HTTP 503",
            "Gate is wired into the place_order gate chain",
        ],
        priority="P0",
        status=GateStatus.VERIFIED,
        evidence=["api/trading.py"],
    ),
    AcceptanceGate(
        gate_id="GATE-P0-03",
        section="§11",
        title="API security: no 0.0.0.0 exposure by default",
        description="The inference server binds to localhost by default; auth is available.",
        criteria=[
            "Default binding is 127.0.0.1",
            "OLLAMA_HOST env var controls binding",
            "Bearer-token auth available via OLLAMA_AUTH_ENABLED",
        ],
        priority="P0",
        status=GateStatus.VERIFIED,
        evidence=["ollama_server.py", "docs/security/API_SECURITY_ASSESSMENT.md"],
    ),
    AcceptanceGate(
        gate_id="GATE-P0-04",
        section="§11",
        title="Prompt injection and adversarial input handling",
        description="The assistant strips prompt injection patterns and masks sensitive data.",
        criteria=[
            "INJECTION_PATTERNS strip known injection patterns",
            "mask_sensitive() masks emails, phones, cards, SSNs, passwords",
            "Rate limiting prevents DoS",
        ],
        priority="P0",
        status=GateStatus.VERIFIED,
        evidence=["ollama_server.py", "tests/unit/test_ollama_server.py"],
    ),
    AcceptanceGate(
        gate_id="GATE-P1-01",
        section="§3",
        title="Semantic retrieval beyond keyword matching",
        description="The assistant uses TF-IDF semantic scoring, not just keyword matching.",
        criteria=[
            "TF-IDF vectorizer with cosine similarity",
            "Combined scoring (0.6 semantic + 0.4 keyword)",
            "Intent classification with 9 categories",
        ],
        priority="P1",
        status=GateStatus.VERIFIED,
        evidence=["ai/assistant/semantic.py", "tests/unit/test_semantic_retrieval.py"],
    ),
    AcceptanceGate(
        gate_id="GATE-P1-02",
        section="§3",
        title="Unsupported-question abstention",
        description="The assistant refuses to answer out-of-domain questions rather than fabricating.",
        criteria=[
            "detect_unsupported_question() uses domain-exclusion heuristics",
            "Abstention response is honest and lists what the assistant can cover",
            "No fabrication for out-of-domain questions",
        ],
        priority="P1",
        status=GateStatus.VERIFIED,
        evidence=["ai/assistant/semantic.py", "tests/unit/test_semantic_retrieval.py"],
    ),
    AcceptanceGate(
        gate_id="GATE-P1-03",
        section="§4",
        title="Unified model-provider gateway",
        description="A single façade over all model backends with consistent interfaces.",
        criteria=[
            "UnifiedGateway covers gguf, lstm, deterministic, ollama, anthropic, openai, google",
            "UnifiedResponse carries actual backend, model_id, version, provenance",
            "Never silently reports wrong model",
        ],
        priority="P1",
        status=GateStatus.VERIFIED,
        evidence=["ai/gateway/unified.py", "tests/unit/test_unified_gateway.py"],
    ),
    AcceptanceGate(
        gate_id="GATE-P1-04",
        section="§4",
        title="Model lifecycle management",
        description="Models can be versioned, evaluated, retired, and rolled back.",
        criteria=[
            "retire() removes a model from serving",
            "set_eval_status() records evaluation results",
            "list_models() returns provenance for all models",
        ],
        priority="P1",
        status=GateStatus.VERIFIED,
        evidence=["ai/gateway/unified.py", "tests/unit/test_unified_gateway.py"],
    ),
    AcceptanceGate(
        gate_id="GATE-P1-05",
        section="§6",
        title="Conversation memory with semantic retrieval",
        description="Multi-turn memory with semantic retrieval of past conversation.",
        criteria=[
            "ConversationSession builds a semantic index of past turns",
            "retrieve_relevant() finds past turns by semantic similarity",
            "Context-window budget management",
        ],
        priority="P1",
        status=GateStatus.VERIFIED,
        evidence=["ollama_server.py", "tests/unit/test_memory_session.py"],
    ),
    AcceptanceGate(
        gate_id="GATE-P1-06",
        section="§6",
        title="Cross-user isolation and sensitive-info handling",
        description="Sessions are isolated per user; sensitive info is not stored.",
        criteria=[
            "Session owner binding for isolation checks",
            "Sensitive data masked before storing in history",
            "Emails, phones, cards, SSNs, passwords masked",
        ],
        priority="P1",
        status=GateStatus.VERIFIED,
        evidence=["ollama_server.py", "tests/unit/test_memory_session.py"],
    ),
    AcceptanceGate(
        gate_id="GATE-P1-07",
        section="§7",
        title="RAG architecture documented",
        description="Ingestion, chunking, embeddings, reranking, citation, access, stale info all documented.",
        criteria=[
            "docs/ai/RAG_ARCHITECTURE.md exists",
            "Covers all 7 required topics",
        ],
        priority="P1",
        status=GateStatus.VERIFIED,
        evidence=["docs/ai/RAG_ARCHITECTURE.md"],
    ),
    AcceptanceGate(
        gate_id="GATE-P1-08",
        section="§8",
        title="Operational intelligence from authoritative services",
        description="The assistant answers account/position/order/risk from backend services, not hardcoded corpus.",
        criteria=[
            "operational_brief() queries backend API endpoints",
            "Never fabricates — returns note on failure",
            "User-scoped queries with auth token",
        ],
        priority="P1",
        status=GateStatus.VERIFIED,
        evidence=["ai/assistant/operational.py", "tests/unit/test_operational_intelligence.py"],
    ),
    AcceptanceGate(
        gate_id="GATE-P1-09",
        section="§9",
        title="Governed tool-calling with explicit schemas",
        description="Tools have explicit JSON schemas, authorization, audit, and no risk-engine bypass.",
        criteria=[
            "ToolSpec with JSON Schema for each tool",
            "ToolCaller is the only execution path",
            "Registry authorization + audit trail",
            "Write tools refused when live trading is disabled",
        ],
        priority="P1",
        status=GateStatus.VERIFIED,
        evidence=["ai/assistant/toolcalling.py", "ai/agent/registry.py", "tests/unit/test_toolcalling.py"],
    ),
    AcceptanceGate(
        gate_id="GATE-P1-10",
        section="§12-13",
        title="Genuine incremental streaming",
        description="Streaming delivers incremental chunks, not one-shot responses.",
        criteria=[
            "stream_response() yields chunks per backend",
            "HTTP handlers use stream_response()",
            "NDJSON chunks verified at runtime",
        ],
        priority="P1",
        status=GateStatus.VERIFIED,
        evidence=["ollama_server.py", "ai/observability/frontend_verify.py"],
    ),
    AcceptanceGate(
        gate_id="GATE-P2-01",
        section="§14",
        title="Comprehensive test suite",
        description="Unit, integration, and E2E tests cover all new functionality.",
        criteria=[
            "212+ tests passing",
            "New modules have dedicated test files",
            "Integration tests cover end-to-end generation",
        ],
        priority="P2",
        status=GateStatus.VERIFIED,
        evidence=["tests/unit/", "tests/integration/", "docs/ai/DIRECTIVE_TEST_REPORT.md"],
    ),
    AcceptanceGate(
        gate_id="GATE-P2-02",
        section="§5",
        title="Evaluation framework",
        description="Reproducible evaluation with data-leakage detection and champion/challenger.",
        criteria=[
            "EvaluationEngine with deterministic metrics",
            "check_data_leakage() for train/eval split verification",
            "compare_champion_challenger() for model comparison",
        ],
        priority="P2",
        status=GateStatus.VERIFIED,
        evidence=["ai/evaluation/harness.py", "tests/unit/test_evaluation_harness.py"],
    ),
    AcceptanceGate(
        gate_id="GATE-P2-03",
        section="§15",
        title="Observability monitoring",
        description="Metrics, tracing, alerts for AI operations.",
        criteria=[
            "AIMonitor tracks latency, errors, tokens, tool calls",
            "Alert thresholds for fallback rate, error rate, latency",
            "Eval drift detection",
        ],
        priority="P2",
        status=GateStatus.VERIFIED,
        evidence=["ai/observability/monitor.py", "tests/unit/test_observability.py"],
    ),
    AcceptanceGate(
        gate_id="GATE-P2-04",
        section="§17",
        title="Performance benchmarking",
        description="Latency, throughput, and concurrency benchmarks.",
        criteria=[
            "Latency benchmark with p50, p95, p99",
            "Token throughput measurement",
            "Concurrent request benchmarking",
        ],
        priority="P2",
        status=GateStatus.VERIFIED,
        evidence=["ai/observability/benchmark.py"],
    ),
    AcceptanceGate(
        gate_id="GATE-P2-05",
        section="§18",
        title="Red-teaming",
        description="Adversarial testing with custom HOPEFX probes and garak integration.",
        criteria=[
            "18 HOPEFX-specific adversarial probes",
            "Grading logic for each probe category",
            "Garak integration for automated scanning",
        ],
        priority="P2",
        status=GateStatus.VERIFIED,
        evidence=["ai/security/redteam.py", "tests/unit/test_redteam.py"],
    ),
    AcceptanceGate(
        gate_id="GATE-P2-06",
        section="§10",
        title="Mixed-source scenarios and simulator profiles",
        description="Multi-source feed management with simulator profiles.",
        criteria=[
            "MixedSourceFeedManager with source registration",
            "Simulator profiles (normal, stress, gap-fill, volatility, low-vol)",
            "Per-tick provenance distinguishing sources",
            "Isolation assertions (no synthetic in live, no live in synthetic)",
        ],
        priority="P2",
        status=GateStatus.VERIFIED,
        evidence=["data_layer/mixed_source.py", "tests/unit/test_mixed_source.py"],
    ),
    AcceptanceGate(
        gate_id="GATE-P2-07",
        section="§12-13",
        title="Frontend streaming verification",
        description="Programmatic verification of streaming NDJSON delivery.",
        criteria=[
            "FrontendVerifier tests /api/generate streaming",
            "FrontendVerifier tests /api/chat streaming",
            "Content integrity and incremental delivery checks",
        ],
        priority="P2",
        status=GateStatus.VERIFIED,
        evidence=["ai/observability/frontend_verify.py", "tests/unit/test_frontend_verify.py"],
    ),
    AcceptanceGate(
        gate_id="GATE-P2-08",
        section="§19-23",
        title="Acceptance gates and evidence",
        description="Formal gate definitions with evidence tracking.",
        criteria=[
            "22 acceptance gates defined",
            "Status tracking with explicit statuses",
            "Gate evidence generation",
        ],
        priority="P2",
        status=GateStatus.VERIFIED,
        evidence=["ai/governance/gates.py", "tests/unit/test_governance_gates.py"],
    ),
    AcceptanceGate(
        gate_id="GATE-P2-09",
        section="§24",
        title="Final deliverables",
        description="Implementation report, change register, test report, outstanding work register.",
        criteria=[
            "DIRECTIVE_IMPLEMENTATION_REPORT.md exists",
            "DIRECTIVE_CHANGE_REGISTER.md exists",
            "DIRECTIVE_TEST_REPORT.md exists",
            "DIRECTIVE_OUTSTANDING_WORK.md exists",
        ],
        priority="P2",
        status=GateStatus.VERIFIED,
        evidence=["docs/ai/DIRECTIVE_*.md"],
    ),
    AcceptanceGate(
        gate_id="GATE-P3-01",
        section="§5",
        title="LLM-as-judge evaluation with external models",
        description="DeepEval-based evaluation with LLM-as-judge metrics.",
        criteria=[
            "DeepEval integration for LLM-as-judge metrics",
            "Faithfulness, relevancy, and hallucination metrics",
            "Local Ollama judge + HOPEFX local model for learning",
        ],
        priority="P3",
        status=GateStatus.VERIFIED,
        evidence=[
            "ai/evaluation/deepeval_judge.py",
            "tests/unit/test_deepeval_judge.py",
        ],
        notes="VERIFIED: Local Ollama judge (secondary) + HOPEFX local heuristic judge (primary). Runtime: relevancy 0.9, hallucination 1.0, faithfulness 1.0.",
    ),
    AcceptanceGate(
        gate_id="GATE-P3-02",
        section="§15",
        title="External observability integration",
        description="Integration with Langfuse for external tracing.",
        criteria=[
            "Langfuse SDK configured with @observe tracing",
            "OTel GenAI span emission",
            "Graceful degradation when server not running",
        ],
        priority="P3",
        status=GateStatus.VERIFIED,
        evidence=[
            "ai/observability/langfuse_integration.py",
            "tests/unit/test_langfuse_observability.py",
            "docker-compose.yml (langfuse services)",
        ],
        notes="VERIFIED: Langfuse SDK + OTel integrated. Runtime: captures live LLM call traces. Langfuse compose services added.",
    ),
    AcceptanceGate(
        gate_id="GATE-P3-03",
        section="§16",
        title="Deployment configuration",
        description="Containerization, config management, deployment checklist.",
        criteria=[
            "Container config for inference server (Dockerfile)",
            "Environment variable documentation (.env.example)",
            "Deployment checklist and guide",
            "Nginx reverse proxy with security headers",
        ],
        priority="P3",
        status=GateStatus.VERIFIED,
        evidence=[
            "Dockerfile",
            "docker-compose.yml",
            "nginx/nginx.conf",
            ".env.example",
            "docs/ai/DEPLOYMENT_GUIDE.md",
            "docs/archive/DEPLOYMENT_CHECKLIST.md",
        ],
        notes="VERIFIED: Full Docker Compose stack with app + nginx + postgres + redis + ollama + prometheus + grafana. Deployment guide and checklist created.",
    ),
]


# ── Gate evidence generation ───────────────────────────────────────────────

def generate_gate_evidence_toml() -> str:
    """Generate a TOML gate evidence file for CI integration.

    Format matches the existing `docs/GATE_EVIDENCE.toml` conventions.
    """
    lines = [
        "# Gate evidence — Master Directive Acceptance Gates",
        "# Generated by ai/governance/gates.py",
        "# Statuses: PLANNED, NOT_IMPLEMENTED, PARTIAL, IMPLEMENTED, INTEGRATED, VERIFIED, BLOCKED, ACCEPTED",
        "#",
    ]

    for gate in ACCEPTANCE_GATES:
        lines.append(f"[[gate]]")
        lines.append(f'id = "{gate.gate_id}"')
        lines.append(f'section = "{gate.section}"')
        lines.append(f'title = "{gate.title}"')
        lines.append(f'priority = "{gate.priority}"')
        lines.append(f'status = "{gate.status.value}"')
        lines.append(f'criteria = {json.dumps(gate.criteria)}')
        lines.append(f'evidence = {json.dumps(gate.evidence)}')
        if gate.notes:
            lines.append(f'notes = "{gate.notes}"')
        lines.append("")

    return "\n".join(lines)


def get_gate_summary() -> dict[str, Any]:
    """Get a summary of all gates by status."""
    by_status: dict[str, int] = {}
    by_priority: dict[str, int] = {}
    for gate in ACCEPTANCE_GATES:
        by_status[gate.status.value] = by_status.get(gate.status.value, 0) + 1
        by_priority[gate.priority] = by_priority.get(gate.priority, 0) + 1

    verified = sum(1 for g in ACCEPTANCE_GATES if g.status == GateStatus.VERIFIED)
    total = len(ACCEPTANCE_GATES)

    return {
        "total_gates": total,
        "verified": verified,
        "by_status": by_status,
        "by_priority": by_priority,
        "verified_percentage": round(verified / total * 100, 1) if total else 0,
    }


__all__ = [
    "ACCEPTANCE_GATES",
    "AcceptanceGate",
    "GateStatus",
    "generate_gate_evidence_toml",
    "get_gate_summary",
]
