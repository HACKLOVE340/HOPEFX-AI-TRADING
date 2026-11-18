"""Copy trading: opening a relationship, re-pricing it, stopping it, and what the leaderboard says.

Three routes that share one number. `POST /api/social/copy/{trader_id}` opens a
relationship with an allocation, `PATCH /api/copy/{trader_id}/allocation` changes that
allocation afterwards, and `DELETE /api/social/copy/{trader_id}` stops it — and only the
first two existed with tests, while the field they write is how much of a follower's
money follows a stranger's trades.

The PATCH accepted a bare `dict`:

    record["allocation_amount"] = body.get("allocation_amount", record.get("allocation_amount", 0))

so `{"allocation_amount": -5000}` stored a negative allocation and `{"allocation_amount": 0}`
froze the money without the relationship ever being stopped or recorded as stopped. The
opening route had validated the same field with `gt=0` since F-137, which is the shape
of the bug: one writer checked, the other did not, so the guarded path could be undone
by the unguarded one. `CopyAllocationBody` gives them the same rule, and a rejected
PATCH changes nothing — validation runs before the record is touched.

Tests run as `admin`, because admins bypass the plan gate (`_resolve_plan_and_raise`)
rather than needing a subscription row; `require_plan("professional")` has its own
coverage, and pretending to be a subscriber here would test the fixture instead of
the route.
"""

from __future__ import annotations

import os
import time

import jwt
import pytest
from fastapi.testclient import TestClient

from api.social_feed import _copy_alias_router, _copy_relationships
from app import app

JWT_SECRET = os.getenv("SECURITY_JWT_SECRET", "test-only-jwt-secret-key-minimum-32-chars!!")
JWT_ALG = os.getenv("JWT_ALGORITHM", "HS256")


# One constant per declared route path, in the router's own template form. The
# concrete URLs below are built from these, which keeps every call site naming the
# route it claims to cover — the traceability matrix matches on the templated path,
# and a test that only ever spells `/api/copy/trader-one` would not count as covering
# `PATCH /api/copy/{trader_id}/allocation` no matter how many times it hits it.
COPY_START = "/api/social/copy/{trader_id}"
COPY_STOP_BY_ID = "/api/social/copy/{copy_id}"
COPY_STOP_BY_TRADER = "/api/copy/{trader_id}"
COPY_ALLOCATION = "/api/copy/{trader_id}/allocation"
LEADERBOARD_STATS = "/api/leaderboard/{trader_id}/stats"
TRADER = "trader-one"


def _url(template: str, **parts) -> str:
    return template.format(**parts)


def _token(role: str = "admin") -> dict:
    now = int(time.time())
    tok = jwt.encode(
        {
            "sub": f"copy-{role}@hopefx.io",
            "user_id": f"copy-{role}",
            "role": role,
            "type": "access",
            "iat": now,
            "exp": now + 3600,
        },
        JWT_SECRET,
        algorithm=JWT_ALG,
    )
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture(autouse=True)
def isolated_copies(monkeypatch):
    """One test's relationships must not be another's starting state.

    `_user_copies` re-reads from the configuration store whenever the process-global
    dict has no entry, and `_save_copies` writes back to it — so clearing the dict
    alone hands the next test whatever the last one persisted, which is how a
    "404 for an unknown trader" assertion ended up counting two records. Both ends
    are switched off and the dict is restored afterwards, because it is module
    state shared with the rest of the suite.
    """
    import api.social_feed as feed

    saved = dict(_copy_relationships)
    _copy_relationships.clear()
    monkeypatch.setattr(feed, "db_get", lambda key: None)
    monkeypatch.setattr(feed, "db_set", lambda *a, **k: None)
    # `subscribe` refuses when the durable write reports failure, and it goes through
    # `api.db_store.db_set_or_refuse`, which reads `db_set` from *its own* module —
    # patching `feed.db_set` alone would leave the refusal path driven by the real store
    # (which has none here) instead of by this fixture. The no-op therefore has to be
    # installed where the helper looks, and it has to answer `True`: "recorded", so the
    # tests keep exercising the relationship logic rather than the outage branch.
    monkeypatch.setattr("api.db_store.db_set", lambda *a, **k: True)
    yield _copy_relationships
    _copy_relationships.clear()
    _copy_relationships.update(saved)


