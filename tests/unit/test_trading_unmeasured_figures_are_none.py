"""Two ``api/trading.py`` routes sent figures nobody measured.

* ``GET /trading/performance/{strategy_id}`` answered every known strategy
  with ``total_return 0.0, sharpe 0.0, max_drawdown 0.0, win_rate 0.0,
  total_trades 0`` — a hard-coded flat record. No per-strategy performance
  source is read there.
* ``GET /trading/brain-state`` sent ``confidence: 0.75`` when the brain
  reported no latency, ``1 - latency_ms/1000`` otherwise (a speed, not a
  confidence), and ``0.0`` before the brain started.

After: each unmeasured figure is ``None`` and a reason says why. A confidence
the brain itself reports in [0, 1] is passed through.
"""

from __future__ import annotations

import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("SECURITY_JWT_SECRET", "unit-test-trading-secret-key-32chars!!")
os.environ.setdefault("CSRF_PROTECTION", "false")

from api import trading
from api.auth import TokenPayload, get_current_user
from types import SimpleNamespace

USER = TokenPayload(sub="unmeasured-test")


def test_strategy_performance_is_none_not_a_flat_record(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(trading, "_resolve", lambda sid: sid)
    app = FastAPI()
    app.include_router(trading.router)
    app.dependency_overrides[get_current_user] = lambda: USER
    body = TestClient(app).get("/api/trading/performance/some_strategy").json()

    for k in ("total_return", "sharpe_ratio", "max_drawdown", "win_rate", "total_trades"):
        assert body[k] is None, k
    assert body["measured"] is False
    assert body["reason"]


class _State:
    def __init__(self, d: dict) -> None:
        self._d = d

    def to_dict(self) -> dict:
        return self._d


class _Brain:
    def __init__(self, d: dict) -> None:
        self.state = _State(d)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "raw",
    [
        {"system_state": "running", "performance": {"latency_ms": 0}},
        {"system_state": "running", "performance": {"latency_ms": 120}},
    ],
)
async def test_brain_confidence_is_not_invented_from_latency(monkeypatch, raw) -> None:
    monkeypatch.setattr(trading, "app_state", SimpleNamespace(brain=_Brain(raw)))
    out = await trading.get_brain_state(user=USER)
    assert out["confidence"] is None
    assert out["confidence_reason"]


@pytest.mark.asyncio
async def test_brain_reported_confidence_is_passed_through(monkeypatch) -> None:
    monkeypatch.setattr(
        trading, "app_state", SimpleNamespace(brain=_Brain({"system_state": "running", "confidence": 0.42}))
    )
    out = await trading.get_brain_state(user=USER)
    assert out["confidence"] == 0.42


@pytest.mark.asyncio
async def test_uninitialised_brain_has_no_confidence(monkeypatch) -> None:
    monkeypatch.setattr(trading, "app_state", SimpleNamespace(brain=None))
    out = await trading.get_brain_state(user=USER)
    assert out["confidence"] is None
