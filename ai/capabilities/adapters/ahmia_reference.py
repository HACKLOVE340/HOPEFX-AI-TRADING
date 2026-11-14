# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Ahmia actionable reference adapter (CA-11).

Performs real search queries against the official Ahmia public service when
configured with an API endpoint. Does not scrape, crawl, mirror content, or
imply a self-hosted deployment is included. Only uses the official Ahmia
API endpoint — no automation of hosted search beyond the official API.

When no API URL is configured, the adapter falls back to returning official
reference metadata (network-free). When an API URL is configured, it performs
real search requests with timeouts and response-size limits.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from urllib.parse import urlencode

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
from ai.capabilities.contracts import FrozenJSON
from ai.capabilities.results import ProviderObservation, SourceAttribution

logger = logging.getLogger(__name__)

_HTTP_OK = 200
_HTTP_REDIRECT = 300
_DEFAULT_TIMEOUT = 10.0
_MAX_RESPONSE_BYTES = 65536

#: Official Ahmia search API endpoint.
_DEFAULT_API_URL = "https://ahmia.fi/api/search/"


def _http_get(url: str, timeout: float) -> tuple[int, bytes]:
    """Perform a GET request with a hard response-size limit."""
    request = urllib.request.Request(url, method="GET")
    request.add_header("Accept", "application/json")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        status = response.getcode()
        body = response.read(_MAX_RESPONSE_BYTES + 1)
        if len(body) > _MAX_RESPONSE_BYTES:
            raise ValueError(
                f"Ahmia response exceeded {_MAX_RESPONSE_BYTES} bytes — "
                "response truncated and request refused"
            )
        return status, body


