# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_saved_views_are_scoped_and_counted.py
=====================================================
WP-10 — saved views, and the rule that makes them trustworthy.

Research C05 recommends column templates, filter groups and saved views; it also
carries a warning this file treats as the requirement: **filtering must be
server-scoped and totals must use the same scope.** A view that lives in the
browser cannot be deep-linked or shared, and — the part that bites — lets the
number beside a table come from somewhere other than the table.

Controls:

* **A view belongs to one account.** Another user's id is 404, never 403, and
  never a row in a list.
* **A view is validated before it is stored.** A saved view is a query the
  platform runs later, unattended: an unknown resource, an unhonoured filter, an
  unknown column, or a bad sort field is refused at write time, naming the
  problem.
* **Two writers cannot silently overwrite each other.** The revision is
  optimistic concurrency; a stale revision is a 409, not a lost edit.
* **Exactly one default per (owner, resource).**
* **The counts come from one scope.** `GET /api/trading/orders` gathers the
  caller's orders once, filters them in one place, and echoes the filters it
  applied; `count <= total <= total_unfiltered`, and every row on the page
  satisfies the filters the response itself reports. The test asserts that by
  checking the response's own rows against the response's own `applied_filters`
  — a scope that is only asserted in prose cannot be checked at all.
* **A view for another resource is refused rather than reinterpreted.** Asking
  for orders with a positions view would answer a different question than the
  view asks.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import saved_views as sv
from api.auth import TokenPayload, get_current_user

pytestmark = pytest.mark.unit


class _Order:
    """A broker order, shaped like the ones the trading route reads."""

    def __init__(self, order_id: str, symbol: str, side: str, status: str = "open", quantity: float = 1.0) -> None:
        self.order_id = order_id
        self.symbol = symbol
        self.side = side
        self.status = status
        self.quantity = quantity
        self.order_type = "limit" if order_id.endswith("limit") else "market"
        self.filled_quantity = 0.0
        self.price = 1.2345
        self.created_at = "2026-10-13T00:00:00+00:00"


class _Broker:
    def __init__(self, orders) -> None:
        self._orders = list(orders)

    async def get_orders(self):
        return list(self._orders)


@pytest.fixture(autouse=True)
def _isolated_store(monkeypatch, tmp_path):
    monkeypatch.setenv("HOPEFX_SAVED_VIEWS", str(tmp_path / "views.sqlite3"))
    sv.reset_store()
    yield
    sv.reset_store()


def _client(sub: str = "trader-1") -> TestClient:
    app = FastAPI()
    app.include_router(sv.router)
    holder = {"sub": sub}
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(
        sub=holder["sub"], role="trader", two_factor_verified=False
    )
    client = TestClient(app)
    client.acting_as = holder  # type: ignore[attr-defined]
    return client


def _create(client, **overrides):
    body = {"resource": "orders", "name": "My EURUSD opens", "filters": {"symbol": "eurusd", "status": "open"}}
    body.update(overrides)
    return client.post("/api/saved-views", json=body)


# ── Ownership ────────────────────────────────────────────────────────────────


def test_a_view_is_visible_only_to_its_owner():
    owner = _client("trader-1")
    view_id = _create(owner).json()["view"]["view_id"]

    other = _client("trader-2")
    assert other.get(f"/api/saved-views/{view_id}").status_code == 404, (
        "another account's view must not be readable, and 404 not 403: 403 would confirm it exists"
    )
    assert other.get("/api/saved-views").json()["views"] == [], "a view must not leak into a list"
    assert other.delete(f"/api/saved-views/{view_id}").status_code == 404
    assert other.patch(f"/api/saved-views/{view_id}", json={"name": "stolen"}).status_code == 404


