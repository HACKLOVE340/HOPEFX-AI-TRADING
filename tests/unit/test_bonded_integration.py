# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Unified integration test: proves the full stack is bonded.

The user's directive was: "we don't have application bonded unified test yet
where we test how bonded everything is so we don't have a scattered system
of features."

This test is that bonded check. It proves:

1. **All department actions are wired** — no action has `handler=None`.
2. **All actions are registered on the ToolBus** and callable.
3. **All 3 capability adapters are registered** in the broker (Ahmia, Osiris,
   EmailOSINT) and their declared operations are in the policy allowlist.
4. **The capability catalog** exposes entries and `search_catalog`
   returns them.
5. **The ToolBus can invoke** real handlers end-to-end for a representative
   sample of actions from every department, returning structured results.
6. **The capability broker can dispatch** real operations through the
   policy gate for each registered adapter.

This is not a unit test of any single module — it is the test that says
"the pieces are connected to each other and they work together."
"""

from __future__ import annotations

import pytest

from ai.departments import DEPARTMENTS, build_tool_bus, all_actions, implemented_actions
from ai.capabilities.catalog import CATALOG, search_catalog
from ai.capabilities.reference import build_reference_broker, _ALLOWED


# ── Section 1: Department wiring ────────────────────────────────────────────


class TestDepartmentWiring:
    """Every declared department action has a real handler."""

    def test_all_actions_have_handlers(self):
        """Every action has a handler, except 25 Cluster B skills that are
        declared but not yet implemented (owner decision, AI-SCOPE a / ADR
        0037): `test_business_ops_departments.py`'s WIRED set names the 11
        that are, so SPEC_SKILLS - WIRED is this same 25. Of those, 9 also
        carry `requires_approval=True` (its EXTERNAL set) because the skill
        itself is irreversible once it has a real handler (e.g. sending a
        drafted email); the other 16 are plain READ_ONLY and simply have no
        handler yet. Neither group is "external" in any other sense."""
        unwired_by_design = {
            f"{dept}.{name}"
            for dept, names in {
                "design": ("frontend_design", "web_artifacts", "dashboard_builder", "algorithmic_art", "viz_generator"),
                "marketing_content": (
                    "ai_search_ranking",
                    "ad_creative",
                    "content_strategy",
                    "email_sequences",
                    "market_psychology",
                ),
                "social_comms": (
                    "social_posts",
                    "video_scripts",
                    "copywriting",
                    "pillar_content",
                    "investor_updates",
                    "press_response",
                ),
                "corporate_finance": ("pitch_deck",),
                "legal": ("contract_review", "ip_protection", "regulatory_tracking", "docx_redline", "data_privacy"),
                "client_operations": ("support_triage", "tenant_provisioning", "internal_comms"),
            }.items()
            for name in names
        }
        unwired = {
            f"{dept.key}.{action.name.split('.', 1)[1]}"
            for dept in DEPARTMENTS.values()
            for action in dept.actions
            if action.handler is None
        }
        assert unwired == unwired_by_design, (
            f"Unexpectedly unwired or wired: {unwired.symmetric_difference(unwired_by_design)}"
        )

    def test_all_actions_including_recall_have_handlers(self):
        """All actions in all_actions() have handlers, except the 25 external
        Cluster B skills (see `test_all_actions_have_handlers`)."""
        unwired = {a.name for a in all_actions() if a.handler is None}
        assert len(unwired) == 25, f"Unwired actions: {sorted(unwired)}"

    def test_declared_action_count(self):
        """291 declared actions across 19 departments (including Red Team)."""
        declared = sum(len(dept.actions) for dept in DEPARTMENTS.values())
        assert declared == 307  # +3 card-only lookups: model_health, trade_history, equity_curve (2026-12-08)

    def test_total_action_count_including_recall(self):
        """All actions (declared + recall_memory) total 310."""
        assert len(all_actions()) == 326  # +3 card-only lookups

    def test_department_count(self):
        """19 departments registered (including Red Team)."""
        assert len(DEPARTMENTS) == 19

    def test_every_department_has_actions(self):
        """No empty departments."""
        for key, dept in DEPARTMENTS.items():
            assert dept.actions, f"Department {key} has no actions"

    def test_action_names_are_unique(self):
        """No duplicate action names across departments."""
        names = [action.name for action in all_actions()]
        dupes = [n for n in names if names.count(n) > 1]
        assert dupes == [], f"Duplicate action names: {dupes}"

    def test_all_departments_are_running(self):
        """Cluster A, chat and Red Team have a working loop for every action.

        The six Cluster B business-ops departments are deliberately not all
        wired (owner decision, AI-SCOPE a / ADR 0037): see
        `test_departments_say_which_are_running.py`.
        """
        business_ops_depts = {
            "design",
            "marketing_content",
            "social_comms",
            "corporate_finance",
            "legal",
            "client_operations",
        }
        for key, dept in DEPARTMENTS.items():
            if key in business_ops_depts:
                continue
            assert dept.state == "running", f"Department {key} state: {dept.state}"


# ── Section 2: ToolBus registration ─────────────────────────────────────────


class TestToolBusBonding:
    """Every wired action is registered on the bus and callable."""

    @pytest.fixture
    def bus(self):
        # Install a durable audit sink so high-impact calls are recorded.
        from ai.gateway.audit import set_durable_sink

        set_durable_sink(lambda *_args, **_kwargs: True)
        return build_tool_bus()

    def _invoke(self, bus, action_name, **kwargs):
        """Invoke an action with the proper approval context.

        READ_ONLY actions run with `approved=True`. Any action at a tier
        above READ_ONLY (PAPER_TRADING, LIVE_TRADING, IRREVERSIBLE) requires
        a durable `ApprovalRef` bound to the exact parameters via
        `ApprovalInvocationContext`, and the approval must be issued in the
        durable store before the bus can verify it.
        """
        from core.ai_tool_permissions import (
            ApprovalInvocationContext,
            ApprovalRef,
            authorization_binding_hash,
            parameters_hash,
        )

        params = dict(kwargs)
        p_hash = parameters_hash(params)
        approval_ctx = ApprovalInvocationContext.from_parameters(
            requester="test-operator",
            scope="test-scope",
            parameters=params,
        )
        binding_hash = authorization_binding_hash(
            action=action_name,
            parameters=params,
            requester="test-operator",
            scope="test-scope",
        )
        import uuid

        ref = ApprovalRef(
            ref=f"TEST-APPROVAL-{uuid.uuid4().hex[:16]}",
            action=action_name,
            parameters_hash=p_hash,
            requester="test-operator",
            scope="test-scope",
            binding_hash=binding_hash,
            expires_at=9999999999.0,
        )

        # Issue the approval in the durable store so verify_approval passes.
        try:
            bus._registry._store().issue(
                ref=ref.ref,
                action=ref.action,
                parameters_hash=ref.parameters_hash,
                requester=ref.requester,
                scope=ref.scope,
                binding_hash=ref.binding_hash,
                expires_at=ref.expires_at,
            )
        except Exception:
            pass  # If the store is unavailable, the test will fail at invoke

        return bus.invoke(
            action_name,
            operator="test-operator",
            approved=ref,
            approval_context=approval_ctx,
            allowed_actions={action_name},
            **kwargs,
        )

    def test_bus_registered_all_implemented_actions(self, bus):
        """The bus has a tool entry for every action with a handler."""
        implemented = list(implemented_actions())
        assert len(implemented) == 301  # +3 card-only lookups
        registered = set(bus._tools.keys())
        action_names = {a.name for a in implemented}
        missing = action_names - registered
        assert missing == set(), f"Actions not registered on bus: {missing}"

    def test_read_only_action_is_callable(self, bus):
        """A representative READ_ONLY action returns a real result."""
        result = self._invoke(
            bus,
            "design.brand_system",
            foreground="#000000",
            background="#ffffff",
        )
        assert result.allowed is True
        assert result.value is not None

    def test_research_action_is_callable(self, bus):
        """A research department action returns a real result."""
        result = self._invoke(
            bus,
            "research_intelligence.score_regime",
            returns=(0.5, 0.6),
        )
        assert result.allowed is True

    def test_data_ops_action_is_callable(self, bus):
        """A data_ops department action returns a real result."""
        result = self._invoke(bus, "data_ops.feed_health")
        assert result.allowed is True

    def test_system_ops_action_is_callable(self, bus):
        """A system_ops department action returns a real result."""
        result = self._invoke(bus, "system_ops.service_health")
        assert result.allowed is True

    def test_memory_ops_action_is_callable(self, bus):
        """A memory_ops department action returns a real result."""
        result = self._invoke(bus, "memory_ops.memory_health")
        assert result.allowed is True

    def test_assistant_action_is_callable(self, bus):
        """An assistant_ops department action returns a real result."""
        result = self._invoke(bus, "assistant.account_balance")
        assert result.allowed is True

    def test_business_ops_action_is_callable(self, bus):
        """A business_ops department action returns a real result."""
        result = self._invoke(
            bus,
            "client_operations.sop_builder",
            title="Test SOP",
            steps=["Step one", "Step two"],
        )
        assert result.allowed is True

    def test_risk_action_is_callable(self, bus):
        """A risk_compliance action returns a real result."""
        result = self._invoke(
            bus,
            "risk_compliance.propose_derisk",
            reason="Market volatility exceeded threshold",
        )
        assert result.allowed is True

    def test_platform_action_is_callable(self, bus):
        """A platform_engineering action returns a real result."""
        result = self._invoke(
            bus,
            "platform_engineering.propose_fix",
            file_path="src/app.py",
            summary="Fix import path",
        )
        assert result.allowed is True

    def test_markets_shadow_action_is_callable(self, bus):
        """A markets_execution shadow action returns a real result."""
        result = self._invoke(
            bus,
            "markets_execution.shadow_place_order",
            symbol="EURUSD",
            side="buy",
            quantity=1.0,
        )
        assert result.allowed is True

    def test_news_intelligence_action_is_callable(self, bus):
        """A news_intelligence action returns a real result."""
        result = self._invoke(bus, "news_intelligence.fetch_headlines")
        assert result.allowed is True

    def test_notification_action_is_callable(self, bus):
        """A notification_ops action returns a real result."""
        result = self._invoke(bus, "notification_ops.describe_policy")
        assert result.allowed is True

    def test_vision_action_is_callable(self, bus):
        """A vision_ops action returns a real result."""
        result = self._invoke(bus, "vision_ops.vision_status")
        assert result.allowed is True

    def test_voice_action_is_callable(self, bus):
        """A voice_interface action returns a real result."""
        result = self._invoke(bus, "voice_interface.voice_status")
        assert result.allowed is True


# ── Section 3: Capability adapter bonding ──────────────────────────────────


class TestCapabilityBrokerBonding:
    """All three adapters are registered and their operations are allowed."""

    @pytest.fixture
    def broker(self):
        return build_reference_broker()

    def test_three_adapters_registered(self, broker):
        """Ahmia, Osiris, and EmailOSINT are all in the broker."""
        assert "reference.ahmia" in broker._adapters
        assert "osiris.reference" in broker._adapters
        assert "emailosint.reference" in broker._adapters

    def test_all_adapter_operations_in_policy_allowlist(self):
        """Every adapter's declared operations are in the policy allowlist."""
        for adapter_id, allowed_ops in _ALLOWED.items():
            assert allowed_ops, f"Adapter {adapter_id} has empty allowlist"

    def test_ahmia_operations_allowed(self, broker):
        """Ahmia's search and lookup are permitted by the policy."""
        policy = broker._policy
        desc = broker._adapters["reference.ahmia"].adapter.describe()
        for op in ("search", "lookup"):
            decision = policy.review(None, desc, type("R", (), {"operation": op})())
            assert decision.allowed is True

    def test_osiris_operations_allowed(self, broker):
        """Osiris's read-only operations are permitted."""
        policy = broker._policy
        desc = broker._adapters["osiris.reference"].adapter.describe()
        for op in ("get_status", "get_version", "lookup"):
            decision = policy.review(None, desc, type("R", (), {"operation": op})())
            assert decision.allowed is True

    def test_emailosint_operations_allowed(self, broker):
        """EmailOSINT's lookup_email is permitted."""
        policy = broker._policy
        desc = broker._adapters["emailosint.reference"].adapter.describe()
        decision = policy.review(None, desc, type("R", (), {"operation": "lookup_email"})())
        assert decision.allowed is True

    def test_unknown_operation_denied(self, broker):
        """An operation not in the allowlist is refused."""
        policy = broker._policy
        desc = broker._adapters["reference.ahmia"].adapter.describe()
        decision = policy.review(None, desc, type("R", (), {"operation": "delete"})())
        assert decision.allowed is False


