# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""CA-02: the versioned, typed lifecycle boundary for capability adapters."""

from __future__ import annotations

import dataclasses
import math
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit


def test_the_contract_names_all_five_lifecycle_operations() -> None:
    from ai.capabilities.contracts import CapabilityAdapter

    # `__protocol_attrs__` is private to typing.Protocol on 3.12+ only; the repo
    # also supports 3.11. The public members of the class are the portable answer.
    names = {"describe", "install", "health", "invoke", "remove"}
    members = {n for n in dir(CapabilityAdapter) if not n.startswith("_")}
    assert names <= members


def test_a_complete_adapter_satisfies_the_runtime_protocol() -> None:
    from ai.capabilities.contracts import (
        CONTRACT_VERSION,
        AdapterDescription,
        CapabilityAdapter,
        HealthRequest,
        HealthResult,
        InstallRequest,
        InvokeRequest,
        InvokeResult,
        LifecycleResult,
        RemoveRequest,
    )

    class Example:
        def describe(self) -> AdapterDescription:
            return AdapterDescription(
                adapter_id="reference.ahmia",
                adapter_version="1.0.0",
                title="Ahmia reference metadata",
                operations=("reference_metadata",),
            )

        def install(self, request: InstallRequest) -> LifecycleResult:
            return LifecycleResult(ok=True, reason_code="already_available")

        def health(self, request: HealthRequest) -> HealthResult:
            return HealthResult(healthy=True, reason_code="reference_available")

        def invoke(self, request: InvokeRequest) -> InvokeResult:
            return InvokeResult(ok=True, data={"kind": "reference"})

        def remove(self, request: RemoveRequest) -> LifecycleResult:
            return LifecycleResult(ok=True, reason_code="removed")

    adapter = Example()
    assert isinstance(adapter, CapabilityAdapter)
    assert adapter.describe().contract_version == CONTRACT_VERSION


def test_invoke_accepts_only_a_named_operation_and_structured_arguments() -> None:
    from ai.capabilities.contracts import InvokeRequest

    request = InvokeRequest(
        operation="reference_metadata",
        arguments={"source": "ahmia", "sections": ["purpose", "safety"]},
    )
    assert request.operation == "reference_metadata"
    assert request.arguments["sections"] == ("purpose", "safety")

    with pytest.raises(TypeError, match="mapping"):
        InvokeRequest(operation="reference_metadata", arguments="rm -rf /")  # type: ignore[arg-type]


@pytest.mark.parametrize("key", ["shell", "command", "cmd", "argv", "executable"])
def test_invoke_refuses_fields_that_can_smuggle_an_execution_primitive(
    key: str,
) -> None:
    from ai.capabilities.contracts import InvokeRequest

    with pytest.raises(ValueError, match="execution primitive"):
        InvokeRequest(operation="lookup", arguments={"nested": {key: "rm -rf /"}})


@pytest.mark.parametrize(
    "value",
    [
        {"path": Path("/etc/passwd")},
        {"score": math.nan},
        {1: "non-string key"},
    ],
)
def test_structured_arguments_are_json_safe(value: object) -> None:
    from ai.capabilities.contracts import InvokeRequest

    with pytest.raises((TypeError, ValueError), match="JSON|finite|string"):
        InvokeRequest(operation="lookup", arguments=value)  # type: ignore[arg-type]


def test_requests_are_frozen_including_nested_input() -> None:
    from ai.capabilities.contracts import InvokeRequest

    source = {"filters": {"kind": "reference"}}
    request = InvokeRequest(operation="lookup", arguments=source)
    source["filters"]["kind"] = "changed"

    assert request.arguments["filters"]["kind"] == "reference"
    with pytest.raises(TypeError):
        request.arguments["filters"]["kind"] = "changed"  # type: ignore[index]


def test_descriptor_refuses_unknown_contract_versions_and_duplicate_operations() -> None:
    from ai.capabilities.contracts import AdapterDescription

    with pytest.raises(ValueError, match="contract version"):
        AdapterDescription(
            adapter_id="reference.ahmia",
            adapter_version="1.0.0",
            contract_version="99",
            title="Ahmia",
            operations=("lookup",),
        )
    with pytest.raises(ValueError, match="duplicate"):
        AdapterDescription(
            adapter_id="reference.ahmia",
            adapter_version="1.0.0",
            title="Ahmia",
            operations=("lookup", "lookup"),
        )


def test_lifecycle_inputs_and_outputs_are_structured_and_versioned() -> None:
    from ai.capabilities.contracts import (
        CONTRACT_VERSION,
        HealthRequest,
        HealthResult,
        InstallRequest,
        InvokeResult,
        LifecycleResult,
        RemoveRequest,
    )

    values = (
        InstallRequest(settings={"mode": "reference"}),
        HealthRequest(context={"probe": "readiness"}),
        RemoveRequest(reason="operator request"),
        LifecycleResult(ok=False, reason_code="not_installed", details={"retryable": False}),
        HealthResult(healthy=False, reason_code="missing_prerequisite"),
        InvokeResult(ok=False, reason_code="blocked", data={"observations": []}),
    )
    assert all(value.contract_version == CONTRACT_VERSION for value in values)
    assert all(dataclasses.is_dataclass(value) for value in values)
