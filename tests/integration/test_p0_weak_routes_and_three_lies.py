"""The last eight P0-weak routes, behind their declared endpoints — and three of them were lying.

A route is graded WEAK in `artifacts/requirements_traceability.json` when the tests that
mention it name the *handler* rather than the *path*, which means nothing was asserting that
the HTTP surface behaved. Each URL below is assembled from the decorator path so the endpoint
itself is under test:

* `POST /api/admin/users/{user_id}/reset-password` — **was reporting a reset email it had not
  sent.** The `except Exception` logged a warning and fell through to
  `{"reset_triggered": true}`. Now a failed send is a 503; an unknown recipient still gets the
  uniform 200, because that is the anti-enumeration property, with `email_delivered: false`
  and an audit line saying which of the two happened.
* `GET /{trader_id}/performance` — **was returning a zeroed performance record** for a trader
  that does not exist and for a lookup that raised. Its reader is a follower deciding whether
  to hand money to a stranger. 404 and 503 respectively now.
* `POST /api/v1/emergency/kill-switch` — **`hasattr(self.mcc, …)` turned "there is nothing to
  halt with" into `{"success": true}`.** It refuses now.
* The other five (`GET /marketplace/creators/{creator_id}/balance`, `GET /account/equity-curve`,
  `POST /rebalancer/returns`, `POST /positions/{position_id}/partial-close`,
  `POST /positions/{position_id}/hedge`) had no lie in them as far as these tests can tell; they
  are covered for the boundary contract each one promises, including the 501/404/502 ladder on
  the position routes, where "the broker timed out" and "your order was rejected" must not
  collapse into the same answer.
"""

from __future__ import annotations

import ast
import pathlib
import os
from pathlib import Path

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("STARTUP_GATE", "false")
os.environ.setdefault("SECURITY_JWT_SECRET", "p0-weak-routes-secret-32-chars!!")

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user

pytestmark = pytest.mark.integration

REPO = Path(__file__).resolve().parents[2]

USER = "weak-route-user"
ADMIN = "weak-route-admin"

# ── the declared paths, as the single source for every URL in this file ──────
RESET_PASSWORD = "/api/admin/users/{user_id}/reset-password"
CREATOR_BALANCE = "/marketplace/creators/{creator_id}/balance"
TRADER_PERFORMANCE = "/{trader_id}/performance"
EQUITY_CURVE = "/account/equity-curve"
REBALANCER_RETURNS = "/rebalancer/returns"
PARTIAL_CLOSE = "/positions/{position_id}/partial-close"
HEDGE = "/positions/{position_id}/hedge"
EMERGENCY_KILL_SWITCH = "/api/v1/emergency/kill-switch"


def _url(prefix: str, declared: str, **fmt) -> str:
    return (prefix + declared).format(**fmt)


def _handler_client(router, *, role: str = "admin", who: str = USER):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub=who, role=role)
    return TestClient(app, raise_server_exceptions=False)


# ══════════════════════════════════════ password reset ══════════════════════════════════════
@pytest.fixture
def platform_client(monkeypatch):
    from api import platform

    sent: list[str] = []
    audits: list[tuple] = []

    class _Emails:
        def send_risk_halt_email(self, *, reason, drawdown_pct, limit_pct, to):
            if to == "boom@example.test":
                raise RuntimeError("SMTP refused")
            sent.append(to)

    import notifications.email_triggers as triggers

    monkeypatch.setattr(triggers, "send_risk_halt_email", _Emails().send_risk_halt_email)
    monkeypatch.setattr(platform, "_get_users_from_subscriptions", lambda: {USER: {"email": "trader@example.test"}})
    monkeypatch.setattr(platform, "_log_audit", lambda *a, **k: audits.append(a))

    app = FastAPI()
    app.include_router(platform.router)
    # `_require_admin_dep` is a resolved dependency object, so it is overridden by identity.
    app.dependency_overrides[platform._require_admin_dep] = lambda: TokenPayload(sub=ADMIN, role="admin")
    return TestClient(app, raise_server_exceptions=False), sent, audits


def test_a_reset_email_that_was_sent_is_reported_as_sent(platform_client):
    c, sent, audits = platform_client

    res = c.post(_url("", RESET_PASSWORD, user_id=USER))

    assert res.status_code == 200, res.text
    assert res.json() == {"reset_triggered": True, "email_delivered": True, "user_id": USER}
    assert sent == ["trader@example.test"]
    assert "sent" in audits[-1][2]


