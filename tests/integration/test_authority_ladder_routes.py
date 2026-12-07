# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The authority ladder's three HTTP routes, exercised against the running app.

`artifacts/requirements_traceability.json` listed `GET /authority`, `POST /authority/approval` and
`POST /authority/execute` (`api/nucleus.py:501/516/686`) as P0 requirements with **no citing test at
all**. Those three are the whole human-in-the-loop execution boundary: an AI operator may not run a
production action until a person approved it, the approval is single-use, bound to the approving
operator, level-checked, 2FA-checked, and every attempt is supposed to reach the dispatcher's audit
log. The mechanism had unit-level tests around `ai/authority/ladder.py`; nothing drove it over HTTP,
which is where every one of those properties can be lost by a refactor of the route body.

Assertions were written against what the mounted app answers, not against what the docstrings
promise. Two properties are asserted negatively on purpose — that a request body's `operator_id`
cannot choose the binding, and that a consumed token cannot come back — because those are the two
shapes where an "authorization" endpoint quietly becomes a formality.

The dispatcher's registered actions are `kill_switch`, `deactivate_kill_switch` and
`emergency_stop`. Nothing here dispatches those: a test that flipped the real kill switch would leak
into every later test in the process. Where a successful dispatch is needed, a throwaway action is
registered on the dispatcher and removed in teardown.
"""

from __future__ import annotations

import os
import time
import uuid
from typing import Any

import jwt
import pytest

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("SECURITY_JWT_SECRET", "test-only-jwt-secret-key-minimum-32-chars!!")
os.environ.setdefault("CSRF_PROTECTION", "false")
os.environ["STARTUP_GATE"] = "false"

from ai.authority.ladder import AuthorityLevel, issue_approval
from fastapi.testclient import TestClient

from app import app

#: Imported as a module so the fixtures below can patch the durable store on it.
from api import nucleus

#: The paths `api/nucleus.py` declares, kept verbatim: the traceability matrix cites routes by the
#: string on the decorator, and a reader following the finding looks for the same string.
AUTHORITY_ROUTE = "/authority"
APPROVAL_ROUTE = "/authority/approval"
EXECUTE_ROUTE = "/authority/execute"

#: Where the registry mounts them.
AUTHORITY_URL = f"/api/nucleus{AUTHORITY_ROUTE}"
APPROVAL_URL = f"/api/nucleus{APPROVAL_ROUTE}"
EXECUTE_URL = f"/api/nucleus{EXECUTE_ROUTE}"

pytestmark = pytest.mark.integration


def _token(role: str, sub: str, *, two_factor: bool = False) -> str:
    now = int(time.time())
    claims: dict[str, Any] = {"sub": sub, "role": role, "type": "access", "iat": now, "exp": now + 3600}
    if two_factor:
        # Only ever sent for the throwaway action registered below — never for a real
        # kill-switch action, whose handler would run.
        claims["two_factor_verified"] = True
    return jwt.encode(claims, os.environ["SECURITY_JWT_SECRET"], algorithm="HS256")


def _headers(role: str = "superadmin", sub: str = "ladder-probe", *, two_factor: bool = False) -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(role, sub, two_factor=two_factor)}"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def durable_store(monkeypatch):
    """A working in-process stand-in for the ConfigStore, so these tests test the route.

    The durable store behind `api/nucleus.py` is `core.config_store`, whose writes go to the database.
    In this sandbox those writes fail some of the time (SQLite contention) and the failure is swallowed,
    which would turn a routing-logic assertion into a coin flip about a disk lock. Every test here that
    depends on a token surviving from one request to the next therefore gets a store that behaves, and
    the store's own failure modes are asserted separately in
    `tests/unit/test_approval_store_durability_contract.py` rather than being quietly inherited.
    """

    import threading

    class _Store:
        def __init__(self) -> None:
            self.data: dict[str, Any] = {}
            self._lock = threading.Lock()

        def get(self, key, default=None):
            return self.data.get(key, default)

        def set(self, key, value, changed_by="system"):
            self.data[key] = value
            return True

        def delete(self, key):
            return self.data.pop(key, None) is not None

        def getdel(self, key):
            """`ConfigStore.getdel`'s contract: an atomic take, answered `(handled, value)`.

            `api/nucleus.py::_take_token_record` refuses any store without it (owner
            ruling 2026-11-23: no atomic take, no execution), so a stand-in lacking it
            made every approval answer 403 and left the ladder unmeasured. The lock is
            what makes the pop a single decision; without it the concurrency test below
            would be measuring this fake, not the route.
            """
            with self._lock:
                return True, self.data.pop(key, None)

    store = _Store()
    monkeypatch.setattr(nucleus, "_config_store", store)
    monkeypatch.setattr(nucleus, "_DISTRIBUTED_STORE", True)
    yield store


@pytest.fixture
def action_name() -> str:
    """A unique throwaway action name, so no two tests can read each other's tokens."""
    return f"probe_action_{uuid.uuid4().hex[:10]}"