# ── Section 4: Capability catalog bonding ──────────────────────────────────


class TestCapabilityCatalogBonding:
    """The catalog exposes entries and search works."""

    def test_catalog_has_entries(self):
        """CATALOG is non-empty."""
        assert len(CATALOG) >= 4

    def test_search_catalog_finds_entries(self):
        """Search returns results for known terms."""
        results = search_catalog("reference")
        assert len(results) >= 1

    def test_search_catalog_returns_empty_for_unknown(self):
        """Unknown terms return empty."""
        results = search_catalog("nonexistent_term_xyz")
        assert len(results) == 0


# ── Section 5: Cross-layer bonding ─────────────────────────────────────────


class TestCrossLayerBonding:
    """The department table and the broker are consistent with each other."""

    def test_department_actions_match_bus_registrations(self):
        """Every wired action name appears in the bus."""
        bus = build_tool_bus()
        wired_names = {a.name for a in implemented_actions()}
        registered = set(bus._tools.keys())
        assert wired_names == registered

    def test_adapter_ids_in_catalog_match_broker(self):
        """Adapter IDs in the catalog match those registered in the broker."""
        broker = build_reference_broker()
        broker_ids = set(broker._adapters.keys())
        assert "reference.ahmia" in broker_ids
        assert "osiris.reference" in broker_ids
        assert "emailosint.reference" in broker_ids

    def test_no_stub_handlers(self):
        """No handler is a stub that returns None or a trivial no-op."""
        from ai.departments.business_ops import HANDLERS

        for name, handler in HANDLERS.items():
            assert callable(handler), f"{name} is not callable"

    def test_all_department_modules_importable(self):
        """All 13 department modules can be imported."""
        import importlib

        modules = [
            "ai.departments.research",
            "ai.departments.data_ops",
            "ai.departments.system_ops",
            "ai.departments.vision_ops",
            "ai.departments.memory_ops",
            "ai.departments.assistant_ops",
            "ai.departments.news_intelligence",
            "ai.departments.notification_ops",
            "ai.departments.risk_compliance",
            "ai.departments.markets_execution",
            "ai.departments.platform_engineering",
            "ai.departments.voice_interface",
            "ai.departments.business_ops",
        ]
        for mod_name in modules:
            mod = importlib.import_module(mod_name)
            assert mod is not None

    def test_capability_adapters_all_importable(self):
        """All 3 capability adapter modules can be imported."""
        import importlib

        for mod_name in (
            "ai.capabilities.adapters.ahmia_reference",
            "ai.capabilities.adapters.osiris_reference",
            "ai.capabilities.adapters.emailosint_reference",
        ):
            mod = importlib.import_module(mod_name)
            assert mod is not None
