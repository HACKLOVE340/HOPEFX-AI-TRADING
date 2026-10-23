"""Per-currency gross exposure limit (risk/currency_exposure.py) and its gate wiring.

Owner decision (2026-10-23): 40% of equity per base currency. Every refusal is
fail-closed: unmeasured price, unmeasured equity, or unmeasured order exposure
blocks the entry. Unmeasured is never treated as zero.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from risk import currency_exposure as ce
from risk.pre_trade_gate import GateOrder, PreTradeGate, TradeBlockedError


@dataclass
class _Pos:
    id: str
    symbol: str
    quantity: float
    current_price: float | None


class _Tracker:
    def __init__(self, positions):
        self._positions = list(positions)

    def get_all_positions(self):
        return list(self._positions)


def _rm(balance=100_000.0, positions=None):
    rm = SimpleNamespace(current_balance=balance, initial_balance=balance)
    if positions is not None:
        rm.open_positions = positions
    return rm


class TestBaseCurrency:
    @pytest.mark.parametrize(
        "symbol,expected",
        [("EURUSD", "EUR"), ("eurusd", "EUR"), ("EUR/USD", "EUR"), ("GBP_JPY", "GBP")],
    )
    def test_fx_pairs_map_to_base(self, symbol, expected):
        assert ce.base_currency(symbol) == expected

    @pytest.mark.parametrize("symbol", ["US30", "BTC", "EURUSDX", "", None, 42, "EUR1SD"])
    def test_non_fx_has_no_group(self, symbol):
        assert ce.base_currency(symbol) is None


class TestCheckNewEntry:
    def test_entry_within_limit_is_allowed(self):
        r = ce.check_new_entry(symbol="EURUSD", quantity=1000, price=1.10, equity=100_000, positions=[])
        assert r.allowed and r.reason_code is None
        assert r.group == "EUR"
        assert r.limit == pytest.approx(40_000)

    def test_entry_over_limit_is_refused(self):
        r = ce.check_new_entry(symbol="EURUSD", quantity=40_000, price=1.10, equity=100_000, positions=[])
        assert not r.allowed
        assert r.reason_code == "CURRENCY_EXPOSURE"

    def test_existing_exposure_in_the_same_base_counts(self):
        held = [_Pos("p1", "EURGBP", 30_000, 0.85)]  # 25_500 gross EUR
        r = ce.check_new_entry(symbol="EURUSD", quantity=10_000, price=1.10, equity=100_000, positions=held)
        assert r.allowed  # 25_500 + 11_000 = 36_500 is within 40_000
        held = [_Pos("p1", "EURGBP", 30_000, 0.85)]
        r = ce.check_new_entry(symbol="EURUSD", quantity=20_000, price=1.10, equity=100_000, positions=held)
        assert r.reason_code == "CURRENCY_EXPOSURE"  # 25_500 + 22_000 = 47_500

    def test_hedge_does_not_reduce_measured_exposure(self):
        held = [_Pos("long", "EURUSD", 30_000, 1.10)]
        r = ce.check_new_entry(symbol="EURGBP", quantity=20_000, price=0.85, equity=100_000, positions=held)
        assert r.reason_code == "CURRENCY_EXPOSURE"  # 33_000 + 17_000 gross = 50_000 > 40_000

    def test_different_base_currency_is_independent(self):
        held = [_Pos("p1", "GBPUSD", 300_000, 1.25)]
        r = ce.check_new_entry(symbol="EURUSD", quantity=1000, price=1.10, equity=100_000, positions=held)
        assert r.allowed

    def test_precious_metal_is_not_an_fx_pair(self):
        # XAU is an ISO code for gold. Gold is a commodity here, not a currency group.
        assert ce.base_currency("XAUUSD") is None
        assert ce.base_currency("XAU_USD") is None
        held = [_Pos("p1", "EURUSD", 1000, 1.1)]
        r = ce.check_new_entry(symbol="XAUUSD", quantity=1, price=2350, equity=None, positions=held)
        assert r.allowed  # non-FX entries are not limited, so equity is not needed

    def test_non_fx_symbol_is_not_limited_and_is_reported(self):
        held = [_Pos("gold", "US30", 1000, 40_000)]
        r = ce.check_new_entry(symbol="US30", quantity=1, price=40_000, equity=100_000, positions=held)
        assert r.allowed
        assert r.group is None
        assert r.non_fx == ("gold",)

    def test_unpriced_open_position_blocks_fx_entry(self):
        held = [_Pos("p1", "EURUSD", 1000, None)]
        r = ce.check_new_entry(symbol="EURUSD", quantity=1, price=1.1, equity=100_000, positions=held)
        assert not r.allowed
        assert r.reason_code == "EXPOSURE_UNMEASURED"
        assert r.unmeasured == ("p1",)

    def test_nan_price_is_unmeasured_never_zero(self):
        held = [_Pos("p1", "EURUSD", 1000, float("nan"))]
        r = ce.check_new_entry(symbol="EURUSD", quantity=1, price=1.1, equity=100_000, positions=held)
        assert r.reason_code == "EXPOSURE_UNMEASURED"

    @pytest.mark.parametrize("equity", [None, 0, -5, float("nan"), True])
    def test_unmeasured_equity_refuses(self, equity):
        r = ce.check_new_entry(symbol="EURUSD", quantity=1, price=1.1, equity=equity, positions=[])
        assert r.reason_code == "EQUITY_UNMEASURED"

    @pytest.mark.parametrize("price", [None, 0, float("inf"), True])
    def test_unpriced_order_refuses_fx_entry(self, price):
        r = ce.check_new_entry(symbol="EURUSD", quantity=1000, price=price, equity=100_000, positions=[])
        assert r.reason_code == "EXPOSURE_UNMEASURED"

    def test_mapping_positions_are_read_too(self):
        held = [{"id": "m1", "symbol": "EURUSD", "quantity": 40_000, "current_price": 1.10}]
        r = ce.check_new_entry(symbol="EURUSD", quantity=1, price=1.10, equity=100_000, positions=held)
        assert r.reason_code == "CURRENCY_EXPOSURE"

    def test_short_position_counts_by_absolute_size(self):
        held = [_Pos("s1", "EURUSD", -40_000, 1.10)]
        r = ce.check_new_entry(symbol="EURUSD", quantity=1, price=1.10, equity=100_000, positions=held)
        assert r.reason_code == "CURRENCY_EXPOSURE"


class TestGateWiring:
    def _gate(self, rm, tracker=None):
        return PreTradeGate(rm, position_source=tracker)

    def _order(self, symbol="EURUSD", quantity=1000, price=1.10, metadata=None):
        return GateOrder(symbol=symbol, side="BUY", quantity=quantity, price=price, metadata=metadata or {})

    def test_gate_reads_the_tracker_when_given(self):
        tracker = _Tracker([_Pos("t1", "EURUSD", 40_000, 1.10)])
        rm = _rm(positions=[])  # the risk manager's list is empty, as in production
        with pytest.raises(TradeBlockedError) as exc:
            self._gate(rm, tracker)._check_currency_exposure(self._order())
        assert exc.value.reason_code == "CURRENCY_EXPOSURE"

    def test_inert_risk_manager_list_alone_would_miss_the_exposure(self):
        """The defect this closes: a gate reading only rm.open_positions sees nothing."""
        rm = _rm(positions=[])
        gate = self._gate(rm, tracker=None)
        gate._check_currency_exposure(self._order(quantity=1000))  # does not raise: no positions seen

    def test_order_price_falls_back_to_reference_price(self):
        rm = _rm()
        gate = self._gate(rm)
        gate._check_currency_exposure(self._order(price=None, metadata={"reference_price": 1.10}, quantity=1000))

    def test_unpriced_order_is_refused_by_the_gate(self):
        with pytest.raises(TradeBlockedError) as exc:
            self._gate(_rm())._check_currency_exposure(self._order(price=None, quantity=1000))
        assert exc.value.reason_code == "EXPOSURE_UNMEASURED"

    def test_equity_read_from_a_non_numeric_balance_refuses(self):
        rm = SimpleNamespace(current_balance="100000", initial_balance=None)
        with pytest.raises(TradeBlockedError) as exc:
            self._gate(rm)._check_currency_exposure(self._order())
        assert exc.value.reason_code == "EQUITY_UNMEASURED"

    def test_injected_defect_ignoring_existing_positions_would_pass_an_over_limit_entry(self):
        """Gate evidence. Injection: the gate ignores held positions. The same entry must then pass,
        which proves the held exposure is what refuses it. The injection is asserted to apply."""
        tracker = _Tracker([_Pos("t1", "EURUSD", 40_000, 1.10)])
        gate = self._gate(_rm(), tracker)
        original = gate._open_positions_for_exposure
        gate._open_positions_for_exposure = lambda: []  # injected defect
        assert gate._open_positions_for_exposure is not original
        gate._check_currency_exposure(self._order(quantity=1000))  # passes under the defect
        gate._open_positions_for_exposure = original
        with pytest.raises(TradeBlockedError):
            gate._check_currency_exposure(self._order(quantity=1000))  # refused without it


class TestPositionStoreShapes:
    """The two real position stores name fields differently. Both must be measured."""

    def _gate(self, rm, source):
        return PreTradeGate(rm, position_source=source)

    def _order(self, quantity=1000):
        return GateOrder(symbol="EURUSD", side="BUY", quantity=quantity, price=1.10)

    def test_position_manager_shape_is_measured(self):
        # PositionManager: position_id and last_price, and get_all_positions() returns a dict.
        pm_pos = SimpleNamespace(position_id="pm1", symbol="EURUSD", quantity=40_000, last_price=1.10)

        class _PM:
            def get_all_positions(self):
                return {"EURUSD": pm_pos}

        with pytest.raises(TradeBlockedError) as exc:
            self._gate(_rm(positions=[]), _PM())._check_currency_exposure(self._order())
        assert exc.value.reason_code == "CURRENCY_EXPOSURE"  # 44_000 + 1_100 is over 40_000

    def test_position_manager_position_with_no_price_is_unmeasured(self):
        pm_pos = SimpleNamespace(position_id="pm2", symbol="EURUSD", quantity=1000, last_price=None)

        class _PM:
            def get_all_positions(self):
                return {"EURUSD": pm_pos}

        with pytest.raises(TradeBlockedError) as exc:
            self._gate(_rm(), _PM())._check_currency_exposure(self._order(quantity=1))
        assert exc.value.reason_code == "EXPOSURE_UNMEASURED"

    def test_tracker_shape_is_measured(self):
        tracker = _Tracker([_Pos("t1", "EURUSD", 40_000, 1.10)])
        with pytest.raises(TradeBlockedError):
            self._gate(_rm(), tracker)._check_currency_exposure(self._order())


class TestInjectedDefects:
    """Gate evidence (Rule 1). Each injection breaks one part of the control on purpose.

    The assertion first proves the injection applied, so a pass cannot come from a
    no-op patch. The real control must block before the injection and not after it.
    """

    def _full_gate_order(self):
        # 1000 units at 1.10 is 1_100 notional, inside the position-size check, so the
        # currency check is the only control that can refuse it.
        return GateOrder(
            symbol="EURUSD", side="BUY", quantity=1000, price=1.10, stop_loss=1.09, take_profit=1.12, strategy_id="test"
        )

    def test_injected_defect_removing_the_check_from_the_chain_removes_the_block(self, monkeypatch):
        from tests.unit.test_risk_pre_trade_gate_full import _make_rm

        tracker = _Tracker([_Pos("t1", "EURUSD", 40_000, 1.10)])  # 44_000 already held
        rm = _make_rm(current_balance=100_000.0, initial_balance=100_000.0)
        rm.open_positions = []
        gate = PreTradeGate(rm, position_source=tracker)

        with pytest.raises(TradeBlockedError) as before:
            gate.check(self._full_gate_order())
        assert before.value.reason_code == "CURRENCY_EXPOSURE"  # 44_000 + 1_100 > 40_000 before injection

        monkeypatch.setattr(PreTradeGate, "_check_currency_exposure", lambda self, order: None)
        assert PreTradeGate._check_currency_exposure(gate, self._full_gate_order()) is None  # injection applied
        gate.check(self._full_gate_order())  # no longer blocked by the currency check

    def test_injected_defect_ignoring_the_tracker_removes_the_block(self, monkeypatch):
        tracker = _Tracker([_Pos("t1", "EURUSD", 40_000, 1.10)])
        gate = PreTradeGate(_rm(positions=[]), position_source=tracker)
        order = GateOrder(symbol="EURUSD", side="BUY", quantity=1000, price=1.10)

        with pytest.raises(TradeBlockedError):
            gate._check_currency_exposure(order)

        # The inert defect: the gate reads only the risk manager's empty list.
        monkeypatch.setattr(PreTradeGate, "_open_positions_for_exposure", lambda self: [])
        assert gate._open_positions_for_exposure() == []  # injection applied
        gate._check_currency_exposure(order)  # passes, which is the defect this row guards against

    def test_injected_defect_bypassing_the_decision_removes_the_block(self, monkeypatch):
        import risk.pre_trade_gate as gate_module

        tracker = _Tracker([_Pos("t1", "EURUSD", 40_000, 1.10)])
        gate = PreTradeGate(_rm(), position_source=tracker)
        order = GateOrder(symbol="EURUSD", side="BUY", quantity=1000, price=1.10)

        with pytest.raises(TradeBlockedError):
            gate._check_currency_exposure(order)

        real = gate_module.check_new_entry

        def _allow_all(**kwargs):
            return ce.ExposureResult(True, None, "injected: always allowed")

        monkeypatch.setattr(gate_module, "check_new_entry", _allow_all)
        assert gate_module.check_new_entry is not real  # injection applied
        gate._check_currency_exposure(order)  # passes with the decision bypassed