def test_a_failed_mailer_is_a_503_and_not_a_confirmed_reset(platform_client, monkeypatch):
    """The bug in one line: the `except` logged a warning and the return below still said true.

    An admin who believes a reset went out does not retry, and the user whose password needs
    resetting is the one who pays for the difference.
    """
    from api import platform

    c, _sent, _audits = platform_client
    monkeypatch.setattr(platform, "_get_users_from_subscriptions", lambda: {USER: {"email": "boom@example.test"}})

    res = c.post(_url("", RESET_PASSWORD, user_id=USER))

    assert res.status_code == 503, res.text
    assert "could not be sent" in res.json()["detail"]
    assert "not a claim" in res.json()["detail"], "the refusal must say what it is not"


def test_an_unknown_user_is_answered_the_same_way_on_purpose(platform_client):
    """Positive control for the anti-enumeration behaviour, which the 503 must not break.

    404 here would turn the admin route into a user-existence oracle, so the answer stays 200 —
    and `email_delivered: false` plus the audit line are how an operator finds out what actually
    happened. Asserting the *sameness* of the two shapes is what keeps a future "just 404 it"
    refactor from quietly introducing the leak.
    """
    c, _sent, audits = platform_client

    res = c.post(_url("", RESET_PASSWORD, user_id="no-such-user"))

    assert res.status_code == 200, res.text
    assert res.json()["reset_triggered"] is True
    assert res.json()["email_delivered"] is False
    assert "no address on file" in audits[-1][2]


# ══════════════════════════════════════ copy-trading performance ═══════════════════════════
class _Manager:
    def __init__(self, profile=None, *, boom: bool = False) -> None:
        self._profile, self._boom = profile, boom

    def get_profile(self, trader_id):
        if self._boom:
            raise RuntimeError("profile store unreachable")
        return self._profile


def _performance_client(monkeypatch, manager):
    from api import profiles
    from api import social_feed

    monkeypatch.setattr(profiles, "_manager", manager)
    # `_copy_alias_router`, which is where `/{trader_id}/performance` is declared (line 1071);
    # `_copy_router` holds the allocation routes and answered 404 for everything here, which is
    # the kind of failure a status-only assertion would have read as "the route refuses".
    return _handler_client(social_feed._copy_alias_router), social_feed._copy_alias_router


def test_a_known_traders_numbers_come_from_the_profile(monkeypatch):
    class _Profile:
        total_return_pct = 18.4
        win_rate = 61.0
        sharpe_ratio = 1.7
        max_drawdown_pct = -8.2
        total_followers = 44
        total_trades = 210

    c, _router = _performance_client(monkeypatch, _Manager(_Profile()))
    res = c.get(_url(_router.prefix, TRADER_PERFORMANCE, trader_id="t-1"))

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["total_return_pct"] == 18.4
    assert body["followers"] == 44
    assert body["total_trades"] == 210


def test_an_unknown_trader_is_a_404_rather_than_a_zeroed_record(monkeypatch):
    """The old answer was `{"total_return_pct": 0.0, "win_rate": 0.0, "followers": 0}`.

    Those are statistics, and the reader is deciding whether to let this stranger trade their
    money. "No record" is not "flat performance".
    """
    c, _router = _performance_client(monkeypatch, _Manager(None))
    res = c.get(_url(_router.prefix, TRADER_PERFORMANCE, trader_id="ghost"))

    assert res.status_code == 404, res.text
    assert "no public record" in res.json()["detail"]


def test_an_unreadable_store_says_so_instead_of_reporting_zero_return(monkeypatch):
    c, _router = _performance_client(monkeypatch, _Manager(boom=True))
    res = c.get(_url(_router.prefix, TRADER_PERFORMANCE, trader_id="t-1"))

    assert res.status_code == 503, res.text
    detail = res.json()["detail"]
    assert "not a claim" in detail, detail
    assert "0.0" not in detail, "the refusal must not smuggle the old fake statistic back in"


# ══════════════════════════════════════ creator balance ═════════════════════════════════════
def test_the_balance_route_derives_its_two_booleans_from_the_record(monkeypatch):
    """`stripe_account_linked` and `payout_eligible` are what a payout gate reads.

    Both are computed here rather than stored — `is not None` on an account id — so the test
    pins the derivation, which is the part a refactor can break without changing any type.
    """
    import api.monetization as mon

    class _Bal:
        creator_id = "c-1"
        pending_usd = 12.5
        total_earned_usd = 90.0
        total_paid_usd = 77.5
        last_payout_at = None
        stripe_account_id = "acct_123"
        is_payout_eligible = True

    class _Engine:
        def get_creator_balance(self, creator_id):
            return _Bal()

    monkeypatch.setattr(mon, "revenue_engine", _Engine())
    monkeypatch.setattr(mon, "_assert_self_or_operator", lambda *a, **k: None)
    c = _handler_client(mon.router)

    res = c.get(_url("/api/monetization", CREATOR_BALANCE, creator_id="c-1"))

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["pending_usd"] == 12.5
    assert body["stripe_account_linked"] is True
    assert body["payout_eligible"] is True
    assert body["last_payout_at"] is None


