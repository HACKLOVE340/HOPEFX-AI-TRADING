# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Fail-closed broker for reviewed capability adapters.

The broker owns adapter resolution, input schema checks, current-state checks,
context scope, policy review, fresh health, time bounds and output-size bounds.
It grants no authority by itself: callers must still reach it through an exact
ToolBus action when a production adapter is wired.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import BoundedSemaphore
from typing import Any, Final, Literal, Protocol
from uuid import uuid4

from ai.capabilities.audit import InvocationAuditRecord, InvocationAuditWriter
from core.ai_tool_permissions import audit_binding_hash

from ai.capabilities.contracts import (
    AdapterDescription,
    CapabilityAdapter,
    HealthRequest,
    HealthResult,
    InvokeRequest,
    InvokeResult,
)
from ai.capabilities.results import ProviderObservation, ResultEnvelope
from ai.capabilities.state import CapabilityState, CapabilityStatus
from ai.capabilities.status import CapabilityMetadata, CapabilityStatusView, ExecutionClass

FieldKind = Literal["string", "integer", "number", "boolean", "object", "array", "null"]
_FIELD_KINDS: Final[frozenset[str]] = frozenset({"string", "integer", "number", "boolean", "object", "array", "null"})
_IDENTIFIER = re.compile(r"^[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)*$")
# Shared across broker instances. Timed-out synchronous work cannot be killed;
# it keeps its permit until completion so retries cannot grow the worker pool.
_ADAPTER_WORKERS = ThreadPoolExecutor(max_workers=4, thread_name_prefix="capability-adapter")
_ADAPTER_CAPACITY = BoundedSemaphore(4)


class BrokerRefused(RuntimeError):
    """The broker refused before returning an adapter observation."""

    def __init__(self, reason_code: str, detail: str) -> None:
        self.reason_code = reason_code
        self.detail = detail
        super().__init__(f"{reason_code}: {detail}")


#: Binding scope for an invocation that has no active scope. An empty string is
#: refused by ``authorization_binding_hash`` (approvals must name their scope),
#: so an unscoped read still needs a deterministic binding. The value contains
#: ``<``, which the active-scope pattern cannot produce, so it can never equal a
#: real scope and two different authorities never share a binding.
UNSCOPED_BINDING = "<unscoped>"


@dataclass(frozen=True)
class FieldSchema:
    """One flat input field in an adapter operation."""

    name: str
    kind: FieldKind
    required: bool = False
    max_length: int | None = None

    def __post_init__(self) -> None:
        if not _IDENTIFIER.fullmatch(self.name):
            raise ValueError(f"invalid schema field name {self.name!r}")
        if self.kind not in _FIELD_KINDS:
            raise ValueError(f"unknown field kind {self.kind!r}")
        if self.max_length is not None and self.max_length < 0:
            raise ValueError("max_length must be non-negative")

    def validate(self, value: Any) -> None:
        valid = {
            "string": isinstance(value, str),
            "integer": isinstance(value, int) and not isinstance(value, bool),
            "number": isinstance(value, (int, float)) and not isinstance(value, bool),
            "boolean": isinstance(value, bool),
            "object": isinstance(value, Mapping),
            "array": isinstance(value, (list, tuple)),
            "null": value is None,
        }[self.kind]
        if not valid:
            raise TypeError(f"{self.name} must be {self.kind}")
        if self.max_length is not None and hasattr(value, "__len__") and len(value) > self.max_length:
            raise ValueError(f"{self.name} exceeds maximum length {self.max_length}")


@dataclass(frozen=True)
class OperationSchema:
    """Closed input schema for one declared operation."""

    fields: tuple[FieldSchema, ...] = ()
    allow_extra: bool = False

    def __post_init__(self) -> None:
        fields = tuple(self.fields)
        names = [field.name for field in fields]
        if len(names) != len(set(names)):
            raise ValueError("operation schema contains a duplicate field")
        object.__setattr__(self, "fields", fields)

    def validate(self, arguments: Mapping[str, Any]) -> None:
        by_name = {field.name: field for field in self.fields}
        missing = sorted(field.name for field in self.fields if field.required and field.name not in arguments)
        if missing:
            raise ValueError(f"missing required fields: {', '.join(missing)}")
        extra = sorted(set(arguments) - set(by_name))
        if extra and not self.allow_extra:
            raise ValueError(f"unexpected fields: {', '.join(extra)}")
        for name, value in arguments.items():
            field = by_name.get(name)
            if field is not None:
                field.validate(value)


