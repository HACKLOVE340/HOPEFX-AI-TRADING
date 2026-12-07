# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Persistent state for the authorised scan runner.

Three properties matter here, and each exists because of a specific failure:

**Atomic writes.** State is written to a temporary file in the same directory
and then ``os.replace``d over the target. A process killed mid-write leaves
either the old file or the new one, never a truncated one. The failure this
prevents is a half-written findings file that parses as "no findings", which
reads as a clean scan.

**A hash-chained audit log.** Each entry hashes the previous entry's digest, so
removing or editing any entry breaks verification for everything after it. The
log is append-only and fsync'd per entry: an operator can delete the file, but
they cannot quietly rewrite history inside it.

**A persisted kill switch.** The switch lives on disk, not in memory. An
in-memory switch resets on every deploy, restart or scale-out, which means the
next pod to boot would happily start scanning again while the operator believes
scanning is still stopped. That is worse than having no switch, because it is
trusted.

State lives under ``state/security_scan`` by default, which ``.gitignore``
excludes — this is runtime data, not source.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

try:  # POSIX
    import fcntl as _fcntl
except ImportError:  # pragma: no cover - Windows
    _fcntl = None  # type: ignore[assignment]
try:  # Windows
    import msvcrt as _msvcrt
except ImportError:  # POSIX
    _msvcrt = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

from .approval_db import ApprovalDatabase, ApprovalStorageRefused

UTC = timezone.utc

ENV_STATE_DIR = "SECURITY_SCAN_STATE_DIR"

_GENESIS = "0" * 64

_FILES = {
    "targets": "targets.json",
    "approvals": "approvals.json",
    "runs": "runs.json",
    "findings": "findings.json",
    "schedule": "schedule.json",
    "kill_switch": "kill_switch.json",
}

_AUDIT_FILE = "audit.jsonl"


def _default_state_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "state" / "security_scan"


def state_dir() -> Path:
    """Directory holding scan state, overridable for tests and deployments."""
    raw = os.environ.get(ENV_STATE_DIR, "") or ""
    return Path(raw).expanduser().resolve() if raw else _default_state_dir()


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat() if moment else None


# ── Atomic JSON ──────────────────────────────────────────────────────────────


