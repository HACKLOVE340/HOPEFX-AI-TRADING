# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Versioned lifecycle contract for provider-neutral capability adapters.

The contract is deliberately smaller than the broker that will consume it.
It defines what an adapter can be asked to do and validates every value that
crosses that boundary. Authorization, health enforcement, timeouts and durable
audit remain broker responsibilities.

Version 1 never accepts a command line or an opaque invocation string. Calls
name one declared operation and carry a JSON-safe mapping. Keys commonly used
to smuggle an execution primitive are refused recursively in request payloads.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Final, Protocol, TypeAlias, runtime_checkable

if TYPE_CHECKING:
    from ai.capabilities.results import ProviderObservation

CONTRACT_VERSION: Final[str] = "1.0"
_MAX_INPUT_DEPTH: Final[int] = 16
_IDENTIFIER = re.compile(r"^[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)*$")
_VERSION = re.compile(r"^[0-9]+(?:\.[0-9]+){0,2}(?:[-+][A-Za-z0-9.-]+)?$")
_EXECUTION_KEYS: Final[frozenset[str]] = frozenset(
    {
        "argv",
        "cmd",
        "command",
        "executable",
        "shell",
        "code",
        "script",
        "python_code",
        "docker_socket",
        "host_path",
        "filesystem_path",
        "working_directory",
    }
)

JSONScalar: TypeAlias = str | int | float | bool | None
FrozenJSON: TypeAlias = (
    JSONScalar | tuple["FrozenJSON", ...] | Mapping[str, "FrozenJSON"]
)


def _require_contract_version(value: str) -> None:
    if value != CONTRACT_VERSION:
        raise ValueError(
            f"unsupported contract version {value!r}; expected {CONTRACT_VERSION!r}"
        )


