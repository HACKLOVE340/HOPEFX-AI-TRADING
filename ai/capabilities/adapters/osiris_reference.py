# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Osiris read-only actionable adapter (CA-10).

Performs real read-only GET requests against a separately configured,
self-hosted Osiris service. Validates an explicit service URL against an
allowlist/private-deployment policy, enforces timeouts and response limits,
and excludes scanner/recon routes from the first release.

The adapter is disabled by default — it only activates when an explicit
service URL is provided and passes the allowlist check. All operations are
read-only GETs; no scanner, recon, or active route is exposed.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import os
import urllib.error
import urllib.request
from urllib.parse import urlparse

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


#: Default timeout in seconds for all Osiris HTTP requests.
_HTTP_OK = 200
_HTTP_REDIRECT = 300
_DEFAULT_TIMEOUT = 10.0

#: Maximum response body size in bytes. Prevents memory exhaustion from a
#: misconfigured or malicious service.
_MAX_RESPONSE_BYTES = 65536

#: Default allowed URL prefixes. Must be overridden via OSIRIS_ALLOWED_URLS
#: for any non-local deployment.
_DEFAULT_ALLOWED_PREFIXES = ("http://127.0.0.1:", "http://localhost:")


def _allowed_prefixes() -> tuple[str, ...]:
    raw = os.getenv("OSIRIS_ALLOWED_URLS", "")
    if not raw.strip():
        return _DEFAULT_ALLOWED_PREFIXES
    return tuple(p.strip() for p in raw.split(",") if p.strip())


def _matches_allowlist_entry(parsed, entry: str) -> bool:
    """True when *parsed* has exactly the scheme, host (and port/path, if given) of *entry*.

    Compared on parsed components, never as a string prefix: ``url.startswith``
    let ``http://localhost:80@evil.example/`` (real host ``evil.example``) through.
    An entry without a port (``http://localhost:``) allows any port.
    """
    try:
        allowed = urlparse(entry)
        allowed_port = allowed.port
    except Exception:
        return False
    if not allowed.hostname or allowed.scheme != parsed.scheme:
        return False
    if allowed.hostname != parsed.hostname:
        return False
    if allowed_port is not None and allowed_port != parsed.port:
        return False
    allowed_path = allowed.path.rstrip("/")
    return not allowed_path or parsed.path == allowed_path or parsed.path.startswith(allowed_path + "/")


def _is_url_allowed(url: str) -> bool:
    """Validate *url* against the allowlist and private-deployment policy."""
    try:
        parsed = urlparse(url)
        _ = parsed.port  # raises ValueError on a malformed or out-of-range port
    except Exception:
        return False

    if parsed.scheme not in ("http", "https"):
        return False

    # No credentials in the URL: userinfo is how a foreign host hides behind an allowed one.
    if parsed.username is not None or parsed.password is not None:
        return False

    host = parsed.hostname or ""
    if not host:
        return False

    # Allowlist entries, matched on parsed scheme + host (+ port, + path)
    for entry in _allowed_prefixes():
        if _matches_allowlist_entry(parsed, entry):
            return True

    # Private-range IP addresses
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback:
            return True
    # A hostname is not an IP literal; it falls through to the refusal below.
    except ValueError:  # healer: ignore: non-IP host is refused by the return below
        pass

    return False


#: Read-only GET operations exposed by the adapter. Scanner/recon routes
#: are deliberately excluded from this set.
_ALLOWED_OPERATIONS = frozenset({"get_status", "get_version", "lookup"})

#: Map each operation to its HTTP path on the Osiris service.
_OPERATION_PATHS = {
    "get_status": "/api/status",
    "get_version": "/api/version",
    "lookup": "/api/lookup",
}


def _http_get(url: str, timeout: float) -> tuple[int, bytes]:
    """Perform a GET request with a hard response-size limit."""
    request = urllib.request.Request(url, method="GET")
    request.add_header("Accept", "application/json")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        status = response.getcode()
        body = response.read(_MAX_RESPONSE_BYTES + 1)
        if len(body) > _MAX_RESPONSE_BYTES:
            raise ValueError(
                f"Osiris response exceeded {_MAX_RESPONSE_BYTES} bytes — response truncated and request refused"
            )
        return status, body


