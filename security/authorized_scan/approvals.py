# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Two-person approval for scan runs.

Three rules, and each one closes a hole the others leave open:

**The requester cannot approve their own request.** Without it, "two-person
approval" is a rubber stamp: one compromised superadmin session could authorise
its own scan. The comparison is on the actor id, so two sessions held by the
same human do not satisfy it either.

**Approvals expire.** An approval is a judgement about *now* — that this host is
in scope, that this is a reasonable moment to scan it. An approval granted in
March should not authorise a scan in September, after the host has been
re-purposed or handed to a customer. Short-lived by default (one hour).

**Approvals are single-use.** One approval authorises exactly one run. If an
approval could be replayed, the check "was this approved?" degrades into "has
this ever been approved?", and the approval stops being a decision about a
specific scan. Consumption is persisted *before* any network traffic (see
``runner.run_scan``), so a crashed run does not leave a re-usable approval
behind.

States: ``pending`` → ``approved`` → ``consumed``, or ``expired`` / ``rejected``.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, cast

UTC = timezone.utc

#: How long an approval stays valid. Deliberately short.
DEFAULT_TTL_S = 3_600
MAX_TTL_S = 24 * 3_600

ApprovalRecord = dict[str, Any]


class ApprovalError(Exception):
    """An approval is missing, expired, already used, or self-approved."""


def _now() -> datetime:
    return datetime.now(UTC)


def _parse(moment: Any) -> datetime | None:
    if isinstance(moment, datetime):
        return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)
    if not moment:
        return None
    try:
        parsed = datetime.fromisoformat(str(moment))
        return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
    except (TypeError, ValueError):
        return None


def request_approval(
    store: Any,
    *,
    host: str,
    checks: list[str],
    requester: str,
    note: str = "",
    ttl_s: int = DEFAULT_TTL_S,
) -> ApprovalRecord:
    """Create a ``pending`` approval. It authorises nothing on its own."""
    ttl = max(60, min(int(ttl_s), MAX_TTL_S))
    now = _now()
    record = {
        "id": str(uuid.uuid4()),
        "host": host,
        "checks": list(checks),
        "state": "pending",
        "requested_by": requester,
        "requested_at": now.isoformat(),
        "note": note,
        "expires_at": (now + timedelta(seconds=ttl)).isoformat(),
        "approved_by": None,
        "approved_at": None,
        "used_at": None,
        "used_by": None,
        "run_id": None,
    }
    rows = store.approvals()
    rows.append(record)
    store.set_approvals(rows)
    store.audit(requester, "scan_approval_requested", {"id": record["id"], "host": host, "checks": list(checks)})
    return record


def _expire_if_stale(store: Any, record: ApprovalRecord) -> ApprovalRecord:
    """Flip an approval to ``expired`` in place and persist it, if it is stale.

    Time passing is not itself an event, so nothing would ever write the
    ``expired`` state — the record would sit at ``approved`` forever and only
    the *check* would know better. Persisting it means the record and the rule
    agree, and a reader can see why a run was refused.
    """
    if record.get("state") not in ("pending", "approved"):
        return record
    expires_at = _parse(record.get("expires_at"))
    if expires_at is not None and expires_at < _now():
        record["state"] = "expired"
        rows = [r for r in store.approvals() if r.get("id") != record["id"]]
        rows.append(record)
        store.set_approvals(rows)
    return record


def get_approval(store: Any, approval_id: str) -> ApprovalRecord | None:
    for row in store.approvals():
        if row.get("id") == approval_id:
            return _expire_if_stale(store, row)
    return None


def approve(store: Any, approval_id: str, approver: str, note: str = "") -> ApprovalRecord:
    """Second-person approval. The requester cannot approve their own request."""
    record = get_approval(store, approval_id)
    if record is None:
        raise ApprovalError("Approval not found.")
    if record.get("state") != "pending":
        raise ApprovalError(f"Approval is '{record.get('state')}'; only 'pending' approvals can be approved.")
    if record.get("requested_by") == approver:
        raise ApprovalError("Two-person approval: the superadmin who requested this scan cannot approve it.")
    now = _now()
    record["state"] = "approved"
    record["approved_by"] = approver
    record["approved_at"] = now.isoformat()
    record["approval_note"] = note
    rows = [r for r in store.approvals() if r.get("id") != approval_id]
    rows.append(record)
    store.set_approvals(rows)
    store.audit(approver, "scan_approval_granted", {"id": approval_id, "host": record.get("host")})
    return record


