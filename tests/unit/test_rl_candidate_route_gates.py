from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException


@pytest.mark.asyncio
async def test_admin_rl_api_training_and_walk_forward_routes_return_gone_before_loading_candles():
    from api import ml as api_ml
    from api.auth import TokenPayload

    user = TokenPayload(sub="admin-1", role="admin", two_factor_verified=True)
    with patch.object(api_ml, "_load_ohlcv_for_symbol", side_effect=AssertionError("market data must not be fetched")):
        with pytest.raises(HTTPException) as train_error:
            await api_ml.rl_train(api_ml.RLTrainRequest(), user)
        with pytest.raises(HTTPException) as walk_forward_error:
            await api_ml.rl_walk_forward(api_ml.RLWalkForwardRequest(), user)

    assert train_error.value.status_code == 410
    assert walk_forward_error.value.status_code == 410
    assert "shared OOF candidate" in train_error.value.detail
    assert "purged final-OOS" in walk_forward_error.value.detail


@pytest.mark.asyncio
async def test_legacy_ml_router_training_paths_return_gone_without_starting_jobs():
    from ml import create_ml_router

    router = create_ml_router(SimpleNamespace())
    endpoints = {route.path: route.endpoint for route in router.routes}

    with pytest.raises(HTTPException) as train_error:
        await endpoints["/api/ml/rl/train"]()
    with pytest.raises(HTTPException) as walk_forward_error:
        await endpoints["/api/ml/rl/walk-forward"]()

    assert train_error.value.status_code == 410
    assert walk_forward_error.value.status_code == 410


def test_rl_agent_trainer_legacy_method_refuses_before_fetching_broker_candles():
    import asyncio

    from ml.rl_agent import RLAgentTrainer

    class CandleSource:
        async def get_candles(self, symbol, timeframe, count):
            pytest.fail("legacy trainer must not fetch candles")

    trainer = RLAgentTrainer(candle_source=CandleSource())
    with pytest.raises(RuntimeError, match="train_shared_candidate"):
        asyncio.run(trainer.train(symbol="XAU_USD", timeframe="H1", candles=1000))
