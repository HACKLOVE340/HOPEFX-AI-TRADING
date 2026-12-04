# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Periodic vault jobs: the backup sweep and a third-location export plan.

``Placement.backup_pending()`` existed but nothing called it. This module adds:

* ``PeriodicRunner`` -- runs a job at most once per interval on an injected
  clock, with its state in a small JSON file written atomically. A run that
  started and never finished (crash, kill) is due again at once, so a run is
  resumed rather than skipped; the jobs themselves are idempotent, so a repeat
  does no harm. A corrupt or foreign state file is refused, never reset.
* ``schedule_backups`` -- the backup sweep through a runner.
* ``plan_third_location_export`` / ``execute_third_location_export`` -- a copy of
  IRREPLACEABLE objects to a THIRD location outside both backends (cold storage,
  an offline drive), which two backends under one owner cannot replace.

  Only objects whose boundary class is in ``EXPORTABLE_CLASSES`` are planned;
  restricted and unclassified objects are listed as refused with a reason and
  are refused again at execution, so a hand-built plan cannot carry one. The
  store is INJECTED (``ColdStore``): this module ships only ``MemoryColdStore``
  for tests and makes no upload. Execution needs a valid per-run
  ``BoundaryApproval`` (approver != proposer, unexpired, bounded); writes stop at
  its ``max_uses`` / ``byte_budget`` (counted PER CALL: a second call with the
  same approval starts a fresh count, so the caller must not reuse one); each
  write is read back and its sha256 checked. Objects already present and verifying are skipped, so a run resumes.

Nothing schedules itself: a caller (an admin job, cron) calls ``run_if_due``.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar, Protocol

from ai.data_platform.placement import (
    EXPORTABLE_CLASSES,
    IRREPLACEABLE,
    RESTRICTED_CLASSES,
    BoundaryApproval,
    Placement,
)

_STATE_VERSION = 1


class ExportRefused(PermissionError):
    """The export run as a whole may not start."""


# ---------------------------------------------------------------- the runner


