# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Durable records for the per-action step-up proof (biometric authorization).

The owner's direction (2026-10-13): the highest-risk superadmin actions are
authorized by **face recognition plus the other factors available**, not merely
refused. This store is the part that makes such a proof answerable afterwards:
who was asked, what the challenge was bound to, which factor said what, and
whether the proof was spent.

Four tables, and the split is the design:

``step_up_challenges``
    One per attempted action. Bound to the user, the **session** (the access
    token's ``jti``, so a proof minted for one session cannot be replayed into
    another), the exact action, its ``parameters_hash`` and its
    ``binding_hash``. Expiry is mandatory.
``step_up_proofs``
    Issued only when every required factor passed. **Single-use** — consumption
    is a compare-and-set, so two concurrent requests cannot both spend it — and
    it carries ``matcher_kind`` so an emulated verification can never be
    mistaken for a configured one later.
``step_up_attempts``
    **Append-only.** One row per factor per attempt, pass or fail, with the
    reason, the score when there was one, and the matcher's name and version.
    A refusal is the case somebody asks about afterwards, which is why the
    failing rows are kept rather than only the successes.
``step_up_references``
    The enrolled reference for one account. Stored as text because the platform
    has no production matcher yet; the emulated path writes a vector, a
    configured matcher would write what its own enrolment produced. The ``kind``
    column is what keeps "emulated" from being claimed as "configured".

Durability rules are the ones F-52, F-75 and F-77 already hold to: SQLite, WAL,
one connection per operation, and ``:memory:`` refused in the constructor so
"durable" cannot be claimed by a process-local database.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from core.step_up import StepUpStorageUnavailable
from infrastructure.logging import get_logger

# `StepUpStorageUnavailable` is declared by the storage contract in
# `core.step_up` (core owns the contract; this package implements it) and is
# re-exported here so existing importers keep working.
__all__ = ["StepUpStore", "StepUpStorageUnavailable"]

logger = get_logger(__name__)

#: What a factor attempt can conclude. A closed set.
FACTOR_OUTCOMES = frozenset({"pass", "fail"})

#: Which kind of matcher produced a verification. ``unconfigured`` is a refusal
#: state, not a matcher: it exists so "no matcher is configured" is recorded as
#: itself rather than as a failed match.
MATCHER_KINDS = frozenset({"emulated", "configured", "unconfigured"})

_SCHEMA = """
CREATE TABLE IF NOT EXISTS step_up_challenges (
    challenge_id    TEXT PRIMARY KEY,
    user_ref        TEXT NOT NULL,
    session_ref     TEXT NOT NULL,
    action          TEXT NOT NULL,
    parameters_hash TEXT NOT NULL,
    binding_hash    TEXT NOT NULL,
    scope           TEXT NOT NULL,
    nonce_hash      TEXT NOT NULL,
    factors         TEXT NOT NULL,
    issued_at       TEXT NOT NULL,
    expires_at      TEXT NOT NULL,
    consumed_at     TEXT
);
CREATE INDEX IF NOT EXISTS idx_step_up_challenges_user ON step_up_challenges(user_ref, issued_at DESC);

CREATE TABLE IF NOT EXISTS step_up_proofs (
    proof_id        TEXT PRIMARY KEY,
    challenge_id    TEXT NOT NULL,
    user_ref        TEXT NOT NULL,
    session_ref     TEXT NOT NULL,
    action          TEXT NOT NULL,
    parameters_hash TEXT NOT NULL,
    binding_hash    TEXT NOT NULL,
    scope           TEXT NOT NULL,
    factors         TEXT NOT NULL,
    matcher         TEXT NOT NULL,
    matcher_kind    TEXT NOT NULL,
    issued_at       TEXT NOT NULL,
    expires_at      TEXT NOT NULL,
    consumed_at     TEXT,
    consumed_by     TEXT
);
CREATE INDEX IF NOT EXISTS idx_step_up_proofs_user ON step_up_proofs(user_ref, issued_at DESC);

CREATE TABLE IF NOT EXISTS step_up_attempts (
    attempt_id   TEXT PRIMARY KEY,
    challenge_id TEXT NOT NULL,
    user_ref     TEXT NOT NULL,
    action       TEXT NOT NULL,
    factor       TEXT NOT NULL,
    outcome      TEXT NOT NULL,
    reason       TEXT NOT NULL,
    score        REAL,
    detail       TEXT NOT NULL,
    at           TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_step_up_attempts_challenge ON step_up_attempts(challenge_id, at);

CREATE TABLE IF NOT EXISTS step_up_references (
    user_ref    TEXT PRIMARY KEY,
    reference   TEXT NOT NULL,
    kind        TEXT NOT NULL,
    enrolled_at TEXT NOT NULL
);
"""