def reject(store: Any, approval_id: str, actor: str, note: str = "") -> ApprovalRecord:
    """Explicit refusal, recorded so a request does not simply vanish."""
    record = get_approval(store, approval_id)
    if record is None:
        raise ApprovalError("Approval not found.")
    if record.get("state") != "pending":
        raise ApprovalError(f"Approval is '{record.get('state')}'; only 'pending' approvals can be rejected.")
    record["state"] = "rejected"
    record["rejected_by"] = actor
    record["rejected_at"] = _now().isoformat()
    record["rejection_note"] = note
    rows = [r for r in store.approvals() if r.get("id") != approval_id]
    rows.append(record)
    store.set_approvals(rows)
    store.audit(actor, "scan_approval_rejected", {"id": approval_id, "host": record.get("host")})
    return record


def revoke(store: Any, approval_id: str, actor: str, reason: str) -> ApprovalRecord:
    """Withdraw an approval before use and persist the revocation reason.

    A consumed approval is immutable history and cannot be made to look
    revoked after a scan has started. Database-backed stores append the
    revocation to ``approval_revocations`` in the same transaction as the
    state transition; a storage failure raises instead of falling back.
    """
    if not actor.strip() or not reason.strip():
        raise ApprovalError("Revocation requires a non-empty actor and reason.")
    try:
        record = cast(ApprovalRecord, store.revoke_approval(approval_id, actor, reason))
    except ApprovalError:
        raise
    except Exception as exc:
        raise ApprovalError(str(exc)) from exc
    store.audit(actor, "scan_approval_revoked", {"id": approval_id, "reason": reason})
    return record


def usability(record: ApprovalRecord | None) -> tuple[bool, str]:
    """``(True, "")`` when this approval may start exactly one run, else why not."""
    if record is None:
        return False, "Approval not found."
    state = record.get("state")
    if state == "pending":
        return False, "Approval is still pending; a second superadmin must approve it."
    if state == "expired":
        return False, "Approval has expired; request a new one."
    if state == "rejected":
        return False, "Approval was rejected."
    if state == "consumed":
        return False, "Approval was already used; approvals are single-use."
    if state == "revoked":
        return False, "Approval was revoked."
    if state != "approved":
        return False, f"Approval is in state '{state}'."
    expires_at = _parse(record.get("expires_at"))
    if expires_at is None:
        return False, "Approval has no readable expiry; refusing."
    if expires_at < _now():
        return False, "Approval has expired; request a new one."
    return True, ""


def consume(store: Any, approval_id: str, actor: str, run_id: str) -> ApprovalRecord:
    """Mark an approval used. Single-use: a second call refuses.

    Persisted before the scan sends its first packet, so a run that dies
    mid-flight cannot leave an approval that is still nominally valid.
    """
    record = get_approval(store, approval_id)  # persists ``expired`` if stale
    if record is None:
        raise ApprovalError("Approval not found.")
    usable, reason = usability(record)
    if not usable:
        raise ApprovalError(reason)
    # The check above is advisory: another consumer may win between it and the
    # write. The store performs the transition atomically (conditional UPDATE
    # on the database, an inter-process lock on JSON) and re-checks there, so
    # exactly one caller consumes a given approval.
    try:
        record = cast(
            ApprovalRecord,
            store.consume_approval(approval_id, actor=actor, run_id=run_id, used_at=_now(), check=usability),
        )
    except ApprovalError:
        raise
    except Exception as exc:
        raise ApprovalError(str(exc)) from exc
    store.audit(actor, "scan_approval_consumed", {"id": approval_id, "run_id": run_id})
    return record


def pending(store: Any) -> list[ApprovalRecord]:
    """Approvals waiting for a second person."""
    return [r for r in (_expire_if_stale(store, row) for row in store.approvals()) if r.get("state") == "pending"]
