"""
The landing page's "Total trades" must equal the trades the app records.

Owner's report, 2026-10-08: *"The app landing page displays a count of trades,
but the trade does not appear anywhere within the app."* Reproduced end to end in
the dev sandbox: a paper order filled, closed, and appeared in
`/api/trading/trades` with `status: "closed"` — while `/api/performance/public`
still answered `total_trades: 0`.

The cause is arithmetic, not plumbing. `_load_equity_curve()` built one equity
point per closed trade and `_compute_public_stats()` derived `total_trades` from
`len(returns)`, which is always `len(points) - 1`: the first closed trade
contributed no return, and every subsequent count lagged by one.

`_with_opening_balance()` prepends the starting balance, so N closed trades
produce N returns — which is also what the win-rate and average-return
arithmetic below it already assumed.

**Revised 2026-10-13 (WP-04).** "One point per closed trade" is true of exactly
one of `_load_equity_curve()`'s four branches. The other three produce a broker
snapshot, a DB-trade curve, or — on a fresh account — a flat two-point baseline
at the starting balance with no trades at all, and the flat baseline published
`total_trades: 1` with `win_rate: 0.0`. The measured production case was 138
against a store holding 0. So `_compute_public_stats()` now takes the trade
count from the closed-trade store (`closed_trade_pnls=`, injectable so these
tests do not need a database) and publishes the curve-derived figure separately
as `equity_samples`. Every assertion below was kept; only the fixture learned
where the trades come from. The defect this file was written for — the landing
page's count lagging the app's own trade list — is still the property under
test, now checked against the same rows `/api/trading/trades` lists.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from api.performance import (
    _build_equity_points,
    _compute_public_stats,
    _with_opening_balance,
)

STARTING = 100_000.0
T0 = datetime(2026, 10, 8, 15, 40, tzinfo=UTC)


def _curve_for(trade_pnls: list[float], starting: float = STARTING):
    """The DB-trade branch's shape: one point per closed trade, then the stats."""
    equity = starting
    pairs = []
    for i, pnl in enumerate(trade_pnls):
        equity += pnl
        pairs.append((T0 + timedelta(minutes=i), equity))
    return _build_equity_points(_with_opening_balance(pairs, starting), starting)


class TestOneClosedTrade:
    def test_counts_one_not_zero(self):
        pnls = [-0.0028814681129097153]
        stats = _compute_public_stats(_curve_for(pnls), closed_trade_pnls=pnls)
        assert stats.total_trades == 1, (
            "One closed trade produced zero — the first trade is being dropped again by the returns-length derivation."
        )

    def test_the_curve_starts_at_the_opening_balance(self):
        curve = _curve_for([25.0])
        assert [p.equity for p in curve] == [STARTING, STARTING + 25.0]
        # And the baseline point is timestamped before the trade, not on top of it.
        assert curve[0].timestamp < curve[1].timestamp

    def test_the_same_one_trade_is_also_one_sample(self):
        # In this branch the two quantities coincide — which is exactly why the
        # coincidence could not be told apart from the rule.
        stats = _compute_public_stats(_curve_for([25.0]), closed_trade_pnls=[25.0])
        assert stats.total_trades == 1
        assert stats.equity_samples == 1

    def test_a_losing_first_trade_still_counts_and_reads_as_a_loss(self):
        # A real loss, not dust: the measured one in the sandbox was -0.0029 on
        # 100k, which rounds to -0.0 at four decimals and cannot carry an
        # assertion about direction.
        stats = _compute_public_stats(_curve_for([-250.0]), closed_trade_pnls=[-250.0])
        assert stats.total_trades == 1
        assert stats.win_rate == 0.0
        assert stats.avg_return_pct is not None and stats.avg_return_pct < 0


class TestCountsTrackTheTrades:
    def test_ten_trades_count_ten(self):
        pnls = [float(i + 1) for i in range(10)]
        stats = _compute_public_stats(_curve_for(pnls), closed_trade_pnls=pnls)
        assert stats.total_trades == 10

    def test_win_rate_is_per_trade(self):
        # Three winners, one loser — 75%, measured on trades, not increments.
        stats = _compute_public_stats(_curve_for([10.0, 20.0, -5.0, 30.0]), closed_trade_pnls=[10.0, 20.0, -5.0, 30.0])
        assert stats.total_trades == 4
        assert stats.win_rate == 75.0

    def test_an_empty_book_is_still_honest(self):
        # No trades at all: the curve is the flat baseline, and the count is
        # whatever the DB holds rather than a fabricated number.
        stats = _compute_public_stats([], closed_trade_pnls=[])
        assert stats.total_trades == 0
        assert stats.win_rate is None


class TestTheHelperItself:
    def test_no_pairs_stay_empty(self):
        assert _with_opening_balance([], STARTING) == []

    def test_a_naive_timestamp_is_handled(self):
        # Some callers hand over naive datetimes; the helper must not raise and
        # must still place the baseline first.
        pairs = [(datetime(2026, 10, 8, 12, 0), 100.0)]
        out = _with_opening_balance(pairs, STARTING)
        assert out[0][1] == STARTING
        assert len(out) == 2
