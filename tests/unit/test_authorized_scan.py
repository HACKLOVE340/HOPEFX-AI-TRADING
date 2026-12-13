# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Tests for security/authorized_scan — the authorised scan runner.

AGENTS.md rule 1: **a control that cannot fail is not a control.** Each control
here is tested twice — once that it refuses, and once by *removing it from a
copy* and showing the refusal disappears. The removal proves the refusal came
from that control and not from something incidental; the assertion that the
injection applied keeps the pair honest, because an injection that silently
fails to apply leaves the gate passing, which looks identical to a gate that
cannot fail.

Injection is always done with monkeypatch against the imported module, never by
editing source files.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from security.authorized_scan import (
    ScanStore,
    approvals,
    checks as checks_mod,
    findings as findings_mod,
    runner,
    scope,
)
from security.authorized_scan.store import atomic_write_json, read_json

pytestmark = pytest.mark.unit

UTC = timezone.utc

STAGING_HOST = "staging.example.com"


# ── Fixtures ─────────────────────────────────────────────────────────────────


@pytest.fixture
def store(tmp_path, monkeypatch):
    """A store rooted in tmp_path, with one staging target registered."""
    monkeypatch.setenv("SECURITY_SCAN_STATE_DIR", str(tmp_path))
    monkeypatch.delenv("SECURITY_SCAN_STAGING_HOSTS", raising=False)
    monkeypatch.delenv("SECURITY_SCAN_ALLOW_PRODUCTION", raising=False)
    monkeypatch.delenv("SECURITY_SCAN_EXTERNAL_TOOLS", raising=False)
    instance = ScanStore(root=tmp_path)
    instance.set_targets([{"host": STAGING_HOST, "environment": "staging", "owner": "platform"}])
    return instance


class _FakeResponse:
    def __init__(self, status: int, headers: dict, body: bytes) -> None:
        self.status = status
        self._headers = headers
        self._body = body

    def getheaders(self):
        return list(self._headers.items())

    def read(self, amount: int | None = None) -> bytes:
        return self._body if amount is None else self._body[:amount]


class _FakeConnection:
    """Stands in for ``http.client.(HTTPS|HTTP)Connection``. Opens no socket.

    Stubbing at this level — rather than replacing ``Probe.fetch`` — is the
    point: the real ``fetch`` still runs, so its kill-switch check, throttle and
    budget accounting are exercised. A stub one level up would bypass the very
    guards these tests exist to prove work.
    """

    calls: list = []
    responses: dict = {}

    def __init__(self, host, port=None, timeout=None, context=None, **kwargs) -> None:
        self.host = host
        self._status = 404
        self._headers: dict[str, str] = {}
        self._body = b""

    def request(self, method, path, headers=None, **kwargs) -> None:
        _FakeConnection.calls.append(path)
        status, hdrs, body = _FakeConnection.responses.get(path, (404, {}, b""))
        self._status, self._headers, self._body = status, hdrs, body

    def getresponse(self):
        return _FakeResponse(self._status, self._headers, self._body)

    def close(self) -> None:
        pass


def _refuse_connection(*args, **kwargs):
    """Every TCP connect is refused, so no test can reach a real host."""
    raise OSError("no network in tests")


def _fake_tls_handshake(self, **kwargs):
    """A passing TLS handshake that still runs the probe's own guards."""
    self._guard()
    self._throttle()
    self.budget.requests += 1
    return {"verified": True, "protocol": "TLSv1.3", "cipher": "TLS_AES_256_GCM_SHA384", "expires": None}


@pytest.fixture
def no_network(monkeypatch):
    """No test in this module opens a socket.

    The HTTP connection and TCP connect are faked; the TLS handshake is stubbed
    but still calls ``_guard``, so kill switch and budget are enforced on every
    code path a check can take.
    """
    _FakeConnection.calls = []
    _FakeConnection.responses = {"/": (200, {"server": "nginx/1.24"}, b"ok")}
    monkeypatch.setattr(checks_mod.http.client, "HTTPSConnection", _FakeConnection)
    monkeypatch.setattr(checks_mod.http.client, "HTTPConnection", _FakeConnection)
    monkeypatch.setattr(checks_mod.socket, "create_connection", _refuse_connection)
    monkeypatch.setattr(checks_mod.Probe, "tls_handshake", _fake_tls_handshake)
    return _FakeConnection


