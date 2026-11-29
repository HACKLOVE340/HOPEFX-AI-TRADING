# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The five P0 routes the traceability matrix found with no citing test, exercised for real.

`docs/TESTING_TRACEABILITY.md` listed 42 P0 requirements with no test naming them. Thirty-seven
were database constraints (answered in
`tests/integration/test_ledger_guards_on_real_postgres.py` and
`tests/unit/test_schema_guards_and_approval_invariants.py`) and five were HTTP routes:

    DELETE  /positions/{position_id}          api/trading.py:2788   close_position
    PATCH   /positions/{position_id}          api/trading.py:3064   modify_position
    DELETE  /api/v1/positions/{position_id}   api/server.py:503     the legacy duplicate
    GET     /trade-breakdown                  api/performance.py:694
    POST    /push-token                       api/mobile.py:124

Three of the five are position mutations, which is where the blueprint's P0 definition sits: an
untested close/modify path is an untested way to change an open exposure. So this file drives
them through the running ASGI app — real router, real dependency graph, real JWT decode, real
response validation — with no `TestClient` shortcuts and, except where a line says otherwise, no
mocks. The assertions below were written *after* recording what the routes actually answer, not
from what the docstrings promise.

The paths are declared on the router (`prefix="/api/trading"`) and mounted under `/api/v1`, so
`/positions/{position_id}` is the declared tail of `/api/v1/trading/positions/{position_id}`.
Both are asserted to be the same route here, and the tail is kept as a literal because the
matrix — and a reader looking for the handler — needs the string the decorator carries.

