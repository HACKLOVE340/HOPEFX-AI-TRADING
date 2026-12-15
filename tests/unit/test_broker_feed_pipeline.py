"""Broker feed pipeline for the data plant: adapters, quality, store, candles, replay.

Every broker here is a recorded or fake connection: no real account is used.
"""

from __future__ import annotations

import ast
import asyncio
import logging
import math
import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from data_layer.feeds.brokers import (
    SEALED_FROM,
    AdapterUnsupported,
    BinanceAdapter,
    BrokerFeedPipeline,
    BrokerQuote,
    BybitAdapter,
    CandleBuilder,
    CCXTAdapter,
    CrossChecker,
    FeedDisabled,
    FeedEventKind,
    FeedStore,
    IBKRAdapter,
    InstrumentClass,
    LookAheadError,
    MT5Adapter,
    OandaAdapter,
    OrderPathBlocked,
    PaperAdapter,
    QualityEngine,
    QuoteQuality,
    ReadOnlyBroker,
    ReplayEngine,
    SealedWindowError,
    SymbolMap,
    SymbolSpec,
    AlpacaAdapter,
    normalise,
    parse_source_time,
)
from data_layer.feeds.brokers.types import UTC

PKG = Path(__file__).resolve().parents[2] / "data_layer" / "feeds" / "brokers"
T0 = datetime(2026, 12, 14, 10, 0, 0, tzinfo=UTC)


def run(coro):
    return asyncio.run(coro)


# ── fake brokers (recorded shapes from the real connectors) ──────────────────


class OrderCapable:
    """Every fake can also place orders, like the real connectors."""

    def __init__(self):
        self.orders = []

    def place_order(self, *a, **k):  # pragma: no cover - must never be reached
        self.orders.append((a, k))

    async def cancel_order(self, *a, **k):  # pragma: no cover
        self.orders.append(("cancel", a))


class FakeOanda(OrderCapable):
    def __init__(self, prices):
        super().__init__()
        self.prices = prices

    async def get_tick(self, instrument="XAU_USD"):
        p = self.prices.get(instrument)
        if isinstance(p, Exception):
            raise p
        if p is None:
            return None
        bid, ask = p
        return {"instrument": instrument, "bid": bid, "ask": ask, "mid": (bid + ask) / 2, "tradeable": True}


class FakeMT5(OrderCapable):
    def __init__(self, ticks):
        super().__init__()
        self.ticks = ticks

    async def get_tick(self, symbol):
        return self.ticks.get(symbol)


def q(
    feed="oanda-1",
    sym="XAUUSD",
    bid=2300.0,
    ask=2300.5,
    ts=T0,
    ex=None,
    seq=1,
    klass=InstrumentClass.SPOT_METAL,
    independent=True,
    quality=QuoteQuality.GOOD,
    flags=(),
):
    mid = (bid + ask) / 2 if bid is not None and ask is not None else bid
    return BrokerQuote(
        source=feed.split("-")[0],
        feed_id=feed,
        environment="practice",
        independent=independent,
        symbol=sym,
        raw_symbol=sym,
        instrument_class=klass,
        bid=bid,
        ask=ask,
        mid=mid,
        received_ts=ts,
        exchange_ts=ex,
        seq=seq,
        quality=quality,
        flags=tuple(flags),
    )


# ── read-only boundary ────────────────────────────────────────────────────────


def test_adapter_cannot_reach_order_methods():
    broker = FakeOanda({"XAU_USD": (1.0, 1.1)})
    a = OandaAdapter(broker, feed_id="oanda-1", environment="practice")
    with pytest.raises(OrderPathBlocked):
        _ = a.broker.place_order
    with pytest.raises(OrderPathBlocked):
        _ = a.broker.cancel_order
    with pytest.raises(OrderPathBlocked):
        a.broker.prices = {}
    assert broker.orders == []


def test_order_methods_cannot_be_declared_as_reads():
    with pytest.raises(ValueError, match="order methods"):
        ReadOnlyBroker(FakeOanda({}), ("get_tick", "place_order"), "x")


def test_no_module_in_the_package_calls_an_order_method():
    forbidden = {
        "place_order",
        "place_market_order",
        "cancel_order",
        "cancel_all_orders",
        "modify_order",
        "close_position",
        "close_all_positions",
        "partial_close",
        "create_order",
        "submit_order",
    }
    hits = []
    for path in PKG.glob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in forbidden:
                hits.append(f"{path.name}:{node.lineno}:{node.attr}")
    assert hits == []


