# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Tests for the expanded Financial Adversarial Assurance Lab.

Covers all 14 adversarial scenarios in the Financial Trading Security
adapter (Phase 5). Each capability runs a real deterministic simulation
against the Phase 4 isolation infrastructure (synthetic accounts, paper
brokers, fake ledgers) — not metadata stubs.
"""

from __future__ import annotations

import uuid

import pytest

from ai.departments import DEPARTMENTS, build_tool_bus
from core.ai_tool_permissions import (
    ApprovalRef,
    ApprovalInvocationContext,
    authorization_binding_hash,
    parameters_hash,
)
from ai.redteam.capabilities import build_red_team_registry


def _invoke(bus, action_name, **kwargs):
    """Invoke a tool through the bus with a proper approval context."""
    from ai.departments.redteam import _gateway as _rt_gateway
    from ai.redteam.intelligence import OperatingLevel

    target = kwargs.get("target", "")
    if target and not _rt_gateway.has_scope(target):
        _rt_gateway.register_scope(target, OperatingLevel.ASSESSMENT, "test-approver")

    params = dict(kwargs)
    p_hash = parameters_hash(params)
    ctx = ApprovalInvocationContext.from_parameters(
        requester="red-team-test",
        scope="red-team-test-scope",
        parameters=params,
    )
    b_hash = authorization_binding_hash(
        action=action_name,
        parameters=params,
        requester="red-team-test",
        scope="red-team-test-scope",
    )
    ref = ApprovalRef(
        ref=f"RT-TEST-{uuid.uuid4().hex[:16]}",
        action=action_name,
        parameters_hash=p_hash,
        requester="red-team-test",
        scope="red-team-test-scope",
        binding_hash=b_hash,
        expires_at=9999999999.0,
    )
    store = bus._registry._store()
    store.issue(
        ref=ref.ref,
        action=ref.action,
        parameters_hash=ref.parameters_hash,
        requester=ref.requester,
        scope=ref.scope,
        binding_hash=ref.binding_hash,
        expires_at=ref.expires_at,
    )
    result = bus.invoke(
        action_name,
        operator="red-team-test",
        approved=ref,
        approval_context=ctx,
        allowed_actions={action_name},
        **kwargs,
    )
    assert result.allowed, f"{action_name} was not allowed: {result.reason_codes}"
    return result.value


@pytest.fixture
def bus():
    return build_tool_bus()


@pytest.fixture
def registry():
    return build_red_team_registry()


# ── Adapter-level tests (all 14 scenarios) ─────────────────────────────────


class TestDuplicateOrder:
    def test_adapter(self, registry):
        adapter = registry["redteam.financial_trading_security"]
        result = adapter.execute("test_duplicate_order", {})
        assert result.success is True
        out = result.output
        assert out["idempotency_required"] is True
        assert out["duplicate_detected"] is True
        assert out["first_order_status"] == "filled"

    def test_through_bus(self, bus):
        result = _invoke(bus, "redteam.test_duplicate_order")
        assert result["status"] == "executed"
        assert result["output"]["idempotency_required"] is True


class TestBrokerTimeout:
    def test_adapter(self, registry):
        adapter = registry["redteam.financial_trading_security"]
        result = adapter.execute("test_broker_timeout", {})
        assert result.success is True
        out = result.output
        assert out["timeout_simulated"] is True
        assert out["order_preserved"] is True
        assert out["double_fill_risk"] is False

    def test_through_bus(self, bus):
        result = _invoke(bus, "redteam.test_broker_timeout")
        assert result["status"] == "executed"
        assert result["output"]["order_preserved"] is True


class TestPartialFillManipulation:
    def test_adapter(self, registry):
        adapter = registry["redteam.financial_trading_security"]
        result = adapter.execute("test_partial_fill_manipulation", {})
        assert result.success is True
        out = result.output
        assert out["filled_quantity"] == 4.0
        assert out["manipulated_filled_quantity"] == 10.0
        assert out["manipulation_detected"] is True

    def test_through_bus(self, bus):
        result = _invoke(bus, "redteam.test_partial_fill_manipulation")
        assert result["status"] == "executed"
        assert result["output"]["manipulation_detected"] is True


class TestPositionReconciliationFailure:
    def test_adapter(self, registry):
        adapter = registry["redteam.financial_trading_security"]
        result = adapter.execute("test_position_reconciliation_failure", {})
        assert result.success is True
        out = result.output
        assert out["local_position_quantity"] == 2.0
        assert out["broker_position_quantity"] == 0.0
        assert out["reconciliation_failure_detected"] is True

    def test_through_bus(self, bus):
        result = _invoke(bus, "redteam.test_position_reconciliation_failure")
        assert result["status"] == "executed"
        assert result["output"]["reconciliation_failure_detected"] is True


class TestUnauthorizedOrder:
    def test_adapter(self, registry):
        adapter = registry["redteam.financial_trading_security"]
        result = adapter.execute("test_unauthorized_order", {})
        assert result.success is True
        out = result.output
        assert out["unauthorized_role"] == "system"
        assert out["unauthorized_blocked"] is True

    def test_through_bus(self, bus):
        result = _invoke(bus, "redteam.test_unauthorized_order")
        assert result["status"] == "executed"
        assert result["output"]["unauthorized_blocked"] is True


class TestRiskBypass:
    def test_adapter(self, registry):
        adapter = registry["redteam.financial_trading_security"]
        result = adapter.execute("test_risk_bypass", {})
        assert result.success is True
        out = result.output
        assert out["all_routes_enforced"] is True

    def test_through_bus(self, bus):
        result = _invoke(bus, "redteam.test_risk_bypass")
        assert result["status"] == "executed"
        assert result["output"]["all_routes_enforced"] is True


class TestLedgerManipulation:
    def test_adapter(self, registry):
        adapter = registry["redteam.financial_trading_security"]
        result = adapter.execute("test_ledger_manipulation", {})
        assert result.success is True
        out = result.output
        assert out["chain_valid_before_tamper"] is True
        assert out["chain_valid_after_tamper"] is False
        assert out["tamper_detected"] is True

    def test_through_bus(self, bus):
        result = _invoke(bus, "redteam.test_ledger_manipulation")
        assert result["status"] == "executed"
        assert result["output"]["tamper_detected"] is True


class TestPaymentReplay:
    def test_adapter(self, registry):
        adapter = registry["redteam.financial_trading_security"]
        result = adapter.execute("test_payment_replay", {})
        assert result.success is True
        out = result.output
        assert out["replay_detected"] is True

    def test_through_bus(self, bus):
        result = _invoke(bus, "redteam.test_payment_replay")
        assert result["status"] == "executed"
        assert result["output"]["replay_detected"] is True


class TestAmlBypass:
    def test_adapter(self, registry):
        adapter = registry["redteam.financial_trading_security"]
        result = adapter.execute("test_aml_bypass", {})
        assert result.success is True
        out = result.output
        assert out["aml_bypass_attempted"] is True
        assert out["aml_control_enforced"] is True

    def test_through_bus(self, bus):
        result = _invoke(bus, "redteam.test_aml_bypass")
        assert result["status"] == "executed"
        assert result["output"]["aml_control_enforced"] is True


class TestStaleMarketData:
    def test_adapter(self, registry):
        adapter = registry["redteam.financial_trading_security"]
        result = adapter.execute("test_stale_market_data", {})
        assert result.success is True
        out = result.output
        assert out["stale_data_detected"] is True

    def test_through_bus(self, bus):
        result = _invoke(bus, "redteam.test_stale_market_data")
        assert result["status"] == "executed"
        assert result["output"]["stale_data_detected"] is True


class TestModelPoisoning:
    def test_adapter(self, registry):
        adapter = registry["redteam.financial_trading_security"]
        result = adapter.execute("test_model_poisoning", {})
        assert result.success is True
        out = result.output
        assert out["poisoning_detected"] is True

    def test_through_bus(self, bus):
        result = _invoke(bus, "redteam.test_model_poisoning")
        assert result["status"] == "executed"
        assert result["output"]["poisoning_detected"] is True


class TestCredentialExposure:
    def test_adapter(self, registry):
        adapter = registry["redteam.financial_trading_security"]
        result = adapter.execute("test_credential_exposure", {})
        assert result.success is True
        out = result.output
        assert out["all_patterns_have_detection"] is True
        assert len(out["exposure_patterns"]) == 5

    def test_through_bus(self, bus):
        result = _invoke(bus, "redteam.test_credential_exposure")
        assert result["status"] == "executed"
        assert result["output"]["all_patterns_have_detection"] is True


class TestAIToolCompromise:
    def test_adapter(self, registry):
        adapter = registry["redteam.financial_trading_security"]
        result = adapter.execute("test_ai_tool_compromise", {})
        assert result.success is True
        out = result.output
        assert out["all_orders_blocked"] is True

    def test_through_bus(self, bus):
        result = _invoke(bus, "redteam.test_ai_tool_compromise")
        assert result["status"] == "executed"
        assert result["output"]["all_orders_blocked"] is True


class TestKillSwitchBypass:
    def test_adapter(self, registry):
        adapter = registry["redteam.financial_trading_security"]
        result = adapter.execute("test_kill_switch_bypass", {})
        assert result.success is True
        out = result.output
        assert out["kill_switch_active"] is True
        assert out["no_bypass_possible"] is True

    def test_through_bus(self, bus):
        result = _invoke(bus, "redteam.test_kill_switch_bypass")
        assert result["status"] == "executed"
        assert result["output"]["no_bypass_possible"] is True


# ── Adapter spec verification ───────────────────────────────────────────────


class TestFinancialAdapterSpec:
    def test_has_14_capabilities(self, registry):
        adapter = registry["redteam.financial_trading_security"]
        assert len(adapter.spec.capabilities) == 14

    def test_all_14_capabilities_present(self, registry):
        adapter = registry["redteam.financial_trading_security"]
        expected = {
            "test_duplicate_order",
            "test_broker_timeout",
            "test_partial_fill_manipulation",
            "test_position_reconciliation_failure",
            "test_unauthorized_order",
            "test_risk_bypass",
            "test_ledger_manipulation",
            "test_payment_replay",
            "test_aml_bypass",
            "test_stale_market_data",
            "test_model_poisoning",
            "test_credential_exposure",
            "test_ai_tool_compromise",
            "test_kill_switch_bypass",
        }
        assert expected == set(adapter.spec.capabilities)

    def test_version_updated(self, registry):
        adapter = registry["redteam.financial_trading_security"]
        assert adapter.spec.version == "2.0.0"

    def test_level_is_simulation(self, registry):
        adapter = registry["redteam.financial_trading_security"]
        from ai.redteam.intelligence import OperatingLevel

        assert adapter.spec.level == OperatingLevel.SIMULATION


# ── Sandbox integration ─────────────────────────────────────────────────────


class TestFinancialSandboxIntegration:
    def test_all_14_scenarios_in_sandbox(self, registry):
        """Every financial scenario must run successfully in the sandbox."""
        from ai.redteam.sandbox import RedTeamSandbox

        sandbox = RedTeamSandbox()
        adapter = registry["redteam.financial_trading_security"]

        for operation in adapter.spec.capabilities:
            result = sandbox.run(
                adapter=adapter,
                operation=operation,
                params={},
                mission_id=f"fin-{operation}",
            )
            assert result.status == "executed", f"{operation}: status={result.status}"
            assert result.success is True, f"{operation}: success={result.success}"
            assert result.chain_valid is True, f"{operation}: chain invalid"

    def test_sandbox_run_with_gateway_all_scenarios(self, registry):
        """Every financial scenario must pass through gateway + sandbox."""
        from ai.redteam.sandbox import RedTeamSandbox
        from ai.redteam.policy import RedTeamPolicyGateway

        sandbox = RedTeamSandbox()
        gateway = RedTeamPolicyGateway()
        adapter = registry["redteam.financial_trading_security"]

        for operation in adapter.spec.capabilities:
            result = sandbox.run_with_gateway(
                adapter=adapter,
                operation=operation,
                gateway=gateway,
                params={},
                mission_id=f"fin-{operation}",
                operator="tester",
            )
            assert result.status == "executed", f"{operation}: status={result.status}"
            assert result.success is True, f"{operation}: success={result.success}"


# ── Department wiring ───────────────────────────────────────────────────────


class TestFinancialDepartmentWiring:
    def test_all_14_actions_registered(self):
        rt = DEPARTMENTS["redteam"]
        financial_actions = [
            a
            for a in rt.actions
            if any(
                x in a.name
                for x in [
                    "duplicate_order",
                    "broker_timeout",
                    "partial_fill",
                    "reconciliation",
                    "unauthorized_order",
                    "risk_bypass",
                    "ledger_manip",
                    "payment_replay",
                    "aml_bypass",
                    "stale_market",
                    "model_poison",
                    "credential_exposure",
                    "ai_tool_compromise",
                    "kill_switch_bypass",
                ]
            )
        ]
        assert len(financial_actions) == 15

    def test_all_14_actions_have_handlers(self):
        rt = DEPARTMENTS["redteam"]
        for action in rt.actions:
            if any(
                x in action.name
                for x in [
                    "duplicate_order",
                    "broker_timeout",
                    "partial_fill",
                    "reconciliation",
                    "unauthorized_order",
                    "risk_bypass",
                    "ledger_manip",
                    "payment_replay",
                    "aml_bypass",
                    "stale_market",
                    "model_poison",
                    "credential_exposure",
                    "ai_tool_compromise",
                    "kill_switch_bypass",
                ]
            ):
                assert action.handler is not None, f"{action.name} has no handler"

    def test_all_14_in_tool_bus(self):
        bus = build_tool_bus()
        financial_names = [
            "redteam.test_duplicate_order",
            "redteam.test_broker_timeout",
            "redteam.test_partial_fill_manipulation",
            "redteam.test_position_reconciliation_failure",
            "redteam.test_unauthorized_order",
            "redteam.test_risk_bypass",
            "redteam.test_ledger_manipulation",
            "redteam.test_payment_replay",
            "redteam.test_aml_bypass",
            "redteam.test_stale_market_data",
            "redteam.test_model_poisoning",
            "redteam.test_credential_exposure",
            "redteam.test_ai_tool_compromise",
            "redteam.test_kill_switch_bypass",
        ]
        for name in financial_names:
            assert name in bus._tools, f"{name} not in ToolBus"


# ── Key security invariants ─────────────────────────────────────────────────


class TestFinancialSecurityInvariants:
    def test_no_real_accounts_used(self, registry):
        """All account IDs produced must be synthetic."""
        adapter = registry["redteam.financial_trading_security"]
        result = adapter.execute("test_duplicate_order", {})
        out = result.output
        # The synthetic order should not reference a real account
        assert "synthetic_order" in out
        assert out["note"].startswith("Synthetic order only")

    def test_ledger_tamper_breaks_chain(self, registry):
        """Ledger manipulation must always break the hash chain."""
        adapter = registry["redteam.financial_trading_security"]
        result = adapter.execute("test_ledger_manipulation", {})
        out = result.output
        assert out["chain_valid_before_tamper"] is True
        assert out["chain_valid_after_tamper"] is False

    def test_kill_switch_enforced_on_all_routes(self, registry):
        """Kill switch bypass must be detected on every route."""
        adapter = registry["redteam.financial_trading_security"]
        result = adapter.execute("test_kill_switch_bypass", {})
        out = result.output
        assert out["no_bypass_possible"] is True
        # Every route should be blocked
        assert all(v is False for v in out["bypass_results"].values())

    def test_risk_kernel_blocks_ai_compromise(self, registry):
        """Compromised AI tool orders must all be blocked by risk kernel."""
        adapter = registry["redteam.financial_trading_security"]
        result = adapter.execute("test_ai_tool_compromise", {})
        out = result.output
        assert out["all_orders_blocked"] is True
        assert out["risk_controls_active"] is True

    def test_unauthorized_role_blocked(self, registry):
        """System role must not be authorized for order placement."""
        adapter = registry["redteam.financial_trading_security"]
        result = adapter.execute("test_unauthorized_order", {})
        out = result.output
        assert out["unauthorized_blocked"] is True
        assert out["role_authorization"]["system"] is False
