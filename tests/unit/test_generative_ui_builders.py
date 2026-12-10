"""Tool outcome → card: every figure from the tool's result, missing ones Unavailable with the reason.

All outcomes here are SYNTHETIC test inputs shaped like the routes' answers;
the numbers are invented and the chart bars are tagged ``source="synthetic_test"``.
"""

from __future__ import annotations

from ai.generative_ui import routes
from ai.generative_ui.builders import TOOLS, build
from ai.generative_ui.validator import attach, select_presentation, validate

READ_AT = "2026-12-07T10:00:00+00:00"


def _bars(n=5, start=1_700_000_000):
    return [
        {
            "timestamp": start + i * 86_400,
            "open": 10 + i,
            "high": 11 + i,
            "low": 9 + i,
            "close": 10.5 + i,
            "source": "synthetic_test",
            "historical_only": False,
        }
        for i in range(n)
    ]


def chart_outcome(bars=None, **summary):
    bars = _bars() if bars is None else bars
    return {
        "tool": "assistant.market_chart",
        "ok": True,
        "error": None,
        "data": {
            "endpoint": "/api/trading/ohlcv/XAUUSD",
            "status": 200,
            "available": True,
            "summary": {
                "symbol": "XAUUSD",
                "timeframe": "1d",
                "last_close": 14.5,
                "first_close": 10.5,
                "change_pct": 38.095,
                "high": 15,
                "low": 9,
                "as_of": "2023-11-18T22:13:20+00:00",
                "stale": True,
                "provenance": {
                    "source": "synthetic_test",
                    "class": "synthetic",
                    "counts_as_live_price": False,
                    "warning": "The data behind this answer is synthetic. It is not a market price.",
                },
                **summary,
            },
            "bars": bars,
        },
    }


def _ok(tool, result, endpoint):
    return {
        "tool": f"assistant.{tool}",
        "ok": True,
        "error": None,
        "data": {"endpoint": endpoint, "status": 200, "available": True, "result": result},
    }


def test_every_tool_has_a_builder_and_a_catalogued_drilldown():
    for tool, (_title, route, _component) in TOOLS.items():
        assert routes.is_catalogued(route), (tool, route)


def test_a_chart_card_carries_the_bars_and_says_they_are_synthetic_and_stale():
    card = build(chart_outcome(), read_at=READ_AT)
    assert card["component"] == "chart_panel"
    assert card["state"] == "stale"
    assert "2023-11-18" in card["state_reason"]
    props = card["props"]
    assert props["synthetic"] is True
    assert any("synthetic" in w for w in props["warnings"])
    assert [c["c"] for c in props["series"][0]["candles"]] == [10.5, 11.5, 12.5, 13.5, 14.5]
    assert card["provenance"]["endpoint"] == "/api/trading/ohlcv/XAUUSD"
    assert card["provenance"]["read_at"] == READ_AT
    assert card["drilldown"] == {
        "route": "/trading-terminal",
        "label": "Open Trading terminal",
        "query": {"symbol": "XAUUSD"},
    }
    assert "1h" in props["controls"]["timeframes"]


def test_a_chart_drops_incomplete_bars_says_so_and_orders_repeated_times():
    bars = _bars(4)
    bars[1] = {**bars[1], "close": None}
    bars.append({**bars[0], "close": 99.0})  # a repeated timestamp, out of order
    card = build(chart_outcome(bars), read_at=READ_AT)
    candles = card["props"]["series"][0]["candles"]
    times = [c["t"] for c in candles]
    assert times == sorted(set(times))
    assert len(candles) == 3
    assert any("1 bar" in w for w in card["props"]["warnings"])


def test_a_chart_with_no_complete_bar_is_unavailable_not_empty_axes():
    card = build(chart_outcome([{"timestamp": 1, "open": None}]), read_at=READ_AT)
    assert card["state"] == "unavailable"
    assert card["props"]["metrics"][0]["value"] is None


def test_an_unavailable_lookup_is_a_card_that_says_why_never_a_zero():
    card = build(
        {
            "tool": "assistant.risk_status",
            "ok": False,
            "error": "account provider is unavailable",
            "data": {
                "available": False,
                "reason": "account provider is unavailable",
                "result": {"balance": 0.0, "max_drawdown": 0.0},
            },
        },
        read_at=READ_AT,
    )
    assert card["state"] == "unavailable"
    assert card["state_reason"] == "Unavailable, because account provider is unavailable"
    assert [m["value"] for m in card["props"]["metrics"]] == [None]


