# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Single source of truth for who may do what in the AI control plane.

Every endpoint in `api/safe_agent_platform.py` and
`api/professional_control_plane.py` depended on `require_role("admin")`.
`_ROLE_RANK` in `api/auth.py` is a **minimum-rank** check
(starter 0, user 1, trader 2, admin 3, superadmin 4), so rank 3 cleared every
gate in those modules: an admin could approve a proposal, execute it, roll it
back, change the model route, and authorize, revoke or rotate an integration's
credentials.

One separation-of-duties control was already correct and is kept: an approver
cannot decide twice on the same proposal, and repairs and upgrades require two
distinct approvers. What was missing is that both of those approvers could be
admins, so two admins could together approve and execute an AI-proposed change
with no superadmin involved — the "admin overtakes superadmin" case.

Two rules close it, and they are the reason this module exists rather than each
endpoint declaring its own role inline (which is how such a matrix drifts):

  Quorum rule     a repair or upgrade needs two distinct approvers AND at least
                  one of them must be a superadmin.
  Execution rule  approval and execution are different privileges. An admin may
                  contribute an approval; only a superadmin may execute, roll
                  back, or touch credentials, models, budgets or tool risk
                  tiers — and those additionally require a 2FA-verified token,
                  because a stolen token should not reach them.

See docs/audit/plans/2026-09-05-ai-core.md Part 1B for the full matrix.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

VIEW: Final = "view"
PROPOSE: Final = "propose"
APPROVE: Final = "approve"
EXECUTE: Final = "execute"


@dataclass(frozen=True)
class Capability:
    """What a single AI control-plane action requires.

    `min_role` is the role floor. `requires_2fa` additionally demands a
    TOTP-verified token via `api.superadmin._shared.require_superadmin_2fa`.
    `quorum_needs_superadmin` applies only to approval capabilities.
    """

    tier: str
    min_role: str
    requires_2fa: bool = False
    quorum_needs_superadmin: bool = False


_VIEW = Capability(VIEW, "admin")
_PROPOSE = Capability(PROPOSE, "admin")
_SUPERADMIN = Capability(EXECUTE, "superadmin", requires_2fa=True)

