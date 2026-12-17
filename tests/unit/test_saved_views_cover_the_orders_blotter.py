# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_saved_views_cover_the_orders_blotter.py
=======================================================
A saved view must be able to hold what the orders blotter can filter by.

`GET /api/trading/orders` filters by status, side, symbol, order type, exact
quantity / price / filled, a creation-text match, numeric min/max ranges and an
inclusive creation date range, and `/orders` exposes every one of them. The
saved-view store accepted three (status, side, symbol), so a view saved from
the blotter either lost most of what the person had set, or was refused. These
tests pin the widened contract:

* every filter the route applies is storable, under the route's own key, so
  the route's merge (`{**view_filters, **explicit}`) lines up key for key;
* a number is finite and non-negative and is stored canonically; a date is an
  ISO date; a range whose minimum exceeds its maximum is refused, as the route
  refuses it — a view is a query run later, unattended, and must not be one
  the route would reject;
* the columns are the blotter's (`created_at`, `type`, `price`, `filled`
  added), and the old names stay valid so a view saved before still loads;
* a view holding a range drives the route's scope and is echoed back.
"""

from __future__ import annotations

import pytest

from tests.unit.test_saved_views_are_scoped_and_counted import (  # noqa: F401 - fixture
    _client,
    _isolated_store,
    _Order,
    _orders_client,
)

pytestmark = pytest.mark.unit


def _save(filters, **extra):
    body = {"resource": "orders", "name": "Blotter view", "filters": filters}
    body.update(extra)
    return _client().post("/api/saved-views", json=body)


def test_every_filter_the_route_applies_can_be_saved_under_the_routes_key():
    made = _save(
        {
            "status": "open",
            "side": "buy",
            "symbol": "xauusd",
            "type": "LIMIT",
            "quantity": "2",
            "price": "2350.5",
            "filled": "0",
            "created": "2026-10",
            "quantity_min": "1",
            "quantity_max": "3.5",
            "price_min": "2300",
            "price_max": "2400",
            "filled_min": "0",
            "filled_max": "1",
            "created_from": "2026-10-01",
            "created_to": "2026-10-31",
        }
    )
    assert made.status_code == 201, made.text
    stored = made.json()["view"]["filters"]
    assert stored["symbol"] == "XAUUSD"
    assert stored["type"] == "limit"
    assert stored["quantity_max"] == "3.5"
    assert stored["price"] == "2350.5"
    assert stored["filled"] == "0"
    assert stored["created_from"] == "2026-10-01"
    assert stored["created"] == "2026-10"


@pytest.mark.parametrize("bad", ["abc", "-1", "nan", "inf", ""])
def test_a_number_that_is_not_a_finite_non_negative_number_is_refused_by_name(bad):
    made = _save({"quantity_min": bad})
    assert made.status_code == 400, made.text
    assert "quantity_min" in made.json()["detail"]


def test_a_date_that_is_not_an_iso_date_is_refused_by_name():
    made = _save({"created_from": "14/10/2026"})
    assert made.status_code == 400, made.text
    assert "created_from" in made.json()["detail"]


@pytest.mark.parametrize(
    "filters",
    [
        {"quantity_min": "3", "quantity_max": "1"},
        {"price_min": "2400", "price_max": "2300"},
        {"filled_min": "1", "filled_max": "0.5"},
        {"created_from": "2026-10-31", "created_to": "2026-10-01"},
    ],
)
def test_a_reversed_range_is_refused_as_the_route_refuses_it(filters):
    made = _save(filters)
    assert made.status_code == 400, made.text


def test_the_refusal_still_names_what_the_resource_accepts():
    made = _save({"pnl": "> 100"})
    assert made.status_code == 400
    detail = made.json()["detail"]
    assert "pnl" in detail and "quantity_min" in detail and "created_from" in detail


def test_the_columns_are_the_blotters_and_the_old_names_still_load():
    listed = _client().get("/api/saved-views", params={"resource": "orders"}).json()
    columns = listed["resources"]["orders"]["columns"]
    for name in ("order_id", "created_at", "symbol", "side", "type", "quantity", "price", "filled", "status"):
        assert name in columns, columns
    old = _save({}, columns=["order_id", "symbol", "side", "quantity", "price", "status", "created_at"])
    assert old.status_code == 201, old.text
    new = _save({}, columns=["status", "type", "filled", "created_at"])
    assert new.status_code == 201, new.text
    assert new.json()["view"]["columns"] == ["created_at", "type", "filled", "status"]


def test_a_view_holding_a_range_drives_the_route_and_is_echoed(monkeypatch):
    orders = [_Order("small", "EURUSD", "buy", quantity=1.0), _Order("large", "EURUSD", "buy", quantity=5.0)]
    client = _orders_client(monkeypatch, orders)
    view = _save({"quantity_min": "2", "type": "market"}).json()["view"]

    applied = client.get("/api/trading/orders", params={"view": view["view_id"]}).json()
    assert [row["order_id"] for row in applied["orders"]] == ["large"], applied
    assert applied["applied_filters"]["quantity_min"] == "2"
    assert applied["total"] == 1 and applied["total_unfiltered"] == 2


def test_an_explicit_range_still_wins_over_the_views(monkeypatch):
    orders = [_Order("small", "EURUSD", "buy", quantity=1.0), _Order("large", "EURUSD", "buy", quantity=5.0)]
    client = _orders_client(monkeypatch, orders)
    view = _save({"quantity_min": "2"}).json()["view"]

    applied = client.get("/api/trading/orders", params={"view": view["view_id"], "quantityMin": 0.5}).json()
    assert {row["order_id"] for row in applied["orders"]} == {"small", "large"}, applied