def test_the_owners_view_is_still_there_after_somebody_else_tried():
    owner = _client("trader-1")
    view_id = _create(owner).json()["view"]["view_id"]
    _client("trader-2").delete(f"/api/saved-views/{view_id}")
    fetched = owner.get(f"/api/saved-views/{view_id}")
    assert fetched.status_code == 200
    assert fetched.json()["view"]["name"] == "My EURUSD opens"


# ── Validation at write time ─────────────────────────────────────────────────


def test_an_unhonoured_filter_is_refused_by_name():
    response = _client().post(
        "/api/saved-views",
        json={"resource": "orders", "name": "Nonsense", "filters": {"pnl": "> 100"}},
    )
    assert response.status_code == 400, response.text
    detail = response.json()["detail"]
    assert "pnl" in detail, detail
    assert "status" in detail, "the refusal must name what the resource does accept"


def test_an_unknown_column_is_refused():
    response = _client().post(
        "/api/saved-views",
        json={"resource": "orders", "name": "Nonsense", "filters": {}, "columns": ["order_id", "secret_column"]},
    )
    assert response.status_code == 400, response.text
    assert "secret_column" in response.json()["detail"]


def test_an_unknown_resource_is_refused_with_the_ones_that_exist():
    response = _client().post("/api/saved-views", json={"resource": "everything", "name": "X", "filters": {}})
    assert response.status_code == 400
    assert "orders" in response.json()["detail"]


def test_a_sort_field_that_does_not_exist_is_refused():
    response = _client().post(
        "/api/saved-views",
        json={"resource": "orders", "name": "X", "filters": {}, "sort": "-nonexistent"},
    )
    assert response.status_code == 400
    assert "nonexistent" in response.json()["detail"]


def test_columns_are_stored_in_canonical_order():
    """Two views showing the same columns must store the same selection."""
    made = _client().post(
        "/api/saved-views",
        json={
            "resource": "orders",
            "name": "Reordered",
            "filters": {},
            "columns": ["status", "order_id", "symbol"],
        },
    )
    assert made.status_code == 201, made.text
    assert made.json()["view"]["columns"] == ["order_id", "symbol", "status"]


def test_a_bad_filter_value_is_refused_not_coerced():
    response = _client().post(
        "/api/saved-views",
        json={"resource": "orders", "name": "X", "filters": {"status": "maybe"}},
    )
    assert response.status_code == 400
    assert "maybe" in response.json()["detail"]


# ── Concurrency and defaults ─────────────────────────────────────────────────


def test_a_stale_revision_is_a_conflict_not_a_lost_edit():
    client = _client()
    made = _create(client).json()["view"]
    view_id, revision = made["view_id"], made["revision"]

    first = client.patch(f"/api/saved-views/{view_id}", json={"name": "First writer", "revision": revision})
    assert first.status_code == 200
    assert first.json()["view"]["revision"] == revision + 1

    stale = client.patch(f"/api/saved-views/{view_id}", json={"name": "Second writer", "revision": revision})
    assert stale.status_code == 409, stale.text
    assert "revision_conflict" in stale.json()["detail"]

    assert client.get(f"/api/saved-views/{view_id}").json()["view"]["name"] == "First writer", (
        "the first writer's edit must survive the stale one"
    )


def test_exactly_one_default_per_resource():
    """Both paths that can make a default: creating one, and promoting an existing view."""
    client = _client()
    first = _create(client, name="First", is_default=True).json()["view"]
    second = _create(client, name="Second", is_default=True).json()["view"]

    views = client.get("/api/saved-views", params={"resource": "orders"}).json()["views"]
    defaults = [v["view_id"] for v in views if v["is_default"]]
    assert defaults == [second["view_id"]], f"expected only the newest default, got {defaults}"
    assert first["view_id"] not in defaults

    # ... and the same rule on the update path, which is where an operator
    # promotes an existing view rather than making a new one. The revision is
    # re-read first: creating the second view *demoted* the first, and a demotion
    # is a real change to that row, so the revision this test held was already
    # stale — which is the concurrency control doing its job, not a nuisance.
    current = client.get(f"/api/saved-views/{first['view_id']}").json()["view"]
    assert current["revision"] > first["revision"], (
        "creating a second default changed the first view, so its revision must have moved"
    )
    promoted = client.patch(
        f"/api/saved-views/{first['view_id']}", json={"is_default": True, "revision": current["revision"]}
    )
    assert promoted.status_code == 200, promoted.text
    views = client.get("/api/saved-views", params={"resource": "orders"}).json()["views"]
    defaults = [v["view_id"] for v in views if v["is_default"]]
    assert defaults == [first["view_id"]], f"promoting a view must demote the other one: {defaults}"