@pytest.fixture
def copying(client):
    """Open a relationship and hand back its trader id and the record."""
    r = client.post(_url(COPY_START, trader_id=TRADER), json={"allocation_amount": 1000.0}, headers=_token())
    assert r.status_code == 201, (r.status_code, r.text[:200])
    return r.json()


class TestOpeningARelationship:
    def test_anonymous_is_refused(self, client):
        assert client.post(_url(COPY_START, trader_id=TRADER), json={"allocation_amount": 1000.0}).status_code in (
            401,
            403,
        )

    def test_a_numeric_string_is_accepted_as_the_number_it_states(self, client, isolated_copies):
        """Coercion, pinned so the next test's "strict" claim stays honest.

        `float` under pydantic lax mode takes `"1000"` as 1000.0. That is money, so
        it is not the defect this file is about, and pretending otherwise would let
        the real hole hide behind a rejected-but-harmless case.
        """
        r = client.post(_url(COPY_START, trader_id="trader-num"), json={"allocation_amount": "1000"}, headers=_token())
        assert r.status_code == 201, (r.status_code, r.text[:200])
        assert r.json()["allocation_amount"] == 1000.0

    @pytest.mark.parametrize("amount", [0, -5000.0, -0.01, None], ids=["zero", "negative", "epsilon", "null"])
    def test_an_allocation_that_is_not_positive_money_is_refused(self, client, amount):
        body = {} if amount is None else {"allocation_amount": amount}
        r = client.post(_url(COPY_START, trader_id=TRADER), json=body, headers=_token())
        assert r.status_code == 422, (r.status_code, r.text[:200])
        assert r.json()["detail"], "a validation refusal that names no field is undiagnosable"

    def test_the_record_carries_what_the_caller_asked_for(self, client, copying):
        assert copying["trader_id"] == "trader-one"
        assert copying["allocation_amount"] == 1000.0
        assert copying["status"] == "active"
        assert copying["id"], "no id means the caller cannot stop this relationship later"

    def test_a_second_request_for_the_same_trader_does_not_double_the_allocation(self, client, copying):
        """Idempotency is a money property here, not a convenience.

        Two records for one trader means one signal is executed twice, so the
        follower is leveraged without having asked to be. The docstring promises
        the existing record comes back; `len(...) == 1` is the part that matters.
        """
        again = client.post(_url(COPY_START, trader_id=TRADER), json={"allocation_amount": 5000.0}, headers=_token())
        assert again.status_code == 201, again.text[:200]
        assert again.json()["id"] == copying["id"], "a re-POST created a second relationship"
        assert again.json()["allocation_amount"] == 1000.0, (
            "a re-POST re-priced an open relationship; the caller never asked for that"
        )
        assert len(_copy_relationships["copy-admin@hopefx.io"]) == 1

    def test_two_traders_are_two_relationships(self, client, copying):
        r = client.post(_url(COPY_START, trader_id="trader-two"), json={"allocation_amount": 250.0}, headers=_token())
        assert r.status_code == 201
        assert len(_copy_relationships["copy-admin@hopefx.io"]) == 2


