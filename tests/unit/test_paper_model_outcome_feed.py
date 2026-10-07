"""Paper settlement supplies measured, isolated model outcome evidence."""

import pytest
from types import SimpleNamespace
from contextlib import nullcontext
from copy import deepcopy
from datetime import datetime, timedelta, timezone

from brokers.base import OrderSide, OrderType
from brokers.paper_trading import PaperTradingBroker
from ml.performance_monitor import ModelPerformanceMonitor


@pytest.fixture
def paper(monkeypatch):
    monkeypatch.setattr(PaperTradingBroker, "_init_redis_state", lambda self: None)
    monitor = ModelPerformanceMonitor()
    monkeypatch.setattr("ml.performance_monitor.get_monitor", lambda: monitor)
    broker = PaperTradingBroker(namespace="account", slippage_model="zero", commission_per_lot=2)
    broker._standard_lot_units = 1
    broker.connected = True
    broker.update_market_price("XAUUSD", 2000)
    return broker, monitor


@pytest.mark.asyncio
async def test_public_market_entry_full_close_records_net_outcome_once(paper):
    broker, monitor = paper
    await broker.place_market_order("XAUUSD", "buy", 2, model_version="entry-model")
    assert monitor.status().get("paper_outcomes", {}) == {}
    broker.update_market_price("XAUUSD", 2010)
    broker.close_position("XAUUSD")
    assert monitor.status()["paper_outcomes"][broker._redis_namespace]["entry-model"] == {
        "mean_net_pnl": 12.0,
        "trade_count": 1,
        "evidence_count": 1,
    }
    assert monitor.get_stats() == {}  # paper cannot become live recovery samples
    broker._sync_model_outcomes()
    broker._sync_model_outcomes()
    assert (
        monitor.status()["paper_outcomes"][broker._redis_namespace]["entry-model"]["trade_count"]
        == 1
    )


def test_partial_closes_accumulate_one_full_position_sample(paper):
    broker, monitor = paper
    broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 2, model_version="v1")
    broker.update_market_price("XAUUSD", 2010)
    broker.place_order("XAUUSD", OrderSide.SELL, OrderType.MARKET, 1, model_version="closing-model")
    assert monitor.status().get("paper_outcomes", {}) == {}
    broker.update_market_price("XAUUSD", 2020)
    broker.close_position("XAUUSD")
    stats = monitor.status()["paper_outcomes"][broker._redis_namespace]
    assert stats == {"v1": {"mean_net_pnl": 22.0, "trade_count": 1, "evidence_count": 1}}


@pytest.mark.parametrize("second", [None, "v2"])
def test_mixed_entry_attribution_is_not_guessed(paper, second):
    broker, monitor = paper
    broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 1, model_version="v1")
    broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 1, model_version=second)
    broker.update_market_price("XAUUSD", 2010)
    broker.close_position("XAUUSD")
    assert monitor.status().get("paper_outcomes", {}) == {}


def test_snapshot_preserves_entry_provenance_and_partial_net_pnl(paper):
    broker, _ = paper
    broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 2, model_version="v1")
    broker.update_market_price("XAUUSD", 2010)
    broker.place_order("XAUUSD", OrderSide.SELL, OrderType.MARKET, 1)
    position = broker._snapshot_payload()["positions"][0]
    assert position["model_version"] == "v1"
    assert position["model_realized_pnl"] == 6.0


@pytest.mark.asyncio
async def test_signal_caller_preserves_the_scored_entry_model(paper):
    from core.signal_engine import _place_order_and_notify

    broker, monitor = paper
    await _place_order_and_notify(
        broker,
        SimpleNamespace(),
        "XAUUSD",
        "BUY",
        2,
        {"confidence": 0.9, "model_version": "scored-model"},
    )
    broker.update_market_price("XAUUSD", 2010)
    broker.close_position("XAUUSD")
    assert (
        monitor.status()["paper_outcomes"][broker._redis_namespace]["scored-model"]["mean_net_pnl"]
        == 12.0
    )


@pytest.mark.asyncio
async def test_executor_submission_preserves_explicit_entry_model(paper):
    import time
    from execution.engine import ExecutionEngine, ExecutionRequest

    broker, monitor = paper
    engine = ExecutionEngine.__new__(ExecutionEngine)
    engine._broker = broker
    request = ExecutionRequest(
        symbol="XAUUSD", side="BUY", quantity=2, metadata={"model_version": "executor-model"}
    )
    await engine._submit_to_broker(request, time.monotonic())
    broker.update_market_price("XAUUSD", 2010)
    broker.close_position("XAUUSD")
    assert (
        monitor.status()["paper_outcomes"][broker._redis_namespace]["executor-model"][
            "mean_net_pnl"
        ]
        == 12.0
    )