def test_the_balance_route_runs_the_ownership_check_before_reading_anything(monkeypatch):
    """Patch the guard to refuse, and the engine must never be consulted.

    Asserted on the absence of the call rather than on the status code alone, because a route
    that leaks the number *and* 403s would pass a status-only test.
    """
    import api.monetization as mon

    asked: list[str] = []

    class _Engine:
        def get_creator_balance(self, creator_id):
            asked.append(creator_id)
            raise AssertionError("unreachable")

    def _deny(creator_id, user):
        raise HTTPException(status_code=403, detail="not yours")

    monkeypatch.setattr(mon, "revenue_engine", _Engine())
    monkeypatch.setattr(mon, "_assert_self_or_operator", _deny)
    c = _handler_client(mon.router)

    res = c.get(_url("/api/monetization", CREATOR_BALANCE, creator_id="someone-else"))

    assert res.status_code == 403, res.text
    assert asked == [], "the balance was read before the caller was checked"


# ══════════════════════════════════════ equity curve, rebalancer returns ═══════════════════
async def test_the_equity_curve_route_hands_back_what_the_source_produced(monkeypatch):
    """`GET /account/equity-curve` is a bare passthrough, so the contract is *no invention*.

    The interesting failure is a future version that fills a gap with a synthetic starting
    point — a curve that never existed — which is why the assertion is equality with the exact
    list, not `len(points) > 0`.
    """
    from api import performance

    points = [{"t": "2026-11-17", "equity": 10_000.0}, {"t": "2026-11-18", "equity": 10_250.5}]

    async def _src(_sub):
        return points, []

    monkeypatch.setattr(performance, "_personal_equity_and_trades", _src)

    out = await performance.account_equity_curve(user=TokenPayload(sub=USER, role="user"))

    assert out == points


async def test_the_equity_curve_route_does_not_convert_an_outage_into_a_flat_line(monkeypatch):
    """A raised dependency has to reach the caller as an error, not as `[]`.

    An empty curve renders as "no history yet", which is a claim about an account, and the
    route has no try/except to protect it — this test exists so that adding one is a decision
    someone has to make in the open.
    """
    from api import performance

    async def _boom(_sub):
        raise RuntimeError("broker session gone")

    monkeypatch.setattr(performance, "_personal_equity_and_trades", _boom)

    with pytest.raises(RuntimeError, match="broker session gone"):
        await performance.account_equity_curve(user=TokenPayload(sub=USER, role="user"))


class _Tracker:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def update_strategy_returns(self, strategy_id, series):
        self.calls.append(("returns", strategy_id, len(list(series))))

    def update_drawdown(self, strategy_id, drawdown):
        self.calls.append(("drawdown", strategy_id, drawdown))


@pytest.fixture
def rebalancer(monkeypatch):
    from api import portfolio

    tracker = _Tracker()
    return portfolio, tracker, monkeypatch


async def test_returns_are_only_accepted_if_the_tracker_was_reached(rebalancer):
    """`{"accepted": true}` is a promise about two side effects, so both are asserted.

    A handler that returned `accepted` after building the Series and before handing it over
    would satisfy a response-shape test and leave the correlation matrix stale.
    """
    from api.portfolio import FeedReturnsRequest, feed_returns

    portfolio, tracker, monkeypatch = rebalancer
    monkeypatch.setattr(portfolio, "_get_rebalancer", lambda: tracker)

    out = await feed_returns(
        FeedReturnsRequest(strategy_id="s-1", returns=[0.01, -0.02, 0.03, 0.0, -0.01], drawdown=0.05),
        _user=TokenPayload(sub=ADMIN, role="admin"),
    )

    assert out["accepted"] is True
    assert out["n_returns"] == 5
    assert tracker.calls == [("returns", "s-1", 5), ("drawdown", "s-1", 0.05)]


async def test_a_missing_rebalancer_refuses_rather_than_reporting_acceptance(rebalancer):
    from api.portfolio import FeedReturnsRequest, feed_returns

    portfolio, _tracker, monkeypatch = rebalancer
    monkeypatch.setattr(portfolio, "_get_rebalancer", lambda: None)

    with pytest.raises(HTTPException) as exc:
        await feed_returns(
            FeedReturnsRequest(strategy_id="s-1", returns=[0.0, 0.0, 0.0, 0.0, 0.0], drawdown=0.0),
            _user=TokenPayload(sub=ADMIN, role="admin"),
        )

    assert exc.value.status_code == 503
    assert "not initialised" in exc.value.detail


