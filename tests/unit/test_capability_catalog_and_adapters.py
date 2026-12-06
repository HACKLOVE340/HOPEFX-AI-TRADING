# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
Tests for CA-09 (catalog inventory), CA-10 (Osiris adapter),
CA-11 (Ahmia adapter), and CA-12 (EmailOSINT adapter).

CA-09: the full upstream inventory is represented as auditable metadata.
CA-10: Osiris performs real read-only GET requests to a self-hosted service,
       validates service URLs against an allowlist, and excludes scanner/recon.
CA-11: Ahmia performs real search queries against the official API when
       configured, and falls back to reference metadata when not.
CA-12: EmailOSINT is an opt-in adapter that performs real email lookups
       when fully configured, and remains disabled without all required keys.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from ai.capabilities.catalog import CATALOG, search_catalog
from ai.capabilities.contracts import HealthRequest, InvokeRequest, InstallRequest
from ai.capabilities.adapters.osiris_reference import (
    OsirisReferenceAdapter,
    _is_url_allowed,
)
from ai.capabilities.adapters.emailosint_reference import (
    EmailOSINTReferenceAdapter,
    _REQUIRED_CONFIG_KEYS,
)
from ai.capabilities.adapters.ahmia_reference import AhmiaReferenceAdapter


pytestmark = pytest.mark.unit


# ── CA-09: Catalog inventory ────────────────────────────────────────────────


class TestCatalogInventory:
    """CA-09: Full upstream inventory as auditable metadata."""

    def test_catalog_is_non_empty(self):
        assert len(CATALOG) >= 4, "catalog must contain the reviewed upstream inventory"

    def test_every_entry_has_auditable_metadata(self):
        """Every entry must carry source, attribution, license, and review state."""
        for entry in CATALOG:
            assert entry.adapter_id, f"entry missing adapter_id: {entry}"
            assert entry.title, f"entry missing title: {entry}"
            assert entry.official_uri, f"entry missing official_uri: {entry}"
            assert entry.attribution, f"entry missing attribution: {entry}"
            assert entry.review_state, f"entry missing review_state: {entry}"
            assert entry.license_terms, f"entry missing license_terms: {entry}"

    def test_catalog_import_has_no_side_effects(self):
        """Importing the catalog must not execute an installer or network call."""
        assert not any(entry.install_side_effect for entry in CATALOG), (
            "no catalog entry may have an install side effect"
        )

    def test_ahmia_entry_is_reviewed_reference_only(self):
        ahmia = next(e for e in CATALOG if e.adapter_id == "reference.ahmia")
        assert ahmia.kind == "reference"
        assert ahmia.review_state == "reviewed_reference_only"

    def test_osiris_entry_is_review_required(self):
        osiris = next(e for e in CATALOG if e.adapter_id == "osiris.reference")
        assert osiris.kind == "active_tool"
        assert osiris.review_state == "review_required"

    def test_emailosint_entry_is_review_required(self):
        eos = next(e for e in CATALOG if e.adapter_id == "emailosint.reference")
        assert eos.kind == "email"
        assert eos.review_state == "review_required"

    def test_search_returns_all_when_empty(self):
        assert search_catalog("") == CATALOG

    def test_search_filters_by_query(self):
        results = search_catalog("ahmia")
        assert len(results) == 1
        assert results[0].adapter_id == "reference.ahmia"

    def test_search_filters_by_kind(self):
        results = search_catalog("active_tool")
        assert len(results) >= 2


# ── CA-10: Osiris adapter ──────────────────────────────────────────────────


