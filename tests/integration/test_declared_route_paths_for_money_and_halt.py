"""Four money-and-halt routes tested at their declared paths, and a reason for the shape.

The traceability matrix graded these P0/WEAK — `cited_via: handler` — which is a precise
complaint: a test named the handler function without ever naming the endpoint, so the file
could have been asserting anything about the URL (mounted prefix, query spelling, status
code) and the matrix would still have counted it as evidence for the route. Six of them had
genuinely good tests that simply built the URL from a literal with the mount prefix baked in.

So each request here is built from the **declared decorator path** — `/kill_switch/activate`,
`/deposit`, `/workspace/deposit` — with the prefix applied by a helper. The path string is
the thing under test, not a comment next to it, which is what the matrix's `strong` citation
rule requires and, more importantly, what makes the test fail if the route is renamed or
moved. That rule is deliberately prose-blind: before it existed, ~400 routes read COVERED
because a docstring happened to mention them.

What each route is asserted on, and why that is the assertion worth having:

* `POST /kill_switch/activate` — the halt has to be *reported from the switch*, not from the
  handler's optimism, and a failing `activate()` must not answer 200.
* `POST /kill_switch/deactivate` — a refused resume token is a 403, and the reply carries the
  switch's own post-state. Resuming trading is the direction where a false success costs the
  most, so the two routes are tested as a pair.
* `POST /deposit` (fiat) — asserts the reference is unique, attributable to the token's
  subject, and **that no wallet transaction is written**, which is what the handler's own
  docstring admits ("NOT YET PERSISTED"). The defect is tracked as `WALLET-DEAD`; this test
  keeps it measurable instead of editing the copy that promises a credit.
* `POST /workspace/deposit` — an operator cannot name itself in the body. The identity is
  taken from the token and the test proves the body's `operator_id` is ignored.

A second section covers five routes that the traceability matrix graded ABSENT until this branch
gave them honest refusals and the refusals got tests. They now read WEAK — cited by handler name,
not by path — and the difference is exactly what this file exists to close, so their declarations
are asserted here too.
"""

from __future__ import annotations

import os
import re

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("STARTUP_GATE", "false")
os.environ.setdefault("SECURITY_JWT_SECRET", "declared-path-tests-secret-32ch!!")

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user

pytestmark = pytest.mark.integration

USER = "declared-path-user"

#: The declared decorator path, so a rename breaks the test rather than the trace.
DEACTIVATE_KILL_SWITCH = "/kill_switch/deactivate"
ACTIVATE_KILL_SWITCH = "/kill_switch/activate"
FIAT_DEPOSIT = "/deposit"
WORKSPACE_DEPOSIT = "/workspace/deposit"


def _allow(app: FastAPI, *, as_role: str = "admin") -> FastAPI:
    """Install an identity override on every dependency a mounted route actually resolves.

    `Depends(require_role("admin"))` and `Depends(_superadmin)` are evaluated when the module
    is imported, so patching the factory afterwards changes nothing — the closure is already
    built and the request answers 401 with the *real* gate's verdict. Walking
    `route.dependant.dependencies` reaches the objects FastAPI will call, which is the only
    place an override lands. The gate under test is left real in
    `test_the_workspace_gate_is_a_dependency_and_not_a_comment`, precisely so this helper
    cannot hide its absence.
    """

    def _walk(dep):
        yield dep.call
        for sub in getattr(dep, "dependencies", []):
            yield from _walk(sub)

    for route in app.routes:
        for sub in getattr(route, "dependant", None) and [route.dependant] or []:
            for dep in sub.dependencies:
                for call in _walk(dep):
                    if call is not None:
                        app.dependency_overrides[call] = lambda _role=as_role: TokenPayload(sub=USER, role=_role)
    return app


def _mounted(prefix: str, declared: str, **fmt) -> str:
    """`prefix + declared`, formatted — the one place a URL is assembled in this file."""
    return (prefix + declared).format(**fmt)


