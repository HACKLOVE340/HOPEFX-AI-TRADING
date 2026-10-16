# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The runner's job store: one directory per job, and nothing in memory that matters.

A job is a directory. Its record is ``job.json``, its working area is ``work/``,
and its artifacts are ``artifacts/``. That choice buys three properties the console
actually needs:

* **A job outlives the process that ran it.** The runner can be restarted, and a
  console that asked "what did job X produce" three hours ago still gets an answer.
  An in-memory dict would make the job console a view of the runner's uptime.
* **Every artifact is a file with a measured digest**, written by the runner and
  never by the handler — the handler returns content, the runner decides the name,
  the location and the hash. A handler that could write the artifact store directly
  could also write something the runner would then report as measured.
* **The record is readable without the runner.** ``cat job.json`` is the debugging
  tool, which matters most in the situation where the runner is what is broken.

Writes are atomic (write to a temporary sibling, then ``os.replace``) so a console
polling a running job never reads a half-written record.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any

from .contracts import (
    MAX_ARTIFACT_BYTES,
    MAX_ARTIFACT_NAME,
    MAX_ARTIFACTS_PER_JOB,
    REFUSAL_ARTIFACT_ABSENT,
    REFUSAL_ARTIFACT_CHANGED,
    REFUSAL_JOB_NOT_FOUND,
    TERMINAL_STATES,
    JobRecord,
    RequestRefused,
)
from .contracts import (
    REFUSAL_REQUEST_MALFORMED as REFUSAL_BAD_ARTIFACT,
)

#: Job ids the runner will accept as a path component. The control plane sends a
#: uuid4; anything else is refused rather than sanitised, because a sanitised id is
#: a different id and the console would then poll for one that never existed.
_JOB_ID_RE = re.compile(r"^[0-9a-fA-F-]{8,64}$")

_ARTIFACT_NAME_RE = re.compile(rf"^[A-Za-z0-9._-]{{1,{MAX_ARTIFACT_NAME}}}$")

#: How many job directories one listing will read, and how many rows it returns.
#: A store larger than the scan bound reports ``scan_truncated`` rather than
#: returning the first N directories it happened to see and calling that the list.
MAX_SCANNED_JOBS = 1000
#: Hard ceiling on ``?limit=``. A console asking for more than this is asking for
#: a page it cannot render, and an unbounded response is a denial of service with
#: an authenticated signature.
MAX_LISTED_JOBS = 200
#: What a listing returns when the caller does not say.
DEFAULT_LISTED_JOBS = 50


def _summary_of(record: dict[str, Any]) -> dict[str, Any]:
    """The listing row for one record. Fields absent from the record stay absent.

    ``None`` is written, not omitted, for every identity field: a console can then
    tell "this runner did not report a kit" from "this runner is older than the
    field", and neither renders as a blank that looks like a healthy value.
    """

    artifacts = record.get("artifacts")
    progress = record.get("progress")
    warnings = record.get("warnings")
    return {
        "job_id": record.get("job_id"),
        "job_type": record.get("job_type"),
        "state": record.get("state"),
        "terminal": record.get("terminal", record.get("state") in TERMINAL_STATES),
        "created_at": record.get("created_at"),
        "started_at": record.get("started_at"),
        "finished_at": record.get("finished_at"),
        "kit": record.get("kit"),
        "kit_version": record.get("kit_version"),
        "handler_digest": record.get("handler_digest"),
        "dataset_ref": record.get("dataset_ref"),
        "dataset_sha256": record.get("dataset_sha256"),
        "requested_by": record.get("requested_by"),
        "approval_ref": record.get("approval_ref"),
        "summary": record.get("summary"),
        "error": record.get("error"),
        "artifact_count": len(artifacts) if isinstance(artifacts, list) else 0,
        "progress_count": len(progress) if isinstance(progress, list) else 0,
        "warning_count": len(warnings) if isinstance(warnings, list) else 0,
        "unavailable_count": len(record.get("unavailable") or []),
        "cancellation_requested": bool(record.get("cancellation_requested")),
    }


def _state_counts(summaries: list[dict[str, Any]]) -> dict[str, int]:
    """How many of the returned rows sit in each state — the listing's own tally."""
    counts: dict[str, int] = {}
    for row in summaries:
        state = str(row.get("state") or "unknown")
        counts[state] = counts.get(state, 0) + 1
    return dict(sorted(counts.items()))


