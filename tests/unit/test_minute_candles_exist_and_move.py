"""There were no minute candles, and the ones on screen could not move.

Three causes, each measured, each distinct:

**1. No intraday source.** The 48 approved exports are H1 and coarser. GoldAPI
serves 1d/1w/1M only — its own module says *"There is no intraday history
endpoint on any GoldAPI tier... callers should use Dukascopy or OANDA for
intraday."* `data/XAU_USD_M.csv` looks like minutes and is MONTHLY (212 rows,
2006 onward, first two timestamps 2006-02-01 and 2006-03-01).

**2. The chart endpoint could not move.** `/api/trading/ohlcv` resolves price
engine → bundled CSVs → yfinance. Gold is absent from the yfinance map by design
(`_yf_ticker_map()["XAUUSD"] == ""`) because Yahoo has no spot gold ticker and
`GC=F` is futures — a different instrument with a real basis. The bundled CSVs
are frozen files. So a 60-second refetch returned the same last bar.

**3. The bar builder existed and nothing used it.**
`data_layer.aggregator.OHLCVBuilder` aggregates ticks into 1s…1d bars and was
imported by no module in the application — only by its own `__init__`. Verified
working directly: five ticks then one after a minute boundary produced
`1m O=2000 H=2004 L=2000 C=2004 V=5`.

This file pins (3) connected to (1): ticks in, real bars out, and the honest
empty answer when no ticks have arrived.

`--id F278`
"""

from __future__ import annotations

import asyncio
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))


@dataclass
class _Tick:
    symbol: str
    mid: float
    timestamp: float
    volume: float = 1.0


@pytest.fixture()
def collector():
    from data_layer.tick_bars import get_tick_bar_collector

    c = get_tick_bar_collector()
    c.reset()
    yield c
    c.reset()


T0 = 1_700_000_000.0  # 2023-11-14T22:13:20Z


async def _feed(c, count=5, start=T0, price0=2000.0, symbol="XAU/USD"):
    for i in range(count):
        await c._on_tick(_Tick(symbol, price0 + i, start + i))


# ---------------------------------------------------------------------------
# Bars are produced at all
# ---------------------------------------------------------------------------


def test_ticks_produce_a_closed_minute_bar(collector):
    """The whole point: no builder is wired, no minute bar exists."""
    asyncio.run(_feed(collector))
    asyncio.run(collector._on_tick(_Tick("XAU/USD", 2010.0, T0 + 61)))

    bars = collector.bars("XAUUSD", "1m")
    assert len(bars) == 1, f"expected one closed 1m bar, got {len(bars)}"


def test_the_bar_has_the_correct_ohlcv(collector):
    """A bar that is merely present is not enough; the numbers must be the ticks'."""
    asyncio.run(_feed(collector))  # 2000..2004
    asyncio.run(collector._on_tick(_Tick("XAU/USD", 2010.0, T0 + 61)))

    bar = collector.bars("XAUUSD", "1m")[0]
    assert bar["open"] == 2000.0
    assert bar["high"] == 2004.0
    assert bar["low"] == 2000.0
    assert bar["close"] == 2004.0
    assert bar["volume"] == 5.0


def test_the_bar_carries_its_own_timestamp(collector):
    """Every bar at the same x-position looks like a render bug, not a missing field."""
    asyncio.run(_feed(collector))
    asyncio.run(collector._on_tick(_Tick("XAU/USD", 2010.0, T0 + 61)))

    bar = collector.bars("XAUUSD", "1m")[0]
    assert bar["timestamp"] is not None, "the bar has no timestamp, so it cannot be placed"
    parsed = datetime.fromisoformat(bar["timestamp"])
    assert parsed.tzinfo is not None, "the timestamp is naive, so it cannot be ordered"
    # It is the minute the ticks fell in, not the wall clock.
    assert parsed.year == 2023