@dataclass(frozen=True)
class BrokerContext:
    """Trusted caller context supplied outside model-visible arguments."""

    requester: str
    context_id: str
    allowed_actions: frozenset[str]
    active_scope: str = ""
    active_confirmation: bool = False
    unattended: bool = True

    def __post_init__(self) -> None:
        if not self.requester.strip():
            raise ValueError("broker context requires requester")
        if not self.context_id.strip():
            raise ValueError("broker context requires context_id")
        object.__setattr__(self, "allowed_actions", frozenset(self.allowed_actions))
        if not isinstance(self.active_confirmation, bool):
            raise TypeError("active_confirmation must be boolean")
        if not isinstance(self.unattended, bool):
            raise TypeError("unattended must be boolean")
        if self.active_scope and (
            not isinstance(self.active_scope, str)
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.:-]{0,127}", self.active_scope)
        ):
            raise ValueError("active_scope must be an opaque bounded scope identifier")


@dataclass(frozen=True)
class PolicyDecision:
    """An explicit policy answer with a reason an operator can read."""

    allowed: bool
    reason_code: str
    reason: str

    def __post_init__(self) -> None:
        if not _IDENTIFIER.fullmatch(self.reason_code):
            raise ValueError(f"invalid policy reason_code {self.reason_code!r}")
        if not self.reason.strip():
            raise ValueError("policy decision requires an operator-readable reason")


class ExecutionPolicy(Protocol):
    def review(
        self,
        context: BrokerContext,
        description: AdapterDescription,
        request: InvokeRequest,
    ) -> PolicyDecision: ...


class _DenyAllPolicy:
    def review(
        self,
        context: BrokerContext,
        description: AdapterDescription,
        request: InvokeRequest,
    ) -> PolicyDecision:
        return PolicyDecision(
            False,
            "policy_not_configured",
            "No capability execution policy is configured.",
        )


@dataclass(frozen=True)
class _RegisteredAdapter:
    adapter: CapabilityAdapter
    description: AdapterDescription
    status: CapabilityStatus
    schemas: Mapping[str, OperationSchema]
    metadata: CapabilityMetadata


def action_for(adapter_id: str, operation: str) -> str:
    """The exact ToolBus action for one adapter operation."""
    if not _IDENTIFIER.fullmatch(adapter_id):
        raise ValueError(f"invalid adapter_id {adapter_id!r}")
    if not _IDENTIFIER.fullmatch(operation):
        raise ValueError(f"invalid operation {operation!r}")
    return f"capability.{adapter_id}.{operation}"


def _plain_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _plain_json(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_plain_json(item) for item in value]
    return value