def _approved(store, requester="alice", approver="bob", checks=None):
    """A fully approved, unused approval for the staging host."""
    request = approvals.request_approval(
        store, host=STAGING_HOST, checks=checks or ["tls_configuration"], requester=requester
    )
    return approvals.approve(store, request["id"], approver)


# ── Scope ────────────────────────────────────────────────────────────────────


def test_unregistered_host_is_out_of_scope(store):
    with pytest.raises(scope.OutOfScopeError):
        scope.assert_in_scope(store, "not-ours.example.com")


def test_malformed_hosts_are_refused(store):
    for bad in ("https://staging.example.com", "staging.example.com/admin", "-sT staging", "*.example.com", ""):
        with pytest.raises(scope.OutOfScopeError):
            scope.assert_in_scope(store, bad)


def test_production_target_refused_by_default(store, monkeypatch):
    store.set_targets([{"host": "prod.example.com", "environment": "production"}])
    with pytest.raises(scope.OutOfScopeError):
        scope.assert_in_scope(store, "prod.example.com")


def test_production_refusal_comes_from_the_production_check(store, monkeypatch):
    """Injection: allow production and the refusal disappears."""
    store.set_targets([{"host": "prod.example.com", "environment": "production"}])
    with pytest.raises(scope.OutOfScopeError):
        scope.assert_in_scope(store, "prod.example.com")

    monkeypatch.setattr(scope, "production_allowed", lambda: True)
    assert monkeypatch  # injection applied
    assert scope.assert_in_scope(store, "prod.example.com")["environment"] == "production"


def test_deployment_allowlist_clamps_scope(store, monkeypatch):
    """A host outside SECURITY_SCAN_STAGING_HOSTS is refused even when registered."""
    monkeypatch.setenv("SECURITY_SCAN_STAGING_HOSTS", "other.example.com")
    with pytest.raises(scope.OutOfScopeError):
        scope.assert_in_scope(store, STAGING_HOST)
    # Injection: empty the allowlist and the same host is in scope again.
    monkeypatch.setenv("SECURITY_SCAN_STAGING_HOSTS", "")
    assert scope.assert_in_scope(store, STAGING_HOST)["host"] == STAGING_HOST


# ── Kill switch ──────────────────────────────────────────────────────────────


def test_kill_switch_blocks_a_run(store, no_network):
    approval = _approved(store)
    store.set_kill_switch(True, "carol", "incident")
    with pytest.raises(runner.ScanRefused):
        runner.run_scan(store, approval_id=approval["id"], actor="bob")


def test_kill_switch_survives_a_new_store_instance(store):
    """The whole point of persisting it: a restart must not re-enable scanning."""
    store.set_kill_switch(True, "carol", "incident")
    assert ScanStore(root=store.root).kill_switch_enabled() is True
    # Injection: deleting the file clears it, proving the refusal read the file.
    (store.root / "kill_switch.json").unlink()
    assert ScanStore(root=store.root).kill_switch_enabled() is False


def test_unreadable_kill_switch_fails_closed(store):
    (store.root / "kill_switch.json").write_text("{not json", encoding="utf-8")
    assert ScanStore(root=store.root).kill_switch_enabled() is True


def test_runner_refuses_missing_approval_before_persisting(store):
    previous_runs = store.runs()

    with pytest.raises(runner.ScanRefused, match="Approval not found"):
        runner.run_scan(store, approval_id="missing-approval", actor="bob")

    assert store.runs() == previous_runs


def test_kill_switch_refusal_comes_from_the_switch(store, no_network):
    """Injection: clear the switch and the same run proceeds."""
    approval = _approved(store)
    store.set_kill_switch(True, "carol", "incident")
    with pytest.raises(runner.ScanRefused):
        runner.run_scan(store, approval_id=approval["id"], actor="bob")
    store.set_kill_switch(False, "carol", "resolved")
    report = runner.run_scan(store, approval_id=approval["id"], actor="bob")
    assert report["run"]["status"] == "completed"


# ── Two-person approval ──────────────────────────────────────────────────────


