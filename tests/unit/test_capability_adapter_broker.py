# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""CA-04: the capability broker is fail-closed before adapter invocation."""

from __future__ import annotations

import time
from datetime import UTC, datetime

import pytest

from ai.capabilities.contracts import (
    AdapterDescription,
    HealthRequest,
    HealthResult,
    InstallRequest,
    InvokeRequest,
    InvokeResult,
    LifecycleResult,
    RemoveRequest,
)
from ai.capabilities.state import CapabilityState, CapabilityStatus

pytestmark = pytest.mark.unit


def test_enveloped_invocation_uses_broker_identity_and_clock() -> None:
    instant = datetime(2026, 10, 4, 7, 35, tzinfo=UTC)
    broker, adapter = _broker(clock=lambda: instant)
    adapter.payload["adapter_id"] = "untrusted.other"
    result = broker.invoke_enveloped(
        "reference.ahmia",
        InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
        context=_context(),
    )
    assert result.adapter_id == "reference.ahmia"
    assert result.adapter_version == "1.0.0"
    assert result.operation == "lookup"
    assert result.retrieved_at == instant
    assert result.observation.provider_time is None
    assert result.summary is None


def test_enveloped_invocation_preserves_provider_provenance_and_failure() -> None:
    from ai.capabilities.results import ProviderObservation, SourceAttribution

    provider_time = datetime(2026, 10, 3, tzinfo=UTC)

    class ProvenanceAdapter(FakeAdapter):
        def invoke(self, request):
            return InvokeResult(
                ok=False,
                reason_code="provider_unavailable",
                data={"kind": "reference"},
                observation=ProviderObservation(
                    data={"kind": "reference"},
                    sources=(SourceAttribution("ahmia", "Ahmia", "https://ahmia.fi/"),),
                    provider_time=provider_time,
                    warnings=("Reference metadata only.",),
                ),
            )

    broker, _ = _broker(ProvenanceAdapter())
    result = broker.invoke_enveloped(
        "reference.ahmia",
        InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
        context=_context(),
    )
    assert result.ok is False
    assert result.reason_code == "provider_unavailable"
    assert result.observation.provider_time == provider_time
    assert result.observation.sources[0].source_id == "ahmia"
    assert result.observation.confidence is None


def test_provider_cannot_supply_conflicting_raw_data() -> None:
    from ai.capabilities.results import ProviderObservation

    with pytest.raises(ValueError, match="observation"):
        InvokeResult(
            ok=True,
            data={"kind": "reference"},
            observation=ProviderObservation(data={"kind": "conflicting"}),
        )


def test_envelope_metadata_is_counted_in_output_size_limit() -> None:
    from ai.capabilities.broker import BrokerRefused
    from ai.capabilities.results import ProviderObservation

    class LargeMetadataAdapter(FakeAdapter):
        def invoke(self, request):
            return InvokeResult(
                ok=True,
                data={},
                observation=ProviderObservation(data={}, warnings=("x" * 2000,)),
            )

    broker, _ = _broker(LargeMetadataAdapter(), max_output_bytes=1000)
    with pytest.raises(BrokerRefused, match="output_too_large"):
        broker.invoke_enveloped(
            "reference.ahmia",
            InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
            context=_context(),
        )


def test_enveloped_invocation_retains_authorization_gate() -> None:
    from ai.capabilities.broker import BrokerRefused

    broker, adapter = _broker()
    with pytest.raises(BrokerRefused, match="action_out_of_scope"):
        broker.invoke_enveloped(
            "reference.ahmia",
            InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
            context=_context(allowed=False),
        )
    assert adapter.health_calls == 0
    assert adapter.invoke_calls == 0


def test_invalid_broker_clock_refuses_envelope_without_guessing_time() -> None:
    from ai.capabilities.broker import BrokerRefused

    naive_time = datetime(2026, 10, 4, tzinfo=UTC).replace(tzinfo=None)
    broker, _ = _broker(clock=lambda: naive_time)
    with pytest.raises(BrokerRefused, match="envelope_error"):
        broker.invoke_enveloped(
            "reference.ahmia",
            InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
            context=_context(),
        )


