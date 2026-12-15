"""Every tick and bar writer tags its rows real or synthetic, and training drops the synthetic ones.

The 0.5734 accuracy once recorded for ``xgb_horizon5_v3`` was partly leakage from
bars no market printed: flat gap fills (open == high == low == close). Until
2026-12-13 no row carried a tag of its own:

* ``data_feed/redis_tick_writer.build_tick_payload`` wrote no provenance, so a feed
  price and a generated one were stored identically;
* ``cache/market_data_cache.cache_tick`` wrote none either;
* ``data_layer/aggregator/ohlcv_builder`` manufactured flat gap-fill bars with no
  mark, and ``data_layer/tick_bars`` served them to the chart as bars;
* ``ml.cached_series.load_cached_daily`` kept flat bars unless the caller passed
  ``exclude_flat=True``, and ``ml.ab_baseline`` (Gate M) kept them always.

Each test here failed on the tree before that change.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pandas as pd
import pytest

from core.bar_provenance import (
    PROVENANCE_UNKNOWN,
    REASON_FLAGGED,
    REASON_FLAT,
    REASON_UNKNOWN,
    drop_synthetic_bars,
    stamp_tick_provenance,
    tag_synthetic_bars,
)

# ── the shared rule ─────────────────────────────────────────────────────────


def _bars(**extra):
    data = {
        "open": [10.0, 11.0, 12.0, 13.0],
        "high": [10.5, 11.0, 12.5, 13.5],
        "low": [9.5, 11.0, 11.5, 12.5],
        "close": [10.2, 11.0, 12.1, 13.2],
        "volume": [5.0, 0.0, 6.0, 7.0],
    }
    data.update(extra)
    return pd.DataFrame(data)


def test_a_flat_bar_is_synthetic_and_a_ranged_one_is_not():
    tagged = tag_synthetic_bars(_bars())
    assert tagged["is_synthetic"].tolist() == [False, True, False, False]


def test_a_writer_flag_marks_a_row_and_an_unproven_flag_fails_closed():
    frame = _bars(is_synthetic=[False, False, True, None])
    kept, counts = drop_synthetic_bars(frame)
    # row 1 flat, row 2 flagged by its writer, row 3 cannot prove it is real
    assert counts == {REASON_FLAT: 1, REASON_FLAGGED: 1, REASON_UNKNOWN: 1}
    assert len(kept) == 1
    # dropping adds no column: what a feature builder sees is unchanged
    assert list(kept.columns) == list(frame.columns)


def test_a_tick_without_a_boolean_flag_is_stored_synthetic():
    unproven = stamp_tick_provenance({"price": 1.0}, is_synthetic="false")
    assert unproven["is_synthetic"] is True
    assert unproven["data_quality"] == PROVENANCE_UNKNOWN
    real = stamp_tick_provenance({"price": 1.0}, is_synthetic=False, source_type="vendor_rest")
    assert real["is_synthetic"] is False
    assert real["data_quality"] is None


def test_the_tick_fields_are_the_ones_the_reader_restores():
    """``data_layer.types.provenance_from_record`` reads exactly these names."""
    import ast
    from pathlib import Path

    tree = ast.parse((Path(__file__).resolve().parents[2] / "data_layer" / "types.py").read_text())
    fields = next(
        node.value
        for node in tree.body
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "PROVENANCE_FIELDS" for t in node.targets)
    )
    names = {elt.value for elt in fields.elts}
    stamped = stamp_tick_provenance({}, is_synthetic=False)
    assert names <= set(stamped)


# ── tick writers ────────────────────────────────────────────────────────────


def test_the_redis_tick_writer_tags_every_payload():
    from data_feed.redis_tick_writer import build_tick_payload

    untagged = build_tick_payload("EURUSD", 1.1, "yfinance")
    assert untagged["is_synthetic"] is True
    assert untagged["data_quality"] == PROVENANCE_UNKNOWN
    real = build_tick_payload("EURUSD", 1.1, "yfinance", is_synthetic=False, source_type="vendor_rest")
    assert real["is_synthetic"] is False
    assert real["source_type"] == "vendor_rest"
    assert real["source_id"] == "yfinance"
    generated = build_tick_payload("EURUSD", 1.1, "sim", is_synthetic=True)
    assert generated["is_synthetic"] is True


def test_the_vendor_feed_says_its_ticks_are_real():
    from data_feed.multi_source_feed import MultiSourceTickFeed

    seen: dict = {}

    class _Writer:
        async def write(self, **kwargs):
            seen.update(kwargs)
            return True

    feed = MultiSourceTickFeed.__new__(MultiSourceTickFeed)
    feed._tick_writer = _Writer()
    feed._redis_errors = 0
    asyncio.run(feed._publish("EURUSD", 1.1, "twelve_data"))
    assert seen["is_synthetic"] is False
    assert seen["source_type"] == "vendor_rest"


def test_the_market_data_cache_tags_cached_ticks():
    from cache.market_data_cache import TickData, _tagged_tick_dict

    plain = _tagged_tick_dict({"price": 1.0})
    assert plain["is_synthetic"] is True
    assert plain["data_quality"] == PROVENANCE_UNKNOWN

    td = TickData(timestamp=1, price=1.0, volume=0.0, bid=1.0, ask=1.0, bid_volume=0.0, ask_volume=0.0)
    assert _tagged_tick_dict(td)["is_synthetic"] is True
    td_real = TickData(1, 1.0, 0.0, 1.0, 1.0, 0.0, 0.0, is_synthetic=False, source_type="broker_stream")
    assert _tagged_tick_dict(td_real)["is_synthetic"] is False
    # round trip through the cache's own reader shape
    assert TickData.from_dict(_tagged_tick_dict(td_real)).is_synthetic is False

    gold_like = SimpleNamespace(
        to_dict=lambda: {"price": 2000.0},
        is_synthetic=False,
        source_type=SimpleNamespace(value="broker_stream"),
        source_id="oanda",
        environment="practice",
        data_quality="good",
    )
    tagged = _tagged_tick_dict(gold_like)
    assert tagged["is_synthetic"] is False
    assert tagged["source_type"] == "broker_stream"


# ── bar writers ─────────────────────────────────────────────────────────────


def test_a_gap_fill_bar_is_marked_synthetic():
    from data_layer.aggregator.ohlcv_builder import OHLCVBuilder

    builder = OHLCVBuilder(timeframes=["1m"])

    async def run():
        await builder.on_tick("XAUUSD", 2000.0, 1.0, timestamp=60.0)
        await builder.on_tick("XAUUSD", 2001.0, 1.0, timestamp=60.0 * 5 + 1)

    asyncio.run(run())
    bars = builder.get_closed_bars("XAUUSD", "1m", 10)
    assert bars[0].is_synthetic is False
    gaps = [b for b in bars if b.tick_count == 0]
    assert gaps and all(b.is_synthetic for b in gaps)
    assert all(b.to_dict()["is_synthetic"] for b in gaps)


def test_tick_built_bars_carry_the_tag_of_their_ticks():
    from data_layer.tick_bars import TickBarCollector

    collector = TickBarCollector()

    def tick(ts, synthetic):
        return SimpleNamespace(
            symbol="XAUUSD", mid=2000.0 + ts / 1e3, timestamp=float(ts), volume=1.0, is_synthetic=synthetic
        )

    async def run():
        await collector._on_tick(tick(60, False))  # bar [60,120): real
        await collector._on_tick(tick(130, True))  # bar [120,180): synthetic tick
        await collector._on_tick(tick(190, None))  # bar [180,240): unproven tick
        await collector._on_tick(tick(250, False))  # bar [240,300): real
        await collector._on_tick(tick(310, False))  # closes [240,300)

    asyncio.run(run())
    bars = collector.bars("XAUUSD", "1m", 10)
    by_ts = {int(b["timestamp"]): b["is_synthetic"] for b in bars}
    assert by_ts == {120: False, 180: True, 240: True, 300: False}


# ── training and gate readers ───────────────────────────────────────────────


def test_the_training_loader_drops_synthetic_bars_by_default():
    from ml.cached_series import load_cached_daily

    default = load_cached_daily("XAUUSD")
    raw = load_cached_daily("XAUUSD", exclude_flat=False)
    assert default.flat_dropped > 0
    assert len(raw.frame) - len(default.frame) == default.flat_dropped
    f = default.frame
    assert ((f.open == f.high) & (f.high == f.low) & (f.low == f.close)).sum() == 0


def test_gate_m_reads_no_synthetic_bars_unless_asked(tmp_path, monkeypatch):
    from ml.ab_baseline import _load_csv

    path = tmp_path / "bars.csv"
    frame = _bars()
    frame.insert(0, "date", pd.date_range("2021-01-04", periods=len(frame), freq="D"))
    frame.to_csv(path, index=False)

    monkeypatch.delenv("AB_INCLUDE_SYNTHETIC", raising=False)
    assert len(_load_csv(str(path))) == 3
    assert len(_load_csv(str(path), include_synthetic=True)) == 4
    monkeypatch.setenv("AB_INCLUDE_SYNTHETIC", "1")
    assert len(_load_csv(str(path))) == 4


@pytest.mark.parametrize("missing", ["true", 1])
def test_a_non_boolean_flag_in_a_file_is_not_proof(missing):
    frame = _bars(is_synthetic=[False, False, missing, False])
    _, counts = drop_synthetic_bars(frame)
    assert counts.get(REASON_UNKNOWN) == 1