def test_adapter_refuses_a_broker_without_the_quote_read():
    with pytest.raises(AdapterUnsupported, match="get_tick"):
        OandaAdapter(OrderCapable(), feed_id="o", environment="practice")


def test_adapter_needs_a_feed_id_and_known_environment():
    with pytest.raises(ValueError):
        OandaAdapter(FakeOanda({}), feed_id="", environment="practice")
    with pytest.raises(ValueError):
        OandaAdapter(FakeOanda({}), feed_id="o", environment="prod")


# ── adapters read each connector's recorded shape ─────────────────────────────


def test_oanda_adapter():
    a = OandaAdapter(FakeOanda({"XAU_USD": (2300.0, 2300.4)}), feed_id="o", environment="practice")
    out = run(a.read("XAU_USD"))
    assert out["bid"] == 2300.0 and out["ask"] == 2300.4 and out["ts"] is None


def test_mt5_adapter_reads_seconds_and_milliseconds():
    a = MT5Adapter(
        FakeMT5(
            {
                "XAUUSD": {"bid": 1.0, "ask": 1.2, "time": 1765706400},
                "EURUSD": {"bid": 1.1, "ask": 1.2, "time": 1, "time_msc": 1765706400123},
            }
        ),
        feed_id="m",
        environment="live",
    )
    assert run(a.read("XAUUSD"))["ts_unit"] == "s"
    out = run(a.read("EURUSD"))
    assert out["ts"] == 1765706400123 and out["ts_unit"] == "ms"


def test_ibkr_adapter_builds_contracts_from_the_canonical_symbol():
    calls = []

    class FakeIB(OrderCapable):
        async def get_tick(self, symbol, sec_type, exchange, currency):
            calls.append((symbol, sec_type, exchange, currency))
            return {"bid": 1.0, "ask": 1.1, "last": 1.05}

    a = IBKRAdapter(FakeIB(), feed_id="i", environment="practice")
    run(a.read("EURUSD"))
    run(a.read("USDJPY"))
    run(a.read("XAUUSD"))
    assert calls == [
        ("EUR", "CASH", "IDEALPRO", "USD"),
        ("USD", "CASH", "IDEALPRO", "JPY"),
        ("XAUUSD", "CMDTY", "SMART", "USD"),
    ]


def test_alpaca_sync_quote_runs_off_the_event_loop():
    class FakeAlpaca(OrderCapable):
        def get_quote(self, symbol):
            return {"bid": 10.0, "ask": 10.1, "bid_size": 3, "ask_size": 4, "timestamp": T0}

    a = AlpacaAdapter(
        FakeAlpaca(),
        feed_id="a",
        environment="live",
        symbols=SymbolMap("alpaca", {"SPY": SymbolSpec("SPY", InstrumentClass.EQUITY)}),
    )
    out = run(a.read("SPY"))
    assert out["bid_size"] == 3.0 and out["ts"] == T0


def test_ccxt_and_bybit_read_the_unified_ticker():
    class FakeCCXT(OrderCapable):
        def get_ticker(self, symbol):
            return {"bid": 100.0, "ask": 100.5, "last": 100.2, "timestamp": 1765706400000, "baseVolume": 5.0}

    for cls in (CCXTAdapter, BybitAdapter):
        a = cls(FakeCCXT(), feed_id=cls.source, environment="live")
        raw = a.symbols.raw_symbols()[0]
        out = run(a.read(raw))
        assert out["bid"] == 100.0 and out["ts_unit"] == "ms"


def test_bybit_connector_exposes_a_read_only_ticker():
    source = (Path(__file__).resolve().parents[2] / "brokers" / "bybit_connector.py").read_text()
    assert "def get_ticker(self, symbol: str)" in source


