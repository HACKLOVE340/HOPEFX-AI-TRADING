"""Edge paths of the Ahmia, EmailOSINT and Osiris reference adapters.

Complements ``test_capability_catalog_and_adapters.py``: the transport
function (``urllib.request.urlopen``) and each module's ``_http_get`` are
replaced, so no network is used. Covers health verdicts, operation gating,
the response-size cap and every error-to-reason-code mapping.
"""

from __future__ import annotations

import json
import urllib.error

import pytest

from ai.capabilities.adapters import ahmia_reference as ahmia
from ai.capabilities.adapters import emailosint_reference as emailosint
from ai.capabilities.adapters import osiris_reference as osiris
from ai.capabilities.contracts import HealthRequest, InstallRequest, InvokeRequest, RemoveRequest

pytestmark = pytest.mark.unit


class FakeResponse:
    def __init__(self, status=200, body=b"{}"):
        self._status, self._body = status, body
        self.read_arg = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def getcode(self):
        return self._status

    def read(self, n=-1):
        self.read_arg = n
        return self._body if n < 0 else self._body[:n]


@pytest.fixture
def urlopen(monkeypatch):
    """Install a fake ``urlopen``; returns a controller with ``.response`` / ``.calls``."""

    class Ctl:
        response = FakeResponse()
        exc = None
        calls: list = []

    ctl = Ctl()
    ctl.calls = []

    def fake(request, timeout=None):
        ctl.calls.append((request, timeout))
        if ctl.exc:
            raise ctl.exc
        return ctl.response

    monkeypatch.setattr("urllib.request.urlopen", fake)
    return ctl


def patch_get(monkeypatch, module, *, result=None, exc=None, with_key=False):
    seen = []

    def fake(*args):
        seen.append(args)
        if exc:
            raise exc
        return result

    monkeypatch.setattr(module, "_http_get", fake)
    return seen


# ── shared transport behaviour ──────────────────────────────────────────────


class TestHttpGet:
    def test_ahmia_sends_accept_header_and_limits_read(self, urlopen):
        urlopen.response = FakeResponse(200, b'{"a":1}')
        status, body = ahmia._http_get("https://ahmia.fi/api/search/?q=x", 3.0)
        assert (status, body) == (200, b'{"a":1}')
        request, timeout = urlopen.calls[0]
        assert request.get_header("Accept") == "application/json"
        assert request.get_method() == "GET"
        assert timeout == 3.0
        assert urlopen.response.read_arg == ahmia._MAX_RESPONSE_BYTES + 1

    @pytest.mark.parametrize("module", [ahmia, osiris])
    def test_oversized_body_is_refused(self, urlopen, module):
        urlopen.response = FakeResponse(200, b"x" * (module._MAX_RESPONSE_BYTES + 5))
        with pytest.raises(ValueError, match="exceeded"):
            module._http_get("http://127.0.0.1:1/", 1.0)

    def test_emailosint_sends_bearer_key_and_refuses_oversize(self, urlopen):
        urlopen.response = FakeResponse(200, b"{}")
        assert emailosint._http_get("https://x/api", "KEY", 2.0) == (200, b"{}")
        request, _ = urlopen.calls[0]
        assert request.get_header("Authorization") == "Bearer KEY"
        urlopen.response = FakeResponse(200, b"y" * (emailosint._MAX_RESPONSE_BYTES + 1))
        with pytest.raises(ValueError, match="exceeded"):
            emailosint._http_get("https://x/api", "KEY", 2.0)

    def test_osiris_get_returns_status_and_body(self, urlopen):
        urlopen.response = FakeResponse(204, b"")
        assert osiris._http_get("http://127.0.0.1:1/api/status", 1.0) == (204, b"")


# ── Ahmia ───────────────────────────────────────────────────────────────────

API = "https://ahmia.fi/api/search/"


