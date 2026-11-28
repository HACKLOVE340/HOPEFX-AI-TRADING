"""Inventory and failure-injection tests for consequential audit callers.

The inventory is intentionally executable: a newly added gateway caller must
choose an explicit low-impact or durable request contract, and the ToolBus must
not run a consequential handler while its durable audit sink is unavailable.
"""

from __future__ import annotations

import ast
from collections.abc import Generator
from pathlib import Path

import pytest

from ai.gateway import audit
from ai.tools.bus import ToolBus
from core.ai_tool_permissions import (
    ApprovalInvocationContext,
    ToolPermission,
    ToolPermissionRegistry,
    ToolRisk,
    parameters_hash,
)
from persistence.approval_store import DurableApprovalStore

ROOT = Path(__file__).parents[2]
PRODUCTION_ROOTS = (ROOT / "ai/gateway", ROOT / "api", ROOT / "ai/tools", ROOT / "execution")
EXPECTED_MODEL_CALLERS = {
    "api/brain.py": "low",
    "api/ai_core_actions.py": "low",
    "api/admin_jobs.py": "low",
    "api/safe_agent_platform.py": "low",
    # fb1c2747f: the unified provider gateway's text generation. No production
    # caller constructs UnifiedGateway yet; it returns text and acts on nothing.
    "ai/gateway/unified.py": "low",
}


@pytest.fixture(autouse=True)
def _clean_audit() -> Generator[None, None, None]:
    audit.reset_for_testing()
    yield
    audit.reset_for_testing()


def _python_files() -> list[Path]:
    return [path for root in PRODUCTION_ROOTS for path in root.rglob("*.py")]


def test_every_gateway_model_request_has_an_explicit_audit_classification() -> None:
    observed: dict[str, list[bool]] = {}
    for path in _python_files():
        relative = path.relative_to(ROOT).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=relative)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                continue
            if node.func.id != "ModelRequest":
                continue
            keyword = next((item for item in node.keywords if item.arg == "require_durable_audit"), None)
            assert keyword is not None, f"{relative}:{node.lineno} has no audit impact classification"
            assert isinstance(keyword.value, ast.Constant) and isinstance(keyword.value.value, bool)
            observed.setdefault(relative, []).append(keyword.value.value)

    assert {path: "high" if any(values) else "low" for path, values in observed.items()} == EXPECTED_MODEL_CALLERS


def test_gateway_has_no_legacy_direct_record_callers() -> None:
    offenders: list[str] = []
    for path in _python_files():
        relative = path.relative_to(ROOT).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=relative)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            if node.func.attr == "record_call":
                offenders.append(f"{relative}:{node.lineno}")
    assert not offenders, "legacy unclassified audit callers remain: " + ", ".join(offenders)


def test_consequential_tool_is_refused_before_handler_when_audit_sink_is_down(tmp_path) -> None:
    """A consequential dispatch cannot complete without an acknowledged audit row.

    Since the owner's 2026-11-04 decision (reads run free; every write asks) a
    `paper_trading` tool needs a bound approval before it reaches this point, so
    the test supplies one: otherwise it would refuse earlier and prove the
    approval rule rather than the audit rule — which is what it did when the tier
    rule landed, and why this case is written against the audit as its subject.
    """
    registry = ToolPermissionRegistry(
        [ToolPermission("paper_order", "v1", ToolRisk.PAPER_TRADING)],
        version="test-v1",
        approval_store=DurableApprovalStore(tmp_path / "approvals.sqlite3"),
    )
    calls: list[str] = []
    bus = ToolBus(registry)
    bus.register("paper_order", lambda: calls.append("ran"), allowed_actions={"paper_order"})
    approval = registry.issue_approval("paper_order", parameters={}, requester="paper-test", scope="account:paper")
    context = ApprovalInvocationContext(
        requester="paper-test", scope="account:paper", parameters_hash=parameters_hash({})
    )
    audit.set_durable_sink(lambda _entry: False)

    with pytest.raises(audit.AuditPersistenceUnavailable):
        bus.invoke(
            "paper_order",
            operator="paper-test",
            allowed_actions={"paper_order"},
            approved=approval,
            approval_context=context,
        )

    assert calls == [], "a consequential tool ran without durable audit acknowledgement"
    assert audit.sink_health()["state"] == "unhealthy"
    # The dispatch did not happen, so the ring must not record it as allowed.
    # The refusal itself stays visible, labelled with why it was refused.
    assert bus.audit()[-1]["allowed"] is False
    assert "audit_not_durable" in bus.audit()[-1]["reason_codes"]


def test_read_only_tool_keeps_explicit_low_impact_best_effort_on_sink_outage() -> None:
    registry = ToolPermissionRegistry([ToolPermission("read_positions", "v1", ToolRisk.READ_ONLY)], version="test-v1")
    bus = ToolBus(registry)
    bus.register("read_positions", lambda: {"positions": []}, allowed_actions={"read_positions"})
    audit.set_durable_sink(lambda _entry: False)

    result = bus.invoke("read_positions", operator="paper-test", allowed_actions={"read_positions"})

    assert result.allowed is True
    assert audit.records()[-1]["durability"] == "best_effort_unavailable"