def test_binance_adapter_uses_an_unsigned_get_on_the_existing_session():
    seen = {}

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"bidPrice": "50000.1", "askPrice": "50000.2", "bidQty": "1", "askQty": "2"}

    class Session:
        def get(self, url, params=None):
            seen["url"], seen["params"] = url, params
            return Resp()

        def post(self, *a, **k):  # pragma: no cover
            raise AssertionError("no POST")

    class FakeBinance(OrderCapable):
        session = Session()
        base_url = "https://testnet.example"

    a = BinanceAdapter(FakeBinance(), feed_id="b", environment="testnet")
    out = run(a.read("BTCUSDT"))
    assert seen == {"url": "https://testnet.example/api/v3/ticker/bookTicker", "params": {"symbol": "BTCUSDT"}}
    assert out["bid"] == 50000.1 and out["ts"] is None


def test_paper_feed_is_never_independent():
    class FakePaper(OrderCapable):
        def get_market_price(self, symbol):
            return 2300.0

    a = PaperAdapter(FakePaper(), feed_id="p", environment="paper")
    assert a.independent is False
    assert run(a.read("XAUUSD"))["flags"] == ("mid_only",)


# ── normalisation ─────────────────────────────────────────────────────────────


def _norm(fields, raw="XAU_USD", symbols=None, at=T0):
    return normalise(
        source="oanda",
        feed_id="o",
        environment="practice",
        independent=True,
        symbols=symbols or SymbolMap("oanda"),
        raw_symbol=raw,
        fields=fields,
        received_at=at,
        seq=1,
    )


def test_unmapped_symbol_is_refused_not_guessed():
    quote, events = _norm({"bid": 1, "ask": 2}, raw="XAUUSD")  # OANDA names it XAU_USD
    assert quote is None and events[0].kind is FeedEventKind.UNMAPPED_SYMBOL


def test_stablecoin_pairs_never_map_to_usd():
    assert SymbolMap("binance").resolve("BTCUSDT").canonical == "BTCUSDT"
    assert SymbolMap("binance").resolve("BTCUSD") is None


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [
        (1765706400, None, datetime(2025, 12, 14, 10, 0, tzinfo=UTC)),
        (1765706400123, None, datetime(2025, 12, 14, 10, 0, 0, 123000, tzinfo=UTC)),
        (1765706400123456789, None, datetime(2025, 12, 14, 10, 0, 0, 123456, tzinfo=UTC)),
        (1765706400, "s", datetime(2025, 12, 14, 10, 0, tzinfo=UTC)),
        ("2025-12-14T10:00:00.123456789Z", None, datetime(2025, 12, 14, 10, 0, 0, 123456, tzinfo=UTC)),
        ("2025-12-14T11:00:00+01:00", None, datetime(2025, 12, 14, 10, 0, tzinfo=UTC)),
    ],
)
def test_source_times_become_utc(value, unit, expected):
    assert parse_source_time(value, unit) == (expected, None)


@pytest.mark.parametrize("value", [datetime(2025, 1, 1), "2025-01-01T00:00:00"])
def test_a_time_without_a_zone_is_not_guessed(value):
    assert parse_source_time(value) == (None, "naive_source_time")


@pytest.mark.parametrize("value", [float("nan"), -5, "not a time", True])
def test_unreadable_times_are_flagged(value):
    assert parse_source_time(value) == (None, "unreadable_source_time")


def test_price_scale_and_mid():
    sm = SymbolMap("oanda", {"XAU_USD": SymbolSpec("XAUUSD", InstrumentClass.SPOT_METAL, price_scale=10.0)})
    quote, _ = _norm({"bid": 230.0, "ask": 230.1}, symbols=sm)
    assert quote.bid == 2300.0 and math.isclose(quote.mid, 2300.5)


def test_mid_only_and_one_sided_quotes_are_flagged():
    quote, _ = _norm({"mid": 2300.0})
    assert quote.bid is None and "mid_only" in quote.flags
    quote, _ = _norm({"bid": 2299.0, "mid": 2300.0})
    assert quote.bid is None and quote.ask is None and "one_sided" in quote.flags


def test_a_quote_with_no_price_is_a_bad_tick():
    quote, events = _norm({"bid": None, "ask": None})
    assert quote is None and events[0].kind is FeedEventKind.BAD_TICK


def test_receipt_time_must_carry_a_zone():
    with pytest.raises(ValueError):
        _norm({"bid": 1, "ask": 2}, at=datetime(2026, 1, 1))


# ── quality ───────────────────────────────────────────────────────────────────