class TestAhmia:
    def test_describe_install_remove(self):
        a = ahmia.AhmiaReferenceAdapter()
        d = a.describe()
        assert d.adapter_id == "reference.ahmia"
        assert tuple(d.operations) == ("search", "lookup")
        res = a.install(InstallRequest())
        assert res.ok is False and res.reason_code == "installation_not_supported"
        assert a.remove(RemoveRequest()).reason_code == "nothing_to_remove"

    def test_reference_mode_non_lookup_echoes_requested_operation(self):
        res = ahmia.AhmiaReferenceAdapter().invoke(InvokeRequest(operation="search", arguments={"query": "x"}))
        assert res.ok is True
        assert res.data["requested_operation"] == "search"
        assert res.data["network_request_performed"] is False
        assert res.observation.sources[0].source_id == "ahmia"

    def test_actionable_lookup_never_touches_the_network(self, monkeypatch):
        seen = patch_get(monkeypatch, ahmia, result=(200, b"{}"))
        res = ahmia.AhmiaReferenceAdapter(api_url=API).invoke(InvokeRequest(operation="lookup"))
        assert res.ok is True
        assert res.data["network_request_performed"] is False
        assert seen == []

    def test_unknown_operation_refused(self, monkeypatch):
        seen = patch_get(monkeypatch, ahmia, result=(200, b"{}"))
        res = ahmia.AhmiaReferenceAdapter(api_url=API).invoke(InvokeRequest(operation="crawl"))
        assert res.ok is False
        assert res.reason_code == "operation_not_allowed"
        assert seen == []

    def test_search_accepts_q_alias_and_encodes_query(self, monkeypatch):
        seen = patch_get(monkeypatch, ahmia, result=(200, b'{"hits": []}'))
        res = ahmia.AhmiaReferenceAdapter(api_url=API, timeout=4.0).invoke(
            InvokeRequest(operation="search", arguments={"q": "a b&c"})
        )
        assert res.ok is True
        assert seen == [(f"{API}?q=a+b%26c", 4.0)]
        assert res.data["query"] == "a b&c"
        assert res.data["http_status"] == 200

    def test_blank_query_is_missing(self, monkeypatch):
        seen = patch_get(monkeypatch, ahmia, result=(200, b"{}"))
        res = ahmia.AhmiaReferenceAdapter(api_url=API).invoke(
            InvokeRequest(operation="search", arguments={"query": "   "})
        )
        assert res.reason_code == "missing_query"
        assert seen == []

    def test_empty_body_parses_as_empty_object(self, monkeypatch):
        patch_get(monkeypatch, ahmia, result=(200, b""))
        res = ahmia.AhmiaReferenceAdapter(api_url=API).invoke(
            InvokeRequest(operation="search", arguments={"query": "x"})
        )
        assert res.ok is True
        assert dict(res.data["result"]) == {}

    def test_non_json_body_maps_to_unparseable(self, monkeypatch):
        patch_get(monkeypatch, ahmia, result=(200, b"<html>"))
        res = ahmia.AhmiaReferenceAdapter(api_url=API).invoke(
            InvokeRequest(operation="search", arguments={"query": "x"})
        )
        assert (res.ok, res.reason_code) == (False, "response_unparseable")

    def test_unexpected_error_maps_to_invocation_error(self, monkeypatch):
        patch_get(monkeypatch, ahmia, exc=ValueError("too big"))
        res = ahmia.AhmiaReferenceAdapter(api_url=API).invoke(
            InvokeRequest(operation="search", arguments={"query": "x"})
        )
        assert (res.ok, res.reason_code) == (False, "invocation_error")
        assert res.data["error"] == "too big"

    def test_health_http_error_statuses_and_exceptions(self, monkeypatch):
        a = ahmia.AhmiaReferenceAdapter(api_url=API)
        patch_get(monkeypatch, ahmia, result=(503, b""))
        r = a.health(HealthRequest())
        assert (r.healthy, r.reason_code, r.details["http_status"]) == (False, "service_unhealthy", 503)
        patch_get(monkeypatch, ahmia, result=(301, b""))
        assert a.health(HealthRequest()).reason_code == "service_unhealthy"
        patch_get(monkeypatch, ahmia, exc=urllib.error.URLError("dns"))
        assert a.health(HealthRequest()).reason_code == "service_unreachable"
        patch_get(monkeypatch, ahmia, exc=RuntimeError("weird"))
        r = a.health(HealthRequest())
        assert (r.reason_code, r.details["error"]) == ("service_error", "weird")