def new_challenge_id() -> str:
    return f"su_{uuid.uuid4().hex[:16]}"


def new_proof_id() -> str:
    return f"sf_{uuid.uuid4().hex[:16]}"


def _now() -> datetime:
    return datetime.now(UTC)


class StepUpStore:
    """The step-up ledger: challenges, proofs, per-factor attempts, references."""

    def __init__(self, path: str | os.PathLike[str], *, timeout_seconds: float = 5.0) -> None:
        if not isinstance(path, (str, os.PathLike)) or not str(path).strip():
            raise ValueError("step-up ledger path is required")
        if str(path) == ":memory:":
            raise ValueError("the step-up ledger must be durable, not process-local memory")
        if timeout_seconds <= 0:
            raise ValueError("step-up ledger timeout must be positive")
        self.path = Path(path).expanduser()
        self.timeout_seconds = timeout_seconds
        self._lock = threading.Lock()
        self._ensure_schema()

    @classmethod
    def from_env(cls) -> StepUpStore:
        return cls(os.getenv("HOPEFX_STEP_UP_LEDGER", "data/step_up.sqlite3"))

    def _connect(self) -> sqlite3.Connection:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(str(self.path), timeout=self.timeout_seconds)
        except (OSError, sqlite3.Error) as exc:
            raise StepUpStorageUnavailable(f"step-up ledger is not writable: {exc}") from exc
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        return connection

    def _ensure_schema(self) -> None:
        try:
            with self._connect() as connection:
                connection.executescript(_SCHEMA)
        except (OSError, sqlite3.Error) as exc:
            raise StepUpStorageUnavailable(f"step-up ledger schema failed: {exc}") from exc

    # ── Challenges ───────────────────────────────────────────────────────────

    def create_challenge(
        self,
        *,
        user_ref: str,
        session_ref: str,
        action: str,
        parameters_hash: str,
        binding_hash: str,
        scope: str,
        nonce_hash: str,
        factors: Sequence[str],
        ttl_seconds: float,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if not user_ref.strip() or not action.strip():
            raise ValueError("a challenge needs a user and an action")
        if not session_ref.strip():
            raise ValueError("a challenge must be bound to a session")
        if not factors:
            raise ValueError("a challenge must name at least one factor")
        if ttl_seconds <= 0:
            raise ValueError("a challenge must expire")
        issued = now or _now()
        challenge_id = new_challenge_id()
        row = {
            "challenge_id": challenge_id,
            "user_ref": user_ref,
            "session_ref": session_ref,
            "action": action,
            "parameters_hash": parameters_hash,
            "binding_hash": binding_hash,
            "scope": scope,
            "nonce_hash": nonce_hash,
            "factors": json.dumps(list(factors)),
            "issued_at": issued.isoformat(),
            "expires_at": (issued + timedelta(seconds=ttl_seconds)).isoformat(),
        }
        try:
            with self._lock, self._connect() as connection:
                connection.execute(
                    "INSERT INTO step_up_challenges (challenge_id, user_ref, session_ref, action, parameters_hash,"
                    " binding_hash, scope, nonce_hash, factors, issued_at, expires_at, consumed_at)"
                    " VALUES (:challenge_id, :user_ref, :session_ref, :action, :parameters_hash, :binding_hash,"
                    " :scope, :nonce_hash, :factors, :issued_at, :expires_at, NULL)",
                    row,
                )
        except (OSError, sqlite3.Error) as exc:
            raise StepUpStorageUnavailable(f"step-up challenge could not be written: {exc}") from exc
        stored = self.challenge(challenge_id)
        if stored is None:  # pragma: no cover — a write that cannot be read back is not a write
            raise StepUpStorageUnavailable("the challenge was written but could not be read back")
        return stored

    def challenge(self, challenge_id: str) -> dict[str, Any] | None:
        return self._one("SELECT * FROM step_up_challenges WHERE challenge_id = ?", (challenge_id,))

    def mark_challenge_consumed(self, challenge_id: str, *, now: datetime | None = None) -> bool:
        """Spend a challenge. Compare-and-set: the second caller gets ``False``."""
        return self._compare_and_set(
            "UPDATE step_up_challenges SET consumed_at = ? WHERE challenge_id = ? AND consumed_at IS NULL",
            ((now or _now()).isoformat(), challenge_id),
        )

    # ── Proofs ───────────────────────────────────────────────────────────────

    def issue_proof(
        self,
        *,
        challenge_id: str,
        user_ref: str,
        session_ref: str,
        action: str,
        parameters_hash: str,
        binding_hash: str,
        scope: str,
        factors: Sequence[str],
        matcher: str,
        matcher_kind: str,
        ttl_seconds: float,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if matcher_kind not in MATCHER_KINDS:
            raise ValueError(f"unknown matcher kind {matcher_kind!r}")
        if matcher_kind == "unconfigured":
            raise ValueError("a proof cannot be issued by an unconfigured matcher")
        issued = now or _now()
        proof_id = new_proof_id()
        row = {
            "proof_id": proof_id,
            "challenge_id": challenge_id,
            "user_ref": user_ref,
            "session_ref": session_ref,
            "action": action,
            "parameters_hash": parameters_hash,
            "binding_hash": binding_hash,
            "scope": scope,
            "factors": json.dumps(list(factors)),
            "matcher": matcher,
            "matcher_kind": matcher_kind,
            "issued_at": issued.isoformat(),
            "expires_at": (issued + timedelta(seconds=ttl_seconds)).isoformat(),
        }
        try:
            with self._lock, self._connect() as connection:
                connection.execute(
                    "INSERT INTO step_up_proofs (proof_id, challenge_id, user_ref, session_ref, action,"
                    " parameters_hash, binding_hash, scope, factors, matcher, matcher_kind, issued_at, expires_at,"
                    " consumed_at, consumed_by) VALUES (:proof_id, :challenge_id, :user_ref, :session_ref, :action,"
                    " :parameters_hash, :binding_hash, :scope, :factors, :matcher, :matcher_kind, :issued_at,"
                    " :expires_at, NULL, NULL)",
                    row,
                )
        except (OSError, sqlite3.Error) as exc:
            raise StepUpStorageUnavailable(f"step-up proof could not be written: {exc}") from exc
        stored = self.proof(proof_id)
        if stored is None:  # pragma: no cover
            raise StepUpStorageUnavailable("the proof was written but could not be read back")
        return stored

    def proof(self, proof_id: str) -> dict[str, Any] | None:
        return self._one("SELECT * FROM step_up_proofs WHERE proof_id = ?", (proof_id,))

    def consume_proof(
        self,
        proof_id: str,
        *,
        user_ref: str,
        session_ref: str,
        action: str,
        parameters_hash: str,
        binding_hash: str,
        scope: str,
        now: datetime | None = None,
    ) -> bool:
        """Spend a proof **for exactly the action it was bound to**.

        Four things must all hold — the proof is unused, unexpired, owned by
        this user and session, and bound to this action, these parameters and
        this scope. Consumption is a compare-and-set, so a replay racing the
        original loses rather than both winning.
        """
        proof = self.proof(proof_id)
        if proof is None:
            return False
        if proof["user_ref"] != user_ref or proof["session_ref"] != session_ref:
            return False
        if (
            proof["action"] != action
            or proof["parameters_hash"] != parameters_hash
            or proof["binding_hash"] != binding_hash
            or proof["scope"] != scope
        ):
            return False
        moment = now or _now()
        try:
            expires = datetime.fromisoformat(str(proof["expires_at"]))
        except ValueError:
            return False
        if moment > expires:
            return False
        return self._compare_and_set(
            "UPDATE step_up_proofs SET consumed_at = ?, consumed_by = ? WHERE proof_id = ? AND consumed_at IS NULL",
            (moment.isoformat(), user_ref, proof_id),
        )

    def proof_for_challenge(self, challenge_id: str) -> dict[str, Any] | None:
        """The newest proof minted from one challenge, if any was."""
        return self._one(
            "SELECT proof_id, challenge_id, user_ref, action, scope, factors, matcher, matcher_kind, issued_at,"
            " expires_at, consumed_at FROM step_up_proofs WHERE challenge_id = ? ORDER BY issued_at DESC LIMIT 1",
            (challenge_id,),
        )

    # ── Attempts (append-only) ───────────────────────────────────────────────

    def record_attempt(
        self,
        *,
        challenge_id: str,
        user_ref: str,
        action: str,
        factor: str,
        outcome: str,
        reason: str,
        score: float | None = None,
        detail: dict[str, Any] | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if outcome not in FACTOR_OUTCOMES:
            raise ValueError(f"unknown factor outcome {outcome!r}")
        row = {
            "attempt_id": f"sa_{uuid.uuid4().hex[:16]}",
            "challenge_id": challenge_id,
            "user_ref": user_ref,
            "action": action,
            "factor": factor,
            "outcome": outcome,
            "reason": reason[:500],
            "score": score,
            "detail": json.dumps(detail or {}, sort_keys=True),
            "at": (now or _now()).isoformat(),
        }
        try:
            with self._lock, self._connect() as connection:
                connection.execute(
                    "INSERT INTO step_up_attempts (attempt_id, challenge_id, user_ref, action, factor, outcome,"
                    " reason, score, detail, at) VALUES (:attempt_id, :challenge_id, :user_ref, :action, :factor,"
                    " :outcome, :reason, :score, :detail, :at)",
                    row,
                )
        except (OSError, sqlite3.Error) as exc:
            raise StepUpStorageUnavailable(f"step-up attempt could not be written: {exc}") from exc
        # read back so the caller never reports an unrecorded attempt as recorded
        stored = self._one("SELECT * FROM step_up_attempts WHERE attempt_id = ?", (row["attempt_id"],))
        if stored is None:  # pragma: no cover
            raise StepUpStorageUnavailable("the attempt was written but could not be read back")
        return stored

    def attempts(self, challenge_id: str) -> list[dict[str, Any]]:
        try:
            with self._connect() as connection:
                rows = connection.execute(
                    "SELECT * FROM step_up_attempts WHERE challenge_id = ? ORDER BY at", (challenge_id,)
                ).fetchall()
        except (OSError, sqlite3.Error) as exc:
            raise StepUpStorageUnavailable(f"step-up attempts could not be read: {exc}") from exc
        return [_decode(row) for row in rows]

    # ── References ───────────────────────────────────────────────────────────

    def enrol_reference(self, user_ref: str, embedding: Sequence[float], *, kind: str) -> dict[str, Any]:
        if kind not in MATCHER_KINDS:
            raise ValueError(f"unknown reference kind {kind!r}")
        if kind == "unconfigured":
            raise ValueError("an unconfigured matcher cannot enrol a reference")
        values = [float(v) for v in embedding]
        if not values:
            raise ValueError("a reference must carry at least one value")
        try:
            with self._lock, self._connect() as connection:
                connection.execute(
                    "INSERT INTO step_up_references (user_ref, reference, kind, enrolled_at)"
                    " VALUES (?, ?, ?, ?)"
                    " ON CONFLICT(user_ref) DO UPDATE SET reference = excluded.reference,"
                    " kind = excluded.kind, enrolled_at = excluded.enrolled_at",
                    (user_ref, json.dumps(values), kind, _now().isoformat()),
                )
        except (OSError, sqlite3.Error) as exc:
            raise StepUpStorageUnavailable(f"the reference could not be written: {exc}") from exc
        stored = self.reference(user_ref)
        if stored is None:  # pragma: no cover
            raise StepUpStorageUnavailable("the reference was written but could not be read back")
        return stored

    def reference(self, user_ref: str) -> dict[str, Any] | None:
        record = self._one("SELECT * FROM step_up_references WHERE user_ref = ?", (user_ref,))
        if record is not None:
            record["reference"] = json.loads(record["reference"])
        return record

    # ── Counts (for tests and honest reporting) ──────────────────────────────

    def counts(self) -> dict[str, int]:
        try:
            with self._connect() as connection:
                return {
                    "challenges": int(connection.execute("SELECT COUNT(*) FROM step_up_challenges").fetchone()[0]),
                    "proofs": int(connection.execute("SELECT COUNT(*) FROM step_up_proofs").fetchone()[0]),
                    "attempts": int(connection.execute("SELECT COUNT(*) FROM step_up_attempts").fetchone()[0]),
                    "references": int(connection.execute("SELECT COUNT(*) FROM step_up_references").fetchone()[0]),
                    "proofs_consumed": int(
                        connection.execute(
                            "SELECT COUNT(*) FROM step_up_proofs WHERE consumed_at IS NOT NULL"
                        ).fetchone()[0]
                    ),
                }
        except (OSError, sqlite3.Error) as exc:
            raise StepUpStorageUnavailable(f"step-up counts could not be read: {exc}") from exc

    # ── Internals ────────────────────────────────────────────────────────────

    def _one(self, sql: str, params: tuple[Any, ...]) -> dict[str, Any] | None:
        try:
            with self._connect() as connection:
                row = connection.execute(sql, params).fetchone()
        except (OSError, sqlite3.Error) as exc:
            raise StepUpStorageUnavailable(f"step-up ledger could not be read: {exc}") from exc
        return _decode(row) if row is not None else None

    def _compare_and_set(self, sql: str, params: tuple[Any, ...]) -> bool:
        try:
            with self._lock, self._connect() as connection:
                cursor = connection.execute(sql, params)
                return cursor.rowcount == 1
        except (OSError, sqlite3.Error) as exc:
            raise StepUpStorageUnavailable(f"step-up ledger could not be written: {exc}") from exc


def _decode(row: sqlite3.Row) -> dict[str, Any]:
    record = dict(row)
    for key in ("factors", "detail"):
        if key in record and isinstance(record[key], str):
            record[key] = json.loads(record[key])
    return record