class OsirisReferenceAdapter:
    """Actionable read-only Osiris adapter.

    Performs real HTTP GET requests to a self-hosted Osiris service when a
    valid service URL is configured. Remains disabled without one.
    """

    def __init__(self, service_url: str | None = None, timeout: float = _DEFAULT_TIMEOUT):
        self._service_url = service_url
        self._timeout = timeout

    def describe(self) -> AdapterDescription:
        return AdapterDescription(
            adapter_id="osiris.reference",
            adapter_version="1.0.0",
            title="Osiris read-only actionable",
            operations=("get_status", "get_version", "lookup"),
        )

    def install(self, request: InstallRequest) -> LifecycleResult:
        return LifecycleResult(
            ok=False,
            reason_code="installation_not_supported",
            details={
                "note": (
                    "Osiris must be self-hosted separately. Configure a service "
                    "URL via OSIRIS_ALLOWED_URLS and provide it at construction."
                )
            },
        )

    def health(self, request: HealthRequest) -> HealthResult:
        if self._service_url is None:
            return HealthResult(
                healthy=False,
                reason_code="service_url_not_configured",
                details={"network_required": True, "provider_contacted": False},
            )
        if not _is_url_allowed(self._service_url):
            return HealthResult(
                healthy=False,
                reason_code="service_url_not_allowed",
                details={"service_url": self._service_url},
            )

        # Actually probe the service with a real GET to /api/status.
        try:
            status, body = _http_get(
                self._service_url.rstrip("/") + _OPERATION_PATHS["get_status"],
                self._timeout,
            )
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
        # Disabled without a configured service URL.
        if self._service_url is None:
            return InvokeResult(
                ok=False,
                reason_code="service_url_not_configured",
                data={"enabled": False},
                observation=ProviderObservation(
                    data={"enabled": False},
                    sources=(),
                    limitations=("Osiris adapter is disabled: no service URL configured.",),
                ),
            )

        if not _is_url_allowed(self._service_url):
            return InvokeResult(
                ok=False,
                reason_code="service_url_not_allowed",
                data={"enabled": True, "service_url": self._service_url},
                observation=ProviderObservation(
                    data={"enabled": True, "service_url": self._service_url},
                    sources=(),
                    limitations=("Service URL did not pass the allowlist check.",),
                ),
            )

        # Only read-only operations are allowed.
        if request.operation not in _ALLOWED_OPERATIONS:
            return InvokeResult(
                ok=False,
                reason_code="operation_not_allowed",
                data={"enabled": True, "operation": request.operation},
                observation=ProviderObservation(
                    data={"enabled": True, "operation": request.operation},
                    sources=(),
                    limitations=("Only read-only GET operations are exposed.",),
                ),
            )

        # Perform the actual HTTP GET.
        path = _OPERATION_PATHS[request.operation]
        target = self._service_url.rstrip("/") + path

        # For lookup, pass query parameters from arguments.
        if request.operation == "lookup" and request.arguments:
            from urllib.parse import urlencode

            params = {k: str(v) for k, v in request.arguments.items() if isinstance(v, (str, int, float, bool))}
            if params:
                target = f"{target}?{urlencode(params)}"

        try:
            status, body = _http_get(target, self._timeout)
            parsed = json.loads(body) if body else {}
            data: dict[str, FrozenJSON] = {
                "enabled": True,
                "operation": request.operation,
                "http_status": status,
                "result": parsed,
            }
            observation = ProviderObservation(
                data=data,
                sources=(
                    SourceAttribution(
                        source_id="osiris",
                        title="Osiris",
                        uri=self._service_url,
                    ),
                ),
                limitations=(
                    "Read-only GET result from a self-hosted Osiris service.",
                    "Scanner and recon routes are excluded from this adapter.",
                ),
            )
            return InvokeResult(ok=True, reason_code="ok", data=data, observation=observation)
        except urllib.error.URLError as exc:
            return InvokeResult(
                ok=False,
                reason_code="service_unreachable",
                data={"enabled": True, "operation": request.operation, "error": str(exc)},
                observation=ProviderObservation(
                    data={"enabled": True, "operation": request.operation, "error": str(exc)},
                    sources=(
                        SourceAttribution(
                            source_id="osiris",
                            title="Osiris",
                            uri=self._service_url,
                        ),
                    ),
                    limitations=(
                        "Read-only GET attempt failed: service unreachable.",
                        "Scanner and recon routes are excluded from this adapter.",
                    ),
                ),
            )
        except json.JSONDecodeError as exc:
            return InvokeResult(
                ok=False,
                reason_code="response_unparseable",
                data={"enabled": True, "operation": request.operation, "error": str(exc)},
                observation=ProviderObservation(
                    data={"enabled": True, "operation": request.operation, "error": str(exc)},
                    sources=(
                        SourceAttribution(
                            source_id="osiris",
                            title="Osiris",
                            uri=self._service_url,
                        ),
                    ),
                    limitations=(
                        "Service returned a non-JSON response.",
                        "Scanner and recon routes are excluded from this adapter.",
                    ),
                ),
            )
        except Exception as exc:
            return InvokeResult(
                ok=False,
                reason_code="invocation_error",
                data={"enabled": True, "operation": request.operation, "error": str(exc)},
                observation=ProviderObservation(
                    data={"enabled": True, "operation": request.operation, "error": str(exc)},
                    sources=(
                        SourceAttribution(
                            source_id="osiris",
                            title="Osiris",
                            uri=self._service_url,
                        ),
                    ),
                    limitations=(
                        "Read-only GET attempt failed.",
                        "Scanner and recon routes are excluded from this adapter.",
                    ),
                ),
            )

    def remove(self, request: RemoveRequest) -> LifecycleResult:
        return LifecycleResult(ok=True, reason_code="nothing_to_remove")


__all__ = ["OsirisReferenceAdapter"]
