"""The rebalancer's two routes: what it thinks now, and what happens when asked to move.

`GET /api/portfolio/rebalancer/weights` and `POST /api/portfolio/rebalancer/rebalance`
were P0 with no citing test. Both look trivial and neither is:

* an empty `weights` dict is a *liquidate everything* instruction to any client that
  reads it, so the not-initialised case must refuse (503) rather than answer 200
  with nothing — the difference between those two shapes is the whole test;
* `rebalance` moves allocations and is gated on `require_role("admin")`, so the
  gate has to run *before* the rebalancer is touched, or a refused request still
  reallocates the book and merely fails to report it.

The rebalancer object is a stub because `_get_rebalancer()` reaches into process
state this test does not own, but every value crossing the boundary is the real
`portfolio.rebalancer.RebalanceResult` — including `to_dict()` — because the shape
being asserted is the one a client parses.
"""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime

import jwt
import pytest
from fastapi.testclient import TestClient

from app import app
from portfolio.rebalancer import RebalanceResult

JWT_SECRET = os.getenv("SECURITY_JWT_SECRET", "test-only-jwt-secret-key-minimum-32-chars!!")
JWT_ALG = os.getenv("JWT_ALGORITHM", "HS256")


def _headers(role: str = "user") -> dict:
    now = int(time.time())
    tok = jwt.encode(
        {
            "sub": f"rebal-{role}@hopefx.io",
            "user_id": f"rebal-{role}",
            "role": role,
            "type": "access",
            "iat": now,
            "exp": now + 3600,
        },
        JWT_SECRET,
        algorithm=JWT_ALG,
    )
    return {"Authorization": f"Bearer {tok}"}


WEIGHTS_URL = "/api/portfolio/rebalancer/weights"
REBALANCE_URL = "/api/portfolio/rebalancer/rebalance"


@pytest.fixture(scope="module")
def client():
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def _result(**overrides) -> RebalanceResult:
    data = {
        "method": "risk_parity",
        "weights": {"s1": 0.5, "s2": 0.5},
        "trades": {"s1": 0.05, "s2": -0.05},
        "expected_return": 0.12,
        "expected_vol": 0.08,
        "expected_sharpe": 1.5,
        "correlation_matrix": {"s1": {"s1": 1.0, "s2": -0.2}, "s2": {"s1": -0.2, "s2": 1.0}},
        "risk_contributions": {"s1": 0.5, "s2": 0.5},
        "constrained_strategies": [],
        "computed_at": datetime(2026, 11, 18, tzinfo=UTC),
    }
    data.update(overrides)
    return RebalanceResult(**data)


class _StubRebalancer:
    """Just enough rebalancer to make the route's decisions observable.

    `calls` records what the route asked for, in order, so a role gate that runs
    the action and *then* refuses is visible instead of merely unlikely.
    """

    def __init__(self, *, result: RebalanceResult | None = None, current_weights: dict | None = None) -> None:
        self.current_weights = current_weights if current_weights is not None else {"s1": 0.123456, "s2": 0.876544}
        self.last_result = result
        self.calls: list[dict] = []

    async def rebalance_async(self, *, force: bool = False):
        self.calls.append({"force": force})
        return self.last_result

    def status(self) -> dict:
        return {"method": "risk_parity", "weights": self.current_weights}


@pytest.fixture
def rebalancer(monkeypatch):
    """Install a stub in place of `_get_rebalancer`, defaulting to "not initialised"."""
    from api import portfolio

    holder: dict = {"obj": None}

    def _get():
        return holder["obj"]

    monkeypatch.setattr(portfolio, "_get_rebalancer", _get)

    def install(obj):
        holder["obj"] = obj
        return obj

    return install


class TestTheWeightsRoute:
    def test_anonymous_is_refused(self, client):
        # The route depends on get_current_user, which answers a request that
        # carries no token with exactly 401 "Not authenticated".
        r = client.get(WEIGHTS_URL)
        assert r.status_code == 401, (r.status_code, r.text[:200])
        assert r.json()["detail"] == "Not authenticated", r.text[:200]

    def test_the_path_is_the_api_and_not_the_spa_fallback(self, client):
        r = client.get(WEIGHTS_URL)
        assert "text/html" not in r.headers.get("content-type", ""), (
            "the SPA catch-all answered a GET to the weights route; the path is not mounted as asserted"
        )
        # Only the route's own auth dependency can answer 401 here: the catch-all
        # answers 404 for an unclaimed /api path, never 401.
        assert r.status_code == 401, (r.status_code, r.text[:200])
        assert r.headers.get("content-type", "").startswith("application/json"), r.headers

    def test_an_unavailable_rebalancer_refuses_rather_than_reporting_empty_weights(self, client, rebalancer):
        """The dangerous shape, pinned in both directions.

        200 with `{"weights": {}}` is what the route would answer if it treated
        "no rebalancer" as "no positions": a client following those weights sells
        the entire book. So the refusal is the assertion — and the positive control
        below is what stops "503 always" from counting as a pass.
        """
        rebalancer(None)
        r = client.get(WEIGHTS_URL, headers=_headers())
        assert r.status_code == 503, (r.status_code, r.text[:200])
        assert "ebalancer" in r.text, f"the refusal does not name what is missing: {r.text[:200]}"
        assert r.json().get("detail") != "", r.text[:200]

    def test_the_weights_are_the_rebalancer_own_values_rounded_not_recomputed(self, client, rebalancer):
        stub = rebalancer(_StubRebalancer())
        r = client.get(WEIGHTS_URL, headers=_headers())
        assert r.status_code == 200, r.text[:200]
        body = r.json()
        assert body["weights"] == {"s1": 0.1235, "s2": 0.8765}, body["weights"]
        assert abs(sum(body["weights"].values()) - 1.0) < 5e-4, (
            f"the reported allocation does not sum to a portfolio: {body['weights']}"
        )
        # The stub holds the long form; the route must be the only thing rounding.
        assert stub.current_weights == {"s1": 0.123456, "s2": 0.876544}, "the route mutated the rebalancer"

    def test_no_rebalance_is_invented_when_none_has_run(self, client, rebalancer):
        """`last_rebalance` must be null, not an empty object.

        `{"last_rebalance": {}}` and a real result with nothing in it look the same
        to a client that checks truthiness, and one of them means "a rebalance ran".
        """
        rebalancer(_StubRebalancer(result=None))
        body = client.get(WEIGHTS_URL, headers=_headers()).json()
        assert body["last_rebalance"] is None, body

    def test_the_last_result_is_serialised_by_the_real_model(self, client, rebalancer):
        result = _result()
        rebalancer(_StubRebalancer(result=result))
        body = client.get(WEIGHTS_URL, headers=_headers()).json()
        assert body["last_rebalance"] == result.to_dict(), "the route reshaped the result instead of passing it through"
        assert body["last_rebalance"]["method"] == "risk_parity"