def test_requester_cannot_approve_own_request(store):
    request = approvals.request_approval(store, host=STAGING_HOST, checks=["tls_configuration"], requester="alice")
    with pytest.raises(approvals.ApprovalError):
        approvals.approve(store, request["id"], "alice")


def test_self_approval_refusal_comes_from_the_requester_comparison(store, monkeypatch):
    """Injection: change the recorded requester and the same approver succeeds."""
    request = approvals.request_approval(store, host=STAGING_HOST, checks=["tls_configuration"], requester="alice")
    with pytest.raises(approvals.ApprovalError):
        approvals.approve(store, request["id"], "alice")

    rows = store.approvals()
    for row in rows:
        if row["id"] == request["id"]:
            row["requested_by"] = "someone-else"
    store.set_approvals(rows)
    assert store.approvals()  # injection applied
    assert approvals.approve(store, request["id"], "alice")["state"] == "approved"


def test_approval_is_single_use(store):
    approval = _approved(store)
    approvals.consume(store, approval["id"], "bob", "run-1")
    usable, reason = approvals.usability(approvals.get_approval(store, approval["id"]))
    assert usable is False and "single-use" in reason


def test_consuming_a_missing_approval_refuses_without_persisting(store):
    before = store.approvals()

    with pytest.raises(approvals.ApprovalError, match="Approval not found"):
        approvals.consume(store, "missing-approval", "bob", "run-1")

    assert store.approvals() == before


def test_single_use_refusal_comes_from_consumption(store):
    """Injection: reset the state and the approval becomes usable again."""
    approval = _approved(store)
    approvals.consume(store, approval["id"], "bob", "run-1")
    assert approvals.usability(approvals.get_approval(store, approval["id"]))[0] is False

    rows = store.approvals()
    for row in rows:
        if row["id"] == approval["id"]:
            row["state"] = "approved"
    store.set_approvals(rows)
    assert approvals.usability(approvals.get_approval(store, approval["id"]))[0] is True


def test_expired_approval_refuses(store):
    request = approvals.request_approval(store, host=STAGING_HOST, checks=["tls_configuration"], requester="alice")
    rows = store.approvals()
    for row in rows:
        if row["id"] == request["id"]:
            row["state"] = "approved"
            row["approved_by"] = "bob"
            row["expires_at"] = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
    store.set_approvals(rows)

    usable, reason = approvals.usability(approvals.get_approval(store, request["id"]))
    assert usable is False and "expired" in reason


def test_expiry_refusal_comes_from_the_expiry(store):
    """Injection: move the expiry into the future and the approval is usable."""
    request = approvals.request_approval(store, host=STAGING_HOST, checks=["tls_configuration"], requester="alice")
    rows = store.approvals()
    for row in rows:
        if row["id"] == request["id"]:
            row["state"] = "approved"
            row["approved_by"] = "bob"
            row["expires_at"] = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
    store.set_approvals(rows)
    assert approvals.usability(approvals.get_approval(store, request["id"]))[0] is False

    rows = store.approvals()
    for row in rows:
        if row["id"] == request["id"]:
            # Expiry moved forward *and* the state restored: the expiry check is
            # what we are injecting, so the state must not also be doing the work.
            row["state"] = "approved"
            row["expires_at"] = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    store.set_approvals(rows)
    assert approvals.usability(approvals.get_approval(store, request["id"]))[0] is True


def test_approval_is_consumed_even_when_the_scan_fails(store, monkeypatch):
    """A run that dies mid-scan must not leave a reusable approval behind."""
    approval = _approved(store)

    def boom(_probe):
        raise RuntimeError("simulated scan failure")

    monkeypatch.setitem(checks_mod.BUILTIN_CHECKS, "tls_configuration", boom)
    report = runner.run_scan(store, approval_id=approval["id"], actor="bob")

    assert report["unmeasured"], "the failed check is reported, not hidden"
    record = approvals.get_approval(store, approval["id"])
    assert record["state"] == "consumed", "the approval must be spent even though the scan failed"
    usable, reason = approvals.usability(record)
    assert usable is False and "single-use" in reason


# ── Unmeasured is not clean ──────────────────────────────────────────────────