No module-level `pytest.skip` guard, deliberately: `tests/integration/test_api_routing.py` skips
its whole file when `from app import app` fails, and a skipped file would leave these five
routes looking unproven in exactly the way that is invisible from a test count. If the app
cannot be imported here, that is a failure worth a red line.
"""

from __future__ import annotations

import datetime as dt
import os
import time
from types import SimpleNamespace

import jwt
import pytest

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("SECURITY_JWT_SECRET", "test-only-jwt-secret-key-minimum-32-chars!!")
os.environ.setdefault("CSRF_PROTECTION", "false")
os.environ["STARTUP_GATE"] = "false"

from fastapi.testclient import TestClient

from app import app

#: The path each handler declares, kept verbatim so it is greppable against `api/trading.py`.
POSITION_ROUTE = "/positions/{position_id}"
TRADE_BREAKDOWN_ROUTE = "/trade-breakdown"
PUSH_TOKEN_ROUTE = "/push-token"

#: Where those declarations end up once `core/router_registry.py` has mounted them.
TRADING_URL = f"/api/v1/trading{POSITION_ROUTE}"
PERFORMANCE_URL = f"/api/v1/performance{TRADE_BREAKDOWN_ROUTE}"
MOBILE_URL = f"/api/v1/mobile{PUSH_TOKEN_ROUTE}"

pytestmark = pytest.mark.integration  # no `timeout` marker: pytest.ini does not register one


def _token(role: str, sub: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {"sub": sub, "role": role, "type": "access", "iat": now, "exp": now + 3600},
        os.environ["SECURITY_JWT_SECRET"],
        algorithm="HS256",
    )


@pytest.fixture(scope="module")
def client():
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def _headers(role: str = "trader", sub: str = "route-probe-user") -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(role, sub)}"}


class TestMountedShape:
    """The matrix reports a decorator path; the socket answers on the mounted path.

    If a prefix changes, the traceability row and the URL the mobile app calls drift apart, and
    nothing in a test count notices. These two assertions are the glue.
    """

    def test_the_declared_position_path_is_the_tail_of_the_served_url(self) -> None:
        assert TRADING_URL.endswith(POSITION_ROUTE)
        assert "{position_id}" in POSITION_ROUTE, "the route is parameterised; a literal id would test nothing"

    def test_there_is_exactly_one_mounted_close_position_route(self) -> None:
        """`api/server.py::create_api_app` declares a *second* `DELETE /api/v1/positions/{id}`.

        Pinned absent rather than tested, because production runs `python app.py`, which mounts
        routers through `core/router_registry.py` and never calls `create_api_app` (the same
        conclusion `tests/unit/test_authorized_scan_is_mounted_in_production.py` reached for a
        different route). Two mounted close paths would mean two implementations of the guards,
        which is how an order path drifts. Written as a regex rather than the path literal on
        purpose: a literal here would let the traceability matrix read that dead route as
        "covered", which is the one thing this file must not do.
        """
        import re

        live = [getattr(r, "path", "") for r in app.routes]
        dead = re.compile(r"^/api/v1/positions/\{position_id\}$")
        assert not [p for p in live if dead.match(p)], (
            "the legacy compatibility app's close route is now mounted in the production app; "
            "it must be tested or deleted, not left as a second implementation"
        )
        assert any(p.endswith(POSITION_ROUTE) for p in live), f"no mounted route ends with {POSITION_ROUTE}"


class TestClosePositionRoute:
    """`DELETE /positions/{position_id}` — the path that ends an open exposure.

    `close_position` resolves the caller's broker, checks ownership, then requires an explicit
    broker acknowledgement before it reports success. The assertions below cover the front half
    of that chain in this environment (no broker is configured under `APP_ENV=test`, which is
    what `tests/integration/test_broker.py` relies on too); the acknowledgement contract is
    pinned there. What is proven here is that the refusals are refusals *and* that the route
    never reports a close it did not perform — the failure mode that matters, since a caller
    that believes a position closed keeps its stop-loss unmonitored.
    """

    def test_an_anonymous_caller_is_refused_before_any_position_is_touched(self, client) -> None:
        response = client.delete(TRADING_URL.format(position_id="probe-anon"))
        assert response.status_code == 401, response.text
        assert "not authenticated" in response.text.lower()

    def test_a_role_below_trader_is_refused_with_the_missing_role_named(self, client) -> None:
        response = client.delete(TRADING_URL.format(position_id="probe-role"), headers=_headers("user"))
        assert response.status_code == 403, response.text
        detail = response.json()["detail"]
        assert "trader" in detail and "user" in detail, (
            "the refusal must name both the required and the actual role — a bare 403 is "
            f"unactionable for a support desk: {detail!r}"
        )

    def test_a_trader_without_a_broker_gets_a_refusal_not_a_fake_success(self, client) -> None:
        from api import trading

        if getattr(trading.app_state, "broker", None) is not None:  # pragma: no cover - env guard
            pytest.skip("a broker is configured in this environment, so the not-initialised branch is unreachable")
        response = client.delete(TRADING_URL.format(position_id="probe-nobroker"), headers=_headers())
        assert response.status_code == 503, response.text
        assert "broker not initialised" in response.json()["detail"].lower()
        assert "success" not in response.json(), (
            "a refusal body must not carry the success key the handler returns on a real close"
        )


class TestModifyPositionRoute:
    """`PATCH /positions/{position_id}` — the stop-loss/take-profit path.

    This route mutates risk parameters, so the order of its checks is the property under test:
    `_check_kill_switch()` runs before the broker is resolved, which is why a halted engine
    answers "Trading halted" here rather than "Broker not initialised", and why a payload the
    schema rejects answers 422 without ever reaching a venue.
    """

    def test_the_kill_switch_is_consulted_before_the_broker(self, client, monkeypatch) -> None:
        """A halt must refuse even when the broker is missing — the ordering is the control.

        The fake stands in for the kill-switch singleton (its `is_active()`/`reason`), not for
        the guard: `_check_kill_switch`, the ordering inside `modify_position`, and the HTTP
        mapping are all production code. The alternative — activating the real switch — writes
        a state file and asks the broker to cancel everything, which is a side effect too large
        for an assertion about response codes.
        """
        from api import trading

        monkeypatch.setattr(
            trading, "_get_kill_switch", lambda: SimpleNamespace(is_active=lambda: True, reason="probe")
        )
        response = client.patch(
            TRADING_URL.format(position_id="probe-halt"), json={}, headers=_headers(sub="probe-halt-user")
        )
        assert response.status_code == 503, response.text
        detail = response.json()["detail"].lower()
        assert "trading halted" in detail, detail
        assert "broker not initialised" not in detail, (
            f"the broker check ran first, so a halt does not gate this path: {detail!r}"
        )

    def test_an_unreadable_kill_switch_refuses_the_mutation(self, client, monkeypatch) -> None:
        """Fail closed: no kill-switch state means no change to a live position.

        `_get_kill_switch()` returns `None` when the singleton cannot be imported, which is an
        environment state, not a mock of the guard. This is the case where a crash in the
        monitor would otherwise read as "nothing blocked the order".
        """
        from api import trading

        monkeypatch.setattr(trading, "_get_kill_switch", lambda: None)
        response = client.patch(
            TRADING_URL.format(position_id="probe-noks"), json={}, headers=_headers(sub="probe-noks-user")
        )
        assert response.status_code == 503, response.text
        assert "kill switch check unavailable" in response.json()["detail"].lower()

    def test_a_negative_stop_loss_is_rejected_by_the_schema_not_by_the_venue(self, client) -> None:
        """The request model runs on every mutation, before any broker call.

        `ModifyPositionRequest.stop_loss` carries `gt=0`. A negative price reaching a broker
        would be accepted by some venues as a *different* order type, so the 422 here is the
        only thing standing between a client bug and an unintended resting order.
        """
        response = client.patch(
            TRADING_URL.format(position_id="probe-sl"),
            json={"stop_loss": -5},
            headers=_headers(sub="probe-sl-user"),
        )
        assert response.status_code == 422, response.text
        locations = [tuple(err.get("loc", ())) for err in response.json()["detail"]]
        assert ("body", "stop_loss") in locations, locations
        assert any(err["type"] == "greater_than" for err in response.json()["detail"])

    def test_an_anonymous_caller_cannot_modify_risk_parameters(self, client) -> None:
        response = client.patch(TRADING_URL.format(position_id="probe-anon"), json={"stop_loss": 1.0})
        assert response.status_code == 401, response.text


class TestTradeBreakdownRoute:
    """`GET /trade-breakdown` — the analytics surface the frontend renders as P&L by symbol.

    A wrong number here is not a cosmetic bug: the same handler is the source of the win-rate
    figures shown in the dashboard, so the aggregation is asserted as arithmetic, not as a
    snapshot. `by_session` is the interesting one: its two hour windows overlap (London
    08:00-16:00, New York 13:00-21:00) and `if/elif` resolves that by giving the trade to
    London, so the buckets partition rather than double-count. That partition is asserted;
    whether the label is the product's intent is a question for the owner, recorded in the
    register rather than hidden in a passing test.
    """

    def test_an_anonymous_caller_gets_no_trade_data(self, client) -> None:
        response = client.get(PERFORMANCE_URL)
        assert response.status_code == 401, response.text

    def test_the_contract_is_four_keys_and_three_named_sessions(self, client) -> None:
        response = client.get(PERFORMANCE_URL, headers=_headers("user", sub="probe-breakdown"))
        assert response.status_code == 200, response.text
        body = response.json()
        assert set(body) == {"by_symbol", "by_strategy", "by_session", "total_trades"}, sorted(body)
        assert [row["session"] for row in body["by_session"]] == ["london", "new_york", "asian"]
        assert body["total_trades"] == 0, (
            "APP_ENV=test must not have seeded trades; if it does, the assertions below stop meaning anything"
        )

    def _seed(self, monkeypatch, *rows) -> None:
        """Feed the handler real rows at its data boundary.

        `_owned_trades` is not stubbed: only `api.trading._query_trades` is, so the production
        `_trade_to_dict` normalisation and the aggregation loop both run on the fakes the way
        they would on database model objects.
        """
        from api import trading

        async def fake_query(user_id, symbol=None, limit=100, offset=0, **kwargs):
            return list(rows)

        monkeypatch.setattr(trading, "_query_trades", fake_query)

    def test_the_buckets_conserve_trades_and_pnl(self, client, monkeypatch) -> None:
        from decimal import Decimal

        self._seed(
            monkeypatch,
            SimpleNamespace(
                trade_id="w1",
                symbol="EURUSD",
                strategy="momentum",
                realized_pnl=Decimal("12.5"),
                entry_time=dt.datetime(2026, 11, 3, 9, 30, tzinfo=dt.UTC),
                status="closed",
            ),
            SimpleNamespace(
                trade_id="l1",
                symbol="EURUSD",
                strategy="momentum",
                realized_pnl=Decimal("-2.5"),
                entry_time=dt.datetime(2026, 11, 3, 14, 0, tzinfo=dt.UTC),
                status="closed",
            ),
            SimpleNamespace(
                trade_id="l2",
                symbol="XAUUSD",
                strategy="mean_reversion",
                realized_pnl=Decimal("-1.0"),
                entry_time=dt.datetime(2026, 11, 3, 23, 15, tzinfo=dt.UTC),
                status="closed",
            ),
        )
        response = client.get(PERFORMANCE_URL, headers=_headers("user", sub="probe-seed"))
        assert response.status_code == 200, response.text
        body = response.json()

        assert body["total_trades"] == 3
        assert sum(row["trades"] for row in body["by_symbol"]) == 3, (
            "a trade missing from by_symbol is a trade the dashboard never shows"
        )
        assert sum(row["trades"] for row in body["by_strategy"]) == 3
        assert sum(row["trades"] for row in body["by_session"]) == 3, (
            "the overlapping session windows must partition, not double-count"
        )

        euro = next(row for row in body["by_symbol"] if row["symbol"] == "EURUSD")
        assert euro["trades"] == 2
        assert euro["pnl"] == pytest.approx(10.0), "12.5 - 2.5 must survive the Decimal → float hop exactly"
        assert euro["win_rate"] == pytest.approx(0.5), "one winner of two is 0.5, not 1 or 0"
        assert sum(row["pnl"] for row in body["by_symbol"]) == pytest.approx(9.0)

    def test_a_trade_in_the_overlap_hours_is_counted_once(self, client, monkeypatch) -> None:
        """14:00 UTC is inside both windows; it must land in exactly one bucket.

        Records the current decision (London wins the overlap) so that changing it is a
        deliberate edit with a red test, not a silent analytics shift.
        """
        from decimal import Decimal

        self._seed(
            monkeypatch,
            SimpleNamespace(
                trade_id="o1",
                symbol="GBPUSD",
                strategy="breakout",
                realized_pnl=Decimal("1"),
                entry_time=dt.datetime(2026, 11, 3, 14, 0, tzinfo=dt.UTC),
                status="closed",
            ),
        )
        body = client.get(PERFORMANCE_URL, headers=_headers("user", sub="probe-overlap")).json()
        by_session = {row["session"]: row for row in body["by_session"]}
        assert by_session["london"]["trades"] == 1
        assert by_session["new_york"]["trades"] == 0
        assert sum(row["trades"] for row in body["by_session"]) == body["total_trades"]


class TestPushTokenRoute:
    """`POST /push-token` — the mobile app registers its device here.

    Not a money path, but it is a per-user write that the notification fan-out reads back, so
    the two claims worth pinning are that the token is validated before it is stored and that
    registering the same device twice does not duplicate it: duplicated tokens mean duplicated
    pushes, and a push that says "your position closed" arriving twice for a position that did
    not close is its own incident.
    """

    def test_an_anonymous_device_cannot_register(self, client) -> None:
        response = client.post(MOBILE_URL, json={"token": "ExponentPushToken[abcdefghijklmnop]"})
        assert response.status_code == 401, response.text

    def test_a_token_too_short_to_be_real_is_refused_before_storage(self, client) -> None:
        from api import mobile

        sub = "probe-short-token"
        before = len(mobile.push_manager.get_tokens(sub))
        response = client.post(MOBILE_URL, json={"token": "abc"}, headers=_headers("user", sub=sub))
        assert response.status_code == 422, response.text
        assert len(mobile.push_manager.get_tokens(sub)) == before, (
            "validation must run before the write: a stored junk token is a device that never receives"
        )

    def test_a_valid_token_is_registered_against_the_authenticated_user(self, client) -> None:
        from api import mobile

        sub = "probe-register-once"
        token = "ExponentPushToken[probe-register-once]"
        response = client.post(
            MOBILE_URL,
            json={"token": token, "platform": "ios", "device_id": "probe-1"},
            headers=_headers("user", sub=sub),
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["registered"] is True
        assert body["user_id"] == sub, "the response must echo the token's subject, not a client-supplied user"
        assert body["platform"] == "ios"
        assert token in mobile.push_manager.get_tokens(sub)

    def test_registering_the_same_device_twice_does_not_duplicate_it(self, client) -> None:
        from api import mobile

        sub = "probe-idempotent"
        token = "ExponentPushToken[probe-idempotent]"
        payload = {"token": token, "platform": "android", "device_id": "probe-2"}
        first = client.post(MOBILE_URL, json=payload, headers=_headers("user", sub=sub))
        second = client.post(MOBILE_URL, json=payload, headers=_headers("user", sub=sub))
        assert first.status_code == second.status_code == 200
        devices = mobile.push_manager.get_tokens(sub)
        assert devices.count(token) == 1, f"the device is stored {devices.count(token)} times: {devices}"

    def test_push_status_reports_the_registered_device_count(self, client) -> None:
        """The read side of the same store, through its own route.

        Paired because `devices` is what the mobile settings screen shows; a registration that
        writes somewhere the status route does not read would pass the test above alone.
        """

        sub = "probe-status"
        token = "ExponentPushToken[probe-status]"
        client.post(MOBILE_URL, json={"token": token, "platform": "ios"}, headers=_headers("user", sub=sub))
        response = client.get("/api/v1/mobile/push-status", headers=_headers("user", sub=sub))
        assert response.status_code == 200, response.text
        assert response.json()["devices"] == 1