# ── The rule: counts come from one scope ─────────────────────────────────────


def _orders_client(monkeypatch, orders, sub="trader-1"):
    """The trading router with one account's broker injected."""
    from api import trading

    class _Resolution:
        def __init__(self):
            self.broker = _Broker(orders)
            self.isolated = True
            self.reason = ""
            self.user_id = sub

    class _Registry:
        async def resolve(self, user_id):
            return _Resolution()

    monkeypatch.setattr("core.account_registry.get_account_registry", lambda: _Registry())
    monkeypatch.setattr(trading, "_resolve_account", _Registry().resolve)

    app = FastAPI()
    app.include_router(trading.router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub=sub, role="trader")
    return TestClient(app)


def test_the_page_the_count_and_the_total_come_from_one_scope(monkeypatch):
    orders = [
        _Order("o1", "EURUSD", "buy"),
        _Order("o2", "EURUSD", "sell"),
        _Order("o3", "GBPUSD", "buy"),
        _Order("o4", "EURUSD", "buy", status="filled"),
        _Order("o5", "GBPUSD", "buy", status="filled"),
    ]
    client = _orders_client(monkeypatch, orders)

    whole = client.get("/api/trading/orders").json()
    assert whole["total_unfiltered"] == 5, whole
    assert whole["total"] == 5 and whole["count"] == 5

    filtered = client.get("/api/trading/orders", params={"symbol": "EURUSD", "side": "buy"}).json()
    assert filtered["applied_filters"] == {"symbol": "EURUSD", "side": "buy"}, filtered
    assert filtered["total_unfiltered"] == 5
    assert filtered["total"] == 2, f"two EURUSD buys exist: {filtered}"
    assert filtered["count"] == len(filtered["orders"]) == 2

    # The response is self-consistent: every row it returned satisfies the
    # filters it reported. This is the assertion a browser-side filter cannot
    # make, and the reason the scope is echoed at all.
    for row in filtered["orders"]:
        assert row["symbol"].upper() == filtered["applied_filters"]["symbol"]
        assert row["side"].lower() == filtered["applied_filters"]["side"]
    assert filtered["scope"]["user"] == "trader-1"
    assert filtered["scope"]["view_id"] is None


def test_order_type_filter_is_applied_before_pagination_and_count(monkeypatch):
    orders = [
        _Order("o1-limit", "EURUSD", "buy"),
        _Order("o2-market", "EURUSD", "buy"),
        _Order("o3-limit", "GBPUSD", "sell"),
    ]
    client = _orders_client(monkeypatch, orders)

    filtered = client.get("/api/trading/orders", params={"type": "limit", "limit": 1}).json()
    assert filtered["applied_filters"] == {"type": "limit"}
    assert filtered["total"] == 2 and filtered["count"] == 1
    assert filtered["orders"][0]["order_type"] == "limit"


def test_missing_broker_price_and_fill_remain_unknown_not_zero(monkeypatch):
    order = _Order("o-unknown", "EURUSD", "buy")
    order.price = None
    del order.filled_quantity
    client = _orders_client(monkeypatch, [order])

    row = client.get("/api/trading/orders").json()["orders"][0]
    assert row["price"] is None
    assert row["filled_quantity"] is None