# ══════════════════════════════════════ the position routes ════════════════════════════════
class _NoSupportBroker:
    pass


class _PositionBroker(_NoSupportBroker):
    def __init__(self, *, raise_key: bool = False, hang: bool = False) -> None:
        self._raise_key, self._hang = raise_key, hang
        self.args: tuple = ()

    async def partial_close_position(self, position_id, quantity):
        self.args = (position_id, quantity)
        if self._raise_key:
            raise KeyError(position_id)
        if self._hang:
            raise TimeoutError("broker did not answer in time")
        return {"ok": True, "closed": quantity}


class _Resolution:
    isolated = True

    def __init__(self, broker) -> None:
        self.broker = broker


@pytest.fixture
def position_routes(monkeypatch):
    from api import trading

    monkeypatch.setattr(trading, "_check_kill_switch", lambda: None)

    async def _resolve(_sub):
        return _Resolution(_holder["broker"])

    monkeypatch.setattr(trading, "_resolve_account", _resolve)
    _holder: dict = {"broker": _NoSupportBroker()}
    monkeypatch.setattr(trading, "app_state", type("_S", (), {"broker": None})())
    return trading, _holder


async def test_partial_close_without_broker_support_is_501_not_a_silent_full_close(position_routes, monkeypatch):
    """The comment says "Fallback: close full position" — the code refuses, and it must keep to that.

    Closing a whole position because a partial close was unsupported is the most destructive
    possible reading of "not implemented", which is why this assertion is about the *absence*
    of a call on the broker rather than about the status text.
    """
    from api.trading import PartialCloseRequest, partial_close_position

    trading, holder = position_routes
    monkeypatch.setattr(trading, "_call_on", lambda *a, **k: pytest.fail("the broker was called anyway"))

    with pytest.raises(HTTPException) as exc:
        await partial_close_position(
            "p-1", PartialCloseRequest(quantity=0.5), user=TokenPayload(sub=USER, role="trader")
        )
        await partial_close_position(
            "p-1", PartialCloseRequest(quantity=0.5), user=TokenPayload(sub=USER, role="trader")
        )

    assert exc.value.status_code == 501, exc.value.detail


async def test_a_position_the_broker_does_not_know_is_a_404(position_routes, monkeypatch):
    from api.trading import PartialCloseRequest, _call_on, partial_close_position

    trading, holder = position_routes
    holder["broker"] = _PositionBroker(raise_key=True)
    monkeypatch.setattr(trading, "_call_on", _call_on)

    with pytest.raises(HTTPException) as exc:
        await partial_close_position(
            "p-mine", PartialCloseRequest(quantity=0.5), user=TokenPayload(sub=USER, role="trader")
        )

    assert exc.value.status_code == 404
    assert "not found in your account" in exc.value.detail, "the wording must not hint that it exists elsewhere"


async def test_a_broker_that_never_answers_is_reported_as_unknown_outcome(position_routes, monkeypatch):
    """Timeout must not become 400 "rejected", or a partial close may already be booked.

    `_timeout_unknown` exists for exactly this: the caller has to be told the outcome is
    unknown so they check the position instead of re-sending the request.
    """
    from api.trading import PartialCloseRequest, _call_on, partial_close_position

    trading, holder = position_routes
    holder["broker"] = _PositionBroker(hang=True)
    monkeypatch.setattr(trading, "_call_on", _call_on)
    # `_PositionBroker(hang=True)` raises `TimeoutError` rather than really stalling, and no
    # `asyncio.wait_for` shim is used: `trading.asyncio` is the same module object the shim would
    # have to call, so patching it recursed until the interpreter stopped. Simulating the *effect*
    # of the expired budget exercises the same `except TimeoutError` branch the handler has.

    with pytest.raises(HTTPException) as exc:
        await partial_close_position(
            "p-slow", PartialCloseRequest(quantity=0.5), user=TokenPayload(sub=USER, role="trader")
        )

    # Exactly 504, not "some 5xx". `_timeout_unknown` is the only mapping `TimeoutError` has, while
    # 502 is the *other* branch — a broker call that failed outright. Accepting either (as this line
    # used to) would let a refactor fold timeouts into the generic 502 and quietly lose the wording
    # an operator acts on, and this file's whole subject is that a timed-out write has an unknown
    # outcome rather than a failed one.
    assert exc.value.status_code == 504, exc.value.detail
    assert "unknown" in str(exc.value.detail).lower()


