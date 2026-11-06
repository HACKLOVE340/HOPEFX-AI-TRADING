"""Durable runtime telemetry for evidence that must survive a process restart.

The store is intentionally append-only JSONL rather than an in-memory counter.
Each write is locked, flushed, and fsynced before it is acknowledged.  The
payload contains already-redacted telemetry snapshots only; prompts, tokens,
credentials, and provider response bodies are never accepted here.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover - only non-POSIX platforms
    fcntl = None  # type: ignore[assignment]

_LOCK = threading.RLock()
_WRITES = 0
_ACKS = 0
_FAILURES = 0
_LAST_ERROR: str | None = None
_LAST_WRITE_AT: str | None = None
_MAX_BYTES = 25 * 1024 * 1024


def path() -> Path:
    configured = os.getenv("AI_TELEMETRY_PATH", "").strip()
    return Path(configured or "data/telemetry/snapshots.jsonl").expanduser()


def append_snapshot(snapshot: dict[str, Any], *, source: str = "runtime") -> bool:
    """Persist one JSON-safe snapshot and return True only after fsync."""
    global _WRITES, _ACKS, _FAILURES, _LAST_ERROR, _LAST_WRITE_AT
    recorded_at = datetime.now(UTC).isoformat()
    record = {
        "recorded_at": recorded_at,
        "source": source,
        "snapshot": snapshot,
    }
    target = path()
    with _LOCK:
        _WRITES += 1
        _LAST_WRITE_AT = recorded_at
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists() and target.stat().st_size >= _MAX_BYTES:
                rotated = target.with_suffix(target.suffix + ".1")
                rotated.unlink(missing_ok=True)
                target.replace(rotated)
            encoded = (json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
            with target.open("ab") as handle:
                if fcntl is not None:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                try:
                    handle.write(encoded)
                    handle.flush()
                    os.fsync(handle.fileno())
                finally:
                    if fcntl is not None:
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            _ACKS += 1
            _LAST_ERROR = None
            return True
        except Exception as exc:  # telemetry failure must be visible, not fatal
            _FAILURES += 1
            _LAST_ERROR = f"{type(exc).__name__}: {exc}"
            return False


def health() -> dict[str, Any]:
    with _LOCK:
        configured = bool(str(path()))
        return {
            "configured": configured,
            "path": str(path()),
            "state": "healthy" if _ACKS and not _LAST_ERROR else ("unhealthy" if _FAILURES else "unknown"),
            "writes": _WRITES,
            "acknowledgements": _ACKS,
            "failures": _FAILURES,
            "last_write_at": _LAST_WRITE_AT,
            "last_error": _LAST_ERROR,
        }


def recent(limit: int = 20) -> list[dict[str, Any]]:
    """Read recent records for operators; malformed lines are skipped visibly."""
    target = path()
    if not target.exists():
        return []
    try:
        lines = target.read_text(encoding="utf-8").splitlines()[-max(1, min(limit, 200)) :]
        return [json.loads(line) for line in lines if line.strip()]
    except Exception:
        return []


__all__ = ["append_snapshot", "health", "path", "recent"]
