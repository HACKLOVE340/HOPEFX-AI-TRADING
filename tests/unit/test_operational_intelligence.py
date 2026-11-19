"""Tests for operational intelligence module."""
import pytest

from ai.assistant.operational import (
    MAX_OPERATIONAL_CHARS,
    OperationalContext,
    fetch_operational_context,
    operational_brief,
    render_operational_section,
)


class TestOperationalContext:
    def test_is_empty_by_default(self):
        ctx = OperationalContext()
        assert ctx.is_empty is True

    def test_not_empty_with_account(self):
        ctx = OperationalContext()
        ctx.account = {"balance": 1000}
        assert ctx.is_empty is False

    def test_not_empty_with_positions(self):
        ctx = OperationalContext()
        ctx.positions = [{"symbol": "XAUUSD"}]
        assert ctx.is_empty is False

    def test_not_empty_with_orders(self):
        ctx = OperationalContext()
        ctx.orders = [{"symbol": "XAUUSD"}]
        assert ctx.is_empty is False

    def test_not_empty_with_risk(self):
        ctx = OperationalContext()
        ctx.risk = {"max_risk_per_trade": 100}
        assert ctx.is_empty is False


class TestRenderOperationalSection:
    def test_empty_context_renders_note(self):
        ctx = OperationalContext()
        ctx.errors.append("Backend unreachable")
        rendered = render_operational_section(ctx)
        assert "No live operational data" in rendered
        assert "cannot see live data" in rendered

    def test_empty_no_errors(self):
        ctx = OperationalContext()
        rendered = render_operational_section(ctx)
        assert "No live operational data" in rendered

    def test_with_account(self):
        ctx = OperationalContext()
        ctx.account = {"id": "acc-1", "balance": 5000, "equity": 5200, "currency": "USD"}
        ctx.trading_enabled = False
        rendered = render_operational_section(ctx)
        assert "PAPER TRADING" in rendered
        assert "acc-1" in rendered
        assert "5000" in rendered
        assert "5200" in rendered

    def test_with_positions(self):
        ctx = OperationalContext()
        ctx.positions = [
            {"symbol": "XAUUSD", "side": "buy", "quantity": 1.0, "pnl": 50.0},
            {"symbol": "BTCUSD", "side": "sell", "quantity": 0.5, "pnl": -20.0},
        ]
        rendered = render_operational_section(ctx)
        assert "Open positions: 2" in rendered
        assert "XAUUSD" in rendered
        assert "BTCUSD" in rendered

    def test_with_orders(self):
        ctx = OperationalContext()
        ctx.orders = [
            {"symbol": "XAUUSD", "side": "buy", "status": "filled"},
        ]
        rendered = render_operational_section(ctx)
        assert "Recent orders: 1" in rendered
        assert "XAUUSD" in rendered
        assert "filled" in rendered

    def test_with_risk(self):
        ctx = OperationalContext()
        ctx.risk = {"limits": {"max_risk_per_trade": 100, "max_positions": 5, "max_daily_loss": 500}}
        rendered = render_operational_section(ctx)
        assert "Risk limits" in rendered
        assert "100" in rendered
        assert "5" in rendered

    def test_capped_at_max_chars(self):
        ctx = OperationalContext()
        ctx.account = {"balance": "X" * 10000}
        rendered = render_operational_section(ctx)
        assert len(rendered) <= MAX_OPERATIONAL_CHARS


class TestOperationalBrief:
    def test_returns_string(self):
        result = operational_brief(token="", user_id="")
        assert isinstance(result, str)

    def test_returns_section_header(self):
        result = operational_brief(token="", user_id="")
        assert "## Live operational data" in result

    def test_never_raises(self):
        # With invalid token and unreachable backend, should still return
        result = operational_brief(token="invalid-token-that-wont-work", user_id="nonexistent")
        assert isinstance(result, str)


class TestFetchOperationalContext:
    def test_returns_operational_context(self):
        ctx = fetch_operational_context(token="", user_id="")
        assert isinstance(ctx, OperationalContext)

    def test_records_fetched_at(self):
        ctx = fetch_operational_context(token="", user_id="")
        assert ctx.fetched_at > 0

    def test_trading_disabled_by_default(self):
        ctx = fetch_operational_context(token="", user_id="")
        assert ctx.trading_enabled is False

    def test_errors_on_unreachable(self):
        ctx = fetch_operational_context(token="invalid", user_id="nonexistent")
        # Backend is likely unreachable in test env; should record errors
        if ctx.is_empty:
            assert len(ctx.errors) > 0
