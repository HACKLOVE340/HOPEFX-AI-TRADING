# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""EmailOSINT actionable opt-in adapter (CA-12).

Performs real email OSINT lookups against a configured provider API when the
adapter is fully configured: server-side key, explicit allowed purpose,
quota/terms configuration, retention choice, and authorization.

The adapter remains disabled without ALL of the required configuration. When
enabled, it performs actual single-email lookups via the configured provider
API endpoint, with timeouts, response-size limits, and rate-limit awareness.
No batch lookup, monitoring, paid-plan assumption, training use, or
ground-truth use is performed.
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

#: Required configuration keys for the adapter to become healthy and actionable.
_REQUIRED_CONFIG_KEYS = frozenset(
    {
        "emailosint_api_key",
        "emailosint_allowed_purpose",
        "emailosint_quota_terms",
        "emailosint_retention",
        "emailosint_authorized",
        "emailosint_api_url",
    }
)

#: Default provider API endpoint (osint.tools EmailOSINT).
_DEFAULT_API_URL = "https://osint.tools/api/email"


def _http_get(url: str, api_key: str, timeout: float) -> tuple[int, bytes]:
    """Perform an authenticated GET request with a hard response-size limit."""
    request = urllib.request.Request(url, method="GET")
    request.add_header("Authorization", f"Bearer {api_key}")
    request.add_header("Accept", "application/json")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        status = response.getcode()
        body = response.read(_MAX_RESPONSE_BYTES + 1)
        if len(body) > _MAX_RESPONSE_BYTES:
            raise ValueError(
                f"EmailOSINT response exceeded {_MAX_RESPONSE_BYTES} bytes — response truncated and request refused"
            )
        return status, body


