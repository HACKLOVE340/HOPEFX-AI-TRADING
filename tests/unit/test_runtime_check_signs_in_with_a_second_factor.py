"""scripts/runtime_invariant_check.py must reach /api/superadmin with a 2FA-verified token.

Every superadmin route requires the ``two_factor_verified`` claim
(api/superadmin/_shared.py::require_superadmin_2fa). The check signed in with a
password only, so all six superadmin probes answered 403 in CI (shard 0,
2026-12-13). With ``RUNTIME_CHECK_ENROL_SUPERADMIN_TOTP`` set (CI only) it now
enrols TOTP through the real routes and signs in again with a code. Without the
flag it enrols nothing, so a developer's own superadmin is never given a secret
that only the script saw. A connection-level failure is retried once; a status
code is never retried.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def ric(monkeypatch):
    spec = importlib.util.spec_from_file_location("ric_under_test", ROOT / "scripts" / "runtime_invariant_check.py")
    mod = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "ric_under_test", mod)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "_superadmin_password", lambda: "pw")
    monkeypatch.setattr(mod.time, "sleep", lambda _s: None)
    fake_totp = types.SimpleNamespace(TOTP=lambda secret: types.SimpleNamespace(now=lambda: f"code-{secret}"))
    monkeypatch.setitem(sys.modules, "pyotp", fake_totp)
    return mod


def _server(calls):
    def http(method, url, token=None, body=None, timeout=45):
        calls.append((method, url.rsplit("/api", 1)[1], token, body))
        if url.endswith("/api/auth/login"):
            tok = "verified" if body.get("totp_code") == "code-S3CRET" else "password-only"
            return 200, json.dumps({"access_token": tok}).encode()
        if url.endswith("/api/auth/2fa/setup"):
            return 200, json.dumps({"secret": "S3CRET"}).encode()
        if url.endswith("/api/auth/2fa/confirm"):
            return 200, b"{}"
        return 404, b""

    return http


def test_with_the_flag_the_check_signs_in_with_a_totp_code(ric, monkeypatch):
    calls: list = []
    monkeypatch.setattr(ric, "_http", _server(calls))
    monkeypatch.setenv(ric.ENROL_TOTP_FLAG, "true")
    assert ric._login("http://x") == "verified"
    paths = [c[1] for c in calls]
    assert paths == ["/auth/login", "/auth/2fa/setup", "/auth/2fa/confirm", "/auth/login"]
    assert calls[1][2] == "password-only" and calls[2][2] == "password-only"
    assert calls[3][3]["totp_code"] == "code-S3CRET"


def test_without_the_flag_nothing_is_enrolled(ric, monkeypatch):
    calls: list = []
    monkeypatch.setattr(ric, "_http", _server(calls))
    monkeypatch.delenv(ric.ENROL_TOTP_FLAG, raising=False)
    assert ric._login("http://x") == "password-only"
    assert [c[1] for c in calls] == ["/auth/login"]


def test_a_refused_enrolment_keeps_the_password_token(ric, monkeypatch):
    calls: list = []
    inner = _server(calls)

    def http(method, url, token=None, body=None, timeout=45):
        if url.endswith("/2fa/setup"):
            calls.append((method, "/auth/2fa/setup", token, body))
            return 400, b'{"detail":"already enabled"}'
        return inner(method, url, token, body, timeout)

    monkeypatch.setattr(ric, "_http", http)
    monkeypatch.setenv(ric.ENROL_TOTP_FLAG, "1")
    assert ric._login("http://x") == "password-only"


def test_ci_sets_the_flag_on_the_runtime_check_step():
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    step = text.split("Runtime invariant check (output invariants)", 1)[1].split("- name:", 1)[0]
    assert 'RUNTIME_CHECK_ENROL_SUPERADMIN_TOTP: "true"' in step


def test_an_unreachable_route_is_retried_once_but_a_status_is_not(ric, monkeypatch):
    answers = {"/a": [None, 200], "/b": [None, None], "/c": [500, 200]}
    seen: dict = {}
    spec = json.dumps({"paths": {p: {"get": {}} for p in answers}}).encode()

    def http(method, url, token=None, body=None, timeout=45):
        path = url.split("http://x", 1)[1]
        if path == "/openapi.json":
            return 200, spec
        seen[path] = seen.get(path, 0) + 1
        return answers[path].pop(0), b"timed out"

    monkeypatch.setattr(ric, "_http", http)
    res = ric.CheckResult()
    ric.check_route_coverage("http://x", "tok", res)
    assert seen == {"/a": 2, "/b": 2, "/c": 1}
    errors = {f.endpoint for f in res.errors}
    assert "/a" not in errors and "/b" in errors and "/c" in errors