class SnapshotStore:
    """Deterministic Redis boundary; production restore/transaction code runs."""

    def __init__(self, snapshot):
        self.snapshot = deepcopy(snapshot)
        self.fail = False

    def account_lock(self):
        return nullcontext()

    def load_balance(self):
        return self.snapshot["balance"]

    def load_state_on_boot(self):
        return deepcopy(self.snapshot)

    def load_paper_trades(self):
        return deepcopy(self.snapshot["trades"])

    def load_equity_history(self):
        return deepcopy(self.snapshot["equity_history"])

    def save_account_snapshot(self, **snapshot):
        if self.fail:
            raise RuntimeError("snapshot not committed")
        self.snapshot = deepcopy(snapshot)


@pytest.fixture
def replay_database(paper, tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from database.models import Trade

    broker, _ = paper
    broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 2)
    broker.update_market_price("XAUUSD", 2010)
    broker.close_position("XAUUSD")
    engine = create_engine(f"sqlite:///{tmp_path / 'projection.db'}")
    Trade.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    broker._session_factory = factory
    broker._redis_state = SnapshotStore(broker._snapshot_payload())
    yield broker, factory
    engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "field,value",
    [
        ("trade_id", None),
        ("trade_id", ""),
        ("entry_quantity", True),
        ("entry_quantity", -1),
        ("realized_pnl", float("inf")),
        ("realized_pnl", "12"),
        ("commission", -1),
        ("user_id", "other-user"),
        ("symbol", None),
        ("symbol", "X" * 21),
        ("strategy", "X" * 51),
        ("entry_time", "invalid"),
        ("exit_time", None),
    ],
)
async def test_replay_refuses_invalid_evidence_and_continues(replay_database, field, value):
    from sqlalchemy import select
    from database.models import Trade

    broker, factory = replay_database
    good = deepcopy(broker._redis_state.snapshot["trades"][0])
    bad = deepcopy(good)
    bad["trade_id"] = "a-bad"
    bad[field] = value
    good["trade_id"] = "z-good"
    broker._redis_state.snapshot["trades"] = [bad, good]
    await broker.connect()
    with factory() as session:
        assert [row.trade_id for row in session.scalars(select(Trade)).all()] == ["z-good"]


@pytest.mark.asyncio
async def test_replay_conflict_does_not_overwrite_or_starve_later_records(replay_database):
    from sqlalchemy import select
    from database.models import Trade

    broker, factory = replay_database
    first = broker._redis_state.snapshot["trades"][0]
    first["trade_id"] = "a-first"
    await broker.connect()
    with factory() as session:
        row = session.scalars(select(Trade)).one()
        row.realized_pnl = 999
        session.commit()
    second = deepcopy(first)
    second["trade_id"] = "b-second"
    broker._redis_state.snapshot["trades"].append(second)
    await broker.connect()
    with factory() as session:
        rows = {row.trade_id: row.realized_pnl for row in session.scalars(select(Trade)).all()}
        assert rows == {"a-first": 999, "b-second": 12}


@pytest.mark.asyncio
async def test_replay_bounds_work_and_progresses_through_history(replay_database):
    from sqlalchemy import select
    from database.models import Trade

    broker, factory = replay_database
    template = broker._redis_state.snapshot["trades"][0]
    broker._redis_state.snapshot["trades"] = [
        dict(template, trade_id=f"settled-{i:04}") for i in range(205)
    ]
    for expected in (100, 200, 205):
        # Redis hash iteration is unordered; progress must not depend on it.
        broker._redis_state.snapshot["trades"].reverse()
        await broker.connect()
        with factory() as session:
            assert len(session.scalars(select(Trade)).all()) == expected


def test_unreadable_history_cannot_be_deleted_by_snapshot_rewrite(replay_database):
    broker, _ = replay_database
    broker._redis_state.snapshot["trades"][0]["exit_time"] = "invalid"
    original = deepcopy(broker._redis_state.snapshot)
    with pytest.raises(RuntimeError, match="history requires reconciliation"):
        broker.invoke_consistent("get_closed_trades")
    assert broker._redis_state.snapshot == original