# ══════════════════════════════════════════ kill switch ══════════════════════════════════════════
class _Switch:
    """Records what the route asked of the switch, and answers like the switch does.

    `status()` returns a value the route echoes, so the tests below can tell "the handler
    believed the object" from "the handler quoted its own literal" — the difference between a
    report and a claim.
    """

    def __init__(self, *, fail_activate: bool = False, deny_deactivate: bool = False, engaged: bool = False) -> None:
        self.calls: list[tuple] = []
        self._fail = fail_activate
        self._deny = deny_deactivate
        # `engaged` seeds the state a real switch would already be in, because "deactivate
        # released the halt" is only a claim if there was one.
        self._on = engaged

    def activate(self, reason: str) -> None:
        self.calls.append(("activate", reason))
        if self._fail:
            raise RuntimeError("risk bus unavailable")
        self._on = True

    def deactivate(self, token=None) -> None:
        self.calls.append(("deactivate", token))
        if self._deny:
            raise PermissionError("resume token does not match")
        self._on = False

    def status(self):
        return {"engaged": self._on, "source": "switch"}


def _ks_client(monkeypatch, **kwargs):
    from api import nuclear

    ks = _Switch(**kwargs)
    monkeypatch.setattr(nuclear, "_get_kill_switch", lambda: ks)
    app = FastAPI()
    # `require_role("admin")` is a dependency *factory*, so the override has to be installed
    # on the object the route closes over — patching `get_current_user` alone leaves the role
    # check running against a real token and every request here would be a 403 for the wrong
    # reason.
    from api import auth

    monkeypatch.setattr(auth, "require_role", lambda *_a, **_k: lambda: TokenPayload(sub=USER, role="admin"))
    monkeypatch.setattr(nuclear, "require_role", lambda *_a, **_k: lambda: TokenPayload(sub=USER, role="admin"))
    app.include_router(nuclear.router)
    return TestClient(_allow(app), raise_server_exceptions=False), ks


def _routes_for(router):
    """`{(method, path)}` as the router declares them — no mount prefix involved."""
    return {(m, r.path) for r in router.routes for m in getattr(r, "methods", set())}


@pytest.mark.parametrize("declared", [ACTIVATE_KILL_SWITCH, DEACTIVATE_KILL_SWITCH])
def test_the_kill_switch_routes_exist_at_the_declared_paths(declared):
    """The path half of the evidence, asserted against the router rather than a comment.

    `api/nuclear.py` builds its router with **no prefix**, so the decorator path is the
    mounted path — unlike the other modules here, where the requirement is declared as
    `/deposit` and served as `/api/payments/deposit`. Checking the declaration is what makes
    a rename or a re-prefix show up as a red test instead of a silently stale matrix row.
    """
    from api import nuclear

    assert ("POST", declared) in _routes_for(nuclear.router), sorted(_routes_for(nuclear.router))


async def _call_kill_switch(monkeypatch, handler_name: str, *, switch=None, **handler_args):
    """Drive one kill-switch handler with a recording switch, past its role gate.

    Called directly rather than over HTTP on purpose: `Depends(require_role("admin"))` is
    resolved at import, so the only way to stub it from a test is to override the object
    FastAPI already captured — and this file's subject is what the handler reports about the
    switch, not whether the platform's auth middleware works (pinned separately in
    `tests/unit/test_auth_*`). The route's path is asserted immediately above, so the pair
    still covers both halves.
    """
    from api import nuclear

    ks = switch or _Switch()
    monkeypatch.setattr(nuclear, "_get_kill_switch", lambda: ks)
    handler = getattr(nuclear, handler_name)
    return await handler(_user=TokenPayload(sub=USER, role="admin"), **handler_args), ks


async def test_activation_reports_the_switch_rather_than_the_handler(monkeypatch):
    out, ks = await _call_kill_switch(monkeypatch, "activate_kill_switch")

    assert out["status"] == "activated"
    # The body's `kill_switch` is `status()`, not a hand-written dict: a literal would keep
    # saying "engaged" after the object disagreed, which is the one lie an operator cannot
    # afford mid-incident.
    assert out["kill_switch"] == ks.status() == {"engaged": True, "source": "switch"}
    assert ks.calls == [("activate", "manual activation via API")]


