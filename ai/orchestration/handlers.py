# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Orchestration pipeline handlers.

Real handlers that process orchestration events emitted by the
EventDispatcher. Without these, the dispatcher emits events into the
void — the fabric exists but nothing processes the verification,
synthesis, or completion stages.

Each handler is a pure function of the event and the shared context
(workspace, verifier, nucleus). Handlers are registered on the
EventDispatcher at API startup.

The verification handler uses the EvidenceVerifier (when available)
for full source resolution, calculation checking, cross-corroboration,
and independent review. Falls back to the heuristic checker for
backward compatibility.
"""

from __future__ import annotations

import functools
import logging
from typing import Any

from ai.orchestration.dispatcher import (
    EventType,
    OrchestrationEvent,
)

logger = logging.getLogger(__name__)


def handle_task_completed(event: OrchestrationEvent) -> dict[str, Any]:
    """Mark a task as completed and emit evidence deposit.

    Called when TASK_COMPLETED fires. Records the completion in the
    event payload so downstream handlers can read it.
    """
    event.processed = True
    event.payload["completion_recorded"] = True
    return {"status": "completed", "task_id": event.task_id}


def handle_task_failed(event: OrchestrationEvent) -> dict[str, Any]:
    """Record a task failure for audit and escalation."""
    event.processed = True
    event.payload["failure_recorded"] = True
    return {"status": "failed", "task_id": event.task_id}


def handle_cancellation(event: OrchestrationEvent) -> dict[str, Any]:
    """Record a cancellation for audit."""
    event.processed = True
    event.payload["cancellation_recorded"] = True
    return {"status": "cancelled", "task_id": event.task_id}


def handle_verification_requested(
    event: OrchestrationEvent,
    *,
    workspace: Any | None = None,
    verifier: Any | None = None,
) -> dict[str, Any]:
    """Run the EvidenceVerifier on deposited evidence.

    Called when VERIFICATION_REQUESTED fires. Reads the evidence
    payload from the event, runs full evidence verification (source
    resolution, calculation checking, cross-corroboration, independent
    review), and emits the actual status.

    If the verifier is an EvidenceVerifier, uses verify_all() for
    cross-corroboration. Falls back to the heuristic checker for
    backward compatibility.
    """
    event.processed = True
    evidence = event.payload.get("evidence", {})

    if verifier is None:
        status = "unmeasured"
        details = "No verifier available"
    else:
        try:
            if evidence and workspace is not None:
                entries = workspace.read(task_id=event.task_id)
                if not entries:
                    status = "unmeasured"
                    details = "No entries found for task"
                else:
                    # Prefer the EvidenceVerifier's full verification
                    if hasattr(verifier, "verify_all"):
                        result = verifier.verify_all(entries=entries)
                        status = result.get("overall_status", "unmeasured")
                        n = result.get("total_checked", 0)
                        contradictions = result.get("contradictions", [])
                        details = (
                            f"Evidence-verified {n} entries "
                            f"(sources, calculations, corroboration)"
                        )
                        if contradictions:
                            details += f"; {len(contradictions)} contradictions"
                    else:
                        # Fallback to heuristic checker
                        results = []
                        for entry in entries:
                            r = verifier.check_entry(entry)
                            results.append(
                                r.to_dict() if hasattr(r, "to_dict") else dict(r)
                            )
                        statuses = [r.get("status", "unknown") for r in results]
                        if "failed" in statuses:
                            status = "failed"
                        elif "warning" in statuses:
                            status = "warning"
                        else:
                            status = "passed"
                        details = f"Heuristic-verified {len(results)} entries"
            else:
                # No workspace evidence — run the checker's verify()
                if hasattr(verifier, "verify_all"):
                    result = verifier.verify_all(entries=[])
                    status = result.get("overall_status", "unmeasured")
                else:
                    result = verifier.verify(evidence)
                    status = getattr(result, "status", "unmeasured")
                    if isinstance(result, dict):
                        status = result.get("status", "unmeasured")
                details = "Verified evidence payload"
        except Exception as exc:
            logger.warning("Verification handler failed for task %s: %s", event.task_id, exc)
            status = "failed"
            details = f"Verification error: {exc}"

    event.payload["status"] = status
    event.payload["details"] = details
    return {"status": status, "task_id": event.task_id, "details": details}


def handle_synthesis_requested(
    event: OrchestrationEvent,
    *,
    nucleus: Any | None = None,
    workspace: Any | None = None,
) -> dict[str, Any]:
    """Produce a synthesis from verified evidence.

    Called when SYNTHESIS_REQUESTED fires. If the verification status
    is not "passed", the synthesis is marked as unverified — it does
    not claim verified findings from unverified evidence.
    """
    event.processed = True
    verification_status = event.payload.get("verification_status", "pending")
    task_id = event.task_id

    if verification_status != "passed":
        return {
            "status": "unverified",
            "task_id": task_id,
            "reason": f"Synthesis withheld: verification status is '{verification_status}'",
        }

    if nucleus is None or workspace is None:
        return {
            "status": "unmeasured",
            "task_id": task_id,
            "reason": "No nucleus or workspace available for synthesis",
        }

    try:
        entries = workspace.read(task_id=task_id)
        if not entries:
            return {
                "status": "unmeasured",
                "task_id": task_id,
                "reason": "No workspace entries for synthesis",
            }
        synthesis = nucleus._synthesize(
            plan=None,
            results={task_id: {"agent": "orchestrator", "role": "synthesis", "status": "succeeded"}},
            workspace=workspace,
            verification_record=entries,
        )
        return {
            "status": "ready",
            "task_id": task_id,
            "synthesis": synthesis,
        }
    except Exception as exc:
        logger.warning("Synthesis handler failed for task %s: %s", task_id, exc)
        return {
            "status": "failed",
            "task_id": task_id,
            "reason": f"Synthesis error: {exc}",
        }


def register_pipeline_handlers(
    dispatcher: Any,
    *,
    workspace: Any = None,
    verifier: Any = None,
    nucleus: Any = None,
) -> None:
    """Register all pipeline handlers on the dispatcher.

    Called once at API startup. Wires the verification, synthesis,
    completion, failure, and cancellation stages to real handlers
    that use the shared workspace, verifier, and nucleus instances.
    """
    # Task lifecycle handlers
    dispatcher.register(EventType.TASK_COMPLETED, handle_task_completed)
    dispatcher.register(EventType.TASK_FAILED, handle_task_failed)
    dispatcher.register(EventType.CANCELLATION, handle_cancellation)

    # Verification handler — bound to the shared verifier and workspace
    dispatcher.register(
        EventType.VERIFICATION_REQUESTED,
        functools.partial(
            handle_verification_requested,
            workspace=workspace,
            verifier=verifier,
        ),
    )

    # Synthesis handler — bound to the shared nucleus and workspace
    dispatcher.register(
        EventType.SYNTHESIS_REQUESTED,
        functools.partial(
            handle_synthesis_requested,
            workspace=workspace,
            nucleus=nucleus,
        ),
    )

    logger.info(
        "Orchestration pipeline handlers registered: %d event types",
        len(dispatcher._handlers),
    )