@pytest.mark.parametrize(
    "unavailable",
    ["load_balance", "load_state_on_boot", "load_paper_trades", "load_equity_history"],
)
def test_partial_account_restore_cannot_overwrite_durable_book(paper, unavailable):
    broker, _ = paper
    store = SnapshotStore(broker._snapshot_payload())
    broker._redis_state = store
    broker.invoke_consistent("place_order", "XAUUSD", OrderSide.BUY, OrderType.MARKET, 2)
    before = deepcopy(store.snapshot)

    def fail():
        raise ConnectionError("Redis unavailable")

    setattr(store, unavailable, fail)
    with pytest.raises(RuntimeError, match="restore incomplete"):
        broker.invoke_consistent("get_closed_trades")
    assert store.snapshot == before


def test_sql_replay_does_not_extend_the_redis_account_lease(paper):
    from contextlib import contextmanager

    broker, _ = paper
    store = SnapshotStore(broker._snapshot_payload())
    broker._redis_state = store
    held = []

    @contextmanager
    def lock():
        held.append(True)
        try:
            yield
        finally:
            held.append(False)

    store.account_lock = lock
    original = broker._reconcile_sql_history
    observed = []

    def replay(*args):
        observed.append(held[-1])
        return original(*args)

    broker._reconcile_sql_history = replay
    broker.invoke_consistent("place_order", "XAUUSD", OrderSide.BUY, OrderType.MARKET, 2)
    assert held == [True, False]
    assert observed == [False]


def test_unreadable_position_cannot_be_deleted_by_snapshot_rewrite(paper):
    broker, _ = paper
    store = SnapshotStore(broker._snapshot_payload())
    broker._redis_state = store
    broker.invoke_consistent("place_order", "XAUUSD", OrderSide.BUY, OrderType.MARKET, 2)
    store.snapshot["positions"][0]["quantity"] = -2
    before = deepcopy(store.snapshot)
    with pytest.raises(RuntimeError, match="restore incomplete"):
        broker.invoke_consistent("get_closed_trades")
    assert store.snapshot == before


@pytest.mark.parametrize(
    "field,value",
    [
        ("entry_price", float("nan")),
        ("quantity", float("inf")),
        ("current_price", float("nan")),
        ("unrealized_pnl", float("inf")),
        ("realized_pnl", True),
        ("entry_commission", "4"),
        ("side", "unexpected"),
    ],
)
def test_nonfinite_or_unmeasured_position_cannot_be_restored_as_exposure(paper, field, value):
    broker, _ = paper
    store = SnapshotStore(broker._snapshot_payload())
    broker._redis_state = store
    broker.invoke_consistent("place_order", "XAUUSD", OrderSide.BUY, OrderType.MARKET, 2)
    store.snapshot["positions"][0][field] = value
    before = deepcopy(store.snapshot)
    with pytest.raises(RuntimeError, match="restore incomplete"):
        broker.invoke_consistent("get_closed_trades")
    assert store.snapshot == before


@pytest.mark.asyncio
async def test_replay_normalizes_offset_timestamps_before_sql(replay_database, caplog):
    from sqlalchemy import select
    from database.models import Trade

    broker, factory = replay_database
    record = broker._redis_state.snapshot["trades"][0]
    record["entry_time"] = "2026-10-06T12:00:00+01:00"
    record["exit_time"] = "2026-10-06T13:00:00+01:00"
    await broker.connect()
    await broker.connect()
    with factory() as session:
        row = session.scalars(select(Trade)).one()
        assert row.entry_time == datetime(2026, 10, 6, 11)
        assert row.exit_time == datetime(2026, 10, 6, 12)
    assert "PROJECTION REFUSED" not in caplog.text


def test_partial_restart_finishes_one_net_outcome(paper):
    broker, monitor = paper
    store = SnapshotStore(broker._snapshot_payload())
    broker._redis_state = store
    broker.invoke_consistent(
        "place_order", "XAUUSD", OrderSide.BUY, OrderType.MARKET, 2, model_version="v1"
    )
    broker.update_market_price("XAUUSD", 2010)
    broker.invoke_consistent("place_order", "XAUUSD", OrderSide.SELL, OrderType.MARKET, 1)
    restarted = PaperTradingBroker(namespace="account", slippage_model="zero", commission_per_lot=2)
    restarted._standard_lot_units = 1
    restarted.connected = True
    restarted._redis_state = store
    restarted.update_market_price("XAUUSD", 2020)
    restarted.invoke_consistent("close_position", "XAUUSD")
    restarted._restore_state_from_redis()
    restarted._restore_state_from_redis()
    assert monitor.status()["paper_outcomes"][broker._redis_namespace]["v1"] == {
        "mean_net_pnl": 22.0,
        "trade_count": 1,
        "evidence_count": 1,
    }
    assert store.snapshot["positions"] == []