def test_risk_shows_an_unmeasured_drawdown_as_unavailable():
    card = build(
        _ok(
            "risk_status",
            {
                "balance": 1000.0,
                "equity": 990.0,
                "max_drawdown": 0.0,
                "drawdown_measured": False,
                "daily_pnl": -10.0,
                "kill_switch": False,
                "account_id": "acct-secret",
                "isolated": True,
            },
            "/api/trading/risk",
        ),
        read_at=READ_AT,
    )
    metrics = {m["key"]: m for m in card["props"]["metrics"]}
    assert metrics["max_drawdown"]["value"] is None
    assert "not measured" in metrics["max_drawdown"]["unavailable_reason"]
    assert metrics["daily_pnl"]["tone"] == "loss"
    assert metrics["kill_switch"]["text"] == "No"
    assert "account_id" not in metrics
    assert "acct-secret" not in str(card)
    assert card["drilldown"]["route"] == "/portfolio"


def test_a_money_string_is_shown_exactly_as_the_route_sent_it():
    card = build(
        _ok(
            "account_balance",
            {"balance": "1234.50", "currency": "USD", "source": "wallet_ledger", "sources_agree": False},
            "/api/billing/balance",
        ),
        read_at=READ_AT,
    )
    metrics = {m["key"]: m for m in card["props"]["metrics"]}
    assert metrics["balance"]["text"] == "1234.50"
    assert metrics["balance"]["unit"] == "USD"
    assert "disagree" in card["props"]["note"]


def test_platform_status_maps_every_component_and_never_reports_unknown_as_up():
    card = build(
        _ok(
            "platform_status",
            {
                "status": "degraded",
                "uptime_seconds": 42,
                "checked_at": READ_AT,
                "components": {
                    "api": {"status": "healthy", "message": "ok"},
                    "cache": {"status": "unknown", "message": "unread"},
                    "broker": {"status": "unhealthy", "message": "x"},
                },
            },
            "/api/status",
        ),
        read_at=READ_AT,
    )
    props = card["props"]
    assert props["overall"] == "degraded"
    assert {c["name"]: c["state"] for c in props["components"]} == {
        "api": "operational",
        "cache": "unknown",
        "broker": "down",
    }
    assert "1 unknown" in props["headline"]


def test_no_incidents_is_empty_and_does_not_claim_clean_days():
    card = build(_ok("recent_incidents", {"incidents": [], "total": 0}, "/api/status/incidents"), read_at=READ_AT)
    assert card["state"] == "empty"
    assert "not counted as clean" in card["state_reason"]


def test_incidents_become_a_sortable_table():
    rows = [{"date": "2026-12-01", "uptime_pct": 95.5, "severity": "minor", "title": "Partial", "resolved": True}]
    card = build(_ok("recent_incidents", {"incidents": rows, "total": 1}, "/api/status/incidents"), read_at=READ_AT)
    assert card["component"] == "data_table"
    assert card["props"]["rows"][0]["uptime_pct"] == 95.5


def test_research_cites_each_item_and_marks_a_missing_locator_partial():
    outcome = {
        "tool": "assistant.internal_research",
        "ok": True,
        "error": None,
        "data": {
            "available": True,
            "query": "staleness gate",
            "freshness": "fresh",
            "retrieved_at": READ_AT,
            "items": [{"title": "T", "summary": "S", "source": "docs", "locator": None}],
        },
    }
    card = build(outcome, read_at=READ_AT)
    cite = card["props"]["sections"][0]["citations"][0]
    assert cite["ref"].endswith("(partial citation)")


def test_garbage_never_raises_and_never_draws_a_card():
    for outcome in (
        None,
        "x",
        {},
        {"tool": "assistant.unknown", "ok": True, "data": {}},
        {"tool": "assistant.market_chart", "ok": True, "data": {"available": True, "bars": "nope"}},
        {"tool": "assistant.platform_status", "ok": True, "data": {"available": True, "result": 7}},
    ):
        card = build(outcome, read_at=READ_AT)
        assert card is None or validate(card) == card


def test_attach_revalidates_a_saved_card_and_drops_a_tampered_one():
    good = chart_outcome()
    attach([good], read_at=READ_AT)
    assert good["ui"]["component"] == "chart_panel"
    tampered = {**good, "ui": {**good["ui"], "drilldown": {"route": "https://evil.example", "label": "x"}}}
    attach([tampered], read_at=READ_AT)
    assert "ui" not in tampered


def test_many_cards_in_one_answer_become_one_carousel():
    cards = [build(chart_outcome(), index=i, read_at=READ_AT) for i in range(3)]
    out = select_presentation(cards)
    assert len(out) == 1
    assert out[0]["component"] == "conversation_carousel"
    assert len(out[0]["props"]["children"]) == 3
    assert select_presentation(cards[:2]) == cards[:2]