def test_successive_minutes_produce_successive_bars(collector):
    """Three minutes of ticks must yield two CLOSED bars — the chart needs movement.

    A bar closes only when a tick arrives past its boundary, so the last minute is
    still open. Expecting two closed bars after two minutes was my own mistake, not
    the builder's: `get_closed_bars` returning the open period would be the bug.
    """
    asyncio.run(_feed(collector, count=3, start=T0, price0=2000.0))
    asyncio.run(_feed(collector, count=3, start=T0 + 61, price0=2050.0))
    asyncio.run(_feed(collector, count=1, start=T0 + 122, price0=2100.0))

    bars = collector.bars("XAUUSD", "1m")
    assert len(bars) == 2, f"three minutes of ticks produced {len(bars)} closed bars"
    assert bars[0]["close"] == 2002.0
    assert bars[1]["close"] == 2052.0
    assert bars[0]["timestamp"] < bars[1]["timestamp"], "the bars are not in time order"


def test_the_bars_move_between_minutes(collector):
    """The user-visible symptom: a chart that does not move.

    If a second minute's ticks land in the first minute's bucket, the last bar's
    close never changes and the chart is static however often it refetches.
    """
    asyncio.run(_feed(collector, count=2, start=T0, price0=2000.0))
    asyncio.run(_feed(collector, count=2, start=T0 + 61, price0=2100.0))
    asyncio.run(_feed(collector, count=1, start=T0 + 122, price0=2200.0))

    closes = [b["close"] for b in collector.bars("XAUUSD", "1m")]
    assert len(set(closes)) == len(closes), f"the closes did not move: {closes}"


# ---------------------------------------------------------------------------
# The honest empty answer
# ---------------------------------------------------------------------------


def test_no_ticks_means_no_bars_rather_than_invented_ones(collector):
    """A fabricated candle is a fabricated price observation."""
    assert collector.bars("XAUUSD", "1m") == []


def test_status_reports_that_nothing_is_accumulating(collector):
    status = collector.status()
    assert status["attached"] is False
    assert status["ticks_seen"] == 0
    assert status["accumulating_for_seconds"] == 0.0
    assert "no intraday history" in status["note"].lower() or "There is no intraday" in status["note"]


def test_status_counts_ticks_and_says_how_long_it_has_been_running(collector):
    """The chart must be able to say 'not yet' rather than rendering blank."""
    asyncio.run(_feed(collector))
    status = collector.status()
    assert status["ticks_seen"] == 5
    assert status["first_tick_at"] is not None


# ---------------------------------------------------------------------------
# Refusals
# ---------------------------------------------------------------------------


def test_a_non_positive_price_does_not_create_a_bar(collector):
    """A zero or negative price is a failed fetch, and must not be charted."""
    asyncio.run(collector._on_tick(_Tick("XAU/USD", 0.0, T0)))
    asyncio.run(collector._on_tick(_Tick("XAU/USD", -5.0, T0 + 1)))
    asyncio.run(collector._on_tick(_Tick("XAU/USD", 2000.0, T0 + 61)))

    for bar in collector.bars("XAUUSD", "1m"):
        assert bar["open"] > 0 and bar["close"] > 0


def test_a_tick_with_no_price_is_counted_as_an_error(collector):
    @dataclass
    class _Bad:
        symbol: str = "XAU/USD"
        mid: float | None = None
        timestamp: float = T0
        volume: float = 0.0

    asyncio.run(collector._on_tick(_Bad()))
    assert collector.status()["tick_errors"] == 1


def test_an_unknown_timeframe_returns_empty(collector):
    """`2h` is not a served timeframe; inventing an answer would be worse than none."""
    asyncio.run(_feed(collector))
    assert collector.bars("XAUUSD", "2h") == []


# ---------------------------------------------------------------------------
# Symbol aliasing
# ---------------------------------------------------------------------------


