"""Boundary tests for the RiskManager limits: exactly-at, one tick under, one tick over.

Audit mutant M01 (``>=`` -> ``>`` on the daily-loss gate in ``assess``) survived
because no test sat at exactly the limit. Every test here states the refusal
REASON, not just a falsy result, and uses integer equities so the fraction under
test is the limit itself (50000/1000000 == 0.05 exactly in binary64 division; a tick is 1e-6 of equity).
"""

from __future__ import annotations

import pytest

import risk.manager as rm_mod
from risk.manager import RiskConfig, RiskManager

pytestmark = pytest.mark.unit

DAILY_LIMIT = 0.05
DD_LIMIT = 0.10
MAX_OPEN = 3


class _Sig:
    symbol = "XAU_USD"
    direction = "long"
    confidence = 0.8
    probability = 0.7
    data_quality = 0.99
    tick_mid = 2000.0
    tick_spread = 0.3
    tick_ts = None
    stop_loss_price = 1990.0
    take_profit_price = 2020.0


@pytest.fixture
def rm(tmp_path, monkeypatch):
    monkeypatch.setattr(rm_mod, "_MAX_DAILY_LOSS_PCT", DAILY_LIMIT)
    monkeypatch.setattr(rm_mod, "_MAX_DRAWDOWN_PCT", DD_LIMIT)
    monkeypatch.setattr(rm_mod, "_MAX_OPEN_POSITIONS", MAX_OPEN)
    cfg = RiskConfig(
        max_daily_loss_pct=DAILY_LIMIT,
        max_drawdown_pct=DD_LIMIT,
        max_open_positions=MAX_OPEN,
    )
    m = RiskManager(config=cfg, initial_balance=1_000_000.0, halt_state_file=tmp_path / "halt.json")
    return m


def _set_daily(m, equity: int):
    """Day opened at 1,000,000, peak 1,000,000 (so total dd == daily dd), now `equity`."""
    st = m._state
    st.day_open_equity = 1_000_000.0
    st.peak_equity = 1_000_000.0
    st.account_equity = float(equity)


def _set_total_dd_only(m, equity: int):
    """Peak 1,000,000 but the day opened at the current equity: daily dd == 0."""
    st = m._state
    st.day_open_equity = float(equity)
    st.peak_equity = 1_000_000.0
    st.account_equity = float(equity)


# --- sanity: the fractions under test really are the limits -------------------


def test_fixture_fractions_are_exact(rm):
    _set_daily(rm, 950_000)
    assert rm._state.daily_drawdown == DAILY_LIMIT
    _set_total_dd_only(rm, 900_000)
    assert rm._state.current_drawdown == DD_LIMIT


# --- assess(): daily loss ------------------------------------------------------


def test_assess_refuses_daily_loss_exactly_at_limit(rm):
    _set_daily(rm, 950_000)
    a = rm.assess(_Sig())
    assert a.approved is False
    assert a.reason.startswith("daily_dd:")
    assert a.reason == "daily_dd:5.00%"


def test_assess_refuses_daily_loss_one_tick_over(rm):
    _set_daily(rm, 949_999)
    a = rm.assess(_Sig())
    assert a.approved is False
    assert a.reason.startswith("daily_dd:")


def test_assess_does_not_cite_daily_dd_one_tick_under(rm):
    _set_daily(rm, 950_001)
    a = rm.assess(_Sig())
    # Refused for another reason (no data feed wired) -- but never the daily gate.
    assert not a.reason.startswith("daily_dd:")
    assert rm._state.daily_drawdown < DAILY_LIMIT


# --- size_order(): daily loss, drawdown, open positions -------------------------


def test_size_order_halts_on_daily_loss_exactly_at_limit(rm):
    _set_daily(rm, 950_000)
    r = rm.size_order(_Sig())
    assert "daily_drawdown_limit" in _reason(r)
    assert rm._halt is True
    assert rm._halt_reason == "daily_drawdown_limit"


def test_size_order_halts_on_daily_loss_one_tick_over(rm):
    _set_daily(rm, 949_999)
    r = rm.size_order(_Sig())
    assert "daily_drawdown_limit" in _reason(r)
    assert rm._halt is True


def test_size_order_does_not_cite_daily_loss_one_tick_under(rm):
    _set_daily(rm, 950_001)
    r = rm.size_order(_Sig())
    assert "daily_drawdown_limit" not in _reason(r)
    assert rm._halt is False


def test_size_order_halts_on_max_drawdown_exactly_at_limit(rm):
    _set_total_dd_only(rm, 900_000)
    r = rm.size_order(_Sig())
    assert "max_drawdown_limit" in _reason(r)
    assert rm._halt is True
    assert rm._halt_reason == "max_drawdown_limit"


def test_size_order_halts_on_max_drawdown_one_tick_over(rm):
    _set_total_dd_only(rm, 899_999)
    r = rm.size_order(_Sig())
    assert "max_drawdown_limit" in _reason(r)
    assert rm._halt is True