# ── EmailOSINT ──────────────────────────────────────────────────────────────

FULL = {
    "emailosint_api_key": "k-test",  # pragma: allowlist secret
    "emailosint_allowed_purpose": "fraud-review",
    "emailosint_quota_terms": "100/day",
    "emailosint_retention": "7d",
    "emailosint_authorized": True,
    "emailosint_api_url": "https://osint.example/api/email",
}


class TestEmailOsint:
    def test_describe_install_remove(self):
        a = emailosint.EmailOSINTReferenceAdapter()
        assert a.describe().adapter_id == "emailosint.reference"
        assert a.install(InstallRequest()).reason_code == "installation_not_supported"
        assert a.remove(RemoveRequest()).ok is True

    def test_health_lists_missing_keys_sorted(self):
        cfg = {k: v for k, v in FULL.items() if k not in ("emailosint_api_key", "emailosint_retention")}
        r = emailosint.EmailOSINTReferenceAdapter(cfg).health(HealthRequest())
        assert r.healthy is False and r.reason_code == "not_configured"
        assert tuple(r.details["missing_keys"]) == ("emailosint_api_key", "emailosint_retention")

    def test_health_ok_reports_purpose(self, monkeypatch):
        seen = patch_get(monkeypatch, emailosint, result=(200, b"{}"))
        r = emailosint.EmailOSINTReferenceAdapter(FULL, timeout=2.5).health(HealthRequest())
        assert r.healthy is True and r.reason_code == "provider_responding"
        assert r.details["allowed_purpose"] == "fraud-review"
        assert seen == [("https://osint.example/api/email", "k-test", 2.5)]

    def test_health_failure_mappings(self, monkeypatch):
        a = emailosint.EmailOSINTReferenceAdapter(FULL)
        patch_get(monkeypatch, emailosint, result=(500, b""))
        assert a.health(HealthRequest()).reason_code == "provider_unhealthy"
        patch_get(monkeypatch, emailosint, exc=urllib.error.URLError("refused"))
        assert a.health(HealthRequest()).reason_code == "provider_unreachable"
        patch_get(monkeypatch, emailosint, exc=RuntimeError("boom"))
        r = a.health(HealthRequest())
        assert (r.reason_code, r.details["error"]) == ("provider_error", "boom")

    def test_invoke_unconfigured_names_missing_keys(self):
        res = emailosint.EmailOSINTReferenceAdapter({}).invoke(
            InvokeRequest(operation="lookup_email", arguments={"email": "a@b.co"})
        )
        assert (res.ok, res.reason_code) == (False, "not_configured")
        assert len(res.data["missing_keys"]) == 6

    def test_unknown_operation_refused_without_network(self, monkeypatch):
        seen = patch_get(monkeypatch, emailosint, result=(200, b"{}"))
        res = emailosint.EmailOSINTReferenceAdapter(FULL).invoke(InvokeRequest(operation="batch_lookup"))
        assert res.reason_code == "operation_not_allowed"
        assert seen == []

    @pytest.mark.parametrize("args", [{}, {"email": ""}, {"email": "   "}, {"email": "no-at-sign"}, {"email": 5}])
    def test_invalid_email_refused_without_network(self, monkeypatch, args):
        seen = patch_get(monkeypatch, emailosint, result=(200, b"{}"))
        res = emailosint.EmailOSINTReferenceAdapter(FULL).invoke(
            InvokeRequest(operation="lookup_email", arguments=args)
        )
        assert res.reason_code == "invalid_email"
        assert seen == []

    def test_lookup_success_carries_retention_and_attribution(self, monkeypatch):
        seen = patch_get(monkeypatch, emailosint, result=(200, b'{"breaches": 2}'))
        res = emailosint.EmailOSINTReferenceAdapter(FULL).invoke(
            InvokeRequest(operation="lookup_email", arguments={"email": "a+b@x.io"})
        )
        assert res.ok is True
        assert seen[0][0] == "https://osint.example/api/email?email=a%2Bb%40x.io"
        assert res.data["retention"] == "7d"
        assert res.data["result"]["breaches"] == 2
        assert res.observation.sources[0].uri == "https://osint.example/api/email"

    def test_default_api_url_when_not_overridden(self):
        a = emailosint.EmailOSINTReferenceAdapter({})
        assert a._api_url() == emailosint._DEFAULT_API_URL

    @pytest.mark.parametrize(
        ("exc", "body", "code"),
        [
            (urllib.error.URLError("down"), b"{}", "provider_unreachable"),
            (None, b"not json", "response_unparseable"),
            (RuntimeError("kaput"), b"{}", "invocation_error"),
        ],
    )
    def test_lookup_error_mappings(self, monkeypatch, exc, body, code):
        patch_get(monkeypatch, emailosint, exc=exc, result=(200, body))
        res = emailosint.EmailOSINTReferenceAdapter(FULL).invoke(
            InvokeRequest(operation="lookup_email", arguments={"email": "a@b.co"})
        )
        assert (res.ok, res.reason_code) == (False, code)
        assert res.data["email"] == "a@b.co"

    def test_empty_body_is_an_empty_result(self, monkeypatch):
        patch_get(monkeypatch, emailosint, result=(200, b""))
        res = emailosint.EmailOSINTReferenceAdapter(FULL).invoke(
            InvokeRequest(operation="lookup_email", arguments={"email": "a@b.co"})
        )
        assert res.ok is True and dict(res.data["result"]) == {}

    # Regression: _is_configured tested key PRESENCE only, so emailosint_authorized=False
    # still counted as configured. Authorization must be the literal True.
    @pytest.mark.parametrize("flag", [False, None, "false", "true", 1, "yes"])
    def test_authorization_flag_not_true_should_not_be_configured(self, flag):
        cfg = dict(FULL, emailosint_authorized=flag)
        adapter = emailosint.EmailOSINTReferenceAdapter(cfg)
        assert adapter._is_configured() is False
        r = adapter.health(HealthRequest())
        assert r.reason_code == "not_configured"
        assert tuple(r.details["missing_keys"]) == ("emailosint_authorized",)

    def test_authorization_flag_true_is_configured(self):
        assert emailosint.EmailOSINTReferenceAdapter(FULL)._is_configured() is True