def test_crossed_and_non_finite_quotes_are_rejected():
    eng = QualityEngine()
    graded, ev = eng.assess(q(bid=2301.0, ask=2300.0))
    assert graded.quality is QuoteQuality.REJECTED and ev[0].kind is FeedEventKind.BAD_TICK
    graded, _ = eng.assess(q(bid=float("nan"), ask=2300.0, seq=2))
    assert graded.quality is QuoteQuality.REJECTED
    graded, _ = eng.assess(q(bid=-1.0, ask=2300.0, seq=3))
    assert graded.quality is QuoteQuality.REJECTED


def test_clock_skew():
    eng = QualityEngine()
    future, ev = eng.assess(q(ex=T0 + timedelta(seconds=10)))
    assert future.quality is QuoteQuality.REJECTED and ev[0].kind is FeedEventKind.CLOCK_SKEW
    lag, ev = eng.assess(q(ex=T0 - timedelta(minutes=5), ts=T0 + timedelta(seconds=1), seq=2))
    assert lag.quality is QuoteQuality.SUSPECT and "source_lag" in lag.flags
    eng2 = QualityEngine()
    eng2.assess(q(ex=T0, ts=T0))
    back, _ = eng2.assess(q(bid=2300.1, ex=T0 - timedelta(seconds=1), ts=T0 + timedelta(seconds=1), seq=2))
    assert back.quality is QuoteQuality.SUSPECT and "time_went_back" in back.flags


def test_wide_spread_is_suspect():
    graded, ev = QualityEngine().assess(q(bid=2300.0, ask=2320.0))
    assert graded.quality is QuoteQuality.SUSPECT and ev[0].kind is FeedEventKind.WIDE_SPREAD


def test_a_single_outlier_is_suspect_and_a_confirmed_shift_is_accepted():
    eng = QualityEngine()
    eng.assess(q(bid=2300.0, ask=2300.5))
    spike, ev = eng.assess(q(bid=2400.0, ask=2400.5, ts=T0 + timedelta(seconds=1), seq=2))
    assert spike.quality is QuoteQuality.SUSPECT and ev[0].kind is FeedEventKind.OUTLIER
    back, _ = eng.assess(q(bid=2300.1, ask=2300.6, ts=T0 + timedelta(seconds=2), seq=3))
    assert back.quality is QuoteQuality.GOOD
    for i in range(3):
        last, _ = eng.assess(q(bid=2400.0 + i * 0.1, ask=2400.5 + i * 0.1, ts=T0 + timedelta(seconds=3 + i), seq=4 + i))
    assert last.quality is QuoteQuality.GOOD and "level_shift_confirmed" in last.flags


def test_duplicates_are_suspect_and_a_held_quote_raises_one_stale_event():
    eng = QualityEngine()
    eng.assess(q())
    kinds = []
    for i in range(1, 100):
        graded, ev = eng.assess(q(ts=T0 + timedelta(seconds=i), seq=i + 1))
        assert graded.quality is QuoteQuality.SUSPECT and "duplicate" in graded.flags
        kinds += [e.kind for e in ev]
    assert kinds.count(FeedEventKind.STALE) == 1


def test_a_silent_feed_raises_a_gap():
    eng = QualityEngine()
    eng.assess(q())
    _, ev = eng.assess(q(bid=2300.1, ts=T0 + timedelta(seconds=45), seq=2))
    assert [e.kind for e in ev] == [FeedEventKind.GAP]


# ── cross-check ───────────────────────────────────────────────────────────────


def test_crosscheck_agree_disagree_and_no_composite():
    cc = CrossChecker()
    cc.observe(q(feed="oanda-1", bid=2300.0, ask=2300.4))
    cc.observe(q(feed="mt5-1", bid=2300.1, ask=2300.5))
    check, ev = cc.check("XAUUSD", T0 + timedelta(seconds=1))
    assert check.status == "agree" and ev == [] and set(check.mids) == {"oanda-1", "mt5-1"}
    assert not hasattr(check, "price") and not hasattr(check, "composite")
    cc.observe(q(feed="ibkr-1", bid=2320.0, ask=2320.4))
    check, ev = cc.check("XAUUSD", T0 + timedelta(seconds=1))
    assert check.status == "disagree" and ev[0].kind is FeedEventKind.DISAGREEMENT
    assert "ibkr-1=" in ev[0].detail


