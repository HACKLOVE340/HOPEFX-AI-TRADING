"""NaN and infinite sizing inputs must fail closed, never size.

Port of the gap-register §25 contract (2026-11-06, paper execution quote
provenance and finite risk sizing) onto this branch. The hole it closes: the
live-price gate read ``tick_mid <= 0``, and ``nan <= 0`` is False — so a NaN
price sized a NaN quantity, stamped it into a ``PositionSizingResult``, minted
a risk-approval token for it, and sent an order no book can hold downstream.
Comparisons against NaN are all False, so every cap and minimum below the gate
waved it through too.

The contract, now pinned:

- a NaN or infinite equity refuses sizing (``equity:non_finite``);
- a NaN or non-positive tick price refuses sizing (``tick_mid_unavailable`` —
  a price that is not a number is no price);
- no path out of ``size_order`` may carry a non-finite or non-positive
  quantity (``quantity:non_finite`` belt);
- a refusal carries no approval token, because the token IS the claim that
  every gate passed.
"""

import math

import pytest


@pytest.mark.unit
class TestNonFiniteSizingFailsClosed:
    """Every non-finite input to sizing produces a zero-size refusal."""

    def _size(self, rm, **over):
        kwargs = dict(
            symbol="XAU_USD",
            entry_price=3300.0,
            account_equity=100_000.0,
            signal_strength=0.70,
            probability=0.55,
            data_quality=1.0,
        )
        kwargs.update(over)
        return rm.calculate_position_size(**kwargs)

    def _manager(self):
        from risk.manager import RiskManager

        rm = RiskManager()
        rm.update_equity(100_000.0)
        return rm

    def _assert_refused(self, result, expected_reason: str) -> None:
        assert result.quantity == 0.0, (
            f"a non-finite input sized {result.quantity!r} — it must refuse"
        )
        assert not math.isfinite(result.quantity) or result.quantity == 0.0
        assert result.approved is False
        assert not getattr(result, "risk_approval_token", ""), (
            "a refused sizing must not carry a risk-approval token"
        )
        assert result.reason == expected_reason

    def test_nan_entry_price_sizes_nothing(self):
        self._assert_refused(self._size(self._manager(), entry_price=float("nan")), "tick_mid_unavailable")

    def test_infinite_entry_price_sizes_nothing(self):
        self._assert_refused(self._size(self._manager(), entry_price=float("inf")), "tick_mid_unavailable")

    def test_nan_equity_sizes_nothing(self):
        self._assert_refused(self._size(self._manager(), account_equity=float("nan")), "equity:non_finite")

    def test_infinite_equity_sizes_nothing(self):
        self._assert_refused(self._size(self._manager(), account_equity=float("inf")), "equity:non_finite")

    def test_negative_infinite_equity_sizes_nothing(self):
        self._assert_refused(self._size(self._manager(), account_equity=float("-inf")), "equity:non_finite")

    def test_size_order_path_refuses_nan_tick_directly(self):
        """The wrapper is not the only door: size_order itself must refuse."""
        from risk.manager import RiskManager, _MinimalSignal

        rm = RiskManager()
        rm.update_equity(100_000.0)
        sig = _MinimalSignal(
            symbol="XAU_USD",
            direction="long",
            confidence=0.8,
            probability=0.6,
            tick_mid=float("nan"),
            data_quality=1.0,
        )
        result = rm.size_order(sig)
        self._assert_refused(result, "tick_mid_unavailable")

    def test_a_healthy_size_still_sizes_after_the_gates(self):
        """The gates must not have eaten the trade that was always legitimate."""
        result = self._size(self._manager())
        assert result.approved is True
        assert result.quantity > 0.0
        assert math.isfinite(result.quantity)
        assert getattr(result, "risk_approval_token", "")