def test_size_order_does_not_cite_drawdown_one_tick_under(rm):
    _set_total_dd_only(rm, 900_001)
    r = rm.size_order(_Sig())
    assert "max_drawdown_limit" not in _reason(r)
    assert rm._halt is False


def test_size_order_refuses_at_max_open_positions(rm):
    _set_total_dd_only(rm, 1_000_000)
    rm._state.open_positions = MAX_OPEN
    r = rm.size_order(_Sig())
    assert _reason(r) == f"max_open_positions:{MAX_OPEN}"


def test_size_order_refuses_above_max_open_positions(rm):
    _set_total_dd_only(rm, 1_000_000)
    rm._state.open_positions = MAX_OPEN + 1
    r = rm.size_order(_Sig())
    assert _reason(r) == f"max_open_positions:{MAX_OPEN + 1}"


def test_size_order_does_not_cite_open_positions_one_under(rm):
    _set_total_dd_only(rm, 1_000_000)
    rm._state.open_positions = MAX_OPEN - 1
    r = rm.size_order(_Sig())
    assert "max_open_positions" not in _reason(r)


# --- assess_risk() (config limits, account_info) --------------------------------


def _assess_risk(rm, equity, day_open, peak):
    rm._state.day_open_equity = float(day_open)
    rm._state.peak_equity = float(peak)
    rm._state.account_equity = float(equity)
    # update_equity() now also acts on the DrawdownTracker's breach verdict, so the
    # tracker must describe the same day: same day-open anchor and the same peak.
    if rm._dd_tracker is not None:
        rm._dd_tracker._daily_open = float(day_open)
        rm._dd_tracker._total_hwm = float(peak)
    # assess_risk() calls update_equity(); keep the same trade day so day_open holds.
    return rm.assess_risk({"equity": float(equity)}, [])


def test_assess_risk_blocks_drawdown_exactly_at_limit(rm):
    a = _assess_risk(rm, 900_000, 900_000, 1_000_000)
    assert a.can_trade is False
    # update_equity() auto-halts at >= the limit before assess_risk's own check runs.
    assert a.reason.startswith("halted:auto_halt:drawdown=10.00%")


def test_assess_risk_blocks_daily_loss_exactly_at_limit(rm):
    a = _assess_risk(rm, 950_000, 1_000_000, 1_000_000)
    assert a.can_trade is False
    assert a.reason.startswith("halted:auto_halt:daily_loss=5.00%")


def test_assess_risk_allows_one_tick_under_both(rm):
    a = _assess_risk(rm, 950_001, 1_000_000, 1_000_000)
    assert a.can_trade is True


def test_assess_risk_allows_drawdown_one_tick_under_the_limit(rm):
    a = _assess_risk(rm, 900_001, 900_001, 1_000_000)
    assert a.can_trade is True
    assert rm._halt is False


def test_assess_risk_blocks_at_max_open_positions(rm):
    rm._state.day_open_equity = 1_000_000.0
    rm._state.peak_equity = 1_000_000.0
    a = rm.assess_risk({"equity": 1_000_000.0}, [object()] * MAX_OPEN)
    assert a.can_trade is False
    assert a.reason == f"max_positions:{MAX_OPEN}"


def test_assess_risk_allows_one_under_max_open_positions(rm):
    rm._state.day_open_equity = 1_000_000.0
    rm._state.peak_equity = 1_000_000.0
    a = rm.assess_risk({"equity": 1_000_000.0}, [object()] * (MAX_OPEN - 1))
    assert a.can_trade is True


# --- check_risk_limits(): at-limit drawdown is a violation -----------------------


def test_check_risk_limits_flags_drawdown_one_tick_over(rm):
    # The exactly-at-limit case is test_check_risk_limits_flags_drawdown_exactly_at_limit.
    _set_total_dd_only(rm, 899_999)
    ok, violations = rm.check_risk_limits()
    assert ok is False
    assert any(v.startswith("drawdown") for v in violations)


def test_check_risk_limits_clean_one_tick_under_drawdown(rm):
    _set_total_dd_only(rm, 900_001)
    ok, violations = rm.check_risk_limits()
    assert not any(v.startswith("drawdown") for v in violations)


def test_check_risk_limits_flags_open_positions_at_limit(rm):
    _set_total_dd_only(rm, 1_000_000)
    rm._state.open_positions = MAX_OPEN
    ok, violations = rm.check_risk_limits()
    assert any(v.startswith("open positions") for v in violations)


def _reason(r) -> str:
    for attr in ("reason", "rejection_reason", "block_reason"):
        v = getattr(r, attr, None)
        if v:
            return str(v)
    return str(r)


# --- ExecutionEngine._check_leverage(): cap is inclusive (leverage > cap blocks) ---


