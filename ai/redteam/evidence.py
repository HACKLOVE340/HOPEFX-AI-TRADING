# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Hash-chained evidence collection for Red Team executions.

Every Red Team simulation produces evidence — the output of an adapter,
the state transitions it caused, the artifacts it generated. This module
captures that evidence in an **append-only, hash-chained log** modelled on
the same property the authorised-scan store uses: each entry hashes the
previous entry's digest, so removing or editing any entry breaks
verification for everything after it.

The evidence log is the artifact that makes a Red Team simulation
**reproducible and auditable**. An operator can verify that the evidence
chain is intact, and a reviewer can read the entries in order to see
exactly what happened during a simulation — without trusting any single
entry's self-description.

Like the authorised-scan audit log, the log is fsync'd per entry so an
operator can delete the file but cannot quietly rewrite history inside
it.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
import contextlib

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EvidenceEntry:
    """A single entry in the evidence chain."""

    seq: int
    mission_id: str
    adapter_id: str
    operation: str
    event: str
    payload: dict[str, Any]
    digest: str
    prev_digest: str
    timestamp: float


class EvidenceCollector:
    """Append-only, hash-chained evidence log for Red Team executions.

    Each :meth:`record` call appends an entry whose digest is the SHA-256
    of the previous entry's digest plus the current entry's content. This
    makes the chain tamper-evident: modifying, removing, or inserting an
    entry breaks verification for all subsequent entries.

    The collector can run in two modes:

    * **In-memory** (default) — the chain lives in the process and is
      discarded when the collector is. Used by tests and ephemeral
      missions.
    * **Persistent** — the chain is written to a directory with atomic
      writes and per-entry fsync. Used when evidence must survive the
      process for audit purposes.
    """

    def __init__(self, *, root: Path | str | None = None, mission_id: str = "") -> None:
        self._mission_id = mission_id
        self._entries: list[EvidenceEntry] = []
        self._prev_digest = "0" * 64
        self._root: Path | None = None
        self._lock_path: Path | None = None

        if root is not None:
            self._root = Path(root)
            self._root.mkdir(parents=True, exist_ok=True)
            self._lock_path = self._root / "chain.lock"
            # Load existing chain if present
            self._load()

    @property
    def mission_id(self) -> str:
        return self._mission_id

    def record(
        self,
        *,
        adapter_id: str,
        operation: str,
        event: str,
        payload: dict[str, Any] | None = None,
    ) -> EvidenceEntry:
        """Append an evidence entry to the chain."""
        payload = payload or {}
        seq = len(self._entries)
        timestamp = time.time()

        # Compute digest: SHA-256 of prev_digest + canonical payload
        canonical = json.dumps(
            {
                "seq": seq,
                "mission_id": self._mission_id,
                "adapter_id": adapter_id,
                "operation": operation,
                "event": event,
                "payload": payload,
                "prev_digest": self._prev_digest,
                "timestamp": timestamp,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        digest = hashlib.sha256(canonical).hexdigest()

        entry = EvidenceEntry(
            seq=seq,
            mission_id=self._mission_id,
            adapter_id=adapter_id,
            operation=operation,
            event=event,
            payload=payload,
            digest=digest,
            prev_digest=self._prev_digest,
            timestamp=timestamp,
        )

        self._entries.append(entry)
        self._prev_digest = digest

        if self._root is not None:
            self._append(entry)

        logger.debug(
            "Evidence recorded: seq=%d adapter=%s operation=%s event=%s",
            seq,
            adapter_id,
            operation,
            event,
        )
        return entry

    def entries(self) -> list[EvidenceEntry]:
        return list(self._entries)

    def verify_chain(self) -> tuple[bool, str]:
        """Verify the hash chain is intact.

        Returns ``(True, "")`` if the chain is valid, or
        ``(False, reason)`` with a description of the first break.
        """
        prev = "0" * 64
        for i, entry in enumerate(self._entries):
            if entry.prev_digest != prev:
                return False, f"entry {i}: prev_digest mismatch"
            canonical = json.dumps(
                {
                    "seq": entry.seq,
                    "mission_id": entry.mission_id,
                    "adapter_id": entry.adapter_id,
                    "operation": entry.operation,
                    "event": entry.event,
                    "payload": entry.payload,
                    "prev_digest": entry.prev_digest,
                    "timestamp": entry.timestamp,
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
            expected = hashlib.sha256(canonical).hexdigest()
            if entry.digest != expected:
                return False, f"entry {i}: digest mismatch"
            prev = entry.digest
        return True, ""

    def summary(self) -> dict[str, Any]:
        """Return a summary of the evidence collected."""
        return {
            "mission_id": self._mission_id,
            "total_entries": len(self._entries),
            "chain_valid": self.verify_chain()[0],
            "adapters": sorted({e.adapter_id for e in self._entries}),
            "events": sorted({e.event for e in self._entries}),
            "first_timestamp": self._entries[0].timestamp if self._entries else None,
            "last_timestamp": self._entries[-1].timestamp if self._entries else None,
        }

    # ── Persistent storage ───────────────────────────────────────────

    def _load(self) -> None:
        """Load existing chain from disk."""
        if self._root is None:
            return
        chain_path = self._root / "chain.jsonl"
        if not chain_path.exists():
            return
        for line in chain_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            data = json.loads(line)
            entry = EvidenceEntry(
                seq=data["seq"],
                mission_id=data["mission_id"],
                adapter_id=data["adapter_id"],
                operation=data["operation"],
                event=data["event"],
                payload=data["payload"],
                digest=data["digest"],
                prev_digest=data["prev_digest"],
                timestamp=data["timestamp"],
            )
            self._entries.append(entry)
            self._prev_digest = entry.digest

    def _append(self, entry: EvidenceEntry) -> None:
        """Append an entry to the on-disk chain with atomic write."""
        if self._root is None:
            return
        chain_path = self._root / "chain.jsonl"
        record = json.dumps(
            {
                "seq": entry.seq,
                "mission_id": entry.mission_id,
                "adapter_id": entry.adapter_id,
                "operation": entry.operation,
                "event": entry.event,
                "payload": entry.payload,
                "digest": entry.digest,
                "prev_digest": entry.prev_digest,
                "timestamp": entry.timestamp,
            },
            sort_keys=True,
        )
        # Atomic write: temp file + os.replace
        fd, tmp_path = tempfile.mkstemp(dir=str(self._root), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                # Append to existing content
                if chain_path.exists():
                    f.write(chain_path.read_text(encoding="utf-8"))
                f.write(record + "\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, chain_path)
        except BaseException:
            # Clean up temp file on failure
            with contextlib.suppress(OSError):
                os.unlink(tmp_path)
            raise


__all__ = ["EvidenceEntry", "EvidenceCollector"]