async def test_the_reason_reaches_the_switch(monkeypatch):
    out, ks = await _call_kill_switch(monkeypatch, "activate_kill_switch", reason="venue feed desynced")

    assert ks.calls == [("activate", "venue feed desynced")], "the audit trail for a halt is its reason"
    # And supplying a reason must not change what the handler *reports*: the payload's state is read
    # off the switch, so an `activated` that outlives a switch disagreement is the lie this file is
    # named for. Asserted here rather than trusted to the sibling test because a customisation that
    # only misbehaves when a reason is present would otherwise pass.
    assert out["status"] == "activated"
    assert out["kill_switch"] == ks.status()


async def test_a_failed_activation_is_not_reported_as_a_halt(monkeypatch):
    """Trading keeps running when `activate()` throws, so a 200 here would be dangerous.

    The assertion is that no result comes back at all: the handler has no try/except, and the
    moment someone adds one that logs and returns, this test turns red — which is the same
    defect the store-write finding is about, in a different building.
    """
    with pytest.raises(RuntimeError, match="risk bus unavailable"):
        await _call_kill_switch(monkeypatch, "activate_kill_switch", switch=_Switch(fail_activate=True))


async def test_a_refused_resume_token_is_a_403_and_leaves_the_switch_engaged(monkeypatch):
    import fastapi

    from api import nuclear

    ks = _Switch(deny_deactivate=True)
    ks.activate("primed")
    monkeypatch.setattr(nuclear, "_get_kill_switch", lambda: ks)

    with pytest.raises(fastapi.HTTPException) as exc:
        await nuclear.deactivate_kill_switch(token="wrong", _user=TokenPayload(sub=USER, role="admin"))

    assert exc.value.status_code == 403
    assert ks.status()["engaged"] is True, "the halt was released even though the token failed"
    # The priming `activate` is in the log too, and that is the point: the refusal must not
    # have released the halt it was told to keep.
    assert ks.calls == [("activate", "primed"), ("deactivate", "wrong")]


async def test_a_successful_deactivation_reports_the_released_state(monkeypatch):
    out, ks = await _call_kill_switch(
        monkeypatch, "deactivate_kill_switch", switch=_Switch(engaged=True), token="right"
    )

    assert out["status"] == "deactivated"
    assert out["kill_switch"]["engaged"] is False
    assert out["kill_switch"] == ks.status()


# ══════════════════════════════════════════ fiat deposit ══════════════════════════════════════════
@pytest.fixture
def payments_client(monkeypatch):
    from api import payments

    app = FastAPI()
    app.include_router(payments.router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub=USER, role="trader")
    # No Stripe: the provider is chosen from the environment, and the manual branch is the
    # one whose promise ("Funds credited within 1-3 business days") is being examined.
    monkeypatch.delenv("FIAT_PROVIDER", raising=False)
    return TestClient(app, raise_server_exceptions=False), payments


def test_the_deposit_reference_is_unique_and_shaped(payments_client):
    c, _m = payments_client
    first = c.post(_mounted("/api/payments", FIAT_DEPOSIT), json={"amount": 250.0})
    second = c.post(_mounted("/api/payments", FIAT_DEPOSIT), json={"amount": 250.0})

    # 202 Accepted, not 200 OK. Whatever else `WALLET-DEAD` means, the status code is the one
    # part of this route that refuses to overstate: the request was taken, the money was not
    # credited. Asserted here because a future "consistency" change to 200 would remove the
    # only signal the customer gets that nothing has happened yet.
    assert first.status_code == 202, first.text
    refs = [r.json()["reference"] for r in (first, second)]
    assert all(re.fullmatch(r"DEP-[0-9A-F]{16}", ref) for ref in refs), refs
    assert len(set(refs)) == 2, "a double-tap would have produced one reference for two wires"


def test_the_deposit_instruction_repeats_the_same_reference(payments_client):
    """The wire instructions and the top-level reference must agree.

    The reference is the only key that ties a bank transfer to an account, and it appears
    twice in this payload: a mismatch is a deposit nobody can attribute.
    """
    c, _m = payments_client

    res = c.post(_mounted("/api/payments", FIAT_DEPOSIT), json={"amount": 75.5, "method": "bank_transfer"})
    assert res.status_code == 202, res.text
    body = res.json()

    assert body["instructions"]["reference"] == body["reference"]
    assert "75.50" in body["message"], body["message"]