class FakeAdapter:
    def __init__(self) -> None:
        self.health_calls = 0
        self.invoke_calls = 0
        self.healthy = True
        self.delay_s = 0.0
        self.payload = {"kind": "reference", "title": "Ahmia"}

    def describe(self) -> AdapterDescription:
        return AdapterDescription(
            adapter_id="reference.ahmia",
            adapter_version="1.0.0",
            title="Ahmia reference metadata",
            operations=("lookup",),
        )

    def install(self, request: InstallRequest) -> LifecycleResult:
        return LifecycleResult(ok=True, reason_code="installed")

    def health(self, request: HealthRequest) -> HealthResult:
        self.health_calls += 1
        if self.delay_s:
            time.sleep(self.delay_s)
        return HealthResult(
            healthy=self.healthy,
            reason_code="healthy" if self.healthy else "provider_unavailable",
        )

    def invoke(self, request: InvokeRequest) -> InvokeResult:
        self.invoke_calls += 1
        if self.delay_s:
            time.sleep(self.delay_s)
        return InvokeResult(ok=True, data=self.payload)

    def remove(self, request: RemoveRequest) -> LifecycleResult:
        return LifecycleResult(ok=True, reason_code="removed")


class AllowPolicy:
    def review(self, context, description, request):
        from ai.capabilities.broker import PolicyDecision

        return PolicyDecision(True, "policy_allowed", "Read-only reference lookup allowed.")


class DenyPolicy:
    def review(self, context, description, request):
        from ai.capabilities.broker import PolicyDecision

        return PolicyDecision(False, "policy_denied", "This context may not use the adapter.")


def _healthy_status() -> CapabilityStatus:
    return CapabilityStatus(
        adapter_id="reference.ahmia",
        state=CapabilityState.HEALTHY,
        reason_code="health_passed",
        reason="The readiness probe passed.",
        installed_version="1.0.0",
    )


def _schema():
    from ai.capabilities.broker import FieldSchema, OperationSchema

    return OperationSchema(
        fields=(
            FieldSchema("section", "string", required=True, max_length=40),
            FieldSchema("limit", "integer", required=False),
        )
    )


def _context(*, allowed: bool = True):
    from ai.capabilities.broker import BrokerContext, action_for

    actions = {action_for("reference.ahmia", "lookup")} if allowed else set()
    return BrokerContext(
        requester="operator-1",
        context_id="chat:user-1",
        allowed_actions=frozenset(actions),
    )


def _broker(adapter: FakeAdapter | None = None, *, policy=None, **limits):
    from ai.capabilities.broker import CapabilityBroker

    adapter = adapter or FakeAdapter()
    broker = CapabilityBroker(policy=policy or AllowPolicy(), **limits)
    broker.register(
        adapter,
        status=_healthy_status(),
        schemas={"lookup": _schema()},
    )
    return broker, adapter


def test_a_known_healthy_authorized_adapter_returns_a_typed_result() -> None:
    broker, adapter = _broker()

    result = broker.invoke(
        "reference.ahmia",
        InvokeRequest(operation="lookup", arguments={"section": "purpose", "limit": 1}),
        context=_context(),
    )

    assert result.ok is True
    assert result.data["kind"] == "reference"
    assert adapter.health_calls == 1
    assert adapter.invoke_calls == 1


def test_unknown_adapter_and_operation_are_refused() -> None:
    from ai.capabilities.broker import BrokerRefused

    broker, adapter = _broker()
    with pytest.raises(BrokerRefused, match="unknown_adapter"):
        broker.invoke(
            "reference.missing",
            InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
            context=_context(),
        )
    with pytest.raises(BrokerRefused, match="unknown_operation"):
        broker.invoke(
            "reference.ahmia",
            InvokeRequest(operation="delete", arguments={}),
            context=_context(),
        )
    assert adapter.invoke_calls == 0


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"section": 7},
        {"section": "purpose", "extra": True},
        {"section": "x" * 41},
    ],
)
def test_schema_is_enforced_before_health_or_invoke(arguments: dict) -> None:
    from ai.capabilities.broker import BrokerRefused

    broker, adapter = _broker()
    with pytest.raises(BrokerRefused, match="schema_invalid"):
        broker.invoke(
            "reference.ahmia",
            InvokeRequest(operation="lookup", arguments=arguments),
            context=_context(),
        )
    assert adapter.health_calls == 0
    assert adapter.invoke_calls == 0


