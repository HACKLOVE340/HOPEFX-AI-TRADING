# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Network-free official-reference metadata for Ahmia.

This adapter does not search, scrape, crawl, mirror, connect to Tor, or make an
external request. It returns only reviewed static metadata pointing an operator
to the official public service.
"""

from __future__ import annotations

from ai.capabilities.contracts import (
    AdapterDescription,
    FrozenJSON,
    HealthRequest,
    HealthResult,
    InstallRequest,
    InvokeRequest,
    InvokeResult,
    LifecycleResult,
    RemoveRequest,
)
from ai.capabilities.results import ProviderObservation, SourceAttribution


class AhmiaReferenceAdapter:
    def describe(self) -> AdapterDescription:
        return AdapterDescription(
            adapter_id="reference.ahmia",
            adapter_version="1.0.0",
            title="Ahmia official reference metadata",
            operations=("lookup",),
        )

    def install(self, request: InstallRequest) -> LifecycleResult:
        return LifecycleResult(ok=False, reason_code="installation_not_supported")

    def health(self, request: HealthRequest) -> HealthResult:
        return HealthResult(
            healthy=True,
            reason_code="reference_available",
            details={"network_required": False, "provider_contacted": False},
        )

    def invoke(self, request: InvokeRequest) -> InvokeResult:
        section = request.arguments.get("section")
        base: dict[str, FrozenJSON] = {
            "kind": "official_reference",
            "service": "Ahmia",
            "official_uri": "https://ahmia.fi/",
            "network_request_performed": False,
            "automation_performed": False,
        }
        if section == "purpose":
            data: dict[str, FrozenJSON] = {
                **base,
                "purpose": "Official public reference link for the Ahmia service.",
            }
        elif section == "official_url":
            data = base
        else:
            return InvokeResult(
                ok=False,
                reason_code="section_unknown",
                data={**base, "requested_section_available": False},
                observation=ProviderObservation(
                    data={**base, "requested_section_available": False},
                    sources=(
                        SourceAttribution(
                            source_id="ahmia",
                            title="Ahmia",
                            uri="https://ahmia.fi/",
                        ),
                    ),
                    limitations=("Reference metadata only; no hosted search was performed.",),
                ),
            )
        observation = ProviderObservation(
            data=data,
            sources=(
                SourceAttribution(
                    source_id="ahmia",
                    title="Ahmia",
                    uri="https://ahmia.fi/",
                ),
            ),
            limitations=("Reference metadata only; no hosted search was performed.",),
        )
        return InvokeResult(ok=True, reason_code="ok", data=data, observation=observation)

    def remove(self, request: RemoveRequest) -> LifecycleResult:
        return LifecycleResult(ok=True, reason_code="nothing_to_remove")


__all__ = ["AhmiaReferenceAdapter"]