class PeriodicRunner:
    """Run a job at most once per ``interval_s``; state survives restarts."""

    def __init__(self, job: str, *, interval_s: float, state_path: str | Path, now: Callable[[], float] = time.time):
        if not job or not job.replace("_", "").isalnum():
            raise ValueError("job must be a plain name")
        if not interval_s or interval_s <= 0:
            raise ValueError("interval_s must be positive")
        self.job, self.interval_s, self._path, self._now = job, float(interval_s), Path(state_path), now
        self._state = self._load()

    def _load(self) -> dict[str, Any]:
        if not self._path.exists():
            return {"version": _STATE_VERSION, "job": self.job, "last_started": None, "last_finished": None}
        try:
            st = json.loads(self._path.read_text())
        except json.JSONDecodeError as exc:
            raise ValueError(f"state file {self._path} is corrupt; refusing to reset it") from exc
        if not isinstance(st, dict) or st.get("version") != _STATE_VERSION or st.get("job") != self.job:
            raise ValueError(f"state file {self._path} does not belong to job {self.job!r}")
        return st

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self._path.parent, prefix=".state-", suffix=".json")
        try:
            with os.fdopen(fd, "w") as fh:
                json.dump(self._state, fh, sort_keys=True, default=str)
            os.replace(tmp, self._path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def due(self) -> bool:
        started, finished = self._state.get("last_started"), self._state.get("last_finished")
        if started is None:
            return True
        if finished is None or finished < started:  # an unfinished run resumes now
            return True
        return float(self._now()) - float(finished) >= self.interval_s

    def run_if_due(self, fn: Callable[[], Any]) -> Any | None:
        """Run ``fn`` if due and return its result; ``None`` when not due. Errors propagate after recording."""
        if not self.due():
            return None
        self._state.update(last_started=float(self._now()), last_finished=None, last_error=None)
        self._save()
        try:
            result = fn()
        except Exception as exc:
            self._state["last_error"] = f"{type(exc).__name__}: {exc}"
            self._save()
            raise
        self._state.update(last_finished=float(self._now()), last_result=result)
        self._save()
        return result


def schedule_backups(
    runner: PeriodicRunner, placement: Placement, *, actor: str, approval: BoundaryApproval | None = None
) -> Mapping[str, str] | None:
    """The backup sweep, at most once per interval. ``{}`` means nothing was pending."""
    return runner.run_if_due(lambda: placement.backup_pending(actor=actor, approval=approval))


# ---------------------------------------------------------------- third location


class ColdStore(Protocol):
    """A third location outside both backends, keyed by sha256."""

    def exists(self, sha: str) -> bool: ...
    def put(self, sha: str, data: bytes) -> None: ...
    def get(self, sha: str) -> bytes: ...


class MemoryColdStore:
    """In-memory ``ColdStore`` for tests and dry runs; records every write."""

    def __init__(self) -> None:
        self._data: dict[str, bytes] = {}
        self.writes: list[str] = []

    def exists(self, sha: str) -> bool:
        return sha in self._data

    def put(self, sha: str, data: bytes) -> None:
        self._data[sha] = bytes(data)
        self.writes.append(sha)

    def get(self, sha: str) -> bytes:
        return self._data[sha]


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class _Item:
    sha256: str
    size: int
    boundary_class: str


@dataclass(frozen=True)
class ExportPlan:
    """What a run would copy, what is already there, and what is refused (with why)."""

    Item: ClassVar[type[_Item]] = _Item
    to_export: tuple[_Item, ...]
    already_present: tuple[tuple[str, int], ...]
    refused: tuple[tuple[str, str], ...]

    @property
    def total_bytes(self) -> int:
        return sum(i.size for i in self.to_export)


def _refusal(bclass: str) -> str | None:
    if bclass in RESTRICTED_CLASSES:
        return f"restricted class {bclass!r}: never leaves"
    if not bclass:
        return "unclassified: may stay local, may never leave"
    if bclass not in EXPORTABLE_CLASSES:
        return f"class {bclass!r} is not exportable"
    return None


def _present(store: ColdStore, sha: str) -> bool:
    try:
        return store.exists(sha) and _sha(store.get(sha)) == sha
    except Exception:
        return False


def plan_third_location_export(placement: Placement, store: ColdStore) -> ExportPlan:
    """Plan a copy of every irreplaceable, exportable object not yet verified at ``store``. Writes nothing."""
    todo, have, refused = [], [], []
    for loc in placement.locations():
        if loc.criticality != IRREPLACEABLE:
            continue
        if why := _refusal(loc.boundary_class):
            refused.append((loc.sha256, why))
        elif _present(store, loc.sha256):
            have.append((loc.sha256, loc.size))
        else:
            todo.append(_Item(loc.sha256, loc.size, loc.boundary_class))
    return ExportPlan(tuple(todo), tuple(have), tuple(refused))


def execute_third_location_export(
    plan: ExportPlan,
    placement: Placement,
    store: ColdStore,
    *,
    approval: BoundaryApproval | None,
    now: Callable[[], float] = time.time,
) -> dict[str, str]:
    """Copy the plan's objects. Returns ``{sha: exported | skipped: ... | refused: ... | failed: ...}``."""
    if approval is None:
        raise ExportRefused("a third-location export needs a per-run approval")
    if bad := approval.problems(float(now())):
        raise ExportRefused("invalid approval: " + "; ".join(bad))
    out: dict[str, str] = {}
    uses = spent = 0
    for item in plan.to_export:
        loc = placement.location(item.sha256)
        if loc is None:
            out[item.sha256] = "failed: not registered"
            continue
        if why := _refusal(loc.boundary_class):  # the registry decides, not the plan
            out[item.sha256] = f"refused: {why}"
            continue
        if _present(store, item.sha256):
            continue
        if approval.problems(float(now())):
            out[item.sha256] = "skipped: approval expired"
            continue
        if approval.max_uses is not None and uses + 1 > approval.max_uses:
            out[item.sha256] = "skipped: max_uses"
            continue
        if approval.byte_budget is not None and spent + loc.size > approval.byte_budget:
            out[item.sha256] = "skipped: byte_budget"
            continue
        try:
            data = placement.get(item.sha256)  # sha-verified read from the primary
            store.put(item.sha256, data)
            uses, spent = uses + 1, spent + len(data)
            out[item.sha256] = (
                "exported" if _sha(store.get(item.sha256)) == item.sha256 else "failed: read-back mismatch"
            )
        except Exception as exc:  # reported per object, never silently dropped
            out[item.sha256] = f"failed: {type(exc).__name__}: {exc}"
    return out


__all__ = [
    "ColdStore",
    "ExportPlan",
    "ExportRefused",
    "MemoryColdStore",
    "PeriodicRunner",
    "execute_third_location_export",
    "plan_third_location_export",
    "schedule_backups",
]
