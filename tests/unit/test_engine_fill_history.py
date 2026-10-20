# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The operator can inspect the same persisted fills the engine logs."""

from __future__ import annotations

import csv

import pytest

pytestmark = pytest.mark.unit


def test_fills_survive_logger_restart_and_are_bounded(tmp_path):
    from monitoring.trade_logger import TradeLogger

    logger = TradeLogger(tmp_path)
    for i in range(3):
        logger.log_fill("XAUUSD", "BUY", 0.01, 2300, 2301, order_id=f"fill-{i}")
    restarted = TradeLogger(tmp_path)
    rows = restarted.read_fills(limit=2)
    assert [r["order_id"] for r in rows] == ["fill-2", "fill-1"]
    assert rows[0]["symbol"] == "XAUUSD"
    assert restarted.stats["fill_count"] == 0  # process counter is not durable history


def test_reads_previous_days_and_ignores_non_fill_files(tmp_path):
    from monitoring.trade_logger import TradeLogger

    for day in ["2026-10-03", "2026-10-04"]:
        with (tmp_path / f"fills_{day}.csv").open("w") as f:
            writer = csv.DictWriter(f, fieldnames=["order_id", "symbol"])
            writer.writeheader()
            writer.writerow({"order_id": day, "symbol": "XAUUSD"})
    (tmp_path / "equity_2026-10-05.csv").write_text("private equity history")
    assert [r["order_id"] for r in TradeLogger(tmp_path).read_fills(10)] == ["2026-10-04", "2026-10-03"]


def test_empty_history_and_invalid_limits(tmp_path):
    from monitoring.trade_logger import TradeLogger

    logger = TradeLogger(tmp_path)
    assert logger.read_fills() == []
    for limit in [0, -1, 1001]:
        with pytest.raises(ValueError):
            logger.read_fills(limit)


def _client(role=None):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api.auth import TokenPayload, get_current_user
    from api.superadmin.trading_oversight import router

    app = FastAPI()
    app.include_router(router)
    if role:
        app.dependency_overrides[get_current_user] = lambda: TokenPayload(
            sub="operator-1", role=role, two_factor_verified=(role == "superadmin")
        )
    return TestClient(app)


@pytest.mark.parametrize("role, expected", [(None, 401), ("trader", 403), ("admin", 403)])
def test_shared_fills_require_superadmin(role, expected):
    assert _client(role).get("/trading/engine/fills").status_code == expected


def test_operator_reads_persisted_fills_and_is_audited(tmp_path, monkeypatch):
    from monitoring import trade_logger
    from api.superadmin import trading_oversight as oversight

    logger = trade_logger.TradeLogger(tmp_path)
    logger.log_fill("XAUUSD", "BUY", 0.01, 2300, 2301, order_id="engine-1", notes="private trace")
    monkeypatch.setattr(trade_logger, "get_trade_logger", lambda: logger)
    audit = []
    monkeypatch.setattr(oversight, "_log_superadmin_action", lambda *args: audit.append(args))
    response = _client("superadmin").get("/trading/engine/fills?limit=1")
    assert response.status_code == 200
    body = response.json()
    assert body["scope"] == "shared_engine"
    assert body["fills"][0]["order_id"] == "engine-1"
    assert "notes" not in body["fills"][0]
    assert audit[0][1] == "trading.engine.fills.read"


def test_unreadable_fill_log_reports_unavailable(monkeypatch):
    from monitoring import trade_logger

    class BrokenLog:
        def read_fills(self, limit):
            raise OSError("injected private path")

    monkeypatch.setattr(trade_logger, "get_trade_logger", lambda: BrokenLog())
    response = _client("superadmin").get("/trading/engine/fills")
    assert response.status_code == 503
    assert "injected private path" not in response.text