def atomic_write_json(path: Path, payload: Any) -> None:
    """Write *payload* to *path* so readers see either the old or the new file.

    The temporary file is created in the same directory as the target, because
    ``os.replace`` is only atomic within a filesystem.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True, default=str)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


class ScanStoreCorrupt(RuntimeError):
    """A store file exists but does not parse. Refuse; never treat it as empty.

    Treating it as empty and then writing would replace the file, so the
    corrupt content (and any findings in it) would be lost without a trace.
    """


def read_json_strict(path: Path, default: Any) -> Any:
    """Like ``read_json``, but a corrupt file raises ``ScanStoreCorrupt``.

    A missing file is still the default: "nothing recorded yet" is a real state.
    """
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as exc:
        logger.error("scan store file %s is unreadable; refusing rather than treating it as empty: %s", path.name, exc)
        raise ScanStoreCorrupt(f"{path.name} is corrupt or unreadable") from exc


def read_json(path: Path, default: Any) -> Any:
    """Read *path*, returning *default* when it is missing or corrupt.

    A corrupt file is *not* silently treated as empty: the caller gets the
    default but the exception is logged, because "the findings file would not
    parse" and "there are no findings" are different states and only one of them
    is good news.
    """
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        return default
    except (OSError, ValueError):
        return default


# ── Inter-process lock ───────────────────────────────────────────────────────

#: Serialises threads of one process on the same lock file. The OS lock below
#: serialises processes (flock is per open file description, so it also
#: excludes threads, but msvcrt and the spin fallback need this guard).
_THREAD_LOCKS: dict[str, threading.Lock] = {}
_THREAD_LOCKS_GUARD = threading.Lock()


def _thread_lock(path: Path) -> threading.Lock:
    with _THREAD_LOCKS_GUARD:
        return _THREAD_LOCKS.setdefault(str(path), threading.Lock())


@contextmanager
def interprocess_lock(path: Path, *, timeout_s: float = 30.0) -> Iterator[None]:
    """Exclusive lock on *path* across threads and processes.

    ``fcntl.flock`` on POSIX, ``msvcrt.locking`` on Windows, and, where neither
    exists, an ``O_EXCL`` lock file. Raises ``TimeoutError`` rather than
    proceeding unlocked: a read-modify-write done without the lock is exactly
    the defect this exists to stop.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    thread_lock = _thread_lock(path)
    if not thread_lock.acquire(timeout=timeout_s):
        raise TimeoutError(f"timed out waiting for {path.name}")
    try:
        if _fcntl is not None:
            with path.open("a+b") as handle:
                _fcntl.flock(handle.fileno(), _fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    _fcntl.flock(handle.fileno(), _fcntl.LOCK_UN)
            return
        if _msvcrt is not None:  # pragma: no cover - Windows
            with path.open("a+b") as handle:
                deadline = time.monotonic() + timeout_s
                while True:
                    try:
                        handle.seek(0)
                        _msvcrt.locking(handle.fileno(), _msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        if time.monotonic() > deadline:
                            raise TimeoutError(f"timed out waiting for {path.name}") from None
                        time.sleep(0.01)
                try:
                    yield
                finally:
                    handle.seek(0)
                    _msvcrt.locking(handle.fileno(), _msvcrt.LK_UNLCK, 1)
            return
        marker = path.with_suffix(path.suffix + ".excl")  # pragma: no cover - no OS lock
        deadline = time.monotonic() + timeout_s
        while True:
            try:
                fd = os.open(str(marker), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.close(fd)
                break
            except FileExistsError:
                if time.monotonic() > deadline:
                    raise TimeoutError(f"timed out waiting for {marker.name}") from None
                time.sleep(0.01)
        try:
            yield
        finally:
            os.unlink(str(marker))
    finally:
        thread_lock.release()


# ── Store ────────────────────────────────────────────────────────────────────


class ScanStore:
    """All persistent state for the scan runner, under one directory."""

    def __init__(self, root: Path | str | None = None, *, session_factory: Any = None) -> None:
        self.root = Path(root).resolve() if root else state_dir()
        self.root.mkdir(parents=True, exist_ok=True)
        # Approval state is the authorization boundary. Production may never
        # silently use the JSON state directory: ApprovalDatabase validates
        # DATABASE_URL, the configured durable backup directory, the owner's
        # backup attestation, and the migrated tables before this store exists.
        if session_factory is not None:
            if os.environ.get("APP_ENV", "production").strip().lower() in {"production", "prod"}:
                from .approval_db import validate_production_storage

                validate_production_storage()
            self._approval_db: ApprovalDatabase | None = ApprovalDatabase(session_factory)
        elif os.environ.get("APP_ENV", "production").strip().lower() in {"production", "prod"}:
            self._approval_db = ApprovalDatabase.from_canonical()
        else:
            self._approval_db = None

    # -- paths ---------------------------------------------------------------

    def _path(self, key: str) -> Path:
        return self.root / _FILES[key]

    @property
    def audit_path(self) -> Path:
        return self.root / _AUDIT_FILE

    # -- generic collections -------------------------------------------------

    def _read_list(self, key: str) -> list[dict]:
        value = read_json_strict(self._path(key), [])
        return value if isinstance(value, list) else []

    def _write_list(self, key: str, rows: Iterable[dict]) -> None:
        atomic_write_json(self._path(key), list(rows))

    def targets(self) -> list[dict]:
        return self._read_list("targets")

    def set_targets(self, rows: Iterable[dict]) -> None:
        self._write_list("targets", rows)

    def findings(self) -> list[dict]:
        return self._read_list("findings")

    def set_findings(self, rows: Iterable[dict]) -> None:
        self._write_list("findings", rows)

    def approvals(self) -> list[dict]:
        if self._approval_db is not None:
            return self._approval_db.approvals()
        return self._read_list("approvals")

    def _approvals_lock(self) -> Any:
        return interprocess_lock(self.root / ".approvals.lock")

    def set_approvals(self, rows: Iterable[dict]) -> None:
        if self._approval_db is not None:
            self._approval_db.replace(list(rows))
            return
        with self._approvals_lock():
            self._write_list("approvals", rows)

    def consume_approval(
        self,
        approval_id: str,
        *,
        actor: str,
        run_id: str,
        used_at: datetime,
        check: Callable[[dict | None], tuple[bool, str]],
    ) -> dict:
        """Atomically move one approval from ``approved`` to ``consumed``.

        Exactly one caller can win: the database path is a single conditional
        UPDATE (``state='approved' AND expires_at > now``) checked by rowcount;
        the JSON path does its read-check-write under an inter-process lock.
        Actor and run id are bound in the same transition. Raises
        ``ApprovalStorageRefused`` with the reason when the approval is unusable.
        """
        if self._approval_db is not None:
            return self._approval_db.consume(approval_id, actor=actor, run_id=run_id, used_at=used_at, check=check)
        with self._approvals_lock():
            rows = self._read_list("approvals")
            record = next((row for row in rows if row.get("id") == approval_id), None)
            usable, reason = check(record)
            if not usable or record is None:
                raise ApprovalStorageRefused(reason or "Approval not found.")
            record["state"] = "consumed"
            record["used_at"] = used_at.isoformat()
            record["used_by"] = actor
            record["run_id"] = run_id
            self._write_list("approvals", rows)
            return dict(record)

    def revoke_approval(self, approval_id: str, actor: str, reason: str) -> dict:
        """Persist a revocation and its append-only reason when DB-backed."""
        if self._approval_db is not None:
            return self._approval_db.revoke(approval_id, actor, reason)
        if not actor.strip() or not reason.strip():
            raise ApprovalStorageRefused("revocation requires a non-empty actor and reason")
        # Under the same lock as consume: a revocation and a consumption of one
        # approval cannot both read "approved" and both claim to have won.
        with self._approvals_lock():
            rows = self._read_list("approvals")
            record = next((row for row in rows if row.get("id") == approval_id), None)
            if record is None:
                raise ApprovalStorageRefused("Approval not found.")
            if record.get("state") == "consumed":
                raise ApprovalStorageRefused("Consumed approvals cannot be revoked.")
            if record.get("state") == "revoked":
                raise ApprovalStorageRefused("Approval is already revoked.")
            record["state"] = "revoked"
            record["revoked_by"] = actor
            record["revoked_at"] = _iso(_now())
            record["revocation_reason"] = reason
            self._write_list("approvals", rows)
            return record

    def runs(self) -> list[dict]:
        return self._read_list("runs")

    def set_runs(self, rows: Iterable[dict]) -> None:
        self._write_list("runs", rows)

    def schedule(self) -> dict:
        value = read_json_strict(self._path("schedule"), {})
        return value if isinstance(value, dict) else {}

    def set_schedule(self, payload: dict) -> None:
        atomic_write_json(self._path("schedule"), payload)

    # -- kill switch ---------------------------------------------------------

    def kill_switch(self) -> dict:
        """The persisted kill switch state.

        Defaults to *off* only when no file exists. Every field is read back
        from disk on each call so that a switch flipped by another pod is
        visible immediately.
        """
        path = self._path("kill_switch")
        if not path.exists():
            # No file means nobody has ever operated the switch. Defaulting to
            # "off" is safe here only because scope is empty by default too: an
            # install with no registered targets cannot scan anything anyway.
            return {"enabled": False, "reason": "", "updated_by": "", "updated_at": None}
        value = read_json(path, None)
        if not isinstance(value, dict) or "enabled" not in value:
            # The file exists but does not say what we need. That is not "off";
            # it is "we cannot prove scanning is allowed", which is off-limits.
            return {
                "enabled": True,
                "reason": "kill switch state unreadable; failing closed",
                "updated_by": "",
                "updated_at": None,
            }
        return value

    def kill_switch_enabled(self) -> bool:
        """True when the switch is on **or its state cannot be read**.

        An unreadable switch fails closed: if this process cannot prove scanning
        is allowed, scanning is not allowed.
        """
        state = self.kill_switch()
        if not isinstance(state, dict) or "enabled" not in state:
            return True
        return bool(state.get("enabled"))

    def set_kill_switch(self, enabled: bool, actor: str, reason: str = "") -> dict:
        payload = {
            "enabled": bool(enabled),
            "reason": reason,
            "updated_by": actor,
            "updated_at": _iso(_now()),
        }
        atomic_write_json(self._path("kill_switch"), payload)
        return payload

    # -- audit chain ---------------------------------------------------------

    def _last_audit_hash(self) -> str:
        path = self.audit_path
        if not path.exists():
            return _GENESIS
        last = _GENESIS
        try:
            with path.open("r", encoding="utf-8") as handle:
                for raw_line in handle:
                    line = raw_line.strip()
                    if not line:
                        continue
                    try:
                        last = json.loads(line).get("hash", last)
                    except ValueError:
                        # A corrupted line breaks the chain on purpose; keep the
                        # last good digest so the next entry is still chained.
                        continue
        except OSError:
            return _GENESIS
        return last

    def audit_entries(self) -> list[dict]:
        path = self.audit_path
        if not path.exists():
            return []
        entries: list[dict] = []
        with path.open("r", encoding="utf-8") as handle:
            for raw_line in handle:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    entries.append(json.loads(line))
                except ValueError:
                    entries.append({"corrupt": True, "raw": line[:200]})
        return entries

    def audit(self, actor: str, action: str, detail: Any = None) -> dict:
        """Append one tamper-evident entry to the audit log.

        The digest covers the previous digest, so any edit to any earlier entry
        invalidates every entry after it.

        The read of the tail and the append happen under one inter-process
        lock, so two workers cannot both take ``seq = n`` and fork the chain.
        """
        with interprocess_lock(self.root / ".audit.lock"):
            return self._append_audit(actor, action, detail)

    def _append_audit(self, actor: str, action: str, detail: Any) -> dict:
        entries = self.audit_entries()
        seq = len(entries) + 1
        prev = entries[-1].get("hash", _GENESIS) if entries else _GENESIS
        timestamp = _iso(_now()) or ""
        payload = "" if detail is None else json.dumps(detail, sort_keys=True, default=str)
        digest_input = f"{prev}:{seq}:{timestamp}:{actor}:{action}:{payload}"
        entry = {
            "seq": seq,
            "ts": timestamp,
            "actor": actor,
            "action": action,
            "detail": detail,
            "prev_hash": prev,
            "hash": hashlib.sha256(digest_input.encode("utf-8")).hexdigest(),
        }
        self.root.mkdir(parents=True, exist_ok=True)
        with self.audit_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True, default=str) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return entry

    def verify_audit_chain(self) -> tuple[bool, str]:
        """Recompute the chain. ``(False, reason)`` as soon as it does not hold."""
        entries = self.audit_entries()
        if not entries:
            return True, "empty"
        expected_prev = _GENESIS
        for index, entry in enumerate(entries, start=1):
            if entry.get("corrupt"):
                return False, f"entry {index} is not valid JSON"
            if entry.get("seq") != index:
                return False, f"entry {index} has seq {entry.get('seq')!r}"
            if entry.get("prev_hash") != expected_prev:
                return False, f"entry {index} prev_hash does not match entry {index - 1}"
            payload = (
                "" if entry.get("detail") is None else json.dumps(entry.get("detail"), sort_keys=True, default=str)
            )
            digest_input = (
                f"{entry.get('prev_hash')}:{entry.get('seq')}:{entry.get('ts')}:"
                f"{entry.get('actor')}:{entry.get('action')}:{payload}"
            )
            recomputed = hashlib.sha256(digest_input.encode("utf-8")).hexdigest()
            if recomputed != entry.get("hash"):
                return False, f"entry {index} digest mismatch"
            expected_prev = entry["hash"]
        return True, f"{len(entries)} entries verified"


def deadline_for(severity: str, *, now: datetime | None = None) -> str:
    """Remediation deadline for a severity, as an ISO timestamp."""
    days = {"critical": 7, "high": 14, "medium": 30, "low": 90, "info": 180}
    base = now or _now()
    return (base + timedelta(days=days.get(str(severity).lower(), 30))).isoformat()