def test_scope_and_policy_refusals_run_no_adapter_code() -> None:
    from ai.capabilities.broker import BrokerRefused

    broker, adapter = _broker()
    with pytest.raises(BrokerRefused, match="action_out_of_scope"):
        broker.invoke(
            "reference.ahmia",
            InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
            context=_context(allowed=False),
        )
    assert adapter.health_calls == 0

    denied, denied_adapter = _broker(policy=DenyPolicy())
    with pytest.raises(BrokerRefused, match="policy_denied"):
        denied.invoke(
            "reference.ahmia",
            InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
            context=_context(),
        )
    assert denied_adapter.health_calls == 0
    assert denied_adapter.invoke_calls == 0


def test_unhealthy_or_non_healthy_registered_state_is_refused() -> None:
    from ai.capabilities.broker import BrokerRefused, CapabilityBroker

    unhealthy = FakeAdapter()
    unhealthy.healthy = False
    broker, _ = _broker(unhealthy)
    with pytest.raises(BrokerRefused, match="provider_unavailable"):
        broker.invoke(
            "reference.ahmia",
            InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
            context=_context(),
        )
    assert unhealthy.invoke_calls == 0

    not_ready = CapabilityBroker(policy=AllowPolicy())
    not_ready.register(
        FakeAdapter(),
        status=CapabilityStatus(
            adapter_id="reference.ahmia",
            state=CapabilityState.INSTALLED,
            reason_code="health_pending",
            reason="Health has not been checked.",
            installed_version="1.0.0",
        ),
        schemas={"lookup": _schema()},
    )
    with pytest.raises(BrokerRefused, match="adapter_not_healthy"):
        not_ready.invoke(
            "reference.ahmia",
            InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
            context=_context(),
        )


def test_health_and_invoke_are_bounded_by_timeout() -> None:
    from ai.capabilities.broker import BrokerRefused

    slow = FakeAdapter()
    slow.delay_s = 0.05
    broker, _ = _broker(slow, timeout_s=0.005)
    with pytest.raises(BrokerRefused, match="health_timeout"):
        broker.invoke(
            "reference.ahmia",
            InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
            context=_context(),
        )


def test_output_size_limit_is_enforced() -> None:
    from ai.capabilities.broker import BrokerRefused

    adapter = FakeAdapter()
    adapter.payload = {"text": "x" * 200}
    broker, _ = _broker(adapter, max_output_bytes=80)
    with pytest.raises(BrokerRefused, match="output_too_large"):
        broker.invoke(
            "reference.ahmia",
            InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
            context=_context(),
        )


def test_registration_requires_one_schema_per_declared_operation() -> None:
    from ai.capabilities.broker import CapabilityBroker

    with pytest.raises(ValueError, match="schema"):
        CapabilityBroker(policy=AllowPolicy()).register(
            FakeAdapter(),
            status=_healthy_status(),
            schemas={},
        )


@pytest.mark.parametrize("stage", ["health", "invoke"])
def test_timed_out_calls_across_brokers_cannot_accumulate_workers(stage):
    from threading import Event
    from ai.capabilities.broker import BrokerRefused

    release = Event()
    entered = []

    class BlockingAdapter(FakeAdapter):
        def __init__(self):
            super().__init__()
            self.finished = Event()

        def health(self, request):
            if stage == "health":
                entered.append(self)
                try:
                    assert release.wait(5)
                finally:
                    self.finished.set()
            return super().health(request)

        def invoke(self, request):
            if stage == "invoke":
                entered.append(self)
                try:
                    assert release.wait(5)
                finally:
                    self.finished.set()
            return super().invoke(request)

    reasons = []
    try:
        for _ in range(8):
            broker, _ = _broker(BlockingAdapter(), timeout_s=0.01)
            with pytest.raises(BrokerRefused) as caught:
                broker.invoke(
                    "reference.ahmia",
                    InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
                    context=_context(),
                )
            reasons.append(caught.value.reason_code)
        assert len(entered) <= 4, "timed-out retries accumulated outstanding calls across brokers"
        assert "adapter_capacity_exhausted" in reasons
    finally:
        release.set()
        for adapter in entered:
            assert adapter.finished.wait(1), "blocked worker did not finish after release"

    # Capacity is available again when timed-out work actually finishes.
    healthy, _ = _broker(timeout_s=0.1)
    deadline = time.monotonic() + 1
    while True:
        try:
            result = healthy.invoke(
                "reference.ahmia",
                InvokeRequest(operation="lookup", arguments={"section": "purpose"}),
                context=_context(),
            )
            assert result.ok
            break
        except BrokerRefused as exc:
            assert exc.reason_code == "adapter_capacity_exhausted"
            assert time.monotonic() < deadline
            time.sleep(0.001)
