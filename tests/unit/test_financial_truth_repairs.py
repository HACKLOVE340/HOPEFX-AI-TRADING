"""Focused regressions for financial truth repairs (F-D04/F-D05/F-D17)."""

from types import SimpleNamespace
from pathlib import Path

import pytest

from api import trading
from api.auth import TokenPayload


REPO_ROOT = Path(__file__).resolve().parents[2]


class _Trade:
    def __init__(self, number: int, owner: str = "acct-1"):
        self.trade_id = f"trade-{number}"
        self.user_id = owner
        self.symbol = "XAUUSD"
        self.side = "buy"
        self.entry_quantity = 1
        self.entry_price = 2000 + number
        self.entry_time = f"2026-01-01T00:{number:02d}:00+00:00"
        self.status = "closed"


@pytest.mark.asyncio
async def test_orders_db_fallback_applies_offset_once_and_reports_full_total(monkeypatch):
    requested: list[tuple[str, int, int]] = []

    async def fake_resolve(_user_id):
        return SimpleNamespace(isolated=False, broker=None)

    async def fake_query(user_id, _symbol, limit, offset):
        requested.append((user_id, limit, offset))
        return [_Trade(i) for i in range(250)]

    monkeypatch.setattr(trading, "_resolve_account", fake_resolve)
    monkeypatch.setattr(trading, "_query_trades", fake_query)

    payload = await trading.get_orders(
        user=TokenPayload(sub="acct-1"),
        status_filter=None,
        limit=50,
        offset=200,
    )

    assert requested == [("acct-1", 5000, 0)]
    assert payload["count"] == 50
    assert payload["total"] == 250
    assert payload["orders"][0]["order_id"] == "trade-200"
    assert payload["orders"][-1]["order_id"] == "trade-249"


@pytest.mark.asyncio
async def test_paper_account_failure_is_explicitly_degraded_and_does_not_claim_zeroes(monkeypatch):
    monkeypatch.setattr(trading, "app_state", None)

    async def fail_positions(*_args, **_kwargs):
        raise RuntimeError("paper broker unavailable")

    monkeypatch.setattr(trading, "_user_broker_call", fail_positions)

    payload = await trading.get_account(user=TokenPayload(sub="acct-1"))

    assert payload["data_quality"] == "degraded"
    assert "trade_history_unavailable" in payload["data_quality_reasons"]
    assert "positions_unavailable" in payload["data_quality_reasons"]
    assert payload["balance"] is None
    assert payload["total_pnl"] is None
    assert payload["daily_pnl"] is None
    assert payload["open_trades"] is None
    assert payload["unrealized_pnl"] is None


def test_dashboard_account_labels_do_not_use_public_or_open_trade_substitutes():
    source = (REPO_ROOT / "dashboard/src/pages/Dashboard.tsx").read_text()

    assert "dailyPnlPct !== null ? dailyPnlPct : perf?.avg_return_pct" not in source
    assert "openTrades.toString()" not in source
    assert 'title="Daily Return"' in source
    assert 'title="Total Trades"' in source