def _require_identifier(value: str, *, label: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError(
            f"{label} must be a lowercase dotted identifier, got {value!r}"
        )
    return value


def _require_adapter_version(value: str) -> str:
    if not isinstance(value, str) or not _VERSION.fullmatch(value):
        raise ValueError(
            f"adapter version must be numeric and versioned, got {value!r}"
        )
    return value


def _freeze_value(
    value: object,
    *,
    path: str,
    depth: int,
    forbid_execution_keys: bool,
) -> FrozenJSON:
    if depth > _MAX_INPUT_DEPTH:
        raise ValueError(f"{path} exceeds the maximum JSON nesting depth")
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{path} must contain finite JSON numbers")
        return value
    if isinstance(value, Mapping):
        frozen: dict[str, FrozenJSON] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError(f"{path} JSON object keys must be strings")
            if not key:
                raise ValueError(f"{path} JSON object keys must not be empty")
            normalized = key.casefold().replace("-", "_")
            if forbid_execution_keys and normalized in _EXECUTION_KEYS:
                raise ValueError(
                    f"{path}.{key} is an execution primitive; "
                    "adapters accept declarative fields, not commands"
                )
            frozen[key] = _freeze_value(
                item,
                path=f"{path}.{key}",
                depth=depth + 1,
                forbid_execution_keys=forbid_execution_keys,
            )
        return MappingProxyType(frozen)
    if isinstance(value, (list, tuple)):
        return tuple(
            _freeze_value(
                item,
                path=f"{path}[{index}]",
                depth=depth + 1,
                forbid_execution_keys=forbid_execution_keys,
            )
            for index, item in enumerate(value)
        )
    raise TypeError(
        f"{path} must contain JSON values; {type(value).__name__} is not JSON-safe"
    )


def _freeze_mapping(
    value: object,
    *,
    path: str,
    forbid_execution_keys: bool = False,
) -> Mapping[str, FrozenJSON]:
    if not isinstance(value, Mapping):
        raise TypeError(f"{path} must be a mapping of structured JSON values")
    frozen = _freeze_value(
        value,
        path=path,
        depth=0,
        forbid_execution_keys=forbid_execution_keys,
    )
    if not isinstance(frozen, Mapping):  # pragma: no cover - proved above
        raise TypeError(f"{path} must be a mapping")
    return frozen


@dataclass(frozen=True)
class AdapterDescription:
    """Stable identity and operation names returned by describe."""

    adapter_id: str
    adapter_version: str
    title: str
    operations: tuple[str, ...]
    contract_version: str = CONTRACT_VERSION

    def __post_init__(self) -> None:
        _require_contract_version(self.contract_version)
        _require_identifier(self.adapter_id, label="adapter_id")
        _require_adapter_version(self.adapter_version)
        if not isinstance(self.title, str) or not self.title.strip():
            raise ValueError("adapter title must not be empty")
        operations = tuple(self.operations)
        for operation in operations:
            _require_identifier(operation, label="operation")
        if len(operations) != len(set(operations)):
            raise ValueError("adapter operations contain a duplicate")
        if not operations:
            raise ValueError("adapter must declare at least one operation")
        object.__setattr__(self, "operations", operations)


@dataclass(frozen=True)
class InstallRequest:
    """Declarative installation settings; never a command or argument vector."""

    settings: Mapping[str, FrozenJSON] = field(default_factory=dict)
    contract_version: str = CONTRACT_VERSION

    def __post_init__(self) -> None:
        _require_contract_version(self.contract_version)
        object.__setattr__(
            self,
            "settings",
            _freeze_mapping(
                self.settings,
                path="settings",
                forbid_execution_keys=True,
            ),
        )


@dataclass(frozen=True)
class HealthRequest:
    """Structured context for a passive health probe."""

    context: Mapping[str, FrozenJSON] = field(default_factory=dict)
    contract_version: str = CONTRACT_VERSION

    def __post_init__(self) -> None:
        _require_contract_version(self.contract_version)
        object.__setattr__(
            self,
            "context",
            _freeze_mapping(
                self.context,
                path="context",
                forbid_execution_keys=True,
            ),
        )


@dataclass(frozen=True)
class InvokeRequest:
    """One named operation with validated, immutable structured arguments."""

    operation: str
    arguments: Mapping[str, FrozenJSON] = field(default_factory=dict)
    contract_version: str = CONTRACT_VERSION

    def __post_init__(self) -> None:
        _require_contract_version(self.contract_version)
        _require_identifier(self.operation, label="operation")
        object.__setattr__(
            self,
            "arguments",
            _freeze_mapping(
                self.arguments,
                path="arguments",
                forbid_execution_keys=True,
            ),
        )


@dataclass(frozen=True)
class RemoveRequest:
    """A typed removal request; state purge is explicit and defaults off."""

    reason: str = ""
    purge_state: bool = False
    contract_version: str = CONTRACT_VERSION

    def __post_init__(self) -> None:
        _require_contract_version(self.contract_version)
        if not isinstance(self.reason, str):
            raise TypeError("remove reason must be a string")
        if not isinstance(self.purge_state, bool):
            raise TypeError("purge_state must be a boolean")


@dataclass(frozen=True)
class LifecycleResult:
    """Result shared by install and remove without implying broker state."""

    ok: bool
    reason_code: str
    details: Mapping[str, FrozenJSON] = field(default_factory=dict)
    contract_version: str = CONTRACT_VERSION

    def __post_init__(self) -> None:
        _require_contract_version(self.contract_version)
        _require_identifier(self.reason_code, label="reason_code")
        object.__setattr__(
            self,
            "details",
            _freeze_mapping(self.details, path="details"),
        )


@dataclass(frozen=True)
class HealthResult:
    """Health observation returned to the future broker."""

    healthy: bool
    reason_code: str
    details: Mapping[str, FrozenJSON] = field(default_factory=dict)
    contract_version: str = CONTRACT_VERSION

    def __post_init__(self) -> None:
        _require_contract_version(self.contract_version)
        _require_identifier(self.reason_code, label="reason_code")
        object.__setattr__(
            self,
            "details",
            _freeze_mapping(self.details, path="details"),
        )


@dataclass(frozen=True)
class InvokeResult:
    """Typed provider result with optional explicit provenance."""

    ok: bool
    data: Mapping[str, FrozenJSON] = field(default_factory=dict)
    reason_code: str = "ok"
    contract_version: str = CONTRACT_VERSION
    observation: ProviderObservation | None = None

    def __post_init__(self) -> None:
        _require_contract_version(self.contract_version)
        _require_identifier(self.reason_code, label="reason_code")
        object.__setattr__(
            self,
            "data",
            _freeze_mapping(self.data, path="data"),
        )
        if self.observation is not None:
            from ai.capabilities.results import ProviderObservation

            if not isinstance(self.observation, ProviderObservation):
                raise TypeError("observation must be a ProviderObservation")
            if self.observation.data != self.data:
                raise ValueError("observation data must match invoke result data")


@runtime_checkable
class CapabilityAdapter(Protocol):
    """The only lifecycle surface a capability adapter may expose."""

    def describe(self) -> AdapterDescription: ...

    def install(self, request: InstallRequest) -> LifecycleResult: ...

    def health(self, request: HealthRequest) -> HealthResult: ...

    def invoke(self, request: InvokeRequest) -> InvokeResult: ...

    def remove(self, request: RemoveRequest) -> LifecycleResult: ...


__all__ = [
    "CONTRACT_VERSION",
    "AdapterDescription",
    "CapabilityAdapter",
    "FrozenJSON",
    "HealthRequest",
    "HealthResult",
    "InstallRequest",
    "InvokeRequest",
    "InvokeResult",
    "LifecycleResult",
    "RemoveRequest",
]