def test_failed_shared_commit_cannot_publish_close_evidence(paper):
    broker, monitor = paper
    store = SnapshotStore(broker._snapshot_payload())
    broker._redis_state = store
    broker.invoke_consistent(
        "place_order", "XAUUSD", OrderSide.BUY, OrderType.MARKET, 2, model_version="v1"
    )
    broker.update_market_price("XAUUSD", 2010)
    store.fail = True
    with pytest.raises(RuntimeError):
        broker.invoke_consistent("close_position", "XAUUSD")
    assert monitor.status()["paper_outcomes"] == {}
    assert broker.positions["XAUUSD"].quantity == 2
    assert broker._closed_trades == []


@pytest.mark.parametrize("fail_snapshot", [False, True])
def test_database_close_is_published_only_after_shared_commit(paper, tmp_path, fail_snapshot):
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker
    from database.models import Trade

    broker, _ = paper
    engine = create_engine(f"sqlite:///{tmp_path / 'paper.db'}")
    Trade.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    broker._session_factory = factory
    store = SnapshotStore(broker._snapshot_payload())
    broker._redis_state = store
    broker.invoke_consistent("place_order", "XAUUSD", OrderSide.BUY, OrderType.MARKET, 2)
    broker.update_market_price("XAUUSD", 2010)
    observed_before_commit = []
    save = store.save_account_snapshot

    def observe_save(**snapshot):
        with factory() as session:
            observed_before_commit.append(len(session.scalars(select(Trade)).all()))
        save(**snapshot)

    store.save_account_snapshot = observe_save
    store.fail = fail_snapshot
    try:
        if fail_snapshot:
            with pytest.raises(RuntimeError, match="snapshot not committed"):
                broker.invoke_consistent("close_position", "XAUUSD")
        else:
            assert broker.invoke_consistent("close_position", "XAUUSD") is True
        assert observed_before_commit == [0]
        with factory() as session:
            rows = session.scalars(select(Trade)).all()
            assert len(rows) == (0 if fail_snapshot else 1)
            if rows:
                assert rows[0].trade_id == store.snapshot["trades"][0]["trade_id"]
                assert rows[0].realized_pnl == 12
        assert bool(broker.positions) is fail_snapshot
    finally:
        engine.dispose()


def test_history_replay_isolated_and_deduplicated(paper):
    broker, monitor = paper
    broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 2, model_version="v1")
    broker.update_market_price("XAUUSD", 2010)
    broker.close_position("XAUUSD")
    records = broker._snapshot_payload()["trades"]
    monitor.replace_paper_outcomes("other-account", records + records)
    monitor.replace_paper_outcomes("other-account", records + records)
    assert monitor.status()["paper_outcomes"]["other-account"]["v1"] == {
        "mean_net_pnl": 12.0,
        "trade_count": 1,
        "evidence_count": 1,
    }
    monitor.replace_paper_outcomes("other-account", [])
    assert set(monitor.status()["paper_outcomes"]) == {broker._redis_namespace}
    assert monitor.get_stats() == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("restart", [False, True])
