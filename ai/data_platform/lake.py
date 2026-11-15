# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A local data lake with a versioned table format (crosswalk 3.15.06).

Directory-backed, root-confined, no object store and no Parquet (pyarrow is not
installed). Two zones:

* **raw** -- immutable, content-addressed blobs (``raw/<sha256>``); writing the
  same bytes twice stores one blob.
* **tables** -- JSONL data files partitioned by a column (``col=value/``) plus
  an append-only transaction log of snapshots (``_log/00000001.json``, ...).
  Each commit records the files added, the schema and the parent version, so a
  reader can **time-travel** with ``read(table, version=n)``.

Schema enforcement: a row with an unknown column or a wrong type is refused.
Schema evolution: ``evolve`` may only ADD a nullable column; dropping or
retyping is refused. Commits use exclusive file creation, so two writers cannot
both claim the same version.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_TYPES: dict[str, tuple[type, ...]] = {"str": (str,), "int": (int,), "float": (float, int), "bool": (bool,)}
_NAME = re.compile(r"^[a-z][a-z0-9_]{0,40}$")


class SchemaError(ValueError):
    pass


class CommitConflict(RuntimeError):
    pass


class DataLake:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        (self.root / "raw").mkdir(parents=True, exist_ok=True)
        (self.root / "tables").mkdir(parents=True, exist_ok=True)

    def _inside(self, p: Path) -> Path:
        p = p.resolve()
        if p != self.root and self.root not in p.parents:
            raise PermissionError("path escapes the lake root")
        return p

    # -- raw zone --------------------------------------------------------------
    def put_raw(self, data: bytes) -> str:
        digest = hashlib.sha256(data).hexdigest()
        target = self._inside(self.root / "raw" / digest)
        if not target.exists():
            tmp = target.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(target)
        return digest

    def get_raw(self, digest: str) -> bytes:
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("not a sha256 digest")
        data = self._inside(self.root / "raw" / digest).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("raw blob is corrupt")
        return data

    # -- tables ----------------------------------------------------------------
    def _tdir(self, table: str) -> Path:
        if not _NAME.match(table):
            raise ValueError("invalid table name")
        return self._inside(self.root / "tables" / table)

    def _log(self, table: str) -> list[dict[str, Any]]:
        d = self._tdir(table) / "_log"
        if not d.exists():
            return []
        return [json.loads(p.read_text()) for p in sorted(d.glob("*.json"))]

    def _commit(self, table: str, entry: dict[str, Any]) -> int:
        log = self._log(table)
        version = len(log) + 1
        entry = {**entry, "version": version, "parent": version - 1, "at": datetime.now(UTC).isoformat()}
        d = self._tdir(table) / "_log"
        d.mkdir(parents=True, exist_ok=True)
        try:
            with open(d / f"{version:08d}.json", "x", encoding="utf-8") as fh:
                json.dump(entry, fh, sort_keys=True)
        except FileExistsError as exc:
            raise CommitConflict(f"{table} v{version} already committed") from exc
        return version

    def create_table(self, table: str, schema: Mapping[str, str], *, partition_by: str | None = None) -> int:
        if self._log(table):
            raise ValueError(f"table {table} exists")
        for col, typ in schema.items():
            if not _NAME.match(col) or typ not in _TYPES:
                raise SchemaError(f"bad column {col}:{typ}")
        if partition_by is not None and partition_by not in schema:
            raise SchemaError("partition column must be in the schema")
        return self._commit(table, {"op": "create", "schema": dict(schema), "partition_by": partition_by, "add": []})

    def schema(self, table: str, version: int | None = None) -> tuple[dict[str, str], str | None]:
        log = self._entries(table, version)
        schema: dict[str, str] = {}
        part = None
        for e in log:
            if "schema" in e:
                schema = dict(e["schema"])
            if e["op"] == "create":
                part = e["partition_by"]
        return schema, part

    def _entries(self, table: str, version: int | None) -> list[dict[str, Any]]:
        log = self._log(table)
        if not log:
            raise KeyError(f"no table {table}")
        if version is not None:
            if not 1 <= version <= len(log):
                raise KeyError(f"{table} has no version {version}")
            log = log[:version]
        return log

    def _check(self, row: Mapping[str, Any], schema: Mapping[str, str]) -> None:
        if extra := set(row) - set(schema):
            raise SchemaError(f"unknown columns {sorted(extra)}")
        for col, typ in schema.items():
            v = row.get(col)
            if v is None:
                continue
            if isinstance(v, bool) and typ != "bool" or not isinstance(v, _TYPES[typ]):
                raise SchemaError(f"{col} must be {typ}")

    def append(self, table: str, rows: Sequence[Mapping[str, Any]]) -> int:
        schema, part = self.schema(table)
        for r in rows:
            self._check(r, schema)
        groups: dict[str, list[Mapping[str, Any]]] = {}
        for r in rows:
            groups.setdefault(f"{part}={r.get(part)}" if part else "", []).append(r)
        added = []
        for sub, grp in sorted(groups.items()):
            d = self._inside(self._tdir(table) / sub) if sub else self._tdir(table)
            d.mkdir(parents=True, exist_ok=True)
            name = d / f"part-{uuid.uuid4().hex}.jsonl"
            name.write_text("".join(json.dumps(dict(r), sort_keys=True) + "\n" for r in grp), encoding="utf-8")
            added.append(str(name.relative_to(self._tdir(table))))
        return self._commit(table, {"op": "append", "add": added, "rows": len(rows)})

    def evolve(self, table: str, add_columns: Mapping[str, str]) -> int:
        schema, _ = self.schema(table)
        for col, typ in add_columns.items():
            if col in schema:
                raise SchemaError(f"{col} exists; drop/retype is not supported")
            if not _NAME.match(col) or typ not in _TYPES:
                raise SchemaError(f"bad column {col}:{typ}")
        return self._commit(table, {"op": "evolve", "schema": {**schema, **add_columns}, "add": []})

    def read(self, table: str, *, version: int | None = None, where: Mapping[str, Any] | None = None) -> Iterator[dict]:
        entries = self._entries(table, version)
        schema, part = self.schema(table, version)
        files = [f for e in entries for f in e["add"]]
        for rel in files:
            if where and part is not None and part in where and not rel.startswith(f"{part}={where[part]}/"):
                continue  # partition pruning
            for line in (self._tdir(table) / rel).read_text(encoding="utf-8").splitlines():
                row = dict.fromkeys(schema) | json.loads(line)
                if where and any(row.get(k) != v for k, v in where.items()):
                    continue
                yield row

    def history(self, table: str) -> list[dict[str, Any]]:
        return [{k: e[k] for k in ("version", "op", "parent", "at")} for e in self._log(table)]