def test_paper_stale_suspect_and_duplicate_quotes_do_not_count():
    cc = CrossChecker(max_age_s=5)
    cc.observe(q(feed="oanda-1"))
    cc.observe(q(feed="paper-1", bid=2400.0, ask=2400.0, independent=False))
    cc.observe(q(feed="mt5-1", bid=2400.0, ask=2400.0, quality=QuoteQuality.SUSPECT))
    cc.observe(q(feed="ibkr-1", bid=2400.0, ask=2400.0, flags=("duplicate",)))
    check, _ = cc.check("XAUUSD", T0 + timedelta(seconds=1))
    assert check.status == "single_source"
    check, _ = cc.check("XAUUSD", T0 + timedelta(seconds=30))
    assert check.status == "no_data"


# ── candles ───────────────────────────────────────────────────────────────────


def test_candles_close_only_when_a_later_bucket_arrives_and_never_mix_feeds():
    cb = CandleBuilder(("1m",))
    assert cb.add(q(bid=10.0, ask=10.0, ts=T0)) == []
    assert cb.add(q(bid=12.0, ask=12.0, ts=T0 + timedelta(seconds=30), seq=2)) == []
    assert cb.add(q(feed="mt5-1", bid=99.0, ask=99.0, ts=T0 + timedelta(seconds=40))) == []
    done = cb.add(q(bid=11.0, ask=11.0, ts=T0 + timedelta(seconds=61), seq=3))
    assert len(done) == 1
    c = done[0]
    assert (c.feed_id, c.open, c.high, c.low, c.close, c.ticks, c.complete) == (
        "oanda-1",
        10.0,
        12.0,
        10.0,
        12.0,
        2,
        True,
    )


def test_late_suspect_and_duplicate_quotes_stay_out_of_candles():
    cb = CandleBuilder(("1m",))
    cb.add(q(bid=10.0, ask=10.0, ts=T0 + timedelta(seconds=10)))
    cb.add(q(bid=50.0, ask=50.0, ts=T0, seq=2))  # late
    cb.add(q(bid=60.0, ask=60.0, ts=T0 + timedelta(seconds=20), seq=3, quality=QuoteQuality.SUSPECT))
    cb.add(q(bid=70.0, ask=70.0, ts=T0 + timedelta(seconds=30), seq=4, flags=("duplicate",)))
    (c,) = cb.open_candles()
    assert c.high == 10.0 and c.ticks == 1 and cb.late_quotes == 1


def test_candle_buckets_use_source_time_and_daily_is_utc():
    cb = CandleBuilder(("1d", "1h"))
    cb.add(q(ts=T0, ex=datetime(2026, 12, 13, 23, 59, 59, tzinfo=UTC)))
    opens = {c.timeframe: c.open_ts for c in cb.open_candles()}
    assert opens["1d"] == datetime(2026, 12, 13, tzinfo=UTC)
    assert opens["1h"] == datetime(2026, 12, 13, 23, tzinfo=UTC)


def test_unknown_timeframe_is_refused():
    with pytest.raises(ValueError):
        CandleBuilder(("2m",))


# ── store ─────────────────────────────────────────────────────────────────────


def test_store_roundtrip_is_exact_and_idempotent(tmp_path):
    store = FeedStore(tmp_path / "feed.sqlite3")
    original = q(ex=T0 - timedelta(milliseconds=250), flags=("x",))
    assert store.write_quote(original) is True
    assert store.write_quote(original) is False
    (back,) = list(store.quotes())
    assert back == original
    assert store.max_seq("oanda-1") == 1 and store.integrity_ok()


def test_digest_is_stable_and_changes_with_the_data(tmp_path):
    store = FeedStore(tmp_path / "f.sqlite3")
    store.write_quote(q())
    d1 = store.digest()
    assert store.digest() == d1
    store.write_quote(q(seq=2, ts=T0 + timedelta(seconds=1)))
    assert store.digest() != d1


def test_prune_and_only_complete_candles(tmp_path):
    store = FeedStore(tmp_path / "f.sqlite3")
    store.write_quote(q(ts=T0))
    store.write_quote(q(ts=T0 + timedelta(days=10), seq=2))
    assert store.prune(T0 + timedelta(days=1)) == 1
    assert store.counts()["quotes"] == 1
    cb = CandleBuilder(("1m",))
    cb.add(q(ts=T0))
    (open_candle,) = cb.open_candles()
    with pytest.raises(ValueError):
        store.write_candle(open_candle)


