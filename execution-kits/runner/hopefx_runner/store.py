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
