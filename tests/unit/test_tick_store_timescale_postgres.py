"""Tick store on a real PostgreSQL: the TimescaleDB-tier backend.

These run against the PostgreSQL server named by ``PGHOST`` (a unix-socket
directory, as the other Postgres-gated tests use). They create and use their
own database, ``hopefx_tick_test``, and never touch the application database.
Without ``PGHOST`` or a reachable server they skip.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Generator
from typing import Literal

import pytest

import data_layer.tick_store as ts

_HOST = os.environ.get("PGHOST", "")
_DB = "hopefx_tick_test"


def _admin_connect():
    import importlib

    psycopg2 = importlib.import_module("psycopg2")
    conn = psycopg2.connect(dbname="postgres", user="postgres", host=_HOST)
    conn.autocommit = True
    return conn


@pytest.fixture(scope="module")
def tick_url() -> str:
    if not _HOST:
        pytest.skip("PGHOST not set: Postgres-gated test")
    try:
        conn = _admin_connect()
    except Exception as exc:  # no server reachable
        pytest.skip(f"PostgreSQL not reachable at {_HOST}: {exc}")
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (_DB,))
        if cur.fetchone() is None:
            cur.execute(f'CREATE DATABASE "{_DB}"')
    conn.close()
    return f"postgresql://postgres@/{_DB}?host={_HOST}"


@pytest.fixture()
def store(tick_url: str, monkeypatch: pytest.MonkeyPatch) -> Generator[ts.TickStore, None, None]:
    monkeypatch.setattr(ts, "_FORCE_BACKEND", "timescaledb")
    monkeypatch.setattr(ts, "_TIMESCALEDB_URL", tick_url)
    s = ts.TickStore()
    assert s._backend_name == "_TimescaleBackend"
    yield s


@pytest.fixture()
def symbol(store: ts.TickStore) -> Generator[str, None, None]:
    sym = f"T{uuid.uuid4().hex[:10].upper()}"
    yield sym
    store.flush(sym)


_SEC = 1_000_000_000


def test_batch_insert_commits_on_connection_current_after_cursor_reconnect(monkeypatch: pytest.MonkeyPatch) -> None:
    class RecordingConnection:
        def __init__(self) -> None:
            self.commits = 0
            self.rollbacks = 0

        def commit(self) -> None:
            self.commits += 1

        def rollback(self) -> None:
            self.rollbacks += 1

    class RecordingCursor:
        def __init__(self) -> None:
            self.rows: list[object] = []

        def __enter__(self) -> RecordingCursor:
            return self

        def __exit__(self, exc_type, exc_value, traceback) -> Literal[False]:
            return False

        def executemany(self, sql: str, rows) -> None:
            self.rows.extend(rows)

    stale_connection = RecordingConnection()
    active_connection = RecordingConnection()
    cursor = RecordingCursor()
    backend = object.__new__(ts._TimescaleBackend)
    backend._conn = stale_connection

    def reconnecting_cursor() -> RecordingCursor:
        backend._conn = active_connection
        return cursor

    monkeypatch.setattr(backend, "_cur", reconnecting_cursor)
    ticks = [
        {"symbol": "XAUUSD", "ts_ns": 1_700_000_000_000_000_000, "bid": 1900.0, "ask": 1900.2},
        {"symbol": "XAUUSD", "ts_ns": 1_700_000_001_000_000_000, "bid": 1901.0, "ask": 1901.2},
    ]

    assert backend.batch_insert(ticks) == 2
    assert active_connection.commits == 1
    assert stale_connection.commits == 0
    assert len(cursor.rows) == 2


def test_a_tick_round_trips_through_postgres(store: ts.TickStore, symbol: str) -> None:
    base = 1_700_000_000 * _SEC
    store.insert(symbol, base, 1900.0, 1900.4, volume=2.0, source="oanda")
    latest = store.latest(symbol)
    assert latest is not None
    assert latest["bid"] == pytest.approx(1900.0)
    assert latest["ask"] == pytest.approx(1900.4)
    assert latest["mid"] == pytest.approx(1900.2)
    assert latest["spread"] == pytest.approx(0.4)


def test_latest_is_the_newest_tick_not_the_last_inserted(store: ts.TickStore, symbol: str) -> None:
    base = 1_700_000_000 * _SEC
    store.insert(symbol, base + 5 * _SEC, 1902.0, 1902.4)
    store.insert(symbol, base, 1900.0, 1900.4)  # older, inserted later
    latest = store.latest(symbol)
    assert latest is not None
    assert latest["bid"] == pytest.approx(1902.0)


def test_queries_respect_the_window_and_limit(store: ts.TickStore, symbol: str) -> None:
    base = 1_700_000_000 * _SEC
    for i in range(5):
        store.insert(symbol, base + i * _SEC, 1900.0 + i, 1900.4 + i)
    df = store.query(symbol, since_ns=base + 1 * _SEC, until_ns=base + 3 * _SEC, limit=10)
    assert len(df) == 3
    df_top = store.query(symbol, limit=2)
    assert len(df_top) == 2


def test_ohlcv_bars_are_built_from_the_stored_ticks(store: ts.TickStore, symbol: str) -> None:
    minute = (1_700_000_040 // 60) * 60 * _SEC  # a minute boundary
    store.insert(symbol, minute + 1 * _SEC, 1900.0, 1900.2)
    store.insert(symbol, minute + 20 * _SEC, 1903.0, 1903.2)
    store.insert(symbol, minute + 40 * _SEC, 1901.0, 1901.2)
    bars = store.ohlcv(symbol, timeframe_s=60, limit=5)
    assert len(bars) == 1
    bar = bars.iloc[0]
    assert bar["open"] == pytest.approx(1900.1)
    assert bar["high"] == pytest.approx(1903.1)
    assert bar["low"] == pytest.approx(1900.1)
    assert bar["close"] == pytest.approx(1901.1)


def test_batch_insert_writes_every_tick_in_one_statement(store: ts.TickStore, symbol: str) -> None:
    base = 1_700_000_000 * _SEC
    ticks = [{"symbol": symbol, "ts_ns": base + i, "bid": 1.1, "ask": 1.1002} for i in range(50)]
    assert store.batch_insert(ticks) == 50
    assert len(store.query(symbol, limit=1000)) == 50


def test_flush_deletes_the_symbols_ticks_and_only_those(store: ts.TickStore, symbol: str) -> None:
    base = 1_700_000_000 * _SEC
    other = symbol + "X"
    store.insert(symbol, base, 1.1, 1.1002)
    store.insert(other, base, 1.2, 1.2002)
    assert store.flush(symbol) >= 1
    assert store.latest(symbol) is None
    assert store.latest(other) is not None
    store.flush(other)


def test_health_reports_the_backend(store: ts.TickStore) -> None:
    info = store.health()
    assert info.get("status") == "ok" or info.get("backend") in {"timescaledb", "postgresql", "_TimescaleBackend"}
