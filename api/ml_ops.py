# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
api/ml_ops.py
==============
REST API endpoints for the MLOps Continuous Learning Pipeline.

Endpoints:
    GET    /api/mlops/health              — Pipeline health metrics
    GET    /api/mlops/drift               — Latest drift report
    POST   /api/mlops/retrain             — Trigger manual retraining
    GET    /api/mlops/shadow              — Shadow deployment status
    POST   /api/mlops/shadow/deploy       — Deploy model in shadow mode
    POST   /api/mlops/promote/{version}   — Promote a shadow model
"""

from __future__ import annotations

import logging
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from api.auth import TokenPayload, require_role
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from ml.shared_candidate_serving import SharedCandidateServingAdapter

# The POST routes below already required admin individually, but the GET routes
# did not — drift reports, shadow-deployment state, retrain history and
# per-version model metrics were readable without a token. Those describe the
# live model's behaviour and are the same class of secret as the model itself,
# so the guard belongs on the router rather than on the write routes only.
# The frontend's /ml-ops page is adminOnly() already; this makes it true of the
# API too.
router = APIRouter(
    prefix="/api/mlops",
    tags=["MLOps"],
    dependencies=[Depends(require_role("admin"))],
)


class ManualRetrainRequest(BaseModel):
    """Request body for triggering manual retraining."""

    reason: str = Field(default="manual", description="Reason for retraining")


class ShadowDeployRequest(BaseModel):
    """Request body for deploying a model in shadow mode."""

    version_id: str = Field(..., description="Model version to deploy in shadow")


class SharedRLCandidateApprovalRequest(BaseModel):
    """Review evidence and tenant scope for an immutable PPO activation record."""

    tenant_id: str = Field(..., min_length=1, max_length=128)
    review_references: dict[str, str]


class SharedRLCandidateRevocationRequest(BaseModel):
    tenant_id: str = Field(..., min_length=1, max_length=128)
    reason_code: str = Field(..., min_length=2, max_length=64)


class SharedRLPredictionRequest(BaseModel):
    """Exact live inputs for one non-executing 38-dimension PPO suggestion."""

    tenant_id: str = Field(..., min_length=1, max_length=128)
    technical_features: list[float] = Field(..., min_length=32, max_length=32)
    position: float
    unrealized_pnl: float
    steps_held: float
    signal: dict
    decision_id: str = Field(..., min_length=1, max_length=128)
    decision_event_id: UUID
    decision_bar_at: datetime
    preceding_source_bar_at: datetime


class SharedRLActivationRequest(BaseModel):
    """Human attestation required before a shared PPO policy can serve."""

    tenant_id: str = Field(..., min_length=1, max_length=128)
    expected_active_manifest_id: str | None = Field(default=None, min_length=64, max_length=64)
    idempotency_key: str = Field(..., min_length=8, max_length=128)
    approval_note: str = Field(..., min_length=20, max_length=2000)
    reviewed_leakage: bool
    reviewed_oos: bool
    reviewed_costs_and_risk: bool
    reviewed_live_feed: bool


class SharedRLDeactivationRequest(BaseModel):
    """Audited fail-closed request for turning off one active policy."""

    tenant_id: str = Field(..., min_length=1, max_length=128)
    expected_active_manifest_id: str = Field(..., min_length=64, max_length=64)
    idempotency_key: str = Field(..., min_length=8, max_length=128)
    approval_note: str = Field(..., min_length=20, max_length=2000)


@router.get("/health", response_model=dict)
async def mlops_health() -> dict[str, Any]:
    """Return MLOps pipeline health metrics."""
    from ml.continuous_learning import get_continuous_learning_pipeline

    pipeline = get_continuous_learning_pipeline()
    return pipeline.health()


@router.get("/drift", response_model=dict)
async def get_drift_status() -> dict[str, Any]:
    """Return the latest drift detection report."""
    from ml.continuous_learning import get_continuous_learning_pipeline

    pipeline = get_continuous_learning_pipeline()
    health = pipeline.health()
    drift = health.get("latest_drift")

    if drift is None:
        return {"status": "no_drift_data", "message": "No drift checks have run yet."}

    return drift


@router.post("/retrain", response_model=dict)
async def trigger_retraining(
    request: ManualRetrainRequest, user: TokenPayload = Depends(require_role("admin"))
) -> dict[str, Any]:
    """
    Trigger a manual retraining run.

    This bypasses the drift detection trigger and immediately starts
    the retraining pipeline. Use with caution in production.
    """
    from ml.continuous_learning import (
        DriftReport,
        DriftType,
        get_continuous_learning_pipeline,
    )
    from datetime import datetime, timezone

    pipeline = get_continuous_learning_pipeline()

    # Create a manual drift report to trigger retraining
    manual_report = DriftReport(
        timestamp=datetime.now(timezone.utc),
        drift_type=DriftType.PERFORMANCE_DRIFT,
        score=1.0,
        threshold=0.0,
        is_drifted=True,
        details={"trigger": "manual", "reason": request.reason},
    )

    try:
        version_id = await pipeline._retraining.trigger_retraining(
            drift_report=manual_report,
            model_registry=pipeline._model_registry,
            data_store=pipeline._data_store,
            event_bus=pipeline._event_bus,
        )

        if version_id:
            return {
                "status": "success",
                "version_id": version_id,
                "message": f"Retraining completed. New model: {version_id}",
            }
        else:
            return {
                "status": "skipped",
                "message": "Retraining was skipped (cooldown active or insufficient data).",
            }
    except Exception as exc:
        logger.error("Manual retraining failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/shadow", response_model=dict)
async def get_shadow_status() -> dict[str, Any]:
    """Return status of all shadow model deployments."""
    from ml.continuous_learning import get_continuous_learning_pipeline

    pipeline = get_continuous_learning_pipeline()
    results = pipeline._shadow.get_shadow_results()

    return {
        "count": len(results),
        "shadows": {k: v.to_dict() for k, v in results.items()},
    }


def _require_admin_2fa_claim(user: TokenPayload) -> TokenPayload:
    """Refuse promotion unless the token is superadmin and TOTP-verified."""
    if getattr(user, "role", None) != "superadmin":
        raise HTTPException(
            status_code=403,
            detail="Model promotion requires the superadmin role.",
        )
    if not getattr(user, "two_factor_verified", False):
        raise HTTPException(
            status_code=403,
            detail="Model promotion requires 2FA verification. Log in again with a valid TOTP code.",
        )
    return user


def require_admin_2fa(user: TokenPayload = Depends(require_role("superadmin"))) -> TokenPayload:
    """Superadmin role plus the TOTP claim for production model mutations."""
    return _require_admin_2fa_claim(user)


@router.post("/shared-rl/candidates/{candidate_manifest_id}/activate", response_model=dict)
async def activate_shared_rl_candidate(
    candidate_manifest_id: str,
    request: SharedRLActivationRequest,
    user: TokenPayload = Depends(require_admin_2fa),
) -> dict[str, Any]:
    """Activate a reviewed PPO candidate; training itself never promotes."""
    from database.connection import SessionLocal
    from ai.learning.experience_store import DurableExperienceStore
    from ml.shared_serving import ActivationConflict, ActivationReview, activate_shared_candidate

    if SessionLocal is None:
        raise HTTPException(status_code=503, detail="Learning database is unavailable")
    store = DurableExperienceStore(SessionLocal, tenant_id=request.tenant_id)
    review = ActivationReview(
        expected_active_manifest_id=request.expected_active_manifest_id,
        idempotency_key=request.idempotency_key,
        approval_note=request.approval_note,
        reviewed_leakage=request.reviewed_leakage,
        reviewed_oos=request.reviewed_oos,
        reviewed_costs_and_risk=request.reviewed_costs_and_risk,
        reviewed_live_feed=request.reviewed_live_feed,
    )
    try:
        result = activate_shared_candidate(
            store,
            candidate_manifest_id,
            actor_id=user.sub,
            review=review,
        )
    except ActivationConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Shared PPO activation failed")
        raise HTTPException(status_code=400, detail="Shared PPO candidate activation failed validation") from exc
    return {
        "status": "active",
        "candidate_manifest_id": result.active_manifest_id,
        "source_manifest_id": result.source_manifest_id,
        "symbol": result.symbol,
        "timeframe": result.timeframe,
        "revision": result.revision,
        "activation_event_id": result.activation_event_id,
        "recommendation_only": True,
    }


@router.get("/shared-rl/{tenant_id}/{symbol}/{timeframe}", response_model=dict)
async def shared_rl_serving_status(
    tenant_id: str,
    symbol: str,
    timeframe: str,
    user: TokenPayload = Depends(require_admin_2fa),
) -> dict[str, Any]:
    """Read the active shared PPO pointer for a tenant/scope (superadmin + 2FA)."""
    from database.connection import SessionLocal
    from ai.learning.experience_store import DurableExperienceStore

    if SessionLocal is None:
        raise HTTPException(status_code=503, detail="Learning database is unavailable")
    store = DurableExperienceStore(SessionLocal, tenant_id=tenant_id)
    pointer = store.get_serving_pointer(symbol.upper(), timeframe.upper())
    if pointer is None:
        return {
            "tenant_id": tenant_id,
            "symbol": symbol.upper(),
            "timeframe": timeframe.upper(),
            "serving_state": "not_serving",
            "active_manifest_id": None,
            "revision": 0,
        }
    return {
        "tenant_id": tenant_id,
        "symbol": pointer["symbol"],
        "timeframe": pointer["timeframe"],
        "serving_state": "production" if pointer["active_manifest_id"] else "not_serving",
        "active_manifest_id": pointer["active_manifest_id"],
        "activation_event_id": pointer["activation_event_id"],
        "revision": pointer["revision"],
        "updated_at": pointer["updated_at"].isoformat() if pointer["updated_at"] else None,
        "recommendation_only": True,
    }


@router.post("/shared-rl/{tenant_id}/{symbol}/{timeframe}/deactivate", response_model=dict)
async def deactivate_shared_rl_policy(
    tenant_id: str,
    symbol: str,
    timeframe: str,
    request: SharedRLDeactivationRequest,
    user: TokenPayload = Depends(require_admin_2fa),
) -> dict[str, Any]:
    """Fail closed for one active shared PPO policy, preserving its audit trail."""
    if request.tenant_id != tenant_id:
        raise HTTPException(status_code=422, detail="tenant_id in path and body must match")
    from database.connection import SessionLocal
    from ai.learning.experience_store import DurableExperienceStore
    from ml.shared_serving import ActivationConflict, deactivate_shared_policy

    if SessionLocal is None:
        raise HTTPException(status_code=503, detail="Learning database is unavailable")
    store = DurableExperienceStore(SessionLocal, tenant_id=tenant_id)
    try:
        result = deactivate_shared_policy(
            store,
            symbol,
            timeframe,
            expected_active_manifest_id=request.expected_active_manifest_id,
            actor_id=user.sub,
            idempotency_key=request.idempotency_key,
            approval_note=request.approval_note,
        )
    except ActivationConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Shared PPO deactivation failed")
        raise HTTPException(status_code=400, detail="Shared PPO deactivation failed validation") from exc
    return {
        "serving_state": "production" if result.active_manifest_id else "not_serving",
        "active_manifest_id": result.active_manifest_id,
        "deactivated_candidate_manifest_id": request.expected_active_manifest_id,
        "symbol": result.symbol,
        "timeframe": result.timeframe,
        "revision": result.revision,
        "deactivation_event_id": result.deactivation_event_id,
        "recommendation_only": True,
    }


@router.post("/promote/{version_id}", response_model=dict)
async def promote_model(
    version_id: str,
    run_id: str = Query(..., min_length=1, description="experiment-tracker run of the challenger"),
    user: TokenPayload = Depends(require_admin_2fa),
) -> dict[str, Any]:
    """
    Promote a shadow model to production.

    The model must be in shadow mode and meet all promotion criteria, and the
    caller's approval of the challenger's training run is recorded first with
    ``ExperimentStore.approve`` -- which refuses the run's own author, so a
    proposer cannot promote their own model (M-04, directive 16).
    """
    import os

    from ml.continuous_learning import get_continuous_learning_pipeline
    from ml.experiment_tracker import DEFAULT_STORE_PATH, ExperimentStore, TrackerError

    store = ExperimentStore(os.getenv("HOPEFX_EXPERIMENT_STORE") or DEFAULT_STORE_PATH)
    try:
        store.get(run_id)
    except (KeyError, TrackerError) as exc:
        raise HTTPException(status_code=404, detail=f"run {run_id!r} not found") from exc
    try:
        store.approve(run_id, str(getattr(user, "sub", "") or ""))
    except TrackerError as exc:
        raise HTTPException(status_code=403, detail=f"approval refused: {exc}") from exc
    approved_run = store.get(run_id)

    pipeline = get_continuous_learning_pipeline()

    if not pipeline._champion_challenger:
        raise HTTPException(
            status_code=503,
            detail="Champion/Challenger system not initialized.",
        )

    promoted = await pipeline._champion_challenger.promote_if_ready(
        pipeline._shadow, version_id, approved_run=approved_run
    )

    if promoted:
        return {
            "status": "success",
            "message": f"Model '{version_id}' promoted to production.",
        }
    else:
        raise HTTPException(
            status_code=400,
            detail=f"Model '{version_id}' does not meet promotion criteria.",
        )


@router.get("/retrain/history", response_model=dict)
async def get_retrain_history() -> dict[str, Any]:
    """Return the history of model retrains / promotions for the MLOps dashboard."""
    from ml.continuous_learning import get_continuous_learning_pipeline

    pipeline = get_continuous_learning_pipeline()
    health = pipeline.health()
    return {
        "history": health.get("promotion_history", []) or [],
        "retraining_state": health.get("retraining_state"),
        "can_retrain": health.get("can_retrain"),
    }


@router.get("/models/{version_id}/metrics", response_model=dict)
async def get_model_metrics(version_id: str) -> dict[str, Any]:
    """Return metrics for a specific model version (from shadow-deployment results)."""
    from ml.continuous_learning import get_continuous_learning_pipeline

    pipeline = get_continuous_learning_pipeline()
    shadows = pipeline.health().get("shadow_models", {}) or {}
    metrics = shadows.get(version_id)
    return {
        "version_id": version_id,
        "available": metrics is not None,
        "metrics": metrics or {},
    }


def _shared_rl_adapter(tenant_id: str) -> SharedCandidateServingAdapter:
    """Build a tenant-bound candidate adapter at the trainer's candidate root."""
    from ai.learning.experience_store import DurableExperienceStore
    from database.connection import SessionLocal
    from ml.shared_candidate_serving import SharedCandidateServingAdapter

    default_root = Path(__file__).resolve().parents[1] / "ml" / "saved_models" / "rl" / "candidates"
    candidate_root = Path(os.getenv("SHARED_RL_CANDIDATE_ROOT", str(default_root))).expanduser()
    store = DurableExperienceStore(SessionLocal, tenant_id=tenant_id)
    return SharedCandidateServingAdapter(store, candidate_root)