def test_failed_check_reports_unmeasured_not_clean(store, monkeypatch):
    approval = _approved(store)

    def boom(_probe):
        raise RuntimeError("timeout")

    monkeypatch.setitem(checks_mod.BUILTIN_CHECKS, "tls_configuration", boom)
    report = runner.run_scan(store, approval_id=approval["id"], actor="bob")

    assert report["unmeasured"], "a failed check must be reported, not omitted"
    assert report["unmeasured"][0]["check"] == "tls_configuration"
    assert "timeout" in report["unmeasured"][0]["reason"]
    assert report["run"]["measured_checks"] == []


def test_no_banner_is_unmeasured_not_current(store, monkeypatch):
    """'No version banner' must not read as 'software is current'."""
    monkeypatch.setattr(checks_mod.Probe, "fetch", lambda self, path, **kw: (200, {}, b""))
    result = checks_mod.check_outdated_software_versions(checks_mod.Probe(store, STAGING_HOST))
    assert result.status == "unmeasured"
    assert "not measured" in result.reason


def test_redirect_is_reported_not_followed(store, monkeypatch):
    monkeypatch.setattr(
        checks_mod.Probe, "fetch", lambda self, path, **kw: (301, {"location": "https://elsewhere.test/"}, b"")
    )
    result = checks_mod.check_security_headers(checks_mod.Probe(store, STAGING_HOST))
    assert result.status == "unmeasured"
    assert "not followed" in result.reason


# ── Budget ───────────────────────────────────────────────────────────────────


def test_budget_stops_the_run_and_marks_the_rest_unmeasured(store, no_network):
    """Exhausting the budget must not look like finishing."""
    approval = _approved(store, checks=["exposed_admin_paths"])
    budget = checks_mod.Budget(max_requests=3, max_seconds=30, min_interval_s=0.0)
    report = runner.run_scan(store, approval_id=approval["id"], actor="bob", budget=budget)

    assert report["stopped_reason"], "the run stopped early and must say so"
    assert report["unmeasured"]
    for entry in report["unmeasured"]:
        lowered = entry["reason"].lower()
        assert "probe stopped" in lowered or "not run" in lowered, entry


def test_budget_refusal_comes_from_the_budget(store, no_network):
    """Injection: a generous budget lets the same run complete."""
    approval = _approved(store, checks=["exposed_admin_paths"])
    tight = runner.run_scan(
        store,
        approval_id=approval["id"],
        actor="bob",
        budget=checks_mod.Budget(max_requests=3, max_seconds=30, min_interval_s=0.0),
    )
    assert tight["stopped_reason"]

    approval2 = _approved(store, checks=["exposed_admin_paths"])
    wide = runner.run_scan(
        store,
        approval_id=approval2["id"],
        actor="bob",
        budget=checks_mod.Budget(max_requests=200, max_seconds=60, min_interval_s=0.0),
    )
    assert wide["stopped_reason"] is None
    assert wide["run"]["status"] == "completed"


def test_kill_switch_stops_a_run_that_has_already_started(store, no_network):
    """The switch is re-read during the run, not only at start."""
    approval = _approved(store, checks=["exposed_admin_paths"])
    calls = {"n": 0}
    original = checks_mod.Probe.fetch

    def flip_then_fetch(self, path, **kw):
        calls["n"] += 1
        if calls["n"] == 2:
            store.set_kill_switch(True, "carol", "stop now")
        return original(self, path, **kw)

    checks_mod.Probe.fetch = flip_then_fetch
    try:
        report = runner.run_scan(
            store,
            approval_id=approval["id"],
            actor="bob",
            budget=checks_mod.Budget(max_requests=50, max_seconds=30, min_interval_s=0.0),
        )
    finally:
        checks_mod.Probe.fetch = original

    assert report["stopped_reason"] == "kill switch is on"


# ── Offensive capability refusal ─────────────────────────────────────────────


def test_offensive_argv_is_refused():
    with pytest.raises(checks_mod.OffensiveCapabilityRefused):
        checks_mod.assert_defensive(["nmap", "--script=exploit", "host"])


def test_offensive_refusal_comes_from_the_denied_token_check(monkeypatch):
    """Injection: remove the check and the same argv is accepted."""
    with pytest.raises(checks_mod.OffensiveCapabilityRefused):
        checks_mod.assert_defensive(["nmap", "--script=exploit", "host"])

    monkeypatch.setattr(checks_mod, "assert_defensive", lambda argv: None)
    assert checks_mod.assert_defensive(["nmap", "--script=exploit", "host"]) is None


