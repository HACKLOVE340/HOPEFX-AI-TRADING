"""Tests for the time-windowed stoploss guard (execution/stoploss_guard.py).

Owner decision (2026-10-23): 3 losing closes within 60 minutes pause new entries
for 60 minutes. Wins do not reset the window.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from execution.stoploss_guard import StoplossGuard
from execution.trade_executor import TradeExecutor


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _guard(clock: FakeClock) -> StoplossGuard:
    return StoplossGuard(max_losses=3, window_seconds=3600, pause_seconds=3600, clock=clock)


class TestGuardRules:
    def test_three_losses_inside_window_trip_the_pause(self):
        clock = FakeClock()
        g = _guard(clock)
        assert g.record_close(-1.0) is False
        clock.advance(600)
        assert g.record_close(-1.0) is False
        clock.advance(600)
        assert g.record_close(-1.0) is True
        paused, remaining = g.blocked()
        assert paused is True
        assert remaining == pytest.approx(3600)

    def test_losses_outside_window_do_not_add_up(self):
        clock = FakeClock()
        g = _guard(clock)
        g.record_close(-1.0)
        clock.advance(3601)  # first loss has aged out
        g.record_close(-1.0)
        clock.advance(10)
        assert g.record_close(-1.0) is False
        assert g.blocked()[0] is False

    def test_wins_do_not_reset_the_window(self):
        clock = FakeClock()
        g = _guard(clock)
        g.record_close(-1.0)
        g.record_close(+5.0)  # a win in between
        g.record_close(-1.0)
        assert g.record_close(-1.0) is True

    def test_zero_pnl_counts_as_loss_like_the_streak_counter(self):
        clock = FakeClock()
        g = _guard(clock)
        g.record_close(0.0)
        g.record_close(0.0)
        assert g.record_close(0.0) is True

    def test_pause_expires_after_pause_seconds(self):
        clock = FakeClock()
        g = _guard(clock)
        for _ in range(3):
            g.record_close(-1.0)
        clock.advance(3599)
        assert g.blocked()[0] is True
        clock.advance(2)
        assert g.blocked() == (False, 0.0)

    def test_window_is_cleared_after_trip(self):
        clock = FakeClock()
        g = _guard(clock)
        for _ in range(3):
            g.record_close(-1.0)
        clock.advance(3601)  # pause over, window long gone
        assert g.blocked()[0] is False
        assert g.record_close(-1.0) is False

    @pytest.mark.parametrize("bad", [None, float("nan"), float("inf"), float("-inf"), "loss", True])
    def test_unmeasured_pnl_is_neither_loss_nor_win(self, bad):
        clock = FakeClock()
        g = _guard(clock)
        g.record_close(-1.0)
        g.record_close(-1.0)
        assert g.record_close(bad) is False  # no trip, and not recorded as a loss
        assert g.recent_losses() == 2
        assert g.blocked()[0] is False

    def test_a_win_does_not_count_toward_the_pause(self):
        clock = FakeClock()
        g = _guard(clock)
        g.record_close(-1.0)
        g.record_close(-1.0)
        g.record_close(+1.0)
        assert g.recent_losses() == 2
        assert g.blocked()[0] is False

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"max_losses": 0},
            {"max_losses": True},
            {"max_losses": 2.5},
            {"window_seconds": 0},
            {"window_seconds": float("nan")},
            {"pause_seconds": -1},
            {"pause_seconds": True},
        ],
    )
    def test_invalid_configuration_is_refused(self, kwargs):
        with pytest.raises(ValueError):
            StoplossGuard(**kwargs)


def _executor_with_clock(clock: FakeClock) -> TradeExecutor:
    ex = TradeExecutor(broker=MagicMock(), risk_manager=MagicMock(), position_tracker=MagicMock())
    ex._loss_guard = StoplossGuard(max_losses=3, window_seconds=3600, pause_seconds=3600, clock=clock)
    return ex


class TestExecutorWiring:
    """Scenarios interleave wins so the consecutive-streak breaker never trips.

    That isolates the windowed guard: any block seen here is the guard's.
    """

    def _interleaved_losses(self, ex: TradeExecutor) -> None:
        for _ in range(3):
            ex._update_streak(-10.0)
            ex._update_streak(+20.0)

    def test_entries_are_blocked_after_three_losses_with_wins_between(self):
        clock = FakeClock()
        ex = _executor_with_clock(clock)
        ex._update_streak(-10.0)
        ex._update_streak(+20.0)
        ex._update_streak(-10.0)
        ex._update_streak(+20.0)
        ex._update_streak(-10.0)
        blocked, message = ex._check_streak_circuit_breaker()
        assert blocked is True
        assert "Stoploss guard" in message

    def test_pause_lifts_after_an_hour(self, monkeypatch):
        import execution.trade_executor as te

        clock = FakeClock()
        monkeypatch.setattr(te.time, "monotonic", clock)  # streak cooldown uses monotonic
        ex = _executor_with_clock(clock)
        self._interleaved_losses(ex)
        assert ex._check_streak_circuit_breaker()[0] is True
        clock.advance(3601)
        assert ex._check_streak_circuit_breaker()[0] is False

    def test_status_reports_the_guard(self):
        clock = FakeClock()
        ex = _executor_with_clock(clock)
        self._interleaved_losses(ex)
        status = ex.get_risk_status()
        assert status["stoploss_guard_paused"] is True
        assert status["stoploss_guard_max_losses"] == 3

    def test_injected_defect_removing_the_recording_removes_the_block(self):
        """Gate evidence: with the recording disabled, the same scenario must not block.

        Shows the guard is what blocks the entry; the injection is asserted to apply.
        """
        clock = FakeClock()
        ex = _executor_with_clock(clock)
        original = ex._loss_guard.record_close
        ex._loss_guard.record_close = lambda _pnl: False  # injected defect
        assert ex._loss_guard.record_close is not original  # injection applied
        self._interleaved_losses(ex)
        blocked, message = ex._check_streak_circuit_breaker()
        assert "Stoploss guard" not in message
        assert blocked is False

    def test_injected_defect_removing_the_check_removes_the_block(self):
        clock = FakeClock()
        ex = _executor_with_clock(clock)
        self._interleaved_losses(ex)
        assert ex._check_streak_circuit_breaker()[0] is True  # control: blocked before injection
        ex._loss_guard.blocked = lambda: (False, 0.0)  # injected defect
        blocked, message = ex._check_streak_circuit_breaker()
        assert "Stoploss guard" not in message
        assert blocked is False