def test_column_filters_match_source_fields_and_preserve_filtered_counts(monkeypatch):
    orders = [
        _Order("o1", "EURUSD", "buy", quantity=1.0),
        _Order("o2", "EURUSD", "buy", quantity=2.0),
    ]
    client = _orders_client(monkeypatch, orders)

    filtered = client.get(
        "/api/trading/orders",
        params={"quantity": 1, "price": 1.2345, "filled": 0, "created": "2026-10-13"},
    ).json()
    assert filtered["total"] == 1 and filtered["count"] == 1
    assert filtered["orders"][0]["order_id"] == "o1"
    assert filtered["applied_filters"] == {"quantity": 1.0, "price": 1.2345, "filled": 0.0, "created": "2026-10-13"}


def test_numeric_ranges_and_inclusive_created_date_range_filter_before_count(monkeypatch):
    orders = [
        _Order("range-low", "EURUSD", "buy", quantity=1.0),
        _Order("range-match", "EURUSD", "buy", quantity=2.0),
        _Order("range-high", "EURUSD", "buy", quantity=3.0),
    ]
    orders[0].created_at = "2026-10-13T23:59:59+00:00"
    orders[1].created_at = "2026-10-14T12:00:00+00:00"
    orders[1].price = 1.8
    orders[1].filled_quantity = 0.5
    orders[2].created_at = "2026-10-15T00:00:00+00:00"
    client = _orders_client(monkeypatch, orders)

    response = client.get(
        "/api/trading/orders",
        params={
            "quantityMin": 1.5,
            "quantityMax": 2.5,
            "priceMin": 1.5,
            "priceMax": 2.0,
            "filledMin": 0.4,
            "filledMax": 0.6,
            "createdFrom": "2026-10-14",
            "createdTo": "2026-10-14",
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["total"] == data["count"] == 1
    assert data["orders"][0]["order_id"] == "range-match"


def test_reversed_ranges_are_refused_instead_of_silently_returning_rows(monkeypatch):
    client = _orders_client(monkeypatch, [_Order("range-1", "EURUSD", "buy")])
    reversed_number = client.get("/api/trading/orders", params={"quantityMin": 3, "quantityMax": 1})
    reversed_dates = client.get("/api/trading/orders", params={"createdFrom": "2026-10-15", "createdTo": "2026-10-14"})
    invalid_date = client.get("/api/trading/orders", params={"createdFrom": "not-a-date"})
    assert reversed_number.status_code == 400
    assert reversed_dates.status_code == 400
    assert invalid_date.status_code == 400


def test_sort_is_applied_to_the_filtered_collection_before_pagination(monkeypatch):
    orders = [
        _Order("o-z", "ZARUSD", "buy"),
        _Order("o-e", "EURUSD", "buy"),
        _Order("o-g", "GBPUSD", "buy"),
    ]
    client = _orders_client(monkeypatch, orders)

    first = client.get("/api/trading/orders", params={"sort": "symbol", "sortDir": "asc", "limit": 2}).json()
    second = client.get(
        "/api/trading/orders", params={"sort": "symbol", "sortDir": "asc", "limit": 2, "offset": 2}
    ).json()
    assert [row["symbol"] for row in first["orders"]] == ["EURUSD", "GBPUSD"]
    assert [row["symbol"] for row in second["orders"]] == ["ZARUSD"]
    assert first["total"] == second["total"] == 3


def test_paging_does_not_change_the_total_and_the_page_is_a_slice_of_it(monkeypatch):
    orders = [_Order(f"o{i}", "EURUSD", "buy") for i in range(7)]
    client = _orders_client(monkeypatch, orders)

    first = client.get("/api/trading/orders", params={"symbol": "EURUSD", "limit": 3}).json()
    second = client.get("/api/trading/orders", params={"symbol": "EURUSD", "limit": 3, "offset": 3}).json()

    assert first["total"] == second["total"] == 7, (first["total"], second["total"])
    assert first["count"] == 3 and second["count"] == 3
    assert {row["order_id"] for row in first["orders"]}.isdisjoint({row["order_id"] for row in second["orders"]}), (
        "two pages of one scope must not overlap"
    )


def test_a_saved_view_drives_the_scope_and_is_reported_back(monkeypatch):
    orders = [
        _Order("o1", "EURUSD", "buy"),
        _Order("o2", "EURUSD", "sell"),
        _Order("o3", "GBPUSD", "buy"),
    ]
    client = _orders_client(monkeypatch, orders)
    view = _create(_client(), name="EURUSD buys", filters={"symbol": "EURUSD", "side": "buy"}).json()["view"]

    applied = client.get("/api/trading/orders", params={"view": view["view_id"]}).json()
    assert applied["applied_filters"] == {"symbol": "EURUSD", "side": "buy"}, applied
    assert applied["scope"]["view_id"] == view["view_id"]
    assert applied["scope"]["view_name"] == "EURUSD buys"
    assert applied["total"] == 1 and applied["total_unfiltered"] == 3
    assert [row["order_id"] for row in applied["orders"]] == ["o1"]


def test_an_explicit_filter_wins_over_the_views(monkeypatch):
    """A click on a column header must not be silently overridden by a saved filter."""
    orders = [_Order("o1", "EURUSD", "buy"), _Order("o2", "GBPUSD", "buy")]
    client = _orders_client(monkeypatch, orders)
    view = _create(_client(), name="EURUSD", filters={"symbol": "EURUSD"}).json()["view"]

    applied = client.get("/api/trading/orders", params={"view": view["view_id"], "symbol": "GBPUSD"}).json()
    assert applied["applied_filters"]["symbol"] == "GBPUSD"
    assert [row["order_id"] for row in applied["orders"]] == ["o2"]


def test_a_view_for_another_resource_is_refused_rather_than_reinterpreted(monkeypatch):
    client = _orders_client(monkeypatch, [_Order("o1", "EURUSD", "buy")])
    view = _create(_client(), resource="positions", name="Long only", filters={"side": "long"}).json()["view"]

    response = client.get("/api/trading/orders", params={"view": view["view_id"]})
    assert response.status_code == 400, response.text
    assert "positions" in response.json()["detail"]


def test_a_view_that_is_not_yours_is_not_applied(monkeypatch):
    client = _orders_client(monkeypatch, [_Order("o1", "EURUSD", "buy")])
    other = _client("trader-2")
    view = _create(other, name="Theirs", filters={"symbol": "EURUSD"}).json()["view"]

    response = client.get("/api/trading/orders", params={"view": view["view_id"]})
    assert response.status_code == 404, response.text
    assert "belongs to this account" in response.json()["detail"]


def test_an_unknown_side_is_refused_rather_than_ignored(monkeypatch):
    client = _orders_client(monkeypatch, [_Order("o1", "EURUSD", "buy")])
    response = client.get("/api/trading/orders", params={"side": "sideways"})
    assert response.status_code == 400
    assert "sideways" in response.json()["detail"]


# ── Durability ───────────────────────────────────────────────────────────────


def test_the_store_refuses_an_in_memory_database():
    from persistence.saved_view_store import DurableSavedViewStore

    with pytest.raises(ValueError, match="durable, not process-local memory"):
        DurableSavedViewStore(":memory:")


def test_views_survive_a_new_store_object(monkeypatch, tmp_path):
    from persistence.saved_view_store import DurableSavedViewStore

    path = tmp_path / "views.sqlite3"
    first = DurableSavedViewStore(path)
    made = first.create(user_id="trader-1", resource="orders", name="Mine", filters={"symbol": "eurusd"}, columns=None)
    second = DurableSavedViewStore(path)  # a new process
    again = second.get("trader-1", made["view_id"])
    assert again is not None and again["name"] == "Mine"
    assert again["filters"] == {"symbol": "EURUSD"}, again["filters"]