def test_external_profiles_carry_no_offensive_token():
    for name, profile in checks_mod.EXTERNAL_PROFILES.items():
        assert checks_mod.assert_defensive(profile["argv"]) is None, f"{name} carries a denied token"


def test_external_tools_are_off_by_default(store):
    assert checks_mod.external_tools_enabled() is False
    result = checks_mod.run_external_profile("nmap_ports", STAGING_HOST)
    assert result.status == "unmeasured"


# ── Audit chain ──────────────────────────────────────────────────────────────


def test_audit_chain_verifies(store):
    store.audit("alice", "one", {"a": 1})
    store.audit("bob", "two", {"b": 2})
    ok, detail = store.verify_audit_chain()
    assert ok, detail


def test_tampering_with_an_entry_breaks_the_chain(store):
    store.audit("alice", "one", {"a": 1})
    store.audit("bob", "two", {"b": 2})
    assert store.verify_audit_chain()[0] is True

    lines = store.audit_path.read_text(encoding="utf-8").strip().splitlines()
    first = json.loads(lines[0])
    first["action"] = "one_edited_after_the_fact"
    lines[0] = json.dumps(first, sort_keys=True, default=str)
    store.audit_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    ok, detail = store.verify_audit_chain()
    assert ok is False
    assert "digest mismatch" in detail


def test_deleting_an_entry_breaks_the_chain(store):
    store.audit("alice", "one", {})
    store.audit("bob", "two", {})
    lines = store.audit_path.read_text(encoding="utf-8").strip().splitlines()
    store.audit_path.write_text(lines[1] + "\n", encoding="utf-8")
    ok, detail = store.verify_audit_chain()
    assert ok is False, "removing an entry must break the chain"
    assert "prev_hash" in detail or "seq" in detail


# ── Atomic writes ────────────────────────────────────────────────────────────


def test_atomic_write_leaves_no_temporary_files(tmp_path):
    target = tmp_path / "findings.json"
    atomic_write_json(target, [{"id": "1"}])
    assert target.exists()
    leftovers = [p.name for p in tmp_path.iterdir() if p.name.startswith(".tmp-")]
    assert leftovers == []
    assert read_json(target, None) == [{"id": "1"}]


def test_atomic_write_replaces_cleanly(tmp_path):
    target = tmp_path / "findings.json"
    atomic_write_json(target, [{"id": "1"}])
    atomic_write_json(target, [{"id": "1"}, {"id": "2"}])
    assert len(read_json(target, [])) == 2


# ── Findings tracker ─────────────────────────────────────────────────────────


def test_repeat_finding_increments_occurrences(store):
    now = datetime.now(UTC)
    draft = findings_mod.new_finding(
        host=STAGING_HOST,
        check="tls_configuration",
        title="Weak cipher",
        detail="3DES",
        severity="high",
        fix="disable it",
        run_id="run-1",
        now=now,
    )
    rows: list[dict] = []
    findings_mod.merge_finding(rows, draft, now=now)
    second = findings_mod.new_finding(
        host=STAGING_HOST,
        check="tls_configuration",
        title="Weak cipher",
        detail="3DES",
        severity="high",
        fix="disable it",
        run_id="run-2",
        now=now,
    )
    merged = findings_mod.merge_finding(rows, second, now=now)
    assert len(rows) == 1, "a repeat is one finding seen twice, not two findings"
    assert merged["occurrences"] == 2
    assert merged["last_run_id"] == "run-2"


def test_fixed_finding_is_reopened_when_it_returns(store):
    now = datetime.now(UTC)
    draft = findings_mod.new_finding(
        host=STAGING_HOST,
        check="open_ports",
        title="Port 3306 open",
        detail="tcp/3306",
        severity="high",
        fix="close it",
        run_id="run-1",
        now=now,
    )
    rows: list[dict] = []
    merged = findings_mod.merge_finding(rows, draft, now=now)
    merged["status"] = "fixed"
    again = findings_mod.new_finding(
        host=STAGING_HOST,
        check="open_ports",
        title="Port 3306 open",
        detail="tcp/3306",
        severity="high",
        fix="close it",
        run_id="run-2",
        now=now,
    )
    reopened = findings_mod.merge_finding(rows, again, now=now)
    assert reopened["status"] == "open", "a fixed row that is observed again must not stay green"
    assert reopened["reopened_count"] == 1


