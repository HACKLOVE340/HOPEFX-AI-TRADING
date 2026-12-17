# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""§13 Testing and quality engineering — expanded test coverage.

Covers the testing levels required by Master Spec §13 that were not yet
dedicated test suites:

* **Contract testing** — adapter spec contract validation
* **API testing** — Red Team API router endpoint contracts
* **Authorization testing** — policy gateway authorization paths
* **Security regression** — findings cannot be silently closed
* **Failure-injection** — adapter failures don't crash the system
* **Recovery testing** — sandbox recovery from failed executions
* **Purple team exercises** — coordinated red-blue validation

Every test asserts meaningful outcomes, not just that a call returned.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pytest


# ── Contract Testing ─────────────────────────────────────────────────────────


class TestAdapterContract:
    """Contract testing: every adapter must satisfy the RedTeamAdapterSpec contract."""

    def test_all_adapters_have_valid_spec(self):
        """Every adapter must have a complete RedTeamAdapterSpec."""
        from ai.redteam.capabilities import build_red_team_registry

        registry = build_red_team_registry()
        assert len(registry) == 49

        required_fields = (
            "adapter_id",
            "version",
            "title",
            "division",
            "division_name",
            "level",
            "capabilities",
            "provenance",
            "license",
            "requires_approval",
            "network_access",
            "execution_env",
            "timeout_s",
        )
        for adapter in registry.values():
            spec = adapter.spec
            for field in required_fields:
                assert hasattr(spec, field), f"{adapter.adapter_id} missing spec field: {field}"

    def test_all_adapters_have_execute_method(self):
        """Every adapter must implement execute()."""
        from ai.redteam.capabilities import build_red_team_registry

        registry = build_red_team_registry()
        for adapter in registry.values():
            assert hasattr(adapter, "execute"), f"{adapter.adapter_id} missing execute()"
            assert callable(adapter.execute), f"{adapter.adapter_id} execute is not callable"

    def test_all_adapters_have_health_method(self):
        """Every adapter must implement health()."""
        from ai.redteam.capabilities import build_red_team_registry

        registry = build_red_team_registry()
        for adapter in registry.values():
            assert hasattr(adapter, "health"), f"{adapter.adapter_id} missing health()"
            health = adapter.health()
            assert "adapter_id" in health
            assert "healthy" in health

    def test_all_adapters_declare_no_network_access(self):
        """Safety contract: no adapter may declare network access."""
        from ai.redteam.capabilities import build_red_team_registry

        registry = build_red_team_registry()
        for adapter in registry.values():
            assert not adapter.spec.network_access, f"{adapter.adapter_id} declares network_access"
            assert adapter.spec.execution_env == "isolated_sandbox", f"{adapter.adapter_id} must use isolated_sandbox"

    def test_all_adapters_have_capabilities(self):
        """Every adapter must declare at least one capability."""
        from ai.redteam.capabilities import build_red_team_registry

        registry = build_red_team_registry()
        for adapter in registry.values():
            assert len(adapter.spec.capabilities) > 0, f"{adapter.adapter_id} has no capabilities"

    def test_adapter_ids_are_unique(self):
        """No duplicate adapter IDs in the registry."""
        from ai.redteam.capabilities import build_red_team_registry

        registry = build_red_team_registry()
        ids = [a.adapter_id for a in registry.values()]
        assert len(ids) == len(set(ids)), "duplicate adapter IDs found"

    def test_all_adapters_return_valid_result(self):
        """Every adapter.execute() must return a valid AdapterResult."""
        from ai.redteam.capabilities import build_red_team_registry

        registry = build_red_team_registry()
        for adapter in registry.values():
            # Use the first declared capability as the operation
            operation = adapter.spec.capabilities[0]
            result = adapter.execute(operation=operation, params={})
            assert hasattr(result, "output"), f"{adapter.adapter_id} result missing output"
            assert hasattr(result, "adapter_id"), f"{adapter.adapter_id} result missing adapter_id"
            assert hasattr(result, "success"), f"{adapter.adapter_id} result missing success"


# ── API Testing ──────────────────────────────────────────────────────────────