# ── replay ────────────────────────────────────────────────────────────────────


def _filled_store(tmp_path):
    store = FeedStore(tmp_path / "r.sqlite3")
    for i in range(20):
        store.write_quote(q(feed="oanda-1", bid=2300 + i, ask=2300.5 + i, ts=T0 + timedelta(seconds=i), seq=i + 1))
        store.write_quote(q(feed="mt5-1", bid=2300 + i, ask=2300.5 + i, ts=T0 + timedelta(seconds=i), seq=i + 1))
    return store


def test_replay_is_deterministic_and_keeps_original_times(tmp_path):
    store = _filled_store(tmp_path)
    first = list(ReplayEngine(store, purpose="operations"))
    second = list(ReplayEngine(store, purpose="operations"))
    assert first == second and len(first) == 40
    assert first[0].received_ts == T0
    assert [x.feed_id for x in first[:2]] == ["mt5-1", "oanda-1"]


def test_replay_cursor_cannot_look_ahead(tmp_path):
    store = _filled_store(tmp_path)
    eng = ReplayEngine(store, purpose="operations")
    for quote in eng:
        latest = eng.cursor.latest("XAUUSD")
        assert latest.received_ts <= quote.received_ts
        if quote.seq == 5:
            with pytest.raises(LookAheadError):
                eng.cursor.latest("XAUUSD", as_of=quote.received_ts + timedelta(seconds=1))
            break


def test_research_replay_refuses_the_sealed_window(tmp_path):
    store = _filled_store(tmp_path)
    with pytest.raises(SealedWindowError):
        ReplayEngine(store, purpose="research")
    with pytest.raises(SealedWindowError):
        ReplayEngine(store, purpose="research", until=datetime(2024, 7, 10, tzinfo=UTC))
    eng = ReplayEngine(store, purpose="research", until=datetime(2024, 7, 9, tzinfo=UTC))
    assert list(eng) == []
    with pytest.raises(ValueError):
        ReplayEngine(store, purpose="trading")


def test_sealed_date_matches_the_benchmark_frozen_split():
    text = (Path(__file__).resolve().parents[2] / "ml" / "benchmark" / "data.py").read_text()
    y, m, d = map(int, re.search(r"FROZEN_TEST_START = dt\.date\((\d+), (\d+), (\d+)\)", text).groups())
    assert datetime(y, m, d).date() == SEALED_FROM


# ── pipeline ──────────────────────────────────────────────────────────────────


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


def test_the_feed_is_off_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv("BROKER_FEED_ENABLED", raising=False)
    adapter = OandaAdapter(FakeOanda({}), feed_id="o", environment="practice")
    with pytest.raises(FeedDisabled):
        BrokerFeedPipeline.from_env([adapter], FeedStore(tmp_path / "x.sqlite3"))
    with pytest.raises(FeedDisabled):
        BrokerFeedPipeline([adapter], FeedStore(tmp_path / "x.sqlite3"), enabled=False)
    monkeypatch.setenv("BROKER_FEED_ENABLED", "true")
    assert BrokerFeedPipeline.from_env([adapter], FeedStore(tmp_path / "x.sqlite3"))


def _pipeline(tmp_path, adapters, clock=None, **kw):
    return BrokerFeedPipeline(adapters, FeedStore(tmp_path / "p.sqlite3"), enabled=True, clock=clock or Clock(), **kw)


def _two_feeds(oanda_prices, mt5_ticks):
    o = OandaAdapter(
        FakeOanda(oanda_prices),
        feed_id="oanda-1",
        environment="practice",
        symbols=SymbolMap("oanda", {"XAU_USD": SymbolSpec("XAUUSD", InstrumentClass.SPOT_METAL)}),
    )
    m = MT5Adapter(
        FakeMT5(mt5_ticks),
        feed_id="mt5-1",
        environment="live",
        symbols=SymbolMap("mt5", {"XAUUSD": SymbolSpec("XAUUSD", InstrumentClass.SPOT_METAL)}),
    )
    return o, m


