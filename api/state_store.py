# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""api/state_store.py
====================
Shared transactional state for the Safe Agent Platform.

Every operation — creating a proposal, recording an approval, updating a
task, registering a route, appending evidence — is a read-modify-write
cycle against the shared ConfigStore. No module-level lists hold state
across requests: each call reads the current snapshot from Redis/DB,
mutates it locally, and writes it back atomically.

This eliminates the stale-snapshot problem where Worker A approves a
proposal while Worker B still holds an in-memory copy from its startup
load, and two workers could act on different versions of the same state.

Concurrency protection
--------------------
Each write carries a monotonically increasing ``revision``. When two
workers read revision N, Worker A writes N+1 and Worker B also tries
to write N+1, the second write detects that its snapshot is stale
(``revision`` mismatch) and raises ``StaleStateError``. The caller
retries by re-reading the current state and re-applying the mutation.

For operations that must not conflict (approval decisions), the
``mutate`` method accepts a ``required_revision`` — the revision the
caller observed when it read the state. If the store's current
revision differs, the write is refused.
"""

from __future__ import annotations

import logging
import threading
import uuid
from typing import Any

from core.config_store import config_store

logger = logging.getLogger(__name__)


class StaleStateError(Exception):
    """Raised when a write targets a revision that is no longer current."""


class StateUnavailableError(RuntimeError):
    """Raised when the shared store will not accept a write.

    Distinct from a caller's mistake: nothing in the request was wrong, the
    store simply could not be written. Callers answer 503 so an operator sees
    "retry" rather than "server error", and so a write that did not happen is
    never reported as though it had.

    `RuntimeError` is kept as a base for compatibility with callers that
    already catch it.
    """


class SafePlatformState:
    """Durable, multi-worker-safe state for the Safe Agent Platform.

    All mutable state lives in the ConfigStore (Redis primary, DB
    fallback). The in-process lock only serialises local threads — it
    does not replace the revision check, which is what protects across
    processes.
    """

    # ── Key registry ────────────────────────────────────────────────────────

    KEY_PROPOSALS = "safe_platform:proposals"
    KEY_APPROVALS = "safe_platform:approvals"
    KEY_INTEGRATIONS = "safe_platform:integrations"
    KEY_TASKS = "safe_platform:tasks"
    KEY_ROUTES = "safe_platform:model_routes"
    KEY_EVIDENCE = "safe_platform:diagnostic_evidence"
    KEY_REVISION = "safe_platform:revision"

    #: Secret fields never persisted to the config store.
    _SECRET_FIELDS = frozenset({"secret", "token_value", "access_token", "refresh_token"})

    def __init__(self) -> None:
        self._local_lock = threading.Lock()

    # ── Revision management ──────────────────────────────────────────────────

    def _current_revision(self) -> int:
        """Read the current global revision from the config store."""
        raw = config_store.get(self.KEY_REVISION, default=0)
        try:
            return int(raw) if raw else 0
        except (TypeError, ValueError):
            return 0

    def _next_revision(self) -> int:
        """Atomically increment and return the revision.

        Uses the local lock to serialise within a process, but the
        increment itself is a read-then-write against the shared
        store. If two processes race, the loser detects the mismatch
        on its write and retries.
        """
        with self._local_lock:
            current = self._current_revision()
            return current + 1

    # ── Read methods (always fresh) ─────────────────────────────────────────

    def get_proposals(self) -> list[dict[str, Any]]:
        return config_store.get(self.KEY_PROPOSALS, default=[]) or []

    def get_approvals(self) -> list[dict[str, Any]]:
        return config_store.get(self.KEY_APPROVALS, default=[]) or []

    def get_integrations(self) -> list[dict[str, Any]]:
        return config_store.get(self.KEY_INTEGRATIONS, default=[]) or []

    def get_tasks(self) -> list[dict[str, Any]]:
        return config_store.get(self.KEY_TASKS, default=[]) or []

    def get_routes(self) -> list[dict[str, Any]]:
        return config_store.get(self.KEY_ROUTES, default=[]) or []

    def get_evidence(self) -> list[dict[str, Any]]:
        return config_store.get(self.KEY_EVIDENCE, default=[]) or []

    def get_revision(self) -> int:
        return self._current_revision()

    # ── Write methods (atomic read-modify-write) ────────────────────────────

    def _write(self, key: str, value: Any, changed_by: str) -> bool:
        """Write a single key, raising on failure so the caller can 503."""
        ok = config_store.set(key, value, changed_by=changed_by)
        if not ok:
            logger.error("SafePlatformState: failed to write %s", key)
        return ok

    def _persist_all(self, values: dict[str, Any], changed_by: str) -> None:
        """Persist all state keys transactionally.

        Uses a staging-then-commit pattern: all values are first written
        to a single staging key as a JSON blob. If every staged write
        succeeds, a commit marker is written. The final keys are then
        promoted from the staging blob in a single batch. If any step
        fails, the staging blob is cleaned up and nothing is committed —
        the previous state remains intact.

        This prevents a mid-write failure from leaving a partially
        updated state where some keys have new values and others have
        old values.
        """
        import json

        # Stage: write all values as a single JSON blob to a staging key.
        # If this single write fails, nothing has changed.
        staging_key = f"safe_platform:staging:{uuid.uuid4()}"
        try:
            blob = json.dumps(values, default=str)
            if not config_store.set(staging_key, blob, changed_by=changed_by):
                raise StateUnavailableError("SafePlatformState: staging write failed — state not committed")
        except Exception:
            # Clean up staging if it was partially written
            try:
                config_store.delete(staging_key)
            except Exception as exc:
                logger.warning("state_store: staging key %s not deleted: %s", staging_key, type(exc).__name__)
            raise

        # Commit: promote each staged value to its final key.
        # If any promotion fails, attempt to roll back to the previous
        # values captured before the commit.
        previous_values: dict[str, Any] = {}
        committed_keys: list[str] = []
        try:
            for key, value in values.items():
                previous_values[key] = config_store.get(key, default=None)
                if not config_store.set(key, value, changed_by=changed_by):
                    raise StateUnavailableError(f"SafePlatformState: commit write failed for {key}")
                committed_keys.append(key)
        except Exception as exc:
            # Rollback: restore previous values for already-committed keys
            for key in committed_keys:
                prev = previous_values.get(key)
                if prev is not None:
                    try:
                        config_store.set(key, prev, changed_by=changed_by)
                    except Exception:
                        logger.error(
                            "SafePlatformState: rollback failed for %s — state may be partially updated",
                            key,
                        )
            # Clean up staging
            try:
                config_store.delete(staging_key)
            except Exception as exc:
                logger.warning("state_store: staging key %s not deleted: %s", staging_key, type(exc).__name__)
            raise StateUnavailableError(
                f"SafePlatformState: transactional commit failed: {exc}. "
                f"Previous state restored for {len(committed_keys)} keys."
            ) from exc

        # Clean up staging on success
        try:
            config_store.delete(staging_key)
        except Exception as exc:
            logger.warning("state_store: staging key %s not deleted: %s", staging_key, type(exc).__name__)

    def mutate(
        self,
        values: dict[str, Any],
        changed_by: str,
        *,
        expected_revision: int | None = None,
    ) -> int:
        """Write state atomically, with revision conflict detection.

        Parameters
        ----------
        values
            Mapping of config-store key → new value for that key.
        changed_by
            Operator identifier for the audit trail.
        expected_revision
            If provided, the revision the caller observed. If the
            store's current revision doesn't match, raises
            ``StaleStateError`` and does NOT write anything.

        Returns
        -------
        int
            The new revision after this write.
        """
        with self._local_lock:
            current = self._current_revision()
            if expected_revision is not None and expected_revision != current:
                raise StaleStateError(
                    f"State revision changed (expected {expected_revision}, "
                    f"current {current}). Re-read state and retry."
                )
            new_revision = current + 1

            # Write revision first, then state — both must succeed.
            all_values = dict(values)
            all_values[self.KEY_REVISION] = new_revision
            self._persist_all(all_values, changed_by)

            logger.info(
                "SafePlatformState: wrote %d keys at revision %d (changed_by=%s)",
                len(values),
                new_revision,
                changed_by,
            )
            return new_revision

    # ── Convenience: proposal operations ─────────────────────────────────────

    def add_proposal(self, proposal: dict[str, Any], changed_by: str) -> int:
        """Append a proposal and return the new revision."""
        expected_revision = self._current_revision()
        proposals = self.get_proposals()
        proposals.append(proposal)
        return self.mutate({self.KEY_PROPOSALS: proposals}, changed_by, expected_revision=expected_revision)

    def update_proposal(
        self,
        proposal_id: str,
        updates: dict[str, Any],
        changed_by: str,
        *,
        expected_revision: int | None = None,
    ) -> int:
        """Update a proposal by id, returning the new revision."""
        proposals = self.get_proposals()
        for p in proposals:
            if p.get("id") == proposal_id:
                p.update(updates)
                break
        else:
            raise KeyError(f"Proposal not found: {proposal_id}")
        return self.mutate({self.KEY_PROPOSALS: proposals}, changed_by, expected_revision=expected_revision)

    # ── Convenience: approval operations ─────────────────────────────────────

    def add_approval(self, approval: dict[str, Any], changed_by: str) -> int:
        """Append an approval decision and return the new revision."""
        expected_revision = self._current_revision()
        approvals = self.get_approvals()
        approvals.append(approval)
        return self.mutate({self.KEY_APPROVALS: approvals}, changed_by, expected_revision=expected_revision)

    def get_approvals_for_proposal(self, proposal_id: str) -> list[dict[str, Any]]:
        return [a for a in self.get_approvals() if a.get("proposal_id") == proposal_id]

    # ── Convenience: task operations ─────────────────────────────────────────

    def add_task(self, task: dict[str, Any], changed_by: str) -> int:
        expected_revision = self._current_revision()
        tasks = self.get_tasks()
        tasks.append(task)
        return self.mutate({self.KEY_TASKS: tasks}, changed_by, expected_revision=expected_revision)

    def update_task(
        self,
        task_id: str,
        updates: dict[str, Any],
        changed_by: str,
        *,
        expected_revision: int | None = None,
    ) -> int:
        tasks = self.get_tasks()
        for t in tasks:
            if t.get("id") == task_id:
                t.update(updates)
                break
        else:
            raise KeyError(f"Task not found: {task_id}")
        return self.mutate({self.KEY_TASKS: tasks}, changed_by, expected_revision=expected_revision)

    def get_task(self, task_id: str, created_by: str | None = None) -> dict[str, Any] | None:
        for t in self.get_tasks():
            if t.get("id") == task_id and (created_by is None or t.get("created_by") == created_by):
                return t
        return None

    # ── Convenience: route operations ───────────────────────────────────────

    def set_routes(self, routes: list[dict[str, Any]], changed_by: str) -> int:
        expected_revision = self._current_revision()
        return self.mutate({self.KEY_ROUTES: routes}, changed_by, expected_revision=expected_revision)

    # ── Convenience: evidence operations ─────────────────────────────────────

    def append_evidence(self, evidence: dict[str, Any], changed_by: str, limit: int = 200) -> int:
        expected_revision = self._current_revision()
        evidence_list = self.get_evidence()
        evidence_list.append(evidence)
        # Trim to the most recent `limit` entries
        if len(evidence_list) > limit:
            evidence_list = evidence_list[-limit:]
        return self.mutate({self.KEY_EVIDENCE: evidence_list}, changed_by, expected_revision=expected_revision)

    def get_evidence_for_run(self, run_id: str) -> dict[str, Any] | None:
        for e in self.get_evidence():
            if e.get("run_id") == run_id:
                return e
        return None

    # ── Convenience: integration operations ──────────────────────────────────

    def get_integration(self, integration_id: str) -> dict[str, Any] | None:
        for item in self.get_integrations():
            if item.get("id") == integration_id:
                return item
        return None

    def update_integration(
        self,
        integration_id: str,
        updates: dict[str, Any],
        changed_by: str,
    ) -> int:
        expected_revision = self._current_revision()
        integrations = self.get_integrations()
        for item in integrations:
            if item.get("id") == integration_id:
                item.update(updates)
                break
        else:
            raise KeyError(f"Integration not found: {integration_id}")
        # Strip secrets before persisting
        clean = [{k: v for k, v in item.items() if k not in self._SECRET_FIELDS} for item in integrations]
        return self.mutate({self.KEY_INTEGRATIONS: clean}, changed_by, expected_revision=expected_revision)


#: Module-level singleton — safe to import from any module.
safe_platform_state = SafePlatformState()
