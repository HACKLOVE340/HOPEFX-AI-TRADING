# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Procedural memory: versioned how-to procedures, recalled and replayed only as governed plans.

A procedure is an ordered list of tool steps (with ``{var}`` placeholders) plus
a description used for recall. Stored in a stdlib SQLite file (or ``:memory:``):

* **Append-only versions.** Saving a name again creates version n+1; old
  versions are never overwritten or deleted.
* **Verified before use.** A version is recallable only after someone other
  than its author marks it verified.
* **Replay = a plan, not an action.** ``to_plan`` turns a procedure into an
  ``ai.automation.Recording`` -> ``ActionPlan`` of kind ``rpa``; executing it
  still needs the governed runner's approval, allowlist and ToolBus.
* **Outcomes are recorded, not inferred.** ``record_outcome`` stores the result
  of a run report the caller passes; success counts come only from those.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from ai.automation.plan import ActionPlan, ActionStep, RunReport
from ai.automation.rpa import Recording
from ai.fewshot.text import bow, cosine

_SCHEMA = """
CREATE TABLE IF NOT EXISTS procedure (
  name TEXT NOT NULL, version INTEGER NOT NULL, tenant TEXT NOT NULL,
  description TEXT NOT NULL, steps TEXT NOT NULL, variables TEXT NOT NULL,
  domains TEXT NOT NULL, author TEXT NOT NULL, created_at TEXT NOT NULL,
  verified_by TEXT, PRIMARY KEY (tenant, name, version));
CREATE TABLE IF NOT EXISTS procedure_outcome (
  tenant TEXT NOT NULL, name TEXT NOT NULL, version INTEGER NOT NULL,
  plan_id TEXT NOT NULL, completed INTEGER NOT NULL, at TEXT NOT NULL);
"""


@dataclass(frozen=True)
class Procedure:
    tenant: str
    name: str
    version: int
    description: str
    steps: tuple[ActionStep, ...]
    variables: frozenset[str]
    allowed_domains: frozenset[str]
    author: str
    verified_by: str | None


class ProceduralMemory:
    def __init__(self, path: str = ":memory:") -> None:
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.executescript(_SCHEMA)
        self._lock = threading.Lock()

    def save(
        self,
        *,
        tenant: str,
        name: str,
        description: str,
        steps: Sequence[ActionStep],
        author: str,
        variables: Sequence[str] = (),
        allowed_domains: Sequence[str] = (),
    ) -> int:
        # Validate the shape through the recording contract before storing.
        Recording(name, author, tuple(steps), frozenset(variables), frozenset(allowed_domains))
        with self._lock, self._db:
            row = self._db.execute(
                "SELECT COALESCE(MAX(version), 0) FROM procedure WHERE tenant=? AND name=?", (tenant, name)
            ).fetchone()
            version = int(row[0]) + 1
            self._db.execute(
                "INSERT INTO procedure VALUES (?,?,?,?,?,?,?,?,?,NULL)",
                (
                    name,
                    version,
                    tenant,
                    description,
                    json.dumps([[s.tool, dict(s.params)] for s in steps]),
                    json.dumps(sorted(variables)),
                    json.dumps(sorted(allowed_domains)),
                    author,
                    datetime.now(UTC).isoformat(),
                ),
            )
        return version

    def verify(self, *, tenant: str, name: str, version: int, verifier: str) -> None:
        proc = self.get(tenant=tenant, name=name, version=version)
        if not verifier.strip() or verifier == proc.author:
            raise PermissionError("a procedure must be verified by someone other than its author")
        with self._lock, self._db:
            self._db.execute(
                "UPDATE procedure SET verified_by=? WHERE tenant=? AND name=? AND version=?",
                (verifier, tenant, name, version),
            )

    def get(self, *, tenant: str, name: str, version: int | None = None) -> Procedure:
        sql = "SELECT * FROM procedure WHERE tenant=? AND name=?"
        args: list[Any] = [tenant, name]
        if version is not None:
            sql += " AND version=?"
            args.append(version)
        row = self._db.execute(sql + " ORDER BY version DESC LIMIT 1", args).fetchone()
        if row is None:
            raise KeyError(f"no procedure {name!r} for tenant {tenant!r}")
        return self._row(row)

    @staticmethod
    def _row(row: Sequence[Any]) -> Procedure:
        name, version, tenant, desc, steps, variables, domains, author, _created, verified = row
        return Procedure(
            tenant=tenant,
            name=name,
            version=int(version),
            description=desc,
            steps=tuple(ActionStep(t, p) for t, p in json.loads(steps)),
            variables=frozenset(json.loads(variables)),
            allowed_domains=frozenset(json.loads(domains)),
            author=author,
            verified_by=verified,
        )

    def versions(self, *, tenant: str, name: str) -> list[int]:
        rows = self._db.execute(
            "SELECT version FROM procedure WHERE tenant=? AND name=? ORDER BY version", (tenant, name)
        ).fetchall()
        return [int(r[0]) for r in rows]

    def recall(self, task: str, *, tenant: str, k: int = 3) -> list[tuple[Procedure, float]]:
        """Latest VERIFIED version of each procedure, ranked by similarity to ``task``."""
        rows = self._db.execute(
            "SELECT * FROM procedure p WHERE tenant=? AND verified_by IS NOT NULL AND version = "
            "(SELECT MAX(version) FROM procedure q WHERE q.tenant=p.tenant AND q.name=p.name "
            "AND q.verified_by IS NOT NULL)",
            (tenant,),
        ).fetchall()
        q = bow(task)
        scored = [(p, cosine(q, bow(f"{p.name} {p.description}"))) for p in map(self._row, rows)]
        scored = [s for s in scored if s[1] > 0]
        scored.sort(key=lambda s: (-s[1], s[0].name))
        return scored[:k]

    def to_plan(self, proc: Procedure, *, plan_id: str, values: Mapping[str, str], proposer: str) -> ActionPlan:
        if proc.verified_by is None:
            raise PermissionError("unverified procedures cannot be replayed")
        rec = Recording(proc.name, proc.author, proc.steps, proc.variables, proc.allowed_domains)
        return rec.instantiate(plan_id, values, proposer=proposer)

    def record_outcome(self, proc: Procedure, report: RunReport) -> None:
        if report.dry_run:
            raise ValueError("a dry run is not an outcome")
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO procedure_outcome VALUES (?,?,?,?,?,?)",
                (
                    proc.tenant,
                    proc.name,
                    proc.version,
                    report.plan_id,
                    int(report.completed),
                    datetime.now(UTC).isoformat(),
                ),
            )

    def outcomes(self, *, tenant: str, name: str) -> tuple[int, int]:
        """(runs, completed) from recorded run reports only."""
        row = self._db.execute(
            "SELECT COUNT(*), COALESCE(SUM(completed),0) FROM procedure_outcome WHERE tenant=? AND name=?",
            (tenant, name),
        ).fetchone()
        return int(row[0]), int(row[1])