class CapabilityBroker:
    """Resolve and invoke adapters only after every local gate passes."""

    def __init__(
        self,
        *,
        policy: ExecutionPolicy | None = None,
        timeout_s: float = 5.0,
        max_output_bytes: int = 256_000,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if timeout_s <= 0:
            raise ValueError("timeout_s must be positive")
        if max_output_bytes <= 0:
            raise ValueError("max_output_bytes must be positive")
        self._policy = policy or _DenyAllPolicy()
        self._timeout_s = timeout_s
        self._max_output_bytes = max_output_bytes
        self._clock = clock or (lambda: datetime.now(UTC))
        self._adapters: dict[str, _RegisteredAdapter] = {}

    def register(
        self,
        adapter: CapabilityAdapter,
        *,
        status: CapabilityStatus,
        schemas: Mapping[str, OperationSchema],
        metadata: CapabilityMetadata | None = None,
    ) -> None:
        if not isinstance(adapter, CapabilityAdapter):
            raise TypeError("adapter does not implement the capability lifecycle contract")
        description = adapter.describe()
        if description.adapter_id != status.adapter_id:
            raise ValueError("adapter description and status name different adapters")
        expected = set(description.operations)
        provided = set(schemas)
        if provided != expected:
            missing = sorted(expected - provided)
            extra = sorted(provided - expected)
            raise ValueError(f"schema keys must match declared operations; missing={missing}, extra={extra}")
        if description.adapter_id in self._adapters:
            raise ValueError(f"adapter {description.adapter_id!r} is already registered")
        checked: dict[str, OperationSchema] = {}
        for name, schema in schemas.items():
            if not isinstance(schema, OperationSchema):
                raise TypeError(f"schema for {name!r} is not an OperationSchema")
            checked[name] = schema
        self._adapters[description.adapter_id] = _RegisteredAdapter(
            adapter=adapter,
            description=description,
            status=status,
            schemas=checked,
            metadata=metadata or CapabilityMetadata(),
        )

    def status_view(self, adapter_id: str) -> CapabilityStatusView:
        """Return a read-only availability explanation without invoking an operation."""
        registered = self._adapters.get(adapter_id)
        if registered is None:
            return CapabilityStatusView(
                adapter_id=adapter_id,
                title="Unknown capability",
                state=CapabilityState.BLOCKED_OR_UNAVAILABLE.value,
                installed_version="",
                reason_code="unknown_adapter",
                reason="No reviewed adapter with this identifier is registered.",
                health="not_probed",
                health_reason_code="not_probed",
            )

        status = registered.status
        metadata = registered.metadata
        health_state: Literal["healthy", "unhealthy", "not_probed"] = "not_probed"
        health_reason_code = "not_probed"
        reason = status.reason

        if status.state in {
            CapabilityState.HEALTHY,
            CapabilityState.AUTHORIZED_FOR_CONTEXT,
        }:
            try:
                health = self._bounded_call(
                    lambda: registered.adapter.health(HealthRequest(context={"status_probe": True})),
                    timeout_code="health_timeout",
                    error_code="health_error",
                )
                if not isinstance(health, HealthResult):
                    health_state = "unhealthy"
                    health_reason_code = "health_error"
                    reason = "Adapter returned an invalid health result."
                elif health.healthy:
                    health_state = "healthy"
                    health_reason_code = health.reason_code
                else:
                    health_state = "unhealthy"
                    health_reason_code = health.reason_code
                    reason = "Adapter health check did not pass."
            except BrokerRefused as exc:
                health_state = "unhealthy"
                health_reason_code = exc.reason_code
                reason = exc.detail

        return CapabilityStatusView(
            adapter_id=registered.description.adapter_id,
            title=registered.description.title,
            state=status.state.value,
            installed_version=status.installed_version,
            reason_code=status.reason_code,
            reason=reason,
            health=health_state,
            health_reason_code=health_reason_code,
            prerequisites=metadata.prerequisites,
            license_review=metadata.license_review,
            terms_review=metadata.terms_review,
            quota_requirement=metadata.quota_requirement,
            configuration_requirements=metadata.configuration_requirements,
            execution_class=metadata.execution_class.value,
            allowed_active_scopes=metadata.allowed_active_scopes,
        )

    def invoke(
        self,
        adapter_id: str,
        request: InvokeRequest,
        *,
        context: BrokerContext,
    ) -> InvokeResult:
        """Compatibility path; production adapters require the audited entry point."""
        return self._invoke(adapter_id, request, context=context)

    def _invoke(
        self,
        adapter_id: str,
        request: InvokeRequest,
        *,
        context: BrokerContext,
        authorization_observer: Callable[[str], None] | None = None,
    ) -> InvokeResult:
        registered = self._adapters.get(adapter_id)
        if registered is None:
            raise BrokerRefused("unknown_adapter", f"No reviewed adapter named {adapter_id!r}.")
        if request.operation not in registered.description.operations:
            raise BrokerRefused(
                "unknown_operation",
                f"{adapter_id!r} does not declare {request.operation!r}.",
            )
        schema = registered.schemas[request.operation]
        try:
            schema.validate(request.arguments)
        except (TypeError, ValueError) as exc:
            raise BrokerRefused("schema_invalid", str(exc)) from exc

        status = registered.status
        if status.state is CapabilityState.AUTHORIZED_FOR_CONTEXT:
            state_ready = status.context_id == context.context_id
        else:
            state_ready = status.state is CapabilityState.HEALTHY
        if not state_ready:
            raise BrokerRefused(
                "adapter_not_healthy",
                f"{adapter_id!r} is {status.state.value}: {status.reason}",
            )

        execution_class = registered.metadata.execution_class
        if execution_class is ExecutionClass.HIGH_IMPACT:
            if authorization_observer is not None:
                authorization_observer("denied")
            raise BrokerRefused(
                "high_impact_unavailable",
                "High-impact capability operations are not available through the general capability broker.",
            )
        if execution_class is ExecutionClass.ACTIVE_CHECK:
            if not context.active_confirmation:
                if authorization_observer is not None:
                    authorization_observer("denied")
                raise BrokerRefused(
                    "active_confirmation_required",
                    "Active checks require explicit confirmation for this request.",
                )
            if context.unattended:
                if authorization_observer is not None:
                    authorization_observer("denied")
                raise BrokerRefused(
                    "interactive_confirmation_required",
                    "Active checks require an interactive human-authorized context.",
                )
            if context.active_scope not in registered.metadata.allowed_active_scopes:
                if authorization_observer is not None:
                    authorization_observer("denied")
                raise BrokerRefused(
                    "active_scope_not_allowed",
                    "The requested active-check scope is not allowlisted for this adapter.",
                )

        action = action_for(adapter_id, request.operation)
        if action not in context.allowed_actions:
            if authorization_observer is not None:
                authorization_observer("denied")
            raise BrokerRefused(
                "action_out_of_scope",
                f"{action!r} is outside the requester's granted scope.",
            )
        try:
            decision = self._policy.review(context, registered.description, request)
        except Exception as exc:
            if authorization_observer is not None:
                authorization_observer("error")
            raise BrokerRefused(
                "policy_error",
                "Capability policy could not produce a decision.",
            ) from exc
        if not decision.allowed:
            if authorization_observer is not None:
                authorization_observer("denied")
            raise BrokerRefused(decision.reason_code, decision.reason)
        if authorization_observer is not None:
            authorization_observer("allowed")

        health = self._bounded_call(
            lambda: registered.adapter.health(HealthRequest(context={"context_id": context.context_id})),
            timeout_code="health_timeout",
            error_code="health_error",
        )
        if not isinstance(health, HealthResult):
            raise BrokerRefused("health_error", "Adapter returned an invalid health result.")
        if not health.healthy:
            raise BrokerRefused(health.reason_code, "Adapter health check did not pass.")

        result = self._bounded_call(
            lambda: registered.adapter.invoke(request),
            timeout_code="invoke_timeout",
            error_code="adapter_error",
        )
        if not isinstance(result, InvokeResult):
            raise BrokerRefused("adapter_error", "Adapter returned an invalid invoke result.")
        encoded = json.dumps(
            _plain_json(result.data),
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
        if len(encoded) > self._max_output_bytes:
            raise BrokerRefused(
                "output_too_large",
                f"Adapter output is {len(encoded)} bytes; limit is {self._max_output_bytes}.",
            )
        return result

    def invoke_enveloped(
        self,
        adapter_id: str,
        request: InvokeRequest,
        *,
        context: BrokerContext,
    ) -> ResultEnvelope:
        """Compatibility envelope path without acknowledged invocation auditing.

        Production integrations must use invoke_audited_enveloped. This path
        retains CA-04/05 policy, health and provenance behavior for old callers.
        Adapter data never supplies identity, retrieval time, or a summary.
        """
        return self._invoke_enveloped(adapter_id, request, context=context)

    def _invoke_enveloped(
        self,
        adapter_id: str,
        request: InvokeRequest,
        *,
        context: BrokerContext,
        authorization_observer: Callable[[str], None] | None = None,
    ) -> ResultEnvelope:
        result = self._invoke(adapter_id, request, context=context, authorization_observer=authorization_observer)
        description = self._adapters[adapter_id].description
        try:
            envelope = ResultEnvelope(
                adapter_id=description.adapter_id,
                adapter_version=description.adapter_version,
                operation=request.operation,
                retrieved_at=self._clock(),
                observation=(
                    result.observation if result.observation is not None else ProviderObservation(data=result.data)
                ),
                ok=result.ok,
                reason_code=result.reason_code,
            )
            encoded = json.dumps(envelope.to_dict(), allow_nan=False, separators=(",", ":")).encode("utf-8")
        except Exception as exc:
            raise BrokerRefused("envelope_error", "Could not construct a valid result envelope.") from exc
        if len(encoded) > self._max_output_bytes:
            raise BrokerRefused(
                "output_too_large",
                f"Result envelope is {len(encoded)} bytes; limit is {self._max_output_bytes}.",
            )
        return envelope

    def invoke_audited_enveloped(
        self,
        adapter_id: str,
        request: InvokeRequest,
        *,
        context: BrokerContext,
        agent_id: str,
        audit_writer: InvocationAuditWriter,
    ) -> ResultEnvelope:
        """Acknowledge an attempt before work and its outcome before returning.

        Started records establish request accountability, not authorization or
        success. A missing outcome can indicate work completed; never retry it
        automatically. Startup owns the writer and caller identity injection.
        """
        authorization = "not_checked"
        registered = self._adapters.get(adapter_id)
        schema = registered.schemas.get(request.operation) if registered is not None else None
        approved_fields = frozenset(field.name for field in schema.fields) if schema is not None else frozenset()
        # The record's binding, not an approval's: a scope-less invocation is
        # legitimate here, and an accountability record that cannot be written
        # for it is worse than one that names the absence. See
        # `core.ai_tool_permissions.audit_binding_hash`.
        binding_hash = audit_binding_hash(
            action_for(adapter_id, request.operation),
            request.arguments,
            context.requester,
            context.active_scope or UNSCOPED_BINDING,
        )
        invocation_id = uuid4().hex
        try:
            if type(audit_writer) is not InvocationAuditWriter:
                raise ValueError("An acknowledged invocation writer is required")
            started_at = self._clock()
            attempt = InvocationAuditRecord(
                invocation_id=invocation_id,
                adapter_id=adapter_id,
                adapter_version=registered.description.adapter_version if registered is not None else None,
                operation=request.operation,
                requester_id=context.requester,
                agent_id=agent_id,
                authorization=authorization,
                status="started",
                reason_code="invocation_started",
                started_at=started_at,
                finished_at=started_at,
                arguments=request.arguments,
                approved_fields=approved_fields,
                binding_hash=binding_hash,
            )
            audit_writer.append(attempt)
        except Exception:
            raise BrokerRefused("audit_unavailable", "Invocation attempt could not be acknowledged.") from None

        def observe_authorization(value: str) -> None:
            nonlocal authorization
            authorization = value

        def finish(status: str, reason_code: str, error_class: str | None = None) -> None:
            try:
                audit_writer.append(
                    InvocationAuditRecord(
                        invocation_id=invocation_id,
                        adapter_id=attempt.adapter_id,
                        adapter_version=attempt.adapter_version,
                        operation=attempt.operation,
                        requester_id=attempt.requester_id,
                        agent_id=attempt.agent_id,
                        authorization=authorization,
                        status=status,
                        reason_code=reason_code,
                        started_at=started_at,
                        finished_at=self._clock(),
                        arguments=request.arguments,
                        approved_fields=approved_fields,
                        error_class=error_class,
                        binding_hash=binding_hash,
                    )
                )
            except Exception:
                raise BrokerRefused(
                    "audit_unavailable", "Outcome audit could not be acknowledged; provider work may have completed."
                ) from None

        try:
            envelope = self._invoke_enveloped(
                adapter_id, request, context=context, authorization_observer=observe_authorization
            )
        except BrokerRefused as exc:
            finish("refused", exc.reason_code, "BrokerRefused")
            raise
        except Exception as exc:
            finish("failed", "broker_error", type(exc).__name__)
            raise BrokerRefused("broker_error", "Capability invocation could not complete.") from None
        finish("success" if envelope.ok else "refused", envelope.reason_code)
        return envelope

    def _bounded_call(
        self,
        callback: Any,
        *,
        timeout_code: str,
        error_code: str,
    ) -> Any:
        if not _ADAPTER_CAPACITY.acquire(blocking=False):
            raise BrokerRefused("adapter_capacity_exhausted", "Outstanding adapter calls reached the process limit.")
        try:
            future = _ADAPTER_WORKERS.submit(callback)
        except Exception:
            _ADAPTER_CAPACITY.release()
            raise BrokerRefused(error_code, "Adapter call could not start.") from None
        future.add_done_callback(lambda completed: _ADAPTER_CAPACITY.release())
        try:
            return future.result(timeout=self._timeout_s)
        except FutureTimeout as exc:
            future.cancel()
            raise BrokerRefused(
                timeout_code,
                f"Adapter call exceeded {self._timeout_s:.3f}s.",
            ) from exc
        except BrokerRefused:
            raise
        except Exception as exc:
            raise BrokerRefused(error_code, "Adapter call failed.") from exc


__all__ = [
    "BrokerContext",
    "BrokerRefused",
    "CapabilityBroker",
    "ExecutionPolicy",
    "FieldSchema",
    "OperationSchema",
    "PolicyDecision",
    "action_for",
]
