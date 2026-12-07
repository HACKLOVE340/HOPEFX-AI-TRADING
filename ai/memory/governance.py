# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""§16: the operator's control over what the AI remembers.

Review, correction, deletion, and the approval a fact needs before it becomes
long-term.

## Deletion reports what it could not reach

This is the one thing in the module that can be wrong in a way nobody notices.
A `forget()` that clears the in-process tiers and leaves the durable rows
returns success, prints a reassuring count, and has deleted nothing that
survives a restart — the operator was told their data was gone.

`SqlMemoryBackend` has `write` and `read` but no operator-scoped `delete`, so
this is not hypothetical: department memory cannot honestly claim an operator
was erased. Operator-tier memory now has its own delete-capable backend; this
module checks both stores separately. A backend it cannot clear makes `complete`
false, because **an incomplete deletion reported as complete is worse than a
deletion that failed loudly.**

## Correction is not overwriting

`correct()` keeps `corrected_from` and `corrected_by`. Silently replacing a
value loses the fact that the AI once believed something else, which is exactly
what somebody auditing a wrong decision needs to find.

## Long-term needs an approval

The staged note on this capability read "durable storage exists; approval
governance does not" — which means "long-term" was a synonym for "everything,
for ever". A proposal sits in `pending_long_term` until somebody approves it,
and the approver's name is stored with it.
"""

from __future__ import annotations

import logging
import threading
import uuid
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from ai.memory import graph, store, tiers

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()

#: operator -> proposal id -> proposal, awaiting approval.
_PENDING: dict[str, dict[str, dict[str, Any]]] = {}


@dataclass(frozen=True)
class ForgetResult:
    """What a deletion actually managed to remove."""

    operator: str
    #: Entries dropped from the tiered stores.
    removed: int = 0
    #: Edges dropped from the knowledge graph.
    edges: int = 0
    #: Rows the durable backend reported deleting. Zero with no backend.
    durable_rows: int = 0
    #: Stores that could not be cleared, and why. Empty means everything was.
    unreachable: tuple[str, ...] = field(default_factory=tuple)

    @property
    def complete(self) -> bool:
        """True only when nothing was left behind.

        A property rather than a stored flag so it cannot be set to True beside
        a non-empty `unreachable` — the two would then disagree, and a caller
        reading only the flag would report a clean deletion.
        """
        return not self.unreachable

    def as_dict(self) -> dict[str, Any]:
        return {
            "operator": self.operator,
            "removed": self.removed,
            "edges": self.edges,
            "durable_rows": self.durable_rows,
            "complete": self.complete,
            "unreachable": list(self.unreachable),
        }


def forget(*, operator: str) -> ForgetResult:
    """Delete everything remembered about one operator, and say what remains."""
    removed = tiers.forget_operator(operator)
    edges = graph.forget_operator(operator)

    with _LOCK:
        _PENDING.pop(operator, None)

    durable_rows = 0
    unreachable: list[str] = []

    operator_backend = tiers.current_backend()
    if operator_backend is not None:
        try:
            durable_rows += int(operator_backend.delete_operator(operator=operator) or 0)
        except Exception:
            logger.exception("ai.memory: durable operator-memory delete failed for %s", operator)
            unreachable.append(
                "The durable operator-memory backend refused the delete; retained "
                "session/project/episodic/long-term rows may still be on disk."
            )

    # Department memory is a separate store keyed by department. Keep its
    # existing honesty check: it may contain operator-derived observations but
    # cannot currently express an operator-scoped delete.
    backend = store.current_backend()
    if backend is not None:
        deleter = getattr(backend, "delete", None)
        if not callable(deleter):
            # `SqlMemoryBackend` is deliberately in this branch. Its table is
            # keyed by DEPARTMENT and has no operator column, so an
            # operator-scoped delete is not expressible against it without a
            # migration — and a `delete(operator=...)` that quietly matched
            # nothing and returned 0 would be worse than none: it would make
            # this result complete while deleting nothing. Saying so is the
            # honest answer, and it is the whole reason this field exists.
            unreachable.append(
                "The durable department-memory store cannot be deleted by operator: it is keyed "
                "by department and has no operator column, so anything it recorded about this "
                "operator is still on disk and will return after a restart."
            )
        else:
            try:
                durable_rows += int(deleter(operator=operator) or 0)
            except Exception as exc:
                logger.exception("ai.memory: durable delete failed for %s", operator)
                unreachable.append(f"The durable memory backend refused the delete: {exc}")

    return ForgetResult(
        operator=operator,
        removed=removed,
        edges=edges,
        durable_rows=durable_rows,
        unreachable=tuple(unreachable),
    )


def review(*, operator: str) -> dict[str, Any]:
    """Everything remembered about one operator, by tier.

    Scoped to the operator asked about and nothing wider. "Review" that showed a
    subset would not be review, and one that showed somebody else's would be the
    leak this platform has already shipped once.
    """
    by_tier = tiers.recall_all(operator=operator)
    return {
        "operator": operator,
        "tiers": {tier: rows for tier, rows in by_tier.items()},
        "total": sum(len(rows) for rows in by_tier.values()),
        "graph_edges": graph.edge_count(operator),
        "pending_long_term": len(pending_long_term(operator=operator)),
    }


def correct(
    entry_id: str,
    *,
    operator: str,
    value: Any,
    by: str,
    require_durable: bool = False,
) -> dict[str, Any] | None:
    """Replace a remembered value, keeping that it was replaced.

    Returns None when the entry is not this operator's — the same answer as
    "no such entry", deliberately, so an id cannot be used to discover which
    entries exist for somebody else.
    """
    entry = tiers.find(entry_id, operator=operator)
    if entry is None:
        return None

    # Validate raw metadata and value before changing any retained state.
    tiers._scan_for_secrets({"value": value, "corrected_by": by})
    previous = entry.get("value")
    entry["corrected_from"] = previous
    entry["corrected_by"] = by
    entry["corrected_at"] = datetime.now(UTC).isoformat()
    entry["value"] = value
    tiers._replace_entry(entry, require_durable=require_durable)
    return deepcopy(entry)


def propose_long_term(
    *,
    operator: str,
    kind: str,
    value: Any,
    source: str,
    require_durable: bool = False,
    workspace_id: str | None = None,
    channel: str = tiers.DEFAULT_CHANNEL,
) -> dict[str, Any]:
    """Ask for a fact to be kept permanently. It is not kept until approved.

    The proposal records the workspace and channel it was made in, and the
    approval writes the fact back into that same workspace. Without this an
    approved fact from a second workspace landed in the operator's default one
    (BOPS row 7 / domain 29).
    """
    if not operator.strip() or not kind.strip() or not source.strip():
        raise ValueError("a proposal requires operator, kind and source")
    if workspace_id is not None and not workspace_id.strip():
        raise ValueError("workspace_id cannot be blank; a blank scope is a shared one")
    if not channel.strip():
        raise ValueError("a proposal is attributed to a channel")
    tiers._scan_for_secrets(
        {
            "operator": operator,
            "kind": kind,
            "value": value,
            "source": source,
            "workspace_id": workspace_id,
            "channel": channel,
        }
    )
    proposal = {
        "id": f"p{uuid.uuid4().hex}",
        "operator": operator,
        "kind": kind,
        "value": value,
        "source": source,
        "workspace_id": workspace_id or operator,
        "channel": channel.strip(),
        "proposed_at": datetime.now(UTC).isoformat(),
    }
    backend = tiers.current_backend()
    if backend is not None:
        writer = getattr(backend, "write_proposal", None)
        if not callable(writer):
            raise RuntimeError("durable memory backend cannot persist long-term proposals")
        try:
            acknowledged = writer(deepcopy(proposal))
        except Exception as exc:
            if require_durable:
                raise tiers.MemoryPersistenceUnavailable("long-term proposal persistence failed.") from exc
            raise
        if acknowledged is not True:
            raise tiers.MemoryPersistenceUnavailable("long-term proposal persistence was not acknowledged.")
    elif require_durable:
        raise tiers.MemoryPersistenceUnavailable("long-term proposals require a durable backend.")

    with _LOCK:
        _PENDING.setdefault(operator, {})[proposal["id"]] = deepcopy(proposal)
    return deepcopy(proposal)


def approve_long_term(proposal_id: str, *, by: str, require_durable: bool = False) -> bool:
    """Approve a proposal. False when there was nothing pending to approve.

    Approving twice returns False rather than storing the fact twice: the
    second call is usually a retry, not a second decision.
    """
    backend = tiers.current_backend()
    approved_at = datetime.now(UTC).isoformat()
    if backend is not None:
        approver = getattr(backend, "approve_proposal", None)
        if not callable(approver):
            raise RuntimeError("durable memory backend cannot approve long-term proposals")
        try:
            entry = approver(
                proposal_id=proposal_id,
                operator=by,
                approved_at=approved_at,
            )
        except Exception as exc:
            if require_durable:
                raise tiers.MemoryPersistenceUnavailable("long-term approval failed.") from exc
            raise
        if entry is None:
            with _LOCK:
                _PENDING.get(by, {}).pop(proposal_id, None)
            return False
        with _LOCK:
            _PENDING.get(by, {}).pop(proposal_id, None)
        tiers._cache_entry(entry)
        return True

    if require_durable:
        raise tiers.MemoryPersistenceUnavailable("long-term approval requires a durable backend.")

    # In-memory fallback for database-free development.
    # Keep lookup, storage and removal under one lock so concurrent retries
    # cannot store duplicates. A failed write leaves the proposal available.
    with _LOCK:
        proposals = _PENDING.get(by, {})
        proposal = proposals.get(proposal_id)
        if proposal is None:
            return False
        tiers._remember_approved_long_term(
            operator=by,
            kind=proposal["kind"],
            value=proposal["value"],
            source=proposal["source"],
            approved_by=by,
            approved_at=approved_at,
            workspace_id=proposal.get("workspace_id") or by,
            channel=proposal.get("channel") or tiers.DEFAULT_CHANNEL,
        )
        del proposals[proposal_id]
    return True


def reject_long_term(proposal_id: str, *, by: str) -> bool:
    """Decline only the caller's proposal, without revealing other owners."""
    durable_rejected = False
    backend = tiers.current_backend()
    if backend is not None:
        rejecter = getattr(backend, "reject_proposal", None)
        if not callable(rejecter):
            raise RuntimeError("durable memory backend cannot reject long-term proposals")
        durable_rejected = bool(rejecter(proposal_id=proposal_id, operator=by))

    with _LOCK:
        proposal = _PENDING.get(by, {}).pop(proposal_id, None)
    rejected = durable_rejected if backend is not None else proposal is not None
    if rejected:
        logger.info("ai.memory: long-term proposal %s rejected by %s", proposal_id, by)
        return True
    return False


def pending_long_term(*, operator: str) -> list[dict[str, Any]]:
    with _LOCK:
        local = deepcopy(list(_PENDING.get(operator, {}).values()))

    by_id = {proposal["id"]: proposal for proposal in local}
    backend = tiers.current_backend()
    if backend is not None:
        reader = getattr(backend, "read_proposals", None)
        if not callable(reader):
            raise RuntimeError("durable memory backend cannot read long-term proposals")
        # Successful proposal writes are durable before entering _PENDING.
        # Another worker may already have approved/rejected/deleted them.
        by_id = {proposal["id"]: proposal for proposal in reader(operator=operator)}
    return deepcopy(sorted(by_id.values(), key=lambda p: p["proposed_at"], reverse=True))


def reset_for_testing() -> None:
    with _LOCK:
        _PENDING.clear()


__all__ = [
    "ForgetResult",
    "approve_long_term",
    "correct",
    "forget",
    "pending_long_term",
    "propose_long_term",
    "reject_long_term",
    "reset_for_testing",
    "review",
]
