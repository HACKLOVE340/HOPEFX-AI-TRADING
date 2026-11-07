"""Exercise the patched APIs, not only version strings, without an external OAuth call."""

from __future__ import annotations

import gc
import importlib.metadata
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[2]


# oauthlib floor is 4.0.1: CVE-2026-49272 (device-code grant minted a bearer
# token for a bogus device_code) is fixed there; the lock was raised 2026-11-06.
@pytest.mark.parametrize("name,version", [("multidict", "6.9.1"), ("oauthlib", "4.0.1"), ("werkzeug", "3.1.9")])
def test_lock_and_exercised_environment_use_the_fixed_floor(name, version):
    assert f"{name}=={version}" in (ROOT / "requirements.lock").read_text()
    assert Version(importlib.metadata.version(name)) >= Version(version)


def test_both_pkce_methods_use_constant_time_comparison(monkeypatch):
    from oauthlib.oauth2.rfc6749.grant_types import authorization_code as pkce

    compare = pkce.hmac.compare_digest
    calls = []

    def tracked(a, b):
        calls.append((len(a), len(b)))
        return compare(a, b)

    monkeypatch.setattr(pkce.hmac, "compare_digest", tracked)
    assert pkce.code_challenge_method_plain("public-verifier", "public-verifier")
    assert not pkce.code_challenge_method_plain("public-verifier", "different")
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"  # pragma: allowlist secret -- RFC 7636 public test vector
    challenge = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"  # pragma: allowlist secret -- RFC 7636 public test vector
    assert pkce.code_challenge_method_s256(verifier, challenge)
    assert not pkce.code_challenge_method_s256(verifier, challenge + "x")
    assert len(calls) == 4


def test_requests_oauthlib_peer_still_prepares_a_pkce_request_locally():
    from requests_oauthlib import OAuth2Session

    session = OAuth2Session("example-client", redirect_uri="https://callback.invalid/", scope=["read"])
    url, state = session.authorization_url(
        "https://provider.invalid/authorize",
        state="public-state",
        code_challenge="public-challenge",
        code_challenge_method="S256",
    )
    assert state == "public-state"
    assert "code_challenge_method=S256" in url
    body = session._client.prepare_request_body(code="public-code", code_verifier="public-verifier")
    assert "code_verifier=public-verifier" in body


@pytest.mark.parametrize("device", ["NUL:", "CON:", "LPT1:", "nested/NUL:"])
def test_windows_device_names_with_empty_ads_are_refused_without_touching_a_device(monkeypatch, device):
    from werkzeug import security

    # Replace this module's platform view, never global os.name or a real NTFS
    # path. This proves the library predicate, not native Windows device I/O.
    monkeypatch.setattr(security, "os", SimpleNamespace(name="nt", path=security.os.path))
    assert security.safe_join("safe", device) is None
    assert security.safe_join("safe", "ordinary.txt") == "safe/ordinary.txt"


@pytest.mark.parametrize("operation", ["reflected_union", "subtraction"])
def test_multidict_items_operations_do_not_leak_operand_values(operation):
    from multidict import MultiDict

    assert MultiDict.__module__ == "multidict._multidict", "C-extension proof unavailable on this interpreter"

    class Value:
        pass

    value = Value()
    view = MultiDict([("held", value)]).items()
    operand = {("operand", value)}

    def run():
        result = operand | view if operation == "reflected_union" else view - operand
        assert result

    run()
    gc.collect()
    before = sys.getrefcount(value)
    for _ in range(2000):
        run()
    gc.collect()
    assert sys.getrefcount(value) == before, "operand references grew after collection"