class TestOsirisAdapter:
    """CA-10: Osiris actionable read-only adapter."""

    def test_disabled_without_service_url(self):
        adapter = OsirisReferenceAdapter()
        result = adapter.health(HealthRequest())
        assert not result.healthy
        assert result.reason_code == "service_url_not_configured"

    def test_health_makes_real_http_request(self, monkeypatch):
        """Health must actually probe the service with a real GET."""
        monkeypatch.setenv("OSIRIS_ALLOWED_URLS", "http://127.0.0.1:8080")
        adapter = OsirisReferenceAdapter(service_url="http://127.0.0.1:8080")

        with patch(
            "ai.capabilities.adapters.osiris_reference._http_get", return_value=(200, b'{"status":"ok"}')
        ) as mock_get:
            result = adapter.health(HealthRequest())
            mock_get.assert_called_once()
            assert result.healthy
            assert result.reason_code == "service_responding"
            assert result.details["provider_contacted"] is True

    def test_health_fails_on_unreachable_service(self, monkeypatch):
        import urllib.error

        monkeypatch.setenv("OSIRIS_ALLOWED_URLS", "http://127.0.0.1:8080")
        adapter = OsirisReferenceAdapter(service_url="http://127.0.0.1:8080")

        with patch(
            "ai.capabilities.adapters.osiris_reference._http_get",
            side_effect=urllib.error.URLError("connection refused"),
        ):
            result = adapter.health(HealthRequest())
            assert not result.healthy
            assert result.reason_code == "service_unreachable"

    def test_health_fails_with_disallowed_url(self, monkeypatch):
        monkeypatch.setenv("OSIRIS_ALLOWED_URLS", "http://127.0.0.1:8080")
        adapter = OsirisReferenceAdapter(service_url="http://evil.com:8080")
        result = adapter.health(HealthRequest())
        assert not result.healthy
        assert result.reason_code == "service_url_not_allowed"

    def test_invoke_disabled_without_url(self):
        adapter = OsirisReferenceAdapter()
        result = adapter.invoke(InvokeRequest(operation="get_status"))
        assert not result.ok
        assert result.reason_code == "service_url_not_configured"

    def test_invoke_rejects_scanner_routes(self, monkeypatch):
        monkeypatch.setenv("OSIRIS_ALLOWED_URLS", "http://127.0.0.1:8080")
        adapter = OsirisReferenceAdapter(service_url="http://127.0.0.1:8080")
        result = adapter.invoke(InvokeRequest(operation="scan"))
        assert not result.ok
        assert result.reason_code == "operation_not_allowed"

    def test_invoke_performs_real_get(self, monkeypatch):
        """Invoke must actually perform a real HTTP GET to the service."""
        monkeypatch.setenv("OSIRIS_ALLOWED_URLS", "http://127.0.0.1:8080")
        adapter = OsirisReferenceAdapter(service_url="http://127.0.0.1:8080")

        with patch(
            "ai.capabilities.adapters.osiris_reference._http_get",
            return_value=(200, b'{"version":"1.0","status":"ok"}'),
        ) as mock_get:
            result = adapter.invoke(InvokeRequest(operation="get_version"))
            mock_get.assert_called_once()
            assert result.ok
            assert result.data["http_status"] == 200
            assert result.data["result"]["version"] == "1.0"

    def test_invoke_handles_network_error(self, monkeypatch):
        import urllib.error

        monkeypatch.setenv("OSIRIS_ALLOWED_URLS", "http://127.0.0.1:8080")
        adapter = OsirisReferenceAdapter(service_url="http://127.0.0.1:8080")

        with patch(
            "ai.capabilities.adapters.osiris_reference._http_get",
            side_effect=urllib.error.URLError("timeout"),
        ):
            result = adapter.invoke(InvokeRequest(operation="get_status"))
            assert not result.ok
            assert result.reason_code == "service_unreachable"

    def test_url_allowlist_rejects_non_http(self):
        assert not _is_url_allowed("ftp://127.0.0.1:8080")
        assert not _is_url_allowed("file:///etc/passwd")

    def test_url_allowlist_rejects_empty_host(self):
        assert not _is_url_allowed("http:///path")

    def test_install_is_not_supported(self):
        adapter = OsirisReferenceAdapter()
        result = adapter.install(InstallRequest())
        assert not result.ok
        assert result.reason_code == "installation_not_supported"


# ── CA-11: Ahmia adapter ───────────────────────────────────────────────────


class TestAhmiaAdapter:
    """CA-11: Ahmia actionable adapter."""

    def test_reference_mode_is_network_free(self):
        adapter = AhmiaReferenceAdapter()
        result = adapter.health(HealthRequest())
        assert result.healthy
        assert result.reason_code == "reference_available"
        assert result.details["provider_contacted"] is False

    def test_reference_lookup_returns_metadata(self):
        adapter = AhmiaReferenceAdapter()
        result = adapter.invoke(InvokeRequest(operation="lookup"))
        assert result.ok
        assert result.data["network_request_performed"] is False

    def test_search_makes_real_http_request(self):
        """When configured with an API URL, search must actually query Ahmia."""
        adapter = AhmiaReferenceAdapter(api_url="https://ahmia.fi/api/search/")

        with patch(
            "ai.capabilities.adapters.ahmia_reference._http_get",
            return_value=(200, b'{"results":[{"title":"test"}]}'),
        ) as mock_get:
            result = adapter.invoke(InvokeRequest(operation="search", arguments={"query": "test"}))
            mock_get.assert_called_once()
            assert result.ok
            assert result.data["network_request_performed"] is True
            assert result.data["result"]["results"] == ({"title": "test"},)

    def test_search_rejects_missing_query(self):
        adapter = AhmiaReferenceAdapter(api_url="https://ahmia.fi/api/search/")
        result = adapter.invoke(InvokeRequest(operation="search", arguments={}))
        assert not result.ok
        assert result.reason_code == "missing_query"

    def test_search_handles_network_error(self):
        import urllib.error

        adapter = AhmiaReferenceAdapter(api_url="https://ahmia.fi/api/search/")
        with patch(
            "ai.capabilities.adapters.ahmia_reference._http_get",
            side_effect=urllib.error.URLError("timeout"),
        ):
            result = adapter.invoke(InvokeRequest(operation="search", arguments={"query": "test"}))
            assert not result.ok
            assert result.reason_code == "service_unreachable"

    def test_health_probes_api_when_configured(self):
        adapter = AhmiaReferenceAdapter(api_url="https://ahmia.fi/api/search/")
        with patch(
            "ai.capabilities.adapters.ahmia_reference._http_get",
            return_value=(200, b"{}"),
        ) as mock_get:
            result = adapter.health(HealthRequest())
            mock_get.assert_called_once()
            assert result.healthy
            assert result.details["provider_contacted"] is True