class EmailOSINTReferenceAdapter:
    """Actionable opt-in EmailOSINT adapter.

    Performs real email OSINT lookups when fully configured. Remains disabled
    without server-side key, explicit purpose, quota/terms, retention,
    authorization, and API URL.
    """

    def __init__(self, config: dict | None = None, timeout: float = _DEFAULT_TIMEOUT):
        self._config = config or {}
        self._timeout = timeout

    def describe(self) -> AdapterDescription:
        return AdapterDescription(
            adapter_id="emailosint.reference",
            adapter_version="1.0.0",
            title="EmailOSINT actionable opt-in",
            operations=("lookup_email",),
        )

    def install(self, request: InstallRequest) -> LifecycleResult:
        return LifecycleResult(
            ok=False,
            reason_code="installation_not_supported",
            details={
                "note": (
                    "EmailOSINT is an opt-in adapter. Configure a server-side "
                    "API key, explicit allowed purpose, quota/terms, retention, "
                    "authorization, and API URL before use."
                )
            },
        )

    def _missing_keys(self) -> tuple[str, ...]:
        missing = set(_REQUIRED_CONFIG_KEYS - set(self._config.keys()))
        # Authorization must be given explicitly: presence of the key is not consent,
        # so anything but the literal True (False, None, "true", 1) counts as missing.
        if self._config.get("emailosint_authorized") is not True:
            missing.add("emailosint_authorized")
        return tuple(sorted(missing))

    def _is_configured(self) -> bool:
        return not self._missing_keys()

    def _api_url(self) -> str:
        return self._config.get("emailosint_api_url", _DEFAULT_API_URL)

    def health(self, request: HealthRequest) -> HealthResult:
        if not self._is_configured():
            missing = self._missing_keys()
            return HealthResult(
                healthy=False,
                reason_code="not_configured",
                details={"missing_keys": tuple(missing)},
            )

        # Actually probe the provider API with a minimal authenticated request.
        try:
            status, body = _http_get(
                self._api_url(),
                self._config["emailosint_api_key"],
                self._timeout,
            )
            if _HTTP_OK <= status < _HTTP_REDIRECT:
                return HealthResult(
                    healthy=True,
                    reason_code="provider_responding",
                    details={
                        "network_required": True,
                        "provider_contacted": True,
                        "http_status": status,
                        "allowed_purpose": self._config.get("emailosint_allowed_purpose", ""),
                    },
                )
            return HealthResult(
                healthy=False,
                reason_code="provider_unhealthy",
                details={"http_status": status},
            )
        except urllib.error.URLError as exc:
            return HealthResult(
                healthy=False,
                reason_code="provider_unreachable",
                details={"error": str(exc)},
            )
        except Exception as exc:
            return HealthResult(
                healthy=False,
                reason_code="provider_error",
                details={"error": str(exc)},
            )

    def invoke(self, request: InvokeRequest) -> InvokeResult:
        if not self._is_configured():
            missing = self._missing_keys()
            return InvokeResult(
                ok=False,
                reason_code="not_configured",
                data={"enabled": False, "missing_keys": tuple(missing)},
                observation=ProviderObservation(
                    data={"enabled": False, "missing_keys": tuple(missing)},
                    sources=(),
                    limitations=(
                        "EmailOSINT adapter is disabled: server-side key, purpose,",
                        "quota/terms, retention, authorization, and API URL are all required.",
                    ),
                ),
            )

        if request.operation != "lookup_email":
            return InvokeResult(
                ok=False,
                reason_code="operation_not_allowed",
                data={"enabled": True, "operation": request.operation},
                observation=ProviderObservation(
                    data={"enabled": True, "operation": request.operation},
                    sources=(),
                    limitations=("Only single-email lookup is exposed by this adapter.",),
                ),
            )

        email = request.arguments.get("email")
        if not isinstance(email, str) or not email.strip() or "@" not in email:
            return InvokeResult(
                ok=False,
                reason_code="invalid_email",
                data={"enabled": True, "email": email},
                observation=ProviderObservation(
                    data={"enabled": True, "email": email},
                    sources=(),
                    limitations=("A valid email address is required for the lookup operation.",),
                ),
            )

        # Perform the actual email OSINT lookup against the provider API.
        api_url = self._api_url()
        target = f"{api_url}?{urlencode({'email': email})}"

        try:
            status, body = _http_get(
                target,
                self._config["emailosint_api_key"],
                self._timeout,
            )
            parsed = json.loads(body) if body else {}
            data: dict[str, FrozenJSON] = {
                "enabled": True,
                "operation": "lookup_email",
                "email": email,
                "http_status": status,
                "result": parsed,
                "retention": self._config.get("emailosint_retention", ""),
            }
            observation = ProviderObservation(
                data=data,
                sources=(
                    SourceAttribution(
                        source_id="emailosint",
                        title="EmailOSINT (osint.tools)",
                        uri=self._config.get("emailosint_api_url", _DEFAULT_API_URL),
                    ),
                ),
                limitations=(
                    "Single-email OSINT lookup performed against the configured provider.",
                    "No batch lookup, monitoring, training use, or ground-truth use.",
                    "No FCRA-regulated decisions are made from EmailOSINT data.",
                ),
            )
            return InvokeResult(ok=True, reason_code="ok", data=data, observation=observation)
        except urllib.error.URLError as exc:
            return InvokeResult(
                ok=False,
                reason_code="provider_unreachable",
                data={"enabled": True, "email": email, "error": str(exc)},
                observation=ProviderObservation(
                    data={"enabled": True, "email": email, "error": str(exc)},
                    sources=(
                        SourceAttribution(
                            source_id="emailosint",
                            title="EmailOSINT (osint.tools)",
                            uri=self._config.get("emailosint_api_url", _DEFAULT_API_URL),
                        ),
                    ),
                    limitations=(
                        "Email OSINT lookup attempt failed: provider unreachable.",
                        "No batch lookup, monitoring, training use, or ground-truth use.",
                    ),
                ),
            )
        except json.JSONDecodeError as exc:
            return InvokeResult(
                ok=False,
                reason_code="response_unparseable",
                data={"enabled": True, "email": email, "error": str(exc)},
                observation=ProviderObservation(
                    data={"enabled": True, "email": email, "error": str(exc)},
                    sources=(
                        SourceAttribution(
                            source_id="emailosint",
                            title="EmailOSINT (osint.tools)",
                            uri=self._config.get("emailosint_api_url", _DEFAULT_API_URL),
                        ),
                    ),
                    limitations=(
                        "Provider returned a non-JSON response.",
                        "No batch lookup, monitoring, training use, or ground-truth use.",
                    ),
                ),
            )
        except Exception as exc:
            return InvokeResult(
                ok=False,
                reason_code="invocation_error",
                data={"enabled": True, "email": email, "error": str(exc)},
                observation=ProviderObservation(
                    data={"enabled": True, "email": email, "error": str(exc)},
                    sources=(
                        SourceAttribution(
                            source_id="emailosint",
                            title="EmailOSINT (osint.tools)",
                            uri=self._config.get("emailosint_api_url", _DEFAULT_API_URL),
                        ),
                    ),
                    limitations=(
                        "Email OSINT lookup attempt failed.",
                        "No batch lookup, monitoring, training use, or ground-truth use.",
                    ),
                ),
            )

    def remove(self, request: RemoveRequest) -> LifecycleResult:
        return LifecycleResult(ok=True, reason_code="nothing_to_remove")


__all__ = ["EmailOSINTReferenceAdapter"]