class TestRePricingARelationship:
    def test_a_valid_allocation_updates_the_record_and_persists(self, client, copying):
        r = client.patch(_url(COPY_ALLOCATION, trader_id=TRADER), json={"allocation_amount": 250.5}, headers=_token())
        assert r.status_code == 200, (r.status_code, r.text[:200])
        assert r.json()["allocation_amount"] == 250.5
        stored = _copy_relationships["copy-admin@hopefx.io"][0]
        assert stored["allocation_amount"] == 250.5, "the answer said it changed and the record did not"

    @pytest.mark.parametrize(
        "amount", [0, -5000.0, -0.01, "lots", None], ids=["zero", "negative", "epsilon", "string", "null"]
    )
    def test_an_allocation_that_is_not_positive_money_is_refused(self, client, copying, amount):
        """The hole this test exists to keep shut.

        `{"allocation_amount": -5000}` used to return `{"success": true}`, and the
        stored allocation is the amount of the follower's capital that follows this
        trader, so a negative is a position on the opposite side of every trade the
        trader makes and a zero is a relationship that is open, copying nothing, and
        recorded nowhere as stopped. Same rule as the opening route, same 422.
        """
        body = {} if amount is None else {"allocation_amount": amount}
        r = client.patch(_url(COPY_ALLOCATION, trader_id=TRADER), json=body, headers=_token())
        assert r.status_code == 422, (
            f"{r.status_code}: the alias route accepted {body!r}; the record now holds "
            f"{_copy_relationships['copy-admin@hopefx.io'][0]['allocation_amount']!r}"
        )

    def test_a_refused_update_leaves_the_previous_allocation_in_force(self, client, copying):
        """A rejected write must be no write at all.

        Half-applied money is worse than a refusal: the caller sees 422 and retries
        while the account has already been re-priced.
        """
        client.patch(_url(COPY_ALLOCATION, trader_id=TRADER), json={"allocation_amount": 700.0}, headers=_token())
        client.patch(_url(COPY_ALLOCATION, trader_id=TRADER), json={"allocation_amount": -1.0}, headers=_token())
        assert _copy_relationships["copy-admin@hopefx.io"][0]["allocation_amount"] == 700.0

    def test_an_unknown_or_stopped_trader_is_404_not_a_new_record(self, client, copying):
        r = client.patch(
            _url(COPY_ALLOCATION, trader_id="never-existed"), json={"allocation_amount": 10.0}, headers=_token()
        )
        assert r.status_code == 404, (r.status_code, r.text[:200])
        assert len(_copy_relationships["copy-admin@hopefx.io"]) == 1, (
            "a PATCH for an unknown trader created a relationship"
        )

    def test_anonymous_is_refused(self, client, copying):
        assert client.patch(_url(COPY_ALLOCATION, trader_id=TRADER), json={"allocation_amount": 10.0}).status_code in (
            401,
            403,
        )

    def test_the_route_is_mounted_and_not_spa_shadowed(self, client):
        """Pinned through the app's route table, because the handler answers 200 with
        JSON for the real route and HTML for the catch-all."""
        paths = {r.path for r in _copy_alias_router.routes if hasattr(r, "methods")}
        assert "/api/copy/{trader_id}/allocation" in paths, (
            f"the alias route is not where the test aims: {sorted(paths)}"
        )
        r = client.patch(_url(COPY_ALLOCATION, trader_id=TRADER), json={"allocation_amount": 1.0})
        assert "text/html" not in r.headers.get("content-type", ""), "the SPA catch-all answered the PATCH"