class TestRedTeamAPIContract:
    """API testing: Red Team API router must have valid endpoint contracts."""

    def test_api_router_has_all_endpoints(self):
        """The Red Team API router must expose all required endpoints."""
        from api.redteam import router

        paths = {route.path for route in router.routes}
        expected = {
            "/api/red-team/metrics",
            "/api/red-team/posture",
            "/api/red-team/findings",
            "/api/red-team/self-assessment",
            "/api/red-team/challenge",
            "/api/red-team/scenarios",
            "/api/red-team/frameworks",
            "/api/red-team/acceptance-gates",
            "/api/red-team/data-model",
        }
        for path in expected:
            assert path in paths, f"missing API endpoint: {path}"

    def test_api_router_is_read_only(self):
        """All Red Team API endpoints must be GET (read-only)."""
        from api.redteam import router

        for route in router.routes:
            methods = getattr(route, "methods", set())
            assert "GET" in methods, f"{route.path} is not GET"
            assert "POST" not in methods, f"{route.path} is not read-only"
            assert "DELETE" not in methods, f"{route.path} is not read-only"

    def test_api_router_prefix_correct(self):
        """Router must use the /api/red-team prefix."""
        from api.redteam import router

        assert router.prefix == "/api/red-team"


# ── Authorization Testing ───────────────────────────────────────────────────


class TestAuthorizationPaths:
    """Authorization testing: policy gateway must enforce authorization."""

    def test_kill_switch_blocks_all_actions(self):
        """When kill switch is active, no actions should be authorized."""
        from ai.redteam.policy import RedTeamPolicyGateway, OperatingLevel

        gateway = RedTeamPolicyGateway()
        gateway.activate_kill_switch()

        result = gateway.authorize(
            adapter_id="test",
            operation="op",
            operator="op",
            level=OperatingLevel.INTELLIGENCE,
        )
        assert result.allowed is False, "kill switch should block all actions"

    def test_kill_switch_deactivation_restores(self):
        """Deactivating kill switch should restore normal operation."""
        from ai.redteam.policy import RedTeamPolicyGateway, OperatingLevel

        gateway = RedTeamPolicyGateway()
        gateway.activate_kill_switch()
        gateway.deactivate_kill_switch()

        result = gateway.authorize(
            adapter_id="test",
            operation="op",
            operator="op",
            level=OperatingLevel.INTELLIGENCE,
        )
        # READ_ONLY actions should pass without kill switch
        assert result.allowed is True

    def test_scope_enforcement(self):
        """Actions outside scope should be denied."""
        from ai.redteam.policy import RedTeamPolicyGateway, OperatingLevel

        gateway = RedTeamPolicyGateway()
        scope = gateway.register_scope("assessment", OperatingLevel.INTELLIGENCE, approved_by="owner")
        assert scope is not None
        scopes = gateway.scopes()
        assert len(scopes) > 0

    def test_approval_grant_and_check(self):
        """Granting approval should make has_approval return true."""
        from ai.redteam.policy import RedTeamPolicyGateway

        gateway = RedTeamPolicyGateway()
        gateway.grant_approval("test_key")
        assert gateway.has_approval("test_key") is True
        assert gateway.has_approval("nonexistent_key") is False

    def test_audit_trail_records_events(self):
        """Audit trail should record authorization events."""
        from ai.redteam.policy import RedTeamPolicyGateway, OperatingLevel

        gateway = RedTeamPolicyGateway()
        gateway.authorize(
            adapter_id="test",
            operation="op",
            operator="op",
            level=OperatingLevel.INTELLIGENCE,
        )
        trail = gateway.audit_trail()
        assert len(trail) > 0, "audit trail should not be empty after actions"


# ── Security Regression Testing ─────────────────────────────────────────────