# ── Osiris ──────────────────────────────────────────────────────────────────

SERVICE = "http://127.0.0.1:9000"


class TestOsirisUrlPolicy:
    def test_default_prefixes_and_private_ranges_allowed(self, monkeypatch):
        monkeypatch.delenv("OSIRIS_ALLOWED_URLS", raising=False)
        assert osiris._allowed_prefixes() == osiris._DEFAULT_ALLOWED_PREFIXES
        assert osiris._is_url_allowed("http://localhost:8080/x") is True
        assert osiris._is_url_allowed("https://10.1.2.3/x") is True
        assert osiris._is_url_allowed("http://192.168.0.7/x") is True

    @pytest.mark.parametrize(
        "url",
        [
            "http://8.8.8.8/x",
            "https://osiris.example.com/x",
            "ftp://127.0.0.1/x",
            "file:///etc/passwd",
            "http:///nohost",
            "not a url",
        ],
    )
    def test_public_hosts_and_bad_schemes_refused(self, monkeypatch, url):
        monkeypatch.delenv("OSIRIS_ALLOWED_URLS", raising=False)
        assert osiris._is_url_allowed(url) is False

    def test_env_allowlist_overrides_defaults(self, monkeypatch):
        monkeypatch.setenv("OSIRIS_ALLOWED_URLS", " https://osiris.internal.example/ , ,")
        assert osiris._allowed_prefixes() == ("https://osiris.internal.example/",)
        assert osiris._is_url_allowed("https://osiris.internal.example/api") is True
        assert osiris._is_url_allowed("https://other.example/api") is False

    def test_blank_env_falls_back_to_defaults(self, monkeypatch):
        monkeypatch.setenv("OSIRIS_ALLOWED_URLS", "   ")
        assert osiris._allowed_prefixes() == osiris._DEFAULT_ALLOWED_PREFIXES

    def test_urlparse_failure_is_refused(self, monkeypatch):
        def boom(url):
            raise ValueError("bad")

        monkeypatch.setattr(osiris, "urlparse", boom)
        assert osiris._is_url_allowed("http://127.0.0.1:1/") is False

    # Regression: _is_url_allowed used url.startswith(prefix), so
    # 'http://localhost:80@evil.example/' (real host evil.example) was allowed.
    @pytest.mark.parametrize(
        "url",
        [
            "http://localhost:80@evil.example/x",
            "http://127.0.0.1:80@evil.example/x",
            # userinfo in front of an allowed host is refused too: no credentials in the URL
            "http://u@127.0.0.1:9000/x",
            "http://u:p@localhost:8080/x",
        ],
    )
    def test_userinfo_cannot_smuggle_a_foreign_host_past_the_prefix(self, monkeypatch, url):
        monkeypatch.delenv("OSIRIS_ALLOWED_URLS", raising=False)
        assert osiris._is_url_allowed(url) is False

    def test_an_allowlisted_host_is_matched_exactly_not_as_a_string_prefix(self, monkeypatch):
        monkeypatch.setenv("OSIRIS_ALLOWED_URLS", "https://osiris.internal.example")
        assert osiris._is_url_allowed("https://osiris.internal.example/api") is True
        assert osiris._is_url_allowed("https://osiris.internal.example.evil.com/api") is False
        assert osiris._is_url_allowed("http://osiris.internal.example/api") is False

    def test_an_allowlist_port_and_path_are_enforced(self, monkeypatch):
        monkeypatch.setenv("OSIRIS_ALLOWED_URLS", "https://osiris.internal.example:8443/osiris/")
        assert osiris._is_url_allowed("https://osiris.internal.example:8443/osiris/api") is True
        assert osiris._is_url_allowed("https://osiris.internal.example:9443/osiris/api") is False
        assert osiris._is_url_allowed("https://osiris.internal.example/osiris/api") is False
        assert osiris._is_url_allowed("https://osiris.internal.example:8443/other/api") is False

    def test_an_invalid_port_is_refused(self, monkeypatch):
        monkeypatch.delenv("OSIRIS_ALLOWED_URLS", raising=False)
        assert osiris._is_url_allowed("http://localhost:99999/x") is False