# Keyed by the endpoint function's name in api/safe_agent_platform.py, so the
# mapping can be asserted against the module rather than trusted.
CAPABILITIES: Final[dict[str, Capability]] = {
    # ── read-only ─────────────────────────────────────────────────────────────
    "overview": _VIEW,
    "model_routes": _VIEW,
    "model_health": _VIEW,
    "list_supervisor_tasks": _VIEW,
    # What a second admin reads before approving a supervisor task: its prompt,
    # plan, delegation and approval digest. Only tasks awaiting review that the
    # caller may approve (not its creator or plan author); events and results
    # stay the creator's. Read-only; the approval itself is its own row.
    "list_supervisor_reviews": _VIEW,
    "get_supervisor_review": _VIEW,
    "diagnostics_graph": _VIEW,
    "diagnostics_run": _VIEW,
    "proposals": _VIEW,
    "integrations": _VIEW,
    "chat_capabilities": _VIEW,
    # The schedule inventory: which recurring tasks run, at what interval, and
    # whether they spend. A view, not a switch — it reports and cannot start,
    # stop or re-time anything, which is why the admin floor is the whole gate.
    "schedules": _VIEW,
    "ai_core_review_status": _VIEW,
    # api/ai_core.py -- the AI Core page's read surface. Read-only by
    # construction: every consequential action lives in safe_agent_platform
    # behind the rows below, and a reporting surface that could also act would
    # be a second, weaker door to the same room. `ai_core_budget` and
    # `ai_core_calls` widen their scope for a superadmin inside the handler
    # (per-operator spend, every operator's calls); the row is the floor, not
    # the ceiling.
    "ai_core_summary": _VIEW,
    "ai_core_capabilities": _VIEW,
    "ai_core_chain": _VIEW,
    "ai_core_budget": _VIEW,
    "ai_core_calls": _VIEW,
    "ai_core_cache": _VIEW,
    "ai_core_evals": _VIEW,
    # The AI Hub specification's capability registry: what the spec asks for and
    # how much is real. Reporting only, and it reports about the SYSTEM rather
    # than about any operator's data — but it stays behind _VIEW like every other
    # row here, because "which controls are not built yet" is a map of the gaps.
    "ai_core_capability_registry": _VIEW,
    # Per-capability readiness dimensions (api/ai_core.py). Reporting only, and
    # _VIEW like its sibling registry row: which capabilities are not ready is a
    # map of the gaps. Declared here so the route table has no unclassified door.
    "ai_core_capability_readiness": _VIEW,
    # §22. What the platform can measure about itself, and what it cannot.
    # Reporting only, and _VIEW like every other row here: "which probes are
    # blind" is a map of where the monitoring is not looking.
    "ai_core_telemetry": _VIEW,
    # What the platform can do, derived from its own route table. Reporting
    # only, and _VIEW like every other row: a map of the system's surface is
    # exactly the kind of reconnaissance that should need a login.
    "ai_core_app_surface": _VIEW,
    # §5. Read-only, and each is scoped to the caller's own conversation.
    "ai_core_conversation_context": _VIEW,
    "ai_core_calibration": _VIEW,
    "ai_core_depths": _VIEW,
    # §16 (api/ai_memory.py). Every route is scoped to the caller's own memory,
    # so a viewer role is the right floor: there is nothing here one operator
    # can read, correct or delete of another's.
    "memory_review": _VIEW,
    "memory_tiers": _VIEW,
    "memory_correct": _VIEW,
    "memory_pending_long_term": _VIEW,
    "memory_approve_long_term": _VIEW,
    "memory_reject_long_term": _VIEW,
    "memory_forget": _VIEW,
    # §19 (api/ai_notifications.py). Every one is scoped to the calling
    # operator's own notifications and settings, so a viewer role is the right
    # floor: there is nothing here one operator can do to another.
    "notification_inbox": _VIEW,
    "acknowledge_notification": _VIEW,
    "release_deferred_notifications": _VIEW,
    "notification_policy": _VIEW,
    "set_notification_policy": _VIEW,
    "notification_watches": _VIEW,
    "add_notification_watch": _VIEW,
    # Which models each vendor currently serves. Reporting, not acting: choosing
    # a model is `route_model`, which is superadmin + 2FA below. Admin may see
    # WHICH vendors are configured -- a boolean, never a credential.
    "ai_core_models": _VIEW,
    # The §4 department directory: which departments exist, what each may do,
    # at what risk tier, and which actions are actually implemented. Reporting
    # only — invoking an action is the tool bus, behind its own two gates.
    "ai_core_departments": _VIEW,
    # The department council: read-only readings and one synthesis. Reporting only.
    "ai_core_council": _VIEW,
    # Read-only Model Context Protocol endpoint: lists and calls only READ_ONLY,
    # approval-free department actions, each through the tool bus (ai/tools/mcp_readonly.py).
    "ai_core_mcp": _VIEW,
    # Aggregated, read-only defensive intelligence evidence for the AI Core.
    "ai_core_defensive_intelligence": _VIEW,
    "ai_core_presence": _VIEW,
    # P1-7 (api/ai_core.py): the governed-task evidence journal and the agent
    # inventory. Reporting only -- both read what already ran or what is
    # registered, and neither can start, approve or cancel anything. A
    # non-superadmin sees only their own tasks inside the handler; the row is
    # the floor, not the ceiling.
    "governed_tasks": _VIEW,
    "governed_task": _VIEW,
    "governed_agents": _VIEW,
    "generate_explanation": _PROPOSE,
    "list_review_tasks": _VIEW,
    "create_review_task": _PROPOSE,
    "decide_review_task": Capability(APPROVE, "admin"),
    # This endpoint is restricted to a fixed read-only allowlist and still
    # passes every invocation through ToolBus; it is not arbitrary execution.
    "execute_safe_tool": _PROPOSE,
    "presence_capabilities": _VIEW,
    # Governed read-only tasks (ADR 0054): the sweep runs only read-only,
    # allowlisted tools through the same two gates; a cancel is an operator
    # action on an operator-requested task, so it sits at the approve tier.
    "create_task": _PROPOSE,
    "list_tasks": _VIEW,
    "get_task": _VIEW,
    "stream_task": _VIEW,
    "cancel_task": Capability(APPROVE, "admin"),
    "catalog": _VIEW,
    # ── the device operative surface (api/devices.py) ─────────────────────────
    # Reading the inventory, the capability states and the action ledger is a VIEW:
    # it tells a reviewer what the deployment can and cannot do. Acting is EXECUTE:
    # submitting a job and cancelling one are behind superadmin + 2FA, on the same
    # reasoning that made executing an AI proposal superadmin-only — a stolen admin
    # token must not be able to start work on the platform.
    "device_inventory": _VIEW,
    "device_operative_catalog": _VIEW,
    "device_capability": _VIEW,
    "device_actions": _VIEW,
    "device_action_detail": _VIEW,
    "device_ledger_summary": _VIEW,
    "device_job_submit": _SUPERADMIN,
    "device_job_cancel": _SUPERADMIN,
    # ── geospatial: reads are admin, recording and sharing are superadmin + 2FA ──
    "geospatial_surface": _VIEW,
    "geospatial_layers": _VIEW,
    "geospatial_layer_budget": _VIEW,
    "geospatial_catalogue": _VIEW,
    "geospatial_compare": _VIEW,
    "geospatial_product": _VIEW,
    "geospatial_places": _VIEW,
    "geospatial_location": _VIEW,
    "geospatial_trajectory": _VIEW,
    "geospatial_watches": _VIEW,
    "geospatial_shares": _VIEW,
    "geospatial_evidence": _VIEW,
    "geospatial_record_observation": _SUPERADMIN,
    "geospatial_watch_create": _SUPERADMIN,
    "geospatial_watch_evaluate": _SUPERADMIN,
    "geospatial_share_create": _SUPERADMIN,
    "geospatial_share_revoke": _SUPERADMIN,
    "geospatial_follow_start": _SUPERADMIN,
    "geospatial_follow_stop": _SUPERADMIN,
    "submit": _PROPOSE,
    "get_job": _VIEW,
    "cancel": Capability(APPROVE, "admin"),
    # ── propose / plan: an admin may ask, and may not act ─────────────────────
    # Pure evaluation of a multi-agent disagreement: returns side_effects "none"
    # and writes nothing, so it sits at the read tier, not the propose tier.
    # A POST, but it computes and writes nothing: the same read-only register as
    # the conflict it sits beside, and gated by the same admin dependency.
    "explain_trade_argument": _VIEW,
    "resolve_supervisor_conflict": _VIEW,
    "create_supervisor_task": _PROPOSE,
    "cancel_supervisor_task": _PROPOSE,
    "plan_supervisor_task": _PROPOSE,
    "delegate_supervisor_task": _PROPOSE,
    "request_external_research": _PROPOSE,
    "run_diagnostics": _PROPOSE,
    "create_proposal": _PROPOSE,
    "propose_upgrade": _PROPOSE,
    "create_proposal_checkpoint": _PROPOSE,
    "validate_proposal": _PROPOSE,
    # Running the eval suite is how evidence for a promotion is produced, so an
    # admin may ask for it — the same tier as run_diagnostics and
    # request_external_research, which also spend. Promotion itself remains
    # superadmin + 2FA below; producing evidence and acting on it are separate
    # privileges. The spend is bounded by the budget ceiling and the velocity
    # brake like any other model call.
    "run_evals": _PROPOSE,
    # Reading a camera frame is a paid model call, so it sits where the other
    # paid, operator-triggered actions do. It is READING only: the handler
    # returns a description and the contract in `ai/vision/detect.py` forbids
    # recommending or placing anything, so it never reaches the execute tier.
    "vision_interpret": _PROPOSE,
    # Concurrent generation. Each job is a paid model call, so it sits at the
    # same tier as the other paid, operator-triggered actions. Reading job state
    # and cancelling a job you started are strictly weaker than starting one.
    "submit_generation": _PROPOSE,
    "list_generations": _VIEW,
    "cancel_generation": _PROPOSE,
    # ── approval: an admin may contribute one; a repair needs a superadmin ────
    "approve_supervisor_task": Capability(APPROVE, "admin"),
    "decide_approval": Capability(APPROVE, "admin", quorum_needs_superadmin=True),
    # ── consequential: superadmin, with 2FA ──────────────────────────────────
    "execute_supervisor_task": _SUPERADMIN,
    "execute_proposal": _SUPERADMIN,
    "rollback_proposal": _SUPERADMIN,
    "route_model": _SUPERADMIN,
    "integration_action": _SUPERADMIN,
}