class TestTheRebalanceRoute:
    def test_anonymous_is_refused(self, client, rebalancer, monkeypatch):
        # The CSRF middleware (when it was installed) refuses a tokenless POST
        # with 403 before routing; it reads this switch per request. With it
        # off, the refusal must come from the route's own auth: exactly 401.
        monkeypatch.setenv("CSRF_PROTECTION", "false")
        stub = rebalancer(_StubRebalancer(result=_result()))
        r = client.post(REBALANCE_URL, json={"force": True})
        assert r.status_code == 401, (r.status_code, r.text[:200])
        assert r.json()["detail"] == "Not authenticated", r.text[:200]
        assert stub.calls == [], f"a rebalance was executed for an anonymous caller: {stub.calls}"

    def test_a_non_admin_is_refused_before_the_rebalancer_is_touched(self, client, rebalancer):
        """Order is the whole assertion.

        A role check that runs `rebalance_async` and then raises has already
        reallocated the book; the client only failed to be told. So `calls` must be
        empty, and `405`/`422` would not count — the refusal has to be an
        authorisation refusal with nothing behind it.
        """
        stub = rebalancer(_StubRebalancer(result=_result()))
        r = client.post(REBALANCE_URL, json={"force": True}, headers=_headers("user"))
        # The caller IS authenticated, so the only refusal possible is the role
        # gate's: exactly 403, naming the role it wanted.
        assert r.status_code == 403, (r.status_code, r.text[:200])
        assert "Role 'admin' required, caller has 'user'" in r.json()["detail"], r.text[:200]
        assert stub.calls == [], f"a rebalance was executed for a caller who was refused: {stub.calls}"

    @pytest.mark.parametrize(
        ("body", "expected_force"),
        [({}, False), ({"force": True}, True), ({"force": False}, False)],
        ids=["default", "forced", "explicit-no"],
    )
    def test_the_force_flag_reaches_the_rebalancer_untouched(self, client, rebalancer, body, expected_force):
        """Not dropped, not defaulted, not inverted.

        `force=True` bypasses the scheduler; a route that forgets to forward it
        makes an operator's override do nothing while reporting success, and one
        that hardcodes it turns every scheduled check into an override.
        """
        stub = rebalancer(_StubRebalancer(result=_result()))
        r = client.post(REBALANCE_URL, json=body, headers=_headers("admin"))
        assert r.status_code == 200, r.text[:200]
        assert stub.calls == [{"force": expected_force}], stub.calls

    def test_a_scheduler_skip_is_reported_as_not_rebalanced(self, client, rebalancer):
        """A skip has to be legible as a skip.

        `rebalanced: true` with the scheduler's reason in a field would be the lie;
        the reason also has to say how to override it, because the operator reading
        this is deciding whether to force.
        """
        stub = rebalancer(_StubRebalancer(result=None))
        r = client.post(REBALANCE_URL, json={"force": False}, headers=_headers("admin"))
        assert r.status_code == 200, r.text[:200]
        assert r.json()["rebalanced"] is False, r.json()
        assert "force" in r.json()["reason"].lower(), r.json()
        assert stub.calls == [{"force": False}], (
            "the rebalancer was never asked, so the skip was the route's own invention"
        )

    def test_an_executed_rebalance_returns_the_real_result_and_claims_the_method(self, client, rebalancer):
        result = _result(weights={"s1": 0.6, "s2": 0.4}, trades={"s1": 0.1, "s2": -0.1})
        rebalancer(_StubRebalancer(result=result))
        r = client.post(REBALANCE_URL, json={"force": True}, headers=_headers("admin"))
        assert r.status_code == 200, r.text[:200]
        body = r.json()
        assert body["rebalanced"] is True
        assert body["method"] == "risk_parity"
        assert body["weights"] == result.to_dict()["weights"], (
            "the reported allocation is not the one the rebalancer produced"
        )
        assert body["trades"]["s1"] == pytest.approx(0.1), body["trades"]

    def test_an_unavailable_rebalancer_refuses_rather_than_claiming_a_skip(self, client, rebalancer):
        """The difference between "nothing needed to change" and "nothing can run".

        Both would otherwise be `rebalanced: false`; only one of them is a state of
        the portfolio, and an operator who forces a retry after a 503 is doing the
        right thing in a way they cannot if the route shrugs.
        """
        rebalancer(None)
        r = client.post(REBALANCE_URL, json={"force": True}, headers=_headers("admin"))
        assert r.status_code == 503, (r.status_code, r.text[:200])
        assert "ebalancer" in r.text, r.text[:200]