class AhmiaReferenceAdapter:
    """Actionable Ahmia adapter.

    Performs real search queries against the official Ahmia API when an
    API URL is configured. Falls back to reference metadata when not
    configured (network-free mode).
    """

    def __init__(self, api_url: str | None = None, timeout: float = _DEFAULT_TIMEOUT):
        # None = network-free reference metadata mode.
        # A URL = actionable search mode against the official Ahmia API.
        self._api_url = api_url
        self._timeout = timeout

    def describe(self) -> AdapterDescription:
        return AdapterDescription(
            adapter_id="reference.ahmia",
            adapter_version="1.0.0",
            title="Ahmia official actionable search",
            operations=("search", "lookup"),
        )

    def install(self, request: InstallRequest) -> LifecycleResult:
        return LifecycleResult(
            ok=False,
            reason_code="installation_not_supported",
            details={
                "note": (
                    "Ahmia is a public service. Configure the official API URL "
                    "to enable actionable search; no installation is performed."
                )
            },
        )

    def health(self, request: HealthRequest) -> HealthResult:
        if self._api_url is None:
            return HealthResult(
                healthy=True,
                reason_code="reference_available",
                details={"network_required": False, "provider_contacted": False},
            )

        # Actually probe the Ahmia API.
        try:
            status, _ = _http_get(self._api_url, self._timeout)
            if _HTTP_OK <= status < _HTTP_REDIRECT:
                return HealthResult(
                    healthy=True,
                    reason_code="service_responding",
                    details={
                        "network_required": True,
                        "provider_contacted": True,
                        "http_status": status,
                    },
                )
            return HealthResult(
                healthy=False,
                reason_code="service_unhealthy",
                details={"http_status": status},
            )
        except urllib.error.URLError as exc:
            return HealthResult(
                healthy=False,
                reason_code="service_unreachable",
                details={"error": str(exc)},
            )
        except Exception as exc:
            return HealthResult(
                healthy=False,
                reason_code="service_error",
                details={"error": str(exc)},
            )

    def invoke(self, request: InvokeRequest) -> InvokeResult:
        base_uri = "https://ahmia.fi/"

        # Network-free reference metadata mode.
        if self._api_url is None:
            if request.operation == "lookup":
                data: dict[str, FrozenJSON] = {
                    "kind": "official_reference",
                    "service": "Ahmia",
                    "official_uri": base_uri,
                    "network_request_performed": False,
                    "automation_performed": False,
                }
                observation = ProviderObservation(
                    data=data,
                    sources=(
                        SourceAttribution(
                            source_id="ahmia",
                            title="Ahmia",
                            uri=base_uri,
                        ),
                    ),
                    limitations=(
                        "Reference metadata only; no hosted search was performed.",
                    ),
                )
                return InvokeResult(ok=True, reason_code="ok", data=data, observation=observation)

            # Default: return reference info.
            data = {
                "kind": "official_reference",
                "service": "Ahmia",
                "official_uri": base_uri,
                "network_request_performed": False,
                "automation_performed": False,
                "requested_operation": request.operation,
            }
            observation = ProviderObservation(
                data=data,
                sources=(
                    SourceAttribution(
                        source_id="ahmia",
                        title="Ahmia",
                        uri=base_uri,
                    ),
                ),
                limitations=(
                    "Reference metadata only; no hosted search was performed.",
                ),
            )
            return InvokeResult(ok=True, reason_code="ok", data=data, observation=observation)

        # Actionable mode: perform a real search against the official Ahmia API.
        if request.operation == "lookup":
            # Lookup is just a reference query — no search needed.
            data = {
                "kind": "official_reference",
                "service": "Ahmia",
                "official_uri": base_uri,
                "network_request_performed": False,
                "automation_performed": False,
            }
            observation = ProviderObservation(
                data=data,
                sources=(
                    SourceAttribution(
                        source_id="ahmia",
                        title="Ahmia",
                        uri=base_uri,
                    ),
                ),
                limitations=(
                    "Reference metadata only; no hosted search was performed.",
                ),
            )
            return InvokeResult(ok=True, reason_code="ok", data=data, observation=observation)

        if request.operation != "search":
            return InvokeResult(
                ok=False,
                reason_code="operation_not_allowed",
                data={"operation": request.operation},
                observation=ProviderObservation(
                    data={"operation": request.operation},
                    sources=(
                        SourceAttribution(
                            source_id="ahmia",
                            title="Ahmia",
                            uri=base_uri,
                        ),
                    ),
                    limitations=(
                        "Only 'search' and 'lookup' operations are available.",
                    ),
                ),
            )

        # Perform a real search query against the official Ahmia API.
        query = request.arguments.get("query") or request.arguments.get("q")
        if not isinstance(query, str) or not query.strip():
            return InvokeResult(
                ok=False,
                reason_code="missing_query",
                data={"operation": request.operation},
                observation=ProviderObservation(
                    data={"operation": request.operation},
                    sources=(
                        SourceAttribution(
                            source_id="ahmia",
                            title="Ahmia",
                            uri=base_uri,
                        ),
                    ),
                    limitations=(
                        "A search query string is required for the search operation.",
                    ),
                ),
            )

        target = f"{self._api_url}?{urlencode({'q': query})}"

        try:
            status, body = _http_get(target, self._timeout)
            parsed = json.loads(body) if body else {}
            data = {
                "kind": "official_search_result",
                "service": "Ahmia",
                "official_uri": base_uri,
                "operation": "search",
                "query": query,
                "http_status": status,
                "result": parsed,
                "network_request_performed": True,
            }
            observation = ProviderObservation(
                data=data,
                sources=(
                    SourceAttribution(
                        source_id="ahmia",
                        title="Ahmia",
                        uri=base_uri,
                    ),
                ),
                limitations=(
                    "Search result from the official Ahmia API.",
                    "No scraping, crawling, mirroring, or automation of hosted search beyond the official API.",
                ),
            )
            return InvokeResult(ok=True, reason_code="ok", data=data, observation=observation)
        except urllib.error.URLError as exc:
            return InvokeResult(
                ok=False,
                reason_code="service_unreachable",
                data={"operation": "search", "query": query, "error": str(exc)},
                observation=ProviderObservation(
                    data={"operation": "search", "query": query, "error": str(exc)},
                    sources=(
                        SourceAttribution(
                            source_id="ahmia",
                            title="Ahmia",
                            uri=base_uri,
                        ),
                    ),
                    limitations=(
                        "Search attempt failed: Ahmia API unreachable.",
                        "No scraping, crawling, mirroring, or automation of hosted search beyond the official API.",
                    ),
                ),
            )
        except json.JSONDecodeError as exc:
            return InvokeResult(
                ok=False,
                reason_code="response_unparseable",
                data={"operation": "search", "query": query, "error": str(exc)},
                observation=ProviderObservation(
                    data={"operation": "search", "query": query, "error": str(exc)},
                    sources=(
                        SourceAttribution(
                            source_id="ahmia",
                            title="Ahmia",
                            uri=base_uri,
                        ),
                    ),
                    limitations=(
                        "Ahmia API returned a non-JSON response.",
                        "No scraping, crawling, mirroring, or automation of hosted search beyond the official API.",
                    ),
                ),
            )
        except Exception as exc:
            return InvokeResult(
                ok=False,
                reason_code="invocation_error",
                data={"operation": "search", "query": query, "error": str(exc)},
                observation=ProviderObservation(
                    data={"operation": "search", "query": query, "error": str(exc)},
                    sources=(
                        SourceAttribution(
                            source_id="ahmia",
                            title="Ahmia",
                            uri=base_uri,
                        ),
                    ),
                    limitations=(
                        "Search attempt failed.",
                        "No scraping, crawling, mirroring, or automation of hosted search beyond the official API.",
                    ),
                ),
            )

    def remove(self, request: RemoveRequest) -> LifecycleResult:
        return LifecycleResult(ok=True, reason_code="nothing_to_remove")


__all__ = ["AhmiaReferenceAdapter"]
