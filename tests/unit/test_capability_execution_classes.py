# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""CA-14 failing-first: execution class is stronger than ordinary tool scope."""

from __future__ import annotations

import pytest

from ai.capabilities.broker import BrokerContext, BrokerRefused, CapabilityBroker, action_for
from ai.capabilities.contracts import InvokeRequest
from ai.capabilities.state import CapabilityState, CapabilityStatus
from ai.capabilities.status import CapabilityMetadata, ExecutionClass

from tests.unit.test_capability_adapter_broker import AllowPolicy, FakeAdapter, _schema


def _broker(execution_class: ExecutionClass, *, scopes=()):
    adapter = FakeAdapter()
    broker = CapabilityBroker(policy=AllowPolicy())
    broker.register(
        adapter,
        status=CapabilityStatus(
            adapter_id="reference.ahmia",
            state=CapabilityState.HEALTHY,
            reason_code="health_passed",
            reason="Ready.",
            installed_version="1.0.0",
        ),
        schemas={"lookup": _schema()},
        metadata=CapabilityMetadata(
            execution_class=execution_class,
            allowed_active_scopes=tuple(scopes),
        ),
    )
    return broker, adapter


def _context(*, confirmed=False, scope="", unattended=True):
    return BrokerContext(
        requester="operator-1",
        context_id="chat:user-1",
        allowed_actions=frozenset({action_for("reference.ahmia", "lookup")}),
        active_scope=scope,
        active_confirmation=confirmed,
        unattended=unattended,
    )


def test_read_only_class_keeps_existing_authorization_path():
    broker, adapter = _broker(ExecutionClass.READ_ONLY)
    result = broker.invoke(
        "reference.ahmia",
        InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
        context=_context(),
    )
    assert result.ok
    assert adapter.invoke_calls == 1


def test_active_check_requires_explicit_confirmation_before_health_or_invoke():
    broker, adapter = _broker(ExecutionClass.ACTIVE_CHECK, scopes=("lab:gold-sim",))
    with pytest.raises(BrokerRefused, match="active_confirmation_required"):
        broker.invoke(
            "reference.ahmia",
            InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
            context=_context(scope="lab:gold-sim"),
        )
    assert adapter.health_calls == adapter.invoke_calls == 0


def test_active_check_requires_exact_allowlisted_scope():
    broker, adapter = _broker(ExecutionClass.ACTIVE_CHECK, scopes=("lab:gold-sim",))
    with pytest.raises(BrokerRefused, match="active_scope_not_allowed"):
        broker.invoke(
            "reference.ahmia",
            InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
            context=_context(confirmed=True, scope="target:internet", unattended=False),
        )
    assert adapter.health_calls == adapter.invoke_calls == 0


def test_active_check_can_run_only_with_confirmation_and_allowlisted_scope():
    broker, adapter = _broker(ExecutionClass.ACTIVE_CHECK, scopes=("lab:gold-sim",))
    result = broker.invoke(
        "reference.ahmia",
        InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
        context=_context(confirmed=True, scope="lab:gold-sim", unattended=False),
    )
    assert result.ok
    assert adapter.invoke_calls == 1


def test_high_impact_class_is_unavailable_even_with_ordinary_tool_scope():
    broker, adapter = _broker(ExecutionClass.HIGH_IMPACT)
    with pytest.raises(BrokerRefused, match="high_impact_unavailable"):
        broker.invoke(
            "reference.ahmia",
            InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
            context=_context(confirmed=True, scope="lab:gold-sim", unattended=False),
        )
    assert adapter.health_calls == adapter.invoke_calls == 0


def test_active_check_is_unavailable_to_unattended_agent():
    broker, adapter = _broker(ExecutionClass.ACTIVE_CHECK, scopes=("lab:gold-sim",))
    with pytest.raises(BrokerRefused, match="interactive_confirmation_required"):
        broker.invoke(
            "reference.ahmia",
            InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
            context=_context(confirmed=True, scope="lab:gold-sim", unattended=True),
        )
    assert adapter.health_calls == adapter.invoke_calls == 0
