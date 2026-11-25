import asyncio
import sys
from types import ModuleType, SimpleNamespace

import pandas as pd

from backtesting.replay_connector import CreateSessionBody, create_replay_router


def test_replay_loads_and_filters_real_ohlcv_store_bars(monkeypatch) -> None:
    source = pd.DataFrame(
        {
            "open": [100.0, 101.0, 102.0],
            "high": [101.0, 102.0, 103.0],
            "low": [99.0, 100.0, 101.0],
            "close": [100.5, 101.5, 102.5],
            "volume": [10.0, 11.0, 12.0],
        },
        index=pd.date_range("2026-01-01", periods=3, freq="D", tz="UTC"),
    )

    class FakeStore:
        def __init__(self, timeframe: str) -> None:
            assert timeframe == "D1"

        def get(self, symbol: str, bars: int, *, allow_partial: bool) -> pd.DataFrame:
            assert symbol == "XAUUSD"
            assert bars == 500
            assert allow_partial is True
            return source

    store_module = ModuleType("brokers.ohlcv_store")
    store_class_attribute = "OHLCVStore"
    setattr(store_module, store_class_attribute, FakeStore)
    monkeypatch.setitem(sys.modules, "brokers.ohlcv_store", store_module)
    monkeypatch.setitem(sys.modules, "redis", None)

    # Keep the router test independent of the API package's broad app imports.
    api_package = ModuleType("api")
    package_path_attribute = "__path__"
    setattr(api_package, package_path_attribute, [])
    auth_module = ModuleType("api.auth")
    auth_dependency_name = "get_current_user"
    setattr(auth_module, auth_dependency_name, lambda: None)
    monkeypatch.setitem(sys.modules, "api", api_package)
    monkeypatch.setitem(sys.modules, "api.auth", auth_module)

    router = create_replay_router()
    create_session = next(
        route.endpoint for route in router.routes if route.path == "/api/replay/sessions" and "POST" in route.methods
    )
    session = asyncio.run(
        create_session(
            CreateSessionBody(
                symbol="XAUUSD",
                timeframe="D1",
                start_date="2026-01-02",
                end_date="2026-01-03",
            ),
            # A session now records its creator (test_replay_sessions_are_owner_scoped.py);
            # the endpoint is called directly here, so the caller is passed directly too.
            user=SimpleNamespace(sub="ohlcv-adapter-test"),
        )
    )

    assert session["total_bars"] == 2
    assert [bar["close"] for bar in session["bars"]] == [101.5, 102.5]