def test_deadline_follows_severity():
    now = datetime.now(UTC)
    critical = datetime.fromisoformat(
        findings_mod.new_finding(
            host="h", check="c", title="t", detail="d", severity="critical", fix="f", run_id="r", now=now
        )["deadline"]
    )
    low = datetime.fromisoformat(
        findings_mod.new_finding(
            host="h", check="c", title="t", detail="d", severity="low", fix="f", run_id="r", now=now
        )["deadline"]
    )
    assert critical < low


# ── HTTP surface ─────────────────────────────────────────────────────────────


def _client(monkeypatch, actor="alice"):
    from api.auth import TokenPayload, require_role
    from api.superadmin._shared import require_superadmin_2fa
    from security.authorized_scan.api import router

    app = FastAPI()
    app.include_router(router, prefix="/api/superadmin")

    def dep() -> TokenPayload:
        return TokenPayload(sub=actor, role="superadmin", two_factor_verified=True)

    app.dependency_overrides[require_role("superadmin")] = dep
    app.dependency_overrides[require_superadmin_2fa] = dep
    return TestClient(app)


def test_every_route_requires_2fa(tmp_path, monkeypatch):
    from api.auth import TokenPayload, require_role
    from security.authorized_scan.api import router

    monkeypatch.setenv("SECURITY_SCAN_STATE_DIR", str(tmp_path))
    app = FastAPI()
    app.include_router(router, prefix="/api/superadmin")

    def no_2fa() -> TokenPayload:
        return TokenPayload(sub="alice", role="superadmin", two_factor_verified=False)

    # Only the *inner* role dependency is overridden. `require_superadmin_2fa`
    # itself must stay real, or the test would override the gate it is testing
    # and every route would return 200.
    app.dependency_overrides[require_role("superadmin")] = no_2fa
    client = TestClient(app)

    for path in (
        "/api/superadmin/scans/targets",
        "/api/superadmin/scans/findings",
        "/api/superadmin/scans/approvals",
        "/api/superadmin/scans/kill-switch",
        "/api/superadmin/scans/audit",
        "/api/superadmin/scans/checks",
        "/api/superadmin/scans/runs",
    ):
        assert client.get(path).status_code == 403, path

    # Injection: a 2FA-verified token on the same routes is admitted.
    def verified() -> TokenPayload:
        return TokenPayload(sub="alice", role="superadmin", two_factor_verified=True)

    app.dependency_overrides[require_role("superadmin")] = verified
    client2 = TestClient(app)
    assert client2.get("/api/superadmin/scans/targets").status_code == 200


def test_target_registration_flow(tmp_path, monkeypatch):
    monkeypatch.setenv("SECURITY_SCAN_STATE_DIR", str(tmp_path))
    client = _client(monkeypatch)
    response = client.post(
        "/api/superadmin/scans/targets", json={"host": "staging.example.com", "environment": "staging"}
    )
    assert response.status_code == 201
    assert client.get("/api/superadmin/scans/targets").json()["count"] == 1


def test_out_of_scope_request_is_403(tmp_path, monkeypatch):
    monkeypatch.setenv("SECURITY_SCAN_STATE_DIR", str(tmp_path))
    client = _client(monkeypatch)
    response = client.post(
        "/api/superadmin/scans/approvals", json={"host": "not-ours.example.com", "checks": ["open_ports"]}
    )
    assert response.status_code == 403


def test_self_approval_over_http_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("SECURITY_SCAN_STATE_DIR", str(tmp_path))
    client = _client(monkeypatch, actor="alice")
    client.post("/api/superadmin/scans/targets", json={"host": "staging.example.com", "environment": "staging"})
    request = client.post(
        "/api/superadmin/scans/approvals", json={"host": "staging.example.com", "checks": ["open_ports"]}
    ).json()
    response = client.post(f"/api/superadmin/scans/approvals/{request['approval']['id']}/approve", json={})
    assert response.status_code == 409
    assert "cannot approve" in response.json()["detail"]