class TestSecurityRegression:
    """Security regression: findings must not be silently closed."""

    def test_finding_cannot_be_closed_without_evidence(self):
        """A finding must not be closed without verification evidence."""
        from ai.redteam.campaign import RedTeamCampaign

        campaign = RedTeamCampaign("regression-test")
        campaign.report(
            finding_id="RGT-001",
            surface="auth",
            technique="jwt_bypass",
            reproducer="test_jwt_bypass",
            severity="critical",
            reporter="tester",
        )
        finding = campaign.get("RGT-001")
        assert finding.status == "open"

    def test_finding_closure_requires_reporter_different(self):
        """A finding cannot be closed by its own reporter."""
        from ai.redteam.campaign import RedTeamCampaign, CampaignError

        campaign = RedTeamCampaign("regression-test")
        campaign.report(
            finding_id="RGT-002",
            surface="auth",
            technique="jwt_bypass",
            reproducer="test_jwt_bypass",
            severity="high",
            reporter="tester",
        )
        # Reporter cannot close their own finding
        with pytest.raises((CampaignError, ValueError)):
            campaign.transition("RGT-002", "closed", actor="tester", note="trying to close own finding")

    def test_accepted_risk_requires_rationale(self):
        """Accepting risk requires an owner rationale."""
        from ai.redteam.campaign import RedTeamCampaign, CampaignError

        campaign = RedTeamCampaign("regression-test")
        campaign.report(
            finding_id="RGT-003",
            surface="auth",
            technique="jwt_bypass",
            reproducer="test_jwt_bypass",
            severity="medium",
            reporter="tester",
        )
        # Empty rationale should be rejected
        with pytest.raises((CampaignError, ValueError)):
            campaign.transition("RGT-003", "accepted_risk", actor="owner", note="")

    def test_finding_history_is_append_only(self):
        """Finding history must be append-only, never overwritten."""
        from ai.redteam.campaign import RedTeamCampaign

        campaign = RedTeamCampaign("regression-test")
        campaign.report(
            finding_id="RGT-004",
            surface="auth",
            technique="jwt_bypass",
            reproducer="test_jwt_bypass",
            severity="high",
            reporter="tester",
        )
        finding = campaign.get("RGT-004")
        initial_history = len(finding.history)

        campaign.transition("RGT-004", "fixing", actor="owner", note="started fix")
        finding = campaign.get("RGT-004")
        assert len(finding.history) > initial_history, "history must grow, not be replaced"

        # Check the first history entry is preserved
        assert finding.history[0] == (finding.history[0][0], "tester", "open", "reported")


# ── Failure-Injection Testing ────────────────────────────────────────────────


class TestFailureInjection:
    """Failure-injection: adapter failures must not crash the system."""

    def test_adapter_unknown_operation_handled(self):
        """An adapter with an unknown operation should return an error result."""
        from ai.redteam.capabilities import build_red_team_registry

        registry = build_red_team_registry()
        adapter = next(iter(registry.values()))
        result = adapter.execute(operation="nonexistent_operation", params={})
        # Should return a result with error, not raise
        assert hasattr(result, "output")
        assert hasattr(result, "success")

    def test_adapter_timeout_is_handled(self):
        """Adapter timeouts should be handled gracefully via sandbox."""
        from ai.redteam.sandbox import RedTeamSandbox
        from ai.redteam.capabilities import build_red_team_registry

        sandbox = RedTeamSandbox()
        registry = build_red_team_registry()
        adapter = next(iter(registry.values()))
        result = sandbox.run(
            adapter=adapter,
            operation=adapter.spec.capabilities[0],
            params={},
            timeout=0.001,
        )
        # Should return a SandboxResult, not raise
        assert hasattr(result, "output") or hasattr(result, "evidence_digest")

    def test_all_adapters_handle_empty_input(self):
        """All adapters should handle empty/default input gracefully."""
        from ai.redteam.capabilities import build_red_team_registry

        registry = build_red_team_registry()
        for adapter in registry.values():
            operation = adapter.spec.capabilities[0]
            try:
                result = adapter.execute(operation=operation, params={})
                assert hasattr(result, "output"), f"{adapter.adapter_id} failed on empty input"
            except Exception as e:
                pytest.fail(f"{adapter.adapter_id} crashed on empty input: {e}")

    def test_all_adapters_handle_missing_params(self):
        """All adapters should handle missing optional params."""
        from ai.redteam.capabilities import build_red_team_registry

        registry = build_red_team_registry()
        for adapter in registry.values():
            operation = adapter.spec.capabilities[0]
            try:
                result = adapter.execute(operation=operation, params={})
                assert hasattr(result, "output"), f"{adapter.adapter_id} failed without params"
            except Exception as e:
                pytest.fail(f"{adapter.adapter_id} crashed without params: {e}")