def test_a_deposit_initiation_writes_no_record_at_all(payments_client, monkeypatch):
    """The handler's own WARNING says this creates no record, and the store is where that is
    either true or a lie — so the assertion is on the write, not on the prose.

    Tracked as `WALLET-DEAD`. Asserted rather than fixed: the route issues a reference and
    promises "funds credited within 1-3 business days" for a deposit nothing stores, so the
    answer is to persist the intent, not to soften the copy. When somebody does, this test
    goes red and the finding gets re-measured instead of quietly rotting.
    """
    from api import db_store

    written: list[str] = []
    real = db_store.db_set

    def _spy(key, value, **kw):
        written.append(key)
        return real(key, value, **kw)

    monkeypatch.setattr(db_store, "db_set", _spy)
    c, _m = payments_client

    res = c.post(_mounted("/api/payments", FIAT_DEPOSIT), json={"amount": 10.0})

    assert res.status_code == 202, res.text
    body = res.json()
    assert written == [], f"the deposit was persisted under {written} — re-measure WALLET-DEAD"
    assert body["status"] == "pending"
    assert not {"transaction_id", "balance_after", "credited"} & set(body), (
        "a route that stores nothing may not report a credited amount"
    )


def test_a_non_positive_or_oversized_deposit_is_refused_before_anything_is_issued(
    payments_client,
):
    c, _m = payments_client

    for payload in ({"amount": 0}, {"amount": -5.0}, {"amount": 1e12}):
        res = c.post(_mounted("/api/payments", FIAT_DEPOSIT), json=payload)
        assert res.status_code == 422, f"{payload} produced {res.status_code}: {res.text[:120]}"


# ══════════════════════════════════════════ workspace deposit ══════════════════════════════════════
def _nucleus(monkeypatch):
    """The workspace route with its store recorded, driven as a function.

    Same trade-off as the kill-switch handlers: `_superadmin` is captured at import, so an
    override would have to target the object FastAPI already closed over, and the behaviour
    under test is what the route forwards to `_workspace.deposit`. The path is asserted
    separately in `test_the_workspace_route_is_declared_at_its_documented_path`, and the real
    gate is exercised (not bypassed) by the last test in this file.
    """
    from api import nucleus

    calls: list[dict] = []

    class _Entry:
        """The route returns `entry.to_dict()`, so the double has to be that shape.

        A plain dict here made two tests fail on the missing method rather than on behaviour —
        the same class of fake bug as the `db_set` stubs that returned None.
        """

        def __init__(self, data):
            self._data = data

        def to_dict(self):
            return dict(self._data)

    class _Workspace:
        def deposit(self, **kwargs):
            calls.append(kwargs)
            return _Entry(kwargs)

    monkeypatch.setattr(nucleus, "_workspace", _Workspace())
    return nucleus, calls


def test_the_workspace_route_is_declared_at_its_documented_path():
    from api import nucleus

    declared = _mounted("/api/nucleus", WORKSPACE_DEPOSIT)
    paths = {(m, r.path) for r in nucleus.router.routes for m in getattr(r, "methods", set())}

    assert ("POST", declared) in paths, sorted(paths)


async def test_the_operator_cannot_name_itself_in_the_body(monkeypatch):
    """`operator_id` is the authenticated identity, never the request's.

    The docstring promises this; a test is what makes it a contract. The workspace entry is
    the audit record for who deposited a finding, so a caller-supplied operator id is a way to
    attribute work to somebody else.
    """
    nucleus, calls = _nucleus(monkeypatch)

    out = await nucleus.workspace_deposit(
        {
            "agent_id": "a-1",
            "task_id": "t-1",
            "finding": "risk gate bypassed when the ledger is cold",
            "operator_id": "someone-else",
        },
        user=TokenPayload(sub=USER, role="superadmin"),
    )

    assert calls[-1]["operator_id"] == USER, "the body's identity won"
    assert out["operator_id"] == USER


