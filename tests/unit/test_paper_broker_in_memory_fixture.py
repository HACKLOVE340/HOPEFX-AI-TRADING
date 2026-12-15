"""The `paper_broker_in_memory` fixture keeps a PaperTradingBroker off Redis.

With Redis reachable, every paper operation reloads the account from Redis
(`_consistent_account`, for multi-worker consistency). A test that builds a
broker and writes `broker.positions[...]` directly therefore loses that
position on the first operation. Measured 2026-12-13 on f2b1ec341:
test_vol_target_engine_feed_and_tracing.py failed 3 of 26 with Redis up and
passed 26 of 26 without it. Such tests must say they want an in-memory broker.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


def test_the_fixture_gives_an_in_memory_broker(paper_broker_in_memory):
    from brokers.paper_trading import PaperTradingBroker

    assert PaperTradingBroker()._redis_state is None


def test_the_vol_target_file_asks_for_it():
    from pathlib import Path

    src = Path(__file__).with_name("test_vol_target_engine_feed_and_tracing.py").read_text()
    assert "paper_broker_in_memory" in src
