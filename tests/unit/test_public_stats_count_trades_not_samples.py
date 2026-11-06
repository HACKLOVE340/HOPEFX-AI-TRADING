"""
`/api/performance/public` publishes trades and samples as different numbers.

Finding F-45, re-measured on the pre-fix code (probe output in the WP-04
evidence row):

  * a fresh account's flat baseline ("Engine not running", no closed trades at
    all) published `total_trades: 1`, `win_rate: 0.0`;
  * an account with 138 equity intervals and no closed trades published
    `total_trades: 138`;
  * the empty-curve branch of the same function already read the closed-trade
    store, so the two branches of one function disagreed about what the field
    means.

The counter is now read from the store the rest of the module reads, and the
curve-derived figure is published under its own name (`equity_samples`).

These tests inject the trade P&Ls, so no database is needed — and injection is
the only way to prove the count does not come from the curve.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import api.performance as performance
from api.performance import _build_equity_points, _compute_public_stats

STARTING = 100_000.0
T0 = datetime(2026, 10, 13, 9, 0, tzinfo=UTC)


def _flat_baseline() -> list:
    """`_load_equity_curve()` branch 4: nothing traded, two points at the same equity."""
    return _build_equity_points(
        [(T0, STARTING), (T0 + timedelta(days=1), STARTING)],
        STARTING,
    )


def _walking_curve(points: int) -> list:
    """A measured curve that has nothing to do with the trade count."""
    pairs = [(T0 + timedelta(minutes=i), STARTING + i * 5.0) for i in range(points)]
    return _build_equity_points(pairs, STARTING)


class TestTheFlatBaselinePublishesNoTrade:
    def test_a_fresh_account_has_zero_trades_not_one(self):
        stats = _compute_public_stats(_flat_baseline(), closed_trade_pnls=[])
        assert stats.total_trades == 0, (
            "A baseline with no trades published a trade again — the count is "
            "being derived from the curve's length."
        )
        assert stats.equity_samples == 1, "the two baseline points are one interval"

    def test_a_fresh_account_has_no_win_rate(self):
        stats = _compute_public_stats(_flat_baseline(), closed_trade_pnls=[])
        assert stats.win_rate is None, (
            "0% win rate on zero trades reads as 'tried and lost' — it must be absent."
        )

    def test_the_note_says_the_win_rate_is_not_measured(self):
        stats = _compute_public_stats(_flat_baseline(), closed_trade_pnls=[])
        assert "not measured" in stats.note
        assert "equity_samples" in stats.note


class TestSamplesAreNamedAsSamples:
    def test_forty_samples_and_three_trades_are_not_the_same_number(self):
        stats = _compute_public_stats(
            _walking_curve(40),
            closed_trade_pnls=[120.0, -40.0, 15.0],  # two winners of three
        )
        assert stats.total_trades == 3
        assert stats.equity_samples == 39
        assert stats.win_rate == 66.7, "win rate must follow the trades, not the intervals"

    def test_many_samples_and_no_trades_publishes_no_trades(self):
        # The measured F-45 shape: a long curve, an empty trade store.
        stats = _compute_public_stats(_walking_curve(139), closed_trade_pnls=[])
        assert stats.total_trades == 0
        assert stats.equity_samples == 138
        assert stats.win_rate is None


class TestAnUnreadableStoreIsAbsentNotZero:
    def test_the_count_is_null_when_the_store_could_not_be_read(self):
        stats = _compute_public_stats(_walking_curve(40), closed_trade_pnls=None)
        assert stats.total_trades is None
        assert stats.total_trades != 0, "'we could not read it' is not 'there are none'"
        assert stats.win_rate is None

    def test_the_note_names_the_unreadable_store(self):
        stats = _compute_public_stats(_walking_curve(40), closed_trade_pnls=None)
        assert "could not be read" in stats.note

    def test_an_empty_curve_with_an_unreadable_store_publishes_a_null_drawdown(self):
        # No curve means no drawdown was measured; 0.0 would be a claim.
        stats = _compute_public_stats([], closed_trade_pnls=None)
        assert stats.max_drawdown_pct is None
        assert stats.equity_samples == 0


class TestTheDefaultPathReadsTheStore:
    def test_no_injection_reads_the_closed_trade_store(self, monkeypatch):
        monkeypatch.setattr(
            performance,
            "_db_closed_trade_pnls",
            lambda: [10.0, -10.0, 30.0, 40.0, -5.0],
        )
        stats = _compute_public_stats(_walking_curve(40))
        assert stats.total_trades == 5, "the default path must not fall back to the curve"
        assert stats.equity_samples == 39
        assert stats.win_rate == 60.0

    def test_the_helper_separates_unreadable_from_empty(self, monkeypatch):
        from database import async_connection

        monkeypatch.setattr(async_connection, "_default_pool", None)
        assert performance._db_closed_trade_pnls() is None
        assert performance._db_trade_count() is None