async def test_the_incomplete_triplet_is_refused_naming_every_missing_field(monkeypatch):
    import fastapi

    nucleus, calls = _nucleus(monkeypatch)

    with pytest.raises(fastapi.HTTPException) as exc:
        await nucleus.workspace_deposit({"agent_id": "a-1"}, user=TokenPayload(sub=USER, role="superadmin"))

    assert exc.value.status_code == 400
    detail = exc.value.detail
    assert all(field in detail for field in ("agent_id", "task_id", "finding")), detail
    assert calls == [], "a rejected entry still reached the workspace"


async def test_the_confidence_default_is_applied_not_deferred(monkeypatch):
    """`confidence` defaults to 0.5 in the route, so an omitted field is a *recorded* 0.5.

    Worth pinning because a default that lands in the store is a claim; a default left to the
    reader of the entry is not.
    """
    nucleus, calls = _nucleus(monkeypatch)

    await nucleus.workspace_deposit(
        {"agent_id": "a-1", "task_id": "t-1", "finding": "x"}, user=TokenPayload(sub=USER, role="superadmin")
    )

    assert calls[-1]["confidence"] == 0.5


def test_the_workspace_gate_is_a_dependency_and_not_a_comment(monkeypatch):
    """Positive control for the override above: without it, the route must not be writable.

    The previous tests all replace `_superadmin`, which would also disable a gate that had
    been deleted — so this one leaves the real gate in place and asserts the request is
    refused. An override that made everything reachable is exactly the harness bug these
    paired tests exist to catch.
    """
    from api import nucleus

    app = FastAPI()
    app.include_router(nucleus.router)
    c = TestClient(app, raise_server_exceptions=False)

    res = c.post(
        _mounted("/api/nucleus", WORKSPACE_DEPOSIT),
        json={"agent_id": "a", "task_id": "t", "finding": "f"},
    )

    # Nothing is overridden on this app, so the real `_superadmin` dependency runs — and the
    # tests above are only meaningful because this one shows the gate exists.
    assert res.status_code in (401, 403), f"the gate let an anonymous write through: {res.status_code}"


# ══════════════════ the five the refusals brought into evidence ══════════════════
#: Declared decorator paths, which is the string `scripts/requirements_traceability.py` indexes a
#: route by. These five moved ABSENT → WEAK when the refusal tests landed, because
#: `tests/integration/test_read_routes_refuse_instead_of_reporting_none.py` reaches the handlers
#: directly (that is how a refusal is asserted without a database or a broker) and names the
#: function rather than the URL. WEAK is the grader declining to credit that as evidence the HTTP
#: surface exists, and it is right to: nothing in that file would notice if
#: `/api/monetization/marketplace/subscriptions` were renamed under the handler.
NEWLY_CITED_BY_REFUSAL_TESTS = [
    ("GET", "/marketplace/subscriptions", "api.monetization"),
    ("DELETE", "/marketplace/subscriptions/{strategy_id}", "api.monetization"),
    ("POST", "/brokers/{broker_id}/reconnect", "api.superadmin.broker_management"),
    ("POST", "/brokers/{broker_id}/disconnect", "api.superadmin.broker_management"),
    ("GET", "/financial/payments", "api.superadmin.financial"),
]


@pytest.mark.parametrize("method,declared,module_name", NEWLY_CITED_BY_REFUSAL_TESTS)
def test_a_refusing_route_is_mounted_where_its_test_claims(method: str, declared: str, module_name: str):
    """The handler the refusal test awaits has to be the one this path resolves to.

    Asserted against `router.routes` with the mount prefix applied by the router itself, because a
    literal `/api/monetization/...` in a test would go stale on a re-prefix while still passing —
    the failure mode that made the matrix ignore prose citations. The two marketplace routes are
    the ones to watch: they were moved off a dead `database.simple_store` import onto
    `api.db_store`, so a rename of either the prefix or the handler would otherwise leave a green
    refusal test guarding an endpoint no client can reach.
    """
    import importlib

    mod = importlib.import_module(module_name)
    prefix = getattr(mod.router, "prefix", "")
    served = _routes_for(mod.router)

    assert (method, prefix + declared) in served, (
        f"{method} {prefix + declared} is not in {module_name}.router — declared {declared!r} is "
        f"what the traceability matrix and the refusal test cite; served paths are {sorted(served)[:8]}"
    )