@pytest.fixture
def dispatched(action_name: str):
    """Register a no-op handler for the probe action, and take it back afterwards.

    Registration is on the real dispatcher, so the route's dispatch path is genuinely traversed.
    The handler records what it was handed, which is how the assertions below check the operator
    binding and the correlation id at the point of execution rather than in the response echo.
    """
    from api.action_dispatcher import action_dispatcher

    seen: list[dict[str, Any]] = []

    def _handler(args: dict[str, Any], *, operator_id: str, context: dict[str, Any]) -> dict[str, Any]:
        seen.append({"args": args, "operator_id": operator_id})
        return {"ok": True, "echo": args}

    action_dispatcher.register(action_name, _handler)
    try:
        yield seen
    finally:
        action_dispatcher.unregister(action_name)
        assert not action_dispatcher.has_handler(action_name), "the probe handler leaked into the process"


class TestTheLadderIsMountedAndGuarded:
    """Before any of the guarantees can hold, the surface has to require a person at all."""

    @pytest.mark.parametrize("base", ("/api/nucleus", "/api/v1/nucleus"))
    def test_the_declared_paths_are_served_under_both_mounted_prefixes(self, client: TestClient, base: str) -> None:
        """Glue between the decorator strings and the URLs the socket answers.

        Asserted over HTTP rather than by walking `app.routes`: `api/nucleus` is reachable under both its
        own prefix and the registry's `/api/v1` mount, and a top-level route scan sees only one of them
        because the other arrives as a `Mount` whose children are not in that list. Measuring the table
        reported a working route as missing, which is the same error shape as counting a mention. If a
        prefix moves, the matrix row and the operator's client drift apart and no test count notices —
        the trap `tests/integration/test_p0_routes_that_had_no_citing_test.py` pins for the trading routes.
        """
        response = client.get(f"{base}{AUTHORITY_ROUTE}", headers=_headers())
        assert response.status_code == 200, (
            f"{base}{AUTHORITY_ROUTE} answered {response.status_code}: {response.text[:120]}"
        )
        assert response.headers.get("content-type", "").startswith("application/json"), (
            f"{base}{AUTHORITY_ROUTE} answered {response.headers.get('content-type')!r}: the SPA catch-all "
            "is swallowing an API path, so the route looks alive to a browser and is unusable to the "
            "operator console that needs it"
        )
        assert "current_level" in response.json()
        for method, url in (("post", APPROVAL_URL), ("post", EXECUTE_URL)):
            probe = getattr(client, method)(f"{base}{url}", json={}, headers=_headers())
            assert probe.status_code != 404, f"{method.upper()} {base}{url} is not served at this prefix"

    def test_anonymous_callers_get_no_ladder(self, client: TestClient) -> None:
        """A 200 here would mean the whole ladder is advisory."""
        for method, url, kwargs in (
            ("get", AUTHORITY_URL, {}),
            ("post", APPROVAL_URL, {"json": {}}),
            ("post", EXECUTE_URL, {"json": {}}),
        ):
            response = getattr(client, method)(url, **kwargs)
            assert response.status_code in (401, 403), (
                f"{method.upper()} {url} answered {response.status_code} to an anonymous caller"
            )

    def test_a_superuser_in_another_role_cannot_approve_its_own_execution(self, client: TestClient) -> None:
        """`admin` is one rank below `superadmin`; the ladder must not treat that as a rounding error.

        The refusal is asserted as *not 2xx* rather than one specific code: `HTTPBearer(auto_error=True)`
        and the role check can both answer 403, and pinning the number would invite a change that makes
        them indistinguishable from a success.
        """
        response = client.post(APPROVAL_URL, json={"action": "anything"}, headers=_headers(role="admin"))
        assert response.status_code not in (200, 201), f"an admin minted its own approval token: {response.text[:200]}"

        response = client.get(AUTHORITY_URL, headers=_headers(role="admin"))
        assert response.status_code in (403, 401), f"an admin read the ladder: {response.text[:200]}"