#: Kinds whose approval quorum must include at least one superadmin.
QUORUM_NEEDS_SUPERADMIN_KINDS: Final[frozenset[str]] = frozenset({"repair", "upgrade"})

#: The exact role set each tier admits. Asserted in tests against the resolved
#: FastAPI dependencies, so a future role ranked above admin cannot silently
#: inherit the AI control plane the way `require_role` alone would allow.
ROLES_ADMITTED: Final[dict[str, frozenset[str]]] = {
    VIEW: frozenset({"admin", "superadmin"}),
    PROPOSE: frozenset({"admin", "superadmin"}),
    APPROVE: frozenset({"admin", "superadmin"}),
    EXECUTE: frozenset({"superadmin"}),
}


@dataclass(frozen=True)
class QuorumVerdict:
    """Whether a set of decisions clears the approval bar, and why not if it does not.

    `reason` is always populated. An approver looking at a screen that says
    "not yet" and nothing else cannot tell whether they are waiting for another
    person or for a different kind of person.
    """

    met: bool
    reason: str
    distinct_approvers: int
    required: int
    has_superadmin: bool
    needs_superadmin: bool


def quorum(
    decisions: Sequence[Mapping[str, Any]],
    *,
    kind: str,
    required: int = 2,
) -> QuorumVerdict:
    """Whether `decisions` approve something of `kind`.

    Each decision is `{"approver": str, "approver_role": str, "decision": str}`.
    Only `approve` decisions count, and each approver counts once however many
    times they appear.

    This rule lived inline in `api/safe_agent_platform.py:decide_approval` and
    nowhere else, so the queue that AI-authored code patches actually pass —
    `api/security/fixes.py:approve_fix` — required a single admin. One
    definition, called from both, is the difference between a rule and a
    convention.

    Lives in this module, which is inside `ai/vault/protected.py`'s floor: the
    rule that decides what the AI may change must not itself be something the
    AI can propose to change.
    """
    approvals = [d for d in decisions if d.get("decision") == "approve"]
    approvers = {str(d.get("approver", "")) for d in approvals if str(d.get("approver", "")).strip()}
    has_superadmin = any(d.get("approver_role") == "superadmin" for d in approvals)
    needs_superadmin = kind in QUORUM_NEEDS_SUPERADMIN_KINDS

    if len(approvers) < required:
        return QuorumVerdict(
            met=False,
            reason=f"{len(approvers)} of {required} distinct approvers so far",
            distinct_approvers=len(approvers),
            required=required,
            has_superadmin=has_superadmin,
            needs_superadmin=needs_superadmin,
        )
    if needs_superadmin and not has_superadmin:
        return QuorumVerdict(
            met=False,
            reason=(
                f"a {kind} needs at least one superadmin among its approvers; "
                "two admins approving between them is the overtake case this rule closes"
            ),
            distinct_approvers=len(approvers),
            required=required,
            has_superadmin=False,
            needs_superadmin=True,
        )
    return QuorumVerdict(
        met=True,
        reason=f"{len(approvers)} distinct approvers" + (", including a superadmin" if has_superadmin else ""),
        distinct_approvers=len(approvers),
        required=required,
        has_superadmin=has_superadmin,
        needs_superadmin=needs_superadmin,
    )


def capability_for(endpoint_name: str) -> Capability | None:
    """The capability for an endpoint, or None when it is not classified.

    Callers must treat None as a refusal, not as permission: an endpoint added
    without a row here has no declared authorization, and defaulting it open is
    how the original defect arrived.
    """
    return CAPABILITIES.get(endpoint_name)


__all__ = [
    "APPROVE",
    "CAPABILITIES",
    "EXECUTE",
    "PROPOSE",
    "QUORUM_NEEDS_SUPERADMIN_KINDS",
    "ROLES_ADMITTED",
    "VIEW",
    "Capability",
    "QuorumVerdict",
    "capability_for",
    "quorum",
]