class JobStore:
    def __init__(self, state_dir: Path) -> None:
        self.state_dir = Path(state_dir)
        self.jobs_dir = self.state_dir / "jobs"
        self.jobs_dir.mkdir(parents=True, exist_ok=True)

    # ── paths ─────────────────────────────────────────────────────────────────

    def job_dir(self, job_id: str) -> Path:
        if not _JOB_ID_RE.match(job_id or ""):
            raise RequestRefused(REFUSAL_BAD_ARTIFACT, f"{job_id!r} is not a job id this runner accepts")
        return self.jobs_dir / job_id

    def record_path(self, job_id: str) -> Path:
        return self.job_dir(job_id) / "job.json"

    def work_dir(self, job_id: str) -> Path:
        return self.job_dir(job_id) / "work"

    def artifact_dir(self, job_id: str) -> Path:
        return self.job_dir(job_id) / "artifacts"

    # ── lifecycle ─────────────────────────────────────────────────────────────

    def create(self, record: JobRecord) -> None:
        directory = self.job_dir(record.job_id)
        directory.mkdir(parents=True, exist_ok=True)
        self.work_dir(record.job_id).mkdir(exist_ok=True)
        self.artifact_dir(record.job_id).mkdir(exist_ok=True)
        self.save(record)

    def save(self, record: JobRecord) -> None:
        """Atomically replace the record. A reader sees the old one or the new one."""
        path = self.record_path(record.job_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(record.to_dict(), indent=2, default=str), encoding="utf-8")
        os.replace(temporary, path)

    def load(self, job_id: str) -> dict[str, Any] | None:
        path = self.record_path(job_id)
        if not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            # A record that cannot be parsed is reported as present-but-broken
            # rather than as absent: "no such job" would send an operator looking
            # for the wrong problem.
            return {"job_id": job_id, "state": "unreadable", "error": f"{path.name} is not valid JSON"}

    def exists(self, job_id: str) -> bool:
        try:
            return self.record_path(job_id).is_file()
        except RequestRefused:
            return False

    def read_artifact(self, job_id: str, name: str) -> tuple[bytes, dict[str, Any]]:
        """The artifact's bytes, re-measured before they are handed over.

        Refuse-first, in this order: a job id and an artifact name that this store
        would never have written, a job with no such artifact, a file that is
        missing, and — the one that matters — **bytes whose digest is no longer the
        digest the record carries**.

        That last check is what makes serving an artifact different from exposing a
        file. A record says "this job produced these bytes"; if the bytes on disk
        have changed since, the record is describing something that no longer
        exists, and returning them under the recorded digest would present
        tampered evidence as verified evidence. The console's verify step then
        compares the digest it computes against this value, so both halves of the
        claim are checked: the bytes against the record, and the record against
        what the console hashes.
        """

        record = self.load(job_id)
        if record is None:
            raise RequestRefused(REFUSAL_JOB_NOT_FOUND, f"no job {job_id!r} in this store")
        if not _ARTIFACT_NAME_RE.match(name or ""):
            raise RequestRefused(REFUSAL_BAD_ARTIFACT, f"{name!r} is not an artifact name this store writes")
        if not record.get("job_id"):
            raise RequestRefused(REFUSAL_JOB_NOT_FOUND, f"no job {job_id!r} in this store")

        entry = next((a for a in (record.get("artifacts") or []) if a.get("name") == name), None)
        if entry is None:
            raise RequestRefused(REFUSAL_ARTIFACT_ABSENT, f"job {job_id} declares no artifact {name!r}")

        directory = self.artifact_dir(job_id)
        path = directory / name
        # The name pattern already forbids a separator, and this is the same
        # guarantee stated where the path is built rather than where it is
        # validated: a future edit to the pattern cannot turn this into a read
        # outside the job's own artifact directory.
        if path.parent.resolve() != directory.resolve() or not path.is_file():
            raise RequestRefused(REFUSAL_ARTIFACT_ABSENT, f"artifact {name!r} of job {job_id} is not on disk")

        content = path.read_bytes()
        measured = hashlib.sha256(content).hexdigest()
        recorded = str(entry.get("sha256") or "")
        if measured != recorded:
            raise RequestRefused(
                REFUSAL_ARTIFACT_CHANGED,
                f"artifact {name!r} of job {job_id} no longer hashes to the digest its record carries "
                f"(recorded {recorded[:16]}…, measured {measured[:16]}…)",
            )
        return content, entry

    def list_records(self, *, limit: int = DEFAULT_LISTED_JOBS) -> dict[str, Any]:
        """Newest-first **summaries** of the jobs in this store.

        Every job in this store is one the runner verified and ran or refused; the
        runner is the only component that can answer "what has actually executed
        here", so the console's history reads from this method rather than from the
        browser that happened to submit the job. Before it existed, a job submitted
        from one browser was invisible in another and vanished on reload.

        Four decisions, each one visible in the shape of the return value:

        * **Summaries, not records.** A full record carries the whole progress
          ledger, every artifact and the metrics block; fifty of them is a
          megabyte for a list nobody expands more than one row of. The detail
          route stays the authority for one job, and the listing says enough to
          choose which row to open.
        * **Newest first, ordered by the record's own ``created_at``** — not by
          directory name, because a job id is a uuid and sorts by nothing, and not
          by mtime, because a write to ``work/`` would move a job that did not
          happen again. Ties break on the id so the order is total and two calls
          agree.
        * **An unreadable record is listed, not dropped.** ``load`` already
          answers present-but-broken rather than absent, and the summary carries
          that state through. A silently missing row is the failure mode where an
          operator concludes a job never ran.
        * **The scan is bounded and says so.** ``limit`` caps what is returned
          (``MAX_LISTED_JOBS`` hard), and a store with more directories than
          ``MAX_SCANNED_JOBS`` reports ``scan_truncated`` instead of presenting a
          partial answer as the whole of it.
        """

        wanted = max(1, min(int(limit), MAX_LISTED_JOBS))
        summaries: list[dict[str, Any]] = []
        scanned = 0
        truncated = False
        for entry in sorted(self.jobs_dir.iterdir(), key=lambda item: item.name):
            if not entry.is_dir():
                continue
            if scanned >= MAX_SCANNED_JOBS:
                truncated = True
                break
            scanned += 1
            record = self.load(entry.name)
            if record is None:
                continue
            summaries.append(_summary_of(record))
        summaries.sort(key=lambda row: (int(row.get("created_at") or 0), str(row.get("job_id") or "")), reverse=True)
        return {
            "jobs": summaries[:wanted],
            "returned": min(len(summaries), wanted),
            "available": len(summaries),
            "scanned": scanned,
            "scan_truncated": truncated,
            "limit": wanted,
            "state_counts": _state_counts(summaries),
        }

    def append_progress(self, record: JobRecord, event: dict[str, Any], *, now: float | None = None) -> None:
        """Append one event, timestamped, and persist.

        Persisted on every event rather than at the end. The interesting job is the
        one that never finished, and its progress is exactly the evidence that
        explains why — an implementation that flushes at completion has thrown that
        away in every case that matters.
        """
        stamped = {"at": round(now if now is not None else time.time(), 3), **event}
        record.progress.append(stamped)
        self.save(record)

    # ── artifacts ─────────────────────────────────────────────────────────────

    def write_artifact(self, job_id: str, name: str, content: str | bytes) -> tuple[Path, int, str]:
        """Write one artifact into the job's artifact directory, safely named.

        The name is validated against a closed character set rather than sanitised.
        Sanitising maps two different requested names onto one file, so a handler
        asking for ``../../x`` and a handler asking for ``x`` would both "succeed",
        and the artifact the console reports would not be the one that was produced.
        Refusing gives the handler a bug report instead of a silent aliasing.
        """
        if not _ARTIFACT_NAME_RE.match(name or ""):
            raise RequestRefused(
                REFUSAL_BAD_ARTIFACT,
                f"artifact name {name!r} is not acceptable: it must be 1-{MAX_ARTIFACT_NAME} characters of "
                "A-Z a-z 0-9 . _ - and may not contain a path separator",
            )
        import hashlib

        payload = content.encode("utf-8") if isinstance(content, str) else content
        if len(payload) > MAX_ARTIFACT_BYTES:
            raise RequestRefused(
                REFUSAL_BAD_ARTIFACT,
                f"artifact {name!r} is {len(payload)} bytes, over the {MAX_ARTIFACT_BYTES}-byte ceiling",
            )
        directory = self.artifact_dir(job_id)
        directory.mkdir(parents=True, exist_ok=True)
        existing = sorted(p.name for p in directory.iterdir())
        if name not in existing and len(existing) >= MAX_ARTIFACTS_PER_JOB:
            raise RequestRefused(
                REFUSAL_BAD_ARTIFACT,
                f"this job already holds {len(existing)} artifacts, the maximum of {MAX_ARTIFACTS_PER_JOB}",
            )
        path = directory / name
        # Resolve and re-check: the name is already constrained, and this is the
        # belt-and-braces check that the resolved path really is inside the job.
        resolved = path.resolve()
        if directory.resolve() not in resolved.parents:
            raise RequestRefused(
                REFUSAL_BAD_ARTIFACT, f"artifact {name!r} resolves outside the job's artifact directory"
            )
        path.write_bytes(payload)
        return path, len(payload), hashlib.sha256(payload).hexdigest()

    def clear_work_dir(self, job_id: str) -> None:
        """Remove a previous attempt's working files, keeping artifacts.

        Called only when a job is about to run for the first time. ``ignore_errors``
        is deliberate: a working file the child still holds open must not be able to
        fail the job that owns it.
        """
        work = self.work_dir(job_id)
        if work.is_dir():
            shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True, exist_ok=True)

    def metrics(self) -> dict[str, Any]:
        """Cheap counts for the catalog/health surface. Not a scan of the records."""
        counts: dict[str, int] = {}
        total = 0
        for entry in self.jobs_dir.iterdir():
            if not entry.is_dir():
                continue
            total += 1
            record = self.load(entry.name) or {}
            state = str(record.get("state") or "unknown")
            counts[state] = counts.get(state, 0) + 1
        return {"jobs_total": total, "by_state": dict(sorted(counts.items()))}