class TestStoppingARelationship:
    """Both stop paths, which key on different things.

    `/api/social/copy/{copy_id}` takes the record id and `/api/copy/{trader_id}` takes
    the trader, so a client holding one cannot address the other. That is worth
    pinning because the PATCH re-prices by *trader id* and matches on
    `status == "active"`: if a stop left the record active under that trader key, the
    follower keeps taking trades after believing they have stopped copying.
    """

    def test_stop_by_copy_id_is_recorded_rather_than_deleted(self, client, copying):
        """A hard delete would erase the record the follower needs to explain past trades."""
        r = client.delete(_url(COPY_STOP_BY_ID, copy_id=copying["id"]), headers=_token())
        assert r.status_code == 200, (r.status_code, r.text[:200])
        rec = _copy_relationships["copy-admin@hopefx.io"][0]
        assert rec["status"] == "stopped"
        assert rec["stopped_at"], "a stop with no timestamp cannot be ordered against the trades"
        assert rec["allocation_amount"] == 1000.0, "stopping also rewrote the amount"

    def test_stop_by_trader_id_reaches_the_same_record(self, client, copying):
        r = client.delete(_url(COPY_STOP_BY_TRADER, trader_id=TRADER), headers=_token())
        assert r.status_code == 200, (r.status_code, r.text[:200])
        assert r.json()["trader_id"] == "trader-one"
        assert _copy_relationships["copy-admin@hopefx.io"][0]["status"] == "stopped"

    def test_the_trader_key_is_not_accepted_by_the_copy_id_route(self, client, copying):
        """Not a bug to fix, a hazard to know about: the wrong key is a 404, not a stop.

        A caller that "stopped" copying this way still has an active relationship, so
        the refusal has to be the observable outcome rather than a 200 saying stopped.
        """
        r = client.delete(_url(COPY_STOP_BY_ID, copy_id=TRADER), headers=_token())
        assert r.status_code == 404, (r.status_code, r.text[:200])
        assert _copy_relationships["copy-admin@hopefx.io"][0]["status"] == "active"

    def test_a_stopped_relationship_takes_no_more_allocation(self, client, copying):
        client.delete(_url(COPY_STOP_BY_TRADER, trader_id=TRADER), headers=_token())
        r = client.patch(_url(COPY_ALLOCATION, trader_id=TRADER), json={"allocation_amount": 999.0}, headers=_token())
        assert r.status_code == 404, (
            f"a closed relationship still accepted a re-pricing: {r.status_code} {r.text[:120]}"
        )
        assert _copy_relationships["copy-admin@hopefx.io"][0]["allocation_amount"] == 1000.0

    def test_stopping_twice_is_a_404_not_a_second_stop(self, client, copying):
        client.delete(_url(COPY_STOP_BY_TRADER, trader_id=TRADER), headers=_token())
        assert client.delete(_url(COPY_STOP_BY_TRADER, trader_id=TRADER), headers=_token()).status_code == 404

    def test_anonymous_is_refused(self, client, copying):
        assert client.delete(_url(COPY_STOP_BY_TRADER, trader_id=TRADER)).status_code in (401, 403)


class TestLeaderboardStats:
    def _patch_identities(self, monkeypatch, rows):
        from api import profiles

        monkeypatch.setattr(profiles, "list_traders_for_ranking", lambda limit=100: list(rows))

    def test_a_trader_that_is_not_there_is_a_404_rather_than_zeros(self, client, monkeypatch):
        """The refusal is the assertion.

        This route once answered 200 with `total_trades: 0, win_rate: 0.0,
        sharpe_ratio: 0.0` for anyone it could not find, which is indistinguishable
        from a real trader with no history and reads as "this one is unproven" to
        someone deciding whom to copy. 404 says the deployment does not know.
        """
        self._patch_identities(monkeypatch, [])
        r = client.get(_url(LEADERBOARD_STATS, trader_id="ghost"))
        assert r.status_code == 404, (r.status_code, r.text[:200])
        assert "detail" in r.json()

    def test_known_but_unmeasured_says_so_instead_of_reporting_zero_win_rate(self, client, monkeypatch):
        self._patch_identities(
            monkeypatch,
            [{"trader_id": "trader-one", "username": "one", "plan": "professional", "created_at": None}],
        )
        import api.social_feed as feed

        async def _no_rows(period, limit=100):
            return []

        monkeypatch.setattr(feed, "_ranked_traders", _no_rows)
        r = client.get(_url(LEADERBOARD_STATS, trader_id=TRADER))
        assert r.status_code == 200, r.text[:200]
        body = r.json()
        assert body["measured"] is False, body
        # The distinction that matters: a count of zero is a fact, a rate of zero is not.
        assert body["total_trades"] == 0
        assert body["win_rate"] is None, "a zero win rate is a measurement claim, not an absence of data"
        assert body["sharpe_ratio"] is None
        assert body["note"], "an unmeasured answer has to say what it means"

    def test_the_stats_route_is_public_because_the_leaderboard_page_is(self, client, monkeypatch):
        """Not an oversight to "fix": who is good at this is the product's public claim."""
        self._patch_identities(monkeypatch, [])
        assert client.get(_url(LEADERBOARD_STATS, trader_id="anyone")).status_code == 404, (
            "the stats route started requiring a token, which breaks the public leaderboard page"
        )