_REVIEW_REFERENCE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/#-]{0,255}$")
_REVOKE_CODE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")


@router.post("/shared-rl/candidates/{candidate_manifest_id}/approve", response_model=dict)
async def approve_shared_rl_candidate(
    candidate_manifest_id: str,
    body: SharedRLCandidateApprovalRequest,
    user: TokenPayload = Depends(require_admin_2fa),
) -> dict[str, Any]:
    """Create an immutable, review-gated suggestion-serving activation manifest."""
    from ml.shared_candidate_serving import SharedCandidateServingError

    required = {"final_oos_evidence", "baseline_comparison", "state_compatibility"}
    refs = body.review_references
    if set(refs) != required or any(
        not isinstance(value, str) or not _REVIEW_REFERENCE.fullmatch(value) for value in refs.values()
    ):
        raise HTTPException(
            status_code=422,
            detail="Supply exactly the three bounded review evidence references.",
        )
    try:
        activation = _shared_rl_adapter(body.tenant_id).approve_candidate(
            candidate_manifest_id,
            reviewer_identity={
                "user_id": user.sub,
                "role": user.role,
                "two_factor_verified": user.two_factor_verified,
            },
            review_references=refs,
        )
    except SharedCandidateServingError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except Exception as exc:
        logger.warning("shared PPO candidate approval failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="Shared PPO candidate approval is temporarily unavailable.",
        ) from None
    return {
        "status": "approved_for_suggestion_serving",
        "activation_manifest_id": activation.manifest_id,
        "candidate_manifest_id": activation.candidate_manifest_id,
        "dataset_manifest_id": activation.source_manifest_id,
        "artifact_sha256": activation.artifact_sha256,
        "observation_schema": "hopefx.shared_rl_observation.v2",
        "dimensions": 38,
        "production_registry_unchanged": True,
        "orders_submitted": False,
    }


