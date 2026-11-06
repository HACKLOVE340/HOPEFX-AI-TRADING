from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user
from nocode.builder import NoCodeStrategyBuilder
from nocode.router import create_nocode_router


def test_unimplemented_no_code_backtest_is_not_reported_as_queued() -> None:
    builder = NoCodeStrategyBuilder()
    owner_id = "test-trader"
    strategy = builder.create_strategy(
        name="test strategy",
        description="",
        symbol="XAUUSD",
        timeframe="1h",
        user_id=owner_id,
    )
    app = FastAPI()
    app.include_router(create_nocode_router(builder))
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub=owner_id, role="trader")

    response = TestClient(app).post(f"/api/nocode/strategies/{strategy.strategy_id}/backtest")

    assert response.status_code == 501
    assert response.json()["detail"] == "No-code strategy backtesting is not implemented; no backtest was queued."
