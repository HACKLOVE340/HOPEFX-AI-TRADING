"""Osiris adapter: URL policy, the size cap and every HTTP outcome map to an honest reason code."""

from __future__ import annotations

import io
import urllib.error

import pytest

import ai.capabilities.adapters.osiris_reference as osr
from ai.capabilities.contracts import HealthRequest, InvokeRequest

pytestmark = pytest.mark.unit

URL = "http://127.0.0.1:9000"


@pytest.mark.parametrize(
    ("url", "allowed"),
    [
        ("http://127.0.0.1:9000", True),
        ("http://10.1.2.3/x", True),  # private IP literal
        ("http://8.8.8.8/x", False),  # public IP literal
        ("http://example.com/x", False),  # a name, not on the allowlist
        ("ftp://127.0.0.1/x", False),
        ("http:///nohost", False),
    ],
)
def test_url_policy(url, allowed, monkeypatch):
    monkeypatch.delenv("OSIRIS_ALLOWED_URLS", raising=False)
    assert osr._is_url_allowed(url) is allowed


def test_the_allowlist_can_be_set_by_environment(monkeypatch):
    monkeypatch.setenv("OSIRIS_ALLOWED_URLS", "https://osiris.internal/, ")
    assert osr._allowed_prefixes() == ("https://osiris.internal/",)
    assert osr._is_url_allowed("https://osiris.internal/api") is True


class _Resp:
    def __init__(self, status, body):
        self._status, self._body = status, io.BytesIO(body)

    def getcode(self):
        return self._status

    def read(self, n):
        return self._body.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_an_oversized_response_is_refused(monkeypatch):
    big = b"x" * (osr._MAX_RESPONSE_BYTES + 1)
    monkeypatch.setattr(osr.urllib.request, "urlopen", lambda req, timeout: _Resp(200, big))
    with pytest.raises(ValueError, match="exceeded"):
        osr._http_get(URL, 1.0)


def _adapter(monkeypatch, outcome):
    def fake(url, timeout):
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    monkeypatch.setattr(osr, "_http_get", fake)
    return osr.OsirisReferenceAdapter(service_url=URL)


@pytest.mark.parametrize(
    ("outcome", "healthy", "code"),
    [
        ((200, b"{}"), True, "service_responding"),
        ((503, b""), False, "service_unhealthy"),
        (urllib.error.URLError("refused"), False, "service_unreachable"),
        (ValueError("too big"), False, "service_error"),
    ],
)
def test_health_reports_each_outcome(monkeypatch, outcome, healthy, code):
    res = _adapter(monkeypatch, outcome).health(HealthRequest())
    assert (res.healthy, res.reason_code) == (healthy, code)


def test_health_refuses_a_url_outside_the_policy():
    res = osr.OsirisReferenceAdapter(service_url="http://example.com").health(HealthRequest())
    assert (res.healthy, res.reason_code) == (False, "service_url_not_allowed")


@pytest.mark.parametrize(
    ("outcome", "ok", "code"),
    [
        ((200, b'{"v": "1"}'), True, "ok"),
        (urllib.error.URLError("refused"), False, "service_unreachable"),
        ((200, b"<html>"), False, "response_unparseable"),
        (RuntimeError("boom"), False, "invocation_error"),
    ],
)
def test_invoke_reports_each_outcome(monkeypatch, outcome, ok, code):
    res = _adapter(monkeypatch, outcome).invoke(InvokeRequest(operation="get_version"))
    assert (res.ok, res.reason_code) == (ok, code)


def test_lookup_passes_only_scalar_arguments_as_query(monkeypatch):
    seen = {}

    def fake(url, timeout):
        seen["url"] = url
        return 200, b"{}"

    monkeypatch.setattr(osr, "_http_get", fake)
    osr.OsirisReferenceAdapter(service_url=URL).invoke(
        InvokeRequest(operation="lookup", arguments={"q": "gold", "n": 3, "nested": {"a": 1}})
    )
    assert seen["url"] == URL + "/api/lookup?q=gold&n=3"


def test_scanner_operations_and_disallowed_urls_are_refused():
    a = osr.OsirisReferenceAdapter(service_url=URL)
    assert a.invoke(InvokeRequest(operation="scan")).reason_code == "operation_not_allowed"
    b = osr.OsirisReferenceAdapter(service_url="http://example.com")
    assert b.invoke(InvokeRequest(operation="get_status")).reason_code == "service_url_not_allowed"