@router.post("/shared-rl/activations/{activation_manifest_id}/predict", response_model=dict)
async def predict_shared_rl_candidate(
    activation_manifest_id: str,
    body: SharedRLPredictionRequest,
    user: TokenPayload = Depends(require_admin_2fa),
) -> dict[str, Any]:
    """Return one causally validated PPO suggestion; this route cannot place orders."""
    from ml.shared_candidate_serving import (
        LiveStateSignal,
        ManifestValidationError,
        SharedCandidateServingError,
        SignalValidationError,
    )

    try:
        adapter = _shared_rl_adapter(body.tenant_id)
        activation = adapter.load_activation(activation_manifest_id)
        signal = LiveStateSignal.from_mapping(body.signal)
        decision = adapter.store.get_event(str(body.decision_event_id))
        if (
            decision is None
            or decision.event_type != "decision"
            or decision.decision_id != body.decision_id
            or decision.dataset_id != activation.source_manifest_id
            or decision.sample_id != signal.sample_id
        ):
            raise SignalValidationError(
                "live prediction requires the exact tenant-scoped persisted decision and sample"
            )
        if (
            body.decision_bar_at.tzinfo is None
            or body.decision_bar_at.utcoffset() is None
            or body.preceding_source_bar_at.tzinfo is None
            or body.preceding_source_bar_at.utcoffset() is None
        ):
            raise SignalValidationError("decision and source-bar timestamps must be timezone-aware")
        decision_bar_at = body.decision_bar_at.astimezone(timezone.utc)
        preceding_source_bar_at = body.preceding_source_bar_at.astimezone(timezone.utc)
        if (
            decision.occurred_at is None
            or decision.occurred_at.astimezone(timezone.utc) != decision_bar_at
            or signal.source_bar_at != preceding_source_bar_at
        ):
            raise SignalValidationError("decision and source-bar timestamps must match their persisted provenance")
        server_now = datetime.now(timezone.utc)
        observation = adapter.build_live_observation(
            body.technical_features,
            position=body.position,
            unrealized_pnl=body.unrealized_pnl,
            steps_held=body.steps_held,
            signal=body.signal,
            decision_bar_at=decision_bar_at,
            preceding_source_bar_at=preceding_source_bar_at,
            now=server_now,
        )
        observation_values = [float(value) for value in observation]
        observation_sha256 = hashlib.sha256(observation.astype("<f4").tobytes()).hexdigest()
        state_identity = {
            "tenant_id": body.tenant_id,
            "decision_id": body.decision_id,
            "decision_event_id": str(body.decision_event_id),
            "activation_manifest_id": activation.manifest_id,
            "candidate_manifest_id": activation.candidate_manifest_id,
            "signal_sample_id": signal.sample_id,
            "signal_model_sha256": signal.model_sha256,
            "observation_sha256": observation_sha256,
        }
        state_key = (
            "shared-rl-live-state:v2:"
            + hashlib.sha256(
                json.dumps(state_identity, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
        )
        state_event = adapter.store.get_event_by_idempotency_key(state_key)
        if state_event is None:
            state_event = adapter.store.append(
                event_type="rl_state",
                idempotency_key=state_key,
                occurred_at=server_now,
                available_at=server_now,
                decision_id=body.decision_id,
                parent_event_id=str(body.decision_event_id),
                dataset_id=activation.source_manifest_id,
                sample_id=signal.sample_id,
                symbol=decision.symbol,
                timeframe=decision.timeframe,
                model_sha256=activation.artifact_sha256,
                payload={
                    "record_type": "shared_rl_live_state",
                    "record_schema_version": "hopefx.shared_rl_observation.v2",
                    "activation_manifest_id": activation.manifest_id,
                    "candidate_manifest_id": activation.candidate_manifest_id,
                    "observation_sha256": observation_sha256,
                    "observation": observation_values,
                    "signal_source_manifest_id": signal.source_dataset_id,
                    "signal_sample_id": signal.sample_id,
                    "signal_model_sha256": signal.model_sha256,
                    "probability_up": signal.probability_up,
                    "normalized_entropy": signal.normalized_entropy,
                    "source_bar_at": signal.source_bar_at.isoformat(),
                    "decision_bar_at": decision_bar_at.isoformat(),
                },
            )
        elif (
            state_event.event_type != "rl_state"
            or state_event.payload.get("observation_sha256") != observation_sha256
            or state_event.decision_id != body.decision_id
            or state_event.parent_event_id != str(body.decision_event_id)
        ):
            raise SignalValidationError("persisted RL state conflicts with this decision provenance")
        suggestion = adapter.predict_observation(observation)
        from ai.learning.component_experience import ComponentExperienceBridge, ComponentKind

        action_names = {0: "hold", 1: "buy_suggestion", 2: "sell_suggestion"}
        output = ComponentExperienceBridge(adapter.store).record_output(
            component_kind=ComponentKind.RL,
            component_name="shared_ppo_candidate",
            component_version="ppo.v1",
            schema_version="shared_rl_suggestion.v1",
            model_version="ppo-" + activation.candidate_manifest_id[:16],
            model_sha256=activation.artifact_sha256,
            occurred_at=datetime.now(timezone.utc),
            available_at=datetime.now(timezone.utc),
            input_manifest_id=activation.source_manifest_id,
            input_sample_id=signal.sample_id,
            input_event_id=state_event.event_id,
            decision_id=body.decision_id,
            symbol=decision.symbol,
            timeframe=decision.timeframe,
            structured_output={
                "action": action_names[suggestion.action],
                "probability": suggestion.probability,
            },
        )
    except SignalValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except ManifestValidationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except SharedCandidateServingError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
    except Exception as exc:
        # The type name alone made a live 503 undebuggable; the refusal message
        # (e.g. which ExperienceValidationError fired) is the actionable part.
        logger.warning("shared PPO prediction failed: %s: %s", type(exc).__name__, exc)
        raise HTTPException(
            status_code=503,
            detail="Shared PPO prediction is temporarily unavailable.",
        ) from None
    return {
        "action": suggestion.action,
        "action_name": action_names[suggestion.action],
        "probability": suggestion.probability,
        "observation_schema": "hopefx.shared_rl_observation.v2",
        "dimensions": 38,
        "execution": "not_submitted",
        "state_event_id": state_event.event_id,
        "experience_event_id": output.event_id,
    }


@router.post("/shared-rl/activations/{activation_manifest_id}/revoke", response_model=dict)
async def revoke_shared_rl_candidate(
    activation_manifest_id: str,
    body: SharedRLCandidateRevocationRequest,
    user: TokenPayload = Depends(require_admin_2fa),
) -> dict[str, Any]:
    """Append an immutable revocation event so future prediction loads fail closed."""
    from ml.shared_candidate_serving import SharedCandidateServingError

    if not _REVOKE_CODE.fullmatch(body.reason_code):
        raise HTTPException(status_code=422, detail="reason_code must be a bounded lowercase code.")
    try:
        event_id = _shared_rl_adapter(body.tenant_id).revoke_activation(
            activation_manifest_id,
            reviewer_identity={
                "user_id": user.sub,
                "role": user.role,
                "two_factor_verified": user.two_factor_verified,
            },
            reason_code=body.reason_code,
        )
    except SharedCandidateServingError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except Exception as exc:
        logger.warning("shared PPO activation revocation failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="Shared PPO activation revocation is temporarily unavailable.",
        ) from None
    return {"revoked": True, "revocation_event_id": event_id, "activation_manifest_id": activation_manifest_id}
