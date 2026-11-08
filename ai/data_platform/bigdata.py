# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Out-of-core processing on one host (crosswalk 3.15.04).

Not Spark or Dask. What it does, measurably: stream rows from CSV/JSONL in
fixed-size chunks so memory stays bounded by ``chunk_rows``, and run a
group-by aggregation that does not need the keys to fit in memory -- rows are
hash-partitioned to spill files on disk, then each partition is aggregated on
its own (the map/shuffle/reduce shape of a distributed engine, on local files).
Aggregators are mergeable (count, sum, min, max, mean), so partial results from
chunks combine exactly.
"""

from __future__ import annotations

import csv
import hashlib
import json
import tempfile
from collections.abc import Callable, Iterable, Iterator
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

Row = dict[str, Any]


def iter_rows(path: str | Path) -> Iterator[Row]:
    p = Path(path)
    if p.suffix == ".jsonl":
        with p.open(encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    yield json.loads(line)
    elif p.suffix == ".csv":
        with p.open(encoding="utf-8", newline="") as fh:
            yield from csv.DictReader(fh)
    else:
        raise ValueError("only .csv and .jsonl are supported")


def chunks(rows: Iterable[Row], chunk_rows: int) -> Iterator[list[Row]]:
    if chunk_rows < 1:
        raise ValueError("chunk_rows must be >= 1")
    buf: list[Row] = []
    for r in rows:
        buf.append(r)
        if len(buf) >= chunk_rows:
            yield buf
            buf = []
    if buf:
        yield buf


@dataclass
class Agg:
    count: int = 0
    total: float = 0.0
    lo: float | None = None
    hi: float | None = None

    def add(self, v: float) -> None:
        self.count += 1
        self.total += v
        self.lo = v if self.lo is None else min(self.lo, v)
        self.hi = v if self.hi is None else max(self.hi, v)

    def merge(self, o: Agg) -> Agg:
        out = Agg(self.count + o.count, self.total + o.total)
        out.lo = min(x for x in (self.lo, o.lo) if x is not None) if (self.lo, o.lo) != (None, None) else None
        out.hi = max(x for x in (self.hi, o.hi) if x is not None) if (self.hi, o.hi) != (None, None) else None
        return out

    def result(self) -> dict[str, float | int | None]:
        return {
            "count": self.count,
            "sum": self.total,
            "min": self.lo,
            "max": self.hi,
            "mean": self.total / self.count if self.count else None,
        }


@dataclass
class GroupByStats:
    rows: int = 0
    chunks: int = 0
    partitions: int = 0
    max_chunk_rows: int = 0
    bad_rows: list[str] = field(default_factory=list)


def _partition_of(key: str, n: int) -> int:
    return int.from_bytes(hashlib.blake2b(key.encode(), digest_size=4).digest(), "big") % n


def external_groupby(
    rows: Iterable[Row],
    *,
    key: str,
    value: str,
    partitions: int = 8,
    chunk_rows: int = 10_000,
    workdir: str | Path | None = None,
    to_float: Callable[[Any], float] = float,
) -> tuple[dict[str, dict[str, Any]], GroupByStats]:
    """Hash-partition to disk, then aggregate partition by partition."""
    if partitions < 1:
        raise ValueError("partitions must be >= 1")
    stats = GroupByStats(partitions=partitions)
    with tempfile.TemporaryDirectory(dir=workdir) as tmp:
        with ExitStack() as stack:
            files = [
                stack.enter_context(open(Path(tmp) / f"part-{i}.jsonl", "w", encoding="utf-8"))
                for i in range(partitions)
            ]
            for chunk in chunks(rows, chunk_rows):
                stats.chunks += 1
                stats.max_chunk_rows = max(stats.max_chunk_rows, len(chunk))
                for r in chunk:
                    stats.rows += 1
                    try:
                        k, v = str(r[key]), to_float(r[value])
                    except (KeyError, TypeError, ValueError) as exc:
                        stats.bad_rows.append(f"row {stats.rows}: {type(exc).__name__}")
                        continue
                    files[_partition_of(k, partitions)].write(json.dumps([k, v]) + "\n")
        out: dict[str, dict[str, Any]] = {}
        for i in range(partitions):
            local: dict[str, Agg] = {}
            with open(Path(tmp) / f"part-{i}.jsonl", encoding="utf-8") as fh:
                for line in fh:
                    k, v = json.loads(line)
                    local.setdefault(k, Agg()).add(v)
            out.update({k: a.result() for k, a in local.items()})
    return dict(sorted(out.items())), stats