class TestApprovalIssuance:
    """What the approval endpoint will and will not hand out."""

    def test_an_action_less_request_is_refused_by_name(self, client: TestClient) -> None:
        response = client.post(APPROVAL_URL, json={"level": "execute_approved"}, headers=_headers())
        assert response.status_code == 400
        assert "action is required" in response.text, response.text

    def test_an_unknown_level_is_refused_rather_than_defaulted(self, client: TestClient) -> None:
        """Defaulting an unparseable level to the highest rank is the classic escalation here."""
        response = client.post(APPROVAL_URL, json={"action": "whatever", "level": "godmode"}, headers=_headers())
        assert response.status_code == 400
        assert "Unknown level" in response.text, response.text

    def test_the_operator_is_the_caller_and_never_the_body(
        self, client: TestClient, action_name: str, dispatched: list
    ) -> None:
        """The one sentence in this file that most deserves a test.

        The route's own comment says the operator id is "ALWAYS the authenticated user". If a body field
        could choose it, an approval token minted by one operator could be handed to another and the
        binding would be theatre: `is_valid` and the gate's operator comparison would both pass.
        """
        forged = "someone-else"
        response = client.post(
            APPROVAL_URL,
            json={"action": action_name, "level": "execute_approved", "operator_id": forged},
            headers=_headers(sub="ladder-probe"),
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body.get("operator_id", "ladder-probe") != forged, (
            "the approval response reports a caller-supplied operator"
        )

        # And the forged identity cannot be used to consume it: the token is bound to the caller.
        other = client.post(
            EXECUTE_URL,
            json={"action": action_name, "approval_token": body["token"], "operator_id": forged},
            headers=_headers(sub="ladder-probe", two_factor=True),
        )
        # `dispatched` registers a handler for the probe action so the route may reach its success path.
        # Without one, a correct authorization ends in a dispatch refusal (500) and this assertion would
        # be about the dispatcher's registry rather than about the operator binding.
        assert other.status_code == 200, other.text
        assert other.json()["operator_id"] == "ladder-probe", "execution attributed itself to the body's operator_id"


class TestExecutionBoundary:
    """The refusal paths, each named for what it refused."""

    def test_execution_without_a_token_is_refused_before_anything_runs(self, client: TestClient) -> None:
        response = client.post(EXECUTE_URL, json={"action": "anything"}, headers=_headers())
        assert response.status_code == 400
        assert "approval_token is required" in response.text, response.text

    def test_a_forged_token_is_refused_with_its_own_reason(self, client: TestClient) -> None:
        response = client.post(
            EXECUTE_URL,
            json={"action": "anything", "approval_token": "not-a-real-token"},
            headers=_headers(two_factor=True),
        )
        assert response.status_code == 403
        assert "not found" in response.text or "different operator" in response.text, response.text

    def test_a_token_for_another_action_does_not_authorise_this_one(self, client: TestClient, action_name: str) -> None:
        """Action binding: the approval must be for the action executed, not merely an approval."""
        issued = client.post(APPROVAL_URL, json={"action": action_name}, headers=_headers()).json()
        response = client.post(
            EXECUTE_URL,
            json={"action": f"{action_name}_other", "approval_token": issued["token"]},
            headers=_headers(two_factor=True),
        )
        assert response.status_code == 403
        assert "mismatch" in response.text, (
            "a mismatched action was refused without naming the mismatch, so an operator cannot tell "
            f"which action they burned a token on: {response.text[:200]}"
        )

    def test_a_token_at_the_wrong_level_is_refused(self, client: TestClient, action_name: str) -> None:
        issued = client.post(APPROVAL_URL, json={"action": action_name, "level": "prepare"}, headers=_headers()).json()
        response = client.post(
            EXECUTE_URL,
            json={"action": action_name, "approval_token": issued["token"], "level": "execute_approved"},
            headers=_headers(two_factor=True),
        )
        assert response.status_code == 403
        assert "level" in response.text.lower(), response.text

    def test_no_two_factor_means_no_production_grade_execution(self, client: TestClient, action_name: str) -> None:
        """The 2FA claim is read from the token, never from the body.

        `body.get("two_factor_verified")` would let the caller assert its own second factor, which is
        the shape this assertion exists to keep out.
        """
        issued = client.post(APPROVAL_URL, json={"action": action_name}, headers=_headers()).json()
        response = client.post(
            EXECUTE_URL,
            json={"action": action_name, "approval_token": issued["token"], "two_factor_verified": True},
            headers=_headers(two_factor=False),
        )
        assert response.status_code == 403
        assert "two-factor" in response.text.lower(), (
            f"a body claim was either honoured or the 2FA refusal lost its reason: {response.text[:200]}"
        )

    def test_a_consumed_token_cannot_be_replayed(self, client: TestClient, action_name: str, dispatched: list) -> None:
        """Single use, asserted at the strongest point: after a *successful* execution.

        A token that survives its own success is a bearer credential for the rest of its TTL, and the
        whole ladder reduces to "say it once, do it many times".
        """
        issued = client.post(APPROVAL_URL, json={"action": action_name}, headers=_headers()).json()
        first = client.post(
            EXECUTE_URL,
            json={"action": action_name, "approval_token": issued["token"]},
            headers=_headers(two_factor=True),
        )
        assert first.status_code == 200, first.text
        assert first.json()["authorized"] is True and first.json()["dispatched"] is True

        second = client.post(
            EXECUTE_URL,
            json={"action": action_name, "approval_token": issued["token"]},
            headers=_headers(two_factor=True),
        )
        assert second.status_code == 403, f"a consumed approval token was accepted a second time: {second.text[:200]}"
        assert len(dispatched) == 1, f"the handler ran {len(dispatched)} times for one approval"

    def test_the_execution_is_attributed_and_correlated_in_the_dispatch_audit(
        self, client: TestClient, action_name: str, dispatched: list
    ) -> None:
        """`correlation_id` is the approval token: the audit line ties to the human who approved.

        Without this the audit log records that something ran, which is not the same evidence. The
        entry is read from the dispatcher, not from the response, because the response is a claim the
        route makes about itself.
        """
        from api.action_dispatcher import action_dispatcher

        issued = client.post(APPROVAL_URL, json={"action": action_name}, headers=_headers()).json()
        response = client.post(
            EXECUTE_URL,
            json={"action": action_name, "approval_token": issued["token"], "action_args": {"why": "probe"}},
            headers=_headers(two_factor=True),
        )
        assert response.status_code == 200, response.text
        entry = next(
            (e for e in action_dispatcher.get_audit(limit=20) if e.get("correlation_id") == issued["token"]), None
        )
        assert entry is not None, "no dispatch audit entry carries the approval token as its correlation id"
        assert entry["status"] == "completed", entry
        assert entry["operator_id"] == "ladder-probe", (
            f"the audit names {entry['operator_id']!r}, not the authenticated caller"
        )
        assert dispatched[0]["args"] == {"why": "probe"}, (
            "the handler did not receive the action_args the request carried"
        )
        assert dispatched[0]["operator_id"] == "ladder-probe", (
            "the handler was told a different operator than the caller"
        )

    def test_an_action_with_no_handler_never_reports_success(self, client: TestClient, action_name: str) -> None:
        """`authorized: true` without a dispatch would be the most dangerous line this file could read.

        The dispatcher refuses an unimplemented action; the route turns that into an error. The status
        code it chooses is a separate question (a client-shaped refusal is 4xx, and `500` is filed as
        its own finding), so this asserts what must hold in every version: no success body, no
        execution.
        """
        issued = client.post(APPROVAL_URL, json={"action": f"{action_name}_unregistered"}, headers=_headers()).json()
        response = client.post(
            EXECUTE_URL,
            json={"action": f"{action_name}_unregistered", "approval_token": issued["token"]},
            headers=_headers(two_factor=True),
        )
        assert response.status_code >= 400, (
            f"an action with no handler reported {response.status_code}: {response.text[:200]}"
        )
        body = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
        assert body.get("dispatched") is not True, "the route said `dispatched: true` for an action nothing implements"


class TestSingleUseUnderConcurrency:
    """The reason this file exists alongside the register finding.

    `_consume_approval` documented an atomic get-and-delete. On the durable
    ConfigStore path it was `get()` then `delete()` — two statements — so two
    overlapping requests could both read one approval and both execute. This is
    that race, as a test: it is the only form the guarantee can be checked in,
    because a claim in a docstring is not evidence.
    """

    def test_two_workers_cannot_both_spend_one_approval(self, durable_store, action_name) -> None:
        import threading
        import time as _time
        from types import SimpleNamespace

        from api import nucleus

        tok = f"race-{uuid.uuid4().hex[:8]}"
        now = _time.time()
        record = {
            "action": action_name,
            "granted_level": "execute_approved",
            "operator_id": "race-probe",
            "created_at": now,
            "expires_at": now + 300,
        }
        store = durable_store
        store.data[f"{nucleus._APPROVAL_TOKEN_PREFIX}{tok}"] = record
        store.data[nucleus._APPROVAL_STORE_INDEX_KEY] = [tok]

        # Widen the window so the test cannot pass by accident. `get()` normally
        # returns instantly, and a race that never interleaves proves nothing;
        # parking inside the read for 60 ms is what makes "exactly one winner"
        # a result rather than a coincidence.
        real_get = store.get
        timeline: list[tuple[str, float]] = []

        def slow_get(key, default=None):
            timeline.append(("read-start", _time.monotonic()))
            value = real_get(key, default)
            _time.sleep(0.06)
            return value

        store.get = slow_get  # type: ignore[method-assign]
        got: list[dict] = []
        barrier = threading.Barrier(2)
        caller = SimpleNamespace(sub="race-probe")

        def worker() -> None:
            barrier.wait()
            timeline.append(("enter", _time.monotonic()))
            result = nucleus._consume_approval(tok, caller)
            if result is not None:
                got.append(result)
            timeline.append(("exit", _time.monotonic()))

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()

        assert len(got) == 1, (
            f"one human approval authorised {len(got)} executions of a {action_name!r}-class action; "
            "single-use is not enforced on the durable store path"
        )
        # Both readers were inside the function before either left it — so the
        # single winner above came from the retirement being serialized, not from
        # the threads happening to run one after the other.
        enters = sorted(ts for kind, ts in timeline if kind == "enter")
        exits = sorted(ts for kind, ts in timeline if kind == "exit")
        assert len(enters) == 2 and len(exits) == 2, timeline
        assert enters[1] < exits[0], f"the workers never overlapped, so the race was not exercised: {timeline}"
        assert store.data.get(f"{nucleus._APPROVAL_TOKEN_PREFIX}{tok}") is None, "the spent token is still live"

    def test_an_approval_that_cannot_be_recorded_is_not_handed_out(self, client, monkeypatch, action_name) -> None:
        """A store that refuses the write must produce a 503, not an unredeemable token.

        `_save_approval_store` used to swallow both an exception and
        `ConfigStore.set`'s False return, so the failure surfaced at execution
        time as "Approval token not found" — the same answer a forged token
        gets, which sends an operator looking in exactly the wrong direction.
        """
        from api import nucleus

        class _Refusing:
            def get(self, key, default=None):
                return default

            def set(self, key, value, changed_by="system"):
                return False

            def delete(self, key):
                return False

        monkeypatch.setattr(nucleus, "_config_store", _Refusing())
        monkeypatch.setattr(nucleus, "_DISTRIBUTED_STORE", True)
        response = client.post(APPROVAL_URL, json={"action": action_name}, headers=_headers())
        assert response.status_code == 503, (response.status_code, response.text[:200])
        assert "token" not in response.json(), (
            f"an approval was handed out that storage never recorded: {response.text[:200]}"
        )
        assert "not recorded" in response.text or "unavailable" in response.text.lower(), response.text[:200]


class TestLadderReadout:
    """The endpoint an operator uses to decide whether to trust what they are about to approve."""

    def test_the_readout_is_the_callers_own_context(self, client: TestClient) -> None:
        response = client.get(AUTHORITY_URL, headers=_headers(sub="readout-probe"))
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["operator_id"] == "readout-probe", "the ladder readout reported someone else's context"
        assert body["current_level"] == str(AuthorityLevel.ANALYSE), (
            f"a superadmin context reports {body['current_level']!r}; the gate is built at ANALYSE, "
            "and anything higher here would mean approvals are optional"
        )
        assert body["require_2fa"] is True, "the readout says 2FA is not required, while execution requires it"

    def test_the_ladder_lists_every_level_the_gate_knows(self, client: TestClient) -> None:
        """A readout missing the level that refuses you is a readout that cannot explain a refusal."""
        response = client.get(AUTHORITY_URL, headers=_headers())
        ladder = response.json()["ladder"]
        assert isinstance(ladder, list) and ladder, f"empty ladder readout: {ladder!r}"
        described = repr(ladder).lower()
        for level in ("observe", "analyse", "prepare", "execute_sandbox", "execute_approved", "restricted"):
            assert level in described, f"the readout omits {level!r}, so an operator cannot see where they stand"


def test_an_expired_approval_token_is_refused_at_the_gate() -> None:
    """Unit-level by design: the TTL is 300 s and no HTTP test should sleep to reach it.

    `is_valid(now=…)` is the only honest way to test a clock rule. The route re-checks expiry from the
    durable record before the gate runs, and that half is asserted by the shape of the refusal text
    rather than by a five-minute wait.
    """
    from ai.authority.ladder import ApprovalToken

    token = issue_approval("some_action", AuthorityLevel.EXECUTE_APPROVED, "op-1")
    now = token.created_at
    assert token.is_valid("some_action", now=now) is True
    assert token.is_valid("some_action", now=token.expires_at + 1) is False, "a token past its expiry still validates"
    assert isinstance(token, ApprovalToken)
    assert token.expires_at - token.created_at == pytest.approx(300.0, abs=1.0), (
        "the approval TTL drifted; the durable store's eviction and every 'expired' refusal assume ~300s"
    )
