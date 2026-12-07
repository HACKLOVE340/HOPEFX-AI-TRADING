# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A small star-schema analytical warehouse on SQLite (crosswalk 3.15.05).

Separate from the application database by construction: it opens its own file.
Provides what makes a warehouse a warehouse rather than a copy of OLTP tables:

* dimensions with surrogate keys and **SCD type 2** history (a changed
  attribute closes the current row and opens a new one; history is kept);
* a fact table whose rows reference dimension surrogate keys resolved
  **as of the fact's event time**;
* **idempotent batch loads** -- a ``batch_id`` already loaded is refused, so a
  retried ETL job cannot double-count;
* a load log recording every batch, its row count and its time.

Schema names are identifiers validated against a strict pattern before any SQL
is built; all values are bound parameters.
"""

from __future__ import annotations

import re
import sqlite3
import threading
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

_IDENT = re.compile(r"^[a-z][a-z0-9_]{0,40}$")
FAR_FUTURE = "9999-12-31T00:00:00+00:00"


def _ident(name: str) -> str:
    if not _IDENT.match(name):
        raise ValueError(f"invalid identifier {name!r}")
    return name


class BatchAlreadyLoaded(RuntimeError):
    pass


class Warehouse:
    def __init__(self, path: str = ":memory:") -> None:
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        self._dims: dict[str, tuple[str, tuple[str, ...]]] = {}
        self._facts: dict[str, tuple[dict[str, str], tuple[str, ...]]] = {}
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS etl_load_log (batch_id TEXT PRIMARY KEY, target TEXT NOT NULL, "
            "rows INTEGER NOT NULL, loaded_at TEXT NOT NULL)"
        )

    def define_dimension(self, name: str, natural_key: str, attributes: Sequence[str]) -> None:
        n, nk = _ident(name), _ident(natural_key)
        attrs = tuple(_ident(a) for a in attributes)
        cols = ", ".join(f"{a} TEXT" for a in attrs)
        with self._lock, self._db:
            self._db.execute(
                f"CREATE TABLE IF NOT EXISTS dim_{n} (sk INTEGER PRIMARY KEY AUTOINCREMENT, {nk} TEXT NOT NULL, "
                f"{cols}, valid_from TEXT NOT NULL, valid_to TEXT NOT NULL, is_current INTEGER NOT NULL)"
            )
            self._db.execute(f"CREATE INDEX IF NOT EXISTS ix_dim_{n}_nk ON dim_{n}({nk}, valid_from)")
        self._dims[n] = (nk, attrs)

    def define_fact(self, name: str, dimensions: Mapping[str, str], measures: Sequence[str]) -> None:
        """``dimensions`` maps a fact column holding a natural key -> dimension name."""
        n = _ident(name)
        dims = {_ident(c): _ident(d) for c, d in dimensions.items()}
        for d in dims.values():
            if d not in self._dims:
                raise KeyError(f"dimension {d!r} is not defined")
        ms = tuple(_ident(m) for m in measures)
        cols = ", ".join(
            [f"{c}_sk INTEGER NOT NULL REFERENCES dim_{d}(sk)" for c, d in dims.items()] + [f"{m} REAL" for m in ms]
        )
        with self._lock, self._db:
            self._db.execute(
                f"CREATE TABLE IF NOT EXISTS fact_{n} (event_time TEXT NOT NULL, batch_id TEXT NOT NULL, {cols})"
            )
        self._facts[n] = (dims, ms)

    def _claim_batch(self, batch_id: str, target: str, rows: int) -> None:
        try:
            self._db.execute(
                "INSERT INTO etl_load_log VALUES (?,?,?,?)", (batch_id, target, rows, datetime.now(UTC).isoformat())
            )
        except sqlite3.IntegrityError as exc:
            raise BatchAlreadyLoaded(batch_id) from exc

    def upsert_dimension(self, name: str, rows: Sequence[Mapping[str, Any]], *, as_of: str, batch_id: str) -> int:
        """SCD2 load; returns how many new versions were opened."""
        nk, attrs = self._dims[_ident(name)]
        opened = 0
        with self._lock, self._db:
            self._claim_batch(batch_id, f"dim_{name}", len(rows))
            for r in rows:
                key = str(r[nk])
                cur = self._db.execute(
                    f"SELECT sk, {', '.join(attrs)} FROM dim_{name} WHERE {nk}=? AND is_current=1", (key,)
                ).fetchone()
                new_vals = tuple(None if r.get(a) is None else str(r.get(a)) for a in attrs)
                if cur is not None and tuple(cur[1:]) == new_vals:
                    continue
                if cur is not None:
                    self._db.execute(f"UPDATE dim_{name} SET valid_to=?, is_current=0 WHERE sk=?", (as_of, cur[0]))
                self._db.execute(
                    f"INSERT INTO dim_{name} ({nk}, {', '.join(attrs)}, valid_from, valid_to, is_current) "
                    f"VALUES (?, {', '.join('?' * len(attrs))}, ?, ?, 1)",
                    (key, *new_vals, as_of, FAR_FUTURE),
                )
                opened += 1
        return opened

    def _sk_as_of(self, dim: str, key: str, when: str) -> int:
        nk, _ = self._dims[dim]
        row = self._db.execute(
            f"SELECT sk FROM dim_{dim} WHERE {nk}=? AND valid_from<=? AND valid_to>? ORDER BY valid_from DESC LIMIT 1",
            (key, when, when),
        ).fetchone()
        if row is None:
            raise KeyError(f"no {dim} version for {key!r} at {when}")
        return int(row[0])

    def load_facts(self, name: str, rows: Sequence[Mapping[str, Any]], *, batch_id: str) -> int:
        dims, ms = self._facts[_ident(name)]
        cols = ["event_time", "batch_id", *[f"{c}_sk" for c in dims], *ms]
        with self._lock, self._db:
            self._claim_batch(batch_id, f"fact_{name}", len(rows))
            for r in rows:
                when = str(r["event_time"])
                vals = [
                    when,
                    batch_id,
                    *[self._sk_as_of(d, str(r[c]), when) for c, d in dims.items()],
                    *[float(r[m]) for m in ms],
                ]
                self._db.execute(
                    f"INSERT INTO fact_{name} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals
                )
        return len(rows)

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[tuple]:
        """Read-only queries only."""
        if not re.match(r"^\s*(select|with)\b", sql, re.I) or ";" in sql.strip().rstrip(";"):
            raise PermissionError("only single SELECT statements are allowed")
        return [tuple(r) for r in self._db.execute(sql, params)]

    def load_log(self) -> list[tuple]:
        return self.query("SELECT batch_id, target, rows FROM etl_load_log ORDER BY loaded_at, batch_id")