class TestOsirisAdapter:
    def test_describe_install_remove(self):
        a = osiris.OsirisReferenceAdapter()
        assert tuple(a.describe().operations) == ("get_status", "get_version", "lookup")
        assert a.install(InstallRequest()).reason_code == "installation_not_supported"
        assert a.remove(RemoveRequest()).reason_code == "nothing_to_remove"

    def test_health_requires_configured_and_allowed_url(self, monkeypatch):
        monkeypatch.delenv("OSIRIS_ALLOWED_URLS", raising=False)
        seen = patch_get(monkeypatch, osiris, result=(200, b"{}"))
        r = osiris.OsirisReferenceAdapter().health(HealthRequest())
        assert r.reason_code == "service_url_not_configured"
        r = osiris.OsirisReferenceAdapter("https://8.8.8.8").health(HealthRequest())
        assert r.reason_code == "service_url_not_allowed"
        assert r.details["service_url"] == "https://8.8.8.8"
        assert seen == []

    def test_health_probes_status_path(self, monkeypatch):
        seen = patch_get(monkeypatch, osiris, result=(200, b"{}"))
        r = osiris.OsirisReferenceAdapter(SERVICE + "/", timeout=1.5).health(HealthRequest())
        assert r.healthy is True and r.reason_code == "service_responding"
        assert seen == [(SERVICE + "/api/status", 1.5)]

    def test_health_failure_mappings(self, monkeypatch):
        a = osiris.OsirisReferenceAdapter(SERVICE)
        patch_get(monkeypatch, osiris, result=(404, b""))
        assert a.health(HealthRequest()).reason_code == "service_unhealthy"
        patch_get(monkeypatch, osiris, exc=urllib.error.URLError("refused"))
        assert a.health(HealthRequest()).reason_code == "service_unreachable"
        patch_get(monkeypatch, osiris, exc=RuntimeError("x"))
        assert a.health(HealthRequest()).reason_code == "service_error"

    def test_invoke_gates_in_order(self, monkeypatch):
        monkeypatch.delenv("OSIRIS_ALLOWED_URLS", raising=False)
        seen = patch_get(monkeypatch, osiris, result=(200, b"{}"))
        req = InvokeRequest(operation="get_status")
        assert osiris.OsirisReferenceAdapter().invoke(req).reason_code == "service_url_not_configured"
        assert osiris.OsirisReferenceAdapter("http://8.8.8.8").invoke(req).reason_code == "service_url_not_allowed"
        scan = osiris.OsirisReferenceAdapter(SERVICE).invoke(InvokeRequest(operation="scan"))
        assert scan.reason_code == "operation_not_allowed"
        assert seen == []

    @pytest.mark.parametrize(
        ("op", "path"),
        [("get_status", "/api/status"), ("get_version", "/api/version"), ("lookup", "/api/lookup")],
    )
    def test_read_operations_hit_their_path(self, monkeypatch, op, path):
        seen = patch_get(monkeypatch, osiris, result=(200, b'{"ok": true}'))
        res = osiris.OsirisReferenceAdapter(SERVICE + "/").invoke(InvokeRequest(operation=op))
        assert res.ok is True
        assert seen[0][0] == SERVICE + path
        assert res.data["result"]["ok"] is True
        assert res.observation.sources[0].uri == SERVICE + "/"

    def test_lookup_passes_scalar_arguments_as_query(self, monkeypatch):
        seen = patch_get(monkeypatch, osiris, result=(200, b"{}"))
        osiris.OsirisReferenceAdapter(SERVICE).invoke(
            InvokeRequest(operation="lookup", arguments={"host": "a b", "n": 3, "flag": True, "nested": {"x": 1}})
        )
        assert seen[0][0] == f"{SERVICE}/api/lookup?host=a+b&n=3&flag=True"

    def test_lookup_with_only_nested_arguments_adds_no_query(self, monkeypatch):
        seen = patch_get(monkeypatch, osiris, result=(200, b"{}"))
        osiris.OsirisReferenceAdapter(SERVICE).invoke(InvokeRequest(operation="lookup", arguments={"nested": {"x": 1}}))
        assert seen[0][0] == SERVICE + "/api/lookup"

    def test_arguments_are_ignored_for_non_lookup(self, monkeypatch):
        seen = patch_get(monkeypatch, osiris, result=(200, b"{}"))
        osiris.OsirisReferenceAdapter(SERVICE).invoke(InvokeRequest(operation="get_status", arguments={"a": "b"}))
        assert seen[0][0] == SERVICE + "/api/status"

    @pytest.mark.parametrize(
        ("exc", "body", "code"),
        [
            (urllib.error.URLError("down"), b"{}", "service_unreachable"),
            (None, b"<html>", "response_unparseable"),
            (ValueError("too large"), b"{}", "invocation_error"),
        ],
    )
    def test_invoke_error_mappings(self, monkeypatch, exc, body, code):
        patch_get(monkeypatch, osiris, exc=exc, result=(200, body))
        res = osiris.OsirisReferenceAdapter(SERVICE).invoke(InvokeRequest(operation="get_version"))
        assert (res.ok, res.reason_code) == (False, code)
        assert res.data["operation"] == "get_version"
        assert json.dumps(dict(res.data), default=str)  # data is serialisable