def test_the_alias_map_handles_a_name_the_separator_strip_cannot(collector):
    """`GOLD` is not `XAUUSD` by string surgery — only the alias table knows it.

    The slash/underscore forms collapse anyway, so a mutation removing the map
    survived: for those two spellings it is redundant. `GOLD` is the case that
    proves the map is load-bearing, and without it a tick from a provider that says
    "GOLD" opens a second bar for one instrument.
    """
    from data_layer.tick_bars import canonical_tick_symbol

    assert canonical_tick_symbol("GOLD") == "XAUUSD"

    asyncio.run(_feed(collector, count=2, start=T0, symbol="GOLD", price0=2000.0))
    asyncio.run(_feed(collector, count=2, start=T0 + 2, symbol="XAU/USD", price0=2000.0))
    asyncio.run(collector._on_tick(_Tick("XAUUSD", 2010.0, T0 + 61)))

    bars = collector.bars("XAUUSD", "1m")
    assert len(bars) == 1, "GOLD and XAU/USD were aggregated as different instruments"
    assert bars[0]["volume"] == 4.0


def test_symbol_spellings_do_not_split_the_ticks(collector):
    """`XAU/USD`, `XAU_USD` and `XAUUSD` must aggregate together.

    Unaliased, three spellings would make three bars per period, each holding a
    third of the ticks, and each would look entirely plausible.
    """
    from data_layer.tick_bars import canonical_tick_symbol

    assert canonical_tick_symbol("XAU/USD") == canonical_tick_symbol("XAU_USD")
    assert canonical_tick_symbol("XAU_USD") == canonical_tick_symbol("xauusd")

    asyncio.run(_feed(collector, count=2, start=T0, symbol="XAU/USD"))
    asyncio.run(_feed(collector, count=2, start=T0 + 2, symbol="XAU_USD"))
    asyncio.run(collector._on_tick(_Tick("XAUUSD", 2010.0, T0 + 61)))

    bars = collector.bars("XAUUSD", "1m")
    assert len(bars) == 1, "the symbol spellings were aggregated separately"
    assert bars[0]["volume"] == 4.0


# ---------------------------------------------------------------------------
# The endpoint actually consults the collector
# ---------------------------------------------------------------------------


def test_the_ohlcv_endpoint_reads_tick_bars_for_intraday(collector):
    """A BEHAVIOURAL wiring test, because the collector is useless if nothing calls it.

    The first version of this asserted the source text mentioned the collector. It
    passed after the call was replaced with `tick_bars = []` — the string was still
    there. A test that a guard exists is not a test that it runs.
    """
    from api.trading import _live_tick_bars

    asyncio.run(_feed(collector, count=3, start=T0, price0=2000.0))
    asyncio.run(collector._on_tick(_Tick("XAU/USD", 2005.0, T0 + 61)))

    assert _live_tick_bars("XAUUSD", "1m", 100), (
        "the endpoint's intraday path returned no bars while the collector held one"
    )


def test_the_endpoint_does_not_use_tick_bars_for_coarse_timeframes(collector):
    """A two-minute-old '1d' bar must not displace twenty years of dailies.

    The first version fed only 61 seconds of ticks, so there was no CLOSED hourly
    bar to return and the assertion held for the wrong reason — removing the
    timeframe gate left it green. This one first proves an hourly bar exists, then
    proves the endpoint still refuses to serve it.
    """
    from api.trading import _live_tick_bars

    asyncio.run(_feed(collector, count=3, start=T0, price0=2000.0))
    # A tick 2 hours later closes the 1h bar (and fills the gap).
    asyncio.run(collector._on_tick(_Tick("XAU/USD", 2005.0, T0 + 7201)))

    assert collector.bars("XAUUSD", "1h"), "this test needs a closed hourly bar to be meaningful; none was produced"
    for coarse in ("1h", "4h", "1d", "1w", "1M"):
        assert _live_tick_bars("XAUUSD", coarse, 100) == [], (
            f"{coarse} is served by the bundled export; tick bars must not answer it"
        )