async def test_committed_history_repairs_sql_outage_without_duplicate_rows(
    paper, tmp_path, restart, caplog
):
    import asyncio
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker
    from database.models import Trade

    broker, _ = paper
    engine = create_engine(
        f"sqlite:///{tmp_path / 'replay.db'}", connect_args={"check_same_thread": False}
    )
    Trade.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    store = SnapshotStore(broker._snapshot_payload())
    broker._redis_state = store

    def unavailable():
        raise ConnectionError("SQL unavailable")

    broker._session_factory = unavailable
    broker.invoke_consistent("place_order", "XAUUSD", OrderSide.BUY, OrderType.MARKET, 2)
    broker.update_market_price("XAUUSD", 2010)
    broker.invoke_consistent("close_position", "XAUUSD")
    assert len(store.snapshot["trades"]) == 1
    assert store.snapshot["positions"] == []
    with factory() as session:
        assert session.scalars(select(Trade)).all() == []
    if restart:
        broker = PaperTradingBroker(
            namespace="account", slippage_model="zero", session_factory=factory
        )
        broker._redis_state = store
    else:
        broker._session_factory = factory
    caplog.clear()
    try:
        if restart:
            await broker.connect()
            await broker.connect()
        else:
            await asyncio.to_thread(broker.invoke_consistent, "get_closed_trades")
            await asyncio.to_thread(broker.invoke_consistent, "get_closed_trades")
        with factory() as session:
            rows = session.scalars(select(Trade)).all()
            assert len(rows) == 1
            assert rows[0].trade_id == store.snapshot["trades"][0]["trade_id"]
            assert rows[0].realized_pnl == 12
        assert "TRADE NOT PERSISTED" not in caplog.text
    finally:
        engine.dispose()


@pytest.mark.asyncio
async def test_optional_signature_failure_does_not_block_existing_broker(paper):
    from core.signal_engine import _place_order_and_notify

    broker, monitor = paper
    original = broker.place_market_order

    async def market(**kwargs):
        return await original(**kwargs)

    market.__signature__ = "unavailable"
    broker.place_market_order = market
    await _place_order_and_notify(
        broker, SimpleNamespace(), "XAUUSD", "BUY", 2, {"confidence": 0.9, "model_version": "v1"}
    )
    assert broker.positions["XAUUSD"].quantity == 2
    assert monitor.status()["paper_outcomes"] == {}


def test_restored_unordered_history_keeps_latest_settlement_window():
    monitor = ModelPerformanceMonitor()
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    records = [
        {
            "trade_id": str(i),
            "execution_mode": "paper",
            "status": "closed",
            "is_open": False,
            "exit_time": (start + timedelta(seconds=i)).isoformat(),
            "model_outcome": {"model_version": "v1", "net_pnl": float(i)},
        }
        for i in range(150)
    ]
    monitor.replace_paper_outcomes("account", records)
    chronological = monitor.status()["paper_outcomes"]["account"]
    monitor.replace_paper_outcomes("account", list(reversed(records)))
    assert monitor.status()["paper_outcomes"]["account"] == chronological
    assert chronological["v1"] == {"mean_net_pnl": 99.5, "trade_count": 100, "evidence_count": 150}


def test_unscored_basic_fallback_has_no_entry_model_identity():
    import numpy as np
    from core.signal_engine import _predict_basic

    predictor = SimpleNamespace(predict_proba=lambda frame: np.array([[np.nan, np.nan]]))
    probability, version = _predict_basic(predictor, "v1", {"close": 2000}, "XAUUSD", 0.9)
    assert probability == 0.9
    assert version == "none"


def test_refused_advanced_timeframe_has_no_entry_model_identity():
    from core.signal_engine import _predict_advanced

    probability, version = _predict_advanced(
        SimpleNamespace(version="v1"),
        {
            "bars": [
                {
                    "open": 2000,
                    "high": 2001,
                    "low": 1999,
                    "close": 2000,
                    "volume": 1,
                    "timestamp": "2026-01-01T00:00:00+00:00",
                }
            ]
        },
        "XAUUSD",
        None,
    )
    assert probability == 0.5
    assert version == "none"


@pytest.mark.parametrize("invalid_stage", ["predictor", "blend"])
def test_unusable_advanced_score_has_no_entry_model_identity(monkeypatch, invalid_stage):
    import core.signal_engine as signals

    monkeypatch.setattr(signals, "_fetch_macro_df", lambda *args, **kwargs: None)
    monkeypatch.setattr(signals, "_fetch_mtf_df", lambda *args, **kwargs: None)
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    bars = [
        {
            "open": 2000,
            "high": 2001,
            "low": 1999,
            "close": 2000,
            "volume": 1,
            "timestamp": (start + timedelta(days=i)).isoformat(),
        }
        for i in range(120)
    ]
    if invalid_stage == "blend":
        monkeypatch.setattr(signals, "_apply_lstm_signal_blend", lambda *args: float("nan"))
    predictor = SimpleNamespace(
        version="v1",
        predict_proba=lambda *args, **kwargs: float("nan") if invalid_stage == "predictor" else 0.7,
    )
    probability, version = signals._predict_advanced(predictor, {"bars": bars}, "XAUUSD", None)
    assert probability == 0.5
    assert version == "none"