def test_end_to_end_round_stores_grades_and_crosschecks(tmp_path):
    o, m = _two_feeds(
        {"XAU_USD": (2300.0, 2300.4)}, {"XAUUSD": {"bid": 2300.1, "ask": 2300.5, "time": int(T0.timestamp())}}
    )
    p = _pipeline(tmp_path, [o, m])
    report = run(p.run_once())
    assert report.quotes == 2 and report.good == 2 and report.down == []
    assert report.crosschecks[0].status == "agree"
    stored = list(p.store.quotes())
    assert {x.feed_id for x in stored} == {"oanda-1", "mt5-1"}
    mt5 = next(x for x in stored if x.feed_id == "mt5-1")
    assert mt5.exchange_ts == T0 and mt5.environment == "live"
    assert p.store.crosschecks("XAUUSD")[0]["status"] == "agree"


def test_a_source_drop_raises_one_down_event_and_recovery_raises_up(tmp_path):
    prices = {"XAU_USD": ConnectionError("account 101-004-1234 refused")}
    o, m = _two_feeds(prices, {"XAUUSD": {"bid": 2300.1, "ask": 2300.5}})
    clock = Clock()
    p = _pipeline(tmp_path, [o, m], clock=clock)
    r1 = run(p.run_once())
    clock.t += timedelta(seconds=1)
    m.broker._broker.ticks["XAUUSD"] = {"bid": 2300.2, "ask": 2300.6}
    r2 = run(p.run_once())
    assert r1.down == ["oanda-1"] and r2.down == ["oanda-1"]
    assert r1.good == 1 and r2.good == 1  # the other feed carried on
    downs = p.store.events(FeedEventKind.SOURCE_DOWN.value)
    assert len(downs) == 1 and downs[0]["detail"] == "read failed: ConnectionError"
    prices["XAU_USD"] = (2300.0, 2300.4)
    clock.t += timedelta(seconds=1)
    run(p.run_once())
    assert len(p.store.events(FeedEventKind.SOURCE_UP.value)) == 1


def test_errors_are_logged_without_the_payload(tmp_path, caplog):
    o, _ = _two_feeds({"XAU_USD": ConnectionError("account 101-004-1234 refused")}, {})
    p = _pipeline(tmp_path, [o])
    with caplog.at_level(logging.DEBUG):
        run(p.run_once())
    assert "101-004-1234" not in caplog.text
    assert all("101-004-1234" not in e["detail"] for e in p.store.events())


def test_a_hung_source_times_out_without_stalling_the_others(tmp_path):
    class Hung(FakeOanda):
        async def get_tick(self, instrument="XAU_USD"):
            await asyncio.sleep(10)

    o = OandaAdapter(
        Hung({}),
        feed_id="oanda-1",
        environment="practice",
        symbols=SymbolMap("oanda", {"XAU_USD": SymbolSpec("XAUUSD", InstrumentClass.SPOT_METAL)}),
    )
    _, m = _two_feeds({}, {"XAUUSD": {"bid": 2300.1, "ask": 2300.5}})
    p = _pipeline(tmp_path, [o, m], read_timeout_s=0.05)
    report = run(p.run_once())
    assert report.down == ["oanda-1"] and report.good == 1
    assert "timed out" in p.store.events(FeedEventKind.SOURCE_DOWN.value)[0]["detail"]


def test_a_bad_tick_is_stored_rejected_and_skewed_clock_is_refused(tmp_path):
    future = int((T0 + timedelta(minutes=5)).timestamp())
    o, m = _two_feeds({"XAU_USD": (2301.0, 2300.0)}, {"XAUUSD": {"bid": 2300.1, "ask": 2300.5, "time": future}})
    p = _pipeline(tmp_path, [o, m])
    report = run(p.run_once())
    assert report.rejected == 2 and report.good == 0
    kinds = {e.kind for e in report.events}
    assert {FeedEventKind.BAD_TICK, FeedEventKind.CLOCK_SKEW} <= kinds
    assert report.crosschecks == [] or report.crosschecks[0].status == "no_data"


