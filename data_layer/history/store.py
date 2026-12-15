# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Our own durable store of broker price history.

One SQLite file (standard library, no extra service). It belongs to HOPEFX,
not to any broker: nothing here holds a broker connection, so removing or
disconnecting a broker leaves every stored bar in place.

Rules:

* **Append only.** A bar is keyed by ``(source, symbol, timeframe, open_time)``.
  Writing a key that already exists never replaces it. If the new values differ
  from the stored ones the difference is written to ``bar_conflicts`` and the
  first value is kept, so a later broker correction is visible, not silent.
* **Every bar names its broker** (``source``). Two brokers' prices for the same
  symbol are kept as two series; nothing is averaged.
* **Bad bars are refused**, not stored, and counted in ``refused_bars`` with
  the reason.
* **No delete method exists.** Retention is the owner's decision.
* Prices are stored as the exact decimal text the broker sent.

Path: ``BAR_HISTORY_DB_PATH`` (default ``data/bar_history/bars.sqlite3``,
gitignored). In containers point it at the writable state volume, e.g.
``/app/state/bar_history.sqlite3``, or it will not survive a container restart.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from .model import Bar, Timeframe, require_utc

DEFAULT_PATH = "data/bar_history/bars.sqlite3"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS bars (
    source TEXT NOT NULL, symbol TEXT NOT NULL, timeframe TEXT NOT NULL,
    open_ts INTEGER NOT NULL,
    open TEXT NOT NULL, high TEXT NOT NULL, low TEXT NOT NULL, close TEXT NOT NULL,
    volume TEXT, basis TEXT NOT NULL, fetched_at INTEGER NOT NULL,
    PRIMARY KEY (source, symbol, timeframe, open_ts)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS bar_conflicts (
    source TEXT NOT NULL, symbol TEXT NOT NULL, timeframe TEXT NOT NULL, open_ts INTEGER NOT NULL,
    kept TEXT NOT NULL, offered TEXT NOT NULL, seen_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS refused_bars (
    source TEXT NOT NULL, symbol TEXT NOT NULL, timeframe TEXT NOT NULL, open_ts INTEGER,
    reason TEXT NOT NULL, seen_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS backfill_state (
    source TEXT NOT NULL, symbol TEXT NOT NULL, timeframe TEXT NOT NULL,
    backward_cursor_ts INTEGER, earliest_reached INTEGER NOT NULL DEFAULT 0,
    empty_windows INTEGER NOT NULL DEFAULT 0, updated_at INTEGER NOT NULL,
    PRIMARY KEY (source, symbol, timeframe)
) WITHOUT ROWID;
"""


def _ts(dt: datetime) -> int:
    return int(require_utc(dt).timestamp())


def _dt(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, tz=UTC)


def _now() -> int:
    return int(datetime.now(UTC).timestamp())


def _values(bar: Bar) -> str:
    vol = "" if bar.volume is None else str(bar.volume)
    return f"{bar.open}|{bar.high}|{bar.low}|{bar.close}|{vol}|{bar.basis}"


@dataclass(frozen=True)
class WriteResult:
    added: int
    duplicates: int
    conflicts: int
    refused: int


@dataclass(frozen=True)
class BackfillState:
    backward_cursor: datetime | None
    earliest_reached: bool
    empty_windows: int


class HistoryStore:
    def __init__(self, path: str | os.PathLike[str] | None = None) -> None:
        target = path if path is not None else os.getenv("BAR_HISTORY_DB_PATH", DEFAULT_PATH)
        self.path = str(target)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=FULL")
        self._db.executescript(_SCHEMA)
        self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ── writing ──────────────────────────────────────────────────────────────

    def write(self, bars: Iterable[Bar]) -> WriteResult:
        added = dups = conflicts = refused = 0
        now = _now()
        with self._lock, self._db:
            for bar in bars:
                problems = bar.problems()
                if problems:
                    refused += 1
                    self._db.execute(
                        "INSERT INTO refused_bars VALUES (?,?,?,?,?,?)",
                        (
                            bar.source,
                            bar.symbol,
                            bar.timeframe.value,
                            _ts(bar.open_time) if bar.open_time.tzinfo else None,
                            "; ".join(problems),
                            now,
                        ),
                    )
                    continue
                key = (bar.source, bar.symbol, bar.timeframe.value, _ts(bar.open_time))
                cur = self._db.execute(
                    "INSERT OR IGNORE INTO bars VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        *key,
                        str(bar.open),
                        str(bar.high),
                        str(bar.low),
                        str(bar.close),
                        None if bar.volume is None else str(bar.volume),
                        bar.basis,
                        now,
                    ),
                )
                if cur.rowcount == 1:
                    added += 1
                    continue
                row = self._db.execute(
                    "SELECT open, high, low, close, volume, basis FROM bars "
                    "WHERE source=? AND symbol=? AND timeframe=? AND open_ts=?",
                    key,
                ).fetchone()
                kept = f"{row[0]}|{row[1]}|{row[2]}|{row[3]}|{row[4] or ''}|{row[5]}"
                offered = _values(bar)
                if kept == offered:
                    dups += 1
                else:
                    conflicts += 1
                    self._db.execute("INSERT INTO bar_conflicts VALUES (?,?,?,?,?,?,?)", (*key, kept, offered, now))
        return WriteResult(added, dups, conflicts, refused)

    # ── reading ──────────────────────────────────────────────────────────────

    def bars(
        self,
        symbol: str,
        timeframe: Timeframe | str,
        source: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> Iterator[Bar]:
        tf = Timeframe.parse(timeframe)
        sql = "SELECT source, open_ts, open, high, low, close, volume, basis FROM bars WHERE symbol=? AND timeframe=?"
        args: list[Any] = [symbol, tf.value]
        if source is not None:
            sql += " AND source=?"
            args.append(source)
        if start is not None:
            sql += " AND open_ts>=?"
            args.append(_ts(start))
        if end is not None:
            sql += " AND open_ts<?"
            args.append(_ts(end))
        sql += " ORDER BY source, open_ts"
        with self._lock:
            rows = self._db.execute(sql, args).fetchall()
        for src, ts, o, h, lo, c, v, basis in rows:
            yield Bar(
                src,
                symbol,
                tf,
                _dt(ts),
                Decimal(o),
                Decimal(h),
                Decimal(lo),
                Decimal(c),
                None if v is None else Decimal(v),
                basis,
            )

    def bounds(self, source: str, symbol: str, timeframe: Timeframe | str) -> tuple[datetime, datetime] | None:
        tf = Timeframe.parse(timeframe)
        with self._lock:
            row = self._db.execute(
                "SELECT MIN(open_ts), MAX(open_ts) FROM bars WHERE source=? AND symbol=? AND timeframe=?",
                (source, symbol, tf.value),
            ).fetchone()
        if row is None or row[0] is None:
            return None
        return _dt(row[0]), _dt(row[1])

    def count(self, source: str | None = None, symbol: str | None = None, timeframe: str | None = None) -> int:
        sql, args = "SELECT COUNT(*) FROM bars WHERE 1=1", []
        for col, val in (("source", source), ("symbol", symbol), ("timeframe", timeframe)):
            if val is not None:
                sql += f" AND {col}=?"
                args.append(val)
        with self._lock:
            return int(self._db.execute(sql, args).fetchone()[0])

    def sources(self, symbol: str | None = None) -> list[str]:
        sql, args = "SELECT DISTINCT source FROM bars", []
        if symbol is not None:
            sql += " WHERE symbol=?"
            args.append(symbol)
        with self._lock:
            return sorted(r[0] for r in self._db.execute(sql, args).fetchall())

    def conflicts(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM bar_conflicts ORDER BY seen_at").fetchall()
        cols = ("source", "symbol", "timeframe", "open_ts", "kept", "offered", "seen_at")
        return [dict(zip(cols, r, strict=True)) for r in rows]

    def refused(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM refused_bars ORDER BY seen_at").fetchall()
        cols = ("source", "symbol", "timeframe", "open_ts", "reason", "seen_at")
        return [dict(zip(cols, r, strict=True)) for r in rows]

    # ── resumable backfill state ─────────────────────────────────────────────

    def state(self, source: str, symbol: str, timeframe: Timeframe | str) -> BackfillState:
        tf = Timeframe.parse(timeframe)
        with self._lock:
            row = self._db.execute(
                "SELECT backward_cursor_ts, earliest_reached, empty_windows FROM backfill_state "
                "WHERE source=? AND symbol=? AND timeframe=?",
                (source, symbol, tf.value),
            ).fetchone()
        if row is None:
            return BackfillState(None, False, 0)
        return BackfillState(None if row[0] is None else _dt(row[0]), bool(row[1]), int(row[2]))

    def save_state(self, source: str, symbol: str, timeframe: Timeframe | str, state: BackfillState) -> None:
        tf = Timeframe.parse(timeframe)
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO backfill_state VALUES (?,?,?,?,?,?,?) "
                "ON CONFLICT(source, symbol, timeframe) DO UPDATE SET "
                "backward_cursor_ts=excluded.backward_cursor_ts, earliest_reached=excluded.earliest_reached, "
                "empty_windows=excluded.empty_windows, updated_at=excluded.updated_at",
                (
                    source,
                    symbol,
                    tf.value,
                    None if state.backward_cursor is None else _ts(state.backward_cursor),
                    int(state.earliest_reached),
                    state.empty_windows,
                    _now(),
                ),
            )
