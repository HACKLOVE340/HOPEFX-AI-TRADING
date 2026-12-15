# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Broker history: backfill to the broker's first bar, keep it after the broker is gone.

Every test drives a fake broker; no network, no real account.
"""

from __future__ import annotations

import ast
import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from data_layer.history import (
    Backfiller,
    BackfillDisabled,
    HistorySource,
    HistoryStore,
    SourceError,
    Timeframe,
    consolidate,
    find_gaps,
    make_bar,
)
from data_layer.history.model import step

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)


async def _no_sleep(_s: float) -> None:
    return None


class FakeBroker(HistorySource):
    """Serves hourly-or-any bars from ``first`` to ``NOW``; can drop, fail or skew."""

    max_bars = 50

    def __init__(self, name, first, tf=Timeframe.H1, base=100.0, missing=(), basis="mid", fail=False):
        super().__init__(name)
        self.first, self.tf, self.base, self.missing, self.basis, self.fail = first, tf, base, set(missing), basis, fail
        self.calls = 0

    async def _fetch(self, raw, tf, start, end):
        self.calls += 1
        if self.fail:
            raise ConnectionError("broker gone")
        out, ts = [], max(start, self.first)
        while ts < end and ts < NOW:
            if ts not in self.missing:
                out.append(ts)
            ts = step(ts, tf)
        return out[: self.max_bars]

    def _to_bar(self, symbol, tf, ts):
        p = self.base + (ts.timestamp() % 97) / 10
        return make_bar(self.name, symbol, tf, ts, p, p + 1, p - 1, p + 0.5, 10, self.basis)


def _bf(store, **kw):
    return Backfiller(store, sleep=_no_sleep, now=lambda: NOW, **kw)


def _run(coro):
    return asyncio.run(coro)


def test_backfill_reaches_the_brokers_first_bar(tmp_path):
    first = NOW - timedelta(hours=500)
    broker = FakeBroker("oanda", first)
    store = HistoryStore(tmp_path / "h.sqlite3")
    [rep] = _run(_bf(store).run(broker, {"XAUUSD": "XAU_USD"}, ["H1"]))
    assert rep.error is None
    assert rep.earliest == first
    assert rep.latest == NOW - timedelta(hours=1)
    assert rep.earliest_reached
    assert store.count("oanda", "XAUUSD", "H1") == 500
    assert store.sources("XAUUSD") == ["oanda"]


def test_history_stays_after_the_broker_is_disconnected_and_the_process_restarts(tmp_path):
    path = tmp_path / "h.sqlite3"
    store = HistoryStore(path)
    _run(_bf(store).run(FakeBroker("oanda", NOW - timedelta(hours=200)), {"XAUUSD": "XAU_USD"}, ["H1"]))
    before = list(store.bars("XAUUSD", "H1"))
    store.close()

    # New process, broker removed: a dead broker changes nothing that was stored.
    store = HistoryStore(path)
    dead = FakeBroker("oanda", NOW - timedelta(hours=200), fail=True)
    [rep] = _run(_bf(store).run(dead, {"XAUUSD": "XAU_USD"}, ["H1"], recheck_earliest=True))
    assert rep.error and "ConnectionError" in rep.error
    assert list(store.bars("XAUUSD", "H1")) == before
    assert len(before) == 200


def test_an_outage_is_never_recorded_as_the_start_of_history(tmp_path):
    store = HistoryStore(tmp_path / "h.sqlite3")
    [rep] = _run(_bf(store).run(FakeBroker("oanda", NOW, fail=True), {"XAUUSD": "X"}, ["H1"]))
    assert rep.error
    assert not store.state("oanda", "XAUUSD", "H1").earliest_reached


def test_writing_the_same_bars_twice_stores_them_once(tmp_path):
    store = HistoryStore(tmp_path / "h.sqlite3")
    bars = [make_bar("oanda", "XAUUSD", "H1", NOW - timedelta(hours=i), 10, 11, 9, 10.5) for i in range(5)]
    assert store.write(bars).added == 5
    again = store.write(bars)
    assert (again.added, again.duplicates, again.conflicts) == (0, 5, 0)
    assert store.count() == 5


def test_a_changed_bar_never_replaces_the_stored_one_and_is_recorded(tmp_path):
    store = HistoryStore(tmp_path / "h.sqlite3")
    t = NOW - timedelta(hours=3)
    store.write([make_bar("oanda", "XAUUSD", "H1", t, 10, 11, 9, 10.5)])
    res = store.write([make_bar("oanda", "XAUUSD", "H1", t, 10, 12, 9, 11)])
    assert res.conflicts == 1
    [kept] = store.bars("XAUUSD", "H1")
    assert kept.high == Decimal("11") and kept.close == Decimal("10.5")
    [c] = store.conflicts()
    assert c["kept"].startswith("10|11|9|10.5") and c["offered"].startswith("10|12|9|11")


def test_bad_bars_are_refused_with_a_reason(tmp_path):
    store = HistoryStore(tmp_path / "h.sqlite3")
    res = store.write([make_bar("oanda", "XAUUSD", "H1", NOW, 10, 9, 11, 10)])  # high below low
    assert res.refused == 1 and store.count() == 0
    assert "high is below low" in store.refused()[0]["reason"]


def test_prices_keep_every_digit_the_broker_sent(tmp_path):
    store = HistoryStore(tmp_path / "h.sqlite3")
    store.write([make_bar("oanda", "EURUSD", "M1", NOW, "1.085431", "1.085439", "1.085401", "1.085417")])
    [bar] = store.bars("EURUSD", "M1")
    assert bar.close == Decimal("1.085417")


def test_a_naive_time_is_refused():
    with pytest.raises(ValueError, match="time zone"):
        make_bar("oanda", "XAUUSD", "H1", datetime(2026, 1, 1), 1, 1, 1, 1)


def test_a_stopped_backfill_resumes_where_it_stopped(tmp_path):
    first = NOW - timedelta(hours=400)
    store = HistoryStore(tmp_path / "h.sqlite3")
    broker = FakeBroker("oanda", first)
    [r1] = _run(_bf(store, max_requests_per_series=3).run(broker, {"XAUUSD": "X"}, ["H1"]))
    assert r1.error and "budget" in r1.error
    assert store.count() == 150
    calls = broker.calls
    [r2] = _run(_bf(store).run(broker, {"XAUUSD": "X"}, ["H1"]))
    assert r2.earliest == first and store.count() == 400
    assert broker.calls - calls < 15  # did not start again from now


def test_forward_run_adds_only_new_bars_and_skips_the_forming_bar(tmp_path):
    store = HistoryStore(tmp_path / "h.sqlite3")
    broker = FakeBroker("oanda", NOW - timedelta(hours=100))
    _run(_bf(store).run(broker, {"XAUUSD": "X"}, ["H1"]))
    later = NOW + timedelta(hours=5, minutes=30)
    bf = Backfiller(store, sleep=_no_sleep, now=lambda: later)
    import tests.unit.test_broker_history_store_and_backfill as me

    old = me.NOW
    me.NOW = later
    try:
        [rep] = _run(bf.run(broker, {"XAUUSD": "X"}, ["H1"]))
    finally:
        me.NOW = old
    assert rep.added == 5
    assert rep.latest == datetime(2026, 12, 13, 16, 0, tzinfo=UTC)


def test_gaps_are_found_and_weekends_are_not_gaps_for_fx():
    fri = datetime(2026, 12, 11, 19, 0, tzinfo=UTC)
    mon = datetime(2026, 12, 13, 23, 0, tzinfo=UTC)
    bars = [make_bar("o", "EURUSD", "H1", t, 1, 1, 1, 1) for t in (fri, mon)]
    assert find_gaps(bars, Timeframe.H1, "24x5") == []
    assert find_gaps(bars, Timeframe.H1, "24x7")[0].missing == 51
    gap = [make_bar("o", "BTCUSD", "H1", NOW - timedelta(hours=h), 1, 1, 1, 1) for h in (5, 1)]
    [g] = find_gaps(gap, Timeframe.H1)
    assert (g.start, g.missing) == (NOW - timedelta(hours=4), 3)


def test_backfill_repairs_a_gap_the_broker_can_fill(tmp_path):
    store = HistoryStore(tmp_path / "h.sqlite3")
    hole = {NOW - timedelta(hours=h) for h in (10, 11, 12)}
    patchy = FakeBroker("oanda", NOW - timedelta(hours=60), missing=hole)
    _run(_bf(store).run(patchy, {"XAUUSD": "X"}, ["H1"]))
    assert len(find_gaps(store.bars("XAUUSD", "H1"), Timeframe.H1)) == 1
    [rep] = _run(_bf(store).run(FakeBroker("oanda", NOW - timedelta(hours=60)), {"XAUUSD": "X"}, ["H1"]))
    assert rep.gaps_left == 0 and store.count() == 60


def test_every_timeframe_from_one_minute_to_monthly_is_backfilled(tmp_path):
    store = HistoryStore(tmp_path / "h.sqlite3")
    for tf, first in [
        (Timeframe.M1, NOW - timedelta(minutes=120)),
        (Timeframe.D1, datetime(2026, 9, 1, tzinfo=UTC)),
        (Timeframe.W1, datetime(2026, 6, 1, tzinfo=UTC)),
        (Timeframe.MN1, datetime(2020, 1, 1, tzinfo=UTC)),
    ]:
        b = FakeBroker("oanda", first, tf)
        [rep] = _run(_bf(store).run(b, {"XAUUSD": "X"}, [tf]))
        assert rep.earliest == first and rep.earliest_reached, tf
    assert store.count(timeframe="MN1") == 83  # Jan 2020 .. Nov 2026; December is still forming


def test_backfill_is_off_unless_switched_on(tmp_path, monkeypatch):
    monkeypatch.delenv("BAR_BACKFILL_ENABLED", raising=False)
    with pytest.raises(BackfillDisabled):
        Backfiller.from_env(HistoryStore(tmp_path / "h.sqlite3"))
    monkeypatch.setenv("BAR_BACKFILL_ENABLED", "true")
    assert Backfiller.from_env(HistoryStore(tmp_path / "h.sqlite3"))


def test_consolidated_history_fills_one_brokers_gaps_from_another_and_runs_longer(tmp_path):
    store = HistoryStore(tmp_path / "h.sqlite3")
    hole = {NOW - timedelta(hours=h) for h in range(20, 26)}
    a = FakeBroker("oanda", NOW - timedelta(hours=100), missing=hole)
    b = FakeBroker("mt5", NOW - timedelta(hours=300))
    for src in (a, b):
        _run(_bf(store).run(src, {"XAUUSD": "X"}, ["H1"]))
    out = consolidate(store, "XAUUSD", "H1", priority=["oanda", "mt5"])
    assert len(out.bars) == 300
    assert out.filled_from == {"oanda": 94, "mt5": 206}
    assert {b.source for b in out.bars if b.open_time in hole} == {"mt5"}
    # raw bars untouched
    assert store.count("oanda") == 94 and store.count("mt5") == 300


def test_without_a_priority_the_better_scored_broker_leads_deterministically(tmp_path):
    store = HistoryStore(tmp_path / "h.sqlite3")
    holes = {NOW - timedelta(hours=h) for h in range(5, 60, 3)}
    _run(_bf(store).run(FakeBroker("patchy", NOW - timedelta(hours=80), missing=holes), {"X": "X"}, ["H1"]))
    _run(_bf(store).run(FakeBroker("clean", NOW - timedelta(hours=80)), {"X": "X"}, ["H1"]))
    one = consolidate(store, "X", "H1")
    two = consolidate(store, "X", "H1")
    assert one.ranking[0].source == "clean"
    assert [b.source for b in one.bars] == [b.source for b in two.bars]


def test_disagreeing_bars_are_reported_not_silently_replaced(tmp_path):
    store = HistoryStore(tmp_path / "h.sqlite3")
    _run(_bf(store).run(FakeBroker("a", NOW - timedelta(hours=10)), {"X": "X"}, ["H1"]))
    _run(_bf(store).run(FakeBroker("b", NOW - timedelta(hours=10), base=110.0), {"X": "X"}, ["H1"]))
    out = consolidate(store, "X", "H1", priority=["a", "b"], tolerance_bps=25)
    assert len(out.disagreements) == 10
    assert all(b.source == "a" for b in out.bars)


def test_bars_of_another_price_basis_are_not_spliced_in(tmp_path):
    store = HistoryStore(tmp_path / "h.sqlite3")
    _run(_bf(store).run(FakeBroker("oanda", NOW - timedelta(hours=10)), {"X": "X"}, ["H1"]))
    _run(_bf(store).run(FakeBroker("mt5", NOW - timedelta(hours=40), basis="bid"), {"X": "X"}, ["H1"]))
    out = consolidate(store, "X", "H1", priority=["oanda", "mt5"])
    assert "basis" in out.refused["mt5"]
    assert len(out.bars) == 10


def test_daily_bars_off_the_utc_boundary_are_not_spliced_in(tmp_path):
    store = HistoryStore(tmp_path / "h.sqlite3")
    ny = [make_bar("ny", "X", "D1", datetime(2026, 12, d, 22, 0, tzinfo=UTC), 1, 1, 1, 1) for d in (1, 2)]
    utc = [make_bar("utc", "X", "D1", datetime(2026, 12, d, tzinfo=UTC), 1, 1, 1, 1) for d in (1, 2)]
    store.write(ny + utc)
    out = consolidate(store, "X", "D1")
    assert "boundary" in out.refused["ny"]
    assert {b.source for b in out.bars} == {"utc"}


def test_research_can_pin_one_broker(tmp_path):
    store = HistoryStore(tmp_path / "h.sqlite3")
    for name in ("a", "b"):
        _run(_bf(store).run(FakeBroker(name, NOW - timedelta(hours=5)), {"X": "X"}, ["H1"]))
    assert {b.source for b in store.bars("X", "H1", source="b")} == {"b"}


def test_store_has_no_delete_path():
    tree = ast.parse((Path(__file__).resolve().parents[2] / "data_layer/history/store.py").read_text())
    sql = [n.value.upper() for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    assert not [s for s in sql if "DELETE FROM" in s or "DROP TABLE" in s or "UPDATE BARS" in s]
    methods = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    assert not methods & {"delete", "prune", "purge", "remove", "clear"}


def test_sources_never_touch_an_order_method():
    banned = {"place_order", "cancel_order", "close_position", "modify_order", "create_order", "order_send"}
    tree = ast.parse((Path(__file__).resolve().parents[2] / "data_layer/history/sources.py").read_text())
    touched = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not touched & banned


def test_oanda_and_ccxt_and_mt5_adapters_map_their_rows(tmp_path):
    from data_layer.history import CcxtHistory, Mt5History, OandaHistory

    class Oanda:
        async def get_ohlcv_candles(self, **kw):
            assert kw["granularity"] == "D"
            return [
                {"time": "2026-12-01T00:00:00.000000000Z", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 3}
            ]

    class Ex:
        id, rateLimit = "binance", 50

        def fetch_ohlcv(self, sym, tf, since, limit):
            assert tf == "1M"
            return [[int(datetime(2026, 11, 1, tzinfo=UTC).timestamp() * 1000), 1, 2, 0.5, 1.5, 9]]

    class MT5:
        TIMEFRAME_H1 = 16385

        def copy_rates_range(self, sym, tf, start, end):
            return [
                {"time": int(NOW.timestamp()) - 3600, "open": 1, "high": 2, "low": 0.5, "close": 1.5, "tick_volume": 4}
            ]

    s, e = datetime(2020, 1, 1, tzinfo=UTC), NOW
    [o] = _run(OandaHistory(Oanda()).fetch("XAUUSD", "XAU_USD", Timeframe.D1, s, e))
    [c] = _run(CcxtHistory(Ex()).fetch("BTCUSD", "BTC/USDT", Timeframe.MN1, s, e))
    [m] = _run(Mt5History(MT5()).fetch("XAUUSD", "XAUUSD", Timeframe.H1, s, e))
    assert (o.source, o.basis, o.open_time.day) == ("oanda", "mid", 1)
    assert (c.source, c.basis) == ("ccxt:binance", "last")
    assert (m.source, m.basis) == ("mt5", "bid")

    class DeadMT5(MT5):
        def copy_rates_range(self, *a):
            return None

    with pytest.raises(SourceError):
        _run(Mt5History(DeadMT5()).fetch("XAUUSD", "XAUUSD", Timeframe.H1, s, e))


def test_one_empty_window_does_not_end_the_backfill(tmp_path):
    # A halt or a long holiday can leave a whole request window empty; older bars still exist.
    first = NOW - timedelta(hours=300)
    halt = {NOW - timedelta(hours=h) for h in range(100, 170)}
    store = HistoryStore(tmp_path / "h.sqlite3")
    [rep] = _run(_bf(store).run(FakeBroker("oanda", first, missing=halt), {"X": "X"}, ["H1"]))
    assert rep.earliest == first


def test_ibkr_adapter_reads_history_on_its_own_connection_and_respects_the_window():
    from types import SimpleNamespace

    from data_layer.history import IbkrHistory

    calls = []

    class FakeIB:
        async def reqHistoricalDataAsync(self, contract, **kw):
            calls.append((contract, kw))
            end = kw["endDateTime"]
            return [
                SimpleNamespace(date=end - timedelta(minutes=m), open=2, high=3, low=1, close=2.5, volume=-1)
                for m in (1, 2, 3)
            ]

    src = IbkrHistory(FakeIB(), contract_for=lambda raw: f"contract:{raw}")
    assert src.bars_per_request(Timeframe.M1) == 1440 and src.bars_per_request(Timeframe.H1) == 720
    assert Timeframe.D1 not in src.timeframes  # IBKR daily bars follow the exchange session
    end = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    bars = _run(src.fetch("XAUUSD", "XAUUSD", Timeframe.M1, end - timedelta(minutes=2), end))
    assert [b.open_time for b in bars] == [end - timedelta(minutes=2), end - timedelta(minutes=1)]
    assert all(b.volume is None and b.basis == "mid" for b in bars)
    contract, kw = calls[0]
    assert contract == "contract:XAUUSD"
    assert (kw["barSizeSetting"], kw["durationStr"], kw["whatToShow"]) == ("1 min", "1 D", "MIDPOINT")
    assert src.min_interval_s >= 10  # 60 requests per ten minutes
    with pytest.raises(SourceError):
        _run(src.fetch("XAUUSD", "XAUUSD", Timeframe.D1, end - timedelta(days=2), end))
    with pytest.raises(ValueError):
        IbkrHistory(FakeIB(), contract_for=str, what_to_show="BID_ASK")
