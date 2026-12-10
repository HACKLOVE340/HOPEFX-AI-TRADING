# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Compliance & Regulatory Management

Persists KYC records and audit log to the database.
Falls back to in-memory storage when no DB session factory is available.
"""

import hashlib
import json
import logging
import re
from collections.abc import Callable
from contextlib import AbstractContextManager
from copy import deepcopy
from datetime import datetime, timezone

UTC = timezone.utc
from enum import Enum
from threading import Lock
from typing import Any

logger = logging.getLogger(__name__)
_AUDIT_BUFFER_MAX_RECORDS = 500
_AUDIT_BUFFER_MAX_BYTES = 4 * 1024 * 1024
_AUDIT_RECORD_MAX_BYTES = 64 * 1024


class KYCStatus(Enum):
    UNVERIFIED = "unverified"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class ComplianceManager:
    """
    Manages KYC verification and audit logging with DB persistence.
    Degrades gracefully to in-memory when no session_factory is provided.
    """

    def __init__(self, session_factory: Callable[[], AbstractContextManager[Any]] | None = None) -> None:
        self._session_factory = session_factory
        self._kyc_records: dict[str, dict[str, Any]] = {}
        self._audit_log: list[dict[str, Any]] = []
        self._unconfirmed_audit_attempts: list[dict[str, Any]] = []
        self._audit_buffer_sizes: dict[str, list[int]] = {"cache": [], "attempts": []}
        self._audit_buffer_bytes = {"cache": 0, "attempts": 0}
        self._audit_dropped_records = 0
        self._audit_cache_evictions = 0
        self._audit_cache_is_volatile = False
        self._audit_lock = Lock()
        self._sequence = 0
        self._last_hash = "0" * 64

    def set_session_factory(self, session_factory: Callable[[], AbstractContextManager[Any]] | None) -> None:
        """Wire in DB session factory after construction (called from app startup)."""
        self._session_factory = session_factory

    # ── KYC ──────────────────────────────────────────────────────────────────

    def submit_kyc(self, user_id: str, document_type: str) -> dict[str, Any]:
        now = datetime.now(UTC)
        record = {
            "user_id": user_id,
            "status": KYCStatus.PENDING.value,
            "document_type": document_type,
            "submitted_at": now.isoformat(),
            "verified_at": None,
        }
        self._kyc_records[user_id] = record

        if self._session_factory:
            try:
                from database.models import KYCRecord

                with self._session_factory() as session:
                    existing = session.query(KYCRecord).filter_by(user_id=user_id).first()
                    if existing:
                        existing.status = KYCStatus.PENDING.value
                        existing.document_type = document_type
                        existing.submitted_at = now
                        existing.updated_at = now
                    else:
                        session.add(
                            KYCRecord(
                                user_id=user_id,
                                status=KYCStatus.PENDING.value,
                                document_type=document_type,
                                submitted_at=now,
                            )
                        )
                    session.commit()
            except Exception as exc:
                logger.error("KYC DB write failed (%s)", type(exc).__name__)

        self._log_audit("KYC", user_id, "kyc_submitted", {"document_type": document_type})
        return record

    def approve_kyc(self, user_id: str) -> bool:
        now = datetime.now(UTC)
        if user_id in self._kyc_records:
            self._kyc_records[user_id]["status"] = KYCStatus.APPROVED.value
            self._kyc_records[user_id]["verified_at"] = now.isoformat()

        if self._session_factory:
            try:
                from database.models import KYCRecord

                with self._session_factory() as session:
                    rec = session.query(KYCRecord).filter_by(user_id=user_id).first()
                    if rec:
                        rec.status = KYCStatus.APPROVED.value
                        rec.verified_at = now
                        rec.updated_at = now
                        session.commit()
            except Exception as exc:
                logger.error("KYC approve DB write failed (%s)", type(exc).__name__)

        self._log_audit("KYC", "system", "kyc_approved", {"user_id": user_id})
        return True

    def reject_kyc(self, user_id: str, reason: str = "") -> bool:
        now = datetime.now(UTC)
        if user_id in self._kyc_records:
            self._kyc_records[user_id]["status"] = KYCStatus.REJECTED.value

        if self._session_factory:
            try:
                from database.models import KYCRecord

                with self._session_factory() as session:
                    rec = session.query(KYCRecord).filter_by(user_id=user_id).first()
                    if rec:
                        rec.status = KYCStatus.REJECTED.value
                        rec.rejected_at = now
                        rec.rejection_reason = reason
                        rec.updated_at = now
                        session.commit()
            except Exception as exc:
                logger.error("KYC reject DB write failed (%s)", type(exc).__name__)

        self._log_audit("KYC", "system", "kyc_rejected", {"user_id": user_id, "reason": reason})
        return True

    def get_kyc_status(self, user_id: str) -> KYCStatus:
        if self._session_factory:
            try:
                from database.models import KYCRecord

                with self._session_factory() as session:
                    rec = session.query(KYCRecord).filter_by(user_id=user_id).first()
                    if rec:
                        return KYCStatus(rec.status)
            except Exception as exc:
                logger.error("KYC status DB read failed (%s)", type(exc).__name__)

        rec = self._kyc_records.get(user_id)
        return KYCStatus(rec["status"]) if rec else KYCStatus.UNVERIFIED

    def is_kyc_approved(self, user_id: str) -> bool:
        return self.get_kyc_status(user_id) == KYCStatus.APPROVED

    # ── Trade logging ─────────────────────────────────────────────────────────

    def log_trade(self, user_id: str, trade_data: dict[str, Any]) -> None:
        self._log_audit("ORDER", user_id, "trade_executed", trade_data)

    def log_ai_call(self, entry: dict[str, Any]) -> bool:
        """Record one AI gateway model call in the tamper-evident chain.

        The gateway kept its own 500-entry in-memory list and nothing else, so
        a restart erased the record of every model call, its cost, and who made
        it -- while spec §6 promised exportable regulatory-grade logs.

        It writes *here* rather than to a table of its own so there is one
        sequence and one hash chain. Two independent writers on `audit_log`
        would each maintain their own `sequence_number`, and `verify_integrity`
        would then report a violation on a log nobody had tampered with -- the
        precise failure the deepcopy in `compliance/auditor.py` was added to
        stop, arriving by a different route.

        `entry` holds a prompt SHA-256, never the prompt: the gateway fingerprints
        before it hands the record over, and this must not become the layer that
        starts retaining prompt text.
        """
        # Return the writer's acknowledgement so the gateway can distinguish
        # a committed row from the manager's legacy memory-only fallback.
        return self._log_audit("AI_GATEWAY", str(entry.get("operator") or "unknown"), "model_call", entry)

    def log_ai_strategy_request(self, actor: str, data: dict[str, Any]) -> None:
        """Record one AI strategy-generation request in the tamper-evident chain.

        §A23 opened ``POST /api/brain/generate-strategy`` from admins to every
        professional-plan user. Each request is up to three paid model calls,
        and the per-call records (``log_ai_call``) say what each call cost but
        not which request it belonged to or how it ended. This is that request
        record: who, which chain role, which provider/model served it, the
        summed cost, and the outcome — including refusals.

        Same writer, same chain as ``log_ai_call``, for the reason given there.
        ``data`` carries a prompt SHA-256 at most, never prompt text.
        """
        self._log_audit("AI_STRATEGY", str(actor or "unknown"), "generate_strategy", data)

    def log_assistant_ui_event(self, actor: str, data: dict[str, Any]) -> bool:
        """Record one card interaction from the assistant chat (``ai/generative_ui/events.py``).

        ``data`` holds enumerated values and ids only, never card content or
        user text: the route's body model refuses anything else. Same writer and
        chain as the other AI records.
        """
        return self._log_audit("AI_UI_EVENT", str(actor or "unknown"), str(data.get("event") or "ui_event"), data)

    # ── Audit log ─────────────────────────────────────────────────────────────

    def log_capability_invocation(self, entry: dict[str, Any]) -> bool:
        """Acknowledge a reviewed, redacted record only after database commit.

        Uses the existing sequence/hash writer, never a separate audit chain.
        An in-memory entry alone does not satisfy capability audit durability.
        """
        return self._log_audit(
            "AI_CAPABILITY", str(entry.get("requester_id") or "unknown"), "capability_invocation", entry
        )

    @staticmethod
    def _make_audit_entry(
        category: str, actor: str, action: str, data: dict[str, Any], sequence: int, previous_hash: str
    ) -> dict[str, Any]:
        record_str = json.dumps(
            {"seq": sequence, "prev": previous_hash, "ts": datetime.now(UTC).isoformat(), "data": data},
            sort_keys=True,
            default=str,
        )
        return {
            "sequence_number": sequence,
            "timestamp": datetime.now(UTC).isoformat(),
            "level": "COMPLIANCE",
            "category": category,
            "actor": actor,
            "action": action,
            "data": data,
            "hash_chain": hashlib.sha256(record_str.encode()).hexdigest(),
        }

    @staticmethod
    def _make_unconfirmed_audit_attempt(category: str, actor: str, action: str, data: dict[str, Any]) -> dict[str, Any]:
        """Describe a failed legacy write without representing it as durable."""
        return {
            "sequence_number": None,
            "timestamp": datetime.now(UTC).isoformat(),
            "level": "COMPLIANCE",
            "category": category,
            "actor": actor,
            "action": action,
            "data": data,
            "hash_chain": None,
            "persistence": "unconfirmed",
        }

    def _audit_retention_drop(self, *, cache: bool) -> None:
        if cache and not self._audit_cache_is_volatile:
            self._audit_cache_evictions += 1  # The database still owns these rows.
            return
        self._audit_dropped_records += 1
        if self._audit_dropped_records == 1 or self._audit_dropped_records % 100 == 0:
            logger.warning("Volatile audit retention overflow; dropped records=%s", self._audit_dropped_records)

    def _retain_audit_record(self, record: dict[str, Any], *, cache: bool = False) -> None:
        """Own a JSON snapshot; bound each buffer by count and serialized bytes.

        Called under the writer lock. Oversized/non-JSON records are counted as
        unavailable fallback data, never as successful durable writes.
        """
        key = "cache" if cache else "attempts"
        records = self._audit_log if cache else self._unconfirmed_audit_attempts
        try:
            encoded = json.dumps(record, default=str, allow_nan=False, separators=(",", ":"))
            size = len(encoded.encode("utf-8"))
            if size > _AUDIT_RECORD_MAX_BYTES:
                self._audit_retention_drop(cache=cache)
                return
            snapshot = json.loads(encoded)
        except Exception:
            self._audit_retention_drop(cache=cache)
            return
        records.append(snapshot)
        self._audit_buffer_sizes[key].append(size)
        self._audit_buffer_bytes[key] += size
        # Archiving pre-storage history may insert older events. Retain newest
        # event timestamps, rather than allowing archives to displace newer attempts.
        ordered = sorted(
            zip(records, self._audit_buffer_sizes[key], strict=True), key=lambda pair: pair[0]["timestamp"]
        )
        records[:] = [item for item, _ in ordered]
        self._audit_buffer_sizes[key][:] = [length for _, length in ordered]
        while len(records) > _AUDIT_BUFFER_MAX_RECORDS or self._audit_buffer_bytes[key] > _AUDIT_BUFFER_MAX_BYTES:
            records.pop(0)
            self._audit_buffer_bytes[key] -= self._audit_buffer_sizes[key].pop(0)
            self._audit_retention_drop(cache=cache)

    def _clear_audit_cache(self) -> None:
        self._audit_log.clear()
        self._audit_buffer_sizes["cache"].clear()
        self._audit_buffer_bytes["cache"] = 0

    def get_audit_retention_status(self) -> dict[str, int]:
        """Expose volatile loss explicitly; cached durable evictions are separate."""
        with self._audit_lock:
            return {
                "retained_records": len(self._audit_log) + len(self._unconfirmed_audit_attempts),
                "retained_bytes": sum(self._audit_buffer_bytes.values()),
                "dropped_records": self._audit_dropped_records,
                "durable_cache_evictions": self._audit_cache_evictions,
                "max_records_per_buffer": _AUDIT_BUFFER_MAX_RECORDS,
                "max_bytes_per_buffer": _AUDIT_BUFFER_MAX_BYTES,
                "max_record_bytes": _AUDIT_RECORD_MAX_BYTES,
            }

    def _audit_cache_view(self) -> list[dict[str, Any]]:
        if not self._audit_cache_is_volatile:
            return list(self._audit_log)
        return [
            {**entry, "sequence_number": None, "hash_chain": None, "persistence": "memory_only"}
            for entry in self._audit_log
        ]

    def _audit_log_view(self, durable_or_memory: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
        if limit <= 0:
            return []
        combined = [*durable_or_memory, *self._unconfirmed_audit_attempts]
        combined.sort(key=lambda item: str(item.get("timestamp") or ""))
        return deepcopy(combined[-limit:])

    def _log_audit(self, category: str, actor: str, action: str, data: dict[str, Any]) -> bool:
        # This lock coordinates publication within one manager. SQLite also
        # acquires database writer ownership before reading its durable head.
        # PostgreSQL coordination remains a separate unverified requirement.
        with self._audit_lock:
            if self._session_factory:
                committed = False
                entry: dict[str, Any] | None = None
                try:
                    from database.models import AuditLogEntry

                    with self._session_factory() as session:
                        from compliance.audit_coordination import coordinate_sqlite_audit_append

                        coordinate_sqlite_audit_append(session)
                        # Read the durable head every time, including after restart
                        # or a commit whose response was lost. Never use memory-only
                        # fallback records as a database predecessor.
                        head = session.query(AuditLogEntry).order_by(AuditLogEntry.id.desc()).first()
                        previous_hash = "0" * 64
                        sequence = 1
                        if head is not None:
                            if (
                                type(head.sequence_number) is not int
                                or head.sequence_number < 1
                                or not isinstance(head.hash_chain, str)
                                or re.fullmatch(r"[0-9a-f]{64}", head.hash_chain) is None
                            ):
                                raise ValueError("Invalid persisted audit head")
                            sequence = head.sequence_number + 1
                            previous_hash = head.hash_chain
                        entry = self._make_audit_entry(category, actor, action, data, sequence, previous_hash)
                        session.add(
                            AuditLogEntry(
                                sequence_number=sequence,
                                level="COMPLIANCE",
                                category=category,
                                actor=actor,
                                action=action,
                                data_json=json.dumps(data, default=str),
                                hash_chain=entry["hash_chain"],
                            )
                        )
                        session.commit()
                        committed = True
                    return True
                except Exception as exc:
                    # Database exceptions can embed parameters or connection secrets.
                    logger.error("Audit log DB write failed (%s)", type(exc).__name__)
                    if not committed and category != "AI_CAPABILITY":
                        self._retain_audit_record(self._make_unconfirmed_audit_attempt(category, actor, action, data))
                    return False
                finally:
                    # Cleanup can fail after a successful commit. Refuse the
                    # acknowledgement, but keep the head aligned with that row.
                    if committed and entry is not None:
                        if self._audit_cache_is_volatile:
                            # Preserve pre-storage history outside the durable
                            # chain, rather than discarding its only copies.
                            for memory_entry in self._audit_cache_view():
                                self._retain_audit_record(memory_entry)
                            self._clear_audit_cache()
                        self._audit_cache_is_volatile = False
                        self._sequence = int(entry["sequence_number"])
                        self._last_hash = entry["hash_chain"]
                        self._retain_audit_record(entry, cache=True)

            # Preserve legacy memory-only logging; it cannot acknowledge durability.
            if not self._audit_cache_is_volatile:
                self._clear_audit_cache()
            self._audit_cache_is_volatile = True
            entry = self._make_audit_entry(category, actor, action, data, self._sequence + 1, self._last_hash)
            self._sequence = entry["sequence_number"]
            self._last_hash = entry["hash_chain"]
            self._retain_audit_record(entry, cache=True)
            return False

    def get_audit_log(self, limit: int = 100) -> list[dict[str, Any]]:
        if limit <= 0:
            return []
        if self._session_factory:
            try:
                from database.models import AuditLogEntry

                with self._session_factory() as session:
                    rows = session.query(AuditLogEntry).order_by(AuditLogEntry.id.desc()).limit(limit).all()
                    durable = [
                        {
                            "sequence_number": r.sequence_number,
                            "timestamp": r.timestamp.isoformat() if r.timestamp else None,
                            "level": r.level,
                            "category": r.category,
                            "actor": r.actor,
                            "action": r.action,
                            "data": json.loads(r.data_json) if r.data_json else {},
                            "hash_chain": r.hash_chain,
                        }
                        for r in reversed(rows)
                    ]
                    if self._audit_cache_is_volatile:
                        durable.extend(self._audit_cache_view())
                    return self._audit_log_view(durable, limit)
            except Exception as exc:
                logger.error("Audit log DB read failed (%s)", type(exc).__name__)

        return self._audit_log_view(self._audit_cache_view()[-limit:], limit)
