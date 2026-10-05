# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""CA-07 failing-first contract: read-only capability status explains refusal."""

from __future__ import annotations

from ai.capabilities.broker import CapabilityBroker
from ai.capabilities.contracts import InvokeRequest
from ai.capabilities.state import CapabilityState, CapabilityStatus

from test_capability_adapter_broker import AllowPolicy, FakeAdapter, _schema


def _status(state=CapabilityState.HEALTHY, reason_code="health_passed", reason="Ready."):
    return CapabilityStatus(
        adapter_id="reference.ahmia",
        state=state,
        reason_code=reason_code,
        reason=reason,
        installed_version="1.0.0" if state in {
            CapabilityState.INSTALLED,
            CapabilityState.HEALTHY,
            CapabilityState.AUTHORIZED_FOR_CONTEXT,
            CapabilityState.BLOCKED_OR_UNAVAILABLE,
        } else "",
    )


def test_status_view_reports_declared_requirements_without_secret_values():
    from ai.capabilities.status import CapabilityMetadata

    adapter = FakeAdapter()
    broker = CapabilityBroker(policy=AllowPolicy())
    broker.register(
        adapter,
        status=_status(),
        schemas={"lookup": _schema()},
        metadata=CapabilityMetadata(
            prerequisites=("AHMIA_REFERENCE_ENABLED",),
            license_review="reviewed",
            terms_review="reviewed",
            quota_requirement="none",
            configuration_requirements=("official_reference_url",),
        ),
    )

    view = broker.status_view("reference.ahmia")
    payload = view.to_dict()

    assert payload["adapter_id"] == "reference.ahmia"
    assert payload["state"] == "healthy"
    assert payload["installed_version"] == "1.0.0"
    assert payload["prerequisites"] == ["AHMIA_REFERENCE_ENABLED"]
    assert payload["license_review"] == "reviewed"
    assert payload["terms_review"] == "reviewed"
    assert payload["quota_requirement"] == "none"
    assert payload["configuration_requirements"] == ["official_reference_url"]
    assert "token" not in str(payload).lower()
    assert adapter.invoke_calls == 0


def test_status_view_runs_health_only_for_runtime_ready_state():
    from ai.capabilities.status import CapabilityMetadata

    adapter = FakeAdapter()
    broker = CapabilityBroker(policy=AllowPolicy())
    broker.register(
        adapter,
        status=_status(),
        schemas={"lookup": _schema()},
        metadata=CapabilityMetadata(),
    )
    view = broker.status_view("reference.ahmia")
    assert view.health == "healthy"
    assert view.health_reason_code == "healthy"
    assert adapter.health_calls == 1
    assert adapter.invoke_calls == 0


def test_status_view_preserves_blocked_reason_without_running_provider():
    from ai.capabilities.status import CapabilityMetadata

    adapter = FakeAdapter()
    broker = CapabilityBroker(policy=AllowPolicy())
    broker.register(
        adapter,
        status=_status(
            CapabilityState.BLOCKED_OR_UNAVAILABLE,
            reason_code="terms_review_required",
            reason="Terms review is required before this adapter can run.",
        ),
        schemas={"lookup": _schema()},
        metadata=CapabilityMetadata(terms_review="required"),
    )
    view = broker.status_view("reference.ahmia")
    assert view.state == "blocked_or_unavailable"
    assert view.reason_code == "terms_review_required"
    assert view.health == "not_probed"
    assert adapter.health_calls == 0
    assert adapter.invoke_calls == 0


def test_status_view_reports_health_failure_safely():
    from ai.capabilities.status import CapabilityMetadata

    adapter = FakeAdapter()
    adapter.healthy = False
    broker = CapabilityBroker(policy=AllowPolicy())
    broker.register(
        adapter,
        status=_status(),
        schemas={"lookup": _schema()},
        metadata=CapabilityMetadata(),
    )
    view = broker.status_view("reference.ahmia")
    assert view.health == "unhealthy"
    assert view.health_reason_code == "provider_unavailable"
    assert view.reason == "Adapter health check did not pass."
    assert adapter.invoke_calls == 0


def test_unknown_adapter_status_is_explicit_not_empty():
    broker = CapabilityBroker(policy=AllowPolicy())
    view = broker.status_view("reference.missing")
    assert view.state == "blocked_or_unavailable"
    assert view.reason_code == "unknown_adapter"
    assert view.installed_version == ""
    assert view.health == "not_probed"


def test_status_view_never_grants_or_invokes_an_operation():
    from ai.capabilities.status import CapabilityMetadata

    adapter = FakeAdapter()
    broker = CapabilityBroker(policy=AllowPolicy())
    broker.register(
        adapter,
        status=_status(),
        schemas={"lookup": _schema()},
        metadata=CapabilityMetadata(),
    )
    broker.status_view("reference.ahmia")
    assert adapter.invoke_calls == 0
