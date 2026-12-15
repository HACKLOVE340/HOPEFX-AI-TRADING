# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The labelled SMA-cross TEST SIGNAL drives the paper lifecycle end to end.

What is proven here, on synthetic bars and the real ``PaperTradingBroker`` and
``RiskManager``: market data in, a moving-average cross, risk checks, a paper
order and fill, an open position, marks moving unrealised P&L, a partial close,
an opposite cross closing in full and reversing, balance and equity agreeing
with the closed-trade history, and the book surviving a restart through Redis.

What is NOT proven: that the signal has any edge. It is a plumbing check, and
every assertion about money below is an accounting identity, never a return.
"""

from __future__ import annotations

import asyncio
import threading
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit

UTC = timezone.utc
SYMBOL = "XAUUSD"
ENV = {"PAPER_TEST_SIGNAL_ENABLED": "true", "TRADING_MODE": "paper"}

# A path with one bullish cross (fall then rise) and one bearish cross (rise
# then fall), for fast=3 / slow=6 simple moving averages.
FALL = [2000.0 - 5 * i for i in range(8)]  # 2000 .. 1965
RISE = [1970.0 + 8 * i for i in range(8)]  # 1970 .. 2026
DROP = [2020.0 - 9 * i for i in range(8)]  # 2020 .. 1957
PATH = FALL + RISE + DROP


class _FakeRedis:
    """Enough Redis for RedisStateStore; its contents outlive a broker instance.

    The same shape as the fake in test_paper_balance_survives_restart.py, so
    the restart below runs without a Redis server or the fakeredis package.
    """

    def __init__(self) -> None:
        self.kv: dict = {}
        self.sets: dict = {}
        self.lists: dict = {}
        self.hashes: dict = {}
        self._lock = threading.RLock()

    def lock(self, *args, **kwargs):
        redis = self
        key = args[0]

        class Lease:
            local = SimpleNamespace(token=b"fixture-lease")

            def acquire(self):
                redis._lock.acquire()
                redis.kv[key] = self.local.token
                return True

            def release(self):
                redis.kv.pop(key, None)
                redis._lock.release()

        return Lease()

    def pipeline(self, transaction=True):
        redis = self

        class Pipeline:
            def __init__(self):
                self.commands = []
                self.lock_key = None
                self.token = None

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def watch(self, key):
                self.lock_key = key
                self.token = redis.get(key)

            def get(self, key):
                return redis.get(key)

            def smembers(self, key):
                return redis.smembers(key)

            def hgetall(self, key):
                return redis.hgetall(key)

            def multi(self):
                pass

            def __getattr__(self, name):
                if name not in {"set", "delete", "sadd", "srem", "hset", "hdel", "rpush", "ltrim"}:
                    raise AttributeError(name)

                def queue(*args, **kwargs):
                    self.commands.append((name, args, kwargs))

                return queue

            def execute(self):
                if self.lock_key is not None and redis.get(self.lock_key) != self.token:
                    raise RuntimeError("fixture lease changed")
                for name, args, kwargs in self.commands:
                    getattr(redis, name)(*args, **kwargs)
                return []

        return Pipeline()

    def set(self, key, value, ex=None, **_):
        self.kv[key] = value

    def get(self, key):
        return self.kv.get(key)

    def delete(self, *keys):
        for key in keys:
            for store in (self.kv, self.lists, self.sets, self.hashes):
                store.pop(key, None)

    def rpush(self, key, *values):
        self.lists.setdefault(key, []).extend(values)

    def lrange(self, key, start, end):
        rows = self.lists.get(key, [])
        return rows[start:] if end == -1 else rows[start : end + 1]

    def ltrim(self, key, start, end):
        self.lists[key] = self.lrange(key, start, end)

    def sadd(self, key, *members):
        self.sets.setdefault(key, set()).update(members)

    def srem(self, key, *members):
        for member in members:
            self.sets.get(key, set()).discard(member)

    def smembers(self, key):
        return set(self.sets.get(key, set()))

    def hset(self, key, field=None, value=None, mapping=None):
        target = self.hashes.setdefault(key, {})
        if field is not None:
            target[field] = value
        for k, v in (mapping or {}).items():
            target[k] = v

    def hget(self, key, field):
        return self.hashes.get(key, {}).get(field)

    def hgetall(self, key):
        return dict(self.hashes.get(key, {}))

    def hvals(self, key):
        return list(self.hashes.get(key, {}).values())

    def hkeys(self, key):
        return list(self.hashes.get(key, {}))

    def hdel(self, key, *fields):
        for f in fields:
            self.hashes.get(key, {}).pop(f, None)

    def ping(self):
        return True


@pytest.fixture(autouse=True)
def _isolated_kill_switch(tmp_path, monkeypatch):
    """The runner's pre-trade gate reads the process kill switch, and the halt
    test trips it. Keep every activation in this test's own files and clear it
    either side, so no flag lands in the repository and no test inherits one."""
    monkeypatch.setenv("KILL_SWITCH_FLAG_FILE", str(tmp_path / "kill_switch.flag"))
    try:
        from kill_switch import kill_switch as ks
    except Exception:  # the gate refuses on its own when it cannot import the switch
        yield
        return
    monkeypatch.setattr(ks, "_flag_file", tmp_path / "kill_switch.flag")
    monkeypatch.setattr(ks, "_state_file", tmp_path / "kill_switch.state.json")
    ks.reset_for_testing()
    yield
    ks.reset_for_testing()


def _bars(prices, start=None):
    from core.paper_test_signal import Bar

    start = start or datetime(2023, 1, 2, tzinfo=UTC)
    out = []
    prev = prices[0]
    for i, close in enumerate(prices):
        high = max(prev, close) + 1.0
        low = min(prev, close) - 1.0
        out.append(Bar(SYMBOL, start + timedelta(days=i), prev, high, low, close))
        prev = close
    return out


def _broker(redis=None, namespace="paper-test-signal"):
    from brokers.paper_trading import PaperTradingBroker
    from execution.redis_state import RedisStateStore

    broker = PaperTradingBroker(
        config={"initial_balance": 100_000, "slippage_model": "zero"},
        user_id="paper-test",
        namespace=namespace,
    )
    if redis is not None:
        broker._redis_state = RedisStateStore(redis, namespace=namespace, state_ttl=None)
    assert asyncio.run(broker.connect())
    return broker


def _runner(broker, risk=None, **kwargs):
    from core.paper_test_signal import PaperTestSignalRunner
    from risk.manager import RiskManager

    return PaperTestSignalRunner(
        broker,
        risk if risk is not None else RiskManager(),
        SYMBOL,
        fast_period=3,
        slow_period=6,
        max_quantity=1.0,
        env=ENV,
        **kwargs,
    )


def _run(runner, bars):
    return [asyncio.run(runner.on_bar(bar)) for bar in bars]


# ── Paper only ───────────────────────────────────────────────────────────────


def test_it_is_off_unless_enabled():
    from core.paper_test_signal import PaperTestSignalRefused, PaperTestSignalRunner
    from risk.manager import RiskManager

    with pytest.raises(PaperTestSignalRefused, match="PAPER_TEST_SIGNAL_ENABLED"):
        PaperTestSignalRunner(_broker(), RiskManager(), SYMBOL, env={"TRADING_MODE": "paper"})


@pytest.mark.parametrize(
    "live",
    [{"TRADING_MODE": "live"}, {"LIVE_TRADING_ENABLED": "true"}, {"FEATURE_LIVE_TRADING": "1"}],
)
def test_any_live_switch_refuses_it(live):
    from core.paper_test_signal import PaperTestSignalRefused, PaperTestSignalRunner
    from risk.manager import RiskManager

    with pytest.raises(PaperTestSignalRefused, match="paper only"):
        PaperTestSignalRunner(_broker(), RiskManager(), SYMBOL, env={**ENV, **live})


def test_a_broker_that_is_not_the_paper_broker_is_refused():
    from core.paper_test_signal import PaperTestSignalRefused, PaperTestSignalRunner
    from risk.manager import RiskManager

    class LooksLikePaper:
        name = "paper"
        positions: dict = {}

    with pytest.raises(PaperTestSignalRefused, match="not the paper broker"):
        PaperTestSignalRunner(LooksLikePaper(), RiskManager(), SYMBOL, env=ENV)


def test_it_never_trades_without_a_risk_manager():
    from core.paper_test_signal import PaperTestSignalRefused, PaperTestSignalRunner

    with pytest.raises(PaperTestSignalRefused, match="risk"):
        PaperTestSignalRunner(_broker(), None, SYMBOL, env=ENV)


# ── The lifecycle ────────────────────────────────────────────────────────────


def test_the_full_paper_lifecycle_runs_on_the_test_signal():
    from core.paper_test_signal import TEST_SIGNAL_LABEL, TEST_SIGNAL_SOURCE

    broker = _broker()
    runner = _runner(broker)
    bars = _bars(PATH)

    # Up to and including the bullish cross: market data in, signal, risk, order, fill.
    decisions = _run(runner, bars[: len(FALL) + len(RISE) // 2])
    opened = [d for d in decisions if d.action == "opened"]
    assert len(opened) == 1, [d.as_dict() for d in decisions]
    entry = opened[0]
    assert entry.direction == "BUY"
    assert 0 < entry.quantity <= 1.0
    assert entry.fill_price > 0

    position = broker.positions[SYMBOL]
    assert position.model_version == TEST_SIGNAL_SOURCE
    assert position.quantity == pytest.approx(entry.quantity)
    assert position.stop_loss < entry.fill_price < position.take_profit

    # Price moves change unrealised P&L, and equity is balance plus it.
    broker.update_market_price(SYMBOL, entry.fill_price + 10.0)
    info = asyncio.run(broker.get_account_info())
    assert info.unrealized_pnl == pytest.approx(10.0 * entry.quantity)
    assert info.equity == pytest.approx(info.balance + info.unrealized_pnl)

    # Partial close: part of the position realised, the rest stays open.
    balance_before = info.balance
    partial = asyncio.run(runner.partial_close(0.5))
    assert partial["status"] == "ok"
    remaining = broker.positions[SYMBOL].quantity
    assert remaining == pytest.approx(entry.quantity - partial["closed_quantity"])
    assert asyncio.run(broker.get_account_info()).balance == pytest.approx(balance_before + partial["realized_pnl"])

    # The rest of the path: the bearish cross closes the long in full and reverses.
    later = _run(runner, bars[len(FALL) + len(RISE) // 2 :])
    reversed_ = [d for d in later if d.action == "reversed"]
    assert len(reversed_) == 1, [d.as_dict() for d in later]
    assert reversed_[0].direction == "SELL"
    assert reversed_[0].closed_trade_ids
    assert _side(broker.positions[SYMBOL]) == "SELL"
    assert broker.positions[SYMBOL].model_version == TEST_SIGNAL_SOURCE

    # Close the short too, then the books must balance exactly.
    asyncio.run(runner.close())
    assert SYMBOL not in broker.positions
    closed = broker.get_closed_trades()
    assert len(closed) == 3  # partial, the rest of the long, the short
    final = asyncio.run(broker.get_account_info())
    assert final.balance == pytest.approx(100_000 + sum(float(t.realized_pnl) for t in closed))
    assert final.equity == pytest.approx(final.balance)
    # The trade history records each close with its own id and timestamps.
    assert len({t.trade_id for t in closed}) == 3
    assert all(t.exit_time >= t.entry_time for t in closed)

    # Every decision is labelled, and the summary says it is no evidence.
    assert all(d.label == TEST_SIGNAL_LABEL for d in runner.decisions)
    summary = asyncio.run(runner.summary())
    assert summary["evidence_of_edge"] is False
    assert summary["closed_trades"] == 3
    assert summary["realized_pnl_total"] == pytest.approx(final.balance - 100_000)


def _side(position):
    from core.paper_test_signal import _side_of

    return _side_of(position)


def test_a_cross_in_the_direction_held_is_a_hold_not_a_second_order():
    from brokers.base import OrderSide, OrderType

    broker = _broker()
    runner = _runner(broker)
    broker.update_market_price(SYMBOL, FALL[0])
    broker.invoke_consistent("place_order", SYMBOL, OrderSide.BUY, OrderType.MARKET, 0.5)
    orders_before = len(broker.get_orders())

    decisions = _run(runner, _bars(FALL + RISE))
    holds = [d for d in decisions if d.action == "hold"]
    assert len(holds) == 1 and holds[0].direction == "BUY"
    assert not any(d.action in ("opened", "reversed") for d in decisions)
    assert broker.positions[SYMBOL].quantity == pytest.approx(0.5)
    assert len(broker.get_orders()) == orders_before


def test_a_halted_risk_manager_refuses_the_order():
    from risk.manager import RiskManager

    risk = RiskManager()
    risk._halt_trading("test halt")
    broker = _broker()
    runner = _runner(broker, risk=risk)
    decisions = _run(runner, _bars(FALL + RISE))
    assert any(d.action == "refused" and "risk check refused" in d.reason for d in decisions)
    assert SYMBOL not in broker.positions
    assert broker.get_closed_trades() == []


def test_the_pre_trade_gate_refuses_after_sizing_and_before_the_broker(monkeypatch):
    """Risk approval and sizing are not the last word: the platform's
    PreTradeGate checks the exact sized order, and its refusal sends nothing."""
    from risk import pre_trade_gate

    seen = []

    def refuse(self, order):
        seen.append((order.symbol, order.side, order.quantity, order.price, order.stop_loss))
        raise pre_trade_gate.TradeBlockedError(reason_code="TEST_BLOCK", detail="gate said no")

    monkeypatch.setattr(pre_trade_gate.PreTradeGate, "check", refuse)
    broker = _broker()
    runner = _runner(broker)
    decisions = _run(runner, _bars(FALL + RISE))
    refused = [d for d in decisions if d.action == "refused"]
    assert refused and all("pre-trade gate refused: TEST_BLOCK" in d.reason for d in refused)
    assert seen and all(sym == SYMBOL and qty > 0 and px > 0 and sl > 0 for sym, _side, qty, px, sl in seen)
    assert SYMBOL not in broker.positions
    assert broker.get_closed_trades() == []


def test_a_bad_bar_is_refused_before_it_reaches_the_broker():
    from core.paper_test_signal import Bar

    broker = _broker()
    runner = _runner(broker)
    bad = Bar(SYMBOL, datetime(2023, 1, 2, tzinfo=UTC), 2000.0, 1990.0, 1995.0, 2000.0)  # high < low
    decision = asyncio.run(runner.on_bar(bad))
    assert decision.action == "refused"
    assert "market data refused" in decision.reason
    assert SYMBOL not in broker._fed_symbols
    naive = Bar(SYMBOL, datetime(2023, 1, 2), 2000.0, 2001.0, 1999.0, 2000.0)
    assert asyncio.run(runner.on_bar(naive)).action == "refused"


# ── Restart ──────────────────────────────────────────────────────────────────


def test_the_paper_book_survives_a_restart_and_the_next_cross_closes_it(monkeypatch):
    from cache import redis_client

    try:
        redis_client.WatchError  # noqa: B018 - resolves through redis-py when it is installed
    except ImportError:
        # Without redis-py the snapshot write cannot name its WatchError. The
        # fake never raises it, so a stand-in class keeps the restore path real.
        monkeypatch.setitem(redis_client.__dict__, "WatchError", type("WatchError", (Exception,), {}))
    redis = _FakeRedis()
    bars = _bars(PATH)
    split = len(FALL) + len(RISE) // 2

    first = _broker(redis)
    runner1 = _runner(first)
    _run(runner1, bars[:split])
    asyncio.run(runner1.partial_close(0.5))
    before_info = asyncio.run(first.get_account_info())
    before_pos = first.positions[SYMBOL]
    before_trades = sorted(t.trade_id for t in first.get_closed_trades())
    assert before_trades and before_pos.quantity > 0

    # "Restart": a new broker on the same Redis namespace, a new runner.
    second = _broker(redis)
    assert SYMBOL in second.positions
    restored = second.positions[SYMBOL]
    assert restored.quantity == pytest.approx(before_pos.quantity)
    assert restored.entry_price == pytest.approx(before_pos.entry_price)
    assert second.balance == pytest.approx(before_info.balance)
    assert sorted(t.trade_id for t in second.get_closed_trades()) == before_trades

    runner2 = _runner(second)
    assert runner2.warm_up(bars[:split]) == split  # the averages live in memory
    later = _run(runner2, bars[split:])
    assert any(d.action in ("reversed", "closed") for d in later), [d.as_dict() for d in later]
    asyncio.run(runner2.close())
    final = asyncio.run(second.get_account_info())
    closed = second.get_closed_trades()
    assert final.balance == pytest.approx(100_000 + sum(float(t.realized_pnl) for t in closed))

    # And the record is there for the next process too.
    third = _broker(redis)
    assert third.balance == pytest.approx(final.balance)
    assert len(third.get_closed_trades()) == len(closed)
    assert SYMBOL not in third.positions


# ── Analytics read the same book ─────────────────────────────────────────────


def test_the_personal_performance_curve_counts_the_test_signal_trades(monkeypatch):
    pytest.importorskip("fastapi")
    from api import performance

    broker = _broker()
    runner = _runner(broker)
    _run(runner, _bars(PATH))
    asyncio.run(runner.close())
    closed = broker.get_closed_trades()

    class _Registry:
        async def resolve(self, user_id):
            return SimpleNamespace(broker=broker, isolated=True)

    import core.account_registry as registry

    monkeypatch.setattr(registry, "get_account_registry", lambda: _Registry())
    points, trades = asyncio.run(performance._personal_equity_and_trades("paper-test"))
    assert len(trades) == len(closed)
    assert points[-1].equity == pytest.approx(asyncio.run(broker.get_account_info()).equity)


# ── The replay never reads the frozen test split ─────────────────────────────


def test_the_replay_stops_before_the_frozen_test_split():
    import datetime as dt

    from ml.benchmark.data import FROZEN_TEST_START
    from scripts.paper_test_signal_replay import replay_window

    _, end = replay_window("XAUUSD", None)
    assert end == FROZEN_TEST_START
    with pytest.raises(SystemExit, match="frozen test split"):
        replay_window("XAUUSD", FROZEN_TEST_START + dt.timedelta(days=1))