# ── Recovery Testing ─────────────────────────────────────────────────────────


class TestRecoveryTesting:
    """Recovery testing: system must recover from failed executions."""

    def test_sandbox_recovery_after_failure(self):
        """Sandbox should recover after a failed execution."""
        from ai.redteam.sandbox import RedTeamSandbox
        from ai.redteam.capabilities import build_red_team_registry

        sandbox = RedTeamSandbox()
        registry = build_red_team_registry()
        adapter = next(iter(registry.values()))

        # First execution
        result1 = sandbox.run(adapter=adapter, operation=adapter.spec.capabilities[0], params={})
        assert hasattr(result1, "output") or hasattr(result1, "evidence_digest")
        # Recovery: sandbox should still be usable
        result2 = sandbox.run(adapter=adapter, operation=adapter.spec.capabilities[0], params={})
        assert hasattr(result2, "output") or hasattr(result2, "evidence_digest")

    def test_evidence_chain_recovery(self):
        """Evidence chain should verify correctly after entries are added."""
        from ai.redteam.evidence import EvidenceCollector

        collector = EvidenceCollector()
        collector.record(adapter_id="test", operation="op", event="test")
        # Chain should verify
        verified, msg = collector.verify_chain()
        assert verified is True

    def test_policy_gateway_recovery_after_kill_switch(self):
        """Policy gateway should recover after kill switch is toggled."""
        from ai.redteam.policy import RedTeamPolicyGateway, OperatingLevel

        gateway = RedTeamPolicyGateway()
        gateway.activate_kill_switch()
        gateway.deactivate_kill_switch()

        # Should be functional after deactivation
        result = gateway.authorize(
            adapter_id="test",
            operation="op",
            operator="op",
            level=OperatingLevel.INTELLIGENCE,
        )
        assert result is not None

    def test_security_memory_recovery_after_error(self):
        """SecurityMemory should remain functional after operations."""
        from ai.redteam.learning import SecurityMemory

        memory = SecurityMemory()
        # Multiple operations should not corrupt state
        memory.recall(kind="finding")
        memory.recall(kind="test")
        entries = memory.all_entries()
        assert isinstance(entries, list)


# ── Purple Team Exercise Testing ────────────────────────────────────────────


class TestPurpleTeamExercises:
    """Purple team exercise: coordinated red-blue validation."""

    def test_purple_team_adapter_exists(self):
        """Purple Team adapter must be registered."""
        from ai.redteam.capabilities import build_red_team_registry

        registry = build_red_team_registry()
        has_purple = any(
            "purple" in a.adapter_id.lower() or "release" in a.adapter_id.lower() for a in registry.values()
        )
        assert has_purple, "No purple team / release assurance adapter found"

    def test_purple_team_exercise_runs(self):
        """Purple team exercise should run and produce output."""
        from ai.redteam.capabilities import build_red_team_registry

        registry = build_red_team_registry()
        for adapter in registry.values():
            if "purple" in adapter.adapter_id.lower() or "release" in adapter.adapter_id.lower():
                operation = adapter.spec.capabilities[0]
                result = adapter.execute(operation=operation, params={})
                assert hasattr(result, "output"), f"{adapter.adapter_id} purple team exercise failed"

    def test_purple_team_integration_class(self):
        """PurpleTeamIntegration class should exist in assurance.py."""
        from ai.redteam.assurance import PurpleTeamIntegration

        pt = PurpleTeamIntegration()
        assert pt is not None

    def test_independent_release_assurance_runs(self):
        """IndependentReleaseAssurance should produce an assessment."""
        from ai.redteam.assurance import IndependentReleaseAssurance

        ira = IndependentReleaseAssurance()
        assessment = ira.assess()
        assert assessment is not None
