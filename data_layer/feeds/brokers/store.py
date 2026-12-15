# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Durable store for broker quotes, feed events, candles and cross-checks.

SQLite (standard library, one file) so the plant runs with no extra service.
Every quote is kept, including REJECTED and SUSPECT ones, with its quality,
flags, source time and receipt time, so a replay sees exactly what arrived.
``(feed_id, seq)`` is unique: writing the same quote twice stores it once.
``digest`` hashes a time range in a fixed order, so a dataset can be named by
version and checked for change. ``prune`` removes rows older than a cut-off.

The path comes from ``BROKER_FEED_DB_PATH`` (default
``data/broker_feed/feed.sqlite3``; set ``/app/state/...`` in containers).
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterator

from .candles import Candle
from .types import UTC, BrokerQuote, CrossCheck, FeedEvent, InstrumentClass, QuoteQuality

DEFAULT_PATH = "data/broker_feed/feed.sqlite3"
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS quotes (
    feed_id TEXT NOT NULL, seq INTEGER NOT NULL, source TEXT NOT NULL,
    environment TEXT NOT NULL, independent INTEGER NOT NULL,
    symbol TEXT NOT NULL, raw_symbol TEXT NOT NULL, instrument_class TEXT NOT NULL,
    bid REAL, ask REAL, mid REAL NOT NULL, last REAL, bid_size REAL, ask_size REAL, volume REAL,
    received_ns INTEGER NOT NULL, exchange_ns INTEGER,
    quality TEXT NOT NULL, flags TEXT NOT NULL,
    PRIMARY KEY (feed_id, seq)
);
CREATE INDEX IF NOT EXISTS ix_quotes_symbol_time ON quotes (symbol, received_ns);
CREATE INDEX IF NOT EXISTS ix_quotes_time ON quotes (received_ns);
CREATE TABLE IF NOT EXISTS feed_events (
    ts_ns INTEGER NOT NULL, feed_id TEXT NOT NULL, symbol TEXT, kind TEXT NOT NULL, detail TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_events_time ON feed_events (ts_ns);
CREATE TABLE IF NOT EXISTS candles (
    feed_id TEXT NOT NULL, symbol TEXT NOT NULL, timeframe TEXT NOT NULL, open_ns INTEGER NOT NULL,
    open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL, close REAL NOT NULL, ticks INTEGER NOT NULL,
    PRIMARY KEY (feed_id, symbol, timeframe, open_ns)
);
CREATE TABLE IF NOT EXISTS crosschecks (
    ts_ns INTEGER NOT NULL, symbol TEXT NOT NULL, status TEXT NOT NULL,
    max_deviation_bps REAL, mids TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_crosschecks_time ON crosschecks (ts_ns);
"""


def _ns(ts: datetime | None) -> int | None:
    if ts is None:
        return None
    return ((ts - _EPOCH) // timedelta(microseconds=1)) * 1000


def _dt(ns: int | None) -> datetime | None:
    if ns is None:
        return None
    return _EPOCH + timedelta(microseconds=ns // 1000)


class FeedStore:
    def __init__(self, path: str | os.PathLike[str] | None = None) -> None:
        target = path if path is not None else os.getenv("BROKER_FEED_DB_PATH", DEFAULT_PATH)
        self.path = str(target)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        if self.path != ":memory:":
            self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(_SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ── writes ────────────────────────────────────────────────────────────
    def write_quote(self, q: BrokerQuote) -> bool:
        """Store one quote; False when ``(feed_id, seq)`` was already stored."""
        with self._lock:
            cur = self._db.execute(
                "INSERT OR IGNORE INTO quotes VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    q.feed_id,
                    q.seq,
                    q.source,
                    q.environment,
                    int(q.independent),
                    q.symbol,
                    q.raw_symbol,
                    q.instrument_class.value,
                    q.bid,
                    q.ask,
                    q.mid,
                    q.last,
                    q.bid_size,
                    q.ask_size,
                    q.volume,
                    _ns(q.received_ts),
                    _ns(q.exchange_ts),
                    q.quality.value,
                    json.dumps(list(q.flags)),
                ),
            )
            return cur.rowcount == 1

    def write_event(self, e: FeedEvent) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO feed_events VALUES (?,?,?,?,?)",
                (_ns(e.ts), e.feed_id, e.symbol, e.kind.value, e.detail),
            )

    def write_candle(self, c: Candle) -> None:
        if not c.complete:
            raise ValueError("only complete candles are stored")
        with self._lock:
            self._db.execute(
                "INSERT OR IGNORE INTO candles VALUES (?,?,?,?,?,?,?,?,?)",
                (c.feed_id, c.symbol, c.timeframe, _ns(c.open_ts), c.open, c.high, c.low, c.close, c.ticks),
            )

    def write_crosscheck(self, x: CrossCheck) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO crosschecks VALUES (?,?,?,?,?)",
                (_ns(x.ts), x.symbol, x.status, x.max_deviation_bps, json.dumps(x.mids, sort_keys=True)),
            )

    # ── reads ─────────────────────────────────────────────────────────────
    def quotes(
        self,
        *,
        symbol: str | None = None,
        feed_id: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> Iterator[BrokerQuote]:
        """Quotes in receipt order (then feed, then sequence): a fixed order."""
        sql = "SELECT * FROM quotes WHERE 1=1"
        args: list[Any] = []
        if symbol:
            sql += " AND symbol = ?"
            args.append(symbol)
        if feed_id:
            sql += " AND feed_id = ?"
            args.append(feed_id)
        if since is not None:
            sql += " AND received_ns >= ?"
            args.append(_ns(since))
        if until is not None:
            sql += " AND received_ns <= ?"
            args.append(_ns(until))
        sql += " ORDER BY received_ns, feed_id, seq"
        with self._lock:
            rows = self._db.execute(sql, args).fetchall()
        for r in rows:
            yield BrokerQuote(
                feed_id=r[0],
                seq=r[1],
                source=r[2],
                environment=r[3],
                independent=bool(r[4]),
                symbol=r[5],
                raw_symbol=r[6],
                instrument_class=InstrumentClass(r[7]),
                bid=r[8],
                ask=r[9],
                mid=r[10],
                last=r[11],
                bid_size=r[12],
                ask_size=r[13],
                volume=r[14],
                received_ts=_dt(r[15]),
                exchange_ts=_dt(r[16]),  # type: ignore[arg-type]
                quality=QuoteQuality(r[17]),
                flags=tuple(json.loads(r[18])),
            )

    def candles(self, feed_id: str, symbol: str, timeframe: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute(
                "SELECT open_ns, open, high, low, close, ticks FROM candles "
                "WHERE feed_id=? AND symbol=? AND timeframe=? ORDER BY open_ns",
                (feed_id, symbol, timeframe),
            ).fetchall()
        return [
            {"open_ts": _dt(r[0]), "open": r[1], "high": r[2], "low": r[3], "close": r[4], "ticks": r[5]} for r in rows
        ]

    def events(self, kind: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT ts_ns, feed_id, symbol, kind, detail FROM feed_events"
        args: list[Any] = []
        if kind:
            sql += " WHERE kind = ?"
            args.append(kind)
        sql += " ORDER BY ts_ns, rowid"
        with self._lock:
            rows = self._db.execute(sql, args).fetchall()
        return [{"ts": _dt(r[0]), "feed_id": r[1], "symbol": r[2], "kind": r[3], "detail": r[4]} for r in rows]

    def crosschecks(self, symbol: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT ts_ns, symbol, status, max_deviation_bps, mids FROM crosschecks"
        args: list[Any] = []
        if symbol:
            sql += " WHERE symbol = ?"
            args.append(symbol)
        sql += " ORDER BY ts_ns, rowid"
        with self._lock:
            rows = self._db.execute(sql, args).fetchall()
        return [
            {"ts": _dt(r[0]), "symbol": r[1], "status": r[2], "max_deviation_bps": r[3], "mids": json.loads(r[4])}
            for r in rows
        ]

    # ── integrity and retention ───────────────────────────────────────────
    def digest(self, *, since: datetime | None = None, until: datetime | None = None) -> str:
        """sha256 over the quotes in a time range, in replay order."""
        h = hashlib.sha256()
        for q in self.quotes(since=since, until=until):
            h.update(
                json.dumps(
                    [
                        q.feed_id,
                        q.seq,
                        q.symbol,
                        q.bid,
                        q.ask,
                        q.mid,
                        _ns(q.received_ts),
                        _ns(q.exchange_ts),
                        q.quality.value,
                        list(q.flags),
                    ],
                    separators=(",", ":"),
                ).encode()
            )
        return h.hexdigest()

    def prune(self, older_than: datetime) -> int:
        cut = _ns(older_than)
        with self._lock:
            n = self._db.execute("DELETE FROM quotes WHERE received_ns < ?", (cut,)).rowcount
            self._db.execute("DELETE FROM feed_events WHERE ts_ns < ?", (cut,))
            self._db.execute("DELETE FROM crosschecks WHERE ts_ns < ?", (cut,))
        return n

    def max_seq(self, feed_id: str) -> int:
        with self._lock:
            row = self._db.execute("SELECT MAX(seq) FROM quotes WHERE feed_id = ?", (feed_id,)).fetchone()
        return int(row[0]) if row and row[0] is not None else 0

    def integrity_ok(self) -> bool:
        with self._lock:
            return self._db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

    def counts(self) -> dict[str, int]:
        with self._lock:
            return {
                t: self._db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]  # nosec B608 - fixed table names
                for t in ("quotes", "feed_events", "candles", "crosschecks")
            }