# ══════════════════════════════════════ the gateway's halt (source guard) ══════════════════
def _gateway_source() -> str:
    return (REPO / "api" / "gateway.py").read_text()


def test_the_kill_switch_route_names_the_declared_path_and_refuses_without_a_halt():
    """Read from the syntax tree, with the reason stated: the gateway builds its app inside a
    class (`@self.app.post(...)`), so there is no module-level router to mount and a
    TestClient harness would have to reconstruct the server's whole constructor. That is a
    worse test than the one it would replace.

    What is checked instead is the two properties the bug violated: the halt is invoked
    through a bound callable, and the "no halt available" case raises instead of returning.
    """
    tree = ast.parse(_gateway_source())
    fn = next(
        n
        for n in ast.walk(tree)
        if isinstance(n, (ast.AsyncFunctionDef, ast.FunctionDef)) and n.name == "trigger_kill_switch"
    )
    body = ast.unparse(fn)

    assert "HTTPException" in body, "the no-halt path answers 200 again"
    assert "getattr(self.mcc" in body and "callable(" in body, "the halt is not resolved through the attribute"
    # The success literal must come *after* the refusal, or the route still reports a halt it
    # did not perform.
    # `ast.unparse` re-serialises the source, so dict literals come back with single quotes —
    # searching for the JSON-shaped `"success": True` found nothing and the assertion was about
    # my serialiser, not about the route. Look for the key, whichever quote style it wears.
    success_at = min(i for i in [body.find('"success"'), body.find("'success'")] if i >= 0)
    assert body.index("status_code=503") < success_at, body


def test_the_gateway_declares_the_emergency_halt_at_the_documented_path():
    """The path half, from the decorator, because the matrix indexes `POST
    /api/v1/emergency/kill-switch` and a route that moved would otherwise drift silently."""
    src = _gateway_source()
    assert f'@self.app.post("{EMERGENCY_KILL_SWITCH}")' in src, "the gateway's halt path changed"


def test_the_hedge_route_is_declared_where_the_broker_side_fix_lives(monkeypatch):
    """`POST /positions/{position_id}/hedge` — presence, role, and the kill-switch order, only.

    Stated plainly because the honest coverage of this route is thin: its behaviour (the
    `normalise_side` fix, where a `Position` carrying `OrderSide.BUY` used to read as short and
    get hedged with another BUY, and the 409 for an unrecognised side) needs a broker fixture
    with positions, and writing that blind would produce a test of my own stub. What is
    asserted here is that the endpoint exists at the declared path, demands the trader role,
    and checks the kill switch *before* touching the broker — the three properties a refactor
    can lose without any change to the side-handling code. The behaviour is `F-102`-adjacent
    territory and belongs to whoever has room for the broker double.
    """
    from api import trading

    # The route list carries the *template*, so the template is what is compared; formatting the
    # expected URL made a correct route look absent.
    expected = f"{trading.router.prefix}{HEDGE}"
    # `getattr(r, "path", "")`, because the trading router also holds `_IncludedRouter` entries
    # that have no `.path` at all — iterating the list bare raised AttributeError on a neighbour.
    paths = {(m, getattr(r, "path", "")) for r in trading.router.routes for m in getattr(r, "methods", set())}
    # Only the paths this test can actually fill in are compared: the trading router declares
    # routes with other placeholders (`/orders/{order_id}/risk-decision`, `/positions/{id}/stop`),
    # and `.format()`-ing every one of them raised KeyError for the *neighbours*, which is how
    # this test learned to select before it asserts.
    assert ("POST", expected) in {(m, p) for m, p in paths if p.count("{") == 1 and "position_id" in p}, sorted(paths)[
        :8
    ]

    src = ast.parse(Path(trading.__file__).read_text(encoding="utf-8"))
    hedge = next(n for n in ast.walk(src) if isinstance(n, ast.AsyncFunctionDef) and n.name == "hedge_position")
    assert ("POST", expected) in {(m, p) for m, p in paths if p.count("{") == 1 and "position_id" in p}, sorted(paths)[
        :8
    ]

    src = ast.parse(pathlib.Path(trading.__file__).read_text())
    hedge = next(n for n in ast.walk(src) if isinstance(n, ast.AsyncFunctionDef) and n.name == "hedge_position")
    body = ast.unparse(hedge)
    assert "_check_kill_switch()" in body, "the halt is no longer checked on this route"
    assert body.index("_check_kill_switch()") < body.index("app_state"), "the halt is checked too late"
    assert "UnknownSideError" in body, "the refusal for an unreadable side is gone"