def test_sequence_numbers_resume_after_a_restart(tmp_path):
    o, _ = _two_feeds({"XAU_USD": (2300.0, 2300.4)}, {})
    path = tmp_path / "s.sqlite3"
    p1 = BrokerFeedPipeline([o], FeedStore(path), enabled=True, clock=Clock())
    run(p1.run_once())
    p2 = BrokerFeedPipeline([o], FeedStore(path), enabled=True, clock=Clock(T0 + timedelta(seconds=1)))
    run(p2.run_once())
    assert [x.seq for x in p2.store.quotes()] == [1, 2]


def test_feed_ids_must_be_unique(tmp_path):
    o, _ = _two_feeds({}, {})
    with pytest.raises(ValueError):
        _pipeline(tmp_path, [o, o])


def test_candles_reach_the_store_from_live_rounds(tmp_path):
    prices = {"XAU_USD": (2300.0, 2300.4)}
    o, _ = _two_feeds(prices, {})
    clock = Clock()
    p = _pipeline(tmp_path, [o], clock=clock, candles=CandleBuilder(("1m",)))
    for i, px in enumerate((2300.0, 2301.0, 2299.0)):
        prices["XAU_USD"] = (px, px + 0.4)
        clock.t = T0 + timedelta(seconds=20 * i)
        run(p.run_once())
    clock.t = T0 + timedelta(seconds=70)
    prices["XAU_USD"] = (2302.0, 2302.4)
    run(p.run_once())
    (c,) = p.store.candles("oanda-1", "XAUUSD", "1m")
    assert c["open"] == pytest.approx(2300.2) and c["high"] == pytest.approx(2301.2)
    assert c["low"] == pytest.approx(2299.2) and c["ticks"] == 3


# ── edges ─────────────────────────────────────────────────────────────────────


def test_store_filters_and_reads(tmp_path):
    store = _filled_store(tmp_path)
    assert len(list(store.quotes(feed_id="mt5-1", symbol="XAUUSD"))) == 20
    window = list(store.quotes(since=T0 + timedelta(seconds=5), until=T0 + timedelta(seconds=6)))
    assert len(window) == 4
    store.write_event(store_event := _event())
    assert store.events()[0]["detail"] == store_event.detail


def _event():
    from data_layer.feeds.brokers import FeedEvent

    return FeedEvent(T0, "oanda-1", "XAUUSD", FeedEventKind.GAP, "no quote for 40.0s")


def test_symbol_map_validation_and_lookup():
    sm = SymbolMap("oanda")
    assert sm.raw_for("XAUUSD") == ["XAU_USD"]
    with pytest.raises(ValueError):
        SymbolMap("x", {"": SymbolSpec("XAUUSD", InstrumentClass.SPOT_METAL)})
    with pytest.raises(ValueError):
        SymbolMap("x", {"A": SymbolSpec("A", InstrumentClass.SPOT_FX, price_scale=0)})
    assert SymbolMap("alpaca").raw_symbols() == []


def test_empty_answers_are_not_quotes_and_status_reports_feeds(tmp_path):
    o, m = _two_feeds({}, {})
    p = _pipeline(tmp_path, [o, m])
    report = run(p.run_once())
    assert report.quotes == 0 and report.down == []
    status = p.status()
    assert [f["feed_id"] for f in status["feeds"]] == ["oanda-1", "mt5-1"]
    assert status["store"]["quotes"] == 0


def test_run_loop_stops_when_asked(tmp_path):
    o, _ = _two_feeds({"XAU_USD": (2300.0, 2300.4)}, {})
    p = _pipeline(tmp_path, [o])

    async def go():
        stop = asyncio.Event()
        task = asyncio.create_task(p.run(stop, interval_s=0.01))
        await asyncio.sleep(0.05)
        stop.set()
        await asyncio.wait_for(task, 1)

    run(go())
    assert p.store.counts()["quotes"] >= 1


def test_ibkr_refuses_symbols_it_has_no_contract_rule_for():
    class FakeIB(OrderCapable):
        async def get_tick(self, *a):
            return {"bid": 1.0, "ask": 1.1}

    a = IBKRAdapter(
        FakeIB(),
        feed_id="i",
        environment="practice",
        symbols=SymbolMap("ibkr", {"BTCUSD": SymbolSpec("BTCUSD", InstrumentClass.CRYPTO)}),
    )
    from data_layer.feeds.brokers import AdapterError

    with pytest.raises(AdapterError):
        run(a.read("BTCUSD"))
    with pytest.raises(AdapterError):
        run(a.read("NOPE"))
