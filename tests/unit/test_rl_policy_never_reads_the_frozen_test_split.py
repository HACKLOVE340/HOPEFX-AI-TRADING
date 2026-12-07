"""The RL trainer sees only development rows (owner decision 2026-11-29).

``train_on_cached_xauusd`` read XAUUSD from 2020 to the end of the file, so its
holdout (2024-11 to 2026-10, WP-1) sat inside the frozen test split that starts
2024-07-10. Those earlier RL figures are a disclosure, not a result.
"""

from __future__ import annotations

import datetime as dt

from ml.benchmark.data import FROZEN_TEST_START


def test_the_rl_candles_end_before_the_frozen_test_split():
    from ml.trainers.rl_policy import development_candles

    candles = development_candles("XAUUSD")
    assert len(candles) > 500
    last = dt.date.fromisoformat(candles[-1]["timestamp"][:10])
    assert last < FROZEN_TEST_START
    first = dt.date.fromisoformat(candles[0]["timestamp"][:10])
    assert first >= dt.date(2020, 1, 1)
