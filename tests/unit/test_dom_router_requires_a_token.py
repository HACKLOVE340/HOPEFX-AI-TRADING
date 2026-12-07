"""The depth-of-market routes: a token is required (T0-02, owner decision 2026-11-27;
attached in core/router_registry.py because the data package may not import api),
and a signed-in caller gets real data or an honest 404, never an invented book."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import get_current_user
from core.router_registry import _require_on_every_route
from data.depth_of_market import DepthOfMarketService, create_dom_router

PATHS = ("/", "/stats", "/XAUUSD", "/XAUUSD/analysis", "/XAUUSD/visualization", "/XAUUSD/history", "/XAUUSD/imbalance")


def _client(service: DepthOfMarketService, *, signed_in: bool) -> TestClient:
    app = FastAPI()
    router = create_dom_router(service)
    # Attached exactly as core/router_registry.py attaches it to the mounted router.
    _require_on_every_route(router, get_current_user)
    app.include_router(router)
    if signed_in:
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(sub="reader", role="trader")
    return TestClient(app)


@pytest.mark.parametrize("path", PATHS)
def test_an_anonymous_caller_is_refused(path):
    assert _client(DepthOfMarketService(), signed_in=False).get(f"/api/dom{path}").status_code == 401


@pytest.mark.parametrize("path", ("/XAUUSD", "/XAUUSD/analysis", "/XAUUSD/visualization", "/XAUUSD/imbalance"))
def test_an_unfed_symbol_is_a_404_not_an_invented_book(path):
    assert _client(DepthOfMarketService(), signed_in=True).get(f"/api/dom{path}").status_code == 404


def test_a_fed_symbol_is_served_from_the_book():
    service = DepthOfMarketService()
    service.update_order_book("XAUUSD", bids=[(1950.0, 100), (1949.5, 150)], asks=[(1950.5, 80), (1951.0, 120)])
    service.update_order_book("XAUUSD", bids=[(1950.1, 90), (1949.6, 140)], asks=[(1950.6, 70), (1951.1, 110)])
    client = _client(service, signed_in=True)

    assert client.get("/api/dom/").json() == {"symbols": ["XAUUSD"]}
    assert "XAUUSD" in str(client.get("/api/dom/stats").json()) or client.get("/api/dom/stats").status_code == 200

    book = client.get("/api/dom/XAUUSD?levels=5")
    assert book.status_code == 200
    assert book.json()["symbol"] == "XAUUSD"

    assert client.get("/api/dom/XAUUSD/analysis").status_code == 200
    assert client.get("/api/dom/XAUUSD/visualization?levels=5").status_code == 200
    assert isinstance(client.get("/api/dom/XAUUSD/history?limit=5").json(), list)

    imbalance = client.get("/api/dom/XAUUSD/imbalance").json()
    assert imbalance["symbol"] == "XAUUSD"
    assert -1.0 <= imbalance["imbalance"] <= 1.0


def test_the_service_answers_spread_and_best_prices_and_clears():
    service = DepthOfMarketService()
    service.update_order_book("EURUSD", bids=[(1.1000, 5)], asks=[(1.1002, 5)])
    assert service.get_best_bid_ask("EURUSD") is not None
    assert service.get_spread("EURUSD") == pytest.approx(0.0002)
    assert service.get_imbalance_history("EURUSD", limit=5) is not None
    service.clear_symbol("EURUSD")
    assert service.get_order_book("EURUSD") is None
    service.update_order_book("EURUSD", bids=[(1.1, 1)], asks=[(1.2, 1)])
    service.clear_all()
    assert service.get_symbols() == []