class _EquityBroker:
    def __init__(self, equity):
        self._equity = equity

    async def get_account_info(self):
        from brokers.base import AccountInfo

        return AccountInfo(
            account_id="a",
            currency="USD",
            balance=self._equity,
            equity=self._equity,
            margin_used=0.0,
            margin_available=self._equity,
            unrealized_pnl=0.0,
            positions_count=0,
        )


def _lev_engine(monkeypatch, equity):
    from unittest.mock import AsyncMock, MagicMock

    import execution.engine as eng

    monkeypatch.setattr(eng, "_MAX_LEVERAGE_RATIO", 10.0)
    risk = MagicMock()
    risk.validate_trade = AsyncMock(return_value=(True, "ok"))
    return eng.ExecutionEngine(
        broker_manager=_EquityBroker(equity),
        risk_manager=risk,
        kill_switch=None,
        redis_client=None,
        tca_recorder=None,
    )


def _lev_req(qty):
    from execution.engine import ExecutionRequest

    return ExecutionRequest(
        symbol="XAUUSD", side="BUY", quantity=qty, order_type="LIMIT", price=2000.0, strategy_id="t"
    )


@pytest.mark.asyncio
async def test_leverage_exactly_at_cap_is_allowed(monkeypatch):
    # notional 10000 / equity 1000 == 10.0x == cap
    assert await _lev_engine(monkeypatch, 1000.0)._check_leverage(_lev_req(5.0), 0.0) is None


@pytest.mark.asyncio
async def test_leverage_one_tick_over_cap_is_blocked_with_reason(monkeypatch):
    blocked = await _lev_engine(monkeypatch, 1000.0)._check_leverage(_lev_req(5.0005), 0.0)
    assert blocked is not None
    assert "LEVERAGE_EXCEEDED" in str(getattr(blocked, "message", "") or getattr(blocked, "reason", blocked))


@pytest.mark.asyncio
async def test_leverage_one_tick_under_cap_is_allowed(monkeypatch):
    assert await _lev_engine(monkeypatch, 1000.0)._check_leverage(_lev_req(4.9995), 0.0) is None


# --- validate_trade() / can_open_position() / check_risk_limits(): daily loss at the limit --
# These three read the daily loss as abs(daily_pnl) / account_equity and compared
# it with a strict ">", so a loss of EXACTLY the limit was approved while assess,
# size_order and update_equity halt at ">=". 47,500 / 950,000 == 0.05 exactly.


def _set_daily_pnl(m, pnl: float):
    st = m._state
    st.day_open_equity = 1_000_000.0
    st.peak_equity = 1_000_000.0
    st.account_equity = 950_000.0
    st.daily_pnl = pnl


def test_the_daily_pnl_fixture_sits_exactly_on_the_limit(rm):
    _set_daily_pnl(rm, -47_500.0)
    assert abs(rm._state.daily_pnl) / rm._state.account_equity == DAILY_LIMIT


def test_validate_trade_refuses_daily_loss_exactly_at_limit(rm):
    _set_daily_pnl(rm, -47_500.0)
    ok, reason = rm.validate_trade("XAU_USD", 0.01, "buy", price=100.0)
    assert ok is False
    assert reason.startswith("daily_loss_limit:")


def test_validate_trade_approves_daily_loss_one_unit_under(rm):
    _set_daily_pnl(rm, -47_499.0)
    assert rm.validate_trade("XAU_USD", 0.01, "buy", price=100.0) == (True, "approved")


def test_can_open_position_refuses_daily_loss_exactly_at_limit(rm):
    _set_daily_pnl(rm, -47_500.0)
    ok, reason = rm.can_open_position(1.0)
    assert ok is False
    assert reason.startswith("Daily loss limit")


def test_can_open_position_approves_daily_loss_one_unit_under(rm):
    _set_daily_pnl(rm, -47_499.0)
    assert rm.can_open_position(1.0) == (True, "approved")


def test_check_risk_limits_flags_daily_loss_exactly_at_limit(rm):
    _set_daily_pnl(rm, -47_500.0)
    ok, violations = rm.check_risk_limits()
    assert ok is False
    assert any(v.startswith("daily loss") for v in violations)


def test_check_risk_limits_does_not_cite_daily_loss_one_unit_under(rm):
    _set_daily_pnl(rm, -47_499.0)
    ok, violations = rm.check_risk_limits()
    assert not any(v.startswith("daily loss") for v in violations)


def test_check_risk_limits_flags_drawdown_exactly_at_limit(rm):
    # 100,000 / 1,000,000 == 0.10 exactly: at the limit is a violation, as in
    # assess, size_order, update_equity and can_open_position.
    _set_total_dd_only(rm, 900_000)
    st = rm._state
    assert (st.peak_equity - st.account_equity) / st.peak_equity == DD_LIMIT
    ok, violations = rm.check_risk_limits()
    assert ok is False
    assert any(v.startswith("drawdown") for v in violations)
