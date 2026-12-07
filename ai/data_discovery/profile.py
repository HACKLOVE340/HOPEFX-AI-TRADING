# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Profile tabular files found under a root directory."""

from __future__ import annotations

import csv
import hashlib
import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

SUFFIXES = (".csv", ".jsonl")
MAX_ROWS = 200_000


@dataclass(frozen=True)
class ColumnProfile:
    name: str
    dtype: str  # int | float | datetime | bool | string | empty
    null_rate: float


@dataclass(frozen=True)
class DatasetProfile:
    path: str
    sha256: str
    rows: int
    truncated: bool
    columns: tuple[ColumnProfile, ...]
    time_column: str | None
    time_min: str | None
    time_max: str | None
    can_train: bool = False
    notes: tuple[str, ...] = field(default_factory=tuple)


def _parses(parse: Callable[[str], object], s: str) -> bool:
    """True when ``parse(s)`` succeeds. A ValueError here is the answer ("not that type"), not a fault."""
    try:
        parse(s)
    except ValueError:
        return False
    return True


def _kind(v: str) -> str:
    s = v.strip()
    if s.lower() in ("true", "false"):
        return "bool"
    if _parses(int, s):
        return "int"
    if _parses(float, s):
        return "float"
    if _parses(lambda x: datetime.fromisoformat(x.replace("Z", "+00:00")), s):
        return "datetime"
    return "string"


def _merge(kinds: set[str]) -> str:
    if not kinds:
        return "empty"
    if len(kinds) == 1:
        return next(iter(kinds))
    if kinds <= {"int", "float"}:
        return "float"
    return "string"


def _rows(path: Path) -> Iterable[dict[str, str]]:
    if path.suffix == ".csv":
        with path.open(newline="", encoding="utf-8", errors="replace") as fh:
            yield from csv.DictReader(fh)
    else:
        with path.open(encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.strip():
                    obj = json.loads(line)
                    yield {k: "" if v is None else str(v) for k, v in obj.items()}


def profile_file(path: Path) -> DatasetProfile:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    cols: dict[str, set[str]] = {}
    nulls: dict[str, int] = {}
    times: dict[str, list[str]] = {}
    n = 0
    truncated = False
    notes: list[str] = []
    try:
        for row in _rows(path):
            if n >= MAX_ROWS:
                truncated = True
                break
            n += 1
            for k, v in row.items():
                if k is None:
                    continue
                cols.setdefault(k, set())
                nulls.setdefault(k, 0)
                if v is None or str(v).strip() == "":
                    nulls[k] += 1
                    continue
                kind = _kind(str(v))
                cols[k].add(kind)
                if kind == "datetime":
                    times.setdefault(k, []).append(str(v).strip())
    except (json.JSONDecodeError, csv.Error) as exc:
        notes.append(f"parse stopped at row {n}: {type(exc).__name__}")
    columns = tuple(ColumnProfile(k, _merge(cols[k]), nulls[k] / n if n else 0.0) for k in cols)
    tcol = next((c.name for c in columns if c.dtype == "datetime"), None)
    tmin = min(times[tcol]) if tcol else None
    tmax = max(times[tcol]) if tcol else None
    if truncated:
        notes.append(f"profiled first {MAX_ROWS} rows only")
    return DatasetProfile(str(path), digest, n, truncated, columns, tcol, tmin, tmax, False, tuple(notes))


def discover(root: Path, *, subdir: str = ".") -> list[DatasetProfile]:
    base = Path(root).resolve()
    target = (base / subdir).resolve()
    if base != target and base not in target.parents:
        raise ValueError("discovery path escapes the root")
    out = []
    for p in sorted(target.rglob("*")):
        if p.is_file() and not p.is_symlink() and p.suffix.lower() in SUFFIXES:
            prof = profile_file(p)
            out.append(DatasetProfile(**{**prof.__dict__, "path": str(p.relative_to(base))}))
    return out