def test_the_collector_is_attached_at_startup():
    """Bars accumulate from boot, so a chart opened later has something to show."""
    source = (REPO / "app.py").read_text()
    assert "get_tick_bar_collector" in source, (
        "nothing attaches the tick collector, so no ticks ever reach the bar builder and the chart stays frozen"
    )


def test_attach_without_an_argument_subscribes_to_the_live_orchestrator(monkeypatch):
    """`app.py` calls `get_tick_bar_collector().attach()` with no argument, so the
    collector must find the process orchestrator itself. It imported a
    `get_market_data_orchestrator` that `data_layer.orchestrator` never defined,
    the ImportError was swallowed at DEBUG, and attach() returned False on every
    boot: the startup test above passed while no tick ever reached the builder."""
    import importlib

    orch_mod = importlib.import_module("data_layer.orchestrator")
    from data_layer.tick_bars import TickBarCollector

    subscribed: list[str] = []

    class _Orchestrator:
        def subscribe_ticks_async(self, name, coro_fn):
            subscribed.append(name)

    monkeypatch.setattr(orch_mod, "orchestrator", _Orchestrator())
    collector = TickBarCollector()
    assert collector.attach() is True
    assert len(subscribed) == 1


def test_attach_is_idempotent_and_prefers_the_async_subscription():
    from data_layer.tick_bars import TickBarCollector

    calls: list[tuple[str, str]] = []

    class _Both:
        def subscribe_ticks_async(self, name, fn):
            calls.append(("async", name))

        def subscribe_ticks(self, name, fn):
            calls.append(("sync", name))

    c = TickBarCollector()
    orch = _Both()
    assert c.attach(orch) is True
    assert c.attach(orch) is True  # a second subscriber would double every bar's volume
    assert calls == [("async", "ohlcv_tick_bars")]
    assert c.status()["attached"] is True


def test_attach_refuses_an_orchestrator_with_no_tick_subscription():
    from data_layer.tick_bars import TickBarCollector

    c = TickBarCollector()
    assert c.attach(object()) is False
    assert c.status()["attached"] is False


def test_attach_reports_a_subscription_that_raises():
    from data_layer.tick_bars import TickBarCollector

    class _Broken:
        def subscribe_ticks(self, name, fn):
            raise RuntimeError("fanout closed")

    c = TickBarCollector()
    assert c.attach(_Broken()) is False
    assert c.status()["attached"] is False


def test_attach_returns_false_when_the_orchestrator_cannot_be_loaded(monkeypatch):
    import importlib

    from data_layer.tick_bars import TickBarCollector

    real = importlib.import_module

    def _fail(name, *a, **k):
        if name == "data_layer.orchestrator":
            raise ImportError("orchestrator unavailable")
        return real(name, *a, **k)

    monkeypatch.setattr(importlib, "import_module", _fail)
    assert TickBarCollector().attach() is False


def test_a_tick_priced_from_bid_and_ask_with_a_datetime_stamp_makes_a_bar(collector):
    @dataclass
    class _Quote:
        symbol: str
        bid: float
        ask: float
        timestamp: datetime

    asyncio.run(collector._on_tick(_Quote("XAU_USD", 1999.0, 2001.0, datetime.fromtimestamp(T0, tz=UTC))))
    asyncio.run(collector._on_tick(_Quote("XAU_USD", 2009.0, 2011.0, datetime.fromtimestamp(T0 + 61, tz=UTC))))
    bars = collector.bars("XAUUSD", "1m")
    assert len(bars) == 1
    assert bars[0]["open"] == 2000.0
    assert collector.status()["ticks_seen"] == 2


def test_bars_is_empty_for_an_unserved_timeframe_or_before_any_tick():
    from data_layer.tick_bars import TickBarCollector

    c = TickBarCollector()
    assert c.bars("XAUUSD", "1m") == []
    assert c.has_bars("XAUUSD", "1m") is False
    assert c.bars("XAUUSD", "1w") == []
