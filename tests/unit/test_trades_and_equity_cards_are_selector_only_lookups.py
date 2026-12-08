"""Trade history and equity curve: card-only lookups of the user's own records.

Same contract as ``model_health``: the deterministic selector may run them, the
model is never offered them, and the chat AgentSpec covers them. Both read the
signed-in user's own routes (``GET /api/trading/history``,
``GET /api/trading/equity-curve``, minimum role starter, owner-scoped, read
only). Payloads below are SYNTHETIC (shaped like the routes, values invented).
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit

SYNTHETIC_TRADES = {
    "trades": [
        {
            "trade_id": "t-2",
            "symbol": "XAUUSD",
            "side": "SELL",
            "quantity": 0.5,
            "entry_price": 2001.25,
            "exit_price": None,
            "realized_pnl": 0.0,
            "commission": 1.5,
            "status": "open",
            "strategy": "synthetic",
            "entry_time": "2026-12-01T10:00:00+00:00",
            "exit_time": "",
            "id": "t-2",
            "size": 0.5,
            "opened_at": "2026-12-01T10:00:00+00:00",
            "closed_at": "",
            "duration_minutes": None,
        },
        {
            "trade_id": "t-1",
            "symbol": "XAUUSD",
            "side": "BUY",
            "quantity": 1.0,
            "entry_price": 1990.0,
            "exit_price": 1995.5,
            "realized_pnl": 5.5,
            "commission": 2.0,
            "status": "closed",
            "strategy": "synthetic",
            "entry_time": "2026-11-30T10:00:00+00:00",
            "exit_time": "2026-11-30T12:00:00+00:00",
            "id": "t-1",
            "size": 1.0,
            "opened_at": "2026-11-30T10:00:00+00:00",
            "closed_at": "2026-11-30T12:00:00+00:00",
            "duration_minutes": 120,
        },
    ],
    "count": 2,
    "offset": 0,
    "limit": 20,
}
SYNTHETIC_EQUITY = [
    {"timestamp": "2026-12-01T00:00:00+00:00", "equity": 100000.0, "drawdown": 0.0, "balance": 100000.0},
    {"timestamp": "2026-12-02T00:00:00+00:00", "equity": 99500.0, "drawdown": -0.005, "balance": 99800.0},
    {"timestamp": "2026-12-03T00:00:00+00:00", "equity": 100250.0, "drawdown": 0.0, "balance": 100250.0},
]


def _outcome(tool, result, status=200):
    return {"tool": tool, "ok": True, "data": {"endpoint": "/x", "status": status, "available": True, "result": result}}


def test_both_are_card_only_read_only_and_in_the_spec():
    from ai.agent.specs.chat import chat_agent_spec
    from ai.assistant.agentic import CARD_TOOLS, CHAT_TOOLS, protocol_text, resolve
    from ai.departments import action_by_name
    from core.ai_tool_permissions import ToolRisk

    spec = chat_agent_spec().allowed_tools
    for name in ("trade_history", "equity_curve"):
        assert name in CARD_TOOLS and name not in CHAT_TOOLS
        assert resolve(name) is None
        assert name not in protocol_text()
        action = action_by_name(CARD_TOOLS[name].action)
        assert action.risk is ToolRisk.READ_ONLY and action.requires_approval is False
        assert CARD_TOOLS[name].action in spec


@pytest.mark.parametrize(
    ("message", "tool"),
    [
        ("show my trade history", "trade_history"),
        ("what were my last trades?", "trade_history"),
        ("list my closed trades", "trade_history"),
        ("show me my equity curve", "equity_curve"),
        ("how has my equity changed over time?", "equity_curve"),
        ("what's my equity and daily p&l", "risk_status"),  # frozen case c13 keeps its tool
        ("Where is the page for placing a trade?", None),  # frozen case c44 keeps its refusal
        ("close my last trade", None),
    ],
)
def test_selection(message, tool):
    from ai.generative_ui.intent import select

    assert select(message).tool == tool


def test_the_lookups_read_the_users_own_routes(monkeypatch):
    from ai.departments import assistant_ops

    seen = []
    monkeypatch.setattr(
        assistant_ops, "_fetch", lambda op, path, params=None: seen.append((path, params)) or {"available": True}
    )
    assistant_ops.trade_history(operator="u1")
    assistant_ops.trade_history(operator="u1", limit=5000)
    assistant_ops.equity_curve(operator="u1")
    assert seen[0] == ("/api/trading/history", {"limit": 20})
    assert seen[1] == ("/api/trading/history", {"limit": 50})
    assert seen[2][0] == "/api/trading/equity-curve"


def test_trade_history_is_a_table_and_an_open_trade_has_no_realised_pnl():
    from ai.generative_ui.builders import build

    ui = build(_outcome("trade_history", SYNTHETIC_TRADES), read_at="2026-12-08T03:00:00+00:00")
    assert ui and ui["component"] == "data_table" and ui["state"] == "ready"
    rows = {r["trade_id"]: r for r in ui["props"]["rows"]}
    assert rows["t-1"]["realized_pnl"] == 5.5
    assert rows["t-2"]["realized_pnl"] is None  # the route sends 0.0 for an open trade; it is not a realised zero
    assert rows["t-2"]["status"] == "open"
    assert ui["props"]["total"] == 2


def test_no_trades_is_an_empty_card_that_says_so():
    from ai.generative_ui.builders import build

    ui = build(_outcome("trade_history", {"trades": [], "count": 0}), read_at="2026-12-08T03:00:00+00:00")
    assert ui and ui["state"] == "empty"
    assert "no trades" in ui["state_reason"].lower()


def test_equity_curve_is_a_line_chart_of_the_users_points():
    from ai.generative_ui.builders import build

    ui = build(_outcome("equity_curve", SYNTHETIC_EQUITY), read_at="2026-12-08T03:00:00+00:00")
    assert ui and ui["component"] == "chart_panel"
    series = ui["props"]["series"]
    assert series[0]["kind"] == "line"
    assert [p["v"] for p in series[0]["points"]] == [100000.0, 99500.0, 100250.0]
    summary = {m["key"]: m for m in ui["props"]["summary"]}
    assert summary["last_equity"]["value"] == 100250.0
    assert summary["max_drawdown"]["value"] == pytest.approx(0.5)
    assert ui["props"]["synthetic"] is False
    assert ui["provenance"]["as_of"].startswith("2026-12-03")


def test_an_equity_curve_with_no_points_is_empty_not_a_flat_line():
    from ai.generative_ui.builders import build

    ui = build(_outcome("equity_curve", []), read_at="2026-12-08T03:00:00+00:00")
    assert ui and ui["state"] == "empty"