# ── CA-12: EmailOSINT adapter ──────────────────────────────────────────────


class TestEmailOSINTAdapter:
    """CA-12: EmailOSINT actionable opt-in adapter."""

    def test_disabled_without_configuration(self):
        adapter = EmailOSINTReferenceAdapter()
        result = adapter.health(HealthRequest())
        assert not result.healthy
        assert result.reason_code == "not_configured"

    def test_invoke_disabled_without_configuration(self):
        adapter = EmailOSINTReferenceAdapter()
        result = adapter.invoke(InvokeRequest(operation="lookup_email"))
        assert not result.ok
        assert result.reason_code == "not_configured"

    def test_health_probes_provider_when_configured(self):
        """Health must actually probe the provider API when configured."""
        config = {**dict.fromkeys(_REQUIRED_CONFIG_KEYS, "test"), "emailosint_authorized": True}
        adapter = EmailOSINTReferenceAdapter(config=config)
        with patch(
            "ai.capabilities.adapters.emailosint_reference._http_get",
            return_value=(200, b'{"status":"ok"}'),
        ) as mock_get:
            result = adapter.health(HealthRequest())
            mock_get.assert_called_once()
            assert result.healthy
            assert result.details["provider_contacted"] is True

    def test_lookup_makes_real_http_request(self):
        """When configured, lookup must actually query the provider API."""
        config = {**dict.fromkeys(_REQUIRED_CONFIG_KEYS, "test"), "emailosint_authorized": True}
        config["emailosint_api_url"] = "https://osint.tools/api/email"
        adapter = EmailOSINTReferenceAdapter(config=config)

        with patch(
            "ai.capabilities.adapters.emailosint_reference._http_get",
            return_value=(200, b'{"email":"test@example.com","sources":["github"]}'),
        ) as mock_get:
            result = adapter.invoke(
                InvokeRequest(
                    operation="lookup_email",
                    arguments={"email": "test@example.com"},
                )
            )
            mock_get.assert_called_once()
            assert result.ok
            assert result.data["email"] == "test@example.com"
            assert result.data["result"]["sources"] == ("github",)
            assert result.data["retention"] == "test"

    def test_lookup_rejects_invalid_email(self):
        config = {**dict.fromkeys(_REQUIRED_CONFIG_KEYS, "test"), "emailosint_authorized": True}
        adapter = EmailOSINTReferenceAdapter(config=config)
        result = adapter.invoke(InvokeRequest(operation="lookup_email", arguments={"email": "not-an-email"}))
        assert not result.ok
        assert result.reason_code == "invalid_email"

    def test_lookup_handles_network_error(self):
        import urllib.error

        config = {**dict.fromkeys(_REQUIRED_CONFIG_KEYS, "test"), "emailosint_authorized": True}
        adapter = EmailOSINTReferenceAdapter(config=config)
        with patch(
            "ai.capabilities.adapters.emailosint_reference._http_get",
            side_effect=urllib.error.URLError("timeout"),
        ):
            result = adapter.invoke(
                InvokeRequest(
                    operation="lookup_email",
                    arguments={"email": "test@example.com"},
                )
            )
            assert not result.ok
            assert result.reason_code == "provider_unreachable"

    def test_missing_keys_are_reported(self):
        adapter = EmailOSINTReferenceAdapter(config={"emailosint_api_key": "x"})
        result = adapter.health(HealthRequest())
        assert not result.healthy
        missing = result.details.get("missing_keys", [])
        assert "emailosint_allowed_purpose" in missing
        assert "emailosint_authorized" in missing

    def test_install_is_not_supported(self):
        adapter = EmailOSINTReferenceAdapter()
        result = adapter.install(InstallRequest())
        assert not result.ok
        assert result.reason_code == "installation_not_supported"

    def test_rejects_non_lookup_operations(self):
        config = {**dict.fromkeys(_REQUIRED_CONFIG_KEYS, "test"), "emailosint_authorized": True}
        adapter = EmailOSINTReferenceAdapter(config=config)
        result = adapter.invoke(InvokeRequest(operation="batch_lookup"))
        assert not result.ok
        assert result.reason_code == "operation_not_allowed"
